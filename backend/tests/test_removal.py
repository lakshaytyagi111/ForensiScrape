"""Blocking sites and hiding pages: gone in every read, no way back, and the races. All hosts and texts are invented"""
import hashlib
import json
import re
import threading
import time
from pathlib import Path

import pytest

from app.errors import ScrapeFailed
from tests.agent_helpers import BTC, add_site
from tests.test_accounts import at_the_same_time, second_connection
from tests.test_agents import ollama, work  # noqa: F401
from tests.test_chat import ask, own, reply, step, turns
from tests.test_crawler import add, admin, crawler, error, run, site, start  # noqa: F401
from tests.test_identifiers import onion
from tests.test_jobs import count, run_next, status, submit, worker  # noqa: F401

APP = Path(__file__).resolve().parents[1] / 'app'
MAIL = 'baker@sourdough.test'
PAGE = (f'<title>Zanzibar bakery</title><h1>Zanzibar</h1><p>Quokka bread every morning, write to {MAIL} or pay {BTC}</p>'
        '<a href="http://walrus.test/x">walrus</a>' + '<div class="k"><ul><li>one</li><li>two</li></ul></div>' * 12)
SECRETS = ('zanzibar', 'quokka', 'sourdough', 'walrus')
REMOVED = 'This used a page that was removed'


def report(client, session_id, url):
    return client.post(f'/scrap/report/{session_id}/{url}')


def hide(admin, *ids, status=200):
    response = admin.post('/admin/removed/hide', json={'ids': list(ids)})
    assert response.status_code == status, response.text
    return response.json


def restore(admin, *ids, status=200):
    response = admin.post('/admin/removed/restore', json={'ids': list(ids)})
    assert response.status_code == status, response.text
    return response.json


def state(db, session_id):
    db.execute('SELECT * FROM removed_pages WHERE session_id = %s', (session_id,))
    return db.fetchone()


def md5(host):
    return hashlib.md5(host.encode()).hexdigest()


def listed(db, *hosts):
    from app.utils.blocklist import blocklist
    for host in hosts:
        db.execute('INSERT INTO blocked_hosts (host_md5) VALUES (%s)', (bytes.fromhex(md5(host)),))
    blocklist.forget()


def log(db, area='pages'):
    db.execute('SELECT action FROM crawl_log WHERE area = %s ORDER BY id', (area,))
    return [row['action'] for row in db.fetchall()]


# ---- a hidden page is gone in every read ----

def test_no_query_forgets_the_rule():
    """A new query on scraping_sessions would show hidden pages. Read visible_sessions instead"""
    allowed = {'removal_model.py', 'deletion_model.py', 'account_model.py', 'retention.py'}
    fine = ("INSERT INTO scraping_sessions (", "limits.get(('scraping_sessions'", "table_name = 'scraping_sessions'")
    found = [f'{path.name}:{number}' for path in APP.rglob('*.py') if path.name not in allowed
             for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1)
             if 'scraping_sessions' in line and not any(f in line for f in fine)]
    assert found == []


@pytest.fixture
def world(admin, db, client):
    """One page known everywhere: scraped, crawled, watched, in a case, in answers, related to others. User 1 is the admin"""
    class World:
        url = 'http://a.test/'
        page = own(1, url, PAGE, {'Server': 'quokka-server'})
        twin = own(1, 'http://twin.test/', PAGE.replace('Zanzibar bakery', 'Twin').replace('Quokka', 'Fresh').replace('Zanzibar', 'Twin')
                   .replace('walrus', 'seal').replace(MAIL, 'other@twin.test'))
        site = add_site(db, 'a.test', category='forum', status='approved')
    db.execute("UPDATE crawl_sites SET title = 'Zanzibar bakery' WHERE id = %s", (World.site,))
    db.execute("""INSERT INTO crawl_pages (site_id, url, url_hash, depth, status, last_session_id, last_error)
                  VALUES (%s, 'http://a.test/', 'h1', 0, 'done', %s, NULL),
                         (%s, 'http://a.test/de/', 'h2', 1, 'skipped', NULL, 'Another address or language of http://a.test/')""",
               (World.site, World.page, World.site))
    db.execute("""INSERT INTO scrape_jobs (id, user_id, url, url_hash, status, session_id, run_after, created_at, updated_at)
                  VALUES ('done', 1, 'http://a.test/', SHA2('http://a.test/', 256), 'done', %s, NOW(), NOW(), NOW())""", (World.page,))
    db.execute("INSERT INTO watches (id, user_id, kind, value, created_at) VALUES (1, 1, 'word', 'bread', NOW())")
    db.execute("INSERT INTO alerts (watch_id, session_id, detail, created_at) VALUES (1, %s, 'Quokka bread', NOW())", (World.page,))
    World.case = admin.post('/cases', json={'title': 'My case'}).json['data']['id']
    assert admin.post(f'/cases/{World.case}/items', json={'session_id': World.page}).status_code == 200
    return World


def lookups():
    from app.agents.lookups import LOOKUPS
    return list(LOOKUPS)


READS = {
    'result': lambda me, w: me.get('/scrap/jobs/done/result').text,
    'page': lambda me, w: me.get(f'/scrap/my-scraps/{w.page}/{w.url}').text,
    'its text': lambda me, w: me.get(f'/scrap/text/{w.page}/{w.url}').text,
    'its source': lambda me, w: me.get(f'/scrap/source/{w.page}/{w.url}').text,
    'its file': lambda me, w: me.get(f'/scrap/file/{w.page}/{w.url}').text,
    'related to it': lambda me, w: me.get(f'/scrap/related/{w.page}/{w.url}').text,
    'related to another': lambda me, w: me.get(f'/scrap/related/{w.twin}/http://twin.test/').text,
    'list': lambda me, w: me.get('/scrap/my-scraps').text,
    'search': lambda me, w: me.get('/search?q=zanzibar').text + me.get(f'/search?q=page {w.page}').text + me.get('/search?site=a.test').text,
    'newest list': lambda me, w: me.get('/scrap/my-scraps?limit=50&latest=1').text,
    'watches': lambda me, w: me.get('/watches').text,
    'alerts': lambda me, w: json.dumps(me.get('/alerts').json['data']['watches']),
    'case': lambda me, w: me.get(f'/cases/{w.case}').text,
    'report': lambda me, w: me.get(f'/cases/{w.case}/report').text,
    'crawled site': lambda me, w: me.get(f'/admin/crawler/sites/{w.site}').text,
    'crawled sites': lambda me, w: me.get('/admin/crawler/sites?status=approved').text,
    'search of sites': lambda me, w: str(len(me.get('/admin/crawler/sites?status=approved&q=zanzibar').json['data']['sites'])),
    'agents: pages of a host': lambda me, w: str(__import__('app.agents.pages', fromlist=['x']).pages_of('a.test', 9)),
    'agents: a page': lambda me, w: str(__import__('app.agents.pages', fromlist=['x']).load_soup(w.page)),
}


@pytest.mark.parametrize('name', READS)
def test_a_hidden_page_is_gone_everywhere(admin, db, world, name):
    before = READS[name](admin, world)
    hide(admin, world.page)
    after = READS[name](admin, world)
    assert before != after
    assert not [s for s in SECRETS if s in after.lower()], after
    if name in ('crawled site', 'crawled sites'):
        assert 'a.test' in after  # the site is still known, not what its page is called
        assert name != 'crawled site' or 'a.test/de' in after and 'http://a.test/"' not in after.replace('"start_url":"http://a.test/"', '')


