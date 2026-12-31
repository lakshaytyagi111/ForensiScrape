import socket
import time

import pytest

from app.config import Config
from app.errors import ScrapeFailed, TorUnavailable
from app.utils.url_utils import normalise_url

ONION = '2gzyxa5ihm7nsggfxnu52rck2vv4rvmdlkiu3zzui5du4xyclen53wid.onion'


def test_circuit_and_cookies_rotate(manager, tor):
    for _ in range(25):
        assert manager.fetch_data('http://a.test/').status_code == 200
    logins = [login for login, _, _ in tor.seen]
    assert [logins.count(x) for x in dict.fromkeys(logins)] == [10, 10, 5]
    has_cookie = [any(h.startswith('Cookie') for h in headers) for _, _, headers in tor.seen]
    assert has_cookie[1] and not has_cookie[10] and not has_cookie[20]


def test_nothing_is_sent_until_tor_is_verified(manager, tor, monkeypatch):
    manager.connection_established = False
    monkeypatch.setattr(manager, 'setup_connection', lambda: False)
    with pytest.raises(TorUnavailable):
        manager.fetch_data('http://a.test/')
    assert not tor.seen


def test_check_service_down_falls_back_to_onion(manager, tor):
    # The fake proxy does not speak TLS, so the https check service always fails here
    assert manager.setup_connection()
    assert tor.seen[-1][1] == ONION


@pytest.fixture
def close_proxy(monkeypatch):
    def close():
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            monkeypatch.setattr(Config, 'TOR_SOCKS_PORT', s.getsockname()[1])
    return close


def test_dead_proxy_is_reported_as_tor_unavailable(manager, close_proxy):
    close_proxy()
    manager.new_circuit()
    with pytest.raises(TorUnavailable):
        manager.fetch_data('http://a.test/')
    assert not manager.connection_established


def test_the_start_of_an_outage_is_remembered_by_all_managers(manager, tor, monkeypatch, close_proxy):
    from app.utils.tor_manager import TorConnectionManager
    other, port = TorConnectionManager(), Config.TOR_SOCKS_PORT
    close_proxy()
    manager.new_circuit()
    before = time.time()
    with pytest.raises(TorUnavailable):
        manager.fetch_data('http://a.test/')
    start = other.down_since
    assert before <= start <= time.time()
    assert not other.setup_connection() and manager.down_since == start  # the first failure counts
    monkeypatch.setattr(Config, 'TOR_SOCKS_PORT', port)
    manager.new_circuit()
    assert manager.setup_connection() and other.down_since is None


def test_failed_check_starts_an_outage(manager, monkeypatch):
    monkeypatch.setattr(manager, '_check_exit', lambda: False)
    monkeypatch.setattr(manager, '_check_onion', lambda: False)
    manager.connection_established = False
    with pytest.raises(TorUnavailable):
        manager.fetch_data('http://a.test/')
    assert manager.down_since


def test_an_unreachable_site_is_not_an_outage(manager, tor):
    tor.pages['a.test'] = b'HTTP/'
    with pytest.raises(ScrapeFailed, match='offline'):
        manager.fetch_data('http://a.test/')
    assert manager.down_since is None and not manager.connection_established


def test_redirects_are_followed_inside_tor(manager, tor):
    tor.pages['r.test'] = b'HTTP/1.1 302 F\r\nLocation: http://a.test/z\r\nConnection: close\r\n\r\n'
    response = manager.fetch_data('http://r.test/')
    assert response.url == 'http://a.test/z' and [r.url for r in response.history] == ['http://r.test/']


@pytest.mark.parametrize('host, page, retry, message', [
    ('loop.test', b'HTTP/1.1 302 F\r\nLocation: /\r\nConnection: close\r\n\r\n', False, 'redirects'),
    ('file.test', b'HTTP/1.1 302 F\r\nLocation: file:///etc/passwd\r\nConnection: close\r\n\r\n', False, 'http and https'),
    ('gone.test', b'HTTP/1.1 404 N\r\nConnection: close\r\n\r\n', False, 'HTTP 404'),
    ('busy.test', b'HTTP/1.1 503 N\r\nConnection: close\r\n\r\n', True, 'HTTP 503'),
    ('zip.test', b'HTTP/1.1 200 K\r\nContent-Type: application/zip\r\n\r\nPK', False, 'not a web page'),
    ('cut.test', b'HTTP/1.1 200 K\r\nContent-Length: 500\r\n\r\nshort', True, 'offline'),
    ('junk.test', b'HTTP/1.1 ' + b'\xff' * 50 + b'\r\n\r\n', True, 'offline'),
    ('empty.test', b'HTTP/', True, 'offline'),
    ('endless.test', b'', False, 'too large'),
    ('slow.test', b'', True, 'too slow'),
])
def test_bad_sites_fail_cleanly_and_quickly(manager, tor, host, page, retry, message):
    tor.pages[host] = page
    start = time.monotonic()
    with pytest.raises(ScrapeFailed, match=message) as error:
        manager.fetch_data(f'http://{host}/')
    assert error.value.retry is retry
    assert time.monotonic() - start < Config.SCRAPE_DEADLINE + 2


@pytest.mark.parametrize('raw, expected', [
    (' HTTP://Example.COM:80 ', 'http://example.com/'),
    ('example.com/a?u=http://b#frag', 'http://example.com/a?u=http://b'),
    (f'http://www.{ONION}:8080/x', f'http://www.{ONION}:8080/x'),
])
def test_url_normalisation(raw, expected):
    assert normalise_url(raw) == expected


@pytest.mark.parametrize('raw', [
    None, 5, '', 'ftp://a.com', 'javascript:alert(1)', 'http://', 'http://[', 'http://a.com:99999', 'http://u:p@a.com',
    'http://a b.com', 'http://localhost', 'http://169.254.169.254/latest/meta-data', 'http://10.0.0.1', 'http://metadata.google.internal', 'http://expyuzz4wqqyqhjn.onion', f'http://x{ONION[1:]}', 'http://a.com/' + 'a' * 3000,
])
def test_bad_urls_are_rejected(raw):
    with pytest.raises(ScrapeFailed):
        normalise_url(raw)
