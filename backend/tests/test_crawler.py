import pytest

from tests.agent_helpers import longest_pause
from tests.test_crawl_rules import ONION
from tests.test_jobs import count


@pytest.fixture
def admin(client, db):
    db.execute('UPDATE users SET role_id = 2 WHERE id = 1')
    return client()


@pytest.fixture
def crawler(db, tor):
    from app.services.crawler import Crawler
    crawler = Crawler()
    crawler.tor.connection_established = True
    tor.pages['a.test/robots.txt'] = b'HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n'
    return crawler


def add(admin, *urls, **options):
    response = admin.post('/admin/crawler/sites', json={'urls': list(urls), **options})
    assert response.status_code == 201, response.text
    return response.json['data']


def start(admin, **settings):
    assert admin.put('/admin/crawler', json={'enabled': True, **settings}).status_code == 200


def run(crawler, db, steps=50):
    """Work without waiting for the delays. Returns the number of requests."""
    for n in range(steps):
        db.execute("""UPDATE crawl_sites SET next_request_at = NOW() WHERE next_request_at IS NOT NULL
                      AND EXISTS (SELECT 1 FROM crawl_pages p WHERE p.site_id = crawl_sites.id AND p.next_fetch_at <= NOW())""")
        if not crawler.step():
            return n
    return steps


def site(db, host='a.test'):
    db.execute('SELECT *, TIMESTAMPDIFF(SECOND, NOW(), next_request_at) AS wait FROM crawl_sites WHERE host = %s', (host,))
    return db.fetchone()


def paths(tor, host='a.test'):
    return [headers[0].split(' ')[1] for _, h, headers in tor.seen if h == host]


def error(code, extra=''):
    return f'HTTP/1.1 {code} X\r\n{extra}Content-Length: 0\r\n\r\n'.encode()


def test_everything_is_for_admins_only(client, db):
    me = client()
    for method, path in (('get', ''), ('put', ''), ('get', '/sites'), ('post', '/sites'), ('put', '/sites'),
                         ('get', '/sites/1'), ('put', '/sites/1'), ('post', '/sites/1/crawl-again')):
        assert getattr(me, method)('/admin/crawler' + path, json={}).status_code == 403


def test_crawl_stays_in_scope(admin, crawler, db, tor):
    tor.pages.update({
        'a.test/': f'''<title>Home</title><a href="/one">1</a><a href="/one#x">1</a><a href="/logout">x</a><a href="/i.png">x</a>
            <a href="/private">x</a><a href="http://other.test/">x</a><a href="http://sub.{ONION}/p">Friend</a>'''.encode(),
        'a.test/one': b'<a href="/two">2</a>', 'a.test/two': b'<a href="/three">3</a>',
        'a.test/robots.txt': b'User-agent: *\nDisallow: /private\nCrawl-delay: 40'})
    add(admin, 'http://a.test/', max_depth=2)
    assert not crawler.step() and not tor.seen  # stopped until an admin starts it
    start(admin)
    assert run(crawler, db) == 4
    assert paths(tor) == ['/robots.txt', '/', '/one', '/two'] and {h for _, h, _ in tor.seen} == {'a.test'}
    assert site(db)['title'] == 'Home' and site(db)['next_request_at'] is None

    found = admin.get('/admin/crawler/sites?status=discovered').json['data']['sites']
    assert [(s['host'], s['link_text'], s['linked_from']) for s in found] == [(ONION, 'Friend', 1)]
    detail = admin.get(f"/admin/crawler/sites/{site(db)['id']}").json['data']
    assert [p['status'] for p in detail['pages']] == ['done'] * 3 and detail['links_to'][0]['host'] == ONION
    assert count(db, 'page_captures') == 3
    assert admin.get('/scrap/my-scraps').json['data'] == []  # not mixed with the admin's own scrapes


def test_delay_and_one_request_at_a_time(admin, crawler, db, tor):
    from app.models.crawl_model import CrawlModel
    tor.pages['a.test/robots.txt'] = b'User-agent: *\nCrawl-delay: 40'
    add(admin, 'http://a.test/', delay_seconds=5)
    start(admin)
    assert crawler.step() and 39 <= site(db)['wait'] <= 61  # crawl-delay wins over the shorter setting
    assert not crawler.step()
    ids = [site(db)['id']]
    for status in ('paused', 'approved'):  # must not reset the wait
        admin.put('/admin/crawler/sites', json={'ids': ids, 'status': status})
    add(admin, 'http://a.test/other')
    assert not crawler.step() and len(tor.seen) == 1

    db.execute('UPDATE crawl_sites SET next_request_at = NOW()')
    assert CrawlModel.claim() and CrawlModel.claim() is None


