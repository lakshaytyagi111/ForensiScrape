from app.agents.library import Library
from app.agents.pages import text_of
from app.db_pool import get_db_connection, transaction
from app.models.removal_model import RemovalModel
from app.models.settings_model import require_active
from app.utils.crawl_rules import host_of
from app.utils.url_utils import normalise_url

MAX_WATCHES = 50  # per user
KINDS = ('word', 'value', 'site')


class WatchRefused(Exception):
    """The message is shown to the user"""


class WatchModel:
    """Tells a user when a page saved for them has a word or an identifier, or when a site changed"""

    @staticmethod
    def add(user_id, kind, value):
        value = ' '.join(value.split())
        if kind == 'site':
            value = host_of(normalise_url(value))
        elif kind == 'word':
            value = value.lower()
        if not 3 <= len(value) <= 190:
            raise WatchRefused('Watch something of 3 to 190 characters')
        with transaction() as conn, conn.cursor() as cursor:
            require_active(cursor, user_id)
            cursor.execute('SELECT COUNT(*) AS n FROM watches WHERE user_id = %s', (user_id,))
            if cursor.fetchone()['n'] >= MAX_WATCHES:
                raise WatchRefused(f'You can watch {MAX_WATCHES} things. Remove one first')
            cursor.execute('INSERT IGNORE INTO watches (user_id, kind, value, created_at) VALUES (%s, %s, %s, NOW())', (user_id, kind, value))

    @staticmethod
    def remove(user_id, watch_id):
        with get_db_connection() as conn, conn.cursor() as cursor:
            return cursor.execute('DELETE FROM watches WHERE id = %s AND user_id = %s', (watch_id, user_id)) > 0

    @staticmethod
    def list(user_id):
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT id, kind, value FROM watches WHERE user_id = %s ORDER BY id DESC', (user_id,))
            watches = list(cursor.fetchall())
            cursor.execute(
                """SELECT a.id, a.session_id, a.detail, a.seen, UNIX_TIMESTAMP(a.created_at) AS created_at, w.kind, w.value,
                          s.final_url AS url, s.title
                   FROM alerts a JOIN watches w ON w.id = a.watch_id JOIN visible_sessions s ON s.id = a.session_id
                   WHERE w.user_id = %s ORDER BY a.id DESC LIMIT 100""", (user_id,))
            return {'watches': watches, 'alerts': list(cursor.fetchall())}

    @staticmethod
    def unseen(user_id):
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("""SELECT COUNT(*) AS n FROM alerts a JOIN watches w ON w.id = a.watch_id JOIN visible_sessions s ON s.id = a.session_id
                              WHERE w.user_id = %s AND a.seen = 0""", (user_id,))
            return cursor.fetchone()['n']

    @staticmethod
    def mark_seen(user_id):
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute('UPDATE alerts a JOIN watches w ON w.id = a.watch_id SET a.seen = 1 WHERE w.user_id = %s', (user_id,))

    # ---- used by the maintenance thread ----

    @staticmethod
    def check_new(limit=20):
        """Compare newly saved pages with the watches of their owner. A crash only means that a page is compared again."""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("""UPDATE scrape_jobs j SET j.watched = 1 WHERE j.watched = 0 AND j.status = 'done'
                              AND NOT EXISTS (SELECT 1 FROM watches w WHERE w.user_id = j.user_id)""")
            # Hidden pages too, or they would be looked at forever
            cursor.execute("""UPDATE crawl_captures c SET c.watched = 1 WHERE c.watched = 0 AND NOT EXISTS (
                                  SELECT 1 FROM visible_sessions s JOIN watches w ON w.user_id = s.user_id WHERE s.id = c.session_id)""")
            cursor.execute("""(SELECT 'scrape_jobs' AS source, id AS row_id, user_id, session_id FROM scrape_jobs
                               WHERE watched = 0 AND status = 'done' ORDER BY updated_at LIMIT %s)
                              UNION ALL
                              (SELECT 'crawl_captures', c.session_id, s.user_id, c.session_id FROM crawl_captures c
                               JOIN visible_sessions s ON s.id = c.session_id WHERE c.watched = 0 ORDER BY c.session_id LIMIT %s)""",
                           (limit, limit))
            pages = list(cursor.fetchall())
        found = 0
        for page in pages:
            alerts = WatchModel._matches(page['user_id'], page['session_id'])
            with transaction() as conn, conn.cursor() as cursor:
                if alerts and RemovalModel.any_removed(cursor, [page['session_id']], lock=True):
                    alerts = []  # removed while it was compared
                for watch_id, detail in alerts:
                    found += cursor.execute("""INSERT IGNORE INTO alerts (watch_id, session_id, detail, created_at)
                                               SELECT id, %s, LEFT(%s, 300), NOW() FROM watches WHERE id = %s""",
                                            (page['session_id'], detail, watch_id))
                key = 'id' if page['source'] == 'scrape_jobs' else 'session_id'
                cursor.execute(f"UPDATE {page['source']} SET watched = 1 WHERE {key} = %s", (page['row_id'],))
        return found

    @staticmethod
    def _matches(user_id, session_id):
        """[(watch id, what happened)]. Only what is new compared with the version before counts."""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT id, kind, value FROM watches WHERE user_id = %s', (user_id,))
            watches = list(cursor.fetchall())
        library = Library(user_id)
        versions = [v['id'] for v in library.versions(session_id)]
        if not watches or session_id not in versions:
            return []
        before = next((v for v in versions if v < session_id), None)
        now, old = (_Page(library, i) for i in (session_id, before))
        result = []
        for watch in watches:
            value = watch['value']
            if watch['kind'] == 'site':
                if now.host == value and not before:
                    result.append((watch['id'], 'A new page of this site was saved'))
                elif now.host == value and now.content != old.content:
                    result.append((watch['id'], 'The content of a page changed'))
            elif watch['kind'] == 'word':
                if value in now.text and value not in old.text:
                    at = now.text.index(value)
                    result.append((watch['id'], f'… {now.text[max(0, at - 80):at + 120]} …'))
            elif value.lower() in now.values and value.lower() not in old.values:
                result.append((watch['id'], 'It appeared on this page'))
        return result


class _Page:
    """What a watch compares. Empty if there is no such page."""

    def __init__(self, library, session_id):
        self.host = self.content = None
        self.text, self.values = '', set()
        if session_id is None:
            return
        capture = library.capture(session_id)
        if capture:
            self.host, self.content = capture['host'], capture['content_sha256']
        for value in library.values_on([session_id]):
            value = value['value'].lower()
            self.values |= {value, value.split(':', 1)[-1]}  # "bitcoin:1A..." and "1A..."
        loaded = library.load(session_id)
        self.text = text_of(loaded[1]).lower() if loaded else ''
