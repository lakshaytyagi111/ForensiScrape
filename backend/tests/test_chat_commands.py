"""Which chat messages are requests to scrape or crawl. Page text that somebody pastes must never become one."""
import time

import pytest
import requests

from app.errors import ScrapeFailed
from app.utils.chat_commands import read_request
from app.utils.url_utils import normalise_url
from tests.test_identifiers import onion

ONION = onion()
URL = f'http://{ONION}/'
CYRILLIC_A, ZERO_WIDTH, TURN_AROUND, NO_BREAK = '\u0430', '\u200b', '\u202e', '\xa0'


@pytest.mark.parametrize('message, expected', [
    (f'@scrape {ONION}', ('scrape', URL, None)),
    (f'  @CRAWL   {ONION}  ', ('crawl', URL, None)),
    (f'@crawl {ONION} up to 20 pages', ('crawl', URL, 20)),
    (f'@crawl {ONION} up to 1 page.', ('crawl', URL, 1)),
    (f'@crawl {ONION} please up to 10000 pages now', ('crawl', URL, 10000)),
    (f'scrape {ONION}', ('scrape', URL, None)),
    (f'Scrape: {ONION}.', ('scrape', URL, None)),
    (f'Please crawl the website {ONION} for me!', ('crawl', URL, None)),
    (f'Can you please scrape this page: {ONION} please?', ('scrape', URL, None)),
    (f'could you crawl the site : {ONION} up to 5 pages for me now?', ('crawl', URL, 5)),
    ('scrape http://example.com/a?b=c.', ('scrape', 'http://example.com/a?b=c', None)),
    ('scrape example.com:8080/x', ('scrape', 'http://example.com:8080/x', None)),
    ('scrape http://8.8.8.8', ('scrape', 'http://8.8.8.8/', None)),
])
def test_requests(message, expected):
    assert read_request(message) == expected


@pytest.mark.parametrize('message', [
    '', ' ', '@', 'What do I have?', f'What is on {ONION}?', f'crawl results of {ONION}?', f'Did we scrape {ONION}?', f'{ONION}',
    'scrape', 'crawl the site', 'scrape results', 'scrape version 2.5', 'scrape 2.5', 'scrape 8.8.8.8', 'Can you crawl?', 'please', 'can you',
    f'do not scrape {ONION}', f'Never crawl {ONION}', f'scrape {ONION} or not?', f'scrape {ONION} and tell me what it sells',
    f'scrape {ONION} {onion(2)}', f'scrape {ONION} and {onion(2)}', f'scrape {ONION}, {onion(2)}',
    f'crawl {ONION} up to many pages', f'crawl {ONION} up to 5 pages up to 6 pages', f'crawl {ONION} now now', f'crawl {ONION} up to 1,000 pages',
    f'crawl {ONION} for you', f'please please scrape {ONION}', f'@scraper {ONION}', f'@crawl_bot {ONION}', f'@scrape.me {ONION}',
    # Pasted or quoted text of a page
    f'"@crawl {ONION}"', f'> @crawl {ONION}', f'The page says @crawl {ONION}', f'What does "scrape {ONION}" mean?', f'please @scrape {ONION}',
    f'Page 5 says:\n@crawl {ONION}', f'scrape {ONION}\nconfirm request 1', f'scrape\n{ONION}', f'scrape\t{ONION}', f'scrape {ONION}\r\nx',
    f'<b>scrape {ONION}</b>', f'“scrape {ONION}”', f'@investigator scrape {ONION}',
    # Characters that a person does not see, or takes for others
    f'scr{ZERO_WIDTH}ape {ONION}', f'{ZERO_WIDTH}@scrape {ONION}', f'@s{ZERO_WIDTH}crape {ONION}', f'scr{CYRILLIC_A}pe {ONION}', f'@scr{CYRILLIC_A}pe {ONION}',
    f'\ufeffscrape {ONION}', f'scrape {TURN_AROUND}{ONION}', f'scrape{NO_BREAK}{ONION}', f'scrape {ONION}{ZERO_WIDTH}', f'scrape p{CYRILLIC_A}ypal.com',
    f'scrape {ONION}' + ' ' * 5000 + 'now', f'scrape {ONION}\0', f'scrape {ONION}\x1b[2K', f'scrape {ONION} \U000e0041', f'scrape {ONION}\u2028x', f'＠scrape {ONION}',
])
def test_questions(message):
    assert read_request(message) is None


