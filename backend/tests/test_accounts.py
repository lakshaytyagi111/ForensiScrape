"""Accounts, logins, setup links, settings of the installation, and the log of changes"""
import os
import threading
import time
from contextlib import contextmanager

import pytest

from app import make_admin
from app.models.settings_model import SettingsModel
from tests.test_security import broken_queries

OPERATOR = {'operator_name': 'Example Lab', 'operator_contact': 'lab@example.org'}
NEW = {'password': 'new-password', 'confirm_password': 'new-password'}


@pytest.fixture
def anonymous(db):
    from app.run import app
    return app.test_client()


@pytest.fixture
def admin(client, db):
    """user1 is an administrator. The operator is known, so that users can be added."""
    db.execute('UPDATE users SET role_id = 2 WHERE id = 1')
    db.execute("UPDATE install_settings SET operator_name = 'Example Lab', operator_contact = 'lab@example.org'")
    SettingsModel.forget()
    return client(1)


def new_client():
    from app.run import app
    return app.test_client()


def sign_in(username, password='password1', client=None):
    client = client or new_client()
    assert client.post('/login', json={'username': username, 'password': password}).status_code == 200
    return client


def logged_in(client):
    return client.get('/check-auth').json['authenticated']


def one(db, sql, *params):
    db.execute(sql, params)
    return db.fetchone()


def actions(db, area=None):
    db.execute('SELECT * FROM crawl_log ORDER BY id')
    return [(r['actor'], r['action']) for r in db.fetchall() if area in (None, r['area'])]


@contextmanager
def second_connection(database):
    """A real connection beside those of the app, that holds locks until its transaction ends"""
    import pymysql
    conn = pymysql.connect(host='127.0.0.1', port=int(os.environ['DB_PORT']), user=os.environ['DB_USER'],
                           password=os.environ['DB_PASSWORD'], database=os.environ['DB_NAME'])
    try:
        yield conn
    finally:
        conn.close()


def at_the_same_time(db, lock, *requests):
    """Send all requests while `lock` stops them half way, so that they really overlap. Returns the answers."""
    answers = [None] * len(requests)

    def run(i):
        answers[i] = requests[i]()
    with second_connection(db) as conn:
        conn.begin()
        conn.cursor().execute(lock)
        threads = [threading.Thread(target=run, args=(i,)) for i in range(len(requests))]
        for thread in threads:
            thread.start()
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            db.execute("""SELECT COUNT(*) AS n FROM information_schema.PROCESSLIST
                          WHERE DB = %s AND COMMAND = 'Query' AND INFO LIKE '%%FOR UPDATE%%' AND ID <> CONNECTION_ID()""",
                       (os.environ['DB_NAME'],))
            if db.fetchone()['n'] >= len(requests):
                break
            time.sleep(0.02)
        else:
            pytest.fail('The requests did not wait for the lock')
        conn.rollback()
        for thread in threads:
            thread.join(20)
    return answers


SETTINGS_LOCK = 'SELECT * FROM install_settings FOR UPDATE'

# ---- logins ----


def test_old_cookies_keep_working_until_the_version_changes(client, db):
    me = client()  # its cookie has no version, as before the update
    assert me.get('/profile').status_code == 200 and logged_in(me)
    db.execute('UPDATE users SET session_version = 1 WHERE id = 1')
    assert me.get('/profile').status_code == 401 and not logged_in(me)


@pytest.mark.parametrize('end', [
    lambda admin: admin.post('/admin/users/2/link'),
    lambda admin: admin.put('/admin/users/2', json={'is_active': False}),
    lambda admin: admin.post('/admin/users/2/end-sessions'),
])
def test_an_admin_ends_logins_at_once(admin, client, end):
    old, new = client(2), sign_in('user2')
    assert old.get('/profile').status_code == new.get('/profile').status_code == 200
    assert end(admin).status_code == 200
    assert old.get('/profile').status_code == new.get('/profile').status_code == 401
    assert not logged_in(new) and logged_in(admin)


def test_password_change_ends_the_other_logins(client, db):
    here, there, old = sign_in('user1'), sign_in('user1'), client(1)
    change = {'current_password': 'password1', 'new_password': 'password2', 'confirm_password': 'password2'}
    assert here.post('/change_password', json={**change, 'current_password': 'wrong'}).status_code == 401
    assert there.get('/profile').status_code == 200
    assert here.post('/change_password', json=change).status_code == 200
    assert here.get('/profile').status_code == 200
    assert there.get('/profile').status_code == old.get('/profile').status_code == 401
    sign_in('user1', 'password2')


def test_password_change_does_not_undo_a_reset(admin, db):
    """An administrator resets the account while its thief changes the password"""
    from app.models.user_model import UserModel
    version = UserModel.get_login(2)['session_version']
    assert admin.post('/admin/users/2/link').status_code == 200
    assert UserModel.change_password(2, version, 'password2') is None
    assert one(db, 'SELECT password_hash FROM users WHERE id = 2')['password_hash'] == '!'


