"""A picture or another file that is sent as a web page is refused. All "files" here are a signature and made-up bytes."""
import logging

import pytest

from app.errors import ScrapeFailed, TorUnavailable
from app.utils.file_types import FileRefused, wide_charset
from tests.test_embedded import FILE, URL
from tests.test_jobs import count, run_next, status, submit, worker  # noqa: F401

REST = b'made-up bytes, not a file ' * 4
BINARY = b'\x01\x02\x03' + REST
FILES = {
    'PNG': b'\x89PNG\r\n\x1a\n' + REST, 'JPEG': b'\xff\xd8\xff\xe0' + REST, 'GIF87': b'GIF87a' + BINARY, 'GIF89': b'GIF89a' + BINARY,
    'BMP': b'BM' + BINARY, 'WebP': b'RIFF\x10\x20\x30\x40WEBPVP8 ' + REST, 'TIFF': b'II*\0' + REST, 'TIFF, Motorola': b'MM\0*' + REST,
    'icon': b'\0\0\1\0' + REST, 'AVIF': b'\0\0\0\x20ftypavif' + REST, 'JPEG XL': b'\xff\x0a' + BINARY, 'JPEG 2000': b'\0\0\0\x0cjP  ' + REST,
    'MP4': b'\0\0\0\x18ftypisom' + REST, 'WebM': b'\x1aE\xdf\xa3' + REST, 'AVI': b'RIFF\x10\x20\x30\x40AVI ' + REST, 'Flash video': b'FLV\x01' + REST,
    'MPEG': b'\0\0\1\xba' + REST, 'WAV': b'RIFF\x10\x20\x30\x40WAVE' + REST, 'MP3 with a title': b'ID3\x04' + BINARY, 'MP3': b'\xff\xfb\x90\x64' + BINARY,
    'Ogg': b'OggS\0' + REST, 'FLAC': b'fLaC\0' + REST, 'PDF': b'%PDF-1.7\n' + REST, 'PostScript': b'%!PS-Adobe-3.0\n' + REST, 'RTF': b'{\\rtf1\\ansi ' + REST,
    'ZIP': b'PK\x03\x04' + REST, 'empty ZIP': b'PK\x05\x06' + REST, 'RAR': b'Rar!\x1a\x07' + REST, '7z': b"7z\xbc\xaf'\x1c" + REST, 'gzip': b'\x1f\x8b\x08' + REST,
    'bzip2': b'BZh91AY&SY' + REST, 'xz': b'\xfd7zXZ' + REST, 'Zstandard': b'\x28\xb5\x2f\xfd' + REST, 'Office': b'\xd0\xcf\x11\xe0' + REST,
    'Windows program': b'MZ\x90\0' + REST, 'Linux program': b'\x7fELF' + REST, 'Mac program': b'\xcf\xfa\xed\xfe' + REST, 'Java class': b'\xca\xfe\xba\xbe' + REST,
    'font': b'wOF2\0' + REST, 'unknown file with NUL bytes': REST + b'\0' + REST, 'unknown file, NUL far behind': b'<p>x</p>' * 30_000 + b'\0' + REST,
}


def answer(body, content_type='text/html', extra=''):
    line = f'Content-Type: {content_type}\r\n' if content_type else ''
    return f'HTTP/1.1 200 OK\r\n{line}{extra}Connection: close\r\n\r\n'.encode() + body


@pytest.mark.parametrize('content_type', ['text/html', None, 'text/plain; charset=utf-16', 'text/html; charset=windows-1251'])
@pytest.mark.parametrize('name', FILES)
def test_files_are_refused(manager, tor, name, content_type):
    tor.pages['a.test'] = answer(FILES[name], content_type)
    with pytest.raises(FileRefused, match='^This URL is a file, not a web page$') as error:
        manager.fetch_data('http://a.test/')
    assert not error.value.retry and not isinstance(error.value, TorUnavailable)
    assert manager.connection_established and manager.down_since is None  # it says nothing about Tor


@pytest.mark.parametrize('before', [b' \r\n\t', b'\xef\xbb\xbf', b'\xef\xbb\xbf\n ', b'\xff\xfe', b'\xfe\xff'])
@pytest.mark.parametrize('name', ['PNG', 'JPEG', 'GIF89', 'WebP', 'PDF', 'ZIP'])
def test_files_behind_blanks_or_a_byte_order_mark(manager, tor, name, before):
    tor.pages['a.test'] = answer(before + FILES[name])
    with pytest.raises(FileRefused):
        manager.fetch_data('http://a.test/')