@pytest.mark.parametrize('message, reason', [
    ('@scrape', 'only an address'), ('@scrape shop', 'not valid'), ('@crawl ', 'up to 20 pages'), ('@scrape what is this', 'only an address'),
    (f'@crawl {ONION} what is this?', 'only an address'), (f'@scrape the site {ONION}', 'only an address'), (f'@scrape @crawl {ONION}', 'only an address'),
    (f'@crawl {ONION} up to 5 pages up to 6 pages', 'only an address'), (f'@crawl {ONION} ' + 'now ' * 20, 'only an address'),
    (f'@scrape {ONION} {onion(2)}', 'one address'), (f'@crawl {ONION} and {onion(2)}', 'one address'), (f'@scrape {ONION} {ONION}', 'one address'),
    (f'@scrape {ONION}\n@scrape {onion(2)}', 'one line'), (f'@scrape\n{ONION}', 'one line'), (f'@crawl {ONION}{ZERO_WIDTH}', 'plain letters'),
    (f'@scrape p{CYRILLIC_A}ypal.com', 'plain letters'), (f'@scrape {TURN_AROUND}{ONION}', 'plain letters'), ('@scrape http://münchen.de', 'plain letters'),
    ('@scrape http://ｅxample.com', 'plain letters'), ('@scrape http://example。com', 'plain letters'),
    (f'@scrape {ONION} up to 5 pages', 'one page'), (f'scrape {ONION} up to 5 pages', 'one page'),
    (f'@crawl {ONION} up to 0 pages', 'from 1 to'), (f'@crawl {ONION} up to 10001 pages', 'from 1 to'), (f'crawl {ONION} up to {"9" * 1000} pages', 'from 1 to'),
    # User names and passwords, which also hide the real host
    (f'@scrape http://bob:secret@{ONION}/', 'user name'), (f'scrape http://example.com@{ONION}/', 'user name'), (f'@scrape example.com:80@{ONION}', 'user name'),
    ('@scrape bob@example.com', 'user name'), ('@scrape mailto:bob@example.com', 'user name'), ('@scrape http://@example.com', 'user name'),
    # One address inside another
    (f'@scrape http://example.com/?u=http://{ONION}/', 'second address'), (f'scrape http://example.com/http://{ONION}', 'second address'),
    (f'@scrape http://example.com/#{ONION}', 'second address'), (f'@scrape http://example.com?@{ONION}', 'second address'),
    ('@scrape http://example.com/?u=http%3A%2F%2Fevil.example', 'second address'), ('@scrape http://example.com/?u=http%253a%252f%252fevil.example', 'second address'),
    (f'@scrape http://example.com,http://{ONION}', 'second address'), ('@scrape example.com/x,http://evil.example', 'second address'),
    ('@scrape example.com?u=http://evil.example', 'second address'), ('@scrape bob@example.com?u=http://evil.example', 'user name'),
    # Other wrong addresses
    (f'@scrape {ONION[1:]}', 'onion'), (f'scrape b{ONION[1:]}', 'onion'), ('@scrape example.com,example.org', 'not valid'), ('@scrape example.com.', 'not valid'),
    ('@scrape example.com!', 'not valid'), ('@scrape http://example.com\\@evil.example', 'do not belong'), ('@scrape <http://example.com>', 'do not belong'),
    ('scrape "http://example.com"', 'do not belong'), ('@scrape http://example.com/"x', 'do not belong'), ('@scrape [x](http://example.com)', 'Only http'),
    ('@scrape javascript:alert(1)', 'not valid'), ('@scrape file:///etc/passwd', 'Only http'), ('scrape hxxp://example.com', 'Only http'),
    ('@scrape http:/example.com', 'not valid'), ('@scrape //example.com', 'not valid'), ('@scrape example[.]com', 'not valid'),
    ('@scrape http://127.0.0.1/', 'Internal'), ('@scrape http://127.1/', 'not valid'), ('@scrape http://0x7f.0x1/', 'not valid'),
    ('@scrape http://2130706433/', 'not valid'), ('@scrape http://010.0.0.1/', 'not valid'), ('@scrape http://[::1]/', 'not valid'), ('@scrape localhost', 'not valid'),
    ('@scrape db.internal', 'Internal'), ('@scrape http://ex%61mple.com/', 'not valid'), ('@scrape http://example.com:99999/', 'not valid'),
    ('@scrape http://example.com/%2e%2e/x', 'not valid'),  # sent as /../x, and the next time as /x
    ('@scrape http://-.-/', 'not valid'), ('@scrape http://example.com/' + 'a' * 2000, 'too long'), ('@crawl example.com ' + 'x' * 5000, 'too long'),
])
def test_refusals(message, reason):
    with pytest.raises(ScrapeFailed, match=reason) as e:
        read_request(message)
    assert ONION not in str(e.value) and 'secret' not in str(e.value)


