import time

import pytest

from app.utils.crawl_rules import KnownPages, Robots, has_stop_term, onion_site, page_to_crawl
from app.utils.url_utils import same_address_key

ONION = '2gzyxa5ihm7nsggfxnu52rck2vv4rvmdlkiu3zzui5du4xyclen53wid.onion'


@pytest.mark.parametrize('url, result', [
    ('http://a.test/list?b=2&a=1#x', 'http://a.test/list?a=1&b=2'),
    ('http://a.test/x?PHPSESSID=1&utm_source=2&id=3', 'http://a.test/x?id=3'),
    ('http://a.test', 'http://a.test/'),
    ('http://a.test/user/bob', 'http://a.test/user/bob'),
    ('http://a.test/viewtopic.php?t=5&f=1', 'http://a.test/viewtopic.php?f=1'),
    ('http://a.test/blog/login-security-explained', None),
    ('http://a.test/logout', None), ('http://a.test/index.php?action=delete&id=1', None),
    ('http://a.test/ucp.php?mode=login', None), ('http://a.test/cart/add', None),
    ('http://a.test/photo.JPG', None), ('http://a.test/dump.sql', None),
    ('http://a.test/a/b/a/b/a/b', None), ('http://a.test/' + 'x/' * 9, None), ('http://a.test/?' + 'x' * 500, None),
    ('http://a.test/?a=1&b=1&c=1&d=1&e=1', None), ('mailto:a@b.c', None), ('http://10.0.0.1/', None),
])
def test_page_to_crawl(url, result):
    assert page_to_crawl(url) == result


def test_onion_site_ignores_invented_subdomains():
    assert onion_site(f'http://a.b.{ONION}/x?y') == (ONION, f'http://{ONION}/')
    assert onion_site('http://[::ffff:8.8.8.8]/') is None and page_to_crawl('http://[::ffff:8.8.8.8]/') is None
    assert onion_site('http://a.test/') is None and onion_site('http://' + 'a' * 56 + '.onion/') is None


def test_robots():
    robots = Robots('''# x
User-agent: Googlebot
Disallow: /
User-agent: Other
User-agent: *
Crawl-delay: 20
Disallow: /private
Allow: /private/open
Disallow: /*.php$
Disallow: /*?sort=
Disallow:

User-agent: Bing
Disallow: /bing''')
    assert robots.delay == 20
    allowed = {u: robots.allows('http://a.test' + u) for u in
               ('/', '/private/x', '/private/open/x', '/a.php', '/a.php?x=1', '/l?sort=1', '/bing')}
    assert allowed == {'/': True, '/private/x': False, '/private/open/x': True, '/a.php': False, '/a.php?x=1': True,
                       '/l?sort=1': False, '/bing': True}
    assert Robots('').allows('http://a.test/') and Robots(None).delay == 0


def test_hostile_robots_is_fast():
    robots = Robots('User-agent: *\n' + ('Disallow: /' + '*a' * 240 + '$\n') * 5000 + 'Crawl-delay: 9999999999')
    start = time.monotonic()
    robots.allows('http://a.test/' + 'a' * 480 + 'b')
    assert time.monotonic() - start < 2 and robots.delay == 0


@pytest.mark.parametrize('rules', ['Disallow: /' + '*a' * 240 + '$\n', 'Disallow: /x\n'])
def test_robots_with_too_many_rules_refuse_everything(rules):
    """Leaving some rules out would open pages that the site forbids"""
    many = Robots('User-agent: *\n' + rules * 3000)
    assert many.too_complex and not many.allows('http://a.test/ok')
    few = Robots('User-agent: *\n' + rules * 5 + 'User-agent: other\n' + rules * 3000)
    assert not few.too_complex and few.allows('http://a.test/ok')


@pytest.mark.parametrize('pattern, path, matches', [
    ('/a*$', '/a/b', True), ('/a*b$', '/axbx', False), ('/a**b', '/axxb', True), ('/ab*b$', '/ab', False), ('/a$', '/a', True), ('/a$', '/ab', False),
    ('*', '/x', True), ('$', '/', False), ('*$', '/x', True), ('/*a*b', '/xbxa', False)])
def test_robots_wildcards(pattern, path, matches):
    assert Robots(f'User-agent: *\nDisallow: {pattern}').allows('http://a.test' + path) is not matches


def test_stop_terms():
    terms = 'bad thing\npedo'
    assert has_stop_term(terms, None, 'A Bad-Thing here') == 'bad thing' and has_stop_term(terms, 'PEDOS') == 'pedo'
    assert has_stop_term(terms, 'torpedo', 'encyclopedo', '') is None and has_stop_term('\n \n', 'x') is None


def test_known_pages():
    known = KnownPages(['http://a.test/', 'http://a.test/en/email', 'http://a.test/es/vpn', 'http://a.test/pt-br/vpn'])
    assert known.find('https://a.test/en/email/') == 'http://a.test/en/email'
    assert known.find('http://a.test/ru/email') == 'http://a.test/en/email' and known.find('http://a.test/ru') == 'http://a.test/'
    assert known.find('http://a.test/email?lang=fr') == 'http://a.test/en/email'
    assert known.find('http://a.test/ru/about') is None and known.find('http://a.test/vpn/x') is None
    # Two-letter sections of a site in one language are not languages
    sections = KnownPages(['http://a.test/security', 'http://a.test/it/x'])
    assert sections.find('http://a.test/it/security') is None
    everything = KnownPages(['http://a.test/en/x', 'http://a.test/es/x', 'http://a.test/fr/x'], all_languages=True)
    assert everything.find('http://a.test/ru/x') is None


def test_same_address_key():
    same = ('http://A.test/x', 'https://a.test/x/', 'http://a.test/x#part', 'http://a.test/x/index.html')
    assert len({same_address_key(u) for u in same}) == 1
    different = ('http://a.test/x', 'http://a.test/X', 'http://a.test/x?id=1', 'http://a.test/x?id=2', 'http://b.test/x')
    assert len({same_address_key(u) for u in different}) == 5
