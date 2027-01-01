import base64
import gzip
import json
import logging
from datetime import datetime

from app.db_pool import get_db_connection
from app.models.fingerprint_model import FingerprintModel

log = logging.getLogger(__name__)

_column_limits = {}


def _load_column_limits(cursor):
    """Read text column sizes from the live schema, so long page content is cut instead of failing the save"""
    if not _column_limits:
        cursor.execute(
            """SELECT table_name AS t, column_name AS c,
                      character_maximum_length AS chars, character_octet_length AS bytes
               FROM information_schema.columns
               WHERE table_schema = DATABASE() AND character_maximum_length IS NOT NULL
                 AND (table_name = 'scraping_sessions' OR table_name LIKE 'scraped%')"""
        )
        _column_limits.update({(row['t'], row['c']): (row['chars'], row['bytes']) for row in cursor.fetchall()})
    return _column_limits


def _fit(value, limit):
    if not isinstance(value, str):
        return value
    value = value.encode('utf-8', 'replace').decode()  # lone surrogates cannot be stored
    if limit:
        value = value[:limit[0]].encode()[:limit[1]].decode(errors='ignore')
    return value


# What a user scraped, was given from an earlier scrape, or added. The crawler saves for an administrator, who did not ask for each page
OWN_PAGES = """FROM visible_sessions v
               WHERE ((user_id = %s AND NOT EXISTS (SELECT 1 FROM crawl_captures c WHERE c.session_id = v.id))
                      OR id IN (SELECT session_id FROM scrape_jobs WHERE user_id = %s AND status = 'done'))"""


