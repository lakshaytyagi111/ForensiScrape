import hashlib

import pytest

from tests.agent_helpers import BTC
from tests.test_agents import ollama, work  # noqa: F401
from tests.test_chat import ask, own, reply, step
from tests.test_crawler import admin  # noqa: F401
from tests.test_identifiers import onion


def new_case(client, title='Bakery'):
    return client.post('/cases', json={'title': title}).json['data']['id']


def test_case_and_report(client, db, work):
    me = client()
    page = own(1, 'http://bakery.test/', '<title>Bakery</title><p>Fresh bread <script>alert(1)</script> every &lt;b&gt;morning&lt;/b&gt;</p>', {'Server': 'nginx'})
    ask(me, 'Who sells <i>bread</i>?')
    run = work(step('read_page', page), step('answer'), reply('The bakery', page, 'Fresh bread every <b>morning</b>'))
    case = new_case(me)
    for item in ({'run_id': run['id']}, {'session_id': page}, {'note': 'Ask again <b>later</b>'}, {'run_id': run['id']}):
        assert me.post(f'/cases/{case}/items', json=item).status_code == 200
    saved = me.get(f'/cases/{case}').json['data']
    assert [i['kind'] for i in saved['items']] == ['answer', 'page', 'note']
    db.execute('SELECT body_sha256 AS h FROM page_captures')
    digest = db.fetchone()['h']
    assert saved['items'][0]['content']['pages'][str(page)]['sha256'] == digest and len(digest) == 64
    response = me.get(f'/cases/{case}/report')
    assert 'attachment' in response.headers['Content-Disposition'] and 'sandbox' in response.headers['Content-Security-Policy']
    assert digest in response.text and 'matches the saved page' in response.text and 'found in its visible text again' in response.text
    assert '<i>' not in response.text and '<b>later' not in response.text and '<script' not in response.text and 'gemma4:e4b' in response.text

    db.execute("UPDATE page_captures SET body_sha256 = %s", (hashlib.sha256(b'x').hexdigest(),))
    assert 'DOES NOT MATCH' in me.get(f'/cases/{case}/report').text
    # A case is a copy: it survives the chat
    chat = me.get('/chats').json['data']['chats'][0]['id']
    me.delete(f'/chats/{chat}')
    assert len(me.get(f'/cases/{case}').json['data']['items']) == 3
    item = saved['items'][2]['id']
    assert me.delete(f'/cases/{case}/items/{item}').status_code == 200 and me.delete(f'/cases/{case}/items/{item}').status_code == 404
    assert me.put(f'/cases/{case}', json={'closed': True, 'notes': 'Done'}).status_code == 200
    assert me.post(f'/cases/{case}/items', json={'note': 'x'}).status_code == 400
    assert me.delete(f'/cases/{case}').status_code == 200 and me.get('/cases').json['data'] == []


def test_cases_are_private(client, admin, db, work):
    page = own(2, 'http://b.test/', '<p>Fresh bread every morning</p>')
    ask(client(2))
    run = work(step('answer'), reply())['id']
    case, mine = new_case(client(2)), new_case(admin)
    client(2).post(f'/cases/{case}/items', json={'note': 'secret'})
    item = client(2).get(f'/cases/{case}').json['data']['items'][0]['id']
    for method, path in (('get', ''), ('put', ''), ('delete', ''), ('post', '/items'), ('get', '/report'), ('delete', f'/items/{item}')):
        assert getattr(admin, method)(f'/cases/{case}{path}', json={'note': 'x'} if method == 'post' else {'title': 'x'}).status_code == 404, (method, path)
    assert admin.delete(f'/cases/{mine}/items/{item}').status_code == 404
    # Nor may somebody copy the answers or pages of another user into their own case
    for item in ({'run_id': run}, {'session_id': page}):
        assert admin.post(f'/cases/{mine}/items', json=item).status_code == 404
    assert admin.get(f'/cases/{mine}').json['data']['items'] == []


@pytest.mark.parametrize('data', [{}, {'run_id': '1'}, {'run_id': True}, {'note': ''}, {'note': 'x', 'run_id': 1}, {'content': {}}])
def test_bad_items(client, db, data):
    assert client().post(f'/cases/{new_case(client())}/items', json=data).status_code == 400


def give(db, user_id, session_id):
    """As if a scrape of this user had just finished"""
    db.execute("""INSERT INTO scrape_jobs (id, user_id, api_key_id, url, url_hash, status, session_id, run_after, created_at, updated_at)
                  VALUES (LEFT(UUID(), 32), %s, 1, 'x', 'x', 'done', %s, NOW(), NOW(), NOW())""", (user_id, session_id))


def test_watches(client, db):
    from app.models.watch_model import WatchModel
    me, other = client(), client(2)
    before = own(1, 'http://a.test/', f'<p>Old bread, {BTC}</p>')
    give(db, 1, before)
    for kind, value in (('word', 'Fresh  Bread'), ('value', BTC), ('value', '@none'), ('site', 'http://a.test/x'), ('word', 'fresh bread')):
        assert me.post('/watches', json={'kind': kind, 'value': value}).status_code == 201
    other.post('/watches', json={'kind': 'word', 'value': 'bread'})
    assert WatchModel.check_new() == 2  # the wallet, and a first page of the site
    assert WatchModel.check_new() == 0
    after = own(1, 'http://a.test/', f'<p>We have fresh bread, {BTC}</p>')
    give(db, 1, after)
    assert WatchModel.check_new() == 2  # the words and the change; the wallet was there before
    data = me.get('/watches').json['data']
    assert len(data['watches']) == 4 and [(a['kind'], a['session_id']) for a in data['alerts'][:2]] in (
        [('word', after), ('site', after)], [('site', after), ('word', after)])
    assert any('we have fresh bread' in a['detail'] for a in data['alerts']) and me.get('/chats').json['data']['unseen'] == 4
    me.post('/watches/seen')
    assert me.get('/chats').json['data']['unseen'] == 0
    assert other.get('/watches').json['data']['alerts'] == [] and other.delete(f"/watches/{data['watches'][0]['id']}").status_code == 404
    assert me.delete(f"/watches/{data['watches'][0]['id']}").status_code == 200


