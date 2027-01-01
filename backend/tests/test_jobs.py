import sys
import threading
import time
from datetime import datetime

import gevent
import pymysql
import pytest

from app.config import Config
from app.errors import TorUnavailable
from app.utils.tor_manager import TorConnectionManager
from tests.agent_helpers import save

BTC = '1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa'
SHOP = f'<title>Shop</title><meta name="description" content="d"><p>a@b.com {BTC}</p><a href="/x">x</a><img src="/i.png">'.encode()


@pytest.fixture
def worker(db):
    from app.services.scrape_worker import ScrapeWorker
    return ScrapeWorker()


def submit(client, url='http://shop.test/', **extra):
    response = client.post('/scrap/jobs', json={'url': url, **extra})
    assert response.status_code == 202, response.text
    return response.json['data']['job_id']


def run_next(worker, db, now=True):
    """Claim and process one job, skipping its backoff"""
    from app.models.job_model import JobModel
    if now:
        db.execute("UPDATE scrape_jobs SET run_after = NOW() WHERE status = 'queued'")
    job = JobModel.claim()
    assert job
    worker.process(job)
    return job


def status(client, job_id):
    return client.get(f'/scrap/jobs/{job_id}').json['data']


def count(db, table):
    db.execute(f'SELECT COUNT(*) AS n FROM {table}')
    return db.fetchone()['n']


def test_scrape_end_to_end(client, worker, db, tor):
    tor.pages['shop.test'] = SHOP
    me = client()
    job_id = submit(me)
    run_next(worker, db)
    assert status(me, job_id)['status'] == 'done'
    result = me.get(f'/scrap/jobs/{job_id}/result').json['data']
    db.execute('SELECT session_id FROM scrape_jobs')
    assert result['session_id'] == db.fetchone()['session_id'] and result['final_url'] == 'http://shop.test/'
    saved = me.get(f"/scrap/my-scraps/{result['session_id']}/{result['final_url']}").json['data']
    assert result['fetched_at'] == saved['capture']['fetched_at'] and result['title'] == 'Shop'
    assert set(result) == {'session_id', 'final_url', 'title', 'fetched_at'}  # the content is large, and has its own address
    assert saved['session_data']['content_summary']['meta_description'] == 'd' and saved['has_source'] and 'soup_data' not in saved['session_data']
    assert [(c['crypto_type'], c['address']) for c in saved['crypto_addresses']] == [('bitcoin', BTC)]
    assert [e['email'] for e in saved['emails']] == ['a@b.com']
    assert [(u['url'], u['url_text']) for u in saved['urls']] == [('http://shop.test/x', 'x')]

    listed = me.get('/scrap/my-scraps').json['data']
    assert listed[0]['content_summary']['title'] == 'Shop'
    detail = me.get(f"/scrap/my-scraps/{listed[0]['id']}/http://shop.test/").json['data']
    assert detail['emails'] and 'user_id' not in detail['session_data']


def test_second_user_gets_the_saved_scrape(client, worker, db, tor):
    submit(client(1))
    run_next(worker, db)
    tor.seen.clear()
    other = client(2)
    job_id = submit(other, 'HTTP://SHOP.test')
    run_next(worker, db)
    job = status(other, job_id)
    assert job['status'] == 'done' and job['reused'] and not tor.seen
    copy = other.get(f'/scrap/jobs/{job_id}/result').json['data']
    db.execute('SELECT id FROM scraping_sessions')
    assert db.fetchall() == [{'id': copy['session_id']}]  # with the time of the first scrape
    db.execute('DELETE FROM page_captures')  # as for pages saved before it existed
    assert datetime.fromisoformat(other.get(f'/scrap/jobs/{job_id}/result').json['data']['fetched_at']).tzinfo
    assert len(other.get('/scrap/my-scraps').json['data']) == 1

    fresh = submit(other, force_refresh=True)
    run_next(worker, db)
    assert tor.seen and not status(other, fresh)['reused']


