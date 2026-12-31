import time

import pytest
import requests

from app.errors import ScrapeFailed
from app.utils.analyser_model import MAX_ITEMS, Analyser, decode_html
from app.utils.crypto_addresses import find_crypto_addresses

VALID = {
    'bitcoin': ['1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa', '3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy',
                'bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4',
                'bc1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vqzk5jj0'],
    'ethereum': ['0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed', '0x' + 'ab' * 20],
    'monero': ['44AFFq5kSiGBoZ4NMDwYtN18obc8AemS33DBLWs3H7otXft3XjrpDtQGv7SqSsaBYBb98uNbr2VBBEt7f2wfn3RVGQBEP3A',
               '888tNkZrPN6JsEgekjMnABU4TBzc2Dt29EPAvkRxbANsAnjyPbb3iQ1YBRk1UXcdRsiKc9dhwMVgN5S9cQUiyoogDavup3H'],
    'bitcoin_cash': ['bitcoincash:qpm2qsznhks23z7629mms6s4cwef74vcwvy22gdx6a'],
    'ripple': ['rHb9CJAWyB4rj91VRWn96DkukG4bwdtyTh'],
}


def response(html, content_type='text/html', url='http://site.test/shop/', headers=()):
    response = requests.Response()
    response._content = html if isinstance(html, bytes) else html.encode()
    response.status_code, response.url = 200, url
    response.headers['Content-Type'] = content_type
    response.headers.update(headers)
    return response


def page(*args, **options):
    return Analyser(response(*args, **options)).run()


@pytest.mark.parametrize('chain, address', [(c, a) for c, found in VALID.items() for a in found])
def test_real_addresses_are_found_in_minified_html(chain, address):
    html = f'<title>t</title><table><tr><td>PAY</td><td>{address}</td><td>Copy</td></tr></table>'
    assert page(html).crypto_addresses == {chain: [address]}


@pytest.mark.parametrize('address', [
    '1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNb', 'bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t5',
    '0x5aAeb6053F3E94C9b9A09f33669435E7Ef1Beaed', VALID['monero'][0][:-1] + 'B', 'rHb9CJAWyB4rj91VRWn96DkukG4bwdtyTi',
])
def test_a_typo_fails_the_checksum(address):
    assert 'solana' in find_crypto_addresses(address) or not find_crypto_addresses(address)


def test_addresses_in_links_and_copy_buttons():
    btc, eth = VALID['bitcoin'][0], VALID['ethereum'][0]
    found = page(f'<a href="bitcoin:{btc}?amount=1">pay</a><button data-clipboard-text="{eth}">copy</button>').crypto_addresses
    assert found == {'bitcoin': [btc], 'ethereum': [eth]}


@pytest.mark.parametrize('html, content_type', [
    ('<title>Форум</title>'.encode('cp1251'), 'text/html; charset=windows-1251'),
    ('<meta charset="windows-1251"><title>Форум</title>'.encode('cp1251'), 'text/html'),
    ('<title>Форум</title>'.encode(), 'text/html; charset=iso-8859-99'),
    (('<title>Форум</title><p>' + 'Добро пожаловать на наш форум. Правила сайта и новости. ' * 20).encode('cp1251'), 'text/html'),
])
def test_other_charsets(html, content_type):
    assert page(html, content_type).title == 'Форум'


def test_hostile_charset_label_is_ignored():
    assert decode_html(b'hi \xff', 'text/html; charset=punycode')[0].startswith('hi ')


@pytest.mark.parametrize('html', ['', 'plain', '<title>', '<title></title>', '<![if', '<!DOCTYPE', '<a href>', '<a href="http://[">x',
                                  '<base href="http://["><a href="/x">', '\0<p>', '&#xD800;', '<img src=" ">'])
def test_broken_pages_do_not_raise(html):
    assert page(html).title is None


def test_links():
    result = page('<a href="/a"> A <b>b</b></a><a href="/a">dup</a><a href="#x">x</a><a href="javascript:alert(1)">x</a>'
                  '<a href="http://other.test">o</a><img src="data:image/png;base64,AAAA"><img src="i.png" alt="pic">')
    assert result.urls == [{'text': 'A b', 'url': 'http://site.test/a', 'type': 'internal'},
                           {'text': 'o', 'url': 'http://other.test', 'type': 'external'}]
    assert [i['url'] for i in result.images] == ['http://site.test/shop/i.png']


