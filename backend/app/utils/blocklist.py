"""
Sites that must never be opened: those an administrator or a stop term blocked, and a list of onion sites with abuse material
(Ahmia's public one, or one that an administrator uploads). The list holds only MD5 hashes and is compared here, so nobody
learns which addresses we look at.
"""
import hashlib
import logging
import re
import threading
import time
from urllib.parse import urlsplit

import app.extensions as extensions
from app.db_pool import get_db_connection, transaction
from app.errors import ScrapeFailed, ScrapeRefused, TorUnavailable
from app.models.log_model import LogModel
from app.models.settings_model import SettingsModel

log = logging.getLogger(__name__)

SOURCE = 'https://ahmia.fi/blacklist/banned/'
MIN_ENTRIES = 1000  # it has far more; less means a broken download
RELOAD_SECONDS = 600
MAX_UPLOADED = 400_000
AHMIA, UPLOADED = 1, 2  # blocked_hosts.source, added up if an entry is in both

REFUSED = {
    'blocklist': 'This site is on the list of abuse sites and is never opened',
    'site_blocked': 'This site is blocked in this installation and is not opened',
    'blocklist_missing': 'The abuse list is not loaded yet. An administrator can load it on the Crawler page',
}


def names_of(host):
    """The host and what it belongs to: blocking a site blocks its subdomains. Empty for no host"""
    host = host.lower().split(':')[0].rstrip('.')
    try:
        host = host.encode('idna').decode()  # as it is when it was saved
    except UnicodeError:
        pass
    labels = host.split('.')
    return ['.'.join(labels[i:]) for i in range(max(len(labels) - 1, 1))] if host else []


def read_list(text):
    """The entries of an uploaded list. ValueError names the line, never what is in it: that could be a readable address"""
    if not isinstance(text, str) or not text.strip():
        raise ValueError('The list is empty')
    lines = text.splitlines()
    if len(lines) > MAX_UPLOADED:
        raise ValueError(f'The list can have {MAX_UPLOADED} lines')
    hashes = set()
    for number, line in enumerate(lines, 1):
        line = line.strip().lower()
        if line and not re.fullmatch('[0-9a-f]{32}', line):
            raise ValueError(f'Line {number} is not an MD5 hash (32 letters a-f and digits). Nothing was changed')
        if line:
            hashes.add(bytes.fromhex(line))
    return hashes


def _digests(names):
    return [hashlib.md5(name.encode()).digest() for name in names if name.endswith('.onion')]


