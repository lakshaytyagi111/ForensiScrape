"""Alerts: failed scrapes of the user, and problems of the system"""
import threading
import time
from types import SimpleNamespace

import gevent
import pytest
import requests

from app.config import Config
from app.errors import DatabaseUnavailable, LimitReached, TorUnavailable
from app.utils.tor_manager import TorConnectionManager
from tests.test_jobs import count, run_next, status, submit, worker  # noqa: F401

NOT_FOUND = b'HTTP/1.1 404 N\r\nConnection: close\r\n\r\n'


@pytest.fixture
def admin(client, db):
    db.execute('UPDATE users SET role_id = 2 WHERE id = 1')
    return client(1)


@pytest.fixture(autouse=True)
def quiet():
    from app.services.orchestrator import orchestrator
    yield
    orchestrator.problem = None
    TorConnectionManager.down_since = None


def alerts(client):
    response = client.get('/alerts')
    assert response.status_code == 200, response.text
    return response.json['data']


def keys(client):
    return [a['key'] for a in alerts(client)['system']]


def fail(client, worker, db, tor, url='http://gone.test/'):
    tor.pages[url.split('/')[2]] = NOT_FOUND
    job = submit(client, url)
    run_next(worker, db)
    return job


# ---- failed scrapes ----

def test_a_failure_is_shown_to_its_owner_only(client, worker, db, tor):
    me, other = client(1), client(2)
    assert alerts(me) == {'system': [], 'jobs': [], 'job_count': 0, 'watches': 0, 'requests': [], 'to_decide': None}
    job = fail(me, worker, db, tor)
    shown = alerts(me)
    assert shown['job_count'] == 1 and shown['jobs'] == [{
        'id': job, 'url': 'http://gone.test/', 'message': 'The site answered with HTTP 404', 'failed_at': shown['jobs'][0]['failed_at']}]
    assert abs(shown['jobs'][0]['failed_at'] - time.time()) < 60
    assert alerts(other)['jobs'] == [] and alerts(other)['job_count'] == 0
    # Naming the job of somebody else changes nothing and tells nothing
    assert other.post('/alerts/jobs/seen', json={'ids': [job]}).json == other.post('/alerts/jobs/seen', json={'ids': ['x']}).json
    assert alerts(me)['job_count'] == 1
    assert me.post('/alerts/jobs/seen', json={'ids': [job, 'x']}).status_code == 200
    assert alerts(me)['jobs'] == [] and alerts(me)['job_count'] == 0


def test_an_administrator_does_not_see_failures_of_users(admin, client, worker, db, tor):
    fail(client(2), worker, db, tor)
    assert alerts(admin)['jobs'] == [] and alerts(admin)['job_count'] == 0


def test_only_listed_failures_are_marked(client, worker, db, tor):
    me = client()
    first = fail(me, worker, db, tor, 'http://a.test/')
    second = fail(me, worker, db, tor, 'http://b.test/')  # arrives while the list is open
    me.post('/alerts/jobs/seen', json={'ids': [first]})
    assert [j['id'] for j in alerts(me)['jobs']] == [second]


def test_trying_again_clears_the_failure(client, worker, db, tor):
    me, other = client(1), client(2)
    fail(me, worker, db, tor)
    fail(other, worker, db, tor)
    fail(me, worker, db, tor, 'http://b.test/')
    again = submit(me, 'http://gone.test/')
    assert [j['url'] for j in alerts(me)['jobs']] == ['http://b.test/'] and alerts(other)['job_count'] == 1
    run_next(worker, db)
    assert [j['id'] for j in alerts(me)['jobs'] if j['url'] == 'http://gone.test/'] == [again]  # one per address
    db.execute('SELECT SUM(failure_seen = 0) AS n FROM scrape_jobs WHERE user_id = 1')
    assert db.fetchone()['n'] == 2


def test_a_refused_attempt_keeps_the_failure(client, worker, db, tor):
    me = client()
    fail(me, worker, db, tor)
    db.execute('UPDATE install_settings SET scrapes_per_day = 1')
    assert me.post('/scrap/jobs', json={'url': 'http://gone.test/'}).status_code == 429
    assert alerts(me)['job_count'] == 1


