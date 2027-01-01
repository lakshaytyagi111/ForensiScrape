"""Deleting users: what goes, what stays for others, and that a stop or a hold at any moment does no harm. All names are invented"""
import json
import threading
import time

import pymysql
import pytest

from tests.agent_helpers import add_site
from tests.test_accounts import NEW, SETTINGS_LOCK, at_the_same_time, logged_in, new_client, second_connection, sign_in
from tests.test_agents import ollama, work  # noqa: F401
from tests.test_chat import ask, own, reply, step
from tests.test_crawler import admin, crawler, run, site, start  # noqa: F401
from tests.test_deletion import Stop, hold, new_case, pause, tables
from tests.test_jobs import count, run_next, submit, worker  # noqa: F401
from tests.test_removal import hide, in_background, log, report, restore, state

ID, NAME, NOBODY = 7777, 'maria_k', 99
PAGE = '<title>Shop</title><p>Quokka bread</p>'

# Every column with the number of a user, and whose number is there once the user is deleted. A new one must be added here, and to
# account_model.py: to ACTORS, _hand_over() or _delete_private()
GONE, PLACEHOLDER, HEIR, LOGGED = 'no row', '(deleted)', 'an administrator', 'the number, in a log'
COLUMNS = {
    ('api_keys', 'user_id'): GONE, ('user_settings', 'user_id'): GONE, ('user_gemini_api_keys', 'user_id'): GONE, ('chats', 'user_id'): GONE,
    ('cases', 'user_id'): GONE, ('watches', 'user_id'): GONE, ('setup_links', 'user_id'): GONE, ('user_limits', 'user_id'): GONE,
    ('chat_requests', 'user_id'): GONE, ('site_users', 'user_id'): GONE, ('request_logs', 'user_id'): LOGGED, ('crawl_log', 'user_id'): LOGGED,
    ('scraping_sessions', 'user_id'): PLACEHOLDER, ('scrape_jobs', 'user_id'): PLACEHOLDER, ('crawl_sites', 'approved_by'): HEIR,
    ('agent_runs', 'requested_by'): PLACEHOLDER, ('agent_runs', 'decided_by'): PLACEHOLDER, ('forum_maps', 'approved_by'): PLACEHOLDER,
    ('cases', 'hold_by'): PLACEHOLDER, ('chat_requests', 'decided_by'): PLACEHOLDER, ('setup_links', 'created_by'): PLACEHOLDER,
    ('removed_pages', 'hidden_by'): PLACEHOLDER, ('removed_pages', 'decided_by'): PLACEHOLDER, ('users', 'deletion_by'): PLACEHOLDER}
# Numbers of something else
OTHER_IDS = {'role_id', 'session_id', 'last_session_id', 'site_id', 'from_site_id', 'to_site_id', 'page_id', 'run_id', 'chat_id', 'case_id', 'item_id',
             'watch_id', 'job_id', 'api_key_id'}


def delete(admin, user=ID, confirm=NAME, status=202):
    response = admin.delete(f'/admin/users/{user}', json={} if confirm is None else {'confirm': confirm})
    assert response.status_code == status, response.text
    return response.json


def finish():
    from app.models.account_model import AccountModel
    return AccountModel.finish_deletions()


def user(db, number=ID):
    db.execute('SELECT * FROM users WHERE id = %s', (number,))
    return db.fetchone()


def places(db, number):
    return {key for key in COLUMNS if db.execute(f'SELECT 1 FROM `{key[0]}` WHERE `{key[1]}` = %s LIMIT 1', (number,)) and db.fetchall()}


