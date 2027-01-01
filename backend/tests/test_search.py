"""Searching one's own saved pages without the model. All names are invented"""
from urllib.parse import quote

from tests.agent_helpers import add_site
from tests.test_chat import own
from tests.test_accounts import anonymous  # noqa: F401
from tests.test_crawler import admin  # noqa: F401
from tests.test_removal import hide

BTC = '1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa'


def find(client, q=None, site=None, offset=0, status=200):
    response = client.get(f"/search?{f'q={quote(q)}' if q is not None else f'site={quote(site)}'}&offset={offset}")
    assert response.status_code == status, response.text
    return response.json['data'] if status == 200 else response.json['error']


def test_titles_addresses_values_and_numbers(client):
    me = client()
    shop = own(1, 'http://shop.test/a', f'<title>Bread shop</title><p>{BTC} a@shop.test only-in-the-text</p>')
    other = own(1, 'http://other.test/', f'<title>Forum</title><p>{BTC}</p>')
    newer = own(1, 'http://shop.test/a', '<title>Bread and butter shop</title>')
    found = find(me, 'SHOP bread')
    assert found['total'] == 1 and [(p['id'], p['versions'], p['title'], p['host']) for p in found['pages']] == [(newer, 2, 'Bread and butter shop', 'shop.test')]
    assert found['values'] == [] and found['page'] is None and found['library_full'] is False
    found = find(me, BTC[:12].lower())
    assert {(v['kind'], v['chain'], v['value'], v['id']) for v in found['values']} == {('crypto', 'bitcoin', BTC, shop), ('crypto', 'bitcoin', BTC, other)} and found['total'] == 0
    assert found['values'][0]['saved_at'] and not found['values_cut']
    for q in (str(shop), f'page {shop}', f'Page {shop}'):
        assert find(me, q)['page']['title'] == 'Bread shop'  # an older version too
    assert find(me, 'only-in-the-text') == {'values': [], 'page': None, 'from_crawler': None, 'library_full': False, 'values_cut': False, 'total': 0, 'pages': []}
    for q in ('', 'ab', '  a '):
        assert find(me, q, status=400) == 'Type at least 3 characters'


def test_nothing_of_somebody_else_is_found(client, anonymous):
    theirs = own(2, 'http://shop.test/', f'<title>Bread shop</title><p>{BTC}</p>')
    mine = own(1, 'http://mine.test/', f'<title>My shop</title><p>{BTC}</p>')
    me = client(1)
    assert [v['id'] for v in find(me, BTC)['values']] == [mine] and find(me, str(theirs))['page'] is None
    assert [p['id'] for p in find(me, 'shop')['pages']] == [mine] and find(me, site='shop.test')['total'] == 0
    me.post(f"/scrap/add/{theirs}/{quote('http://shop.test/', safe='')}")
    assert find(me, site='shop.test')['total'] == 1 and len(find(me, BTC)['values']) == 2
    assert anonymous.get('/search?q=shop').status_code == 401


def test_special_characters_are_what_they_are(client):
    me = client()
    own(1, 'http://a.test/x', '<title>100% bread_shop</title><p>a_b@shop.test axb@shop.test</p>')
    assert find(me, '100%')['total'] == 1 and find(me, '%%%')['total'] == find(me, '___')['total'] == 0
    assert [v['value'] for v in find(me, 'a_b')['values']] == ['a_b@shop.test'] and find(me, '%%%')['values'] == []
    for q in ("' OR 1=1 --", '\u202eabc', '\\\\\\', '"><script>'):
        assert find(me, q)['total'] == 0


def test_in_parts(client):
    me = client()
    for i in range(53):
        own(1, f'http://shop.test/{i}', f'<title>Bread {i}</title><p>{BTC}</p>')
    first, second = find(me, 'bread'), find(me, 'bread', offset=50)
    assert (first['total'], len(first['pages']), len(second['pages'])) == (53, 50, 3) and second['values'] == []
    assert not {p['id'] for p in first['pages']} & {p['id'] for p in second['pages']}


def test_all_pages_of_a_site_also_those_of_the_crawler(admin, client, db):
    pages = [own(1, f'http://shop.test/{i}', f'<title>Bread {i}</title>') for i in range(3)]
    site = add_site(db, 'shop.test', status='approved')
    for i, page in enumerate(pages):
        db.execute("INSERT INTO crawl_pages (id, site_id, url, url_hash, depth, status, last_session_id) VALUES (%s, %s, %s, %s, 0, 'done', %s)", (i + 1, site, f'http://shop.test/{i}', f'h{i}', page))
        db.execute('INSERT INTO crawl_captures (session_id, page_id) VALUES (%s, %s)', (page, i + 1))
    own(1, 'http://sub.shop.test/', '<title>x</title>')
    me = client(2)
    assert find(me, site='shop.test')['total'] == 0
    db.execute('INSERT INTO site_users (user_id, site_id) VALUES (2, %s)', (site,))  # the crawl was approved for them
    own(2, 'http://shop.test/mine', '<title>x</title>')
    found = find(me, site='SHOP.test')
    assert (found['total'], found['from_crawler']) == (4, 3) and {p['host'] for p in found['pages']} == {'shop.test'}
    hide(admin, pages[0])
    assert (find(me, site='shop.test')['total'], find(me, site='shop.test')['from_crawler']) == (3, 2)


def test_a_link_finds_the_site_in_the_directory(admin, client, db):
    site = add_site(db, 'shop.test', status='paused')
    assert admin.get('/admin/crawler/find?host=SHOP.test').json['data'] == {'id': site, 'status': 'paused'}
    assert admin.get('/admin/crawler/find?host=nothing.test').status_code == 404 and client(2).get('/admin/crawler/find?host=shop.test').status_code == 403


def test_an_administrator_finds_a_case_by_number_or_owner(admin, client):
    cases = [client(user).post('/cases', json={'title': 'Secret title'}).json['data']['id'] for user in (1, 2, 2)]
    listed = lambda q: [c['id'] for c in admin.get(f'/admin/cases?{q}').json['data']['cases']]
    assert listed(f'q={cases[1]}') == [cases[1]] and listed('q=user2') == [cases[2], cases[1]] and listed('q=USER') == cases[::-1]
    assert listed('q=er2') == listed('q=%25') == listed('q=Secret') == [] and listed('q=user2&held=1') == []