@pytest.mark.parametrize('name', lookups())
def test_lookups_do_not_see_it_and_name_what_they_used(admin, db, world, name):
    """A page whose words appear in a lookup must be among the pages the answer depends on, or hiding it would not reach the answer"""
    from app.agents.context import Context, Rejected
    from app.agents.library import Library
    from app.agents.lookups import LOOKUPS
    from app.agents.registry import AGENTS
    old = own(1, world.url, PAGE.replace('every morning', 'on Sundays').replace('Zanzibar bakery', 'Zanzibar old'))
    seen = 0
    arguments = ['all', 'zanzibar', 'quokka bread', 'a.test', 'twin.test', BTC, 'sourdough', str(world.page), str(world.twin), str(old),
                 f'{world.page} {old}', 'wallet', 'contact', 'server', 'leak']

    # What is related is told by its address, not by its words
    secrets = (*SECRETS, 'on a.test') if name == 'related_sites' else SECRETS

    def look(argument):
        context = Context(AGENTS['investigator'], 'm', lambda steps: True, 1)
        try:
            return LOOKUPS[name](context, Library(1), argument), context.used
        except Rejected as e:
            return str(e), context.used
    for argument in arguments:
        text, used = look(argument)
        if [s for s in secrets if s in text.lower().replace(argument.lower(), '')]:
            seen += 1
            assert used & {world.page, old}, (argument, text)
        if re.search(r'fresh bread|seal\.test|other@twin', text.lower()):
            assert world.twin in used, (argument, text)
        for number in re.findall(r'[Pp]age (\d+)', text):
            assert int(number) in used or f'no such page' in text, (argument, text)
    assert seen
    hide(admin, world.page)
    hide(admin, old)
    for argument in arguments:
        text = look(argument)[0].replace(argument, '')
        assert not [s for s in secrets if s in text.lower()], (argument, text)


def test_an_older_library_cannot_bring_it_back(admin, db, world, work, ollama):
    """The page is hidden while the agent reads it: the task ends before the next step, and nothing of it is kept"""
    chat = ask(admin, 'What do they bake?')
    calls = []

    def hide_it():
        calls.append(1)
        if len(calls) == 2:  # the model has read the page now
            hide(admin, world.page)
    ollama.before = hide_it
    row = work(step('read_page', world.page), step('search_pages', 'bread'), reply('Quokka bread', world.page, 'Quokka bread every morning'))
    assert row['status'] == 'failed' and 'removed' in row['error'] and row['output'] is None and len(calls) == 2
    shown = admin.get(f'/chats/{chat}').text.lower()
    assert not [s for s in SECRETS if s in shown]


def test_hidden_during_the_last_call_of_the_model(admin, db, world, work, ollama):
    ask(admin, 'What do they bake?')
    calls = []
    ollama.before = lambda: calls.append(1) or (len(calls) == 3 and hide(admin, world.page))
    row = work(step('read_page', world.page), step('answer'), reply('Quokka bread', world.page, 'Quokka bread every morning'))
    assert len(calls) == 3 and row['status'] == 'failed' and row['output'] is None and 'removed' in row['error']
    assert not [s for s in SECRETS if s in json.dumps(row['steps']).lower()]


def answered(client, work, world):
    chat = ask(client, 'What do they bake?')
    row = work(step('read_page', world.page), step('answer'), reply('Quokka bread', world.page, 'Quokka bread every morning'))
    assert row['status'] == 'answered', row
    return chat, row['id']


def test_saved_answers_and_copies_in_cases(admin, db, world, work, ollama):
    chat, run_id = answered(admin, work, world)
    assert admin.post(f'/cases/{world.case}/items', json={'run_id': run_id}).status_code == 200
    assert admin.post(f'/cases/{world.case}/items', json={'note': 'Call them'}).status_code == 200
    # The next answer builds on the one before, so it depends on the same page
    ask(admin, 'Is that all?', chat)
    work(step('answer'), reply('Yes, quokka bread is all'))
    assert 'quokka' in admin.get(f'/chats/{chat}').text.lower()

    hide(admin, world.page)
    talk = turns(admin, chat)
    assert [(t['question'], t['output'], t['error'], t['steps']) for t in talk] == [
        ('What do they bake?', None, REMOVED, []), ('Is that all?', None, REMOVED, [])]
    items = admin.get(f'/cases/{world.case}').json['data']['items']
    assert [i['kind'] for i in items] == ['removed', 'removed', 'note'] and items[0]['content'] == {'text': REMOVED}
    html = admin.get(f'/cases/{world.case}/report').text
    assert REMOVED in html and 'Call them' in html and not [s for s in SECRETS if s in html.lower()]
    # Neither can be copied into a case any more
    other = admin.post('/cases', json={'title': 'Other'}).json['data']['id']
    for item in ({'run_id': run_id}, {'session_id': world.page}):
        assert admin.post(f'/cases/{other}/items', json=item).status_code == 404
    # Nor does the model hear it again
    ollama.requests.clear()
    ask(admin, 'And now?', chat)
    work(step('answer'), reply('Nothing'))
    assert 'quokka' not in json.dumps(ollama.requests).lower()

    restore(admin, world.page)
    assert turns(admin, chat)[0]['output'] and admin.get(f'/cases/{world.case}').json['data']['items'][0]['kind'] == 'page'


def test_proposals_of_other_agents(admin, db, world, work):
    from tests.test_agents import ask as request, verdict
    run_id = request(admin, 'triage', site_id=world.site)
    row = work(verdict('shop', str(world.page), 'Quokka bread every morning'))
    assert row['status'] == 'proposed', row
    hide(admin, world.page)
    for text in (admin.get('/admin/agents/runs').text, admin.get(f'/admin/agents/runs/{run_id}').text):
        assert REMOVED in text and 'quokka' not in text.lower()
    decide = lambda approve: admin.post(f'/admin/agents/runs/{run_id}/decision', json={'approve': approve})
    assert decide(True).status_code == 400 and decide(False).status_code == 200


def test_links_of_older_answers_are_filled_in(admin, db, world):
    from app.backfill import fill_page_links
    output = json.dumps({'findings': [{'source': str(world.page), 'quote': 'Quokka bread', 'claim': 'c'}, {'source': 'values', 'quote': 'x', 'claim': 'c'}],
                         'answer': 'Quokka', 'not_found': ''})
    db.execute("""INSERT INTO agent_runs (id, agent, subject, input, requested_by, chat_id, status, output, created_at)
                  VALUES (5, 'investigator', '', '{"question": "q"}', 1, 7, 'answered', %s, NOW()),
                         (6, 'investigator', '', '{"question": "q"}', 1, 7, 'answered', '[1, null]', NOW()),
                         (7, 'triage', 'a.test', '{}', 1, NULL, 'proposed', %s, NOW()),
                         (8, 'linking', 'x', '{"a": {"host": "a.test"}, "b": {"host": "twin.test"}}', 1, NULL, 'approved', '{"summary": "s"}', NOW())""",
               (output, json.dumps({'evidence': [{'source': str(world.page), 'quote': 'q'}, {'source': 'link', 'quote': 'q'}]})))
    db.execute("INSERT INTO chats (id, user_id, title, created_at, updated_at) VALUES (7, 1, 't', NOW(), NOW())")
    db.execute('DELETE FROM case_item_pages')
    db.execute("INSERT INTO case_items (case_id, run_id, kind, content, created_at) VALUES (%s, 5, 'answer', %s, NOW())",
               (world.case, json.dumps({'findings': [], 'pages': {str(world.page): {'title': 'Zanzibar'}}})))
    fill_page_links()
    fill_page_links()
    db.execute('SELECT run_id, session_id FROM run_pages ORDER BY run_id, session_id')
    assert [tuple(r.values()) for r in db.fetchall()] == [(5, world.page), (6, world.page), (7, world.page), (8, world.page), (8, world.twin)]
    assert count(db, 'case_item_pages') == 2
    db.execute('SELECT page_links_filled FROM install_settings')
    assert db.fetchone()['page_links_filled'] == 1
    db.execute('DELETE FROM run_pages')
    fill_page_links()  # once only
    assert count(db, 'run_pages') == 0