def test_same_site_at_the_same_time_is_fetched_once(client, worker, db, tor):
    from app.models.job_model import JobModel
    submit(client(1))
    second = submit(client(2))
    first_job, second_job = JobModel.claim(), JobModel.claim()
    if second_job['id'] != second:
        client_of_later, later = client(1), second_job['id']
    else:
        client_of_later, later = client(2), second
    worker.process(second_job)
    assert status(client_of_later, later)['status'] == 'queued'
    worker.process(first_job)
    run_next(worker, db)
    assert status(client_of_later, later)['reused'] and len(tor.seen) == 1


def test_double_click_returns_the_same_job(client):
    me = client()
    assert submit(me) == submit(me)


def test_temporary_failure_is_retried_on_a_new_circuit(client, worker, db, tor):
    answers = [b'HTTP/1.1 503 N\r\nConnection: close\r\n\r\n', SHOP]
    tor.pages['shop.test'] = lambda: answers.pop(0)
    me = client()
    job_id = submit(me)
    run_next(worker, db)
    job = status(me, job_id)
    assert job['status'] == 'queued' and 'HTTP 503' in job['message']
    run_next(worker, db)
    assert status(me, job_id)['status'] == 'done'
    assert tor.seen[0][0] != tor.seen[1][0]


def test_gives_up_after_the_last_attempt(client, worker, db, tor):
    tor.pages['shop.test'] = b'HTTP/1.1 503 N\r\nConnection: close\r\n\r\n'
    me = client()
    job_id = submit(me)
    for _ in range(Config.JOB_MAX_ATTEMPTS):
        run_next(worker, db)
    assert status(me, job_id)['status'] == 'failed'
    assert me.get(f'/scrap/jobs/{job_id}/result').status_code == 404


def test_permanent_failure_is_not_retried(client, worker, db, tor):
    tor.pages['shop.test'] = b'HTTP/1.1 404 N\r\nConnection: close\r\n\r\n'
    me = client()
    job_id = submit(me)
    run_next(worker, db)
    assert status(me, job_id)['status'] == 'failed'


def test_waits_for_tor_without_using_up_attempts(client, worker, db, manager, monkeypatch):
    def down(url):
        raise TorUnavailable()
    me = client()
    job_id = submit(me)
    with monkeypatch.context() as m:
        m.setattr(manager, 'fetch_data', down)
        for _ in range(6):
            run_next(worker, db)
        assert status(me, job_id)['status'] == 'queued' and status(me, job_id)['attempts'] == 0
        # The job is old, for example from before a shutdown, but Tor has only just gone away
        db.execute('UPDATE scrape_jobs SET created_at = NOW() - INTERVAL 1 DAY')
        for start in (None, time.time() - 5):
            m.setattr(TorConnectionManager, 'down_since', start)
            run_next(worker, db)
            assert status(me, job_id)['status'] == 'queued'
        # Tor has been away for long, but the job is new
        m.setattr(TorConnectionManager, 'down_since', time.time() - Config.TOR_WAIT_SECONDS - 5)
        db.execute('UPDATE scrape_jobs SET created_at = NOW()')
        run_next(worker, db)
        assert status(me, job_id)['status'] == 'queued' and status(me, job_id)['attempts'] == 0
        db.execute('UPDATE scrape_jobs SET created_at = NOW() - INTERVAL 1 DAY')
        run_next(worker, db)
        assert status(me, job_id)['status'] == 'failed'


def test_maintenance_watches_tor(worker, manager, monkeypatch):
    checks = []

    def check():
        checks.append(1)
        manager.connection_established = True
    monkeypatch.setattr(manager, 'setup_connection', check)
    worker.check_tor()
    assert not checks  # all is well
    manager.connection_established = False
    worker.check_tor()
    assert len(checks) == 1
    monkeypatch.setattr(TorConnectionManager, 'down_since', time.time())  # the crawler noticed it
    worker.check_tor()
    assert len(checks) == 2
    monkeypatch.setattr(TorConnectionManager, 'down_since', None)
    monkeypatch.setattr(manager, 'proxy_listening', lambda: False)
    worker.check_tor()
    assert len(checks) == 3