class SiteModel:

    @staticmethod
    def compress_html(html):
        return base64.b64encode(gzip.compress(html.encode('utf-8', 'replace'))).decode()

    @staticmethod
    def decompress_html(compressed):
        return gzip.decompress(base64.b64decode(compressed)).decode('utf-8', 'replace')

    @staticmethod
    def insert_session(cursor, user_id, api_key_id, url, page):
        """Save one analysed page. The caller owns the transaction. Returns the session id."""
        limits = _load_column_limits(cursor)

        def insert(table, columns, rows):
            fitted = [tuple(_fit(v, limits.get((table, c))) for c, v in zip(columns, row)) for row in rows]
            if fitted:
                cursor.executemany(
                    f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))})", fitted)

        html = SiteModel.compress_html(page.html)
        limit = limits.get(('scraping_sessions', 'soup_data'))
        if limit and len(html) > limit[1]:
            log.warning('HTML of %s does not fit in soup_data (%d > %d bytes), saving without it', url, len(html), limit[1])
            html = None  # half a gzip stream is useless
            page.capture['is_exact'] = False  # there is no saved HTML to verify
            page.capture['saved_sha256'] = None

        columns = ('user_id', 'api_key_id', 'original_url', 'final_url', 'title', 'status_code', 'response_error',
                   'favicon_url', 'soup_data', 'soup_compressed', 'gemini_analysis', 'content_summary', 'scraped_at')
        row = (user_id, api_key_id, url, page.final_url, page.title, page.status_code, None,
               page.favicon, html, html is not None, None, json.dumps(page.summary()), datetime.now())
        cursor.execute(
            f"INSERT INTO scraping_sessions ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))})",
            tuple(v if c in ('soup_data', 'content_summary') else _fit(v, limits.get(('scraping_sessions', c)))
                  for c, v in zip(columns, row)))
        session_id = cursor.lastrowid

        insert('scraped_emails', ('session_id', 'email', 'email_type'),
               [(session_id, m, 'regular') for m in page.regular_mails]
               + [(session_id, m, 'maybe') for m in page.maybe_mails])
        insert('scraped_crypto_addresses', ('session_id', 'address', 'crypto_type'),
               [(session_id, a, chain) for chain, found in page.crypto_addresses.items() for a in found])
        insert('scraped_images', ('session_id', 'image_url', 'alt_text'),
               [(session_id, i['url'], i['alt']) for i in page.images])
        insert('scraped_urls', ('session_id', 'url', 'url_text', 'url_type'),
               [(session_id, u['url'], u['text'], u['type']) for u in page.urls])
        insert('scraped_redirects', ('session_id', 'redirect_url', 'redirect_order'),
               [(session_id, r['url'], order) for order, r in enumerate(page.redirects)])
        FingerprintModel.insert(cursor, session_id, page)
        return session_id

    @staticmethod
    def get_session(session_id, final_url=None):
        """
        Everything saved for one session, or None. Sessions are shared between users on
        purpose, so a site is not scraped again; who scraped it is not included.
        """
        query, params = "SELECT * FROM visible_sessions WHERE id = %s", [session_id]
        if final_url is not None:
            query += " AND final_url = %s"
            params.append(final_url)
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(query, params)
            session = cursor.fetchone()
            if not session:
                return None
            session.pop('user_id', None)
            session.pop('api_key_id', None)
            for column in ('content_summary', 'gemini_analysis'):
                session[column] = parse_json(session.get(column))

            def rows(sql):
                cursor.execute(sql, (session_id,))
                return list(cursor.fetchall())

            return {
                'session_data': session,
                'urls': rows("SELECT url, url_text, url_type FROM scraped_urls WHERE session_id = %s"),
                'images': rows("SELECT alt_text, image_url, image_type FROM scraped_images WHERE session_id = %s"),
                'emails': rows("SELECT email, email_type FROM scraped_emails WHERE session_id = %s"),
                'crypto_addresses': rows("SELECT * FROM scraped_crypto_addresses WHERE session_id = %s"),
                'redirects': rows("SELECT * FROM scraped_redirects WHERE session_id = %s ORDER BY redirect_order"),
            }

    @staticmethod
    def menu_links(session_id):
        """Links of a crawled page that most pages of its site have, such as its menu"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT DISTINCT p.last_session_id AS id FROM crawl_captures c
                   JOIN crawl_pages me ON me.id = c.page_id
                   JOIN crawl_pages p ON p.site_id = me.site_id JOIN visible_sessions s ON s.id = p.last_session_id
                   WHERE c.session_id = %s LIMIT 40""", (session_id,))
            sample = {row['id'] for row in cursor.fetchall()}
            if len(sample) < 3:
                return set()
            cursor.execute(
                """SELECT url FROM scraped_urls WHERE session_id IN %s
                   GROUP BY url HAVING COUNT(DISTINCT session_id) > %s""", (tuple(sample), len(sample) / 2))
            return {row['url'] for row in cursor.fetchall()}

    @staticmethod
    def source(session_id, final_url):
        """{html, charset, is_exact}, or None. html is None if it was not kept. is_exact: in this charset it is what was received"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("""SELECT s.soup_data, s.soup_compressed, c.charset, c.is_exact FROM visible_sessions s
                              LEFT JOIN page_captures c ON c.session_id = s.id WHERE s.id = %s AND s.final_url = %s""", (session_id, final_url))
            row = cursor.fetchone()
        if not row:
            return None
        html = SiteModel.decompress_html(row['soup_data']) if row['soup_data'] and row['soup_compressed'] else None
        return {'html': html, 'charset': row['charset'], 'is_exact': bool(row['is_exact'])}

    @staticmethod
    def is_in_library(user_id, session_id):
        """May the user put this page into a case and ask about it? The same rule as agents/library.py"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            return cursor.execute(
                """SELECT 1 FROM visible_sessions s WHERE s.id = %s AND (s.user_id = %s
                       OR EXISTS (SELECT 1 FROM scrape_jobs j WHERE j.session_id = s.id AND j.user_id = %s AND j.status = 'done')
                       OR EXISTS (SELECT 1 FROM crawl_captures c JOIN crawl_pages p ON p.id = c.page_id JOIN site_users u ON u.site_id = p.site_id
                                  WHERE c.session_id = s.id AND u.user_id = %s))""", (session_id, user_id, user_id, user_id)) > 0

    @staticmethod
    def exists(session_id, final_url):
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT 1 FROM visible_sessions WHERE id = %s AND final_url = %s', (session_id, final_url))
            return cursor.fetchone() is not None

    @staticmethod
    def list_for_user(user_id, limit=None, before=None, latest=False):
        """
        Sessions the user scraped, plus those they were given from an earlier scrape, newest
        first. Without pages saved by the crawler, unless they added one. `before` is the last id of the previous page.
        latest: only the newest scrape of each address, with the number of earlier ones.
        """
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                f"""SELECT {'MAX(id) AS id, COUNT(*) - 1 AS earlier' if latest else 'id'} {OWN_PAGES}
                   {'GROUP BY final_url' if latest else ''} HAVING (%s IS NULL OR id < %s)
                   ORDER BY id DESC LIMIT %s""",
                (user_id, user_id, before, before, limit or 2**31))
            found = {row['id']: row for row in cursor.fetchall()}
            if not found:
                return []
            cursor.execute('SELECT id, content_summary, created_at FROM visible_sessions WHERE id IN %s ORDER BY id DESC',
                           (tuple(found),))
            rows = [{**row, **found[row['id']]} for row in cursor.fetchall()]
        for row in rows:
            row['content_summary'] = parse_json(row['content_summary']) or {}
        return rows

    @staticmethod
    def count_for_user(user_id, latest=False):
        """How many rows list_for_user() has altogether"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(f"SELECT COUNT({'DISTINCT final_url' if latest else '*'}) AS n {OWN_PAGES}", (user_id, user_id))
            return cursor.fetchone()['n']


def parse_json(value):
    if not isinstance(value, (str, bytes)):
        return value
    try:
        return json.loads(value)
    except ValueError:
        return None