def test_limits_on_pages(admin, crawler, db, tor):
    tor.pages['a.test'] = ''.join(f'<a href="/p{i}">x</a>' for i in range(50)).encode()
    tor.pages.update({f'a.test/p{i}': f'<p>Page {i}</p>'.encode() for i in range(50)})
    add(admin, 'http://a.test/', max_pages=5)
    start(admin)
    assert run(crawler, db) == 6 and count(db, 'crawl_pages') == 5
    # Raising the limit takes effect with "crawl again"; unchanged pages are not saved twice
    saved = count(db, 'page_captures')
    path = f"/admin/crawler/sites/{site(db)['id']}"
    assert admin.put(path, json={'max_pages': 8}).status_code == 200
    assert admin.post(path + '/crawl-again').status_code == 200
    assert run(crawler, db) == 8 and count(db, 'crawl_pages') == 8 and count(db, 'page_captures') == saved + 3


def test_daily_limit_hours_and_stop(admin, crawler, db, tor):
    tor.pages['a.test'] = b'<a href="/1">x</a><a href="/2">x</a><a href="/3">x</a>'
    add(admin, 'http://a.test/')
    state = lambda: admin.get('/admin/crawler').json['data']['state']
    assert state() == 'stopped'
    start(admin, max_requests_per_day=2)
    assert run(crawler, db) == 2 and state() == 'daily_limit'
    db.execute('UPDATE crawler_settings SET requests_day = CURDATE() - INTERVAL 1 DAY')
    assert run(crawler, db, 1) == 1 and state() == 'running'

    db.execute('SELECT HOUR(NOW()) AS h')
    hour = db.fetchone()['h']
    for begin, end, works in ((hour + 1, hour + 3, False), (hour, hour + 1, True), (hour + 2, hour + 1, True), (hour + 1, hour, False)):
        start(admin, active_from=begin % 24, active_to=end % 24, max_requests_per_day=100)
        db.execute('SELECT requests_today AS n FROM crawler_settings')
        before = db.fetchone()['n']
        from app.models.crawl_model import CrawlModel
        db.execute('UPDATE crawl_sites SET next_request_at = NOW(), lease_until = NULL, claim_token = NULL')
        assert bool(CrawlModel.claim()) == works, (begin, end)
        db.execute('SELECT requests_today AS n FROM crawler_settings')
        assert db.fetchone()['n'] == before + works
        assert (state() == 'outside_hours') != works

    admin.put('/admin/crawler', json={'enabled': False})
    db.execute('UPDATE crawl_sites SET next_request_at = NOW(), lease_until = NULL, claim_token = NULL')
    assert not crawler.step() and state() == 'stopped'
    assert admin.get('/admin/crawler').json['data']['log'][0]['action'] == 'Stopped the crawler'


def test_idle_checks_do_not_use_up_the_daily_limit(admin, crawler, db):
    start(admin)
    assert not any(crawler.step() for _ in range(5))
    assert admin.get('/admin/crawler').json['data']['settings']['requests_today'] == 0


def test_busy_site_is_left_alone(admin, crawler, db, tor):
    tor.pages['a.test'] = error(429, 'Retry-After: 900\r\n')
    add(admin, 'http://a.test/')
    start(admin)
    run(crawler, db, 2)
    assert site(db)['wait'] >= 890 and site(db)['delay_seconds'] == 30 and site(db)['failures'] == 1


def test_dead_site_backs_off_then_pauses(admin, crawler, db, tor):
    tor.pages['a.test/robots.txt'] = error(500)
    add(admin, 'http://a.test/')
    start(admin)
    waits = []
    for _ in range(9):
        assert run(crawler, db, 1) == 1
        waits.append(site(db)['wait'])
    assert waits == sorted(waits) and waits[0] >= 55 and waits[-1] > 15000
    run(crawler, db, 1)
    assert site(db)['status'] == 'paused' and '10 failures' in site(db)['status_reason']
    assert set(paths(tor)) == {'/robots.txt'}  # rules unknown, so no page was opened
    admin.put('/admin/crawler/sites', json={'ids': [site(db)['id']], 'status': 'approved'})
    assert site(db)['failures'] == 0


