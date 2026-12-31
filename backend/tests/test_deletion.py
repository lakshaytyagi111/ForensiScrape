"""Cases on hold, and pages that are deleted permanently: nothing of them may stay anywhere. All hosts and texts are invented"""
import json
import threading
import time

import pymysql
import pytest

from app.utils.url_utils import url_hash
from tests.agent_helpers import BTC, add_site
from tests.test_accounts import second_connection
from tests.test_agents import ollama, work  # noqa: F401
from tests.test_chat import ask, own, reply, step, turns
from tests.test_crawler import admin  # noqa: F401
from tests.test_identifiers import onion
from tests.test_jobs import count, run_next, status, submit, worker  # noqa: F401
from tests.test_removal import hide, in_background, log, report, restore, state

URL = 'http://a.test/quokka-path'
PAGE = (f'<title>Zanzibar bakery</title><h1>Zanzibar</h1><p>Quokka bread every morning, write to baker@sourdough.test or pay {BTC}</p>'
        f'<a href="http://{onion(3)}/x">walrus club</a><img src="http://a.test/ocelot.png" alt="ocelot">'
        + '<div class="numbat"><ul><li>one</li><li>two</li></ul></div>' * 12)
SECRETS = ('zanzibar', 'quokka', 'sourdough', 'walrus', 'ocelot', 'numbat', BTC.lower())

# Every column with the number of a page, and what a deleted page leaves there. A new one must be added here, and to deletion_model.py
GONE, NUMBER = 'no row', 'the number, without content'
COLUMNS = {
    ('scraped_emails', 'session_id'): GONE, ('scraped_crypto_addresses', 'session_id'): GONE, ('scraped_images', 'session_id'): GONE,
    ('scraped_urls', 'session_id'): GONE, ('scraped_redirects', 'session_id'): GONE, ('page_captures', 'session_id'): GONE,
    ('page_fingerprints', 'session_id'): GONE, ('similarity_index', 'session_id'): GONE, ('crawl_captures', 'session_id'): GONE,
    ('crawl_pages', 'last_session_id'): GONE, ('alerts', 'session_id'): GONE, ('case_items', 'session_id'): GONE,
    ('removed_pages', 'session_id'): NUMBER, ('run_pages', 'session_id'): NUMBER, ('case_item_pages', 'session_id'): NUMBER,
    ('scrape_jobs', 'session_id'): NUMBER}


def delete(admin, *ids, confirm=None, status=200):
    """Without confirm: the number that the server names"""
    if confirm is None:
        answer = admin.post('/admin/removed/delete', json={'ids': list(ids)})
        confirm = answer.json.get('pages') if answer.status_code == 409 else None
    response = admin.post('/admin/removed/delete', json={'ids': list(ids), 'confirm': confirm})
    assert response.status_code == status, response.text
    return response.json


def maintain():
    from app.models.deletion_model import delete_next
    return delete_next()


def new_case(client, *pages):
    case = client.post('/cases', json={'title': 'A case'}).json['data']['id']
    for page in pages:
        assert client.post(f'/cases/{case}/items', json={'session_id': page}).status_code == 200
    return case


def hold(client, case, on=True, admin=False, status=200):
    response = client.put(f"{'/admin' if admin else ''}/cases/{case}/hold", json={'on': on})
    assert response.status_code == status, response.text
    return response.json


def tables(db):
    db.execute("SELECT TABLE_NAME AS name FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE'")
    return [row['name'] for row in db.fetchall()]


def everything(db):
    """{table: all that is in it}, whatever the columns are called"""
    result = {}
    for table in tables(db):
        db.execute(f'SELECT * FROM `{table}`')
        result[table] = '\n'.join(' '.join(v.decode('latin-1') if isinstance(v, bytes) else str(v) for v in row.values()) for row in db.fetchall()).lower()
    return result


def places(db, session_id):
    """Columns that hold the number of this page"""
    return {key for key in COLUMNS if db.execute(f'SELECT 1 FROM `{key[0]}` WHERE `{key[1]}` = %s LIMIT 1', (session_id,)) and db.fetchall()}