def test_a_waiting_or_finished_scrape_is_no_failure(client, worker, db, tor):
    me = client()
    tor.pages['busy.test'] = b'HTTP/1.1 503 N\r\nConnection: close\r\n\r\n'
    job = submit(me, 'http://busy.test/')
    for attempt in range(Config.JOB_MAX_ATTEMPTS):
        assert alerts(me)['job_count'] == 0
        run_next(worker, db)
    assert [j['id'] for j in alerts(me)['jobs']] == [job]
    submit(me, 'http://fine.test/')
    run_next(worker, db)
    assert alerts(me)['job_count'] == 1


def test_a_scrape_given_up_after_crashes_is_shown(client, db):
    from app.models.job_model import JobModel
    me = client()
    job = submit(me)
    for _ in range(Config.JOB_MAX_ATTEMPTS):
        assert alerts(me)['job_count'] == 0
        assert JobModel.claim()
        db.execute('UPDATE scrape_jobs SET lease_until = NOW() - INTERVAL 1 SECOND')
        JobModel.recover_crashed()
    assert [j['id'] for j in alerts(me)['jobs']] == [job]


def insert_failures(db, number, seen):
    db.executemany(f"""INSERT INTO scrape_jobs (id, user_id, api_key_id, url, url_hash, status, message, run_after, created_at, updated_at{', failure_seen' if seen is not None else ''})
                       VALUES (%s, 1, 1, 'http://a.test/', %s, 'failed', 'x', NOW(), NOW(), NOW(){f', {seen}' if seen is not None else ''})""",
                   [(f'j{i}', i) for i in range(number)])


def test_failures_from_before_this_feature_stay_quiet(client, db):
    insert_failures(db, 3, None)
    assert alerts(client())['job_count'] == 0


def test_the_list_is_limited_but_counted_in_full(client, db):
    insert_failures(db, 45, 0)
    shown = alerts(client())
    assert len(shown['jobs']) == 20 and shown['job_count'] == 45


@pytest.mark.parametrize('data', [None, [], {}, {'ids': []}, {'ids': 'abc'}, {'ids': [1]}, {'ids': [None]}, {'ids': ['']}, {'ids': ['a' * 33]},
                                  {'ids': [['a']]}, {'ids': [str(i) for i in range(51)]}])
def test_bad_requests(client, db, data):
    assert client().post('/alerts/jobs/seen', json=data).status_code == 400


def test_alerts_need_a_login(db):
    from app.run import app
    assert app.test_client().get('/alerts').status_code == 401
    assert app.test_client().post('/alerts/jobs/seen', json={'ids': ['a']}).status_code == 401


def test_watches_are_counted(client, db):
    from tests.test_chat import own
    page = own(1, 'http://a.test/', '<p>x</p>')
    db.execute("INSERT INTO watches (id, user_id, kind, value, created_at) VALUES (1, 1, 'word', 'bread', NOW()), (2, 2, 'word', 'bread', NOW())")
    db.execute("INSERT INTO alerts (watch_id, session_id, detail, created_at) VALUES (1, %s, 'x', NOW())", (page,))
    assert alerts(client(1))['watches'] == 1 and alerts(client(2))['watches'] == 0


# ---- Tor ----

def test_a_site_that_does_not_answer_is_not_a_tor_outage(client, worker, db, tor, manager, monkeypatch):
    def broken(*args, **options):
        raise requests.exceptions.ConnectionError('no answer from this site')
    me = client()
    real = manager._new_session

    def session_without_answers():
        session = real()
        session.get = broken
        return session
    job = submit(me, 'http://offline.test/')
    monkeypatch.setattr(manager, '_new_session', session_without_answers)
    monkeypatch.setattr(TorConnectionManager, '_check_exit', lambda self: True)  # Tor itself works
    manager.new_circuit()
    for _ in range(Config.JOB_MAX_ATTEMPTS):
        run_next(worker, db)
        assert not manager.connection_established and TorConnectionManager.down_since is None
        monkeypatch.setattr(time, 'time', lambda now=time.time(): now + 3600)  # nor later
        assert keys(me) == []
        monkeypatch.undo()
        monkeypatch.setattr(manager, '_new_session', session_without_answers)
        monkeypatch.setattr(TorConnectionManager, '_check_exit', lambda self: True)
    assert status(me, job)['status'] == 'failed' and [j['id'] for j in alerts(me)['jobs']] == [job]
    worker.check_tor()
    assert TorConnectionManager.down_since is None and keys(me) == []