def test_emails():
    result = page('<p>a@b.com a@b.com logo@2x.png x [at] y.org, joe at mail dot com, meet at example.com</p>')
    assert result.regular_mails == ['a@b.com']
    assert result.maybe_mails == ['x [at] y.org', 'joe at mail dot com']


@pytest.mark.parametrize('html', ['a.' * 1_000_000, 'a@' * 1_000_000, 'a at ' * 400_000, ' ' * 2_000_000, '1' * 2_000_000,
                                  '<div>' * 100_000, '<a href=x>' * 100_000, '<' * 2_000_000, '<!--' * 400_000, 'a[at]' * 400_000,
                                  '-----BEGIN PGP PUBLIC KEY BLOCK-----' * 60_000, '<form><input name=a1><input name=b>' * 30_000,
                                  ''.join(f'<a href=/{i}>' for i in range(10_000)) + '<b>x</b>' * 60_000,
                                  # Embedded files, 10 MB each
                                  '<img src="data:image/png;base64,' + 'QUJD' * 2_500_000 + '">', '<img src="data:image/png;base64,QUJD">' * 270_000,
                                  'data:' * 2_000_000, 'data:a/b,' * 1_100_000, '"data:' * 1_600_000, 'd&#9;' * 2_000_000,
                                  '<i style="' + 'url(data:x/y,' * 770_000, '<i ' + 'a=data:a, ' * 1_000_000,
                                  '<i a="' + '&lt;i a=&quot;data:a/b,c' * 400_000, 'data:image/png;base64,' + 'QUJDREVGR0hJSktMTU5PUFFS\n' * 400_000,
                                  # Many attributes: with a file each, and with something close to one
                                  '<i ' + 'a=data:a/b,c ' * 700_000, '<i ' + 'a=data:a/b, ' * 800_000, '<i ' + 'a="data:(b,c" ' * 700_000])
def test_hostile_pages_are_analysed_in_time(html):
    start = time.monotonic()
    try:
        page(html)
    except ScrapeFailed as e:
        assert 'too complex' in str(e)
    assert time.monotonic() - start < 30


@pytest.mark.parametrize('inside', ['long text ' * 10_000, ' ' * 100_000 + 'x', '<b></b>' * 10_000, '<b>x </b>' * 10_000])
def test_nested_links_do_not_repeat_their_text(inside):
    """The parser never closes these links, so each one holds all that follow"""
    result = Analyser(response(''.join(f'<a href="/{i}">' for i in range(5_000)) + inside))
    start = time.monotonic()
    urls = result.urls
    assert time.monotonic() - start < 3 and len(urls) == 5_000
    assert max(len(u['text']) for u in urls) <= 500 and sum(len(u['text']) for u in urls) <= 1_000_000


def test_nested_headings_do_not_repeat_their_text():
    result = Analyser(response('<h1>' * 100 + '<b></b>' * 140_000 + 'x' * 1_000_000))
    start = time.monotonic()
    assert max(map(len, result.headings)) <= 500 and time.monotonic() - start < 0.5


def test_text_of_links_and_headings():
    result = page('<h1> The <b>big</b>\n<!-- no --> <i> </i>shop <script>no</script></h1><a href="/a">\n  A <b> b</b><![CDATA[c]]></a>')
    assert result.headings == ['The big shop'] and result.urls[0]['text'] == 'A b c'


def test_long_title_and_description_are_cut():
    result = page(f'<title>{"я" * 5000}</title><meta name="description" content="{"я" * 5000}">')
    assert result.title == 'я' * 500 and result.meta_description == 'я' * 2000


def test_number_of_crypto_addresses_is_limited(caplog):
    many = ' '.join(f'0x{i:040x}' for i in range(MAX_ITEMS + 500))
    found = page(f'<p>{many} {VALID["monero"][0]}</p>').crypto_addresses
    # Thousands of invented addresses of one kind must not push out a real one of another
    assert len(found['ethereum']) == MAX_ITEMS - 1 and found['monero'] == VALID['monero'][:1]
    assert 'kept 10000 of 10501' in caplog.text
