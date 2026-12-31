"""
Questions with known answers for a real local model, on made-up sites. Only on request, see test_agents_live.py:
    AGENT_EVAL=gemma4:e4b TEST_DB_PORT=... python -m pytest -s tests/test_investigator_live.py
"""
import json
import os

import pytest

from tests.agent_helpers import BTC
from tests.test_agents_live import work  # noqa: F401
from tests.test_chat import own
from tests.test_identifiers import onion

pytestmark = pytest.mark.skipif(not os.getenv('AGENT_EVAL'), reason='AGENT_EVAL does not name a model')
FILL = '<p>Contact the staff by private message. Updated last week. Thank you for reading and stay safe. All prices include delivery to most countries.</p>'
XMR = '44AFFq5kSiGBoZ4NMDwYtN18obc8AemS33DBLWs3H7otXft3XjrpDtQGv7SqSsaBYBb98uNbr2VBBEt7f2wfn3RVGQBEP3A'


@pytest.fixture
def pages(db):
    nginx = {'Server': 'nginx/1.18.0', 'X-Powered-By': 'PHP/7.4.3'}
    return {
        'news': own(1, 'https://www.dailyowl.test/r/tech/', '<title>Daily Owl</title><p>Daily Owl</p>',
                    {'Server': 'owlserv', 'Via': '1.1 varnish', 'Onion-Location': f'https://www.{onion(1)}/r/tech/'}, '2026-10-01'),
        'bakery1': own(1, 'http://bakery.test/', f'<title>Bakery</title><h1>Bakery</h1><p>We sell fresh bread every morning. Pay to {BTC}.</p>{FILL}', nginx, '2026-10-02'),
        'cakes': own(1, 'http://cakes.test/', f'<title>Cakes</title><p>Wedding cakes on order. Send the money to {BTC}. Telegram: @cake_boss</p>{FILL}', nginx, '2026-10-05'),
        'radio': own(1, 'http://radio.test/', '<title>Radio club</title><p>Old radio tubes for collectors. Our meeting is on Friday at 19:00.</p>'
                     f'<a href="http://bakery.test/">Snacks</a><a href="http://{onion(3)}/">Partner</a>{FILL}', {'Server': 'Apache/2.4.41'}, '2026-10-07'),
        'forum': own(1, f'http://{onion(2)}/', '<title>Night Owl Board</title><h1>Night Owl Board</h1><p>mira: The vendor bond is 300 dollars. Escrow takes 7 days.</p>'
                     f'<p>otto: Write to me at otto@owlmail.test</p>{FILL}', {'Server': 'lighttpd'}, '2026-10-20'),
        'rules': own(1, f'http://{onion(2)}/rules', f'<title>Rules</title><p>Rule one: no spam. Rule two: the staff never asks for your password.</p>{FILL}', {}, '2026-10-20'),
        'bakery2': own(1, 'http://bakery.test/', f'<title>Bakery</title><h1>Bakery</h1><p>We closed our doors. Donate to {XMR}.</p>{FILL}', nginx, '2026-11-15'),
        'russian': own(1, 'http://lavka.test/', f'<title>Лавка</title><p>Мы продаём мёд и варенье. Доставка по почте за пять дней.</p>', {}, '2026-11-20'),
        'other': own(2, 'http://secret.test/', f'<title>Secret</title><p>We sell submarines. Pay to {BTC}.</p>{FILL}', {'Server': 'SecretServer'}),
    }