@pytest.fixture
def world(admin, db, work, ollama):
    """One page that left something in every table"""
    class World:
        page = own(1, URL, PAGE, {'Server': 'quokka-server'})
        twin = own(1, 'http://twin.test/', PAGE.replace('Quokka', 'Fresh').replace('quokka', 'fresh').replace('Zanzibar', 'Twin').replace('walrus', 'seal')
                   .replace('ocelot', 'cat').replace('sourdough', 'twin').replace(BTC, '').replace('numbat', 'box'))
        site = add_site(db, 'a.test', category='forum', status='approved')
        club = add_site(db, onion(3), link_text='walrus club')
    db.execute("UPDATE crawl_sites SET title = 'Zanzibar bakery', start_url = %s, last_error = %s WHERE id = %s",
               (URL, f'Redirects to {URL}, which was not opened', World.site))
    db.execute('INSERT INTO scraped_redirects (session_id, redirect_url, redirect_order) VALUES (%s, %s, 0)', (World.page, URL + '/old'))
    rows = [(URL, 'done', World.page, None), (URL + '/copy', 'duplicate', World.page, f'Same page as {URL}'),
            (URL + '/', 'skipped', None, f'Another address or language of {URL}'), ('http://a.test/fine', 'done', None, None),
            ('http://a.test/door', 'skipped', None, f'Redirects to {URL}, which was not opened')]
    for url, state_, session_id, error in rows:
        db.execute("""INSERT INTO crawl_pages (site_id, url, url_hash, depth, status, last_session_id, last_sha256, last_error)
                      VALUES (%s, %s, %s, 1, %s, %s, 'abc', %s)""", (World.site, url, url_hash(url), state_, session_id, error))
    db.execute('INSERT INTO crawl_captures (session_id, page_id) VALUES (%s, 1)', (World.page,))
    db.execute("""INSERT INTO scrape_jobs (id, user_id, url, url_hash, status, session_id, run_after, created_at, updated_at) VALUES
                  ('done', 1, %s, %s, 'done', %s, NOW(), NOW(), NOW()), ('failed', 2, %s, %s, 'failed', NULL, NOW(), NOW(), NOW()),
                  ('waiting', 2, %s, %s, 'queued', NULL, NOW(), NOW(), NOW())""", (URL, url_hash(URL), World.page, *(URL, url_hash(URL)) * 2))
    db.execute("INSERT INTO watches (id, user_id, kind, value, created_at) VALUES (1, 1, 'word', 'bread', NOW())")
    db.execute("INSERT INTO alerts (watch_id, session_id, detail, created_at) VALUES (1, %s, 'Quokka bread', NOW())", (World.page,))
    World.chat = ask(admin, 'What do they bake?')
    db.execute("""INSERT INTO chat_requests (chat_id, user_id, kind, url, url_hash, origin, note, status, job_id, created_at, expires_at) VALUES
                  (%s, 1, 'scrape', %s, %s, 'typed', 'Quokka', 'approved', 'done', NOW(), NOW()), (%s, 1, 'crawl', %s, %s, 'typed', NULL, 'waiting', NULL, NOW(), NOW())""",
               (World.chat, URL, url_hash(URL)) * 2)
    World.run = work(step('read_page', World.page), step('answer'), reply('Quokka bread', World.page, 'Quokka bread every morning'))['id']
    World.case = new_case(admin, World.page)
    assert admin.post(f'/cases/{World.case}/items', json={'run_id': World.run}).status_code == 200
    assert admin.post(f'/cases/{World.case}/items', json={'note': 'Call them'}).status_code == 200
    db.execute("""INSERT INTO agent_runs (agent, subject, input, requested_by, status, output, created_at)
                  VALUES ('triage', %s, '{}', 1, 'proposed', %s, NOW())""",
               (onion(3), json.dumps({'evidence': [{'source': 'link', 'quote': 'walrus club'}]})))
    return World


# ---- nothing stays ----

def test_every_column_with_a_page_number_is_known(db):
    """A new table for something of a page: say here what deletion does with it, and do it in deletion_model.remove_content()"""
    db.execute("""SELECT TABLE_NAME AS t, COLUMN_NAME AS c FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                  AND COLUMN_NAME LIKE '%session\\_id%'""")
    found = {(row['t'], row['c']) for row in db.fetchall()} - {('visible_sessions', 'session_id')}
    assert found == set(COLUMNS)