def test_watches_say_nothing_about_a_hidden_page(admin, db, world):
    from app.models.watch_model import WatchModel
    db.execute('DELETE FROM alerts')
    hide(admin, world.page)
    db.execute('INSERT INTO crawl_captures (session_id, page_id) VALUES (%s, 1)', (world.page,))
    assert WatchModel.check_new() == 0
    db.execute('SELECT (SELECT COUNT(*) FROM crawl_captures WHERE watched = 0) + (SELECT COUNT(*) FROM scrape_jobs WHERE watched = 0) AS n')
    assert db.fetchone()['n'] == 0  # and it is not looked at forever


# ---- reporting ----

def test_any_user_can_report(client, admin, db, world):
    them = client(2)
    assert report(them, 999, world.url).status_code == 404 and report(them, world.page, 'http://wrong.test/').status_code == 404
    answer = report(them, world.page, world.url)
    assert answer.status_code == 200 and answer.json['data'] == {'state': 'hidden', 'message': 'The page is hidden for everyone until an administrator decides'}
    assert admin.get(f'/scrap/my-scraps/{world.page}/{world.url}').status_code == 404  # also for the one who scraped it
    assert report(them, world.page, world.url).status_code == 404
    assert log(db) == [f'Reported page {world.page}'] and 'a.test' not in str(log(db))

    listing = admin.get('/admin/removed').json['data']
    assert listing['waiting'] == 1 and listing['more'] is False and len(listing['pages']) == 1
    row = listing['pages'][0]
    assert set(row) == {'id', 'state', 'reason', 'host', 'hidden_by', 'hidden_at', 'decided_by', 'decided_at', 'on_hold', 'hold_cases'}
    assert (row['id'], row['state'], row['reason'], row['host'], row['hidden_by'], row['decided_by']) == (world.page, 'hidden', 'report', 'a.test', 'user2', None)
    assert admin.get('/alerts').json['data']['to_decide']['pages'] == 1 and them.get('/alerts').json['data']['to_decide'] is None
    hide(admin, world.page)  # the administrator agrees
    row = admin.get('/admin/removed?state=hidden').json['data']['pages'][0]
    assert row['reason'] == 'report' and row['hidden_by'] == 'user2' and row['decided_by'] == 'user1' and row['decided_at']
    assert admin.get('/admin/removed').json['data']['waiting'] == 0 and admin.get('/alerts').json['data']['to_decide']['pages'] == 0


def test_only_administrators_decide(client, db, world):
    them = client(2)
    assert them.get('/admin/removed').status_code == 403
    for action in ('hide', 'restore'):
        assert them.post(f'/admin/removed/{action}', json={'ids': [world.page]}).status_code == 403
    assert state(db, world.page) is None


def test_a_checked_page_stays_visible(client, admin, db, world):
    report(client(2), world.page, world.url)
    assert restore(admin, world.page)['data'] == {'changed': 1}
    answer = report(client(2), world.page, world.url)
    assert answer.status_code == 200 and answer.json['data'] == {'state': 'kept', 'message': 'An administrator already checked this page'}
    assert client(2).get(f'/scrap/my-scraps/{world.page}/{world.url}').status_code == 200
    # The same content saved again is the page that was checked: scraping it once more is no way to hide it
    again = own(2, world.url, PAGE)
    assert report(client(2), again, world.url).json['data']['state'] == 'kept'
    # Then its site is blocked
    admin.put('/admin/crawler/sites', json={'ids': [world.site], 'status': 'blocked'})
    row = state(db, world.page)
    assert row['state'] == 'hidden' and row['reason'] == 'blocked_site' and row['url_hash'] is None and row['body_sha256'] is None
    assert [r['reason'] for r in admin.get('/admin/removed').json['data']['pages']] == ['blocked_site'] * 2


def test_twenty_reports_a_day(client, db):
    pages = [own(1, f'http://p{i}.test/', f'<p>text number {i}</p>') for i in range(22)]
    them = client(2)
    db.execute("INSERT INTO crawl_log (at, user_id, area, action) VALUES (NOW() - INTERVAL 2 DAY, 2, 'pages', 'Reported page 1'),"
               " (NOW(), 2, 'pages', 'Hid 1 page: 1'), (NOW(), 1, 'pages', 'Reported page 1')")
    assert [report(them, p, f'http://p{i}.test/').status_code for i, p in enumerate(pages[:20])] == [200] * 20
    answer = report(them, pages[20], 'http://p20.test/')
    assert answer.status_code == 429 and answer.json['code'] == 'limit_reports_per_day' and answer.json['limit'] == 20 and answer.json['reset_at']
    assert 0 < int(answer.headers['Retry-After']) <= 86400 and state(db, pages[20]) is None
    assert report(client(1), pages[20], 'http://p20.test/').status_code == 200


def test_the_limit_holds_for_reports_at_once(client, db):
    pages = [own(1, f'http://p{i}.test/', f'<p>text number {i}</p>') for i in range(4)]
    for _ in range(18):
        db.execute("INSERT INTO crawl_log (at, user_id, area, action) VALUES (NOW(), 2, 'pages', 'Reported page 1')")
    them = [client(2) for _ in pages]
    answers = at_the_same_time(db, 'SELECT id FROM users WHERE id = 2 FOR UPDATE', *[
        lambda i=i: report(them[i], pages[i], f'http://p{i}.test/').status_code for i in range(4)])
    assert sorted(answers) == [200, 200, 429, 429]


def test_a_report_covers_every_copy(client, admin, db):
    """All saved versions of the address, and the same content elsewhere. Else the page would only seem to be gone"""
    url = 'http://a.test/x'
    old, new = own(1, url, '<p>Quokka one</p>'), own(1, url, '<p>Quokka two</p>')
    mirror = own(2, 'http://mirror.test/', '<p>Quokka two</p>')
    other, case = own(1, 'http://a.test/y', '<p>Something else</p>'), own(1, 'http://a.test/X', '<p>Another page</p>')
    empty, blank = own(1, 'http://e.test/', ''), own(1, 'http://f.test/', '')
    report(client(2), new, url)
    assert [bool(state(db, i)) for i in (old, new, mirror, other, case)] == [True, True, True, False, False]
    assert restore(admin, new)['data'] == {'changed': 3} and state(db, old)['state'] == state(db, mirror)['state'] == 'kept'
    report(client(2), empty, 'http://e.test/')
    assert state(db, empty) and not state(db, blank)  # an empty page says nothing about another one