def test_robots_with_too_many_rules_open_nothing(admin, crawler, db, tor):
    tor.pages['a.test/robots.txt'] = b'User-agent: *\n' + b'Disallow: /*a*b*c*d\n' * 1900
    add(admin, 'http://a.test/')
    start(admin)
    run(crawler, db, 3)
    assert set(paths(tor)) == {'/robots.txt'} and site(db)['failures'] == 3 and 'too many rules' in site(db)['last_error']


def test_many_links_and_rules_do_not_stop_the_server(admin, crawler, db, tor):
    tor.pages['a.test/robots.txt'] = b'User-agent: *\n' + (b'Disallow: /*' + b'a' * 100 + b'b*x\n') * 1900
    tor.pages['a.test/'] = ''.join(f'<a href="/{"a" * 460}{i}">x</a>' for i in range(2000)).encode()
    add(admin, 'http://a.test/', max_pages=5)
    start(admin)
    assert longest_pause(lambda: run(crawler, db, 2)) < 1 and count(db, 'crawl_pages') == 5


def test_missing_page_does_not_count_against_the_site(admin, crawler, db, tor):
    tor.pages.update({'a.test/': b'<a href="/gone">x</a><a href="/ok">x</a>', 'a.test/gone': error(404)})
    add(admin, 'http://a.test/')
    start(admin)
    run(crawler, db)
    db.execute("SELECT status FROM crawl_pages ORDER BY id")
    assert [r['status'] for r in db.fetchall()][:3] == ['done', 'failed', 'done'] and site(db)['failures'] == 0


def test_redirect_to_another_site_is_not_followed(admin, crawler, db, tor):
    db.execute("INSERT INTO blocked_hosts (host_md5) VALUES (UNHEX(MD5('x.onion')))")  # without a list no onion site is even considered
    tor.pages['a.test/'] = error(302, f'Location: http://{ONION}/x\r\n')
    add(admin, 'http://a.test/')
    start(admin)
    run(crawler, db)
    assert {h for _, h, _ in tor.seen} == {'a.test'} and site(db, ONION)['status'] == 'discovered'


def test_stop_term_blocks_without_saving(admin, crawler, db, tor):
    tor.pages['a.test/'] = b'<title>Jailbait pictures</title>secret'
    tor.pages['b.test/'] = f'<h1>Rules</h1><p>No child porn</p><a href="http://{ONION}/">pedo links</a>'.encode()
    add(admin, 'http://a.test/', 'http://b.test/')
    start(admin)
    run(crawler, db)
    assert site(db)['status'] == 'blocked' and site(db)['title'] is None
    assert site(db, 'b.test')['status'] == 'approved' and count(db, 'page_captures') == 1  # b.test only
    assert site(db, ONION)['status'] == 'blocked' and site(db, ONION)['link_text'] is None
    response = admin.post('/admin/crawler/sites', json={'urls': ['http://a.test/']})
    assert response.status_code == 400 and response.json['data']['errors'][0]['error'] == 'This site is blocked'


def test_blocking_during_a_request_drops_the_result(admin, crawler, db, tor):
    def page():
        admin.put('/admin/crawler/sites', json={'ids': [site(db)['id']], 'status': 'blocked'})
        return b'<title>late</title>'
    add(admin, 'http://a.test/', respect_robots=False)
    tor.pages['a.test/'] = page
    start(admin)
    assert crawler.step()
    assert count(db, 'page_captures') == 0 and site(db)['status'] == 'blocked' and site(db)['claim_token'] is None


def test_crash_during_a_request(admin, crawler, db, tor):
    from app.models.crawl_model import CrawlModel
    add(admin, 'http://a.test/')
    start(admin)
    assert CrawlModel.claim()
    assert not crawler.step()
    db.execute('UPDATE crawl_sites SET lease_until = NOW() - INTERVAL 1 SECOND')
    assert crawler.step()


def test_strange_link_does_not_stop_the_crawl(admin, crawler, db, tor):
    tor.pages['a.test/'] = b'<a href="http://[::ffff:8.8.8.8]/">x</a><a href="/ok">x</a>'
    add(admin, 'http://a.test/')
    start(admin)
    run(crawler, db)
    assert paths(tor)[:3] == ['/robots.txt', '/', '/ok'] and site(db)['failures'] == 0