@pytest.fixture
def world(admin, db, client, work, ollama):
    """A former administrator who is in every table"""
    from app.utils.auth_utils import hash_password
    db.execute("""INSERT INTO users (id, username, email, password_hash, role_id, created_at, is_active)
                  VALUES (%s, %s, 'maria@example.org', %s, 2, NOW(), 1)""", (ID, NAME, hash_password('password1')))

    class World:
        me = client(ID)
        other = client(2)
    World.chat = ask(World.me, 'What do they bake?')
    World.page = own(ID, 'http://a.test/', PAGE)
    World.run = work(step('read_page', World.page), step('answer'), reply('Bread', World.page, 'Quokka bread'))['id']
    World.case = new_case(World.me, World.page)
    assert World.me.post(f'/cases/{World.case}/items', json={'run_id': World.run}).status_code == 200
    World.crawled = own(ID, 'http://crawled.test/', '<p>Crawled</p>')
    World.site = add_site(db, 'crawled.test', category='forum', status='approved')
    db.execute('UPDATE crawl_sites SET approved_by = %s', (ID,))
    db.execute("""INSERT INTO crawl_pages (id, site_id, url, url_hash, depth, status, last_session_id)
                  VALUES (1, %s, 'http://crawled.test/', 'h', 0, 'done', %s)""", (World.site, World.crawled))
    db.execute('INSERT INTO crawl_captures (session_id, page_id) VALUES (%s, 1)', (World.crawled,))
    for job, owner, status_, page in (('done', ID, 'done', World.page), ('reused', 2, 'done', World.page), ('failed', ID, 'failed', None),
                                      ('stopped', ID, 'cancelled', None), ('waiting', ID, 'queued', None), ('busy', ID, 'running', None)):
        db.execute("""INSERT INTO scrape_jobs (id, user_id, url, url_hash, status, session_id, claim_token, run_after, created_at, updated_at)
                      VALUES (%s, %s, 'http://a.test/', SHA2('http://a.test/', 256), %s, %s, %s, NOW() + INTERVAL 1 HOUR, NOW(), NOW())""",
                   (job, owner, status_, page, 'token' if job == 'busy' else None))
    db.execute("UPDATE install_settings SET operator_name = 'Example Lab', operator_contact = 'lab@example.org'")
    db.execute("INSERT INTO api_keys VALUES (70, %s, 'key70', NOW(), NOW() + INTERVAL 9 DAY, 0)", (ID,))
    db.execute('UPDATE scraping_sessions SET api_key_id = 70 WHERE id = %s', (World.page,))
    db.execute("INSERT INTO user_settings (user_id, created_at, updated_at) VALUES (%s, NOW(), NOW())", (ID,))
    db.execute("""INSERT INTO user_gemini_api_keys (user_id, encrypted_api_key, encryption_algorithm, key_hash, key_preview)
                  VALUES (%s, 'e', 'a', 'h', 'p')""", (ID,))
    db.execute("INSERT INTO watches (id, user_id, kind, value, created_at) VALUES (1, %s, 'word', 'bread', NOW())", (ID,))
    db.execute("INSERT INTO alerts (watch_id, session_id, detail, created_at) VALUES (1, %s, 'bread', NOW())", (World.page,))
    db.execute("INSERT INTO setup_links VALUES (%s, REPEAT('a', 32), NOW() + INTERVAL 1 DAY, 1), (2, REPEAT('b', 32), NOW() + INTERVAL 1 DAY, %s)", (ID, ID))
    db.execute("INSERT INTO user_limits VALUES (%s, 'scrapes_per_day', 5)", (ID,))
    db.execute('INSERT INTO site_users VALUES (%s, %s)', (ID, World.site))
    World.request = World.me.post('/chats/requests', json={'kind': 'crawl', 'url': 'http://wish.test/'}).json
    db.execute("INSERT INTO chats (id, user_id, title, created_at, updated_at) VALUES (500, 2, 't', NOW(), NOW())")
    db.execute("""INSERT INTO chat_requests (chat_id, user_id, kind, url, url_hash, origin, status, decided_by, created_at, expires_at)
                  VALUES (500, 2, 'crawl', 'http://x.test/', 'x', 'typed', 'declined', %s, NOW(), NOW())""", (ID,))
    db.execute("""INSERT INTO agent_runs (id, agent, subject, input, requested_by, decided_by, status, created_at)
                  VALUES (900, 'triage', 'x.test', '{}', %s, %s, 'approved', NOW())""", (ID, ID))
    db.execute("INSERT INTO forum_maps (host, software, rules, run_id, approved_by, approved_at) VALUES ('f.test', 'other', '{}', 1, %s, NOW())", (ID,))
    World.kept_case = new_case(World.other)
    hold(World.me, World.kept_case, admin=True)
    World.hidden = own(2, 'http://hidden.test/', '<p>Hidden</p>')
    hide(World.me, World.hidden)
    db.execute("INSERT INTO users (id, username, password_hash, role_id, created_at, is_active, deletion_by) VALUES (8, 'leaving', '!', 1, NOW(), 0, %s)", (ID,))
    db.execute("INSERT INTO request_logs (user_id, endpoint, method, timestamp, status_code) VALUES (%s, 'x', 'GET', NOW(), 200)", (ID,))
    return World


# ---- what goes and what stays ----