def test_another_user_can_log_in_after_a_deactivation(client, db):
    browser = sign_in('user2')
    db.execute('UPDATE users SET is_active = 0 WHERE id = 2')
    assert browser.post('/login', json={'username': 'user2', 'password': 'password1'}).status_code == 401
    sign_in('user1', client=browser)
    assert browser.get('/profile').json['data']['username'] == 'user1'


def test_an_outage_keeps_the_login(client):
    me = sign_in('user1')
    with broken_queries():
        assert [me.get(p).status_code for p in ('/profile', '/check-auth', '/cases')] == [503] * 3
        assert me.post('/login', json={'username': 'user2', 'password': 'password1'}).status_code == 503
    assert me.get('/profile').json['data']['username'] == 'user1'


@pytest.mark.parametrize('change', ['is_active = 0', 'session_version = 5'])
def test_sockets_need_a_valid_login(client, db, change):
    from app.extensions import socketio
    from app.run import app
    me = sign_in('user1')
    job_id = me.post('/scrap/jobs', json={'url': 'http://a.test', 'api_key_key': 'key1'}).json['data']['job_id']
    socket = socketio.test_client(app, flask_test_client=me)
    socket.emit('join_job', job_id)
    assert socket.is_connected()
    db.execute(f'UPDATE users SET {change} WHERE id = 1')
    socket.emit('join_job', job_id)
    assert not socket.is_connected()
    assert not socketio.test_client(app, flask_test_client=me).is_connected()
    assert not socketio.test_client(app, flask_test_client=new_client()).is_connected()


def test_socket_during_an_outage(client):
    from app.extensions import socketio
    from app.run import app
    me = client()
    with broken_queries():
        assert not socketio.test_client(app, flask_test_client=me).is_connected()


def test_accounts_without_a_password_cannot_log_in(anonymous, db):
    db.execute("UPDATE users SET password_hash = '!' WHERE id = 1")
    db.execute('UPDATE users SET is_active = 1 WHERE id = 99')
    for username in ('user1', '(deleted)'):
        for password in ('!', 'password1', 'x\0y'):
            assert anonymous.post('/login', json={'username': username, 'password': password}).status_code == 401
    assert anonymous.post('/login', json={'username': 'user1', 'password': '\ud800'}).status_code == 400


def test_a_login_without_a_password_takes_as_long(monkeypatch):
    import app.utils.auth_utils as auth
    checked = []
    real = auth.bcrypt.checkpw
    monkeypatch.setattr(auth.bcrypt, 'checkpw', lambda *a: checked.append(1) or real(*a))
    assert auth.verify_password('x', auth.NO_PASSWORD) is False and checked == [1]


# ---- rights ----

def admin_routes():
    from app.run import app
    return sorted((method, rule.rule.replace('<int:', '<').replace('<user_id>', '2').replace('<site_id>', '1').replace('<run_id>', '1')
                   .replace('<case_id>', '1').replace('<request_id>', '1'))
                  for rule in app.url_map.iter_rules() if rule.rule.startswith('/admin')
                  for method in rule.methods - {'HEAD', 'OPTIONS'})


def test_every_admin_route_needs_the_role(client, anonymous, db):
    routes = admin_routes()
    assert {('POST', '/admin/users'), ('PUT', '/admin/settings'), ('GET', '/admin/log')} <= set(routes) and len(routes) > 20
    user, fallen, removed = client(2), sign_in('user1'), sign_in('user1')
    for method, path in routes:
        assert '<' not in path
        assert anonymous.open(path, method=method, json={}).status_code == 401, path
        assert user.open(path, method=method, json={}).status_code == 403, path
    db.execute('UPDATE users SET role_id = 2 WHERE id = 1')
    assert fallen.get('/admin/users').status_code == 200
    db.execute('UPDATE users SET role_id = 1 WHERE id = 1')
    assert all(fallen.open(path, method=method, json={}).status_code == 403 for method, path in routes)
    db.execute('UPDATE users SET role_id = 2, is_active = 0 WHERE id = 1')
    for method, path in routes:
        with removed.session_transaction() as session:
            session['user_id'] = 1  # each time as if the browser still had its cookie
        assert removed.open(path, method=method, json={}).status_code == 401, path


def test_no_route_is_in_the_reserved_place():
    from app.run import app
    assert not [r.rule for r in app.url_map.iter_rules() if r.rule.startswith('/v1')]


def test_admins_cannot_change_themselves_or_the_placeholder(admin, db):
    writes = [('PUT', '', {'role': 'user'}), ('PUT', '', {'is_active': False}), ('POST', '/link', {}), ('POST', '/end-sessions', {})]
    for number, status in ((1, 409), (99, 404), (12345, 404)):
        for method, path, data in writes:
            assert admin.open(f'/admin/users/{number}{path}', method=method, json=data).status_code == status, (number, path)
    assert one(db, 'SELECT role_id, is_active, session_version FROM users WHERE id = 1') == {
        'role_id': 2, 'is_active': 1, 'session_version': 0}
    assert actions(db) == []