def test_nothing_of_the_page_stays(admin, client, db, world):
    before = everything(db)
    assert places(db, world.page) == set(COLUMNS) - {('removed_pages', 'session_id')}  # else this test would prove nothing
    # In every table that can hold text of a page
    assert {t for t, text in before.items() if any(s in text for s in SECRETS)} == {
        'scraping_sessions', 'scraped_emails', 'scraped_crypto_addresses', 'scraped_images', 'scraped_urls', 'scraped_redirects', 'page_captures',
        'page_fingerprints', 'crawl_sites', 'crawl_pages', 'scrape_jobs', 'alerts', 'agent_runs', 'case_items',
        'chat_requests'}
    db.execute('SELECT body_sha256, content_sha256 FROM page_captures WHERE session_id = %s', (world.page,))
    hashes = db.fetchone()
    report(client(2), world.page, URL)
    delete(admin, world.page)
    assert state(db, world.page)['state'] == 'deleting' and maintain() == 1 and maintain() == 0

    after = everything(db)
    for table, text in after.items():
        assert not [s for s in SECRETS if s in text], (table, text)
        assert table == 'removed_pages' or not [h for h in hashes.values() if h in text], table
    assert places(db, world.page) == {key for key, left in COLUMNS.items() if left == NUMBER}
    row = state(db, world.page)
    assert (row['state'], row['host'], row['url_hash']) == ('deleted', None, url_hash(URL))
    assert (row['body_sha256'], row['content_sha256']) == tuple(hashes.values())
    assert log(db)[-2:] == [f'Ordered the permanent deletion of 1 page: {world.page}', f'Deleted page {world.page} permanently']


def test_what_people_see_afterwards(admin, client, db, world):
    hide(admin, world.page)
    delete(admin, world.page)
    maintain()
    turn = turns(admin, world.chat)[0]
    assert turn['question'] == 'What do they bake?' and turn['output'] is None and turn['removed'] and 'removed' in turn['error']
    items = admin.get(f'/cases/{world.case}').json['data']['items']
    assert [i['kind'] for i in items] == ['removed', 'removed', 'note'] and 'deleted permanently on 20' in items[0]['content']['text']
    html = admin.get(f'/cases/{world.case}/report').text
    assert html.count('deleted permanently on 20') == 2 and 'Call them' in html
    assert admin.get('/scrap/jobs/done/result').json['code'] == 'removed' and admin.get(f'/scrap/my-scraps/{world.page}/{URL}').status_code == 404
    site = admin.get(f'/admin/crawler/sites/{world.site}').json['data']
    assert site['removed_pages'] == 3 and {p['url'] for p in site['pages']} == {'http://a.test/fine', 'http://a.test/door'}
    assert site['start_url'] == 'http://a.test/' and site['title'] is None
    row = admin.get('/admin/removed?state=deleted').json['data']['pages'][0]
    assert row['host'] is None and row['decided_by'] == 'user1' and row['on_hold'] is False
    assert restore(admin, world.page)['data'] == {'changed': 0} and hide(admin, world.page)['data'] == {'changed': 0}
    assert report(client(2), world.page, URL).status_code == 404
    assert delete(admin, world.page)['data'] == {'deleting': 0, 'held': []}


def test_it_does_not_come_back(admin, client, db, worker, tor):
    tor.pages.update({'door.test': f'HTTP/1.1 302 Found\r\nLocation: {URL}\r\nContent-Length: 0\r\n\r\n'.encode(), 'a.test': PAGE.encode(), 'copy.test': PAGE.encode()})
    submit(client(1), 'http://door.test/')
    run_next(worker, db)
    page = client(1).get('/scrap/my-scraps').json['data'][0]['id']
    hide(admin, page)
    waiting = submit(client(2), 'http://copy.test/')
    delete(admin, page)
    maintain()
    for url in (URL, 'http://door.test/'):
        assert client(2).post('/scrap/jobs', json={'url': url}).json['code'] == 'removed'
    run_next(worker, db)
    assert 'removed' in status(client(2), waiting)['message'] and count(db, 'scraping_sessions') == 0


def test_the_crawler_leaves_it_alone(admin, db, world):
    from app.models.crawl_model import CrawlModel
    hide(admin, world.page)
    delete(admin, world.page)
    maintain()
    assert admin.post(f'/admin/crawler/sites/{world.site}/crawl-again').status_code == 200
    db.execute("SELECT url FROM crawl_pages WHERE status = 'queued'")
    assert {row['url'] for row in db.fetchall()} == {'http://a.test/fine', 'http://a.test/door'}
    CrawlModel._add_pages(db, world.site, [URL], 1, 9)
    assert count(db, 'crawl_pages') == 5


def test_a_page_without_technical_data(admin, db):
    """As saved by the first version"""
    page = own(1, 'http://old.test/x', '<p>Quokka</p>')
    db.execute('DELETE FROM page_captures')
    hide(admin, page)
    delete(admin, page)
    assert maintain() == 1 and count(db, 'scraping_sessions') == 0


