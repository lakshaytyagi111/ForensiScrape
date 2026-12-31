"""Limits per user: what counts, who may change them, and simultaneous requests"""
import threading
import time

import gevent
import pytest

from app.config import Config
from app.errors import LimitReached, QueueFull, ScrapeFailed, TorUnavailable
from app.models.settings_model import LIMITS
from tests.test_accounts import SETTINGS_LOCK, admin, at_the_same_time, sign_in  # noqa: F401
from tests.test_jobs import count, run_next, submit, worker  # noqa: F401

USER_LOCK = 'SELECT id FROM users WHERE id = 1 FOR UPDATE'


def defaults(db, **values):
    db.execute(f"UPDATE install_settings SET {', '.join(f'{name} = %s' for name in values)}", tuple(values.values()))


def own(db, user_id=1, **values):
    for name, value in values.items():
        db.execute('REPLACE INTO user_limits VALUES (%s, %s, %s)', (user_id, name, value))


def past_scrapes(db, *ages, user_id=1, counted=1, status='done'):
    """ages: SQL for the time of creation"""
    db.execute('SELECT COUNT(*) AS n FROM scrape_jobs')
    start = db.fetchone()['n']
    for number, age in enumerate(ages, start):
        db.execute(f"""INSERT INTO scrape_jobs (id, user_id, url, url_hash, status, counted, run_after, created_at, updated_at)
                       VALUES (%s, %s, 'u', %s, %s, %s, NOW(), {age}, NOW())""", (f'p{number}', user_id, f'p{number}', status, counted))


def scrape(client, url='http://new.test/'):
    return client.post('/scrap/jobs', json={'url': url})


def usage(client):
    response = client.get('/limits')
    assert response.status_code == 200, response.text
    return {row['name']: row for row in response.json['data']}


def used(client):
    return usage(client)['scrapes_per_day']['used']


def minutes(n):
    return f'NOW() - INTERVAL {n} MINUTE'


# ---- what a refusal says ----

def test_the_day(client, db):
    me = client()
    defaults(db, scrapes_per_day=2, scrapes_per_hour=None)
    past_scrapes(db, 'CURDATE()', 'CURDATE() - INTERVAL 1 SECOND')  # today, and just before midnight
    assert scrape(me).status_code == 202
    refused = scrape(me, 'http://more.test/')
    db.execute('SELECT UNIX_TIMESTAMP(CURDATE() + INTERVAL 1 DAY) AS midnight, UNIX_TIMESTAMP() AS now')
    clock = db.fetchone()
    assert refused.status_code == 429 and refused.json == {
        'success': False, 'error': 'You have reached your limit of 2 scrapes a day', 'code': 'limit_scrapes_per_day',
        'name': 'scrapes_per_day', 'limit': 2, 'used': 2, 'reset_at': clock['midnight']}
    assert 0 <= int(refused.headers['Retry-After']) - (clock['midnight'] - clock['now']) <= 10
    assert usage(me)['scrapes_per_day'] == {'name': 'scrapes_per_day', 'limit': 2, 'used': 2, 'reset_at': clock['midnight'], 'own': 'default'}
    assert scrape(client(2)).status_code == 202  # counted per user


def test_the_hour(client, db):
    me = client()
    defaults(db, scrapes_per_hour=2, scrapes_per_day=None)
    past_scrapes(db, minutes(61), minutes(59))
    assert usage(me)['scrapes_per_hour']['used'] == 1 and usage(me)['scrapes_per_hour']['reset_at'] is None
    past_scrapes(db, minutes(20))
    refused = scrape(me)
    assert refused.status_code == 429 and refused.json['code'] == 'limit_scrapes_per_hour' and refused.json['used'] == 2
    assert abs(refused.json['reset_at'] - time.time() - 60) < 20  # when the older of the two is an hour old
    assert 40 < int(refused.headers['Retry-After']) <= 61
    # After lowering the limit below the use, both must be an hour old
    defaults(db, scrapes_per_hour=1)
    refused = scrape(me)
    assert (refused.json['limit'], refused.json['used']) == (1, 2) and abs(refused.json['reset_at'] - time.time() - 40 * 60) < 20
    assert refused.json['error'] == 'You have reached your limit of 1 scrape an hour'


