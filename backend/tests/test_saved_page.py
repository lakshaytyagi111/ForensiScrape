"""Reading a saved page, taking it along as a file, and using one that a colleague saved. All names and keys are invented"""
import hashlib

import pytest

from app.utils.reading import readable
from tests.agent_helpers import add_site
from tests.test_chat import own
from tests.test_crawler import admin  # noqa: F401
from tests.test_jobs import count, worker  # noqa: F401
from tests.test_removal import hide

URL = 'http://shop.test/a?b=1&c=2'
KEY = '-----BEGIN PGP PUBLIC KEY BLOCK-----\n\nmDMEabc\n-----END PGP PUBLIC KEY BLOCK-----'


def at(kind, page, url=URL):
    from urllib.parse import quote
    return f"/scrap/{kind}/{page}/{quote(url, safe='')}"


# ---- text ----

def test_lines_are_as_on_the_page():
    html = f'''<html><head><title>Title</title><style>p {{}}</style></head><body><!-- comment --><h1>Our  <b>sh</b>op</h1>
        <p>One
        sentence<br>and another</p>loose<ul><li>a</li><li>b</li></ul><table><tr><th>Price</th><td>5</td></tr></table>
        <script>alert(1)</script><p hidden>no</p><p style="display : none">no</p><p aria-hidden="true">no</p>
        <pre>{KEY}</pre><textarea>x\ny</textarea></body></html>'''
    text = readable(html)
    assert text.startswith('Our shop\n\nOne sentence\n\nand another\nloose\n\na\n\nb\n\nPrice 5\n')
    assert KEY in text and 'x\ny' in text and not [w for w in ('Title', 'comment', 'alert', 'no') if w in text.split()]


def test_invisible_characters_are_left_out():
    assert readable('<p>pay\u200bment \u202eabc</p>') == 'payment abc' and readable('') == readable('<br><br>') == ''


@pytest.mark.parametrize('html', ['<div>' * 30000 + 'x', '<p>x</p>' * 30000, '<b>' * 30000 + 'x', 'x<br>' * 30000])
def test_absurd_pages_are_read_quickly(html):
    import time
    started = time.monotonic()
    assert 'x' in readable(html) and time.monotonic() - started < 10


# ---- routes ----

def test_text_and_source_of_a_page(client, db):
    html = '<title>Shop</title><p>Bread</p><script>alert(1)</script><img src="http://shop.test/x.png">'
    page = own(1, URL, html)
    me = client(2)  # saved pages are shared
    assert me.get(at('text', page)).json['data'] == {'text': 'Bread'}
    assert me.get(at('source', page)).json['data'] == {'source': html}
    for kind in ('text', 'source', 'file'):
        assert me.get(at(kind, page, 'http://shop.test/')).status_code == me.get(at(kind, page + 1)).status_code == 404  # no trying out of numbers
    db.execute("UPDATE scraping_sessions SET soup_data = NULL")
    assert [me.get(at(kind, page)).json['code'] for kind in ('text', 'source', 'file')] == ['no_source'] * 3
    assert me.get(at('my-scraps', page)).json['data']['has_source'] is False


def test_the_file_has_the_hash_on_the_screen(client, db):
    me = client()
    for host, html in (('exact.test', '<p>Brot für dich</p>'), ('copy.test', '<p>Brot</p><img src="data:image/png;base64,QUJDQUJD">')):
        url = f'http://{host}/'
        page = own(1, url, html)
        capture = me.get(at('my-scraps', page, url)).json['data']['capture']
        answer = me.get(at('file', page, url))
        assert hashlib.sha256(answer.data).hexdigest() == capture['body_sha256' if capture['is_exact'] else 'saved_sha256']
        assert answer.headers['Content-Type'] == 'text/plain' and answer.headers['X-Content-Type-Options'] == 'nosniff'
        assert answer.headers['Content-Disposition'] == f'attachment; filename="page-{page}.html.txt"'
        assert 'sandbox' in answer.headers['Content-Security-Policy']
        assert capture['is_exact'] is (host == 'exact.test')


