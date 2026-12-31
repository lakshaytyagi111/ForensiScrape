"""Embedded files never reach the database. All "files" here are made-up letters."""
import hashlib
import json
import re

import pytest

from app.errors import ScrapeFailed
from app.utils.analyser_model import Analyser
from app.utils.embedded import has_embedded, remove_embedded
from tests.agent_helpers import longest_pause, save
from tests.test_analyser import page

FILE = 'TUFERS1VUC1CWVRFUy1OT1QtQU4tSU1BR0UtMDEyMzQ1Njc4OS1hYmNkZWZnaGlqa2xtbm9w'
URL = f'data:image/png;base64,{FILE}'
MARK = re.compile(r'data:removed;sha256=[0-9a-f]{64};bytes=\d+')

SPELLINGS = {
    'plain': f'<img src="{URL}">',
    'letter case': f'<img src="DaTa:IMAGE/PNG;BASE64,{FILE}">',
    'decimal entities': f'<img src="d&#97;ta&#58;image/png;base64,{FILE}">',
    'hexadecimal entities': f'<img src="&#x64;&#X61;ta&#x3A;image/png;base64,{FILE}">',
    'entities with zeros and no end': f'<img src="&#0000100ata:image/png;base64,{FILE}">',
    'named entities': f'<img src="da&Tab;ta&colon;image/png;base64&comma;{FILE}">',
    'line breaks and tabs in the name': f'<img src="d\na\t\r\nt&#10;a:image/png;base64,{FILE}">',
    'control characters': f'<img src="\x01 da\x0bta\x7f:image/png;base64,{FILE}">',
    'blanks': f'<img src="  d a t a : image/png ; base64,{FILE}">',
    'line breaks in the file': f'<img src="data:image/png;base64,\n{FILE[:9]}\n{FILE[9:]}\n">',
    'no quotes': f'<img src={URL} alt=x>',
    'apostrophes': f"<img src='{URL}'>",
    'quotes inside': f"<img src='data:image/png;a=\"b c\";base64,{FILE}'>",
    'quote never closed': f'<img src="{URL}',
    'no value sign': f'<img src {URL}>',
    'two value signs': f'<img src=="{URL}">',
    'no type': f'<img src="data:;base64,{FILE}">',
    'invented type, percent signs': f'<img src="data:x,%89PNG%0D{FILE}">',
    'long type': f'<img src="data:image/png;{"x" * 5000};base64,{FILE}">',
    'srcset': f'<img srcset="/a.png 1x, {URL} 2x, /b.png 3x">',
    'srcset starting with it': f'<img srcset="{URL} 2x, /b.png 3x">',
    'style attribute': f'<p style="background:url({URL})">',
    'style attribute with entities': f'<p style="background:url(&quot;{URL}&quot;)">',
    'style element': f"<style>p{{background:URL( '{URL}' )}} @import \"{URL}\";</style>",
    'CSS escapes': f'<style>p{{background:url("\\64 a\\000074\\61:image/png;base64\\2c {FILE}")}}</style>',
    'SVG': f'<svg><image xlink:href="{URL}"/><image href=\'{URL}\'/></svg>',
    'refresh': f'<meta http-equiv="refresh" content="0; url=data:image/png;base64,{FILE[:9]}\n{FILE[9:]}">',
    'refresh with quotes': f'<meta http-equiv="refresh" content="0;URL=\'{URL}\'">',
    'refresh without a name': f'<meta http-equiv="refresh" content="0;{URL}">',
    'nested document': f'<iframe srcdoc="<img src=&quot;{URL}&quot;>">',
    'nested document, entities twice': f'<iframe srcdoc="&lt;img src=&quot;&amp;#100;ata:image/png;base64,{FILE}&quot;&gt;">',
    'nested three times': f'<iframe srcdoc="<iframe srcdoc=&quot;<img src=&amp;quot;&amp;amp;#100;ata:image/png;base64,{FILE}&amp;quot;>&quot;>">',
    'a document as the address': f'<iframe src="data:text/html,<img src=\'{URL}\'> {FILE}">',
    'other elements': f'<object data="{URL}"></object><embed src="{URL}"><video poster="{URL}"></video><input type=image src="{URL}">',
    'script': f'<script>var a="{URL}", b=\'<img src="{URL}">\', c={{"h":"<img src=\\"{URL}\\">"}}</script>',
    'script escapes': f'<script>a="\\x64\\u0061ta:image/png;base64,{FILE}"</script>',
    'comment': f'<!-- <img src="{URL}"> -->',
    'text': f'<p>d&#97;ta:image/png;base64,{FILE}</p><textarea>{URL}</textarea>',
    'text on several lines': f'<pre>data:image/png;base64,\n{FILE}\n{FILE}</pre>',
}