def test_scrapes_in_progress(client, worker, db):
    me = client()
    first = submit(me, 'http://a.test/')
    for number in range(4):
        submit(me, f'http://s{number}.test/')
    refused = scrape(me)
    assert refused.status_code == 429 and refused.headers['Retry-After'] == '30' and refused.json == {
        'success': False, 'error': 'You can have 5 scrapes in progress. Wait for one to finish', 'code': 'limit_active_scrapes',
        'name': 'active_scrapes', 'limit': 5, 'used': 5, 'reset_at': None}
    assert submit(me, 'http://a.test/') == first  # the same job, so nothing new
    run_next(worker, db)
    assert scrape(me).status_code == 202


def test_the_longest_wait_is_reported(client, db):
    me = client()
    defaults(db, scrapes_per_hour=1, scrapes_per_day=1, active_scrapes=1)
    past_scrapes(db, 'NOW()', status='queued')
    db.execute('SELECT CURDATE() + INTERVAL 1 DAY > NOW() + INTERVAL 1 HOUR AS early')
    expected = 'limit_scrapes_per_day' if db.fetchone()['early'] else 'limit_scrapes_per_hour'
    assert scrape(me).json['code'] == expected


def test_full_installation(client, db, monkeypatch):
    submit(client(2), 'http://a.test/')
    monkeypatch.setattr(Config, 'MAX_ACTIVE_JOBS', 1)
    refused = scrape(client())
    assert refused.status_code == 429 and refused.headers['Retry-After'] == '60'
    assert refused.json == {'success': False, 'error': 'The system is busy. Try again in a few minutes', 'code': 'queue_full'}


# ---- defaults and exceptions ----

@pytest.mark.parametrize('default, exception, allowed', [
    (2, 'none', 2), (None, 'none', 9), (0, 'none', 0), (2, 4, 4), (4, 2, 2), (2, None, 9), (0, 3, 3), (3, 0, 0), (None, 1, 1)])
@pytest.mark.parametrize('name', ['scrapes_per_hour', 'scrapes_per_day'])
def test_an_exception_replaces_the_default(client, db, name, default, exception, allowed):
    defaults(db, scrapes_per_hour=None, scrapes_per_day=None, active_scrapes=None)
    defaults(db, **{name: default})
    if exception != 'none':
        own(db, **{name: exception})
    me = client()
    codes = [scrape(me, f'http://s{i}.test/').status_code for i in range(9)]
    assert codes == [202] * allowed + [429 if allowed else 403] * (9 - allowed)


def test_not_allowed_at_all(client, db):
    me = client()
    own(db, active_scrapes=0)
    refused = scrape(me)
    assert refused.status_code == 403 and 'Retry-After' not in refused.headers and refused.json == {
        'success': False, 'error': 'Your account may not start scrapes. An administrator can change this', 'code': 'not_allowed',
        'name': 'active_scrapes', 'limit': 0, 'used': 0, 'reset_at': None}
    assert usage(me)['active_scrapes'] == {'name': 'active_scrapes', 'limit': 0, 'used': 0, 'reset_at': None, 'own': 0}


@pytest.mark.parametrize('limit', [None, 1000])
def test_the_server_has_the_last_word(client, db, monkeypatch, limit):
    monkeypatch.setattr(Config, 'MAX_ACTIVE_JOBS_PER_USER', 2)
    own(db, active_scrapes=limit)
    me = client()
    assert [scrape(me, f'http://s{i}.test/').status_code for i in range(3)] == [202, 202, 429]
    shown = usage(me)['active_scrapes']
    assert shown['limit'] == 2 and shown['own'] == (limit or 'unlimited')


# ---- simultaneous requests ----

def test_simultaneous_requests_of_two_logins(client, db):
    defaults(db, scrapes_per_day=5, active_scrapes=None)
    sessions = [sign_in('user1'), sign_in('user1')]
    answers = at_the_same_time(db, USER_LOCK, *[lambda i=i: scrape(sessions[i % 2], f'http://s{i}.test/').status_code for i in range(8)])
    assert sorted(answers) == [202] * 5 + [429] * 3 and count(db, 'scrape_jobs') == 5


@pytest.mark.parametrize('name', ['scrapes_per_hour', 'scrapes_per_day', 'active_scrapes'])
def test_twenty_at_once(client, db, name):
    from app.models.job_model import JobModel
    defaults(db, **{'scrapes_per_hour': None, 'scrapes_per_day': None, 'active_scrapes': None, name: 5})
    results, start = [], threading.Event()

    def create(number):
        start.wait()
        try:
            results.append(JobModel.create(1, f'http://s{number}.test/'))
        except LimitReached as e:
            results.append(e.name)
    jobs = [gevent.spawn(create, i) for i in range(20)]
    gevent.sleep(0.05)
    start.set()
    gevent.joinall(jobs, raise_error=True)
    assert results.count(name) == 15 and count(db, 'scrape_jobs') == 5