def test_the_file_is_in_the_charset_that_was_received(client, worker, db, tor):
    from tests.test_jobs import run_next, submit
    body = '<title>Käse</title><p>für 5</p>'.encode('latin-1')
    tor.pages['old.test'] = b'HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=iso-8859-1\r\nConnection: close\r\n\r\n' + body
    me = client()
    submit(me, 'http://old.test/')
    run_next(worker, db)
    db.execute('SELECT id FROM scraping_sessions')
    page = db.fetchone()['id']
    assert me.get(at('file', page, 'http://old.test/')).data == body and 'für 5' in me.get(at('text', page, 'http://old.test/')).json['data']['text']


def test_contacts_are_shown(client, db):
    page = own(1, URL, '<p>a@shop.test <a href="https://t.me/bread_shop">Telegram</a></p>')
    found = client().get(at('my-scraps', page)).json['data']
    assert {'kind': 'telegram', 'value': 'bread_shop'} in found['contacts']
    assert [e['email'] for e in found['emails']] == ['a@shop.test'] and not [c for c in found['contacts'] if c['kind'] in ('email', 'crypto')]


# ---- a page of a colleague ----

def test_add_a_page_of_a_colleague(client, db, tor):
    page, me = own(1, URL, '<title>Shop</title><p>Bread</p>'), client(2)
    case = me.post('/cases', json={'title': 'Mine'}).json['data']['id']
    assert me.get(at('my-scraps', page)).json['data']['mine'] is False
    assert me.post(f'/cases/{case}/items', json={'session_id': page}).status_code == 404

    assert me.post(at('add', page, 'http://shop.test/')).status_code == me.post(at('add', page + 1)).status_code == 404
    assert me.post(at('add', page)).status_code == me.post(at('add', page)).status_code == 200  # twice changes nothing
    assert count(db, 'scrape_jobs') == 1 and not tor.seen
    answer = me.get(at('my-scraps', page))
    assert answer.json['data']['mine'] is True and 'user1' not in answer.text
    assert [s['id'] for s in me.get('/scrap/my-scraps').json['data']] == [page]
    assert me.post(f'/cases/{case}/items', json={'session_id': page}).status_code == 200
    assert me.get(at('my-scraps', page)).json['data']['cases'] == [{'id': case, 'title': 'Mine'}]
    assert client(1).get(at('my-scraps', page)).json['data']['cases'] == []  # of the others it says nothing
    used = {u['name']: u['used'] for u in me.get('/limits').json['data']}
    assert used['scrapes_per_hour'] == 0


def test_a_hidden_page_cannot_be_added(admin, client, db):
    page = own(1, URL, '<p>Bread</p>')
    hide(admin, page)
    assert client(2).post(at('add', page)).status_code == 404 and count(db, 'scrape_jobs') == 0


def test_a_crawled_page_is_listed_only_if_it_was_added(admin, client, db):
    page, site = own(1, URL, '<p>Bread</p>'), add_site(db, 'shop.test', status='approved')
    db.execute("INSERT INTO crawl_pages (id, site_id, url, url_hash, depth, status, last_session_id) VALUES (1, %s, %s, 'x', 0, 'done', %s)", (site, URL, page))
    db.execute('INSERT INTO crawl_captures (session_id, page_id) VALUES (%s, 1)', (page,))
    me = client(2)
    assert admin.get('/scrap/my-scraps').json['data'] == me.get('/scrap/my-scraps').json['data'] == []
    assert me.get(at('my-scraps', page)).json['data']['mine'] is False
    db.execute('INSERT INTO site_users (user_id, site_id) VALUES (2, %s)', (site,))  # the crawl was approved for them
    assert me.get(at('my-scraps', page)).json['data']['mine'] is True and me.get('/scrap/my-scraps').json['data'] == []
    me.post(at('add', page))
    assert len(me.get('/scrap/my-scraps').json['data']) == 1