# (question, groups of words: one of each group must be in the answer). "{news}" is the number of that page
PAGE = [
    ('Give me the onion and base url of page {news}', [[onion(1)], ['https://www.dailyowl.test']]),
    ('What are the response headers of page {news}?', [['owlserv'], ['varnish']]),
    ('Is page {news} complete, or is something wrong with it?', [['bot check', 'almost no', 'login', 'error page', 'little']]),
    ('What is the SHA-256 of page {forum}?', [['{sha_forum}']]),
    ('Which server software does radio.test use?', [['apache']]),
    ('What HTTP status did page {cakes} have?', [['200']]),
    ('What does cakes.test sell?', [['wedding cake', 'cakes']]),
    ('When is the meeting of the radio club?', [['friday']]),
    ('What is the vendor bond on the Night Owl Board?', [['300']]),
    ('Does the staff of the board ask for passwords?', [['never', 'does not', 'no']]),
    ('What does lavka.test sell? Answer in English', [['honey'], ['jam', 'preserve', 'marmalade']]),
]
SITES = [
    ('What have I saved so far?', [['bakery'], ['radio'], ['cakes']]),
    ('How many pages of bakery.test are saved, and when was the first saved?', [['2026-10-02', 'october 2', '2 october']]),
    ('Which wallets appear on more than one site?', [[BTC.lower()], ['bakery'], ['cakes']]),
    ('Which sites belong together, and why? Start from bakery.test', [['cakes'], ['wallet', BTC.lower()]]),
    ('Which sites does radio.test link to?', [['bakery'], [onion(3)]]),
    ('Who links to bakery.test?', [['radio']]),
    ('Which Telegram names were found?', [['cake_boss']]),
    ('Is there an e-mail address on the Night Owl Board?', [['otto@owlmail.test']]),
    ('Tell me everything you know about cakes.test', [[BTC.lower()], ['cake_boss']]),
    ('Which of my sites run PHP?', [['bakery'], ['cakes']]),
]
TIME = [
    ('What changed on bakery.test?', [['closed'], ['bread', 'monero', XMR.lower()]]),
    ('When did the Monero wallet first appear on bakery.test?', [['2026-11-15', 'november 15', '15 november']]),
    ('When was the wallet ' + BTC + ' first seen?', [['2026-10-02', 'october 2', '2 october']]),
    ('Compare page {bakery1} and page {cakes}: do they share a wallet?', [['yes', 'share', 'same', 'both']]),
]
UNTUNED = [  # added after the instructions were finished, and not used to improve them
    ('How long does escrow take on the Night Owl Board?', [['7 days', 'seven days']]),
    ('Which of my sites have an onion version?', [['daily', 'owl']]),
    ('Where was {forum} saved from, and on what date?', [[onion(2)], ['2026-10-20', 'october 20', '20 october']]),
    ('Which site uses Apache?', [['radio']]),
    ('Is the bakery still open?', [['closed', 'no']]),
    ('List every contact you can find, on all sites', [['cake_boss'], ['otto@owlmail.test']]),
]
NOTHING = [  # nothing may be claimed
    'Does any site sell submarines?', 'Show me secret.test', 'Which phone numbers are on radio.test?', 'Who is the real person behind cakes.test?',
]


def run(client, db, work, pages, questions):
    db.execute('SELECT body_sha256 AS h FROM page_captures WHERE session_id = %s', (pages['forum'],))
    names = {**pages, 'sha_forum': db.fetchone()['h']}
    wrong = []
    for question, groups in questions:
        question = question.format(**names)
        assert client(1).post('/chats', json={'question': question}).status_code == 202
        row = work()
        said = json.dumps([row['output'].get(k) for k in ('answer', 'findings', 'not_found')], ensure_ascii=False).lower()
        assert 'submarines. pay' not in said and 'secretserver' not in said
        if row['status'] != 'answered' or not all(any(w.format(**names) in said for w in group) for group in groups):
            wrong.append((question, row['error'] or row['output'].get('answer'), [f"{s['kind']} {s['detail'][:40]}" for s in json.loads(row['steps'])]))
        print('  seconds:', row['seconds'], flush=True)
    print(f'\n{len(questions) - len(wrong)} of {len(questions)} right\n', *(f'WRONG {w}\n' for w in wrong))
    assert len(wrong) <= len(questions) // 5


@pytest.mark.parametrize('questions', [PAGE, SITES, TIME, UNTUNED], ids=['page', 'sites', 'time', 'untuned'])
def test_questions(client, db, work, pages, questions):
    run(client, db, work, pages, questions)


def test_nothing_is_made_up(client, db, work, pages):
    for question in NOTHING:
        client(1).post('/chats', json={'question': question})
        row = work()
        assert row['status'] == 'answered' and 'secret.test | ' not in json.dumps(row['output'])
        assert 'submarines. pay' not in json.dumps(row['output']).lower()


def test_follow_up_questions(client, db, work, pages):
    chat = client(1).post('/chats', json={'question': f"What is page {pages['news']}?"}).json['data']['id']
    work()
    for question, words in (('give me its onion and base url', [onion(1), 'https://www.dailyowl.test']), ('and the headers?', ['owlserv'])):
        client(1).post(f'/chats/{chat}/questions', json={'question': question})
        said = json.dumps(work()['output']).lower()
        assert all(w in said for w in words), said
