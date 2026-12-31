import hashlib
from urllib.parse import urlsplit

import pymysql

from app.db_pool import get_db_connection, transaction
from app.errors import PageRemoved, ScrapeRefused
from app.models.log_model import LogModel
from app.models.settings_model import Refused, admin_transaction
from app.utils.blocklist import blocklist
from app.utils.url_utils import url_hash

REMOVED = 'This used a page that was removed'  # instead of an answer or a case entry
REPORTS_PER_DAY = 20
MAX_LINKED = 2000  # copies hidden at once; sweep() does the rest
CHUNK = 1000
DEADLOCK = 1213
EMPTY = hashlib.sha256(b'').hexdigest()  # an empty page says nothing about another empty page

# scraping_sessions and not the view: this is the one place that has to see hidden pages
PAGE = """SELECT s.id, s.final_url, s.title, c.host, c.body_sha256, c.content_sha256
          FROM scraping_sessions s LEFT JOIN page_captures c ON c.session_id = s.id"""
IS_REMOVED = "state <> 'kept'"
OPEN = "state IN ('hidden', 'kept')"  # not deleted, so it can still change


class ReportLimit(Exception):
    """Too many reports today"""

    def __init__(self, reset_at, wait):
        super().__init__(f'You can report {REPORTS_PER_DAY} pages a day')
        self.reset_at, self.wait = reset_at, wait


def _try_again(action):
    """Two people who hide versions of one page at once lock them in different order. Then the database ends one of them"""
    def run(*args):
        for attempt in range(5):
            try:
                return action(*args)
            except pymysql.err.OperationalError as e:
                if e.args[0] != DEADLOCK or attempt == 4:
                    raise
    return run