@pytest.mark.parametrize('name', SPELLINGS)
def test_no_spelling_of_an_embedded_file_is_kept(name):
    html = f'<title>Shop</title><p>before</p>{SPELLINGS[name]}<!-- after -->'
    result = page(html)
    left = result.html + json.dumps([result.urls, result.images, result.summary(), result.fingerprints, result.capture['response_headers']])
    assert FILE not in left and FILE[9:] not in left
    assert MARK.search(result.html) and result.capture['removed_data'] == len(MARK.findall(result.html))
    assert result.html.startswith('<title>Shop</title><p>before</p>')
    assert remove_embedded(result.html) == (result.html, 0)  # a second pass finds nothing
    # Honest about it
    assert result.capture['is_exact'] is False
    assert result.capture['body_sha256'] == hashlib.sha256(html.encode()).hexdigest()
    assert result.capture['saved_sha256'] == hashlib.sha256(result.html.encode()).hexdigest()


def test_the_rest_of_the_page_stays():
    before = (f'<a href="/x?a=1&amp;b=2">one &amp; two</a><img alt=\'a "b"\' src="{URL}" width=5>'
              f'<img srcset="/a.png 1x, {URL} 2x, /b.png 3x"><i style="color:red;background:url({URL});top:0">')
    digest = hashlib.sha256(URL.encode()).hexdigest()
    assert remove_embedded(before) == (before.replace(URL, f'data:removed;sha256={digest};bytes={len(URL)}'), 3)
    nested = remove_embedded(f'<iframe srcdoc="<b title=&quot;x &amp;amp; y&quot;>hi</b><img src={URL}>">')[0]
    from bs4 import BeautifulSoup
    inner = BeautifulSoup(BeautifulSoup(nested, 'html.parser').iframe['srcdoc'], 'html.parser')
    assert inner.b['title'] == 'x & y' and inner.b.text == 'hi' and MARK.fullmatch(inner.img['src'])


@pytest.mark.parametrize('html', [
    '<p>The data: a, b and c. Data: 12/31/2026, 10:00. data:, metadata: x/y, z</p>', '<link rel=icon href="data:,">', '<img src="data:">',
    '<script>$.ajax({type:"POST",data:e,url:"/x",success:f});a={data:b/c,d:1}</script>', '<div data-bind="data: items, as: x">',
    '<p>data:image/png</p>', '<script>{"data": "a, b"}</script>', '&#' + '9' * 50 + ';', ''])
def test_pages_without_embedded_files_are_kept_byte_for_byte(html):
    result = page(html)
    assert result.html == html and result.capture['is_exact'] and result.capture['removed_data'] == 0
    assert result.capture['saved_sha256'] == hashlib.sha256(html.encode()).hexdigest()


def test_a_page_cannot_pretend_that_something_was_removed():
    fake = f'data:removed;sha256={"0" * 64};bytes=1'
    result = page(f'<img src="{fake}">')
    assert result.capture['removed_data'] == 0 and result.capture['is_exact']
    assert FILE not in page(f'<img src="{fake};base64,{FILE}"><img src="data:removed;base64,{FILE}">').html


def test_values_and_headers_do_not_carry_files():
    result = page(f'<title>{URL}</title><meta name=description content="{URL}"><meta name=generator content="{URL}">'
                  f'<link rel=icon href="d\nata:image/png;base64,{FILE}"><a href="d\tata:image/png;base64,{FILE}">x {URL}</a>'
                  f'<a href="/ok">{URL}</a><img src="\x01data:image/png;base64,{FILE}"><img src="d a ta:image/png;base64,{FILE}">'
                  f'<img src="/i.png" alt="{URL}"><a href="http://b.test/?{URL}">y</a>', headers={'Link': f'<{URL}>; rel=icon', 'Server': URL})
    kept = json.dumps([result.urls, result.images, result.summary(), result.fingerprints, result.capture['response_headers']])
    assert FILE not in kept
    assert [u['url'] for u in result.urls] == ['http://site.test/ok'] and [i['url'] for i in result.images] == ['http://site.test/i.png']


def test_fingerprints_and_values_describe_what_was_received(monkeypatch):
    """The same with and without the removal, so fingerprint.VERSION stays valid"""
    wallet = '1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa'
    html = ('<title>Shop</title>' + ''.join(f'<div class="c{i}"><p>word{chr(97 + i)} text about bread number {chr(97 + i)}</p></div>' for i in range(20))
            + f'<form action="/login"><input name=user><input name=pass></form><script src="/s.js"></script><link rel=icon href="data:image/png;base64,{FILE * 9}">'
            f'<img src="{URL}"><iframe src="data:text/html,mail me@inside.test {wallet}"></iframe><p>{wallet} a@b.com t.me/some_name</p><a href="/x">x</a>')
    after = page(html)
    monkeypatch.setattr(Analyser, '_take_out_files', lambda self: None)
    before = page(html)
    names = ('dom_signature', 'text_signature', 'plain_signature', 'fingerprints', 'urls', 'images', 'crypto_addresses', 'regular_mails', 'maybe_mails', 'title')
    assert {n: getattr(after, n) for n in names} == {n: getattr(before, n) for n in names}
    assert after.capture['content_sha256'] == before.capture['content_sha256'] and after.capture['body_sha256'] == before.capture['body_sha256']
    assert before.dom_signature and before.text_signature and ('email', 'me@inside.test') in after.fingerprints and after.html != before.html