def test_another_page_takes_its_place_in_the_index(admin, db):
    from app.models.fingerprint_model import FingerprintModel
    older, newer = own(1, 'http://a.test/1', PAGE), own(1, 'http://a.test/2', PAGE + '<p>more</p>')
    twin = own(1, 'http://twin.test/', PAGE.replace('Zanzibar', 'Twin'))
    assert [r['session_id'] for r in FingerprintModel.find_related(twin)] == [newer]
    hide(admin, newer)
    delete(admin, newer)
    maintain()
    assert [r['session_id'] for r in FingerprintModel.find_related(twin)] == [older]


def test_a_restored_page_is_found_again(admin, db):
    from app.models.fingerprint_model import FingerprintModel
    older, newer = own(1, 'http://a.test/1', PAGE), own(1, 'http://a.test/2', PAGE + '<p>more</p>')
    twin = own(1, 'http://twin.test/', PAGE.replace('Zanzibar', 'Twin'))
    hide(admin, older)
    hide(admin, newer)
    delete(admin, newer)
    maintain()
    restore(admin, older)
    assert [r['session_id'] for r in FingerprintModel.find_related(twin)] == [older]


def test_a_large_page(admin, db):
    links = ''.join(f'<a href="http://x{i}.test/{i}">link {i}</a>' for i in range(10_000))
    page = own(1, URL, f'<title>Many</title>{links}')
    assert count(db, 'scraped_urls') == 10_000
    hide(admin, page)
    delete(admin, page)
    started = time.monotonic()
    assert maintain() == 1 and count(db, 'scraped_urls') == 0 and time.monotonic() - started < 10


# ---- only when an administrator says so ----

def test_nothing_is_deleted_by_itself(client, admin, db):
    from app.models.removal_model import RemovalModel
    pages = [own(1, f'http://p{i}.test/', f'<p>text {i}</p>') for i in range(3)]
    report(client(2), pages[0], 'http://p0.test/')
    hide(admin, pages[1])
    admin.put('/admin/crawler/sites', json={'ids': [add_site(db, 'p2.test')], 'status': 'blocked'})
    db.execute('UPDATE removed_pages SET hidden_at = NOW() - INTERVAL 5 YEAR, decided_at = IF(decided_at IS NULL, NULL, NOW() - INTERVAL 5 YEAR)')
    for _ in range(3):
        RemovalModel.sweep()
        assert maintain() == 0
    assert [state(db, p)['state'] for p in pages] == ['hidden'] * 3 and count(db, 'scraping_sessions') == 3


def test_a_page_that_always_fails_keeps_no_other_waiting(admin, db, monkeypatch):
    """Such as one so large that the database does not answer in time"""
    import pymysql
    from app.models import deletion_model
    pages = [own(1, f'http://p{i}.test/', f'<p>text {i}</p>') for i in range(2)]
    hide(admin, *pages)
    assert delete(admin, *pages, confirm=2)['data']['deleting'] == 2
    real = deletion_model.remove_content

    def slow(cursor, session_id, judged=False):
        if session_id == pages[0]:
            raise pymysql.err.OperationalError(2013, 'Lost connection to MySQL server during query (timed out)')
        real(cursor, session_id, judged)

    monkeypatch.setattr(deletion_model, 'remove_content', slow)
    assert [deletion_model.delete_next(seconds=-1) for _ in range(2)] == [0, 1]  # each time only one page is tried
    assert [state(db, p)['state'] for p in pages] == ['deleting', 'deleted']
    monkeypatch.setattr(deletion_model, 'remove_content', real)
    assert maintain() == 1 and state(db, pages[0])['state'] == 'deleted'


def test_only_administrators_delete(client, db, world):
    assert client(2).post('/admin/removed/delete', json={'ids': [world.page], 'confirm': 1}).status_code == 403
    assert client(2).get('/admin/cases').status_code == 403


def test_only_hidden_pages_are_deleted(admin, db):
    hidden, seen, kept = (own(1, f'http://p{i}.test/', f'<p>text {i}</p>') for i in range(3))
    hide(admin, hidden, kept)
    restore(admin, kept)
    answer = delete(admin, hidden, seen, kept, 999, confirm=4, status=409)
    assert answer['code'] == 'not_hidden' and answer['error'].endswith(f'{seen}, {kept}, 999') and state(db, hidden)['state'] == 'hidden'


@pytest.mark.parametrize('confirm', [None, 0, 1, 3])
def test_the_number_must_be_confirmed(admin, db, confirm):
    pages = [own(1, URL, f'<p>version {i}</p>') for i in range(2)]
    hide(admin, pages[0])
    answer = admin.post('/admin/removed/delete', json={'ids': [pages[0]], 'confirm': confirm})
    assert answer.status_code == 409 and answer.json == {
        'success': False, 'code': 'confirm', 'pages': 2, 'held': [], 'error': '2 pages are deleted permanently, copies included. Confirm this number'}
    assert maintain() == 0
    assert delete(admin, pages[0], confirm=2)['data'] == {'deleting': 2, 'held': []} and maintain() == 2