def test_restoring_one_version_does_not_restore_one_that_was_judged_apart(admin, db):
    url = 'http://a.test/x'
    old = own(1, url, '<p>Quokka one</p>')
    hide(admin, old)
    db.execute('UPDATE removed_pages SET hidden_at = hidden_at - INTERVAL 1 HOUR')
    new = own(1, url, '<p>Quokka two</p>')
    hide(admin, new)
    assert state(db, old)['state'] == 'hidden'
    restore(admin, new)
    assert (state(db, old)['state'], state(db, new)['state']) == ('hidden', 'kept')


@pytest.mark.parametrize('data', [{}, {'ids': []}, {'ids': [True]}, {'ids': ['1']}, {'ids': 5}, {'ids': [-1]}, {'ids': list(range(1, 502))}, {'ids': [2 ** 70]}])
def test_bad_ids(admin, data):
    for action in ('hide', 'restore'):
        assert admin.post(f'/admin/removed/{action}', json=data).status_code == 400
    assert admin.get('/admin/removed?state=nonsense').status_code == 400


def test_unknown_ids_change_nothing(admin, db):
    assert hide(admin, 12345)['data'] == {'changed': 0} and restore(admin, 12345)['data'] == {'changed': 0}
    assert count(db, 'removed_pages') == 0 and log(db) == []


def test_the_list_comes_in_pages(admin, db):
    db.executemany("INSERT INTO removed_pages (session_id, state, reason, host, hidden_at) VALUES (%s, 'hidden', 'blocked_site', 'a.test', NOW())",
                   [(i,) for i in range(1, 61)])
    first = admin.get('/admin/removed').json['data']
    second = admin.get('/admin/removed?offset=50').json['data']
    assert first['more'] and not second['more'] and len({p['id'] for p in first['pages'] + second['pages']}) == 60


# ---- no return ----

def test_the_same_address_is_refused(client, admin, worker, db, tor):
    tor.pages['a.test'] = PAGE.encode()
    waiting = None
    submit(client(1), 'http://a.test/')
    run_next(worker, db)
    waiting = submit(client(1), 'http://a.test/', force_refresh=True)  # queued before the report
    page = client(1).get('/scrap/my-scraps').json['data'][0]['id']
    report(client(2), page, 'http://a.test/')
    answer = client(2).post('/scrap/jobs', json={'url': 'http://a.test'})
    assert answer.status_code == 403 and answer.json['code'] == 'removed' and 'removed' in answer.json['error']
    tor.seen.clear()
    run_next(worker, db)
    job = status(client(1), waiting)
    assert job['status'] == 'failed' and 'removed' in job['message'] and not tor.seen
    db.execute('SELECT counted FROM scrape_jobs WHERE id = %s', (waiting,))
    assert db.fetchone()['counted'] == 0  # nothing was fetched
    restore(admin, page)
    assert client(2).post('/scrap/jobs', json={'url': 'http://a.test'}).status_code == 202


def test_an_address_that_led_to_it_is_refused(client, worker, db, tor):
    tor.pages.update({'door.test': b'HTTP/1.1 302 Found\r\nLocation: http://a.test/\r\nContent-Length: 0\r\n\r\n', 'a.test': PAGE.encode()})
    submit(client(1), 'http://door.test/')
    run_next(worker, db)
    page = client(1).get('/scrap/my-scraps').json['data'][0]['id']
    assert report(client(2), page, 'http://a.test/').status_code == 200
    assert client(2).post('/scrap/jobs', json={'url': 'http://door.test/'}).json['code'] == 'removed'


@pytest.mark.parametrize('html', [PAGE, PAGE + '<!-- another token -->'])
def test_the_same_content_at_another_address_is_not_saved(client, worker, db, tor, html):
    page = own(1, 'http://a.test/', PAGE)
    report(client(2), page, 'http://a.test/')
    tor.pages['b.test'] = html.encode()
    job_id = submit(client(1), 'http://b.test/')
    run_next(worker, db)
    job = status(client(1), job_id)
    assert job['status'] == 'failed' and 'removed' in job['message'] and count(db, 'scraping_sessions') == 1


def test_pages_of_a_blocked_site_do_not_refuse_content_elsewhere(admin, client, worker, db, tor):
    """A `server default page` of one blocked site must not be refused everywhere"""
    own(1, 'http://a.test/', '<p>Welcome to nginx</p>')
    admin.put('/admin/crawler/sites', json={'ids': [add_site(db, 'a.test')], 'status': 'blocked'})
    tor.pages['b.test'] = b'<p>Welcome to nginx</p>'
    job_id = submit(client(2), 'http://b.test/')
    run_next(worker, db)
    assert status(client(2), job_id)['status'] == 'done'


def test_the_crawler_skips_it(admin, crawler, db, tor):
    tor.pages.update({'a.test/': b'<title>Start</title><a href="/bad">1</a><a href="/copy">2</a><a href="/good">3</a>',
                      'a.test/bad': PAGE.encode(), 'a.test/copy': PAGE.encode(), 'a.test/good': b'<p>Good</p>'})
    page = own(1, 'http://a.test/bad', PAGE)
    hide(admin, page)
    add(admin, 'http://a.test/')
    start(admin)
    run(crawler, db)
    db.execute('SELECT url, status, last_error FROM crawl_pages ORDER BY url')
    rows = {r['url'][13:]: (r['status'], r['last_error']) for r in db.fetchall()}
    assert rows['/bad'] == rows['/copy'] == ('skipped', 'This page was removed') and rows['/good'][0] == 'done'
    assert '/bad' not in [headers[0].split(' ')[1] for _, h, headers in tor.seen]  # not even opened
    assert site(db)['failures'] == 0 and site(db)['status'] == 'approved' and count(db, 'scraping_sessions') == 3
    detail = admin.get(f"/admin/crawler/sites/{site(db)['id']}").json['data']
    assert {p['url'] for p in detail['pages']} == {'http://a.test/', 'http://a.test/good'} and detail['removed_pages'] == 2


def test_a_hidden_result_is_not_given_to_the_next_user(client, admin, worker, db, tor):
    tor.pages['a.test'] = b'<p>first</p>'
    submit(client(1), 'http://a.test/')
    run_next(worker, db)
    page = client(1).get('/scrap/my-scraps').json['data'][0]['id']
    admin.put('/admin/crawler/sites', json={'ids': [add_site(db, 'a.test')], 'status': 'blocked'})
    assert client(2).post('/scrap/jobs', json={'url': 'http://a.test/'}).json['code'] == 'site_blocked'
    admin.put('/admin/crawler/sites', json={'ids': [1], 'status': 'paused'})
    assert state(db, page)['state'] == 'hidden'  # unblocking a site brings nothing back by itself
    tor.pages['a.test'] = b'<p>second</p>'
    job = submit(client(2), 'http://a.test/')
    run_next(worker, db)
    assert status(client(2), job)['session_id'] != page


# ---- blocked sites ----

def test_blocking_hides_the_whole_site(admin, db):
    pages = [own(1, u, f'<p>{u}</p>') for u in ('http://a.test/', 'http://www.a.test/x', 'http://a.test:8080/', 'http://nota.test/', 'http://a.test.evil.test/')]
    old = own(1, 'http://a.test/old', '<p>old</p>')
    db.execute('DELETE FROM page_captures WHERE session_id = %s', (old,))  # as saved by the first version
    admin.put('/admin/crawler/sites', json={'ids': [add_site(db, 'a.test')], 'status': 'blocked'})
    assert [bool(state(db, p)) for p in pages] == [True, True, True, False, False] and state(db, old)['host'] == 'a.test'
    assert restore(admin, pages[3], pages[0], status=409) == {
        'success': False, 'error': f'The site of these pages is blocked here: {pages[0]}', 'code': 'site_blocked',
        'reasons': {str(pages[0]): 'site_blocked'}}
    admin.put('/admin/crawler/sites', json={'ids': [1], 'status': 'paused'})
    assert restore(admin, pages[0])['data'] == {'changed': 1}