def test_a_scrape_in_the_transaction_of_the_caller(client, db):
    """As the chat will do it: what the caller does afterwards belongs to the scrape"""
    from app.db_pool import transaction
    from app.models.job_model import JobModel
    with pytest.raises(ZeroDivisionError), transaction() as conn, conn.cursor() as cursor:
        assert JobModel.create(1, 'http://a.test/', cursor=cursor)
        1 / 0
    assert count(db, 'scrape_jobs') == 0
    defaults(db, scrapes_per_day=1)
    with transaction() as conn, conn.cursor() as cursor:
        JobModel.create(1, 'http://a.test/', cursor=cursor)
    with pytest.raises(LimitReached), transaction() as conn, conn.cursor() as cursor:
        JobModel.create(1, 'http://b.test/', cursor=cursor)
    assert count(db, 'scrape_jobs') == 1


# ---- what counts ----

def test_a_result_from_an_earlier_scrape_is_free(client, worker, db):
    me = client()
    submit(client(2))
    run_next(worker, db)
    submit(me)
    assert used(me) == 1  # until it turns out to be free
    run_next(worker, db)
    assert used(me) == 0 and used(client(2)) == 1
    submit(me, force_refresh=True)
    run_next(worker, db)
    assert used(me) == 1


def test_attempts_count_once(client, worker, db, tor):
    me = client()
    tor.pages['shop.test'] = b'HTTP/1.1 503 N\r\nConnection: close\r\n\r\n'
    submit(me)
    for _ in range(Config.JOB_MAX_ATTEMPTS):
        run_next(worker, db)
    assert used(me) == 1  # and a failure counts, because the site was contacted


def test_blocked_before_and_after_the_first_contact(client, worker, db, tor, monkeypatch):
    from app.utils.tor_manager import TorConnectionManager

    def refuse(url):
        if 'bad' in url:
            raise ScrapeFailed('This site is on the list')
    monkeypatch.setattr(TorConnectionManager, 'refuse', staticmethod(refuse))
    me = client()
    submit(me, 'http://bad.test/')
    run_next(worker, db)
    assert used(me) == 0 and not tor.seen
    tor.pages['ok.test'] = b'HTTP/1.1 302 F\r\nLocation: http://bad.test/\r\nConnection: close\r\n\r\n'
    submit(me, 'http://ok.test/')
    run_next(worker, db)
    assert used(me) == 1
    # Blocked between two attempts: the first one did contact the site
    tor.pages['turns.test'] = b'HTTP/1.1 503 N\r\nConnection: close\r\n\r\n'
    submit(me, 'http://turns.test/')
    run_next(worker, db)
    monkeypatch.setattr(TorConnectionManager, 'refuse', staticmethod(lambda url: refuse('bad')))
    run_next(worker, db)
    db.execute("SELECT COUNT(*) AS n FROM scrape_jobs WHERE status = 'failed'")
    assert db.fetchone()['n'] == 3 and used(me) == 2


@pytest.mark.parametrize('contacted, expected', [(False, 0), (True, 1)])
def test_tor_down_until_the_end(client, worker, db, tor, manager, monkeypatch, contacted, expected):
    from app.utils.tor_manager import TorConnectionManager

    def down(url):
        raise TorUnavailable()
    me = client()
    submit(me)
    if contacted:
        tor.pages['shop.test'] = b'HTTP/1.1 503 N\r\nConnection: close\r\n\r\n'
        run_next(worker, db)
    monkeypatch.setattr(manager, 'fetch_data', down)
    run_next(worker, db)
    assert used(me) == 1  # still waiting
    monkeypatch.setattr(Config, 'TOR_WAIT_SECONDS', 0)
    monkeypatch.setattr(TorConnectionManager, 'down_since', time.time() - 5)
    run_next(worker, db)
    db.execute('SELECT status FROM scrape_jobs')
    assert db.fetchone()['status'] == 'failed' and used(me) == expected


def test_the_crawler_never_counts(admin, db):
    from tests.agent_helpers import save
    save('http://crawled.test/', '<p>x</p>')  # belongs to user 1, but is no scrape
    assert used(admin) == 0