def test_giving_and_taking_the_admin_role(admin, client, db):
    other = client(2)
    assert other.get('/admin/users').status_code == 403
    assert admin.put('/admin/users/2', json={'role': 'admin'}).status_code == 200
    assert other.get('/admin/users').status_code == 200
    assert admin.put('/admin/users/2', json={'role': 'user'}).status_code == 200
    assert other.get('/admin/users').status_code == 403 and other.get('/profile').status_code == 200
    for bad in ({'role': 'LEA'}, {'role': None}, {'role': 5}, {'role': 'root'}, {'is_active': 1}, {'is_active': None}, {}, [],
                {'password_hash': 'x'}, {'role': 'admin', 'id': 1}):
        assert admin.put('/admin/users/2', json=bad).status_code == 400, bad
    assert actions(db) == [('user1', 'Changed the role of user2 from user to admin'),
                           ('user1', 'Changed the role of user2 from admin to user')]


def test_an_old_lea_role_is_kept(admin, db):
    db.execute('UPDATE users SET role_id = 3 WHERE id = 2')
    assert admin.put('/admin/users/2', json={'is_active': False}).status_code == 200
    assert admin.put('/admin/users/2', json={'is_active': True}).status_code == 200
    assert [u['role'] for u in admin.get('/admin/users').json['data'] if u['id'] == 2] == ['LEA']


@pytest.mark.parametrize('change', [{'role': 'user'}, {'is_active': False}])
def test_two_admins_act_on_each_other(admin, client, db, change):
    db.execute('UPDATE users SET role_id = 2 WHERE id = 2')
    other = client(2)
    answers = at_the_same_time(
        db, SETTINGS_LOCK, lambda: admin.put('/admin/users/2', json=change), lambda: other.put('/admin/users/1', json=change))
    assert sorted(a.status_code for a in answers) == [200, 403]
    assert one(db, 'SELECT COUNT(*) AS n FROM users WHERE role_id = 2 AND is_active = 1')['n'] == 1


def test_an_ended_login_cannot_finish_its_change(admin, client, db):
    """The administrator's own login is ended while the change waits"""
    db.execute('UPDATE users SET role_id = 2 WHERE id = 2')
    other = client(2)
    answers = at_the_same_time(
        db, SETTINGS_LOCK, lambda: admin.post('/admin/users/2/end-sessions'), lambda: other.post('/admin/users/1/end-sessions'))
    assert sorted(a.status_code for a in answers) == [200, 403]


# ---- adding users, setup links ----

def test_a_new_user_sets_a_password(admin, anonymous, db):
    answer = admin.post('/admin/users', json={'username': 'anna'})
    assert answer.status_code == 201
    link = answer.json['data']
    assert set(link) == {'id', 'token', 'expires_at'} and len(link['token']) >= 43
    assert abs(link['expires_at'] - time.time() - 72 * 3600) < 120
    anna = [u for u in admin.get('/admin/users').json['data'] if u['username'] == 'anna'][0]
    assert {k: anna[k] for k in ('id', 'email', 'role', 'is_active', 'has_password', 'link_expires_at')} == {
        'id': link['id'], 'email': None, 'role': 'user', 'is_active': True, 'has_password': False, 'link_expires_at': link['expires_at']}

    token = {'token': link['token']}
    check = anonymous.post('/setup/check', json=token)
    assert check.status_code == 200 and check.json['data'] == {'username': 'anna'}
    for bad in ({}, {'password': 'new-password'}, {'password': 'short', 'confirm_password': 'short'}, {**NEW, 'password': 'something else'}):
        assert anonymous.post('/setup', json={**token, **bad}).status_code == 400
    assert anonymous.post('/setup', json={**token, **NEW}).status_code == 200
    assert not logged_in(anonymous)
    assert anonymous.post('/setup', json={**token, **NEW}).status_code == 404
    assert anonymous.post('/setup/check', json=token).status_code == 404
    me = sign_in('anna', 'new-password')
    assert me.get('/settings').status_code == 200 and me.get('/profile').json['data']['email'] is None
    assert actions(db) == [('user1', 'Added anna as user, with a setup link'), ('anna', 'Set a password with a setup link')]


def test_who_is_listed(admin):
    users = admin.get('/admin/users').json['data']
    assert [u['username'] for u in users] == ['user1', 'user2']
    assert set(users[0]) == {'id', 'username', 'email', 'role', 'is_active', 'has_password', 'link_expires_at', 'created_at', 'limits', 'deleting'}


def test_a_new_link_ends_the_old_password_and_link(admin, anonymous, db):
    first = admin.post('/admin/users/2/link').json['data']['token']
    assert anonymous.post('/login', json={'username': 'user2', 'password': 'password1'}).status_code == 401
    second = admin.post('/admin/users/2/link').json['data']['token']
    assert anonymous.post('/setup', json={'token': first, **NEW}).status_code == 404
    db.execute('UPDATE setup_links SET expires_at = NOW() - INTERVAL 1 SECOND')
    assert anonymous.post('/setup/check', json={'token': second}).status_code == 404
    assert anonymous.post('/setup', json={'token': second, **NEW}).status_code == 404
    db.execute('UPDATE setup_links SET expires_at = NOW() + INTERVAL 1 MINUTE')
    assert anonymous.post('/setup', json={'token': second, **NEW}).status_code == 200