class RemovalModel:
    """
    Which saved pages nobody may see. Nothing is deleted here: a hidden page can be restored.

    Reads need no code for this, because they use the view visible_sessions. What was copied out of a page, in an answer or a
    case, is found through run_pages and case_item_pages.

    A person judges a page, not one saved version: the decision covers all versions of the address and every copy of the
    content, and neither is saved again. Locks: users, crawl_sites, then removed_pages.
    """

    # ---- what people decide ----

    @staticmethod
    def report(user_id, session_id, url):
        """Hide a page until an administrator decides. Returns hidden, kept (an administrator checked it before) or None"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT 1 FROM visible_sessions WHERE id = %s AND final_url = %s', (session_id, url))
            if not cursor.fetchone():
                return None  # the same for a hidden page and one that never existed
        return RemovalModel._report(user_id, session_id)

    @staticmethod
    @_try_again
    def _report(user_id, session_id):
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT id FROM users WHERE id = %s FOR UPDATE', (user_id,))  # so that the count below stays right
            cursor.execute(PAGE + ' WHERE s.id = %s', (session_id,))
            page, state = cursor.fetchone(), _state(cursor, session_id)
            if not page or state == 'hidden':
                return state  # somebody else was faster
            _check_reports(cursor, user_id)
            if state == 'kept' or _content_was_checked(cursor, page):
                LogModel.add(cursor, user_id, 'pages', f'Reported page {session_id}, which an administrator had checked')
                return 'kept'
            # This waits for whoever is saving a copy, deciding or reporting. So look for copies only afterwards
            now = _now(cursor)
            if not _insert(cursor, [page], 'report', user_id, now):
                cursor.execute('SELECT state FROM removed_pages WHERE session_id = %s FOR UPDATE', (session_id,))
                return 'kept' if cursor.fetchone()['state'] == 'kept' else 'hidden'
            pages = [page, *_versions(cursor, [page]), *_copies(cursor, [page])]
            _insert(cursor, pages, 'report', user_id, now)
            LogModel.add(cursor, user_id, 'pages', f'Reported page {session_id}')
        _forget_titles(pages)
        return 'hidden'

    @staticmethod
    @_try_again
    def hide_by_admin(actor, ids):
        """Hide pages, or decide that reported ones stay hidden. Returns the number of pages, copies included"""
        with admin_transaction(actor) as (cursor, _):
            cursor.execute(PAGE + ' WHERE s.id IN %s ORDER BY s.id', (tuple(ids),))
            pages = list(cursor.fetchall())
            if not pages:
                return 0
            now = _now(cursor)
            _insert(cursor, pages, 'admin', actor['id'], now)
            pages += _copies(cursor, pages)
            _insert(cursor, pages, 'admin', actor['id'], now)
            known = {p['id'] for p in pages}
            versions = [p for p in _versions(cursor, pages) if p['id'] not in known]
            # Another content of the address that was checked and found harmless stays visible
            kept = _in_state(cursor, versions, 'kept')
            versions = [p for p in versions if p['id'] not in kept]
            _insert(cursor, versions, 'admin', actor['id'], now)
            pages = _unique(pages + versions)
            LogModel.add(cursor, actor['id'], 'pages', _numbers('Hid', pages))
        _forget_titles(pages)
        return len(pages)

    @staticmethod
    @_try_again
    def restore(actor, ids):
        """Make hidden pages visible again, with their copies and what was hidden together with them"""
        with admin_transaction(actor) as (cursor, _):
            cursor.execute(f"""{PAGE} JOIN removed_pages r ON r.session_id = s.id
                               WHERE s.id IN %s AND r.state = 'hidden' ORDER BY s.id""", (tuple(ids),))
            pages = list(cursor.fetchall())
            if not pages:
                return 0
            refused = _on_refused_sites(cursor, pages)
            if refused:
                raise Refused('The site of these pages is blocked or on the abuse list: ' + ', '.join(map(str, sorted(refused))),
                              code='site_blocked')
            wanted = tuple(p['id'] for p in pages)
            cursor.execute("""SELECT session_id FROM removed_pages r WHERE state = 'hidden' AND EXISTS (
                                  SELECT 1 FROM removed_pages o WHERE o.session_id IN %s AND o.hidden_at = r.hidden_at
                                  AND o.hidden_by = r.hidden_by) LIMIT %s""", (wanted, MAX_LINKED))
            together = {row['session_id'] for row in cursor.fetchall()}
            others = _copies(cursor, pages) + [p for p in _versions(cursor, pages) if p['id'] in together]
            others = [p for p in _unique(others) if p['id'] not in wanted]
            refused = _on_refused_sites(cursor, others)
            pages = sorted(pages + [p for p in others if p['id'] not in refused], key=lambda p: p['id'])
            changed = 0
            for page in pages:
                changed += cursor.execute(
                    """UPDATE removed_pages SET state = 'kept', url_hash = %s, body_sha256 = %s, content_sha256 = %s, decided_by = %s,
                           decided_at = NOW() WHERE session_id = %s AND state = 'hidden'""", (*_hashes(page), actor['id'], page['id']))
            LogModel.add(cursor, actor['id'], 'pages', _numbers('Restored', pages))
            return changed

    @staticmethod
    def list(states, offset, limit):
        """For administrators: never a title, an address or content. Reports that nobody has decided come first"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT r.session_id AS id, r.state, r.reason, r.host, h.username AS hidden_by, UNIX_TIMESTAMP(r.hidden_at) AS hidden_at,
                          d.username AS decided_by, UNIX_TIMESTAMP(r.decided_at) AS decided_at
                   FROM removed_pages r LEFT JOIN users h ON h.id = r.hidden_by LEFT JOIN users d ON d.id = r.decided_by
                   WHERE r.state IN %s ORDER BY (r.state = 'hidden' AND r.reason = 'report' AND r.decided_at IS NULL) DESC,
                       r.hidden_at DESC, r.session_id DESC LIMIT %s OFFSET %s""", (tuple(states), limit, offset))
            return list(cursor.fetchall())

    @staticmethod
    def count_waiting():
        """Reported pages that nobody has decided"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS n FROM removed_pages WHERE state = 'hidden' AND reason = 'report' AND decided_at IS NULL")
            return cursor.fetchone()['n']

    # ---- no way back ----

    @staticmethod
    def refuse_address(url, cursor=None):
        """Raise PageRemoved if a person removed the page at this address, or the one that this address led to"""
        if cursor is None:
            with get_db_connection() as conn, conn.cursor() as cursor:
                return RemovalModel.refuse_address(url, cursor)
        digest = url_hash(url)
        cursor.execute(
            f"""SELECT 1 FROM removed_pages WHERE url_hash = %s AND {IS_REMOVED}
                UNION ALL
                SELECT 1 FROM scrape_jobs j JOIN removed_pages r ON r.session_id = j.session_id
                WHERE j.url_hash = %s AND r.{IS_REMOVED} AND r.url_hash IS NOT NULL LIMIT 1""", (digest, digest))
        if cursor.fetchone():
            raise PageRemoved()

    @staticmethod
    def refuse_saving(cursor, user_id, page):
        """
        First step of every transaction that saves a page: ScrapeRefused if its site is blocked or a person removed the page.
        The locks stay until the page is saved, so whoever blocks or reports meanwhile waits, and then finds this page too.
        """
        # Saving locks the user anyway, but late. A report locks the user first, and the two would wait for each other
        cursor.execute('SELECT id FROM users WHERE id = %s LOCK IN SHARE MODE', (user_id,))
        blocklist.refuse_saving(cursor, page.host)
        url, body, content = _hashes({'final_url': page.final_url, **page.capture})
        for column, value in (('url', url), ('body', body), ('content', content)):
            name = 'url_hash' if column == 'url' else f'{column}_sha256'
            if value and cursor.execute(f"""SELECT 1 FROM removed_pages FORCE INDEX (idx_removed_{column})
                                            WHERE {name} = %s AND {IS_REMOVED} LOCK IN SHARE MODE""", (value,)):
                raise PageRemoved()

    # ---- hiding by site ----

    @staticmethod
    def hide_hosts(cursor, hosts, reason='blocked_site'):
        """
        Hide all pages of these hosts and their subdomains. Part of the transaction that blocks them, after the change of
        crawl_sites: that has waited for pages being saved, and these reads see them.
        """
        names = {host.lower().split(':')[0] for host in hosts}
        cursor.execute('SELECT DISTINCT host FROM page_captures')
        found = names | {row['host'] for row in cursor.fetchall() if any(row['host'].endswith('.' + n) for n in names)}
        hidden = _hide_known_hosts(cursor, found, reason, 'LOCK IN SHARE MODE')
        old = [p for p in _without_capture(cursor) if any(p['host'] == n or p['host'].endswith('.' + n) for n in names)]
        return hidden + _insert(cursor, old, reason, None)

    @staticmethod
    def sweep():
        """
        Hide what was missed: pages of hosts on a new list, and copies of a judged page that were saved at the same moment or
        were too many. Returns the number of pages.
        """
        hidden = 0
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT DISTINCT host FROM page_captures')
            hosts = [row['host'] for row in cursor.fetchall()]
            old = _without_capture(cursor)
        reasons = {host: blocklist.reason(host) for host in {*hosts, *(p['host'] for p in old)}}
        for code, reason in (('blocklist', 'blocklist'), ('site_blocked', 'blocked_site')):
            found = {host for host, why in reasons.items() if why == code}
            if found:
                with transaction() as conn, conn.cursor() as cursor:
                    hidden += _hide_known_hosts(cursor, found, reason)
                    hidden += _insert(cursor, [p for p in old if p['host'] in found], reason, None)
        return hidden + RemovalModel._sweep_copies()

    @staticmethod
    def _sweep_copies():
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(f"""{PAGE} JOIN removed_pages r ON r.session_id = s.id WHERE r.state = 'hidden' AND r.url_hash IS NOT NULL
                               AND GREATEST(r.hidden_at, COALESCE(r.decided_at, r.hidden_at)) > NOW() - INTERVAL 1 DAY""")
            judged = {_hashes(page): page for page in cursor.fetchall()}
        hidden = 0
        for page in judged.values():
            with transaction() as conn, conn.cursor() as cursor:
                cursor.execute('SELECT state, reason, hidden_by, hidden_at, decided_by, decided_at FROM removed_pages WHERE session_id = %s FOR UPDATE',
                               (page['id'],))
                first = cursor.fetchone()
                if not first or first['state'] != 'hidden':
                    continue  # restored a moment ago
                pages = _copies(cursor, [page], new=True) + _versions(cursor, [page], new=True)
                if pages:
                    # As if they had been found at once, so that they are restored together too
                    hidden += _insert(cursor, pages, 'report', first['hidden_by'], first['hidden_at'])
                    cursor.execute('UPDATE removed_pages SET reason = %s, decided_by = %s, decided_at = %s WHERE session_id IN %s',
                                   (first['reason'], first['decided_by'], first['decided_at'], tuple(p['id'] for p in pages)))
        _forget_titles(judged.values())
        return hidden

    @staticmethod
    def is_removed(session_id):
        with get_db_connection() as conn, conn.cursor() as cursor:
            return RemovalModel.any_removed(cursor, [session_id])

    # ---- copies in answers and cases ----

    @staticmethod
    def any_removed(cursor, ids):
        if not ids:
            return False
        cursor.execute(f'SELECT 1 FROM removed_pages WHERE session_id IN %s AND {IS_REMOVED} LIMIT 1', (tuple(ids),))
        return cursor.fetchone() is not None

    @staticmethod
    def affected_runs(cursor, ids):
        """Those of these agent tasks that used a page which is removed now"""
        return _affected(cursor, 'run_pages', 'run_id', ids)

    @staticmethod
    def affected_items(cursor, ids):
        """Those of these case entries that hold something of a page which is removed now"""
        return _affected(cursor, 'case_item_pages', 'item_id', ids)

    @staticmethod
    def pages_of_runs(cursor, ids):
        """{agent task: ids of the pages it used}"""
        result = {i: [] for i in ids}
        if ids:
            cursor.execute('SELECT run_id, session_id FROM run_pages WHERE run_id IN %s', (tuple(ids),))
            for row in cursor.fetchall():
                result[row['run_id']].append(row['session_id'])
        return result