def test_a_dead_proxy_is_shown_to_everybody_and_clears_by_itself(client, worker, db, manager, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(manager, 'proxy_listening', lambda: False)
        worker.check_tor()
        since = TorConnectionManager.down_since
        assert since and keys(client(1)) == []  # a short hiccup is nobody's concern
        m.setattr(TorConnectionManager, 'down_since', since - 31)
        worker.check_tor()
        for user in (1, 2):
            assert alerts(client(user))['system'] == [
                {'key': 'tor_down', 'message': 'Tor is not available. Scrapes wait until it works again', 'since': int(since - 31)}]
    TorConnectionManager.down_since = since - 31
    monkeypatch.setattr(manager, '_check_exit', lambda: True)
    worker.check_tor()
    assert keys(client(1)) == []


# ---- for administrators ----

def test_problems_of_the_system_are_for_administrators(admin, client, db):
    from app.services.orchestrator import orchestrator
    db.execute("""INSERT INTO crawl_sites (host, start_url, status, status_reason, created_at) VALUES
                  ('a.test', 'http://a.test/', 'paused', 'Paused after 10 failures in a row', NOW()), ('b.test', 'http://b.test/', 'paused', NULL, NOW()),
                  ('c.test', 'http://c.test/', 'approved', 'Paused after 10 failures in a row', NOW())""")
    db.execute("INSERT INTO blocked_hosts (host_md5) VALUES (UNHEX(MD5('x.onion')))")  # else that is a problem too
    orchestrator.problem = 'Ollama does not answer'
    assert keys(admin) == ['crawler_paused']  # the agents are switched off
    db.execute('UPDATE agent_settings SET enabled = 1')
    shown = alerts(admin)['system']
    assert [a['key'] for a in shown] == ['crawler_paused', 'agents'] and shown[0]['message'].startswith('1 site was paused')
    assert 'a.test' not in str(shown) and shown[1]['message'] == 'Ollama does not answer'
    assert keys(client(2)) == []
    db.execute('UPDATE users SET role_id = 1 WHERE id = 1')  # from the next request on
    assert keys(client(1)) == []


def test_the_worker_names_a_failed_update(worker, monkeypatch):
    def fails(error):
        def migrate():
            raise error
        return migrate
    monkeypatch.setattr('app.services.scrape_worker.migrate', fails(DatabaseUnavailable('away')))
    with pytest.raises(DatabaseUnavailable):
        worker._migrate()
    assert worker.problem is None and not worker.migrated.is_set()
    monkeypatch.setattr('app.services.scrape_worker.migrate', fails(ValueError('secret detail')))
    with pytest.raises(ValueError):
        worker._migrate()
    assert worker.problem and 'secret' not in worker.problem and not worker.migrated.is_set()
    monkeypatch.setattr('app.services.scrape_worker.migrate', lambda: [])
    worker._migrate()
    assert worker.problem is None and worker.migrated.is_set()


# ---- requests ----

def test_polling_is_not_logged(client, db, monkeypatch):
    from app.run import app
    from app.middlewares.log_request import RequestLogger
    entries = []
    for function in app.after_request_funcs[None]:
        if isinstance(getattr(function, '__self__', None), RequestLogger):
            monkeypatch.setattr(function.__self__, '_queue', SimpleNamespace(put_nowait=entries.append))
            monkeypatch.setattr(function.__self__, '_thread', 'not needed')
    me = client()
    me.get('/alerts')
    assert entries == []
    me.post('/alerts/jobs/seen', json={'ids': ['a']})
    me.get('/cases')
    assert [e[3] for e in entries] == ['alerts.jobs_seen', 'cases.cases']


def test_simultaneous_requests_respect_the_limit(client, db):
    from app.models.job_model import JobModel
    results, start = [], threading.Event()

    def create(number):
        start.wait()
        try:
            results.append(JobModel.create(1, f'http://s{number}.test/'))
        except LimitReached:
            results.append(None)
    jobs = [gevent.spawn(create, i) for i in range(20)]
    gevent.sleep(0.05)
    start.set()
    gevent.joinall(jobs, raise_error=True)
    assert len(results) == 20 and len([r for r in results if r]) == 5 == count(db, 'scrape_jobs')


def test_the_same_request_at_the_same_time_makes_one_job(client, db):
    from app.models.job_model import JobModel
    jobs = [gevent.spawn(JobModel.create, 1, 'http://a.test/') for _ in range(20)]
    gevent.joinall(jobs, raise_error=True)
    assert len({j.value for j in jobs}) == 1 and count(db, 'scrape_jobs') == 1