def test_page_that_breaks_the_crawler_is_not_fetched_forever(admin, crawler, db, tor, monkeypatch):
    def broken(response):
        raise AttributeError('a bug')
    monkeypatch.setattr('app.services.crawler.analyse', broken)
    add(admin, 'http://a.test/')
    start(admin)
    run(crawler, db, 2)
    assert site(db)['failures'] == 1 and site(db)['wait'] >= 55 and site(db)['claim_token'] is None
    for _ in range(4):
        db.execute('UPDATE crawl_pages SET next_fetch_at = NOW() WHERE next_fetch_at IS NOT NULL')
        run(crawler, db)
    db.execute('SELECT status, attempts FROM crawl_pages')
    assert db.fetchone() == {'status': 'failed', 'attempts': 3} and paths(tor).count('/') == 3


def test_robots_that_break_the_crawler_pause_the_site(admin, crawler, db, monkeypatch):
    def broken(site):
        raise AttributeError('a bug')
    monkeypatch.setattr(crawler, '_fetch_robots', broken)
    add(admin, 'http://a.test/')
    start(admin)
    run(crawler, db)
    assert site(db)['status'] == 'paused' and site(db)['failures'] == 10


def test_database_outage_is_not_the_sites_fault(admin, crawler, db, monkeypatch):
    from app.errors import DatabaseUnavailable
    from app.models.crawl_model import CrawlModel

    def down(*_):
        raise DatabaseUnavailable()
    add(admin, 'http://a.test/')
    start(admin)
    with monkeypatch.context() as m:
        m.setattr(CrawlModel, 'save_robots', down)
        with pytest.raises(DatabaseUnavailable):
            crawler.step()
    assert site(db)['failures'] == 0 and site(db)['claim_token']  # the claim expires by itself


def test_tor_down_is_not_the_sites_fault(admin, crawler, db, monkeypatch):
    from app.errors import TorUnavailable

    def fail(*_):
        raise TorUnavailable()
    monkeypatch.setattr(crawler.tor, 'fetch_data', fail)
    add(admin, 'http://a.test/')
    start(admin)
    assert crawler.step() and site(db)['failures'] == 0 and 25 <= site(db)['wait'] <= 31


def test_recrawl_keeps_versions(admin, crawler, db, tor):
    tor.pages['a.test/'] = b'<title>v1</title>'
    add(admin, 'http://a.test/', recrawl_hours=24)
    start(admin)
    run(crawler, db)
    assert 86000 < site(db)['wait'] <= 86400
    tor.pages['a.test/'] = b'<title>v2</title>'
    db.execute('UPDATE crawl_pages SET next_fetch_at = NOW()')
    run(crawler, db)
    page = admin.get(f"/admin/crawler/sites/{site(db)['id']}").json['data']['pages'][0]
    assert page['versions'] == 2 and page['title'] == 'v2'


def test_bad_input_is_refused(admin, db):
    for data in ({'enabled': 1}, {'active_from': 24}, {'max_requests_per_day': 0}, {'id': 5}, {}, [], {'enabled = 1, id': True}):
        assert admin.put('/admin/crawler', json=data).status_code == 400, data
    site_id = 1
    add(admin, 'http://a.test/')
    for data in ({'delay_seconds': 1}, {'max_depth': 99}, {'status': 'approved'}, {'notes': 5}, {'max_pages': '5'}, {'max_depth': None}):
        assert admin.put(f'/admin/crawler/sites/{site_id}', json=data).status_code == 400, data
    result = admin.post('/admin/crawler/sites', json={'urls': ['http://10.0.0.1/', 5, 'http://ok.test/']}).json['data']
    assert result['added'] == 1 and len(result['errors']) == 2
    assert admin.get('/admin/crawler/sites?q=%25').json['data']['sites'] == []
    assert len(admin.get('/admin/crawler/sites?q=a.te').json['data']['sites']) == 1
    assert admin.get('/admin/crawler/sites/999').status_code == 404


LANGUAGES = ('en', 'es', 'ru', 'de', 'fr')
MENU = ''.join(f'<a href="/{code}">{code}</a>' for code in LANGUAGES) + '<a href="/en/email">Mail</a><a href="/en/vpn">VPN</a>'