def test_crashed_worker_job_is_recovered_and_stale_result_dropped(client, worker, db):
    from app.models.job_model import ClaimLost, JobModel
    me = client()
    job_id = submit(me)
    stale = JobModel.claim()  # this worker "crashes" here
    assert JobModel.recover_crashed() == 0
    db.execute('UPDATE scrape_jobs SET lease_until = NOW() - INTERVAL 1 SECOND')
    assert JobModel.recover_crashed() == 1
    run_next(worker, db)
    assert status(me, job_id)['status'] == 'done' and count(db, 'scraping_sessions') == 1
    with pytest.raises(ClaimLost):
        JobModel.fail(stale, 'late')
    worker.process(stale)
    assert status(me, job_id)['status'] == 'done' and count(db, 'scraping_sessions') == 1


def test_page_that_always_kills_the_worker_is_given_up(client, db):
    from app.models.job_model import JobModel
    me = client()
    job_id = submit(me)
    for _ in range(Config.JOB_MAX_ATTEMPTS):
        assert JobModel.claim()
        db.execute('UPDATE scrape_jobs SET lease_until = NOW() - INTERVAL 1 SECOND')
        JobModel.recover_crashed()
    assert status(me, job_id)['status'] == 'failed'


def test_failed_save_leaves_nothing_behind(client, worker, db, monkeypatch):
    from app.models.job_model import JobModel
    calls = []
    real = JobModel._update_claimed

    def fail_once(job, assignments, params=(), cursor=None):
        if cursor and not calls:
            calls.append(1)
            raise pymysql.err.OperationalError(2013, 'Lost connection')
        return real(job, assignments, params, cursor)
    monkeypatch.setattr(JobModel, '_update_claimed', staticmethod(fail_once))
    monkeypatch.setattr('app.services.scrape_worker.time.sleep', lambda s: None)
    me = client()
    job_id = submit(me)
    run_next(worker, db)
    assert calls and status(me, job_id)['status'] == 'done'
    assert count(db, 'scraping_sessions') == 1 and count(db, 'scraped_urls') == 1


def test_content_longer_than_the_columns_is_saved(client, worker, db, tor):
    long = 'я😀' * 500
    tor.pages['shop.test'] = f'<title>{long}</title><a href="/{"u" * 3000}">{long}</a><img src="/i" alt="{long}">'.encode()
    me = client()
    job_id = submit(me)
    run_next(worker, db)
    assert status(me, job_id)['status'] == 'done', status(me, job_id)


def test_huge_title_and_description_fit_into_one_statement(db):
    # The database refuses statements over 16 MB, which would look like an outage
    save('http://a.test/', f'<title>{"я" * 1_500_000}</title><meta name="description" content="{"я" * 1_500_000}">')
    assert count(db, 'scraping_sessions') == 1


def test_parallel_workers_never_share_a_job(client, db):
    from app.models.job_model import JobModel
    db.execute("""INSERT INTO scrape_jobs (id, user_id, api_key_id, url, url_hash, run_after, created_at, updated_at)
                  SELECT CONCAT('j', seq), 1, 1, 'u', seq, NOW(), NOW(), NOW() FROM (""" +
               ' UNION '.join(f'SELECT {i} AS seq' for i in range(60)) + ') s')
    claimed = []

    def drain():
        misses = 0
        while misses < 3:
            try:
                job = JobModel.claim()
            except pymysql.err.OperationalError:
                continue  # deadlock: the worker loop also just tries again
            if job:
                claimed.append(job['id'])
            else:
                misses += 1
    gevent.joinall([gevent.spawn(drain) for _ in range(8)], raise_error=True)
    assert len(claimed) == len(set(claimed)) == 60


def test_limits_and_validation(client):
    me = client()
    post = lambda **body: me.post('/scrap/jobs', json=body)
    assert post(url='ftp://a.test').status_code == 400
    assert post(force_refresh=True).status_code == 400
    assert me.post('/scrap/jobs', data='junk').status_code == 400
    for i in range(5):
        submit(me, f'http://s{i}.test/')
    assert post(url='http://more.test').status_code == 429