# ---- questions ----

def ask(client, chat=None):
    return client.post(f'/chats/{chat}/questions' if chat else '/chats', json={'question': 'What do I have?'})


def test_questions(client, db):
    db.execute('UPDATE agent_settings SET enabled = 1')
    defaults(db, questions_per_day=2)
    me = client()
    for _ in range(2):
        chat = ask(me).json['data']['id']
        assert me.post(f'/chats/{chat}/stop').status_code == 200
        assert me.delete(f'/chats/{chat}').status_code == 200  # gives nothing back
    refused = ask(me)
    assert refused.status_code == 429 and int(refused.headers['Retry-After']) > 0
    assert {k: refused.json[k] for k in ('error', 'code', 'limit', 'used')} == {
        'error': 'You have reached your limit of 2 questions a day', 'code': 'limit_questions_per_day', 'limit': 2, 'used': 2}
    assert usage(me)['questions_per_day']['used'] == 2 and count(db, 'chats') == 0
    db.execute('UPDATE users SET questions_day = CURDATE() - INTERVAL 1 DAY WHERE id = 1')  # midnight passes
    assert usage(me)['questions_per_day']['used'] == 0
    assert ask(me).status_code == 202 and usage(me)['questions_per_day']['used'] == 1
    own(db, 2, questions_per_day=0)
    assert ask(client(2)).status_code == 403 and ask(client(2)).json['code'] == 'not_allowed'


def test_a_refused_question_does_not_count(client, db):
    me = client()
    assert ask(me).status_code == 503  # switched off
    db.execute('UPDATE agent_settings SET enabled = 1')
    chat = ask(me).json['data']['id']
    assert ask(me, chat).status_code == 409 and ask(client(2), chat).status_code == 404
    assert usage(me)['questions_per_day']['used'] == 1 and usage(client(2))['questions_per_day']['used'] == 0


def test_simultaneous_questions(client, db):
    db.execute('UPDATE agent_settings SET enabled = 1')
    defaults(db, questions_per_day=1)
    me = client()
    answers = at_the_same_time(db, USER_LOCK, *[lambda: ask(client()).status_code] * 4)
    assert sorted(answers) == [202, 429, 429, 429] and usage(me)['questions_per_day']['used'] == 1


# ---- administrators ----

def user2(admin):
    return {row['name']: row for row in next(u for u in admin.get('/admin/users').json['data'] if u['id'] == 2)['limits']}


def test_an_admin_sets_exceptions(admin, client, db):
    past_scrapes(db, 'NOW()', user_id=2)
    answer = admin.put('/admin/users/2/limits', json={'scrapes_per_day': 1, 'active_scrapes': 'unlimited'})
    assert answer.status_code == 200
    assert answer.json['data'] == client(2).get('/limits').json['data']
    assert [row['name'] for row in answer.json['data']] == list(LIMITS)
    shown = user2(admin)
    assert shown['scrapes_per_day'] == {'name': 'scrapes_per_day', 'limit': 1, 'used': 1, 'own': 1}
    assert shown['active_scrapes'] == {'name': 'active_scrapes', 'limit': 50, 'used': 0, 'own': 'unlimited'}
    assert shown['scrapes_per_hour'] == {'name': 'scrapes_per_hour', 'limit': 60, 'used': 1, 'own': 'default'}
    assert scrape(client(2)).status_code == 429 and scrape(admin).status_code == 202

    # The same again changes nothing, and default removes the exception
    assert admin.put('/admin/users/2/limits', json={'scrapes_per_day': 1}).status_code == 200
    assert admin.put('/admin/users/2/limits', json={'scrapes_per_day': 'default', 'scrapes_per_hour': 'default'}).status_code == 200
    assert user2(admin)['scrapes_per_day']['limit'] == 300 and scrape(client(2)).status_code == 202
    db.execute("SELECT actor, action FROM crawl_log WHERE area = 'users' ORDER BY id")
    assert [tuple(r.values()) for r in db.fetchall()] == [
        ('user1', 'Changed limits of user2: active_scrapes = unlimited, scrapes_per_day = 1'),
        ('user1', 'Changed limits of user2: scrapes_per_day = default')]