def test_same_page_is_not_saved_again_and_again(admin, crawler, db, tor):
    """As on riseup.net: "/" is "/en", every page exists in many languages, and all share one menu"""
    home = f'<title>Home</title>{MENU}<p>Hello</p>'.encode()
    tor.pages.update({'a.test/': home, 'a.test/en': home,
                      'a.test/en/email': f'<title>Mail</title>{MENU}<a href="/es/email">es</a><a href="/only-here">x</a>'.encode(),
                      'a.test/en/vpn': f'<title>VPN</title>{MENU}<a href="/email/">Mail</a>'.encode()})
    add(admin, 'http://a.test/')
    start(admin)
    run(crawler, db)
    assert paths(tor) == ['/robots.txt', '/', '/en/email', '/en/vpn', '/only-here']

    db.execute("SELECT last_session_id AS id FROM crawl_pages WHERE url = 'http://a.test/en/email'")
    session = db.fetchone()['id']
    links = admin.get(f'/scrap/my-scraps/{session}/http://a.test/en/email').json['data']['urls']
    assert [u['url'] for u in links if not u['in_menu']] == ['http://a.test/es/email', 'http://a.test/only-here']


def test_all_languages_on_request(admin, crawler, db, tor):
    tor.pages['a.test'] = MENU.encode() + b'<p>x</p>'
    for code in LANGUAGES:
        tor.pages[f'a.test/{code}'] = f'{MENU}<p>{code}</p>'.encode()
    add(admin, 'http://a.test/', all_languages=True, max_depth=1)
    start(admin)
    run(crawler, db)
    assert {f'/{code}' for code in LANGUAGES} <= set(paths(tor))


def test_same_content_under_another_address(admin, crawler, db, tor):
    page = lambda token: f'<p>Same text</p><input type="hidden" value="{token}"><a href="/deep">d</a>'.encode()
    tor.pages.update({'a.test/': b'<a href="/one">1</a><a href="/two">2</a><a href="/three">3</a>',
                      'a.test/one': page('a1'), 'a.test/two': page('b2'),
                      'a.test/three': page('c3').replace(b'/deep', b'/changed')})
    add(admin, 'http://a.test/', max_depth=1)
    start(admin)
    run(crawler, db)
    pages = admin.get(f"/admin/crawler/sites/{site(db)['id']}").json['data']['pages']
    assert [p['status'] for p in pages] == ['done', 'done', 'duplicate', 'done']  # a changed link target is a difference
    assert pages[2]['last_error'] == 'Same page as http://a.test/one' and pages[2]['session_id'] == pages[1]['session_id']


def test_old_queue_is_cleaned_while_crawling(admin, crawler, db, tor):
    tor.pages['a.test'] = b'<p>x</p>'
    add(admin, 'http://a.test/')
    for n, path in enumerate(('en/x', 'es/x', 'ru/x', 'en/x/')):
        db.execute("""INSERT INTO crawl_pages (site_id, url, url_hash, depth, next_fetch_at)
                      VALUES ((SELECT id FROM crawl_sites), %s, %s, 1, NOW())""", (f'http://a.test/{path}', str(n)))
    start(admin)
    run(crawler, db)
    assert paths(tor) == ['/robots.txt', '/', '/en/x']


def test_hidden_token_is_not_a_new_version(admin, crawler, db, tor):
    versions = iter(range(9))
    tor.pages['a.test/'] = lambda: f'<p>Text</p><input type="hidden" value="{next(versions)}">'.encode()
    add(admin, 'http://a.test/', recrawl_hours=1)
    start(admin)
    for _ in range(2):
        run(crawler, db)
        db.execute('UPDATE crawl_pages SET next_fetch_at = NOW()')
    assert next(versions) == 2 and count(db, 'page_captures') == 1


def test_page_scraped_by_a_user_is_reused(admin, crawler, db, tor):
    from app.services.scrape_worker import ScrapeWorker
    from tests.test_jobs import run_next, submit
    tor.pages['a.test'] = b'<p>x</p><a href="/b">b</a>'
    tor.pages['a.test/b'] = b'<p>b</p>'
    submit(admin, 'http://a.test/')
    run_next(ScrapeWorker(), db)
    add(admin, 'http://a.test/')
    start(admin)
    run(crawler, db)
    assert count(db, 'page_captures') == 2 and paths(tor)[-1] == '/b'  # its links are still followed
    assert len(admin.get('/scrap/my-scraps').json['data']) == 1
