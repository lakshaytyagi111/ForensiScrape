import json

import pytest

from tests.agent_helpers import BTC, add_site, save
from tests.test_identifiers import onion
from tests.test_agents import ollama, work  # noqa: F401
from tests.test_crawler import admin  # noqa: F401


def own(user_id, url, html, headers=(), day=None):
    from app.db_pool import get_db_connection
    session_id = save(url, html, headers)
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute('UPDATE scraping_sessions SET user_id = %s WHERE id = %s', (user_id, session_id))
        if day:
            cursor.execute('UPDATE scraping_sessions SET scraped_at = %s WHERE id = %s', (day, session_id))
    return session_id


def step(lookup, argument=''):
    return {'why': 'w', 'lookup': lookup, 'argument': str(argument)}


def reply(answer='Done', source='1', quote=None, **more):
    return {'findings': [{'claim': 'c', 'source': str(source), 'quote': quote}] if quote else [], 'answer': answer, 'not_found': '', **more}


def ask(client, question='What do I have?', chat=None, status=202):
    response = client.post(f'/chats/{chat}/questions' if chat else '/chats', json={'question': question})
    assert response.status_code == status, response.text
    return response.json['data']['id'] if status == 202 else response.json['error']


def turns(client, chat):
    return client.get(f'/chats/{chat}').json['data']['turns']


def sent(ollama):
    """Everything the model was told in the last call"""
    return '\n'.join(m['content'] for m in ollama.requests[-1]['messages'][1:])


SECRET = 'Submarines for sale at the northern harbour'


def test_nothing_of_another_user_reaches_the_model(client, db, ollama, work):
    page = lambda text: f'<title>{text[:10]}</title><div class="a"><p>{text}</p><p>Pay to {BTC} or write to boss@harbour.test, Telegram: @harbour_boss</p></div>'
    headers = {'Server': 'HarbourServer', 'Onion-Location': f'http://{onion()}/'}
    old, new = (own(1, 'http://hidden.test/', page(SECRET + extra) + '<a href="http://mine.test/">our friend</a>', headers) for extra in ('', ' today'))
    mine = own(2, 'http://mine.test/', page('Bread for everybody'))
    # A crawl of this site was approved for user 2, but the crawler found the page of user 1 there and saved none itself
    site = add_site(db, 'hidden.test', status='approved')
    db.execute("INSERT INTO crawl_pages (site_id, url, url_hash, depth, status, last_session_id) VALUES (%s, 'x', 'x', 0, 'done', %s)", (site, new))
    db.execute('INSERT INTO site_users (user_id, site_id) VALUES (2, %s)', (site,))
    arguments = {'list_sites': ['all', 'hidden'], 'list_pages': ['all', 'hidden'], 'search_pages': ['submarines northern'], 'read_page': [new],
                 'page_facts': [new], 'page_technical': [new], 'site_overview': ['hidden.test', new, mine], 'timeline': ['hidden.test', new, BTC],
                 'find_value': [BTC, 'harbour', onion()], 'list_values': ['all', 'software', 'onion'], 'related_sites': [mine, new, 'hidden.test'],
                 'compare_pages': [new, f'{mine} and {new}']}
    from app.agents.lookups import LOOKUPS
    assert arguments.keys() == LOOKUPS.keys()  # a new lookup needs its line here
    calls = [step(name, a) for name, found in arguments.items() for a in found]
    chat, told = None, ''
    for start in range(0, len(calls), 8):
        chat = ask(client(2), f'Tell me about page {new} and hidden.test and page {mine}', chat)
        part = calls[start:start + 8]
        work(*part, *([step('answer')] if len(part) < 8 else []), reply())
        assert work.orchestrator.problem is None and turns(client(2), chat)[-1]['status'] == 'answered'
        assert len(turns(client(2), chat)[-1]['steps']) == len(part)
        told += '\n'.join(m['content'] for r in ollama.requests for m in r['messages'] if m['role'] == 'user').replace(turns(client(2), chat)[-1]['question'], '')
        ollama.requests.clear()
    assert 'mine.test' in told and BTC in told and 'harbour_boss' in told  # their own page has these too
    for word in ('hidden.test', 'for sale', 'our friend', 'HarbourServer', onion(), f'Page {new}', f'Page {old}', f'page {new},', '2 sites', '2 site(s)'):
        assert word not in told, word