@pytest.mark.parametrize('url', ['http://{0}/', 'http://www.{0}/x', 'http://{0}:81/', 'http://{0}./'])
def test_a_blocked_onion_site_is_never_opened(admin, client, manager, tor, db, url):
    host, url = onion(1), url.format(onion(1))
    listed(db, onion(9))
    site_id = add_site(db, host)
    assert client(2).post('/scrap/jobs', json={'url': url}).status_code in (202, 400)
    admin.put('/admin/crawler/sites', json={'ids': [site_id], 'status': 'blocked'})
    answer = client(2).post('/scrap/jobs', json={'url': url})
    assert answer.status_code == 403 and answer.json['code'] == 'site_blocked' and onion(1) not in answer.text
    tor.pages['redirect.test'] = f'HTTP/1.1 302 Found\r\nLocation: {url}\r\nContent-Length: 0\r\n\r\n'.encode()
    with pytest.raises(ScrapeFailed):
        manager.fetch_data('http://redirect.test/')
    assert {h for _, h, _ in tor.seen} <= {'redirect.test'}
    answer = admin.post('/admin/crawler/sites', json={'urls': [f'http://sub.{host}/']})
    assert answer.status_code == 400 and 'blocked' in answer.json['data']['errors'][0]['error']
    admin.put('/admin/crawler/sites', json={'ids': [site_id], 'status': 'paused'})
    assert client(2).post('/scrap/jobs', json={'url': f'http://{host}/'}).status_code == 202  # at once, not after ten minutes


def test_other_ways_to_block(admin, crawler, db, tor, work):
    from tests.test_agents import ask as request, verdict
    # A stop term on a page of the site
    seen = own(1, 'http://a.test/before', '<p>saved before</p>')
    tor.pages['a.test/'] = b'<title>jailbait</title>'
    add(admin, 'http://a.test/')
    start(admin)
    run(crawler, db)
    assert site(db)['status'] == 'blocked' and state(db, seen)['reason'] == 'blocked_site'
    # A stop term in a link to it
    linked = own(1, f'http://{onion(2)}/', '<p>linked</p>')
    from app.db_pool import transaction
    from app.models.crawl_model import CrawlModel
    with transaction() as conn, conn.cursor() as cursor:
        CrawlModel._add_discovered(cursor, 1, [(onion(2), f'http://{onion(2)}/', 'jailbait', 'A stop term was found in a link to it')])
    assert state(db, linked)['reason'] == 'blocked_site'
    # An approved suggestion of an agent
    page = own(1, 'http://b.test/', '<p>Night Owl forum and some more words of text</p>')
    run_id = request(admin, 'triage', site_id=add_site(db, 'b.test'))
    assert work(verdict('possible_abuse', str(page), 'Night Owl forum'))['status'] == 'proposed'
    assert admin.post(f'/admin/agents/runs/{run_id}/decision', json={'approve': True}).status_code == 200
    assert state(db, page)['reason'] == 'blocked_site'
    assert admin.post('/scrap/jobs', json={'url': 'http://b.test/'}).json['code'] == 'site_blocked'


def test_the_name_of_a_blocked_subdomain_is_not_shown(admin, db):
    parent, child, other = add_site(db, 'a.test', status='approved'), add_site(db, 'www.a.test', status='approved'), add_site(db, 'b.test', status='approved')
    db.execute("UPDATE crawl_sites SET title = 'Zanzibar', link_text = 'Quokka'")
    db.execute('INSERT INTO crawl_links (from_site_id, to_site_id, first_seen_at) VALUES (%s, %s, NOW())', (other, child))
    admin.put('/admin/crawler/sites', json={'ids': [parent], 'status': 'blocked'})
    rows = {s['host']: s for s in admin.get('/admin/crawler/sites?status=approved').json['data']['sites']}
    assert rows['www.a.test']['title'] is rows['www.a.test']['link_text'] is None and rows['b.test']['title'] == 'Zanzibar'
    assert admin.get(f'/admin/crawler/sites/{other}').json['data']['links_to'][0]['title'] is None
    assert admin.get(f'/admin/crawler/sites/{child}').json['data']['title'] is None


def test_the_sweep_finds_what_was_missed(admin, db):
    from app.models.removal_model import RemovalModel
    blocked, bad, fine = own(1, 'http://a.test/', '<p>1</p>'), own(1, f'http://www.{onion(1)}/', '<p>2</p>'), own(1, 'http://b.test/', '<p>3</p>')
    old = own(1, f'http://{onion(1)}/old', '<p>4</p>')
    db.execute('DELETE FROM page_captures WHERE session_id = %s', (old,))
    add_site(db, 'a.test', status='blocked')
    listed(db, onion(1))
    assert RemovalModel.sweep() == 3 and RemovalModel.sweep() == 0
    assert [(state(db, i) or {}).get('reason') for i in (blocked, bad, old, fine)] == ['blocked_site', 'blocklist', 'blocklist', None]
    # A copy that was saved in the same moment as a report
    page = own(1, 'http://c.test/', PAGE)
    hide(admin, page)
    copy = own(1, 'http://d.test/', PAGE)
    newer = own(1, 'http://c.test/', '<p>newer</p>')
    db.execute('UPDATE removed_pages SET hidden_at = hidden_at - INTERVAL 1 MINUTE')
    assert RemovalModel.sweep() == 2 and state(db, copy)['state'] == 'hidden'
    assert admin.get('/admin/removed').json['data']['waiting'] == 0  # the administrator has decided this already
    assert restore(admin, page)['data'] == {'changed': 3} and state(db, newer)['state'] == 'kept'


# ---- the abuse list ----

def test_onion_sites_need_the_list(admin, client, worker, manager, db, tor):
    url = f'http://{onion(1)}/'
    answer = client(2).post('/scrap/jobs', json={'url': url})
    assert answer.status_code == 403 and answer.json == {
        'success': False, 'code': 'blocklist_missing',
        'error': 'The abuse list is not loaded yet. An administrator can load it in the settings'}
    with pytest.raises(ScrapeFailed, match='not loaded yet'):
        manager.fetch_data(url)
    assert client(2).post('/scrap/jobs', json={'url': 'http://normal.test/'}).status_code == 202
    keys = lambda who: [a['key'] for a in who.get('/alerts').json['data']['system']]
    assert 'blocklist_missing' in keys(admin) and 'blocklist_missing' not in keys(client(2))

    assert admin.put('/admin/settings', json={'require_blocklist': False}).status_code == 200
    assert client(2).post('/scrap/jobs', json={'url': url}).status_code == 202 and 'blocklist_missing' not in keys(admin)
    admin.put('/admin/settings', json={'require_blocklist': True})
    assert admin.post('/admin/crawler/blocklist/upload', json={'text': md5(onion(2))}).status_code == 200
    assert client(2).post('/scrap/jobs', json={'url': url}).status_code == 202 and 'blocklist_missing' not in keys(admin)
    assert client(2).post('/scrap/jobs', json={'url': f'http://{onion(2)}/'}).json['code'] == 'blocklist'