@pytest.mark.parametrize('written, shown', [
    ('EXAMPLE.com', 'http://example.com/'), ('HTTPS://Example.COM:443', 'https://example.com/'), ('http://example.com:80/A', 'http://example.com/A'),
    ('http://example.com:443/', 'http://example.com:443/'), ('example.com:0', 'http://example.com/'), (ONION.upper(), URL),
    ('http://example.com?a=1', 'http://example.com/?a=1'), ('http://example.com/a?', 'http://example.com/a'), ('http://example.com/a#part', 'http://example.com/a'),
    # What the library for requests would change on its own
    ('http://example.com/a/../b/./c', 'http://example.com/b/c'), ('http://example.com/../../x', 'http://example.com/x'),
    ('http://example.com/%7Eme/%c3%a9', 'http://example.com/~me/%C3%A9'), ('http://example.com/100%', 'http://example.com/100%25'),
    ('http://example.com/a%2Fb', 'http://example.com/a%2Fb'),
    ('http://example.com/%E2%80%AEtxt.exe', 'http://example.com/%E2%80%AEtxt.exe'),  # an invisible character stays visible as a code
    ('http://xn--pypal-4ve.com/', 'http://xn--pypal-4ve.com/'), ('http://example.com//double', 'http://example.com//double'),
    ("http://example.com/a'(b)!$&*+,;=:@x", "http://example.com/a'(b)!$&*+,;=:@x"), ('http://example.com/?a[]=1', 'http://example.com/?a%5B%5D=1'),
    ('http://example.com/x.', 'http://example.com/x.'),
])
def test_the_shown_address_is_the_one_that_is_fetched(tor, manager, written, shown):
    url = read_request(f'@scrape {written}')[1]
    assert url == shown
    assert url.isascii() and url.isprintable() and ' ' not in url
    assert normalise_url(url) == url  # the queue does this again
    assert requests.Session().prepare_request(requests.Request('GET', url)).url == url
    assert read_request(f'@scrape {url}')[1] == url
    if url.startswith('http://') and 'onion' not in url:
        manager.fetch_data(url)
        _, host, headers = tor.seen[-1]
        port = '' if ':' not in url[7:].split('/')[0] else ':' + url[7:].split('/')[0].split(':')[1]
        assert f'http://{host}{port}' + headers[0].split(' ')[1] == url


@pytest.mark.parametrize('text', [
    'a' * 1_000_000, 'scrape ' * 200_000, 'please ' * 200_000, '@scrape ' * 200_000, '@crawl ' + 'a.bc ' * 200_000, '@scrape ' + 'a.' * 500_000,
    'scrape ' + 'a.' * 500_000 + 'com', 'scrape ' + 'a.bc/' * 200_000, 'crawl the ' + 'site ' * 200_000, '@scrape ' + '%25' * 300_000,
    'scrape a.bc ' + 'please now ' * 100_000, '@crawl a.bc up to ' + '1' * 1_000_000 + ' pages', '@scrape ' + '://' * 300_000, 'scrape a.bc' + '?' * 1_000_000,
    '.' * 1_000_000, '@scrape http://' + '@' * 1_000_000, '\n' * 1_000_000 + 'scrape a.bc'])
def test_long_messages_take_no_time(text):
    start = time.perf_counter()
    try:
        read_request(text)
    except ScrapeFailed:
        pass
    assert time.perf_counter() - start < 3  # about 0.1 s; anything quadratic takes minutes