def test_watches_see_crawled_pages(admin, db):
    from app.models.watch_model import WatchModel
    admin.post('/watches', json={'kind': 'word', 'value': 'bread'})
    page = own(1, 'http://a.test/', '<p>Fresh bread every morning</p>')
    db.execute('INSERT INTO crawl_captures (session_id, page_id) VALUES (%s, 1)', (page,))
    assert WatchModel.check_new() == 1 and WatchModel.check_new() == 0


def test_bad_watches(client, db):
    for data in ({'kind': 'x', 'value': 'abc'}, {'kind': 'word', 'value': 'a'}, {'kind': 'word', 'value': 'a' * 191}, {'kind': 'site', 'value': 'http://10.0.0.1/'}):
        assert client().post('/watches', json=data).status_code == 400
    for i in range(50):
        client().post('/watches', json={'kind': 'word', 'value': f'word{i}'})
    assert client().post('/watches', json={'kind': 'word', 'value': 'one more'}).status_code == 400


def test_abuse_sites_are_never_opened(admin, db, tor, manager):
    from app.errors import ScrapeFailed
    from app.models.crawl_model import CrawlModel
    from app.utils.blocklist import blocklist
    from tests.agent_helpers import add_site
    bad, good = onion(1), onion(2)
    lines = [hashlib.md5(str(i).encode()).hexdigest() for i in range(1500)] + [hashlib.md5(bad.encode()).hexdigest()]
    listed = lambda entries: b'HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nConnection: close\r\n\r\n' + '\n'.join(entries).encode()
    tor.pages['ahmia.fi'] = listed(lines)
    # No TLS in the stand-in for Tor
    real = manager.fetch_data
    manager.fetch_data = lambda url, *a: real(url.replace('https:', 'http:'), *a)
    assert blocklist.update() == 1501 and admin.get('/admin/crawler').json['data']['blocklist']['entries'] == 1501

    tor.pages['redirect.test'] = f'HTTP/1.1 302 Found\r\nLocation: http://www.{bad}/\r\nConnection: close\r\n\r\n'.encode()
    tor.seen.clear()
    for url in (f'http://{bad}/', f'http://www.{bad}/x', 'http://redirect.test/'):
        with pytest.raises(ScrapeFailed, match='list of abuse sites') as e:
            manager.fetch_data(url)
        assert not e.value.retry
    assert [host for _, host, _ in tor.seen] == ['redirect.test']
    manager.fetch_data(f'http://{good}/')

    # Neither the directory nor a button may name it
    site = add_site(db, 'links.test')
    CrawlModel._add_discovered(db, site, [(bad, f'http://{bad}/', 'x', None), (good, f'http://{good}/', 'y', None)])
    db.execute('SELECT host FROM crawl_sites')
    assert {r['host'] for r in db.fetchall()} == {'links.test', good}
    assert CrawlModel.add_site(1, f'http://{bad}/', bad, {}) is None

    tor.pages['ahmia.fi'] = listed(lines[:1100][:700])
    with pytest.raises(ScrapeFailed, match='too short'):
        blocklist.update()
    assert blocklist.has(bad)


def test_report_of_a_page_with_embedded_files(client, db):
    me, case = client(), new_case(client())
    html = '<p>Bread</p>' + ''.join(f'<img src="data:image/png;base64,QUJD{i}QUJD">' for i in range(2))
    page = own(1, 'http://bakery.test/', html)
    me.post(f'/cases/{case}/items', json={'session_id': page})
    report = lambda: me.get(f'/cases/{case}/report').text
    db.execute('SELECT * FROM page_captures')
    capture = db.fetchone()
    assert capture['body_sha256'] == hashlib.sha256(html.encode()).hexdigest() and not capture['is_exact'] and capture['removed_data'] == 2
    text = report()
    assert capture['body_sha256'] in text and capture['saved_sha256'] in text and 'matches the saved page' not in text
    assert ('2 embedded files were removed before saving, so the hash of the received page cannot be computed again. '
            'The saved copy is unchanged since it was saved') in text
    shown = me.get(f'/scrap/my-scraps/{page}/http://bakery.test/').json['data']['capture']
    assert (shown['is_exact'], shown['removed_data'], shown['saved_sha256']) == (False, 2, capture['saved_sha256'])

    from app.models.site_model import SiteModel
    db.execute('SELECT soup_data FROM scraping_sessions')
    saved = db.fetchone()['soup_data']
    for changed in (SiteModel.compress_html('<p>Bread!</p>'), 'broken'):
        db.execute('UPDATE scraping_sessions SET soup_data = %s', (changed,))
        assert 'The saved copy HAS CHANGED since it was saved' in report()
    db.execute('UPDATE scraping_sessions SET soup_data = %s', (saved,))
    # A page from before this check existed
    db.execute('UPDATE page_captures SET saved_sha256 = NULL, removed_data = 0')
    assert 'cannot be checked' in report()


def test_report_of_a_page_with_unreadable_bytes(client, db):
    me, case = client(), new_case(client())
    page = own(1, 'http://bakery.test/', b'<meta charset=utf-8><p>Bread \xff\xfe</p>')
    me.post(f'/cases/{case}/items', json={'session_id': page})
    text = me.get(f'/cases/{case}/report').text
    assert 'do not fit the character set' in text and 'embedded' not in text and 'unchanged since it was saved' in text