def test_upload(admin, db, caplog):
    page = own(1, f'http://{onion(1)}/', '<p>1</p>')
    upload = lambda text: admin.post('/admin/crawler/blocklist/upload', json={'text': text})
    answer = upload(f'{md5(onion(1))}\r\n{md5(onion(2)).upper()}\n\n{md5(onion(2))}\n')
    assert answer.status_code == 200 and answer.json['data']['entries'] == 2 and answer.json['data']['uploaded'] == 2 and answer.json['data']['ahmia'] == 0
    assert state(db, page)['reason'] == 'blocklist'  # pages we have are hidden at once
    for bad in (f'{md5("x")}\n{onion(3)}', md5('x') + 'z', 'x', '', '\n', 5, None, '\n'.join([md5('x')] * 400_001)):
        answer = upload(bad)
        assert answer.status_code == 400 and onion(3) not in answer.text, bad
    assert 'Line 2' in upload(f'{md5("x")}\n{onion(3)}').json['error']
    assert count(db, 'blocked_hosts') == 2
    assert onion(3) not in caplog.text and onion(3) not in str(log(db, 'crawler')) and log(db, 'crawler')[-1] == 'Uploaded an abuse list: 2 entries'
    assert upload(md5(onion(4))).status_code == 200 and count(db, 'blocked_hosts') == 1  # replaces the uploaded one


def test_two_sources(admin, db, monkeypatch):
    import app.extensions as extensions
    from app.utils.blocklist import blocklist
    entries = [md5(str(i)) for i in range(1500)]

    class Answer:
        text = '\n'.join(entries)
    monkeypatch.setattr(extensions.tor_manager, 'fetch_data', lambda url: Answer)
    admin.post('/admin/crawler/blocklist/upload', json={'text': '\n'.join([entries[0], md5('own')] + [md5(f'more{i}') for i in range(3000)])})
    # The check against a cut download counts only Ahmia's entries
    assert blocklist.update() == 1500 and blocklist.status()['entries'] == 4501
    assert (blocklist.status()['ahmia'], blocklist.status()['uploaded']) == (1500, 3002)
    Answer.text = '\n'.join(entries[1:])
    blocklist.update()
    db.execute('SELECT source FROM blocked_hosts WHERE host_md5 = %s', (bytes.fromhex(entries[0]),))
    assert db.fetchone()['source'] == 2
    admin.post('/admin/crawler/blocklist/upload', json={'text': md5('own')})
    assert blocklist.status()['entries'] == 1500
    Answer.text = '\n'.join(entries[:700])
    with pytest.raises(ScrapeFailed, match='too short'):
        blocklist.update()


def test_a_change_during_loading_is_not_forgotten(db):
    """Another thread reads the list while an administrator changes it: the old state must not stay for ten minutes"""
    from app.utils import blocklist as module
    blocklist = module.blocklist
    real, first = module.get_db_connection, []

    def slow():
        if not first:
            first.append(1)
            context = real()

            class Late:
                def __enter__(self):
                    return context.__enter__()

                def __exit__(self, *args):
                    context.__exit__(*args)
                    add_site(db, 'a.test', status='blocked')
                    blocklist.forget()
            return Late()
        return real()
    module.get_db_connection = slow
    try:
        blocklist.forget()
        blocklist.reason('a.test')
        assert blocklist.reason('a.test') == 'site_blocked'
    finally:
        module.get_db_connection = real


# ---- stop terms and account comparison ----

@pytest.mark.parametrize('html', ['<title>Jailbait</title>', '<h2>jailbait here</h2>', '<meta name="description" content="jailbait">'])
def test_stop_terms_apply_to_users(client, admin, worker, db, tor, html):
    tor.pages['a.test'] = html.encode()
    job_id = submit(client(2), 'http://a.test/')
    run_next(worker, db)
    job = status(client(2), job_id)
    assert job['status'] == 'failed' and job['message'] == 'This page was not saved, because it contains a term the operator excluded'
    assert count(db, 'scraping_sessions') == 0 and count(db, 'crawl_sites') == 0
    admin.put('/admin/settings', json={'stop_terms_for_users': False})
    job_id = submit(client(2), 'http://a.test/')
    run_next(worker, db)
    assert status(client(2), job_id)['status'] == 'done'


def test_a_stop_term_in_the_text_is_no_reason(client, worker, db, tor):
    tor.pages['a.test'] = b'<title>Rules</title><p>jailbait is forbidden here</p>'
    job_id = submit(client(2), 'http://a.test/')
    run_next(worker, db)
    assert status(client(2), job_id)['status'] == 'done'


def test_account_comparison_can_be_switched_off(admin, db, work):
    accounts = {'a': {'host': 'one.test', 'username': 'x'}, 'b': {'host': 'two.test', 'username': 'y'}}
    asked = lambda: admin.post('/admin/agents/runs', json={'agent': 'linking', 'input': accounts})
    offered = lambda: [a['name'] for a in admin.get('/chats').json['data']['agents']]
    assert asked().status_code == 400 and asked().json['error'] == 'Account comparison is switched off'  # the default
    assert 'linking' not in offered() and 'triage' in offered()
    assert admin.post('/chats', json={'question': '@linking x on one.test and y on two.test'}).json['error'] == 'Account comparison is switched off'
    admin.put('/admin/settings', json={'account_comparison': True})
    assert 'forum rules' in asked().json['error'] and 'linking' in offered()
    # Switched off while a task waits
    db.execute("INSERT INTO agent_runs (agent, subject, input, requested_by, created_at) VALUES ('linking', 's', %s, 1, NOW())", (json.dumps(accounts),))
    admin.put('/admin/settings', json={'account_comparison': False})
    db.execute('UPDATE agent_settings SET enabled = 1')
    assert work()['error'] == 'Account comparison is switched off'


# ---- races, with real transactions ----

@pytest.fixture
def slow_save(monkeypatch):
    """Saving a page stops after its checks until it may go on"""
    from app.models.site_model import SiteModel
    real = SiteModel.insert_session

    class Save:
        started, go = threading.Event(), threading.Event()

    def insert(*args):
        Save.started.set()
        assert Save.go.wait(10)
        return real(*args)
    return lambda: monkeypatch.setattr(SiteModel, 'insert_session', staticmethod(insert)) or Save


def in_background(action):
    result = []
    thread = threading.Thread(target=lambda: result.append(action()))
    thread.start()
    return thread, result


def is_waiting(db, words, seconds=0.4):
    """Whether a query with these words is still running after a while"""
    time.sleep(seconds)
    db.execute("SELECT COUNT(*) AS n FROM information_schema.PROCESSLIST WHERE COMMAND = 'Query' AND INFO LIKE %s AND ID <> CONNECTION_ID()", (f'%{words}%',))
    return db.fetchone()['n'] > 0