def _affected(cursor, table, column, ids):
    if not ids:
        return set()
    cursor.execute(f"""SELECT DISTINCT p.{column} AS id FROM {table} p JOIN removed_pages r ON r.session_id = p.session_id
                       WHERE p.{column} IN %s AND r.{IS_REMOVED}""", (tuple(ids),))
    return {row['id'] for row in cursor.fetchall()}


def _state(cursor, session_id):
    cursor.execute('SELECT state FROM removed_pages WHERE session_id = %s', (session_id,))
    return (cursor.fetchone() or {}).get('state')


def _in_state(cursor, pages, state):
    if not pages:
        return set()
    cursor.execute('SELECT session_id FROM removed_pages WHERE session_id IN %s AND state = %s', (tuple(p['id'] for p in pages), state))
    return {row['session_id'] for row in cursor.fetchall()}


def _check_reports(cursor, user_id):
    # Counted from the log, because the rows of removed_pages change with each decision
    cursor.execute("""SELECT COUNT(*) AS n, UNIX_TIMESTAMP(CURDATE() + INTERVAL 1 DAY) AS reset_at, UNIX_TIMESTAMP() AS now FROM crawl_log
                      WHERE user_id = %s AND area = 'pages' AND at >= CURDATE() AND action LIKE 'Reported page %%'""", (user_id,))
    row = cursor.fetchone()
    if row['n'] >= REPORTS_PER_DAY:
        raise ReportLimit(int(row['reset_at']), max(1, int(row['reset_at'] - row['now'])))


