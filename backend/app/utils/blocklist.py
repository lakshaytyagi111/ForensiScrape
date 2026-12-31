"""
Sites that must never be opened: Ahmia's public list of onion sites with abuse material.
The list holds only MD5 hashes and is compared here, so nobody learns which addresses we look at.
"""
import hashlib
import logging
import re
import threading
import time
from urllib.parse import urlsplit

import app.extensions as extensions
from app.db_pool import get_db_connection, transaction
from app.errors import ScrapeFailed, TorUnavailable
from app.models.log_model import LogModel

log = logging.getLogger(__name__)

SOURCE = 'https://ahmia.fi/blacklist/banned/'
MIN_ENTRIES = 1000  # it has far more; less means a broken download
RELOAD_SECONDS = 600


class Blocklist:

    def __init__(self):
        self._hashes, self._loaded, self._lock = frozenset(), None, threading.Lock()
        self.updating, self.problem = False, None  # shown in the admin panel

    def _load(self):
        with self._lock:
            if self._loaded is None or time.monotonic() - self._loaded > RELOAD_SECONDS:
                with get_db_connection() as conn, conn.cursor() as cursor:
                    cursor.execute('SELECT host_md5 FROM blocked_hosts')
                    self._hashes = frozenset(row['host_md5'] for row in cursor.fetchall())
                self._loaded = time.monotonic()
            return self._hashes

    def has(self, host):
        host = host.lower().split(':')[0]
        if not host.endswith('.onion'):
            return False
        names = {host, '.'.join(host.split('.')[-2:])}  # a subdomain belongs to its site
        return any(hashlib.md5(name.encode()).digest() in self._load() for name in names)

    def refuse(self, url):
        """Called before every request, redirects included"""
        if self.has(urlsplit(url).hostname or ''):
            raise ScrapeFailed('This site is on the list of abuse sites and is never opened')

    def forget(self):
        self._loaded = None

    def update(self):
        """Download the list through Tor and replace the saved one. Returns the number of entries."""
        text = extensions.tor_manager.fetch_data(SOURCE).text
        hashes = {bytes.fromhex(line) for line in text.split() if re.fullmatch('[0-9a-f]{32}', line)}
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT COUNT(*) AS n FROM blocked_hosts')
            # A cut or tampered list must not remove the protection
            if len(hashes) < max(MIN_ENTRIES, cursor.fetchone()['n'] // 2):
                raise ScrapeFailed('The downloaded list is much too short, so the old one was kept')
            cursor.execute('DELETE FROM blocked_hosts')
            cursor.executemany('INSERT INTO blocked_hosts (host_md5) VALUES (%s)', [(h,) for h in hashes])
            cursor.execute('UPDATE crawler_settings SET blocklist_updated_at = NOW() WHERE id = 1')
        self.forget()
        return len(hashes)

    def update_later(self, user_id):
        """Tor is slow, so do not let the browser wait"""
        if not self.updating:
            self.updating, self.problem = True, None
            try:
                self._log(user_id, 'Started loading the abuse list')
            except Exception:
                self.updating = False
                raise
            threading.Thread(target=self._update, name='blocklist', daemon=True).start()

    def _update(self):
        try:
            entries = self.update()
            log.info('Blocklist updated: %d entries', entries)
            result = f'Loaded the abuse list: {entries} entries'
        except (ScrapeFailed, TorUnavailable) as e:
            self.problem = str(e)
        except Exception as e:
            log.error('Blocklist update failed: %r', e)
            self.problem = 'The update failed. See the server log'
        if self.problem:
            result = f'Loading the abuse list failed: {self.problem}'
        try:
            self._log(None, result, actor='server')
        except Exception as e:
            log.error('Could not write to the log: %r', e)
        self.updating = False

    @staticmethod
    def _log(user_id, action, actor=None):
        with transaction() as conn, conn.cursor() as cursor:
            LogModel.add(cursor, user_id, 'crawler', action, actor)

    def status(self):
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("""SELECT (SELECT COUNT(*) FROM blocked_hosts) AS entries, UNIX_TIMESTAMP(blocklist_updated_at) AS updated_at
                              FROM crawler_settings WHERE id = 1""")
            return {**cursor.fetchone(), 'updating': self.updating, 'problem': self.problem}


blocklist = Blocklist()