@pytest.mark.parametrize('known', [True, False])
def test_a_site_is_blocked_while_its_page_is_saved(client, admin, worker, db, tor, slow_save, known):
    """known: whether the crawler has an entry of the site already. Else there is no row to lock, only its place"""
    from app.db_pool import transaction
    from app.models.crawl_model import CrawlModel
    if known:
        add_site(db, 'a.test')
    slow_save = slow_save()
    job_id = submit(client(2), 'http://a.test/')
    saving, _ = in_background(lambda: run_next(worker, db))
    assert slow_save.started.wait(10)

    def block():
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute("INSERT IGNORE INTO crawl_sites (host, start_url, status, created_at) VALUES ('a.test', 'http://a.test/', 'discovered', NOW())")
            cursor.execute("SELECT id FROM crawl_sites WHERE host = 'a.test'")
            CrawlModel._set_status(cursor, 1, [cursor.fetchone()['id']], 'blocked')
        return 'blocked'
    blocking, result = in_background(block)
    time.sleep(0.4)
    assert not result  # it waits for the page
    slow_save.go.set()
    saving.join(15), blocking.join(15)
    assert result == ['blocked']
    session_id = status(client(2), job_id)['session_id']
    assert session_id and state(db, session_id)['reason'] == 'blocked_site' and client(2).get('/scrap/my-scraps').json['data'] == []


@pytest.mark.parametrize('sql', ["UPDATE crawl_sites SET status = 'blocked' WHERE host = '{0}'",
                                 "INSERT INTO blocked_hosts (host_md5) VALUES (UNHEX(MD5('{0}')))"])
def test_a_page_arrives_after_its_site_was_blocked(client, worker, db, tor, monkeypatch, sql):
    """The check before the request saw nothing: another process blocked the site, or a list was loaded meanwhile"""
    from app.services import scrape_worker
    add_site(db, onion(1))
    listed(db, onion(9))
    job_id = submit(client(2), f'http://www.{onion(1)}/')
    real = scrape_worker.analyse
    monkeypatch.setattr(scrape_worker, 'analyse', lambda response: db.execute(sql.format(onion(1))) and real(response))
    run_next(worker, db)
    job = status(client(2), job_id)
    assert job['status'] == 'failed' and ('blocked' in job['message'] or 'abuse' in job['message']) and count(db, 'scraping_sessions') == 0


def test_a_parent_is_blocked_while_the_crawler_saves(admin, crawler, db, tor, monkeypatch):
    from app.services import crawler as module
    listed(db, onion(9))
    sub, host = f'sub.{onion(1)}', onion(1)
    tor.pages[f'{sub}/robots.txt'] = error(404)
    add(admin, f'http://{sub}/')
    add_site(db, host)
    start(admin)
    real = module.analyse
    monkeypatch.setattr(module, 'analyse', lambda response: db.execute("UPDATE crawl_sites SET status = 'blocked' WHERE host = %s", (host,)) and real(response))
    run(crawler, db)
    assert count(db, 'scraping_sessions') == 0
    db.execute('SELECT status FROM crawl_pages')
    assert db.fetchone()['status'] == 'failed'


@pytest.mark.parametrize('same', ['address', 'content'])
def test_a_page_is_reported_while_a_copy_is_saved(client, worker, db, tor, slow_save, same):
    page = own(1, 'http://a.test/', PAGE)
    url = 'http://a.test/' if same == 'address' else 'http://copy.test/'
    tor.pages.update({'a.test': b'<p>newer version</p>', 'copy.test': PAGE.encode()})
    slow_save = slow_save()
    job_id = submit(client(1), url)
    saving, _ = in_background(lambda: run_next(worker, db))
    assert slow_save.started.wait(10)
    reporting, answer = in_background(lambda: report(client(2), page, 'http://a.test/').status_code)
    time.sleep(0.4)
    assert not answer  # it waits, so that it can see the copy
    slow_save.go.set()
    saving.join(15), reporting.join(15)
    assert answer == [200]
    copy = status(client(1), job_id)['session_id']
    assert copy and state(db, copy)['state'] == 'hidden' and client(1).get('/scrap/my-scraps').json['data'] == []


def test_two_reports_at_once(client, admin, db, world):
    with second_connection(db) as conn:
        conn.begin()
        conn.cursor().execute("INSERT INTO removed_pages (session_id, state, reason, hidden_at) VALUES (%s, 'hidden', 'report', NOW())", (world.page,))
        threads = [in_background(lambda user=user: report(client(user), world.page, world.url)) for user in (1, 2)]
        assert is_waiting(db, 'removed_pages')
        conn.rollback()
        for t, _ in threads:
            t.join(15)
    answers = [result[0] for _, result in threads]
    # Both people did the right thing, so both hear that the page is hidden. The log has the report that did it
    assert [a.status_code for a in answers] == [200, 200] and {a.json['data']['state'] for a in answers} == {'hidden'}
    assert count(db, 'removed_pages') == 1 and len(log(db)) == 1


def test_two_versions_reported_at_once(client, db):
    """Each report hides both versions, in the opposite order"""
    url = 'http://a.test/x'
    for round_ in range(8):
        pages = [own(1, url, f'<p>{round_} {w}</p>') for w in ('one', 'two')]
        threads = [in_background(lambda i=i: report(client(i + 1), pages[i], url).status_code) for i in (0, 1)]
        for t, _ in threads:
            t.join(15)
        assert set(threads[0][1] + threads[1][1]) <= {200, 404} and 200 in threads[0][1] + threads[1][1]
        assert all(state(db, p)['state'] == 'hidden' for p in pages)
        db.execute('DELETE FROM removed_pages')


@pytest.mark.parametrize('decision, visible', [('kept', True), ('hidden', False)])
def test_a_report_while_an_administrator_decides(client, db, world, decision, visible):
    db.execute("INSERT INTO removed_pages (session_id, state, reason, hidden_at) VALUES (%s, 'kept', 'report', NOW())", (world.page,))
    with second_connection(db) as conn:
        conn.begin()
        conn.cursor().execute('UPDATE removed_pages SET state = %s, decided_by = 1, decided_at = NOW() WHERE session_id = %s', (decision, world.page))
        db.execute('SELECT 1')
        thread, answer = in_background(lambda: report(client(2), world.page, world.url))
        time.sleep(0.4)
        conn.commit()
        thread.join(15)
    assert answer[0].status_code == 200 and answer[0].json['data']['state'] == 'kept' if visible else answer[0].status_code in (200, 404)
    assert state(db, world.page)['state'] == decision
    assert (client(2).get(f'/scrap/my-scraps/{world.page}/{world.url}').status_code == 200) is visible


def test_a_login_that_was_ended_decides_nothing(db, world):
    from app.models.removal_model import RemovalModel
    from app.models.settings_model import Refused
    with pytest.raises(Refused):
        RemovalModel.hide_by_admin({'id': 2, 'session_version': 7}, [world.page])
    assert state(db, world.page) is None


# ---- speed ----