def _hashes(page):
    """(address, body, content) by which a page is recognised, each or None"""
    body = page.get('body_sha256')
    return url_hash(page['final_url']), None if body == EMPTY else body, page.get('content_sha256')


def _content_was_checked(cursor, page):
    _, body, content = _hashes(page)
    cursor.execute("SELECT 1 FROM removed_pages WHERE state = 'kept' AND (body_sha256 = %s OR content_sha256 = %s) LIMIT 1", (body, content))
    return cursor.fetchone() is not None


def _host(page):
    if page['host']:
        return page['host']
    try:
        return (urlsplit(page['final_url']).hostname or '').lower()
    except ValueError:
        return ''


def _unique(pages):
    return list({p['id']: p for p in pages}.values())


def _now(cursor):
    cursor.execute('SELECT NOW() AS now')
    return cursor.fetchone()['now']


def _insert(cursor, pages, reason, user_id, now=None):
    """
    The rows for these pages. `report` changes no row that is there, `admin` decides all of them, and a blocked site also hides
    a page that was checked before. now: the same for all that is hidden together.
    Returns the number of new rows, more if others were changed, and 0 if nothing was.
    """
    judged = reason in ('report', 'admin')
    values = {
        'report': 'session_id = VALUES(session_id)',
        'admin': f"""reason = IF({OPEN} AND NOT (state = 'hidden' AND reason = 'report'), 'admin', reason),
                     url_hash = IF({OPEN}, VALUES(url_hash), url_hash), body_sha256 = IF({OPEN}, VALUES(body_sha256), body_sha256),
                     content_sha256 = IF({OPEN}, VALUES(content_sha256), content_sha256),
                     hidden_by = IF(state = 'kept' OR (state = 'hidden' AND hidden_by IS NULL), VALUES(hidden_by), hidden_by),
                     hidden_at = IF(state = 'kept', VALUES(hidden_at), hidden_at),
                     decided_by = IF({OPEN}, VALUES(decided_by), decided_by), decided_at = IF({OPEN}, VALUES(decided_at), decided_at),
                     state = IF(state = 'kept', 'hidden', state)""",
    }.get(reason, """reason = IF(state = 'kept', VALUES(reason), reason), url_hash = IF(state = 'kept', NULL, url_hash),
                     body_sha256 = IF(state = 'kept', NULL, body_sha256), content_sha256 = IF(state = 'kept', NULL, content_sha256),
                     hidden_by = IF(state = 'kept', NULL, hidden_by), hidden_at = IF(state = 'kept', VALUES(hidden_at), hidden_at),
                     decided_by = IF(state = 'kept', NULL, decided_by), decided_at = IF(state = 'kept', NULL, decided_at),
                     state = IF(state = 'kept', 'hidden', state)""")
    pages = sorted(_unique(pages), key=lambda p: p['id'])  # everybody locks them in the same order
    if not pages:
        return 0
    now = now or _now(cursor)
    decided = (user_id, now) if reason == 'admin' else (None, None)
    changed = 0
    for start in range(0, len(pages), CHUNK):
        cursor.executemany(
            f"""INSERT INTO removed_pages (session_id, state, reason, host, url_hash, body_sha256, content_sha256, hidden_by, hidden_at,
                                           decided_by, decided_at) VALUES (%s, 'hidden', %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE {values}""",
            [(p['id'], reason, _host(p)[:190], *(_hashes(p) if judged else (None,) * 3), user_id, now, *decided)
             for p in pages[start:start + CHUNK]])
        changed += cursor.rowcount
    return changed