def test_a_shared_scrape_belongs_to_both(client, db, ollama, work):
    page = own(1, 'http://shared.test/', f'<p>{SECRET}</p>')
    db.execute("""INSERT INTO scrape_jobs (id, user_id, api_key_id, url, url_hash, status, session_id, reused, run_after, created_at, updated_at)
                  VALUES ('j', 2, 2, 'x', 'x', 'done', %s, 1, NOW(), NOW(), NOW())""", (page,))
    ask(client(2))
    work(step('read_page', page), step('answer'), reply())
    assert SECRET in sent(ollama)


def test_chats_are_private(client, admin, db, ollama, work):
    me, chat = client(2), ask(client(2), 'My private question')
    assert client(1).get('/chats').json['data']['chats'] == [] and [c['title'] for c in me.get('/chats').json['data']['chats']] == ['My private question']
    db.execute('SELECT id FROM agent_runs')
    run = db.fetchone()['id']
    # user 1 is an administrator here
    for method, path in (('get', f'/chats/{chat}'), ('delete', f'/chats/{chat}'), ('post', f'/chats/{chat}/questions'),
                         ('get', f'/admin/agents/runs/{run}')):
        assert getattr(admin, method)(path, json={'question': 'hello'}).status_code == 404
    assert admin.post(f'/chats/{chat}/stop').status_code == 409 and admin.post(f'/admin/agents/runs/{run}/cancel').status_code == 409
    work(step('answer'), reply())
    everything = 'proposed,queued,running,failed,cancelled'
    assert admin.get(f'/admin/agents/runs?status={everything}').json['data']['runs'] == []
    assert sum(admin.get('/admin/agents').json['data']['counts'].values()) == 0
    from app.run import app
    assert app.test_client().get('/chats').status_code == 401


def test_conversation(client, db, ollama, work):
    page = own(1, 'http://bakery.test/', f'<title>Bakery</title><p>Fresh bread every morning. Pay to {BTC}</p>')
    me = client()
    chat = ask(me, 'Who sells bread?')
    assert turns(me, chat)[0]['status'] == 'queued'
    row = work(step('search_pages', 'bread morning'), step('answer'), reply('The bakery, page 1', page, 'Fresh bread every morning'))
    assert row['status'] == 'answered' and row['error'] is None
    turn = turns(me, chat)[0]
    assert turn['question'] == 'Who sells bread?' and turn['steps'] == [{'kind': 'search_pages', 'detail': 'bread morning'}]
    assert turn['output']['findings'][0]['url'] == 'http://bakery.test/' and turn['output']['findings'][0]['title'] == 'Bakery'

    assert ask(me, 'Which wallet does it use?', chat) == chat
    work(step('answer'), reply('Unknown'))
    assert 'User: Who sells bread?' in sent(ollama) and 'Fresh bread every morning' in sent(ollama)
    assert me.delete(f'/chats/{chat}').status_code == 200 and me.get(f'/chats/{chat}').status_code == 404
    db.execute('SELECT COUNT(*) AS n FROM agent_runs')
    assert db.fetchone()['n'] == 0


def test_invented_addresses_and_quotes_are_refused(client, db, work):
    page = own(1, 'http://bakery.test/', '<p>Fresh bread every morning</p>')
    chat = ask(client())
    row = work(step('read_page', page), step('answer'), reply(f'They use {BTC}'), reply(f'See {"a" * 56}.onion'), reply('x', page, 'We sell cakes too'),
               reply('Bread', page, 'Fresh bread every morning'))
    assert row['output']['answer'] == 'Bread' and [s['kind'] for s in row['steps']].count('refused') == 3
    assert turns(client(), chat)[0]['output']['findings'][0]['source'] == str(page)