def test_every_column_with_a_user_is_known(db):
    """A new table that names a user: say here what stays of it, and do it in account_model.py"""
    db.execute("""SELECT c.TABLE_NAME AS t, c.COLUMN_NAME AS c FROM information_schema.COLUMNS c JOIN information_schema.TABLES t
                  ON t.TABLE_SCHEMA = c.TABLE_SCHEMA AND t.TABLE_NAME = c.TABLE_NAME
                  WHERE c.TABLE_SCHEMA = DATABASE() AND t.TABLE_TYPE = 'BASE TABLE'
                  AND (c.COLUMN_NAME LIKE '%\\_id' OR c.COLUMN_NAME LIKE '%\\_by' OR c.COLUMN_NAME LIKE '%user%')""")
    found = {(row['t'], row['c']) for row in db.fetchall() if row['c'] not in OTHER_IDS}
    assert found - {('users', 'username'), ('request_logs', 'user_agent'), ('install_settings', 'stop_terms_for_users')} == set(COLUMNS)


def numbers(db, number):
    """Columns of any name in which this number is, as a number"""
    db.execute("""SELECT TABLE_NAME AS t, COLUMN_NAME AS c FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                  AND DATA_TYPE IN ('bigint', 'int') AND TABLE_NAME <> 'visible_sessions'""")
    return {(row['t'], row['c']) for row in db.fetchall()
            if db.execute(f"SELECT 1 FROM `{row['t']}` WHERE `{row['c']}` = %s LIMIT 1", (number,)) and db.fetchall()}


def words(db):
    result = {}
    for table in tables(db):
        db.execute(f'SELECT * FROM `{table}`')
        result[table] = json.dumps(db.fetchall(), default=str)
    return result


def test_nothing_of_the_user_stays(admin, db, world):
    assert places(db, ID) == set(COLUMNS)  # else this test would prove nothing
    delete(admin)
    # What belongs to the user alone is gone at once
    assert places(db, ID) == {key for key, left in COLUMNS.items() if left != GONE} | {('api_keys', 'user_id'), ('user_settings', 'user_id')}
    assert finish() == 1 and finish() == 0
    assert numbers(db, ID) == {key for key, left in COLUMNS.items() if left == LOGGED}
    for table, text in words(db).items():
        assert 'maria@' not in text and 'What do they bake' not in text and 'wish.test' not in text, table
        assert NAME not in text or table == 'crawl_log', table
    db.execute('SELECT id, user_id, api_key_id FROM scraping_sessions ORDER BY id')
    owners = {row['id']: row['user_id'] for row in db.fetchall() if row['api_key_id'] is None}
    assert owners == {world.page: NOBODY, world.crawled: 1, world.hidden: 2}
    db.execute('SELECT id, user_id FROM scrape_jobs ORDER BY id')
    assert [tuple(row.values()) for row in db.fetchall()] == [('done', NOBODY), ('reused', 2)]
    assert {places_ for places_ in COLUMNS if COLUMNS[places_] == PLACEHOLDER} <= places(db, NOBODY)
    assert site(db, 'crawled.test')['approved_by'] == 1
    assert log(db, 'users')[-2:] == [f'Ordered the deletion of {NAME}', f'Deleted {NAME}']


def test_others_notice_nothing(admin, db, world, worker, tor):
    delete(admin)
    finish()
    other = world.other
    assert other.get('/scrap/jobs/reused/result').json['data']['html_content']['title'] == 'Shop'
    assert other.get(f'/scrap/my-scraps/{world.page}/http://a.test/').status_code == 200
    assert [p['id'] for p in other.get('/scrap/my-scraps').json['data']] == [world.page]
    assert other.get(f'/cases/{world.kept_case}').json['data']['hold_by'] == '(deleted)'
    # A page is not fetched again, although the one who scraped it is gone
    submit(admin, 'http://a.test/')
    run_next(worker, db)
    assert tor.seen == []
    # What was hidden can still be restored, with the name taken out
    assert admin.get('/admin/removed').json['data']['pages'][0]['decided_by'] == '(deleted)'
    assert restore(admin, world.hidden)['data']['changed'] == 1
    # The name can be given again, to somebody with nothing of the old user
    number = admin.post('/admin/users', json={'username': NAME}).json['data']['id']
    assert number != ID and places(db, number) == {('setup_links', 'user_id'), ('user_settings', 'user_id')}