def _copies(cursor, pages, new=False):
    """Other pages with the same content. new: only those without a row in removed_pages"""
    found = []
    for column, position in (('body_sha256', 1), ('content_sha256', 2)):
        wanted = {_hashes(p)[position] for p in pages} - {None}
        if wanted:
            cursor.execute(f"""{PAGE} {_ONLY_NEW if new else ''} WHERE c.{column} IN %s {'AND x.session_id IS NULL' if new else ''}
                               ORDER BY s.id DESC LIMIT %s LOCK IN SHARE MODE""", (tuple(wanted), MAX_LINKED))
            found += cursor.fetchall()
    known = {p['id'] for p in pages}
    return [p for p in _unique(found) if p['id'] not in known]


def _versions(cursor, pages, new=False):
    """Other saved versions of the same addresses"""
    known, urls = {p['id'] for p in pages}, {p['final_url'] for p in pages}
    hosts = {p['host'] for p in pages if p['host']}
    if not hosts:
        return []
    cursor.execute(f"""{PAGE} {_ONLY_NEW if new else ''} WHERE c.host IN %s AND s.final_url IN %s {'AND x.session_id IS NULL' if new else ''}
                       ORDER BY s.id DESC LIMIT %s LOCK IN SHARE MODE""", (tuple(hosts), tuple(urls), MAX_LINKED))
    # The database does not tell /a from /A
    return [p for p in cursor.fetchall() if p['id'] not in known and p['final_url'] in urls]


_ONLY_NEW = 'LEFT JOIN removed_pages x ON x.session_id = s.id'


def _hide_known_hosts(cursor, hosts, reason, lock=''):
    """hosts: exactly as in page_captures"""
    hidden, hosts = 0, sorted(hosts)
    for start in range(0, len(hosts), 500):
        cursor.execute(f"""SELECT c.session_id AS id, c.host FROM page_captures c LEFT JOIN removed_pages r ON r.session_id = c.session_id
                           WHERE c.host IN %s AND (r.session_id IS NULL OR r.state = 'kept') {lock}""", (tuple(hosts[start:start + 500]),))
        hidden += _insert(cursor, cursor.fetchall(), reason, None)
    return hidden


def _without_capture(cursor):
    """Visible pages from before page_captures existed, with their host"""
    cursor.execute("""SELECT s.id, s.final_url FROM scraping_sessions s LEFT JOIN page_captures c ON c.session_id = s.id
                      LEFT JOIN removed_pages r ON r.session_id = s.id
                      WHERE c.session_id IS NULL AND (r.session_id IS NULL OR r.state = 'kept')""")
    return [{**row, 'host': _host({**row, 'host': None})} for row in cursor.fetchall()]


def _on_refused_sites(cursor, pages):
    """Ids of pages whose site may not be opened"""
    refused = set()
    for host in sorted({_host(p) for p in pages}):
        try:
            blocklist.refuse_saving(cursor, host)
        except ScrapeRefused:
            refused.add(host)
    return {p['id'] for p in pages if _host(p) in refused}


def _forget_titles(pages):
    """
    The crawler's list of sites shows the title of the front page. After the transaction: here crawl_sites comes last, and
    saving a page locks it first.
    """
    titles = {(_host(p), p['title'][:255]) for p in pages if p['title']}
    if titles:
        with get_db_connection() as conn, conn.cursor() as cursor:
            for host, title in sorted(titles):
                cursor.execute('UPDATE crawl_sites SET title = NULL WHERE (host = %s OR host LIKE %s) AND title = %s',
                               (host, host.replace('_', '\\_') + ':%', title))


def _numbers(verb, pages):
    ids = sorted(p['id'] for p in pages)
    return f"{verb} {len(ids)} page{'' if len(ids) == 1 else 's'}: {', '.join(map(str, ids))}"