def test_links_of_deactivated_users(admin, anonymous, db):
    token = admin.post('/admin/users/2/link').json['data']['token']
    db.execute('UPDATE users SET is_active = 0 WHERE id = 2')
    assert anonymous.post('/setup/check', json={'token': token}).status_code == 404
    assert anonymous.post('/setup', json={'token': token, **NEW}).status_code == 404
    assert admin.post('/admin/users/2/link').status_code == 409
    db.execute('UPDATE users SET is_active = 1 WHERE id = 2')
    admin.put('/admin/users/2', json={'is_active': False})
    admin.put('/admin/users/2', json={'is_active': True})
    assert anonymous.post('/setup', json={'token': token, **NEW}).status_code == 404  # it does not come back


def test_one_link_used_twice_at_the_same_moment(admin, db):
    token = admin.post('/admin/users/2/link').json['data']['token']

    def use(password):
        return lambda: new_client().post('/setup', json={'token': token, 'password': password, 'confirm_password': password})
    answers = at_the_same_time(db, 'SELECT * FROM users WHERE id = 2 FOR UPDATE', use('password-a'), use('password-b'))
    assert sorted(a.status_code for a in answers) == [200, 404]
    winner = 'password-a' if answers[0].status_code == 200 else 'password-b'
    sign_in('user2', winner)
    assert one(db, 'SELECT session_version FROM users WHERE id = 2')['session_version'] == 2


def test_a_link_is_used_while_it_is_replaced(admin, db):
    token = admin.post('/admin/users/2/link').json['data']['token']
    answers = at_the_same_time(db, 'SELECT * FROM users WHERE id = 2 FOR UPDATE',
                               lambda: new_client().post('/setup', json={'token': token, **NEW}),
                               lambda: admin.post('/admin/users/2/link'))
    assert answers[1].status_code == 200 and answers[0].status_code in (200, 404)
    new = answers[1].json['data']['token']
    if answers[0].status_code == 200:  # used first, then reset
        assert new_client().post('/login', json={'username': 'user2', 'password': NEW['password']}).status_code == 401
    assert new_client().post('/setup', json={'token': new, **NEW}).status_code == 200


def test_guessing_links_is_limited(anonymous):
    codes = [anonymous.post('/setup/check', json={'token': f'guess{i}'}).status_code for i in range(51)]
    assert codes == [404] * 50 + [429]
    assert anonymous.post('/setup', json={'token': 'x', **NEW}).status_code == 429
    for strange in (None, 5, [], '\ud800'):
        assert anonymous.post('/setup/check', json={'token': strange}, headers={'X-Forwarded-For': '2.2.2.2'}).status_code == 404


def test_setup_while_logged_in(admin):
    token = admin.post('/admin/users/2/link').json['data']['token']
    answer = admin.post('/setup', json={'token': token, **NEW})
    assert answer.status_code == 409 and answer.json['code'] == 'logged_in' and 'user1' in answer.json['error']


def test_setup_with_a_login_that_has_ended(admin, client, db):
    old = client(2)
    token = admin.post('/admin/users/2/link').json['data']['token']
    assert old.post('/setup', json={'token': token, **NEW}).status_code == 200


# ---- names ----

BAD_NAMES = ['(deleted)', '(DELETED)', 'deleted', '_Deleted_', 'server', 'Crawler', 'orchestrator', 'ab', 'a' * 21, 'a b', 'anna\nx',
             'ann\u0430', '\uff08deleted\uff09', 'anna\u200b', "a'--", '']


@pytest.mark.parametrize('name', BAD_NAMES)
def test_bad_names_are_refused_everywhere(admin, anonymous, db, name):
    db.execute('UPDATE install_settings SET registration_open = 1')
    SettingsModel.forget()
    assert admin.post('/admin/users', json={'username': name}).status_code == 400
    assert anonymous.post('/register', json={'username': name, **NEW}).status_code == 400
    assert admin.put('/profile', json={'username': name}).status_code == 400
    if name:
        assert make_admin.main([name]) == 1
    assert one(db, 'SELECT COUNT(*) AS n FROM users')['n'] == 3


def test_a_line_break_does_not_pass_the_rule(admin, anonymous, db):
    db.execute('UPDATE install_settings SET registration_open = 1')
    SettingsModel.forget()
    assert anonymous.post('/register', json={'username': 'user2\n', **NEW}).status_code == 400
    assert admin.post('/admin/users', json={'username': 'user2\n'}).status_code == 409  # the same as user2


@pytest.mark.parametrize('exact', [False, True])
def test_names_that_differ_only_by_case_are_taken(admin, anonymous, db, exact):
    if exact:  # as an older database might be
        db.execute('ALTER TABLE users MODIFY username VARCHAR(50) COLLATE utf8mb4_bin NOT NULL')
    try:
        db.execute('UPDATE install_settings SET registration_open = 1')
        SettingsModel.forget()
        assert admin.post('/admin/users', json={'username': 'USER2'}).status_code == 409
        assert anonymous.post('/register', json={'username': 'User2', **NEW}).status_code == 400
        assert admin.put('/profile', json={'username': 'uSer2'}).json['errors'] == {'username': 'Username is already taken'}
        assert admin.put('/profile', json={'username': 'USER1'}).status_code == 200  # one's own
    finally:
        if exact:
            db.execute('ALTER TABLE users MODIFY username VARCHAR(50) NOT NULL')