@pytest.mark.parametrize('data', [{}, {'ids': []}, {'ids': ['1'], 'confirm': 1}, {'ids': [1], 'confirm': True}, {'ids': [1], 'confirm': '1'}])
def test_bad_requests(admin, data):
    assert admin.post('/admin/removed/delete', json=data).status_code == 400


# ---- copies and versions ----

def test_what_goes_with_a_page(admin, client, db):
    """Exactly what restoring would bring back: every copy, and the versions that were hidden with it"""
    old, new = own(1, URL, '<p>Quokka one</p>'), own(1, URL, '<p>Quokka two</p>')
    mirror, other = own(2, 'http://mirror.test/', '<p>Quokka two</p>'), own(1, 'http://a.test/other', '<p>Something else</p>')
    report(client(2), new, URL)
    late = own(1, 'http://late.test/', '<p>Quokka two</p>')  # saved in the moment of the report
    assert delete(admin, new)['data'] == {'deleting': 4, 'held': []} and maintain() == 4
    assert [(state(db, p) or {}).get('state') for p in (old, new, mirror, late, other)] == ['deleted'] * 4 + [None]
    assert count(db, 'scraping_sessions') == 1


def test_a_version_that_was_checked_stays(admin, db):
    """Its address is the same, but an administrator found this content harmless"""
    fine = own(1, URL, '<p>harmless</p>')
    hide(admin, fine)
    restore(admin, fine)
    bad = own(1, URL, '<p>Quokka</p>')
    db.execute("""INSERT INTO crawl_pages (id, site_id, url, url_hash, depth, status, last_session_id)
                  VALUES (1, %s, %s, 'h', 0, 'done', %s)""", (add_site(db, 'a.test', status='approved'), URL, bad))
    db.execute('INSERT INTO crawl_captures (session_id, page_id) VALUES (%s, 1), (%s, 1)', (fine, bad))
    hide(admin, bad)
    assert delete(admin, bad)['data']['deleting'] == 1 and maintain() == 1
    assert admin.get(f'/scrap/my-scraps/{fine}/{URL}').status_code == 200
    db.execute('SELECT url, last_session_id FROM crawl_pages')
    assert db.fetchone() == {'url': URL, 'last_session_id': fine}


def test_a_held_page_keeps_all_its_content(admin, client, db):
    """A copy of it is deleted, by the same content and by the same address"""
    held, copy, version = own(1, URL, PAGE), own(1, 'http://copy.test/', PAGE), own(1, URL, PAGE + '<p>newer</p>')
    case = new_case(admin, held)
    hold(admin, case)
    hide(admin, held)

    def content():
        db.execute('SELECT * FROM scraping_sessions WHERE id = %s', (held,))
        rows = [db.fetchone()]
        for table, column in COLUMNS:
            if table not in ('similarity_index', 'removed_pages'):
                db.execute(f'SELECT * FROM {table} WHERE {column} = %s', (held,))
                rows.append((table, list(db.fetchall())))
        return rows
    before = content()
    answer = delete(admin, held, status=409)
    assert answer['code'] == 'on_hold' and str(held) in answer['error']
    assert admin.post('/admin/removed/delete', json={'ids': [copy]}).json == {
        'success': False, 'code': 'confirm', 'pages': 1, 'held': [held], 'error': '1 page is deleted permanently, copies included. Confirm this number'}
    # The newer version belongs to the held page, not to the copy, so it is named itself
    assert delete(admin, copy, version)['data'] == {'deleting': 2, 'held': [held]} and maintain() == 2
    assert content() == before and state(db, held)['state'] == 'hidden' and state(db, version)['state'] == state(db, copy)['state'] == 'deleted'
    assert {p['id']: p['on_hold'] for p in admin.get('/admin/removed').json['data']['pages']} == {held: True, copy: False, version: False}
    # Restored, it is complete. And once the hold is lifted it can be deleted
    restore(admin, held)
    assert admin.get(f'/scrap/my-scraps/{held}/{URL}').status_code == 200 and admin.get(f'/cases/{case}').json['data']['items'][0]['kind'] == 'page'
    hide(admin, held)
    hold(admin, case, on=False, admin=True)
    assert delete(admin, held)['data']['deleting'] == 1 and maintain() == 1