def test_no_api_key_is_needed(client, worker, db):
    """Older pages still send one. It is ignored, whatever it is: the login is what counts"""
    from app.run import app
    db.execute("INSERT INTO api_keys VALUES (3, 1, 'expired', NOW(), NOW() - INTERVAL 1 DAY, 0)")
    me = client()
    for number, body in enumerate(({}, *({'api_key_key': key} for key in ('key1', 'expired', 'key2', 'nope', None, 5, {'a': 1})))):
        db.execute('DELETE FROM scrape_jobs')
        job = me.post('/scrap/jobs', json={'url': f'http://s{number}.test/', **body})
        assert job.status_code == 202, body
        db.execute('SELECT id, user_id, api_key_id FROM scrape_jobs')
        assert db.fetchall() == [{'id': job.json['data']['job_id'], 'user_id': 1, 'api_key_id': None}]
    assert app.test_client().post('/scrap/jobs', json={'url': 'http://a.test', 'api_key_key': 'key1'}).status_code == 401
    run_next(worker, db)  # and the page is saved and listed without one
    db.execute('SELECT user_id, api_key_id FROM scraping_sessions')
    assert db.fetchall() == [{'user_id': 1, 'api_key_id': None}]
    assert len(me.get('/scrap/my-scraps').json['data']) == 1


def test_api_keys_cannot_be_made_or_read(client, db):
    """They come back after the first release. Until then old rows stay and open nothing"""
    me = client()
    calls = [me.get('/api_keys'), me.delete('/api_keys/key1'), me.get('/api-key'), me.post('/api-key')]
    assert [answer.status_code for answer in calls] == [404] * 4
    assert all('key1' not in me.get(path).text for path in ('/scrap', '/profile'))
    db.execute("SELECT is_revoked FROM api_keys WHERE api_key = 'key1'")
    assert db.fetchall() == [{'is_revoked': 0}]


def test_jobs_are_private(client):
    job_id = submit(client(1))
    assert client(2).get(f'/scrap/jobs/{job_id}').status_code == 404


@pytest.fixture
def running(worker, monkeypatch):
    """The worker with its loops. They are ended afterwards, or they would take the jobs of later tests"""
    from app.models.job_model import JobModel
    from app.services import scrape_worker
    monkeypatch.setattr(scrape_worker, 'MAINTENANCE_SECONDS', 0.2)
    before = set(threading.enumerate())
    worker.start()
    threads = set(threading.enumerate()) - before
    yield worker
    for name in ('claim', 'renew_leases'):  # the first thing each loop does. sys.exit() ends only its thread
        monkeypatch.setattr(JobModel, name, lambda *_: sys.exit())
    worker.wake()
    for thread in threads:
        thread.join(10)
    assert not any(thread.is_alive() for thread in threads)


@pytest.mark.filterwarnings('ignore::pytest.PytestUnhandledThreadExceptionWarning')  # the sys.exit() above
def test_background_loops_finish_queued_work(client, running, tor):
    tor.pages['shop.test'] = SHOP
    me = client()
    jobs = [submit(me, f'http://shop.test/{i}') for i in range(4)]
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and any(status(me, j)['status'] != 'done' for j in jobs):
        gevent.sleep(0.2)
    assert [status(me, j)['status'] for j in jobs] == ['done'] * 4


def test_accounts(client, db):
    from app.run import app
    anonymous = app.test_client()
    assert anonymous.get('/limits').status_code == 401
    db.execute('UPDATE install_settings SET registration_open = 1')
    assert anonymous.post('/register', json={'username': 'abc'}).status_code == 400
    long = 'p' * 90
    new = {'username': 'newuser', 'email': 'n@x.io', 'password': long, 'confirm_password': long}
    assert anonymous.post('/register', json=new).status_code == 201
    assert anonymous.post('/login', json={'username': 'newuser', 'password': 5}).status_code == 400
    assert anonymous.post('/login', json={'username': 'newuser', 'password': long}).status_code == 200
    change = {'current_password': long, 'new_password': 'password2', 'confirm_password': 'password2'}
    assert anonymous.post('/change_password', json=change).status_code == 200
    assert app.test_client().post('/login', json={'username': 'newuser', 'password': 'password2'}).status_code == 200
    me = client()
    assert me.get('/check-auth').json['user']['role'] == 'user'