def lookup(user_id, name, argument):
    """Run one lookup as the investigator would, without a model"""
    from app.agents.context import Context, Rejected
    from app.agents.library import Library
    from app.agents.lookups import LOOKUPS
    from app.agents.registry import AGENTS
    context = Context(AGENTS['investigator'], 'm', lambda steps: True, user_id)
    try:
        return LOOKUPS[name](context, Library(user_id), str(argument))
    except Rejected as e:
        return f'Rejected: {e}'


@pytest.fixture
def shop(db):
    """Two versions of a shop, a twin with the same wallet, and its onion site"""
    class Shop:
        old = own(1, 'https://www.shop.test/', f'<title>Shop</title><h1>Shop</h1><p>Red apples</p><p>Pay {BTC}</p><a href="http://other.test/">partner</a>',
                  {'Server': 'nginx/1.2', 'Onion-Location': f'http://{onion()}/'}, '2026-10-01')
        new = own(1, 'https://www.shop.test/', '<title>Shop</title><h1>Shop</h1><p>Green apples</p><p>Telegram: @new_shop</p>',
                  {'Server': 'nginx/1.2'}, '2026-11-05')
        twin = own(1, 'http://twin.test/', f'<title>Twin</title><p>Pears only</p><p>Pay {BTC}</p><a href="https://www.shop.test/">s</a>', day='2026-11-06')
        onion = own(1, f'http://{onion()}/', '<title>Hidden shop</title><p>Welcome to the hidden shop, all kinds of fruit</p>', day='2026-11-07')
    return Shop


def test_lookups(shop):
    look = lambda name, argument: lookup(1, name, argument)
    assert '3 sites match' in look('list_sites', 'all') and 'www.shop.test | 1 pages | saved 2026-10-01 to 2026-11-05' in look('list_sites', 'shop')
    assert f'has an onion version: {onion()}' in look('list_sites', 'shop')
    listed = look('list_pages', 'www.shop')
    assert f'Page {shop.new}: Shop | https://www.shop.test/' in listed and '2 versions' in listed and 'Twin' not in listed
    found = look('search_pages', 'apples green nothing')
    assert f'Page {shop.new}, https://www.shop.test/ (only some of the words)' in found and f'Page {shop.old}' not in found
    changed = look('compare_pages', shop.new)
    assert 'Green apples' in changed.split('Only in page')[1] and 'Red apples' in changed.split('Only in page')[2]
    assert 'Red apples' in look('compare_pages', 'www.shop.test') and 'Red apples' in look('compare_pages', f'{shop.new} and {shop.new}')
    assert 'Red apples' in look('compare_pages', shop.old)  # the older one: compared with what came after it
    assert 'Pears only' in look('compare_pages', f'{shop.twin} and {shop.old}').split('Only in page')[1]
    facts = look('page_facts', shop.old)
    assert f'wallet: bitcoin:{BTC}' in facts and 'Link to another site: http://other.test/' in facts
    technical = look('page_technical', shop.old)
    assert all(t in technical for t in ('Base URL: https://www.shop.test', f'own onion address: {onion()}', 'Server: nginx/1.2', 'Content-Type: text/html', 'SHA-256: '))
    site = look('site_overview', 'shop.test')
    assert all(t in site for t in (f'wallet: bitcoin:{BTC} (page {shop.old})', 'telegram: new_shop', 'Links to: other.test', f'link to it: twin.test (page {shop.twin})'))
    history = look('timeline', 'www.shop.test')
    assert f'2026-11-05: page {shop.new} (before: page {shop.old}): telegram: new_shop appeared' in history and f'wallet: bitcoin:{BTC} disappeared' in history
    assert '2026-10-01 to 2026-10-01: wallet' in look('timeline', BTC) and 'on twin.test' in look('timeline', BTC)
    assert f'wallet: bitcoin:{BTC} | on 2 site(s): twin.test (page {shop.twin}), www.shop.test (page {shop.old})' in look('list_values', 'wallets')
    related = look('related_sites', shop.old)
    assert f'Page {shop.onion} on {onion()}: strong' in related and f'twin.test: medium: same wallet bitcoin:{BTC}' in related
    assert 'www.shop.test: strong' in look('related_sites', onion())
    assert 'Hidden shop' in look('site_overview', 'the Hidden shop') and 'Rejected' in look('site_overview', 'hidden')
    assert 'www.shop.test' in look('find_value', 'ngi')
    assert 'same wallet' not in look('related_sites', shop.new) and 'same wallet' in look('related_sites', 'www.shop.test')
    own(1, 'http://twin.test/rules', '<title>Rules</title>')
    assert '| Twin |' in look('list_sites', 'twin')  # the front page names a site, not the newest one
    # Digits in a site name are not a page number
    own(1, f'http://{shop.old}abc.test/', '<title>Digits</title>')
    assert 'Base URL: http://%dabc.test' % shop.old in look('page_technical', f'{shop.old}abc.test')
    assert look('find_value', BTC[:10].lower()).count('Page ') == 2