def test_a_tiny_icon_is_not_stored_as_a_path():
    result = page('<link rel=icon href="data:image/gif;base64,QUJDRA=="><script src="/a.js"></script>')
    assert [v for k, v in result.fingerprints if k == 'asset'] == ['/a.js']


def test_other_requests_are_served_while_files_are_removed():
    from app.agents.pages import in_thread
    size = 10_000_000
    for part in (f'<img src="{URL}">', '<img src="data:', "d\t", '&#100;&#9;', '<a b="&lt;a b=&quot;data:a/b,c', 'url(data:x/y,', '<a ' + 'x=data:a, '):
        html = (part * (size // len(part) + 1))[:size]
        assert longest_pause(lambda: in_thread(remove_embedded, html)) < 3


@pytest.mark.parametrize('name', SPELLINGS)
def test_nothing_reaches_the_database(db, name):
    save('http://a.test/', f'<title>{URL}</title>{SPELLINGS[name]}<a href="d\nata:image/png;base64,{FILE}">{URL}</a><img alt="{URL}" src=/i>',
         headers={'X-Icon': URL})
    from app.models.site_model import SiteModel
    db.execute('SHOW TABLES')
    for table in [next(iter(row.values())) for row in db.fetchall()]:
        db.execute(f'SELECT * FROM `{table}`')
        for row in db.fetchall():
            assert FILE[9:] not in str(row), table
            if row.get('soup_data'):
                assert FILE[9:] not in SiteModel.decompress_html(row['soup_data'])


def test_robots_txt_does_not_carry_files(db, tor):
    from app.models.crawl_model import CrawlModel
    from app.services.crawler import crawler
    tor.pages['a.test/robots.txt'] = f'# {URL}\nUser-agent: *\nDisallow: /secret'.encode()
    CrawlModel.add_site(1, 'http://a.test/', 'a.test', {})
    db.execute('UPDATE crawler_settings SET enabled = 1')
    assert crawler.step()
    db.execute('SELECT robots_txt FROM crawl_sites')
    text = db.fetchone()['robots_txt']
    assert FILE not in text and 'Disallow: /secret' in text


def test_too_large_to_save_leaves_no_hash_of_a_copy(db, monkeypatch):
    from app.models import site_model
    from app.models.fingerprint_model import FingerprintModel
    monkeypatch.setitem(site_model._column_limits, ('scraping_sessions', 'soup_data'), (10, 10))
    capture = FingerprintModel.get_capture(save('http://a.test/', '<p>x</p>'))
    monkeypatch.undo()
    site_model._column_limits.clear()
    assert capture['saved_sha256'] is None and not capture['is_exact']


def test_an_entity_longer_than_python_can_read():
    entity = f'&#{"0" * 5000}100;'
    for html in (f'<img src="{entity}ata:image/png;base64,{FILE}">', f'<iframe srcdoc="<img src=&quot;&amp;{entity[1:]}ata:image/png;base64,{FILE}&quot;>">'):
        assert FILE not in remove_embedded(html)[0]
    with pytest.raises(ScrapeFailed):  # such a page is not saved at all
        page(f'<img src="{entity}ata:image/png;base64,{FILE}">')


def test_a_page_of_tiny_files_does_not_grow_without_end():
    html = ''.join(f'<img src=data:a/b,{i}>' for i in range(250_000))
    result, removed = remove_embedded(html)
    assert removed == 250_000 and len(result) < 2.5 * len(html) and remove_embedded(result) == (result, 0)


def test_has_embedded():
    assert not has_embedded('http://a.test/wiki/Metadata:Foo/x,y')
    assert has_embedded(f'http://a.test/?x={URL}') and not has_embedded('http://a.test/data:1,2') and not has_embedded('')


@pytest.mark.parametrize('before', ['data:<p>', 'data:"', 'data:)'])
def test_text_before_a_file_is_kept(before):
    text, removed = remove_embedded(before + 'data:image/png;base64,QUJD')
    assert text.startswith(before + 'data:removed;') and removed == 1


def test_searching_in_parts_and_shortcuts_find_the_same(monkeypatch):
    """Long texts are searched in parts, so that other requests are served. An address across a border must not be missed"""
    import random
    from app.utils import embedded
    pieces = [*SPELLINGS.values(), 'd', 'a', 't', 'data:', '&#100;', '&#9;', '\t', ' ', '&amp;', '"', "'", '(', ')', ',', '/', 'image/png', 'base64', '%89', '\\', '<i a=', '>',
              'word', '&#', '0', '64;', FILE, 'url(', '=', ';', 'x' * 40, 'data:x/y,z', 'data:a,b', '<a href="/x?a=1&amp;b=2">']
    rng = random.Random(5)
    for size in (1, 7, 64):
        for _ in range(400):
            text = ''.join(rng.choice(pieces) for _ in range(rng.randrange(1, 14)))
            monkeypatch.setattr(embedded, 'PART', 10 ** 9)
            whole = remove_embedded(text), has_embedded(text)
            monkeypatch.setattr(embedded, 'PART', size)
            monkeypatch.setattr(embedded, 'MANY_MISSES', rng.choice((-1, 0, 1000)))
            assert (remove_embedded(text), has_embedded(text)) == whole, (size, text)