def test_gemini_key_is_never_sent_to_the_browser(client):
    me, key = client(), 'AIza' + 'x' * 31 + '1234'
    profile = {'username': 'user1', 'email': 'u1@x.io'}
    assert me.put('/profile', json={**profile, 'apikey': 'bad'}).status_code == 400
    assert me.put('/profile', json={**profile, 'apikey': key}).status_code == 200
    assert me.put('/profile', json={**profile, 'apikey': ''}).status_code == 200
    for path in ('/profile', '/scrap'):
        text = me.get(path).text
        assert key not in text and 'encrypted_api_key' not in text and '1234' in text


def test_database_outage_gives_503_and_recovers(client, monkeypatch):
    from app import db_pool as pool
    me = client()
    broken = pool.DatabasePool(size=2, host='127.0.0.1', port=1, connect_timeout=1)
    with monkeypatch.context() as m:
        m.setattr(pool, 'db_pool', broken)
        for _ in range(5):  # more than the pool size: failures must not use up slots
            assert me.get('/scrap/my-scraps').status_code == 503
        assert me.get('/health/ready').status_code == 503
        assert me.get('/health/live').status_code == 200
    assert me.get('/health/ready').status_code == 200


def test_killed_connections_are_replaced(client, db):
    me = client()
    me.get('/scrap/my-scraps')
    db.execute("SELECT id FROM information_schema.processlist WHERE db = DATABASE() AND id <> CONNECTION_ID()")
    for row in db.fetchall():
        db.execute(f"KILL {row.get('id') or row.get('ID')}")
    codes = [me.get('/scrap/my-scraps').status_code for _ in range(12)]
    assert codes[-1] == 200 and set(codes) <= {200, 503}


def test_my_scraps_pages(client, worker, db, tor):
    me = client()
    for i in range(5):
        tor.pages[f's{i}.test'] = SHOP
        submit(me, f'http://s{i}.test/')
        run_next(worker, db)
    everything = [s['id'] for s in me.get('/scrap/my-scraps').json['data']]
    assert len(everything) == 5 and everything == sorted(everything, reverse=True)

    seen, before = [], ''
    for _ in range(3):
        page = me.get(f'/scrap/my-scraps?limit=2{before}').json
        seen += [s['id'] for s in page['data']]
        before = f"&before={page['next_before']}"
    assert seen == everything and page['next_before'] is None and page['total'] is None  # counted only for the first page
    assert me.get('/scrap/my-scraps?limit=2').json['total'] == 5
    assert me.get('/scrap/my-scraps?limit=x').status_code == 400
    assert len(me.get('/scrap/my-scraps?limit=-5').json['data']) == 1


def test_my_scraps_lists_each_address_once(client, worker, db, tor):
    me = client()
    for title, host in (('v1', 'shop'), ('other', 'b'), ('v2', 'shop')):
        tor.pages[f'{host}.test'] = f'<title>{title}</title>'.encode()
        submit(me, f'http://{host}.test/', force_refresh=True)
        run_next(worker, db)
    listed = lambda query: [(s['content_summary']['title'], s.get('earlier')) for s in me.get('/scrap/my-scraps' + query).json['data']]
    assert listed('?limit=9&latest=1') == [('v2', 1), ('other', 0)]
    assert listed('?limit=9') == [('v2', None), ('other', None), ('v1', None)]
    assert me.get('/scrap/my-scraps?limit=1&latest=1').json['next_before']
    assert [me.get(f'/scrap/my-scraps?limit=1{q}').json['total'] for q in ('', '&latest=1')] == [3, 2]


def test_links_differing_only_in_form_are_listed_once(client, worker, db, tor):
    tor.pages['shop.test'] = b'<a href="/a">1</a><a href="/a#x">2</a><a href="https://shop.test/a/">3</a><a href="/a?b=1">4</a>'
    me = client()
    job = submit(me)
    run_next(worker, db)
    page = me.get(f'/scrap/jobs/{job}/result').json['data']['session_id']
    urls = me.get(f'/scrap/my-scraps/{page}/http://shop.test/').json['data']['urls']
    assert [u['url'] for u in urls] == ['http://shop.test/a', 'http://shop.test/a?b=1']