def test_a_file_is_not_downloaded_to_its_end(manager, tor):
    import time
    sent = []

    def picture():
        sent.append(1)
        return answer(FILES['PNG'] * 20, extra='Content-Length: 999999\r\n')  # the rest never comes
    tor.pages['a.test'] = picture
    start = time.monotonic()
    with pytest.raises(FileRefused):
        manager.fetch_data('http://a.test/')
    assert sent == [1] and time.monotonic() - start < 2


RUSSIAN = '<!doctype html><title>Форум</title><p>яШя Привет, это обычная страница форума</p>'
PAGES = {
    'empty': (b'', 'text/html'), 'plain text': (b'hello', 'text/plain'), 'no type': (b'<title>x</title>', None), 'one letter': (b'M', 'text/html'),
    'windows-1251': (RUSSIAN.encode('cp1251'), 'text/html; charset=windows-1251'), 'windows-1251, undeclared': (RUSSIAN.encode('cp1251'), 'text/html'),
    'windows-1251 text of letters like a JPEG': ('яШ и другие'.encode('cp1251'), 'text/plain'), 'windows-1251, first letter': ('я\nмы'.encode('cp1251'), 'text/plain'),
    'windows-1251, like MP3': ('яы и другие слова'.encode('cp1251'), 'text/plain'), 'UTF-8': (RUSSIAN.encode(), 'text/html'), 'UTF-8 with a mark': (b'\xef\xbb\xbf' + RUSSIAN.encode(), 'text/html'),
    'Shift JIS': ('<title>日本語</title>'.encode('shift_jis'), 'text/html; charset=shift_jis'), 'ISO-2022-JP': ('<title>日本語</title>'.encode('iso2022_jp'), 'text/html; charset=iso-2022-jp'),
    'XHTML': (b'<?xml version="1.0"?><!DOCTYPE html><html xmlns="http://www.w3.org/1999/xhtml"><title>x</title></html>', 'application/xhtml+xml'),
    'JSON': (b'{"a": 1}', 'application/json'), 'SVG': (b'<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0"/></svg>', 'text/html'),
    'text about GIF': (b'GIF89a is an old picture format', 'text/plain'), 'GIF': (b'GIF pictures for everybody', 'text/html'), 'PK': (b'PK is short for primary key', 'text/html'),
    'BM': (b'BMW cars', 'text/html'), 'MZ': (b'MZ motorcycles', 'text/html'), 'ID3': (b'ID3 tags explained', 'text/plain'), 'RIFF': (b'RIFF is a container used for WAVE', 'text/plain'),
    'Rar': (b'Rar! What a lion says', 'text/plain'), 'PDF': (b'%PDF readers compared', 'text/plain'), 'OggS': (b'OggS files', 'text/plain'), 'BZh': (b'BZhukov wrote this', 'text/plain'),
    'control characters': (b'<p>a\x0bb\x1fc</p>', 'text/html'),
    **{f'{charset} {how}': (RUSSIAN.encode(charset), f'text/html{declared}') for charset in ('utf-16', 'utf-16-le', 'utf-16-be', 'utf-32', 'utf-32-le')
       for how, declared in (('declared', f'; charset={charset.removesuffix("-le").removesuffix("-be")}'), ('undeclared', ''))},
    'UTF-16, declared in full': (RUSSIAN.encode('utf-16-be'), 'text/html; charset="UTF-16BE"'), 'UTF-16 with half a letter at the end': (RUSSIAN.encode('utf-16') + b'\n', 'text/html'),
    'UTF-16 with a rare letter': ((RUSSIAN + '😀').encode('utf-16-le'), 'text/html'), 'UTF-16 text': ('Just words.\r\nMore words.'.encode('utf-16'), 'text/plain'),
    'long UTF-16': (('<p>Привет 😀</p>' * 20_000).encode('utf-16-le'), 'text/html'),
}


@pytest.mark.parametrize('name', PAGES)
def test_real_pages_are_not_refused(manager, tor, name):
    body, content_type = PAGES[name]
    tor.pages['a.test'] = answer(body, content_type)
    assert manager.fetch_data('http://a.test/').content == body