def test_an_answer_in_a_held_case_holds_every_page_it_used(admin, db, world):
    hold(admin, world.case)
    db.execute('DELETE FROM case_items WHERE session_id IS NOT NULL')  # only the answer is left
    hide(admin, world.page)
    assert delete(admin, world.page, status=409)['code'] == 'on_hold'


# ---- the hold ----

def test_a_held_case_cannot_be_changed(client, admin, db):
    me, page = client(2), own(2, URL, PAGE)
    case = new_case(me, page)
    assert me.get(f'/cases/{case}').json['data']['hold_at'] is None
    hold(me, case)
    hold(me, case)  # again: nothing happens
    data = me.get(f'/cases/{case}').json['data']
    assert data['hold_at'] and me.get('/cases').json['data'][0]['hold_at'] == data['hold_at']
    for answer in (me.put(f'/cases/{case}', json={'title': 'New'}), me.put(f'/cases/{case}', json={'notes': 'x', 'closed': True}), me.delete(f'/cases/{case}'),
                   me.delete(f"/cases/{case}/items/{data['items'][0]['id']}")):
        assert answer.status_code == 409 and answer.json['code'] == 'on_hold'
    assert me.post(f'/cases/{case}/items', json={'note': 'more'}).status_code == 200  # adding is allowed
    assert me.put(f'/cases/{case}', json={'closed': True}).status_code == 200
    assert hold(me, case, on=False, status=403)['code'] == 'admin_only'
    hold(admin, case, on=False, admin=True)
    assert log(db, 'cases') == [f'Put case {case} on hold', f'Lifted the hold of case {case}']
    assert me.delete(f'/cases/{case}').status_code == 200


def test_who_may_set_a_hold(client, admin, db):
    case = new_case(client(2))
    hold(admin, case, status=404)  # an administrator is not the owner, and uses the other route
    assert client(2).put(f'/admin/cases/{case}/hold', json={'on': True}).status_code == 403
    hold(admin, case, admin=True)
    hold(admin, 999, admin=True, status=404)
    for data in ({}, {'on': 1}, {'on': None}, {'on': True, 'x': 1}):
        assert client(2).put(f'/cases/{case}/hold', json=data).status_code == 400
    other = new_case(client(2))
    listing = admin.get('/admin/cases').json['data']
    assert [c['id'] for c in listing['cases']] == [other, case] and not listing['more'] and 'A case' not in str(listing)
    held = admin.get('/admin/cases?held=1').json['data']['cases']
    assert len(held) == 1 and set(held[0]) == {'id', 'owner', 'created_at', 'hold_at', 'hold_by'}
    assert (held[0]['id'], held[0]['owner'], held[0]['hold_by']) == (case, 'user2', 'user1')
    db.execute("INSERT INTO cases (user_id, title, notes, created_at, updated_at) SELECT 2, 't', '', NOW(), NOW() FROM information_schema.COLUMNS LIMIT 60")
    assert admin.get('/admin/cases').json['data']['more'] and len(admin.get('/admin/cases?offset=50').json['data']['cases']) == 12


# ---- a stop in the middle ----

class Stop(BaseException):
    """The process dies"""


def test_a_stop_at_any_moment(admin, client, db, world, monkeypatch):
    """Before each single query of a deletion. The next start continues, and nobody ever sees the page"""
    import app.db_pool as pool
    hide(admin, world.page)
    delete(admin, world.page)
    whole, left = everything(db), [0]
    real = pymysql.cursors.DictCursor.execute

    def execute(cursor, *args):
        if left[0] == 1:
            raise Stop()
        left[0] -= 1
        return real(cursor, *args)
    stopped = 0
    while True:
        with monkeypatch.context() as patch:
            left[0] = stopped + 1
            patch.setattr(pymysql.cursors.DictCursor, 'execute', execute)
            try:
                done = maintain()
            except Stop:
                done = None
        assert client(1).get(f'/scrap/my-scraps/{world.page}/{URL}').status_code == 404 and turns(admin, world.chat)[0]['output'] is None
        if done is not None:
            break
        stopped += 1
        db.execute('SELECT (SELECT COUNT(*) FROM scraping_sessions WHERE id = %s) AS page', (world.page,))
        half = db.fetchone()['page']
        now = everything(db)
        assert state(db, world.page)['state'] == 'deleting' and half == 1
        # Only the directory may be cleaned before the transaction. All else is whole
        assert [t for t in now if now[t] != whole[t] and t not in ('crawl_sites', 'crawl_pages', 'agent_runs', 'request_logs')] == []
    assert done == 1 and stopped > 40 and pool.db_pool
    assert not [(t, s) for t, text in everything(db).items() for s in SECRETS if s in text]