def test_the_same_name_twice_at_the_same_moment(admin, db):
    answers = at_the_same_time(db, SETTINGS_LOCK,
                               *[lambda: sign_in('user1').post('/admin/users', json={'username': 'anna'})] * 2)
    assert sorted(a.status_code for a in answers) == [201, 409]


def test_profile_without_email_and_with_an_old_long_name(client, db):
    long = 'a' * 40  # allowed by the profile page until now
    db.execute('UPDATE users SET username = %s WHERE id = 1', (long,))
    me = client()
    assert me.put('/profile', json={'username': long, 'email': ''}).status_code == 200
    assert me.get('/profile').json['data']['email'] is None
    assert me.put('/profile', json={'username': long, 'email': None}).status_code == 200
    assert client(2).put('/profile', json={'username': 'user2', 'email': ''}).status_code == 200  # two without an address
    assert me.put('/profile', json={'username': long, 'email': 'a@x.io'}).status_code == 200
    assert me.put('/profile', json={'username': 'b' * 40}).status_code == 400
    assert me.put('/profile', json={'username': long, 'email': 'a@x.io\nb'}).status_code == 400


# ---- registration, settings, about ----

def test_registration_is_closed_by_default(anonymous, db):
    answer = anonymous.post('/register', json={'username': 'anna', 'email': 'a@x.io', **NEW})
    assert answer.status_code == 403 and answer.json['code'] == 'registration_closed'
    assert answer.json['error'] == answer.json['errors'][0]
    assert one(db, 'SELECT COUNT(*) AS n FROM users')['n'] == 3


def test_opening_registration(admin, anonymous, db):
    assert admin.put('/admin/settings', json={'registration_open': True}).status_code == 200
    assert anonymous.get('/about').json['data']['registration_open'] is True  # at once, in spite of the cache
    assert anonymous.post('/register', json={'username': 'anna', **NEW}).status_code == 201
    assert anonymous.post('/register', json={'username': 'berta', 'email': 'Bad', **NEW}).status_code == 400
    assert one(db, "SELECT r.name FROM users u JOIN roles r ON r.id = u.role_id WHERE username = 'anna'")['name'] == 'user'
    assert admin.put('/admin/settings', json={'registration_open': False}).status_code == 200
    assert anonymous.post('/register', json={'username': 'berta', **NEW}).status_code == 403