def test_hidden_versions_stay_together(admin, db, client, world):
    """They are found by who hid them and when"""
    old, new = own(2, 'http://v.test/', '<p>one</p>'), own(2, 'http://v.test/', '<p>two</p>')
    report(world.me, new, 'http://v.test/')
    delete(admin)
    finish()
    assert restore(admin, new)['data']['changed'] == 2 and state(db, old)['state'] == 'kept'


def test_the_crawler_continues(admin, db, crawler, tor):
    """On a site that the deleted administrator approved, also if that happens during a request"""
    db.execute("INSERT INTO users (id, username, password_hash, role_id, created_at) VALUES (%s, %s, 'x', 2, NOW())", (ID, NAME))
    start(admin)
    admin.post('/admin/crawler/sites', json={'urls': ['http://a.test/'], 'respect_robots': False})
    db.execute('UPDATE crawl_sites SET approved_by = %s', (ID,))

    def page():
        if user(db):
            delete(admin)
            assert finish() == 1
        return b'<title>Forum</title><a href="/next">next</a>'
    tor.pages['a.test'] = page
    run(crawler, db, 2)
    assert user(db) is None and site(db)['failures'] == 0
    db.execute('SELECT DISTINCT user_id FROM scraping_sessions')
    assert db.fetchall() in ([{'user_id': 1}], ({'user_id': 1},))


def test_a_scrape_that_is_running(admin, db, client, worker, tor):
    db.execute("INSERT INTO users (id, username, password_hash, role_id, created_at) VALUES (%s, %s, 'x', 1, NOW())", (ID, NAME))
    submit(client(ID), 'http://a.test/')

    def page():
        delete(admin)
        assert finish() == 1
        return PAGE.encode()
    tor.pages['a.test'] = page
    from app.models.job_model import JobModel
    worker.process(JobModel.claim())
    assert user(db) is None and count(db, 'scraping_sessions') == count(db, 'scrape_jobs') == 0


def test_an_answer_that_is_being_written(admin, db, world, work, ollama):
    ask(world.me, 'And now?')
    calls = []

    def remove():
        calls.append(1)
        if len(calls) == 2:
            delete(admin)
            finish()
    ollama.before = remove
    work(step('read_page', world.page), step('answer'), reply('Quokka bread', world.page, 'Quokka bread'))
    assert len(calls) >= 2 and user(db) is None and count(db, 'run_pages') == 0
    left = ''.join(words(db).values())
    assert 'And now' not in left and 'What do they bake' not in left


# ---- the login ----

def test_the_login_ends_at_once(admin, db, world):
    from app.extensions import socketio
    from app.run import app
    me = sign_in(NAME)
    socket, others = (socketio.test_client(app, flask_test_client=c) for c in (me, world.other))
    socket.emit('join_job', 'done')
    assert socket.is_connected() and others.is_connected()
    token = admin.post(f'/admin/users/{ID}/link').json['data']['token']
    assert not socket.is_connected()
    db.execute("UPDATE users SET password_hash = (SELECT p FROM (SELECT password_hash AS p FROM users WHERE id = 2) AS x) WHERE id = %s", (ID,))
    me = sign_in(NAME)
    socket = socketio.test_client(app, flask_test_client=me)
    assert socket.is_connected()

    delete(admin)
    for _ in range(2):  # before and after the rest is done
        assert not logged_in(me) and me.get('/cases').status_code == 401 and not socket.is_connected()
        assert not socketio.test_client(app, flask_test_client=me).is_connected()
        assert new_client().post('/login', json={'username': NAME, 'password': 'password1'}).status_code == 401
        assert new_client().post('/setup', json={'token': token, **NEW}).status_code == 404
        finish()
    assert others.is_connected()


@pytest.mark.parametrize('path, data, table', [
    ('/cases', {'title': 'Late'}, 'cases'), ('/watches', {'kind': 'word', 'value': 'late'}, 'watches'), ('/chats', {'question': 'Late?'}, 'chats'),
    ('/scrap/jobs', {'url': 'http://late.test/'}, 'scrape_jobs'), ('/chats/requests', {'kind': 'scrape', 'url': 'http://late.test/'}, 'chat_requests')])
def test_a_request_that_was_on_the_way(admin, db, client, work, monkeypatch, path, data, table):
    """It passed the login check before the user was deleted, and would leave something that nobody could ever delete"""
    import app.middlewares.auth_required as auth
    db.execute('UPDATE install_settings SET require_blocklist = 0')
    login = auth.UserModel.get_login(2)
    delete(admin, 2, 'user2')
    finish()
    monkeypatch.setattr(auth.UserModel, 'get_login', staticmethod(lambda _: login))
    assert client(2).post(path, json=data).status_code in (401, 403)
    assert count(db, table) == 0