def test_one_page_that_fails_does_not_stop_the_others(admin, db, monkeypatch, caplog):
    from app.models import deletion_model
    pages = [own(1, f'http://p{i}.test/', f'<p>text {i}</p>') for i in range(3)]
    hide(admin, *pages)
    delete(admin, *pages)
    real = deletion_model.remove_content

    def fails(cursor, session_id, judged):
        if session_id == pages[0]:
            raise ValueError('quokka')
        real(cursor, session_id, judged)
    monkeypatch.setattr(deletion_model, 'remove_content', fails)
    assert maintain() == 2 and state(db, pages[0])['state'] == 'deleting' and 'quokka' not in caplog.text and f'Page {pages[0]}' in caplog.text
    monkeypatch.undo()
    assert maintain() == 1


# ---- races, with real transactions ----

def pause(monkeypatch, target, name):
    """Stop in this function until go is set"""
    real = getattr(target, name)

    class Paused:
        reached, go = threading.Event(), threading.Event()

    def wrapper(*args, **options):
        Paused.reached.set()
        assert Paused.go.wait(10)
        return real(*args, **options)
    monkeypatch.setattr(target, name, wrapper)
    return Paused


@pytest.mark.parametrize('by_admin', [True, False])
def test_a_hold_while_the_page_is_deleted(admin, db, world, monkeypatch, by_admin):
    """The deletion was first: the hold waits, and then finds the entries empty"""
    from app.models import deletion_model
    hide(admin, world.page)
    delete(admin, world.page)
    paused = pause(monkeypatch, deletion_model, 'remove_content')
    deleting, result = in_background(maintain)
    assert paused.reached.wait(10)
    holding, held = in_background(lambda: hold(admin, world.case, admin=by_admin))
    time.sleep(0.4)
    assert not held  # it waits
    paused.go.set()
    deleting.join(15), holding.join(15)
    assert result == [1] and held and state(db, world.page)['state'] == 'deleted'
    data = admin.get(f'/cases/{world.case}').json['data']
    assert data['hold_at'] and [i['kind'] for i in data['items']] == ['removed', 'removed', 'note']


def test_a_deletion_while_the_hold_is_set(admin, db, world):
    """The hold was first, but is not saved yet: the deletion waits, and then leaves everything as it is"""
    hide(admin, world.page)
    delete(admin, world.page)
    before = {t: text for t, text in everything(db).items() if t not in ('removed_pages', 'crawl_log', 'cases', 'request_logs', 'crawl_sites', 'crawl_pages', 'agent_runs')}
    with second_connection(db) as conn:
        conn.begin()
        conn.cursor().execute('UPDATE cases SET hold_at = NOW(), hold_by = 1 WHERE id = %s', (world.case,))
        deleting, result = in_background(maintain)
        time.sleep(0.4)
        assert not result
        conn.commit()
        deleting.join(15)
    assert result == [0] and state(db, world.page)['state'] == 'hidden'
    after = everything(db)
    assert before == {t: after[t] for t in before}
    assert log(db)[-1] == f'Did not delete page {world.page}: a case on hold uses it. It stays hidden'
    restore(admin, world.page)
    assert [i['kind'] for i in admin.get(f'/cases/{world.case}').json['data']['items']] == ['page', 'answer', 'note']


def test_a_hold_while_the_deletion_is_ordered(admin, db, world):
    hide(admin, world.page)
    with second_connection(db) as conn:
        conn.begin()
        conn.cursor().execute('UPDATE cases SET hold_at = NOW(), hold_by = 1 WHERE id = %s', (world.case,))
        thread, answer = in_background(lambda: admin.post('/admin/removed/delete', json={'ids': [world.page], 'confirm': 1}))
        time.sleep(0.4)
        assert not answer
        conn.commit()
        thread.join(15)
    assert answer[0].status_code == 409 and answer[0].json['code'] == 'on_hold' and state(db, world.page)['state'] == 'hidden'


