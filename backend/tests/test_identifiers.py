import base64
import hashlib
import random
import re
import time

import pytest

from app.utils.crypto_addresses import find_crypto_addresses
from tests.agent_helpers import save
from tests.test_analyser import page


def onion(number=1):
    key = hashlib.sha256(str(number).encode()).digest()
    check = hashlib.sha3_256(b'.onion checksum' + key + b'\x03').digest()[:2]
    return base64.b32encode(key + check + b'\x03').decode().lower() + '.onion'


def tox(number=1):
    raw = hashlib.sha256(str(number).encode()).digest() + b'\1\2\3\4'
    check = [0, 0]
    for i, byte in enumerate(raw):
        check[i % 2] ^= byte
    return (raw + bytes(check)).hex().upper()


def found(html, kind, **options):
    return [v for k, v in page(html, **options).fingerprints if k == kind]


@pytest.mark.parametrize('kind, html, expected', [
    ('telegram', '<a href="https://t.me/Shop_Bot">x</a> Telegram: @other_name <a href="https://t.me/share/url?u=1">s</a>', ['shop_bot', 'other_name']),
    ('telegram', '<a href="https://t.me/+AbCdEf123">x</a> we like telegram a lot, mail me @ home', ['+AbCdEf123']),
    ('jabber', '<a href="xmpp:Boss@jabber.test?message">x</a> Jabber: second@xmpp.test', ['boss@jabber.test', 'second@xmpp.test']),
    ('session', '<p>05' + 'ab' * 32 + '</p><p>06' + 'ab' * 32 + '</p>', ['05' + 'ab' * 32]),
    ('tox', f'<p>{tox()}</p><p>{tox()[:-1]}{"0" if tox()[-1] != "0" else "1"}</p>', [tox()]),
    ('analytics', '<script>ga("create","UA-1234567-3")</script><script src="https://www.googletagmanager.com/gtag/js?id=G-ABCDEF1234"></script>'
     '<p>G-SHOCKWATCH</p><img src="https://mc.yandex.ru/watch/1234567">', ['UA-1234567', 'G-ABCDEF1234', 'yandex-1234567']),
    ('software', '<meta name="generator" content="phpBB">', ['phpBB']),
    ('leak', '<address>Apache/2.4 (Debian) Server at shop.example.com Port 80</address><!-- db 8.8.4.4 --> 10.0.0.1 version 9.9.9.9 1.2.3.4.5',
     ['host shop.example.com', 'ip 8.8.4.4']),
    ('onion', f'<a href="http://www.{onion()}/x">x</a> {onion(2)} {"a" * 56}.onion', [f'www.{onion()}', onion(2)]),
    ('own_onion', f'<meta http-equiv="onion-location" content="http://{onion()}/a">', [onion()]),
])
def test_identifiers(kind, html, expected):
    assert found(html, kind) == expected


def test_own_onion_address_from_the_header():
    import requests
    from app.utils.analyser_model import Analyser
    response = requests.Response()
    response._content, response.status_code, response.url = b'<p>x</p>', 200, 'https://site.test/a'
    response.headers.update({'Onion-Location': f'https://www.{onion()}/a', 'Server': 'nginx'})
    values = Analyser(response).run().fingerprints
    assert ('own_onion', f'www.{onion()}') in values and ('software', 'nginx') in values


def test_tron():
    assert find_crypto_addresses('TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6u') == {'tron': ['TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t']}


@pytest.mark.parametrize('text', ['a' * 3_000_000, 'telegram ' * 300_000, '1.1.1.' * 400_000, 'xmpp:' + 'a.' * 1_000_000, 'gtag' * 500_000, 'a-.' * 900_000,
                                  ('a-' * 30 + 'a.') * 50_000, 'gtag ' * 600_000])