# ---- who may do it, and to whom ----

def test_the_name_must_be_confirmed(admin, db, world):
    before = words(db)
    for confirm in (None, '', NAME.upper(), 'user2'):
        answer = delete(admin, confirm=confirm, status=409)
        assert answer == {'success': False, 'code': 'confirm', 'username': NAME, 'cases': 1, 'chats': 2, 'pages': 2,
                          'error': 'Enter the user name to delete this user for good'}
    for bad in ([], {'confirm': 5}):
        assert admin.delete(f'/admin/users/{ID}', json=bad).status_code == 400
    after = words(db)
    assert {t for t in before if before[t] != after[t]} <= {'request_logs'}


def test_nobody_else(admin, db, world):
    assert world.other.delete(f'/admin/users/{ID}', json={'confirm': NAME}).status_code == 403
    delete(admin, 1, 'user1', 409)
    delete(admin, NOBODY, '(deleted)', 404)
    delete(admin, 12345, 'x', 404)
    assert user(db)['is_active'] and user(db, 1)['is_active']


def test_a_user_who_is_being_deleted_cannot_be_changed(admin, db, world):
    from app.models.account_model import AccountModel
    from app.models.settings_model import Refused
    delete(admin)
    assert [u['deleting'] for u in admin.get('/admin/users').json['data'] if u['id'] in (ID, 2)] == [True, False]
    for method, path, data in (('PUT', '', {'is_active': True}), ('PUT', '', {'role': 'admin'}), ('POST', '/link', {}), ('POST', '/end-sessions', {}),
                               ('PUT', '/limits', {'scrapes_per_day': 5})):
        answer = admin.open(f'/admin/users/{ID}{path}', method=method, json=data)
        assert answer.status_code == 409 and answer.json['code'] == 'deleting', path
    for action in (AccountModel.server_make_admin, AccountModel.server_link, AccountModel.server_remove):
        with pytest.raises(Refused):
            action(NAME)
    assert delete(admin, confirm=None)['data'] == {'deleting': True}  # again: nothing to confirm
    again = admin.post('/admin/users', json={'username': NAME})
    assert again.status_code == 409 and again.json.get('code') != 'operator_missing'
    assert finish() == 1
    delete(admin, status=404)


def test_two_admins_delete_each_other(admin, client, db):
    db.execute('UPDATE users SET role_id = 2 WHERE id = 2')
    other = client(2)
    answers = at_the_same_time(db, SETTINGS_LOCK, lambda: admin.delete('/admin/users/2', json={'confirm': 'user2'}),
                               lambda: other.delete('/admin/users/1', json={'confirm': 'user1'}))
    assert sorted(a.status_code for a in answers) == [202, 403]
    assert finish() == 1
    db.execute('SELECT COUNT(*) AS n FROM users WHERE role_id = 2 AND is_active = 1')
    assert db.fetchone()['n'] == 1


def test_who_gets_the_crawler_if_the_administrator_is_gone_too(admin, db, world):
    """user2 deletes the user, and is deleted before that is finished"""
    db.execute('UPDATE users SET role_id = 2 WHERE id = 2')
    delete(world.other)
    hold(admin, world.kept_case, on=False, admin=True)
    delete(admin, 2, 'user2')
    assert finish() == 2 and site(db, 'crawled.test')['approved_by'] == 1
    db.execute('SELECT DISTINCT user_id FROM scraping_sessions ORDER BY user_id')
    assert [row['user_id'] for row in db.fetchall()] == [1, NOBODY]


# ---- a case on hold ----

def test_a_user_with_a_case_on_hold_stays(admin, db, world):
    hold(world.me, world.case)
    before = words(db)
    for confirm in (None, NAME):
        answer = delete(admin, confirm=confirm, status=409)
        assert answer['code'] == 'on_hold' and answer['cases'] == [world.case] and str(world.case) in answer['error']
    assert finish() == 0
    after = words(db)
    assert {t for t in before if before[t] != after[t]} <= {'request_logs'}
    # Deactivating is possible, and leaves the case as it is
    assert admin.put(f'/admin/users/{ID}', json={'is_active': False}).status_code == 200
    delete(admin, status=409)
    assert after['case_items'] == words(db)['case_items'] and count(db, 'cases') == 2
    hold(admin, world.case, on=False, admin=True)
    delete(admin)
    assert finish() == 1 and count(db, 'cases') == 1


