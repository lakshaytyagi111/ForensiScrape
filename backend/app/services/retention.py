"""
Deletes what is older than the operator wants to keep. Both periods are NULL until an administrator sets them, and nothing here
does anything then.
"""
import logging
import time

from app.db_pool import get_db_connection, retry_deadlocks, transaction
from app.errors import DatabaseUnavailable
from app.models.deletion_model import remove_content
from app.models.log_model import LogModel
from app.models.settings_model import WAIT_DAYS

log = logging.getLogger(__name__)

LOGS_AT_ONCE, PAGES_AT_ONCE = 5000, 5  # per round of the maintenance thread
PAUSE_SECONDS = 600  # after everything old is gone
LOG_EVERY = 500      # pages

OLD_LOGS = 'timestamp < NOW() - INTERVAL %s DAY'
# A page in a case stays, on hold or not. A hidden one waits for the decision of an administrator, and must stay recognisable
OLD_PAGES = """s.scraped_at < NOW() - INTERVAL %s DAY
               AND NOT EXISTS (SELECT 1 FROM removed_pages r WHERE r.session_id = s.id AND r.state <> 'kept')
               AND NOT EXISTS (SELECT 1 FROM case_item_pages c WHERE c.session_id = s.id)"""


def would_delete(logs_days=None, pages_days=None):
    """How many entries and pages these periods would delete now. None for a period that is not asked for"""
    with get_db_connection() as conn, conn.cursor() as cursor:
        counts = {'logs': None, 'pages': None}
        if logs_days is not None:
            cursor.execute(f'SELECT COUNT(*) AS n FROM request_logs WHERE {OLD_LOGS}', (logs_days,))
            counts['logs'] = cursor.fetchone()['n']
        if pages_days is not None:
            cursor.execute(f'SELECT COUNT(*) AS n FROM scraping_sessions s WHERE {OLD_PAGES}', (pages_days,))
            counts['pages'] = cursor.fetchone()['n']
        return counts


def delete_logs():
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute('SELECT keep_logs_days AS days FROM install_settings WHERE id = 1')
        days = cursor.fetchone()['days']
        return 0 if days is None else cursor.execute(
            f'DELETE FROM request_logs WHERE {OLD_LOGS} ORDER BY timestamp LIMIT {LOGS_AT_ONCE}', (days,))


class PageRetention:

    def __init__(self):
        self._next = 0       # time.monotonic() of the next search
        self._failed = set()  # tried last, so that a page that always fails keeps no other one waiting
        self._unlogged = 0

    def run(self):
        """Delete a few old pages. Returns their number"""
        if time.monotonic() < self._next:
            return 0
        with get_db_connection() as conn, conn.cursor() as cursor:
            days = _pages_days(cursor)
            ids = []
            if days is not None:
                cursor.execute(f'SELECT s.id FROM scraping_sessions s WHERE {OLD_PAGES} ORDER BY s.scraped_at, s.id LIMIT %s',
                               (days, PAGES_AT_ONCE + len(self._failed)))
                ids = sorted((row['id'] for row in cursor.fetchall()), key=lambda i: i in self._failed)[:PAGES_AT_ONCE]
        deleted = 0
        for session_id in ids:
            try:
                deleted += _delete_page(session_id)
                self._failed.discard(session_id)
            except DatabaseUnavailable:
                raise
            except Exception as e:  # without its message, which could quote the page
                self._failed.add(session_id)
                log.error('Old page %s could not be deleted: %s', session_id, type(e).__name__)
        self._unlogged += deleted
        done = not deleted  # nothing left, or only pages that fail
        if self._unlogged and (done or self._unlogged >= LOG_EVERY):
            with transaction() as conn, conn.cursor() as cursor:
                many = f"{self._unlogged} saved page{'' if self._unlogged == 1 else 's'}"
                LogModel.add(cursor, None, 'pages', f'Deleted {many} because of their age', 'server')
            self._unlogged = 0
        if done and days is not None:
            self._next = time.monotonic() + PAUSE_SECONDS
        return deleted


def _pages_days(cursor, lock=''):
    """None if pages are kept, or if the days after the last change are not over"""
    cursor.execute(f'SELECT keep_pages_days, keep_pages_since <= NOW() - INTERVAL {WAIT_DAYS} DAY AS started FROM install_settings WHERE id = 1{lock}')
    row = cursor.fetchone()
    return row['keep_pages_days'] if row['started'] else None


@retry_deadlocks
def _delete_page(session_id):
    with transaction() as conn, conn.cursor() as cursor:
        # Locked, so that nothing is deleted any more once switching it off was answered
        days = _pages_days(cursor, ' LOCK IN SHARE MODE')
        if days is None:
            return False
        # The same order as RemovalModel.any_removed(), which everybody asks before copying something out of a page
        cursor.execute('SELECT state FROM removed_pages WHERE session_id = %s FOR UPDATE', (session_id,))
        if (cursor.fetchone() or {'state': 'kept'})['state'] != 'kept':
            return False
        if not cursor.execute('SELECT id FROM scraping_sessions WHERE id = %s AND scraped_at < NOW() - INTERVAL %s DAY FOR UPDATE', (session_id, days)):
            return False
        if cursor.execute('SELECT 1 FROM case_item_pages WHERE session_id = %s LIMIT 1 LOCK IN SHARE MODE', (session_id,)):
            return False  # somebody has just put it into a case
        remove_content(cursor, session_id, expired=True)
        cursor.execute('DELETE FROM removed_pages WHERE session_id = %s', (session_id,))
    return True


page_retention = PageRetention()