def test_the_list_of_pages_stays_fast(db):
    """The view must not make the database join whole tables. 100,000 pages, one user with 300 of them"""
    from app.models.site_model import SiteModel
    db.execute("""INSERT INTO scraping_sessions (id, user_id, original_url, final_url, title, content_summary, scraped_at)
                  SELECT seq, IF(seq % 333 = 0, 2, 1), CONCAT('http://a.test/', seq), CONCAT('http://a.test/', seq), 't', '{}', NOW()
                  FROM seq_1_to_100000""" if _is_mariadb(db) else 'SELECT 1')
    if not count(db, 'scraping_sessions'):
        pytest.skip('Needs the sequence tables of MariaDB')
    db.execute("""INSERT INTO page_captures (session_id, host, fetched_at, body_sha256, body_bytes, charset, is_exact, response_headers, extractor_version)
                  SELECT seq, CONCAT('h', seq % 2000, '.test'), NOW(), SHA2(seq, 256), 5, 'utf-8', 1, '[]', 1 FROM seq_1_to_100000""")
    db.execute("""INSERT INTO scrape_jobs (id, user_id, url, url_hash, status, session_id, run_after, created_at, updated_at)
                  SELECT MD5(seq), 1 + seq % 2, 'u', SHA2(seq, 256), 'done', seq, NOW(), NOW(), NOW() FROM seq_1_to_20000""")
    db.execute("INSERT INTO crawl_captures (session_id, page_id) SELECT seq, 1 FROM seq_50000_to_70000")
    db.execute("INSERT INTO removed_pages (session_id, state, reason, hidden_at) SELECT seq, 'hidden', 'blocked_site', NOW() FROM seq_1000_to_6000")
    db.execute('ANALYZE TABLE scraping_sessions, page_captures, scrape_jobs, crawl_captures, removed_pages')
    db.fetchall()
    seen = []
    real = SiteModel.list_for_user
    import app.models.site_model as module
    connection = module.get_db_connection

    class Spy:
        def __init__(self, cursor):
            self._cursor = cursor

        def __enter__(self):
            self._cursor.__enter__()
            return self

        def __exit__(self, *a):
            return self._cursor.__exit__(*a)

        def execute(self, sql, params=()):
            seen.append((sql, params))
            return self._cursor.execute(sql, params)

        def __getattr__(self, name):
            return getattr(self._cursor, name)

    from contextlib import contextmanager

    @contextmanager
    def spied():
        with connection() as conn:
            class Conn:
                def cursor(self):
                    return Spy(conn.cursor())
            yield Conn()
    module.get_db_connection = spied
    try:
        for options in ({'limit': 51, 'latest': True}, {'limit': 51}, {'limit': 51, 'before': 40000}):
            started = time.monotonic()
            assert real(2, **options)
            assert time.monotonic() - started < 2
    finally:
        module.get_db_connection = connection
    from app.models.removal_model import RemovalModel
    started = time.monotonic()
    assert RemovalModel.sweep() == 0
    assert time.monotonic() - started < 5
    for sql, params in seen:
        db.execute('EXPLAIN ' + sql, params)
        for row in db.fetchall():
            assert 'join buffer' not in (row['Extra'] or ''), (sql, row)
            assert row['table'] != 'r' or row['type'] in ('eq_ref', 'ref', 'index_subquery', 'unique_subquery'), (sql, row)


def _is_mariadb(db):
    db.execute('SELECT VERSION() AS v')
    return 'maria' in db.fetchone()['v'].lower()


# ---- two administrators, lists, and reasons ----

def test_hiding_does_not_undo_what_somebody_else_decided(admin, client, db):
    pages = [own(1, f'http://p{i}.test/', f'<p>text {i}</p>') for i in range(3)]
    hide(admin, *pages[:2])
    restore(admin, pages[0])  # the other administrator, after the list was read

    def send(status, ids, **seen):
        response = admin.post('/admin/removed/hide', json={'ids': ids, 'seen': {k[1:]: v for k, v in seen.items()}})
        assert response.status_code == status, response.text
        return response.json
    seen = {f'p{pages[0]}': 'hidden', f'p{pages[1]}': 'hidden', f'p{pages[2]}': 'visible'}
    answer = send(409, pages, **seen)
    assert answer['code'] == 'changed' and answer['states'] == {str(pages[0]): 'kept'}
    assert state(db, pages[0])['state'] == 'kept' and state(db, pages[2]) is None  # nothing was hidden
    send(200, pages, **{**seen, f'p{pages[0]}': 'kept'})
    assert [state(db, p)['state'] for p in pages] == ['hidden'] * 3
    restore(admin, pages[0])
    hide(admin, pages[0])  # without it, as before
    for bad in ([], 'x', {'999': 'hidden'}, {str(pages[0]): 'gone'}, {str(pages[0]): None}, {str(pages[0]): []}):
        assert admin.post('/admin/removed/hide', json={'ids': pages, 'seen': bad}).status_code == 400


def test_a_refused_restore_says_why(admin, db):
    pages = [own(1, f'http://{host}/', f'<p>{host}</p>') for host in (onion(1), 'blocked.test', 'fine.test')]
    hide(admin, *pages)
    listed(db, onion(1))
    admin.put('/admin/crawler/sites', json={'ids': [add_site(db, 'blocked.test')], 'status': 'blocked'})
    answer = restore(admin, *pages, status=409)
    assert answer['code'] == 'site_blocked' and answer['reasons'] == {str(pages[0]): 'blocklist', str(pages[1]): 'site_blocked'}
    assert answer['error'] == f'The site of these pages is blocked here: {pages[1]}. The site of these pages is on the abuse list: {pages[0]}'
    assert restore(admin, pages[0], status=409)['error'] == f'The site of these pages is on the abuse list: {pages[0]}'


def test_an_uploaded_list_can_be_removed(admin, db):
    from app.utils.blocklist import blocklist
    path = '/admin/crawler/blocklist/upload'
    assert admin.delete(path).status_code == 404
    page = own(1, f'http://{onion(1)}/', '<p>x</p>')
    answer = admin.post(path, json={'text': '\n'.join(md5(onion(i)) for i in (1, 2))}).json['data']
    assert (answer['uploaded'], answer['onion_refused']) == (2, False) and state(db, page)['state'] == 'hidden'
    db.execute('UPDATE blocked_hosts SET source = 3 WHERE host_md5 = %s', (bytes.fromhex(md5(onion(2))),))  # Ahmia has it too
    answer = admin.delete(path).json['data']
    assert (answer['entries'], answer['ahmia'], answer['uploaded'], answer['onion_refused']) == (1, 1, 0, False)
    assert blocklist.reason(onion(2)) == 'blocklist' and blocklist.reason(onion(1)) is None
    assert state(db, page)['state'] == 'hidden' and log(db, 'crawler')[-1] == 'Removed the uploaded abuse list: 2 entries'

    db.execute('DELETE FROM blocked_hosts')
    admin.post(path, json={'text': md5(onion(3))})
    assert admin.delete(path).json['data']['onion_refused'] is True  # no list is left, and one is required
    assert admin.get('/admin/crawler').json['data']['blocklist']['onion_refused'] is True
    assert admin.post('/scrap/jobs', json={'url': f'http://{onion(5)}/'}).json['code'] == 'blocklist_missing'
    admin.put('/admin/settings', json={'require_blocklist': False})
    assert admin.get('/admin/crawler').json['data']['blocklist']['onion_refused'] is False


def test_who_holds_a_page(admin, client, db):
    page, free = own(2, 'http://a.test/', '<p>x</p>'), own(2, 'http://b.test/', '<p>y</p>')
    cases = []
    for _ in range(3):
        case = client(2).post('/cases', json={'title': 'Secret title'}).json['data']['id']
        for number in (page, free) if not cases else (page,):
            client(2).post(f'/cases/{case}/items', json={'session_id': number})
        cases.append(case)
    client(2).put(f'/cases/{cases[1]}/hold', json={'on': True})
    admin.put(f'/admin/cases/{cases[2]}/hold', json={'on': True})
    hide(admin, page, free)
    answer = admin.get('/admin/removed')
    assert {p['id']: (p['on_hold'], p['hold_cases']) for p in answer.json['data']['pages']} == {page: (True, cases[1:]), free: (False, [])}
    assert 'Secret' not in answer.text
    assert [client(2).get(f'/cases/{case}').json['data']['hold_by'] for case in cases] == [None, 'user2', 'user1']
