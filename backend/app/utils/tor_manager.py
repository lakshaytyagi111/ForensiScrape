import itertools
import logging
import re
import secrets
import socket
import threading
import time
from urllib.parse import urljoin

import gevent
import requests

from app.config import Config
from app.errors import ScrapeFailed, TorUnavailable
from app.utils.file_types import HEAD, refuse_file
from app.utils.url_utils import normalise_url

log = logging.getLogger(__name__)

# What Tor Browser sends. A fixed, common value blends in; a random one stands out.
TOR_BROWSER_HEADERS = {
    'User-Agent': Config.TOR_USER_AGENT,
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.5',
}
# Pages only: images, archives and other files are never downloaded
PAGE_TYPES = ('text/', 'application/xhtml', 'application/xml', 'application/json')
MAX_REDIRECTS = 10

TOR_CHECK_URL = 'https://check.torproject.org/api/ip'
# Fallback if the check service is down: only Tor can reach an onion address at all
TOR_PROJECT_ONION = 'http://2gzyxa5ihm7nsggfxnu52rck2vv4rvmdlkiu3zzui5du4xyclen53wid.onion/'


class TorConnectionManager:
    """
    Sends every request through Tor and moves to a new circuit every `max_requests`.

    Tor puts streams with different SOCKS credentials on different circuits
    (IsolateSOCKSAuth, on by default), so rotating means switching to new random
    credentials. This needs no control port. Each rotation also starts a new
    session, so cookies cannot link one circuit to the next.
    """

    refuse = staticmethod(lambda url: None)  # may raise ScrapeFailed before a request; app/run.py sets it
    # Since when Tor has been unavailable (time.time()), or None. Shared by all managers: there is one Tor.
    # Set it on the class. A site that does not answer says nothing about Tor.
    down_since = None

    def __init__(self, max_requests=None):
        self.max_requests = max_requests or Config.TOR_ROTATE_AFTER
        self.connection_established = False
        self.request_count = 0
        self._lock = threading.Lock()
        self.session = self._new_session()

    @staticmethod
    def _new_session():
        user, password = secrets.token_hex(8), secrets.token_hex(8)
        # socks5h (not socks5): hostnames are resolved by Tor, so no DNS leaks
        proxy = f'socks5h://{user}:{password}@{Config.TOR_SOCKS_HOST}:{Config.TOR_SOCKS_PORT}'
        session = requests.Session()
        # Otherwise HTTP(S)_PROXY / ALL_PROXY variables override the Tor proxy
        session.trust_env = False
        session.proxies = {'http': proxy, 'https': proxy}
        session.headers.update(TOR_BROWSER_HEADERS)
        return session

    def setup_connection(self):
        """Confirm that our traffic really goes through Tor"""
        self.connection_established = self.proxy_listening() and (self._check_exit() or self._check_onion())
        if self.connection_established:
            TorConnectionManager.down_since = None
        else:
            self._mark_down()
        return self.connection_established

    @staticmethod
    def _mark_down():
        TorConnectionManager.down_since = TorConnectionManager.down_since or time.time()

    def proxy_listening(self):
        try:
            socket.create_connection((Config.TOR_SOCKS_HOST, Config.TOR_SOCKS_PORT), timeout=5).close()
            return True
        except OSError:
            return False

    def _check_exit(self):
        try:
            return self._new_session().get(TOR_CHECK_URL, timeout=15).json().get('IsTor') is True
        except (requests.RequestException, ValueError, AttributeError) as e:
            log.warning('Tor check service failed: %s', e)
            return False

    def _check_onion(self):
        try:
            self._new_session().get(TOR_PROJECT_ONION, timeout=30, stream=True, allow_redirects=False).close()
            return True
        except requests.RequestException as e:
            log.warning('Tor onion check failed: %s', e)
            return False

    def new_circuit(self):
        """Use a new circuit from the next request on; running requests finish on the old one"""
        with self._lock:
            self._rotate()

    def _rotate(self):
        self.session = self._new_session()
        self.request_count = 0

    def _next_session(self):
        with self._lock:
            if self.request_count >= self.max_requests:
                self._rotate()
            self.request_count += 1
            return self.session

    def fetch_data(self, url, check_redirect=None):
        """
        Fetch a page through Tor, with its body read and within all limits.

        Raises ScrapeFailed (TorUnavailable if Tor is the problem). check_redirect(url) is called
        before a redirect is followed, and can raise to refuse it.
        """
        self.refuse(url)
        if not self.connection_established and not self.setup_connection():
            raise TorUnavailable()

        session = self._next_session()
        # `timeout=` in requests only limits each read; this limits the whole fetch,
        # so a server that sends one byte at a time cannot hold a worker
        too_slow = ScrapeFailed('The site was too slow to respond', retry=True)
        try:
            with gevent.Timeout(Config.SCRAPE_DEADLINE, too_slow):
                return self._get(session, url, check_redirect)
        except requests.exceptions.HTTPError as e:
            code = e.response.status_code
            error = ScrapeFailed(f'The site answered with HTTP {code}', retry=code >= 500 or code in (408, 425, 429))
            error.status_code = code
            retry_after = e.response.headers.get('Retry-After', '')
            error.retry_after = int(retry_after) if re.fullmatch('[0-9]{1,9}', retry_after) else None
            raise error from e
        except (requests.RequestException, OSError) as e:
            # The site or Tor itself may be down. Verify Tor again before the next fetch,
            # so jobs wait for a broken Tor instead of failing one after another
            self.connection_established = False
            if not self.proxy_listening():
                self._mark_down()
                raise TorUnavailable() from e
            if isinstance(e, requests.exceptions.Timeout):
                raise too_slow from e
            log.info('Fetch failed: %s', e)
            raise ScrapeFailed('Could not reach the site. It may be offline', retry=True) from e

    def _get(self, session, url, check_redirect):
        deadline = time.monotonic() + Config.SCRAPE_DEADLINE
        history = []
        while True:
            # Redirects are followed by hand: requests would download each redirect's
            # body without any size limit
            response = session.get(url, timeout=Config.SCRAPE_TIMEOUT, stream=True, allow_redirects=False)
            target = session.get_redirect_target(response)
            if target is None:
                break
            response.close()
            history.append(response)
            if len(history) > MAX_REDIRECTS:
                raise ScrapeFailed('The site redirects too many times')
            url = normalise_url(urljoin(response.url, target))
            self.refuse(url)
            if check_redirect:
                check_redirect(url)

        with response:
            response.raise_for_status()
            content_type = response.headers.get('Content-Type', '').strip().lower()
            if content_type and not content_type.startswith(PAGE_TYPES):
                raise ScrapeFailed('This URL is a file, not a web page')

            body = bytearray()
            # A small first part, so that a file with a false label is refused before the rest of it is downloaded
            for chunk in itertools.chain(itertools.islice(response.iter_content(HEAD), 1), response.iter_content(65536)):
                if not body:
                    refuse_file(chunk)
                body += chunk
                if len(body) > Config.MAX_HTML_SIZE:
                    raise ScrapeFailed('The page is too large')
                if time.monotonic() > deadline:
                    raise ScrapeFailed('The site was too slow to respond', retry=True)
        refuse_file(body)
        response._content = bytes(body)
        response.history = history
        return response

    def close_session(self):
        self.session.close()