@pytest.mark.parametrize('name', [n for n in PAGES if n.lower().startswith(('utf-16', 'utf-32')) and n != 'UTF-16 text'])
def test_utf16_pages_are_read_as_such(name):
    from tests.test_analyser import page
    body, content_type = PAGES[name]
    result = page(body, content_type)
    assert result.title == 'Форум' and '\0' not in result.html
    assert result.capture['is_exact'] is (len(body) % 2 == 0)


@pytest.mark.parametrize('charset', ['utf-16', 'utf-16-le', 'utf-16-be', 'utf-32', 'utf-32-le', 'utf-32-be'])
@pytest.mark.parametrize('declared', ['', '; charset=utf-16', '; charset=utf-8'])
def test_embedded_files_in_utf16_pages_are_removed(charset, declared):
    from tests.test_analyser import page
    result = page(f'<title>Shop</title><img src="{URL}"><p>text</p>'.encode(charset), f'text/html{declared}')
    assert FILE not in result.html.replace('\0', '') and result.capture['removed_data'] == 1 and result.title == 'Shop'


def test_a_label_does_not_turn_an_ascii_page_into_utf16():
    from tests.test_analyser import page
    assert wide_charset(b'<title>Shop</title>') is None
    assert page('<title>Shop</title>', 'text/html; charset=utf-16').title == 'Shop'


def test_a_scrape_of_a_file_saves_nothing(client, worker, db, tor, caplog):
    caplog.set_level(logging.DEBUG)
    me = client()
    tor.pages['a.test'] = answer(FILES['PNG'])
    job = submit(me, 'http://a.test/')
    run_next(worker, db)
    shown = status(me, job)
    assert shown['status'] == 'failed' and shown['message'] == 'This URL is a file, not a web page' and shown['attempts'] == 1
    assert count(db, 'scraping_sessions') == 0 and count(db, 'page_captures') == 0
    assert 'made-up' not in caplog.text and 'PNG' not in caplog.text


@pytest.fixture
def site(db):
    from app.models.crawl_model import CrawlModel
    from app.services.crawler import Crawler
    CrawlModel.add_site(1, 'http://a.test/', 'a.test', {})
    db.execute('UPDATE crawler_settings SET enabled = 1')
    crawler = Crawler()

    def step():
        db.execute('UPDATE crawl_sites SET next_request_at = NOW()')
        assert crawler.step()
        db.execute('SELECT * FROM crawl_sites')
        return db.fetchone()
    step.crawler = crawler
    return step


def test_the_crawler_skips_a_file_and_goes_on(site, db, tor):
    tor.pages.update({'a.test/robots.txt': answer(b'', 'text/plain'), 'a.test/': answer(b'<a href="/pic">x</a><a href="/page">y</a>'),
                      'a.test/pic': answer(FILES['JPEG']), 'a.test/page': answer(b'<p>page</p>')})
    for _ in range(4):
        row = site()
    db.execute('SELECT url, status, last_error FROM crawl_pages ORDER BY id')
    pages = {r['url'].rsplit('/', 1)[1]: (r['status'], r['last_error']) for r in db.fetchall()}
    assert pages == {'': ('done', None), 'pic': ('failed', 'This URL is a file, not a web page'), 'page': ('done', None)}
    assert row['failures'] == 0 and row['status'] == 'approved' and count(db, 'scraping_sessions') == 2


def test_a_robots_txt_that_is_a_file_is_not_a_permission(site, db, tor):
    tor.pages['a.test/robots.txt'] = answer(b'User-agent: *\nDisallow: /\n\0', 'text/plain')
    tor.seen.clear()
    row = site()
    assert row['robots_fetched_at'] is None and row['robots_txt'] is None and row['failures'] == 1 and 'robots.txt' in row['last_error']
    assert [headers[0].split(' ')[1] for _, host, headers in tor.seen if host == 'a.test'] == ['/robots.txt']


def test_a_robots_txt_in_utf16_is_followed(site, db, tor):
    tor.pages['a.test/robots.txt'] = answer('User-agent: *\r\nDisallow: /secret\r\n'.encode('utf-16'), 'text/plain')
    assert 'Disallow: /secret' in site()['robots_txt']