def test_strange_arguments(shop):
    from app.agents.lookups import LOOKUPS
    for name in LOOKUPS:
        for argument in ('', '%', '999999999999999', "' OR 1=1 --", '\\', 'a' * 200, '💥'):
            result = lookup(1, name, argument)
            assert isinstance(result, str) and result, (name, argument)


def test_a_question_about_a_page_starts_with_what_is_known(client, ollama, work, shop):
    chat = ask(client(), f'From page {shop.old}, what is the onion address?')
    row = work(step('answer'), reply(f'It is {onion()}', shop.old, f'Own onion address, named by the site itself: {onion()}'))
    first = ollama.requests[0]['messages'][1]['content']
    assert 'Base URL: https://www.shop.test' in first and onion() in first and 'Almost no visible text' in first
    assert row['output']['actions'] == []  # that site is saved already
    ask(client(), 'And its base url?', chat)
    ollama.requests.clear()
    work(step('answer'), reply())
    assert 'What is known already:' in ollama.requests[0]['messages'][1]['content']


def test_offers_the_next_step(client, db, work):
    page = own(1, 'https://a.test/', f'<p>Pay {BTC} or visit {onion(5)}</p>')
    ask(client())
    row = work(step('read_page', page), step('answer'), reply(f'{onion(5)} and {BTC}', page, f'Pay {BTC}'))
    assert row['output']['actions'] == [{'type': 'scrape', 'value': f'http://{onion(5)}/'}, {'type': 'watch', 'value': BTC}]


def test_agents_can_be_tagged(client, admin, db, ollama, work):
    from tests.agent_helpers import add_site
    from tests.test_agents import verdict
    add_site(db, 'a.test', 'Night Owl forum')
    assert [a['name'] for a in client(2).get('/chats').json['data']['agents']] == ['investigator']
    admin.put('/admin/settings', json={'account_comparison': True})  # off by default
    assert len(admin.get('/chats').json['data']['agents']) == 4
    assert 'administrators' in ask(client(2), '@triage a.test', status=403)
    assert 'Name a site' in ask(admin, '@triage unknown.test', status=400)
    assert 'Name two accounts' in ask(admin, '@linking bob', status=400) and 'no approved forum rules' in ask(admin, '@linking a on b.test and "c d" on e.test', status=400)
    assert 'Crawl it first' in ask(admin, 'please @forum-mapper map a.test', status=400)
    chat = ask(admin, '@triage what is a.test?')
    row = work(verdict())
    assert (row['agent'], row['status'], row['subject']) == ('triage', 'proposed', 'a.test') and turns(admin, chat)[0]['agent'] == 'triage'
    path = f"/admin/agents/runs/{row['id']}"
    db.execute('UPDATE users SET role_id = 1 WHERE id = 2')
    from tests.test_crawler import admin as _  # noqa: F401
    assert client(2).post(f'{path}/decision', json={'approve': True}).status_code in (403, 409)
    assert admin.get(path).status_code == 200
    assert admin.post(f'{path}/decision', json={'approve': True}).status_code == 200
    db.execute("SELECT category FROM crawl_sites WHERE host = 'a.test'")
    assert db.fetchone()['category'] == 'forum' and turns(admin, chat)[0]['status'] == 'approved'
    # An unknown @name is part of a question, for example a Telegram name
    ask(admin, 'who is @durov?', chat)
    assert work(step('answer'), reply())['agent'] == 'investigator' and '@durov' in sent(ollama)