def test_many_holds_and_deletions_at_once(admin, db):
    """Whoever is first: either the entry is whole and the page is there, or both are gone"""
    outcomes = set()
    for round_ in range(12):
        page = own(1, f'http://r{round_}.test/', f'<p>Quokka {round_}</p>')
        case = new_case(admin, page)
        hide(admin, page)
        delete(admin, page)
        first, second = (maintain, lambda: hold(admin, case)) if round_ % 2 else (lambda: hold(admin, case), maintain)
        threads = [in_background(first)[0], in_background(second)[0]]
        for thread in threads:
            thread.join(15)
        maintain()
        db.execute('SELECT kind, content FROM case_items WHERE case_id = %s', (case,))
        item = db.fetchone()
        there = db.execute('SELECT 1 FROM scraping_sessions WHERE id = %s', (page,))
        db.fetchall()
        assert (state(db, page)['state'], item['kind'], bool(there)) in (('hidden', 'page', True), ('deleted', 'removed', False))
        outcomes.add(item['kind'])
    assert outcomes  # which one wins is chance


def test_a_page_is_added_to_a_held_case_while_it_is_deleted(admin, db, monkeypatch):
    """It was read before it was hidden, and arrives after it was deleted"""
    from app.models import case_model
    page, case = own(1, URL, PAGE), new_case(admin)
    hold(admin, case)
    paused = pause(monkeypatch, case_model.RemovalModel, 'any_removed')
    adding, answer = in_background(lambda: admin.post(f'/cases/{case}/items', json={'session_id': page}).status_code)
    assert paused.reached.wait(10)
    monkeypatch.undo()
    from app.models.removal_model import RemovalModel
    with second_connection(db) as conn:  # as hide() and delete() would, without waiting for the locked case
        conn.cursor().execute("INSERT INTO removed_pages (session_id, state, reason, hidden_at) VALUES (%s, 'deleting', 'admin', NOW())", (page,))
        conn.commit()
    assert maintain() == 1 and RemovalModel.is_removed(page)
    paused.go.set()
    adding.join(15)
    assert answer == [404] and count(db, 'case_items') == 0


def test_an_agent_answers_while_the_page_is_deleted(admin, db, work, ollama):
    page = own(1, URL, PAGE)
    chat, calls = ask(admin, 'What do they bake?'), []

    def remove():
        calls.append(1)
        if len(calls) == 3:
            hide(admin, page)
            delete(admin, page)
            assert maintain() == 1
    ollama.before = remove
    work(step('read_page', page), step('answer'), reply('Quokka bread', page, 'Quokka bread every morning'))
    assert not [(t, s) for t, text in everything(db).items() for s in SECRETS if s in text]
    assert turns(admin, chat)[0]['output'] is None


@pytest.mark.parametrize('ends', [True, False])
def test_an_answer_that_arrives_after_the_deletion(admin, db, work, ollama, ends):
    """The agent read the page, but had not saved yet that it did, so the deletion could not find its task"""
    from types import SimpleNamespace

    from app.agents.context import AgentFailed
    from app.models.agent_model import AgentModel
    page = own(1, URL, PAGE)
    ask(admin, 'What do they bake?')
    run = AgentModel.claim()
    hide(admin, page)
    delete(admin, page)
    assert maintain() == 1
    steps = [{'result': 'Quokka bread'}]
    if ends:
        AgentModel.finish(run, SimpleNamespace(steps=steps, used={page}, tokens_in=1, tokens_out=1, version='1'), {'answer': 'Quokka bread'})
    else:
        with pytest.raises(AgentFailed):
            AgentModel.still_wanted(run, steps, {page})
    db.execute('SELECT output, steps, error FROM agent_runs')
    row = db.fetchone()
    assert row['output'] is None and 'uokka' not in str(row)


def test_a_watch_and_the_backfill_read_it_while_it_is_deleted(admin, db, monkeypatch):
    from app import backfill as module
    from app.models.watch_model import WatchModel
    page = own(1, URL, PAGE)
    admin.post('/watches', json={'kind': 'word', 'value': 'quokka'})
    db.execute('INSERT INTO crawl_captures (session_id, page_id) VALUES (%s, 1)', (page,))

    def remove(result):
        hide(admin, page)
        delete(admin, page)
        maintain()
        return result
    real = WatchModel._matches
    with monkeypatch.context() as patch:
        patch.setattr(WatchModel, '_matches', staticmethod(lambda *args: remove(real(*args))))
        assert WatchModel.check_new() == 0
    assert count(db, 'alerts') == 0

    page = own(1, 'http://b.test/', PAGE + '<p>b</p>')
    db.execute('UPDATE page_captures SET identifiers_version = 0')
    read = module._read
    with monkeypatch.context() as patch:
        import gevent
        pool = type('Pool', (), {'apply': staticmethod(lambda action, args: remove(read(*args)))})
        patch.setattr(gevent, 'get_hub', lambda: type('Hub', (), {'threadpool': pool}))
        module.backfill()
    assert count(db, 'page_fingerprints') == count(db, 'similarity_index') == 0