@pytest.mark.parametrize('bad', [
    {}, [], {'scrapes': 1}, {'scrapes_per_day': -1}, {'scrapes_per_day': 100001}, {'scrapes_per_day': True}, {'scrapes_per_day': 1.5},
    {'scrapes_per_day': '5'}, {'scrapes_per_day': None}, {'scrapes_per_day': [1]}, {'scrapes_per_day': 5, 'active_scrapes': 'many'}])
def test_bad_limits_change_nothing(admin, db, bad):
    assert admin.put('/admin/users/2/limits', json=bad).status_code == 400
    if bad:
        assert admin.put('/admin/settings', json=bad).status_code == 400
    assert count(db, 'user_limits') == 0 and count(db, 'crawl_log') == 0


def test_only_admins_change_limits(client, admin, db):
    from app.run import app
    for path, code in (('/admin/users/2/limits', 403), ('/admin/settings', 403)):
        assert client(2).put(path, json={'scrapes_per_day': 5}).status_code == code
        assert app.test_client().put(path, json={'scrapes_per_day': 5}).status_code == 401
    assert app.test_client().get('/limits').status_code == 401
    for unknown in (99, 12345):  # 99 is the owner of the pages of deleted users
        assert admin.put(f'/admin/users/{unknown}/limits', json={'scrapes_per_day': 5}).status_code == 404
    assert count(db, 'user_limits') == 0


def test_defaults_are_settings(admin, client, db):
    before = admin.get('/admin/settings').json['data']
    assert {k: before[k] for k in (*LIMITS, 'active_scrapes_ceiling')} == {
        'scrapes_per_hour': 60, 'scrapes_per_day': 300, 'active_scrapes': 5, 'questions_per_day': 200, 'active_scrapes_ceiling': 50}
    answer = admin.put('/admin/settings', json={'scrapes_per_day': 0, 'scrapes_per_hour': 'unlimited', 'purpose': 'Research'})
    assert answer.status_code == 200 and answer.json['data'] == {**before, 'scrapes_per_day': 0, 'scrapes_per_hour': 'unlimited', 'purpose': 'Research'}
    assert scrape(client(2)).status_code == 403  # at once
    assert admin.put('/admin/settings', json={'scrapes_per_hour': 'unlimited'}).status_code == 200  # nothing changes
    assert admin.put('/admin/settings', json={'scrapes_per_day': 'default'}).status_code == 400  # it is the default
    assert admin.put('/admin/settings', json={'active_scrapes_ceiling': 5}).status_code == 400
    assert not set(LIMITS) & set(client(2).get('/about').json['data'])
    db.execute("SELECT action FROM crawl_log WHERE area = 'settings'")
    assert [r['action'] for r in db.fetchall()] == ['Changed settings: scrapes_per_hour = unlimited, scrapes_per_day = 0, purpose']


def test_lowering_a_limit_keeps_running_work(admin, client, worker, db):
    other = client(2)
    jobs = [submit(other, f'http://s{i}.test/') for i in range(3)]
    assert admin.put('/admin/users/2/limits', json={'active_scrapes': 1, 'scrapes_per_day': 1}).status_code == 200
    assert scrape(other).status_code == 429
    for _ in jobs:
        run_next(worker, db)
    assert [other.get(f'/scrap/jobs/{job}').json['data']['status'] for job in jobs] == ['done'] * 3


def test_an_admin_cannot_lock_themselves_out(admin):
    assert admin.put('/admin/users/1/limits', json=dict.fromkeys(LIMITS, 0)).status_code == 200  # administrators are not exempt
    assert scrape(admin).status_code == 403
    assert admin.get('/admin/settings').status_code == admin.get('/admin/users').status_code == 200
    assert admin.put('/admin/users/1/limits', json=dict.fromkeys(LIMITS, 'default')).status_code == 200
    assert scrape(admin).status_code == 202


def test_an_admin_who_was_just_removed_changes_nothing(admin, client, db):
    """Two administrators at the same moment: one takes the role of the other, who sets a limit"""
    db.execute('UPDATE users SET role_id = 2 WHERE id = 2')
    other = client(2)
    first, second = at_the_same_time(
        db, SETTINGS_LOCK, lambda: admin.put('/admin/users/2', json={'role': 'user'}).status_code,
        lambda: other.put('/admin/users/2/limits', json={'scrapes_per_day': 'unlimited'}).status_code)
    assert first == 200 and second in (200, 403)
    db.execute('SELECT action FROM crawl_log ORDER BY id')
    assert len(db.fetchall()) == (2 if second == 200 else 1) and count(db, 'user_limits') == (second == 200)