def test_a_hold_that_is_set_before_the_deletion_is_saved(admin, db, world):
    """The deletion waits for it, and then changes nothing"""
    with second_connection(db) as conn:
        conn.begin()
        conn.cursor().execute('UPDATE cases SET hold_at = NOW(), hold_by = 1 WHERE id = %s', (world.case,))
        thread, answer = in_background(lambda: delete(admin, status=409))
        time.sleep(0.4)
        assert not answer
        conn.commit()
        thread.join(15)
    assert answer[0]['code'] == 'on_hold' and user(db)['is_active'] == 1
    assert [i['kind'] for i in world.me.get(f'/cases/{world.case}').json['data']['items']] == ['page', 'answer']


@pytest.mark.parametrize('by_admin', [True, False])
def test_a_hold_while_the_user_is_deleted(admin, db, world, monkeypatch, by_admin):
    """The deletion was first: the hold waits, and finds no case"""
    from app.models import account_model
    paused = pause(monkeypatch, account_model, '_delete_private')
    deleting, deleted = in_background(lambda: delete(admin))
    assert paused.reached.wait(10)
    who = admin if by_admin else world.me
    holding, held = in_background(lambda: who.put(f"{'/admin' if by_admin else ''}/cases/{world.case}/hold", json={'on': True}).status_code)
    time.sleep(0.4)
    assert not held
    paused.go.set()
    deleting.join(15), holding.join(15)
    assert deleted and held == [404] and count(db, 'cases') == 1 and finish() == 1


# ---- a stop in the middle ----

def test_a_stop_at_any_moment(admin, db, world, monkeypatch):
    """Before each single query. The decision is made whole or not at all, and the next start does the rest. No login in between"""
    real, left, here = pymysql.cursors.DictCursor.execute, [0], threading.get_ident()

    def execute(cursor, *args):
        if threading.get_ident() == here:  # not the thread that writes the request log
            left[0] -= 1
            if left[0] == 0:
                raise Stop()
        return real(cursor, *args)

    def until_done(action):
        stopped = 0
        while True:
            with monkeypatch.context() as patch:
                left[0] = stopped + 1
                patch.setattr(pymysql.cursors.DictCursor, 'execute', execute)
                try:
                    return action(), stopped
                except Stop:
                    stopped += 1
            yield_check()

    from app.models.account_model import AccountModel
    from app.models.user_model import UserModel
    actor, whole = UserModel.get_login(1), words(db)

    def yield_check():
        assert user(db)['is_active'] and words(db) == whole
    _, stopped = until_done(lambda: AccountModel.delete(actor, ID, NAME))
    assert stopped > 15

    def yield_check():
        row = user(db)
        assert row['is_active'] == 0 and row['deletion_at'] and row['password_hash'] == '!' and not logged_in(world.me)
        assert world.other.get(f'/scrap/my-scraps/{world.page}/http://a.test/').status_code == 200
        assert count(db, 'scraping_sessions') == 3
    done, stopped = until_done(finish)
    assert done == 1 and stopped > 25 and numbers(db, ID) == {key for key, left_ in COLUMNS.items() if left_ == LOGGED}


def test_many_pages(admin, db, world, monkeypatch):
    """In steps, and only for a few seconds at a time"""
    from app.models import account_model
    monkeypatch.setattr(account_model, 'MOVED_AT_ONCE', 2)
    for i in range(5):
        own(ID, f'http://p{i}.test/', f'<p>{i}</p>')
    delete(admin)
    assert account_model.AccountModel.finish_deletions(seconds=0) == 0 and user(db)
    assert finish() == 1 and count(db, 'scraping_sessions') == 8


def test_one_user_who_fails_does_not_stop_the_others(admin, db, world, monkeypatch, caplog):
    from app.models import account_model
    real = account_model._hand_over

    def fails(number):
        if number == ID:
            raise ValueError(NAME)
        return real(number)
    delete(admin)
    db.execute("INSERT INTO users (id, username, password_hash, role_id, created_at, is_active, deletion_at) VALUES (9, 'next', '!', 1, NOW(), 0, NOW())")
    monkeypatch.setattr(account_model, '_hand_over', fails)
    assert finish() == 1 and user(db) and f'User {ID}' in caplog.text and NAME not in caplog.text
    monkeypatch.undo()
    assert finish() == 1