class Blocklist:

    def __init__(self):
        self._hashes = self._sites = frozenset()
        self._loaded, self._changes, self._lock = None, 0, threading.Lock()
        self.updating, self.problem = False, None  # shown in the admin panel

    def _load(self):
        with self._lock:
            if self._loaded is None or time.monotonic() - self._loaded > RELOAD_SECONDS:
                changes = self._changes
                with get_db_connection() as conn, conn.cursor() as cursor:
                    cursor.execute('SELECT host_md5 FROM blocked_hosts')
                    hashes = frozenset(row['host_md5'] for row in cursor.fetchall())
                    cursor.execute("SELECT host FROM crawl_sites WHERE status = 'blocked'")
                    sites = frozenset(row['host'].split(':')[0] for row in cursor.fetchall())
                self._hashes, self._sites = hashes, sites
                # Changed while we were reading: this may be the old state, so read again next time
                self._loaded = time.monotonic() if changes == self._changes else None
            return self._hashes, self._sites

    def has(self, host):
        """Is it on the abuse list?"""
        return self.reason(host) == 'blocklist'

    def reason(self, host):
        """Why this host may not be opened: blocklist, site_blocked, or None"""
        names, (hashes, sites) = names_of(host), self._load()
        if any(digest in hashes for digest in _digests(names)):
            return 'blocklist'
        return 'site_blocked' if any(name in sites for name in names) else None

    def missing(self):
        """No list, although this installation wants one before it opens onion sites"""
        return not self._load()[0] and SettingsModel.get()['require_blocklist']

    def refuse(self, url):
        """Called before every request, redirects included"""
        host = urlsplit(url).hostname or ''
        code = self.reason(host)
        if not code and host.rstrip('.').endswith('.onion') and self.missing():
            code = 'blocklist_missing'
        if code:
            raise ScrapeRefused(REFUSED[code], code)

    @staticmethod
    def refuse_saving(cursor, host):
        """
        The same while a page is saved, from the database: a site can be blocked during the request. The lock on its entry, or
        on the place where one would be, lets whoever blocks it wait for this page and then hide it.
        """
        names = names_of(host)
        for name in names:
            # The index is named, because the database would else lock the whole table while it is small
            cursor.execute("""SELECT status FROM crawl_sites FORCE INDEX (host) WHERE host = %s OR host LIKE %s
                              LOCK IN SHARE MODE""", (name, name.replace('_', '\\_') + ':%'))
            if any(row['status'] == 'blocked' for row in cursor.fetchall()):
                raise ScrapeRefused(REFUSED['site_blocked'], 'site_blocked')
        digests = _digests(names)
        if digests and cursor.execute('SELECT 1 FROM blocked_hosts WHERE host_md5 IN %s LOCK IN SHARE MODE', (tuple(digests),)):
            raise ScrapeRefused(REFUSED['blocklist'], 'blocklist')

    def forget(self):
        """After every change of the list or of a blocked site, once it is committed"""
        self._changes += 1
        self._loaded = None

    def _replace(self, cursor, hashes, source):
        """The entries of one source. Those of the other one stay"""
        cursor.execute('UPDATE blocked_hosts SET source = source & %s', (AHMIA + UPLOADED - source,))
        if hashes:
            cursor.executemany(f'INSERT INTO blocked_hosts (host_md5, source) VALUES (%s, %s) ON DUPLICATE KEY UPDATE source = source | {source}',
                               [(h, source) for h in sorted(hashes)])
        cursor.execute('DELETE FROM blocked_hosts WHERE source = 0')

    def update(self):
        """Download the list through Tor and replace the saved one. Returns the number of entries."""
        text = extensions.tor_manager.fetch_data(SOURCE).text
        hashes = {bytes.fromhex(line) for line in text.split() if re.fullmatch('[0-9a-f]{32}', line)}
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute(f'SELECT COUNT(*) AS n FROM blocked_hosts WHERE source & {AHMIA}')
            # A cut or tampered list must not remove the protection
            if len(hashes) < max(MIN_ENTRIES, cursor.fetchone()['n'] // 2):
                raise ScrapeFailed('The downloaded list is much too short, so the old one was kept')
            self._replace(cursor, hashes, AHMIA)
            cursor.execute('UPDATE crawler_settings SET blocklist_updated_at = NOW() WHERE id = 1')
        self.forget()
        return len(hashes)

    def upload(self, user_id, hashes):
        """Replace the list an administrator uploaded before"""
        with transaction() as conn, conn.cursor() as cursor:
            self._replace(cursor, hashes, UPLOADED)
            LogModel.add(cursor, user_id, 'crawler', f'Uploaded an abuse list: {len(hashes)} entries')
        self.forget()
        self._hide_pages()

    def remove_upload(self, user_id):
        """Returns the number of entries it had. Those that Ahmia lists too stay"""
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute(f'SELECT COUNT(*) AS n FROM blocked_hosts WHERE source & {UPLOADED}')
            entries = cursor.fetchone()['n']
            if entries:
                self._replace(cursor, (), UPLOADED)
                LogModel.add(cursor, user_id, 'crawler', f'Removed the uploaded abuse list: {entries} entries')
        self.forget()
        return entries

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
            self._hide_pages()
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
    def _hide_pages():
        """What we have of the sites on the new list. The maintenance thread does it as well"""
        from app.models.removal_model import RemovalModel  # it needs this module
        RemovalModel.sweep()

    @staticmethod
    def _log(user_id, action, actor=None):
        with transaction() as conn, conn.cursor() as cursor:
            LogModel.add(cursor, user_id, 'crawler', action, actor)

    def status(self):
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("""SELECT (SELECT COUNT(*) FROM blocked_hosts) AS entries,
                                     (SELECT COUNT(*) FROM blocked_hosts WHERE source & 1) AS ahmia,
                                     (SELECT COUNT(*) FROM blocked_hosts WHERE source & 2) AS uploaded, UNIX_TIMESTAMP(blocklist_updated_at) AS updated_at
                              FROM crawler_settings WHERE id = 1""")
            row = cursor.fetchone()
        return {**row, 'updating': self.updating, 'problem': self.problem, 'onion_refused': self.missing()}


blocklist = Blocklist()