def test_hostile_pages_do_not_block(text):
    from bs4 import BeautifulSoup
    from app.utils.identifiers import find_identifiers
    soup, start = BeautifulSoup('', 'html.parser'), time.perf_counter()
    find_identifiers(soup, text, text, [], 'http://a.test/')
    assert time.perf_counter() - start < 5


@pytest.mark.parametrize('text', [('a-' * 30 + 'a.') * 50_000, 'gtag ' * 600_000, 'G-' * 1_500_000, 'gtag G-ABCDEFGH1 ' * 200_000,
                                  (('a-' * 31 + 'a.') * 3 + '_' + 'a' * 56 + '.onion ') * 12_000, '.onion' * 500_000, 'jid   -   ' * 300_000])
def test_onion_and_analytics_search_is_fast(text):
    from app.utils.identifiers import find_gtags, find_onions
    start = time.perf_counter()
    list(find_onions(text)), list(find_gtags(text))
    assert time.perf_counter() - start < 2


# The patterns the searches had before. They took minutes on hostile pages but define what is found
OLD_ONION = re.compile(r'\b((?:[a-z0-9-]{1,63}\.){0,3}[a-z2-7]{56}\.onion)\b', re.I)
OLD_GTAG = re.compile(r'(?:gtag|googletagmanager)[^<>]{0,200}?\b(G-[A-Z0-9]{8,12})\b')


def random_texts(pieces, longest):
    chance = random.Random(1)
    for _ in range(4000):
        yield ''.join(chance.choice(pieces) for _ in range(chance.randint(1, longest)))


def test_onion_search_finds_what_it_did_before():
    from app.utils.identifiers import find_onions
    name = 'ab2' * 18 + 'cd'
    pieces = [name, name, name.upper(), '.onion', '.onion', '.ONION', '.', '-', '_', ' ', '/', 'www.', 'a', '1', 'x' * 63 + '.', 'x' * 64 + '.',
              f'{name}.onion', f'www.{name}.onion', f'{name}.onion.', 'é', '\u212a', '\u017f', '\u0131']
    found = 0
    for text in random_texts(pieces, 12):
        assert list(find_onions(text)) == OLD_ONION.findall(text), text
        found += len(OLD_ONION.findall(text))
    assert found > 1000


def test_gtag_search_finds_what_it_did_before():
    from app.utils.identifiers import find_gtags
    pieces = [*['gtag', 'G-ABCDEF12', ' ', '"'] * 5, 'googletagmanager', 'GTAG', 'G-ABCDEF123456', 'G-ABCDEF1234567', 'G-ABC', 'G-', 'g-ABCDEF12', '-', '_', '\n', '<', '>', 'x', 'é', ' ' * 50, ' ' * 170, ' ' * 187, ' ' * 188, ' ' * 199, ' ' * 200]
    found = 0
    for text in random_texts(pieces, 14):
        assert list(find_gtags(text)) == OLD_GTAG.findall(text), text
        found += len(OLD_GTAG.findall(text))
    assert found > 300


def test_older_pages_are_updated_once(db, client):
    from app.backfill import backfill
    session_id = save('http://old.test/', '<p>Telegram: @old_shop, pay TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t</p>')
    broken = save('http://broken.test/', '<p>x</p>')
    db.execute("DELETE FROM page_fingerprints")
    db.execute("DELETE FROM similarity_index")
    db.execute('UPDATE page_captures SET identifiers_version = 0')
    db.execute("UPDATE scraping_sessions SET soup_data = 'junk' WHERE id = %s", (broken,))
    assert backfill() == 2 and backfill() == 0
    db.execute('SELECT kind, value FROM page_fingerprints WHERE session_id = %s ORDER BY kind', (session_id,))
    assert [tuple(r.values()) for r in db.fetchall()] == [('crypto', 'tron:TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t'), ('telegram', 'old_shop')]
    save('http://new.test/', '<p>Other text, Telegram: @old_shop</p>')
    from app.models.fingerprint_model import FingerprintModel
    assert [r['host'] for r in FingerprintModel.find_related(session_id)] == ['new.test']