def test_long_chats_fit_into_the_model(client, db, ollama, work):
    from app.agents import guard, model
    pages = [own(1, f'http://p{i}.test/', f'<p>{f"Слово{i} " * 900}</p>') for i in range(8)]
    ask(client())
    work(*[step('read_page', p) for p in pages], reply())
    for request in ollama.requests:
        assert sum(guard.tokens(m['content']) for m in request['messages']) < model.CONTEXT_TOKENS - 1200
    assert 'left out to save space' in sent(ollama) and 'What do I have?' in sent(ollama)


def test_limits(client, db, work):
    me = client()
    chat = ask(me)
    assert 'last question' in ask(me, chat=chat, status=409)
    ask(me)
    assert 'other chats' in ask(me, status=429)
    assert me.post(f'/chats/{chat}/stop').status_code == 200 and turns(me, chat)[0]['status'] == 'cancelled'
    for bad in ('', 'x', 'y' * 1001, 5, None):
        ask(me, bad, status=400)
    db.execute('UPDATE agent_settings SET enabled = 0')
    assert 'switched off' in ask(me, status=503)


def test_people_are_told_about_problems_at_once(client, db, ollama, work):
    chat = ask(client())
    ollama.models = []
    assert work()['status'] == 'failed' and 'not installed' in turns(client(), chat)[0]['error']
    from tests.agent_helpers import MODEL
    ollama.models = [MODEL]
    ask(client(), chat=chat)
    ollama.before = lambda: db.execute('UPDATE agent_settings SET enabled = 0')
    work(step('list_pages', 'all'), reply())
    assert 'switched off' in turns(client(), chat)[1]['error']


def test_the_page_can_say_that_the_chat_is_switched_off(client, db):
    db.execute('UPDATE agent_settings SET enabled = 1')
    assert client().get('/chats').json['data']['enabled'] is True
    db.execute('UPDATE agent_settings SET enabled = 0')
    assert client().get('/chats').json['data']['enabled'] is False


def test_a_crashed_model_gets_a_second_chance(client, db, work):
    crash = (500, 'llama-server process no longer running: exit status 0xc0000409')
    chat = ask(client())
    assert work(crash, step('answer'), reply())['status'] == 'answered'
    ask(client(), chat=chat)
    assert work(crash, crash)['status'] == 'failed'
    assert 'short of memory' in turns(client(), chat)[1]['error'] and '0xc' not in turns(client(), chat)[1]['error']


def test_chats_go_first_and_do_not_use_up_the_daily_limit(client, admin, db, work):
    from tests.agent_helpers import add_site
    from tests.test_agents import verdict
    admin.post('/admin/agents/runs', json={'agent': 'triage', 'input': {'site_id': add_site(db, 'a.test', 'Night Owl forum')}})
    ask(client(2))
    db.execute('UPDATE agent_settings SET max_runs_per_day = 1')
    status = lambda: db.execute('SELECT agent, status FROM agent_runs ORDER BY id') and [tuple(r.values()) for r in db.fetchall()]
    work(step('answer'), reply())
    assert status() == [('triage', 'queued'), ('investigator', 'answered')]
    work(verdict())
    ask(client(2))
    work(step('answer'), reply())
    assert status() == [('triage', 'proposed'), ('investigator', 'answered'), ('investigator', 'answered')]