def test_new_accounts_per_address_are_limited(admin, db):
    admin.put('/admin/settings', json={'registration_open': True})

    def register(name, address='1.1.1.1'):
        return new_client().post('/register', json={'username': name, **NEW}, headers={'X-Forwarded-For': address}).status_code
    codes = [None] * 14

    def run(i):
        codes[i] = register(f'many{i}')
    assert [register('user2') for _ in range(12)] == [400] * 12  # a taken name is not a new account
    threads = [threading.Thread(target=run, args=(i,)) for i in range(len(codes))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert sorted(codes) == [201] * 10 + [429] * 4
    assert register('other', '2.2.2.2') == 201


def test_an_outage_is_not_a_taken_name(admin, anonymous, monkeypatch):
    admin.put('/admin/settings', json={'registration_open': True})
    anonymous.get('/about')  # the settings are known
    with broken_queries():
        assert anonymous.post('/register', json={'username': 'anna', **NEW}).status_code == 503


def test_the_operator_must_be_known_first(client, anonymous, db):
    db.execute('UPDATE users SET role_id = 2 WHERE id = 1')
    admin = client(1)
    for answer in (admin.post('/admin/users', json={'username': 'anna'}), admin.put('/admin/settings', json={'registration_open': True}),
                   admin.put('/admin/settings', json={'registration_open': True, 'operator_name': 'x', 'operator_contact': '  '})):
        assert answer.status_code == 409 and answer.json['code'] == 'operator_missing'
    assert anonymous.get('/about').json['data']['operator_name'] == ''  # nothing was saved
    assert admin.put('/admin/settings', json={**OPERATOR, 'registration_open': True}).status_code == 200
    assert admin.post('/admin/users', json={'username': 'anna'}).status_code == 201
    assert admin.put('/admin/settings', json={'operator_name': ''}).status_code == 409  # still open
    assert admin.put('/admin/settings', json={'operator_name': '', 'registration_open': False}).status_code == 200


def test_about_tells_only_this(admin, anonymous):
    admin.put('/admin/settings', json={'purpose': 'Research', 'abuse_contact': 'abuse@example.org'})
    expected = {**OPERATOR, 'registration_open': False, 'purpose': 'Research', 'abuse_contact': 'abuse@example.org',
                'keep_logs_days': None, 'keep_pages_days': None}
    assert anonymous.get('/about').json == {'success': True, 'data': expected}
    assert admin.get('/about').json['data'] == expected  # the same for everyone


def test_settings_are_checked_and_logged(admin, db):
    for bad in ({'registration_open': 1}, {'operator_name': 'x' * 201}, {'purpose': 'x' * 2001}, {'purpose': None}, {'id': 2}, {}, []):
        assert admin.put('/admin/settings', json=bad).status_code == 400, bad
    answer = admin.put('/admin/settings', json={'operator_name': ' New Lab ', 'purpose': 'Long text', 'operator_contact': 'lab@example.org'})
    assert answer.json['data'] == admin.get('/admin/settings').json['data']
    assert answer.json['data']['operator_name'] == 'New Lab'
    assert actions(db, 'settings') == [('user1', 'Changed settings: operator_name = New Lab, purpose')]


def test_settings_changed_while_they_are_read(db, monkeypatch):
    """The old state must not come back from the cache"""
    clean = SettingsModel._clean

    def slow(row):
        monkeypatch.setattr(SettingsModel, '_clean', staticmethod(clean))
        db.execute("UPDATE install_settings SET purpose = 'new'")
        SettingsModel.forget()
        return clean(row)
    monkeypatch.setattr(SettingsModel, '_clean', staticmethod(slow))
    assert SettingsModel.get()['purpose'] == ''
    assert SettingsModel.get()['purpose'] == 'new'


# ---- log ----

def test_log_of_changes(admin, db, manager):
    admin.put('/admin/crawler', json={'enabled': True})
    admin.put('/admin/users/2', json={'is_active': False})
    admin.put('/admin/users/2', json={'is_active': False})  # changes nothing
    admin.put('/admin/agents', json={'enabled': True})
    entries = admin.get('/admin/log').json['data']
    assert not entries['more'] and [(e['area'], e['who'], e['action']) for e in entries['entries']] == [
        ('agents', 'user1', 'Changed settings: enabled = True'), ('users', 'user1', 'Deactivated user2'),
        ('crawler', 'user1', 'Started the crawler')]
    assert set(entries['entries'][0]) == {'id', 'at', 'user_id', 'who', 'area', 'action'}
    assert [e['action'] for e in admin.get('/admin/log?area=users').json['data']['entries']] == ['Deactivated user2']
    assert admin.get('/admin/log?area=nope').status_code == 400
    assert [e['action'] for e in admin.get('/admin/crawler').json['data']['log']] == ['Started the crawler']


def test_names_in_the_log(admin, db):
    db.execute("""INSERT INTO crawl_log (at, user_id, actor, action) VALUES
                  (NOW(), NULL, NULL, 'a'), (NOW(), 12345, NULL, 'b'), (NOW(), 12345, 'gone', 'c'), (NOW(), NULL, 'server', 'd')""")
    assert [e['who'] for e in admin.get('/admin/log').json['data']['entries']] == ['server', 'gone', 'deleted user', 'crawler']
    db.execute("INSERT INTO crawl_log (at, action) SELECT NOW(), 'x' FROM information_schema.COLUMNS LIMIT 60")
    page = admin.get('/admin/log').json['data']
    assert len(page['entries']) == 50 and page['more']
    rest = admin.get(f"/admin/log?before={page['entries'][-1]['id']}").json['data']
    assert len(rest['entries']) == 14 and not rest['more']


def test_agent_tasks_are_logged(admin, db):
    from tests.agent_helpers import add_site
    site = add_site(db, 'a.test', 'A shop')
    run = admin.post('/admin/agents/runs', json={'agent': 'triage', 'input': {'site_id': site}}).json['data']['id']
    assert admin.post(f'/admin/agents/runs/{run}/cancel').status_code == 200
    assert admin.post(f'/admin/agents/runs/{run}/cancel').status_code == 409
    db.execute("UPDATE agent_runs SET status = 'proposed', output = '{}'")
    assert admin.post(f'/admin/agents/runs/{run}/decision', json={'approve': False}).status_code == 200
    assert actions(db, 'agents') == [('user1', f'Requested task {run} (triage)'), ('user1', f'Cancelled task {run}'),
                                     ('user1', f'Rejected task {run} (triage)')]


def test_loading_the_abuse_list_is_logged(admin, db, monkeypatch):
    from app.utils.blocklist import Blocklist, blocklist
    monkeypatch.setattr(Blocklist, 'update', lambda self: 5)
    assert admin.post('/admin/crawler/blocklist').status_code == 202
    deadline = time.monotonic() + 10
    while blocklist.updating and time.monotonic() < deadline:
        time.sleep(0.02)
    assert actions(db, 'crawler') == [('user1', 'Started loading the abuse list'), ('server', 'Loaded the abuse list: 5 entries')]


def test_secrets_stay_secret(admin, anonymous, db, capsys, caplog):
    """The token is in one answer only; the hash and passwords are nowhere"""
    caplog.set_level('DEBUG')
    created = admin.post('/admin/users', json={'username': 'anna'})
    token = created.json['data']['token']
    reset = admin.post('/admin/users/2/link').json['data']['token']
    answers = [anonymous.post('/setup/check', json={'token': token}), anonymous.post('/setup', json={'token': token, **NEW}),
               anonymous.post('/setup', json={'token': token, **NEW}), sign_in('anna', 'new-password').get('/profile')]
    answers += [admin.get(path) for path in ('/admin/users', '/admin/log', '/admin/settings', '/about', '/check-auth', '/dashboard', '/profile')]
    db.execute('SELECT password_hash FROM users')
    secrets = [token, reset, 'new-password', *(r['password_hash'] for r in db.fetchall() if r['password_hash'] != '!')]
    time.sleep(0.5)  # the request log is written later
    texts = [a.get_data(as_text=True) for a in answers]
    texts += [caplog.text, *capsys.readouterr()]
    for table in ('crawl_log', 'request_logs', 'setup_links'):
        db.execute(f'SELECT * FROM {table}')
        texts.append(repr(db.fetchall()))
    for secret in secrets:
        assert len(secret) > 8 and not any(secret in text for text in texts)
    assert 'password_hash' not in ''.join(texts[:len(answers)])


# ---- the server command ----

def run_command(capsys, *args):
    """(exit code, token or None)"""
    capsys.readouterr()
    code = make_admin.main(list(args))
    out = capsys.readouterr().out
    if not out:
        return code, None
    from app.config import Config
    start = f'SETUP_LINK={Config.ALLOWED_ORIGINS[0]}/setup#'
    assert out.startswith(start) and out.count('\n') == 1 and out.endswith('\n')
    return code, out[len(start):-1]


def test_if_empty(anonymous, db, capsys):
    assert run_command(capsys, '--if-empty') == (0, None)  # there are users with passwords
    db.execute('DELETE FROM users WHERE id < 99')
    code, first = run_command(capsys, '--if-empty')
    assert code == 0 and first
    code, second = run_command(capsys, '--if-empty')
    assert code == 0 and second and second != first
    assert one(db, "SELECT COUNT(*) AS n FROM users WHERE username <> '(deleted)'")['n'] == 1
    assert anonymous.post('/setup', json={'token': first, **NEW}).status_code == 404
    assert anonymous.post('/setup', json={'token': second, **NEW}).status_code == 200
    assert run_command(capsys, '--if-empty') == (0, None)
    assert sign_in('admin', 'new-password').get('/admin/users').status_code == 200
    assert {actor for actor, _ in actions(db)} == {'server', 'admin'}


def test_if_empty_uses_an_admin_with_another_name(db, capsys):
    db.execute('DELETE FROM users WHERE id < 99')
    assert run_command(capsys, 'anna')[1]
    assert run_command(capsys, '--if-empty')[1]
    db.execute("SELECT username FROM users WHERE username <> '(deleted)'")
    assert [r['username'] for r in db.fetchall()] == ['anna']


def test_make_admin(client, db, capsys):
    db.execute('UPDATE users SET is_active = 0 WHERE id = 2')
    assert run_command(capsys, 'user2') == (0, None)
    assert client(2).get('/admin/users').status_code == 200
    code, token = run_command(capsys, 'anna')
    assert code == 0 and token
    assert new_client().post('/setup', json={'token': token, **NEW}).status_code == 200
    assert sign_in('anna', 'new-password').get('/admin/users').status_code == 200


def test_link_from_the_server(client, db, capsys):
    code, token = run_command(capsys, '--link', 'user1')
    assert code == 0 and token
    before = sign_in('user1')  # the old password works until the link is used
    assert new_client().post('/setup', json={'token': token, **NEW}).status_code == 200
    assert not logged_in(before)
    assert new_client().post('/login', json={'username': 'user1', 'password': 'password1'}).status_code == 401
    db.execute('UPDATE users SET is_active = 0 WHERE id = 2')
    for name in ('nobody', 'user2', '(deleted)'):
        assert run_command(capsys, '--link', name) == (1, None)


def test_remove_an_admin_on_the_server(db, capsys):
    db.execute('UPDATE users SET role_id = 2 WHERE id < 99')
    assert run_command(capsys, '--remove', 'user1') == (0, None)
    assert run_command(capsys, '--remove', 'user1') == (0, None)  # nothing to do
    assert run_command(capsys, '--remove', 'user2') == (1, None)
    db.execute('UPDATE users SET role_id = 2, is_active = 0 WHERE id = 1')
    assert run_command(capsys, '--remove', 'user2') == (1, None)  # the other one cannot log in
    assert run_command(capsys, '--remove', 'nobody') == (1, None)


@pytest.mark.parametrize('args', [(), ('--help',), ('--link',), ('--if-empty', 'x'), ('a', 'b', 'c'), ('--remove',)])
def test_wrong_use_of_the_command(db, capsys, args):
    assert run_command(capsys, *args) == (1, None)


# ---- migration ----

@contextmanager
def other_database(monkeypatch, db, name):
    """The app and its command use another, empty database"""
    from app import db_pool as module
    from app.config import Config
    name = f"{os.environ['DB_NAME']}_{name}"
    db.execute(f'DROP DATABASE IF EXISTS {name}')
    db.execute(f'CREATE DATABASE {name} CHARACTER SET utf8mb4')
    pool = module.DatabasePool(3, host=Config.DB_HOST, port=Config.DB_PORT, user=Config.DB_USER, password=Config.DB_PASSWORD, database=name)
    with monkeypatch.context() as m:
        m.setattr(Config, 'DB_NAME', name)
        m.setattr(module, 'db_pool', pool)
        try:
            with pool.connection() as conn, conn.cursor() as cursor:
                yield cursor
        finally:
            pool.close_all()
            db.execute(f'DROP DATABASE {name}')


def test_the_command_waits_for_the_tables(db, monkeypatch, capsys):
    from app.migrate import MIGRATIONS, migrate, pending
    with other_database(monkeypatch, db, 'empty') as cursor:
        assert run_command(capsys, '--if-empty') == (3, None)
        assert pending()[0] == '000_base.sql'
        assert migrate() and migrate() == [] and pending() == []
        code, token = run_command(capsys, '--if-empty')
        assert code == 0 and token
        cursor.execute("DELETE FROM schema_migrations WHERE name = '009_accounts.sql'")
        assert run_command(capsys, '--if-empty') == (3, None)
        assert '009_accounts.sql' in {p.name for p in MIGRATIONS.glob('*.sql')}


def test_migration_of_a_used_database(db, monkeypatch, tmp_path):
    from shutil import copy

    from app.migrate import MIGRATIONS, migrate
    for path in MIGRATIONS.glob('00[0-8]_*.sql'):
        copy(path, tmp_path)
    with other_database(monkeypatch, db, 'used') as cursor:
        assert len(migrate(tmp_path)) == 9
        cursor.execute("""INSERT INTO users (id, username, email, password_hash, role_id, created_at) VALUES
                          (1, 'boss', 'b@x.io', 'hash1', 2, NOW()), (2, 'anna', 'a@x.io', 'hash2', 1, NOW())""")
        cursor.execute("""INSERT INTO crawl_log (at, user_id, action) VALUES (NOW(), 1, 'by boss'), (NOW(), NULL, 'by crawler'),
                          (NOW(), 77, 'by somebody gone')""")
        copy(MIGRATIONS / '009_accounts.sql', tmp_path)
        for attempt in range(2):
            assert migrate(tmp_path) == ['009_accounts.sql']
            cursor.execute('SELECT id, username, email, password_hash, role_id, is_active, session_version FROM users ORDER BY id')
            rows = [tuple(r.values()) for r in cursor.fetchall()]
            assert rows[:2] == [(1, 'boss', 'b@x.io', 'hash1', 2, 1, 0), (2, 'anna', 'a@x.io', 'hash2', 1, 1, 0)]
            assert [r[1:] for r in rows[2:]] == [('(deleted)', None, '!', 1, 0, 0)]
            cursor.execute('SELECT actor, area FROM crawl_log ORDER BY id')
            assert [tuple(r.values()) for r in cursor.fetchall()] == [('boss', 'crawler'), (None, 'crawler'), (None, 'crawler')]
            cursor.execute('SELECT id, registration_open FROM install_settings')
            assert list(cursor.fetchall()) == [{'id': 1, 'registration_open': 0}]
            cursor.execute("SHOW INDEX FROM users WHERE Column_name = 'email' AND Non_unique = 0")
            assert cursor.fetchone()
            cursor.execute("DELETE FROM schema_migrations WHERE name = '009_accounts.sql'")  # stopped before being recorded


def test_slow_migrations_are_not_cut_off(db, monkeypatch, tmp_path):
    from app import db_pool as module
    from app.migrate import migrate
    monkeypatch.setattr(module.db_pool, '_connect_args', {**module.db_pool._connect_args, 'read_timeout': 1})
    module.db_pool.close_all()
    (tmp_path / '902_x.sql').write_text('DO SLEEP(2);')
    assert migrate(tmp_path) == ['902_x.sql']
    module.db_pool.close_all()


def test_answers_while_the_database_is_updated(client, anonymous, monkeypatch):
    from app.services.scrape_worker import scrape_worker
    me = client()
    monkeypatch.setattr(scrape_worker, '_started', True)
    monkeypatch.setattr(scrape_worker, 'migrated', threading.Event())
    monkeypatch.setattr(scrape_worker, 'problem', None, raising=False)
    for path in ('/check-auth', '/about', '/admin/users', '/nowhere'):
        answer = me.get(path)
        assert answer.status_code == 503 and answer.json['code'] == 'updating' and 'being updated' in answer.json['error']
        assert answer.json['failed'] is False
    assert anonymous.get('/health/live').status_code == anonymous.get('/health/ready').status_code == 200
    monkeypatch.setattr(scrape_worker, 'problem', 'broken', raising=False)
    answer = me.get('/about').json
    assert answer['failed'] is True and 'failed' in answer['error'] and 'broken' not in str(answer)
    scrape_worker.migrated.set()
    assert me.get('/check-auth').json['authenticated']  # the login is still there
