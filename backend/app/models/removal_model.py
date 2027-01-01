import hashlib
from urllib.parse import urlsplit

from app.db_pool import get_db_connection, retry_deadlocks, transaction
from app.errors import PageRemoved, ScrapeRefused
from app.models.fingerprint_model import FingerprintModel
from app.models.log_model import LogModel
from app.models.settings_model import Refused, admin_transaction, require_active
from app.utils.blocklist import blocklist
from app.utils.url_utils import url_hash

REMOVED = 'This used a page that was removed'  # instead of an answer or a case entry
REPORTS_PER_DAY = 20
MAX_LINKED = 2000  # copies hidden at once; sweep() does the rest
CHUNK = 1000
VISIBLE = 'visible'  # the state of a page without a row, in the API
NOT_RESTORED = {'site_blocked': 'The site of these pages is blocked here', 'blocklist': 'The site of these pages is on the abuse list'}
EMPTY = hashlib.sha256(b'').hexdigest()  # an empty page says nothing about another empty page

# scraping_sessions and not the view: this is the one place that has to see hidden pages
PAGE = """SELECT s.id, s.final_url, s.title, c.host, c.body_sha256, c.content_sha256
          FROM scraping_sessions s LEFT JOIN page_captures c ON c.session_id = s.id"""
IS_REMOVED = "state <> 'kept'"
OPEN = "state IN ('hidden', 'kept')"  # not deleted, so it can still change


class NotConfirmed(Exception):
    """An administrator must confirm how many pages are deleted, because copies belong to them"""

    def __init__(self, pages, held):
        super().__init__(f"{pages} page{' is' if pages == 1 else 's are'} deleted permanently, copies included. Confirm this number")
        self.pages, self.held = pages, held


class ReportLimit(Exception):
    """Too many reports today"""

    def __init__(self, reset_at, wait):
        super().__init__(f'You can report {REPORTS_PER_DAY} pages a day')
        self.reset_at, self.wait = reset_at, wait


class RemovalModel:
    """
    Which saved pages nobody may see. Nothing is deleted here: a hidden page can be restored. Only delete() gives pages to
    deletion_model.py, and only for an administrator.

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
    @retry_deadlocks
    def _report(user_id, session_id):
        with transaction() as conn, conn.cursor() as cursor:
            require_active(cursor, user_id)  # so that the count below stays right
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
        forget_titles(pages)
        return 'hidden'

    @staticmethod
    @retry_deadlocks
    def hide_by_admin(actor, ids, seen=None):
        """
        Hide pages, or decide that reported ones stay hidden. Returns the number of pages, copies included. seen: {id: state}, as
        the administrator saw it (VISIBLE without a row). Refused if somebody else has decided otherwise since then.
        """
        with admin_transaction(actor) as (cursor, _):
            if seen:
                cursor.execute('SELECT session_id, state FROM removed_pages WHERE session_id IN %s ORDER BY session_id FOR UPDATE', (tuple(seen),))
                states = {row['session_id']: row['state'] for row in cursor.fetchall()}
                changed = {str(i): states.get(i, VISIBLE) for i, state in seen.items() if states.get(i, VISIBLE) != state}
                if changed:
                    raise Refused('Somebody else has decided about these pages in the meantime: ' + ', '.join(changed), code='changed', states=changed)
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
        forget_titles(pages)
        return len(pages)

    @staticmethod
    @retry_deadlocks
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
                texts = [f'{text}: ' + ', '.join(str(i) for i in sorted(refused) if refused[i] == reason)
                         for reason, text in NOT_RESTORED.items() if reason in refused.values()]
                raise Refused('. '.join(texts), code='site_blocked', reasons={str(i): reason for i, reason in refused.items()})
            others = _belonging(cursor, pages)
            refused = _on_refused_sites(cursor, others)
            pages = sorted(pages + [p for p in others if p['id'] not in refused], key=lambda p: p['id'])
            changed = 0
            for page in pages:
                changed += cursor.execute(
                    """UPDATE removed_pages SET state = 'kept', url_hash = %s, body_sha256 = %s, content_sha256 = %s, decided_by = %s,
                           decided_at = NOW() WHERE session_id = %s AND state = 'hidden'""", (*_hashes(page), actor['id'], page['id']))
            FingerprintModel.index_again(cursor, [p['id'] for p in pages])  # a deleted version may have taken their place
            LogModel.add(cursor, actor['id'], 'pages', _numbers('Restored', pages))
            return changed

    @staticmethod
    def delete(actor, ids, confirm):
        """
        Give hidden pages to deletion_model.py, with the copies and versions that restore() would bring back. Pages in a case on
        hold are never deleted: named ones are refused, and copies of them stay hidden. confirm: the number of pages, or
        NotConfirmed tells it. Returns (number of pages, those left out because of a hold).
        """
        # A copy that was saved in the moment of the decision would stay behind
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(f"""{PAGE} JOIN removed_pages r ON r.session_id = s.id
                               WHERE s.id IN %s AND r.state = 'hidden' AND r.url_hash IS NOT NULL""", (tuple(ids),))
            judged = {_hashes(page): page for page in cursor.fetchall()}
        for page in judged.values():
            while _hide_rest(page):
                pass
        return RemovalModel._delete(actor, ids, confirm)

    @staticmethod
    @retry_deadlocks
    def _delete(actor, ids, confirm):
        with admin_transaction(actor) as (cursor, _):
            cursor.execute('SELECT session_id, state FROM removed_pages WHERE session_id IN %s ORDER BY session_id FOR UPDATE', (tuple(ids),))
            states = {row['session_id']: row['state'] for row in cursor.fetchall()}
            visible = sorted(i for i in set(ids) if states.get(i, 'kept') == 'kept')
            if visible:
                raise Refused('Only hidden pages can be deleted. Not hidden: ' + ', '.join(map(str, visible)), code='not_hidden')
            named = [i for i, state in states.items() if state == 'hidden']
            if not named:
                return 0, []  # asked for before
            cursor.execute(PAGE + ' WHERE s.id IN %s', (tuple(named),))
            others = [p['id'] for p in _belonging(cursor, list(cursor.fetchall()))]
            if others:
                cursor.execute("SELECT session_id FROM removed_pages WHERE session_id IN %s AND state = 'hidden' ORDER BY session_id FOR UPDATE",
                               (tuple(others),))
                others = [row['session_id'] for row in cursor.fetchall()]
            held = held_pages(cursor, named + others, lock=True)
            if held.intersection(named):
                raise Refused('A case on hold uses these pages: ' + ', '.join(map(str, sorted(held.intersection(named)))), code='on_hold')
            pages = sorted({*named, *others} - held)
            if confirm != len(pages):
                raise NotConfirmed(len(pages), sorted(held))
            cursor.execute("""UPDATE removed_pages SET state = 'deleting', decided_by = %s, decided_at = NOW()
                              WHERE session_id IN %s AND state = 'hidden'""", (actor['id'], tuple(pages)))
            LogModel.add(cursor, actor['id'], 'pages', _numbers('Ordered the permanent deletion of', [{'id': i} for i in pages]))
            return len(pages), sorted(held)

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
            pages = list(cursor.fetchall())
            held = hold_cases(cursor, [page['id'] for page in pages])
            return [{**page, 'on_hold': page['id'] in held, 'hold_cases': held.get(page['id'], [])} for page in pages]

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
        hidden = sum(_hide_rest(page) for page in judged.values())
        forget_titles(judged.values())
        return hidden

    @staticmethod
    def is_removed(session_id):
        with get_db_connection() as conn, conn.cursor() as cursor:
            return RemovalModel.any_removed(cursor, [session_id])

    # ---- copies in answers and cases ----

    @staticmethod
    def any_removed(cursor, ids, lock=False):
        """
        lock: before content of these pages is saved, so that hiding and deleting them wait and then find it. This also counts a
        page as removed that is not there, because one that was deleted for its age has no row in removed_pages.
        """
        if not ids:
            return False
        cursor.execute(f"SELECT 1 FROM removed_pages WHERE session_id IN %s AND {IS_REMOVED} LIMIT 1{' LOCK IN SHARE MODE' if lock else ''}",
                       (tuple(sorted(ids)),))
        if cursor.fetchone():
            return True
        return lock and cursor.execute('SELECT id FROM scraping_sessions WHERE id IN %s LOCK IN SHARE MODE', (tuple(sorted(ids)),)) < len(set(ids))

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


def held_pages(cursor, ids, lock=False):
    """Those of these pages that a case on hold uses. lock: a hold that is being set is waited for, and a later one waits"""
    return set(hold_cases(cursor, ids, lock))


def hold_cases(cursor, ids, lock=False):
    """{page: numbers of the cases on hold that use it}"""
    if not ids:
        return {}
    # The hold is not in the WHERE, so that the cases without one are certainly locked too
    cursor.execute(f"""SELECT p.session_id, c.id, c.hold_at FROM case_item_pages p JOIN case_items i ON i.id = p.item_id JOIN cases c ON c.id = i.case_id
                       WHERE p.session_id IN %s{' LOCK IN SHARE MODE' if lock else ''}""", (tuple(ids),))
    found = {}
    for row in cursor.fetchall():
        if row['hold_at']:
            found.setdefault(row['session_id'], set()).add(row['id'])
    return {session_id: sorted(cases) for session_id, cases in found.items()}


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


def _belonging(cursor, pages):
    """What is decided together with these hidden pages: their copies, and the versions that were hidden at the same time by the same person"""
    if not pages:
        return []
    named = tuple(p['id'] for p in pages)
    cursor.execute("""SELECT session_id FROM removed_pages r WHERE state = 'hidden' AND EXISTS (
                          SELECT 1 FROM removed_pages o WHERE o.session_id IN %s AND o.hidden_at = r.hidden_at
                          AND o.hidden_by = r.hidden_by) LIMIT %s""", (named, MAX_LINKED))
    together = {row['session_id'] for row in cursor.fetchall()}
    others = _copies(cursor, pages) + [p for p in _versions(cursor, pages) if p['id'] in together]
    return [p for p in _unique(others) if p['id'] not in named]


@retry_deadlocks
def _hide_rest(page):
    """Hide copies and versions of a judged page that are still visible. Returns their number"""
    with transaction() as conn, conn.cursor() as cursor:
        cursor.execute('SELECT state, reason, hidden_by, hidden_at, decided_by, decided_at FROM removed_pages WHERE session_id = %s FOR UPDATE',
                       (page['id'],))
        first = cursor.fetchone()
        if not first or first['state'] != 'hidden':
            return 0  # restored a moment ago
        pages = _copies(cursor, [page], new=True) + _versions(cursor, [page], new=True)
        if not pages:
            return 0
        # As if they had been found at once, so that they are restored together too
        hidden = _insert(cursor, pages, 'report', first['hidden_by'], first['hidden_at'])
        cursor.execute('UPDATE removed_pages SET reason = %s, decided_by = %s, decided_at = %s WHERE session_id IN %s',
                       (first['reason'], first['decided_by'], first['decided_at'], tuple(p['id'] for p in pages)))
        return hidden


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
    """{id: blocklist or site_blocked} of pages whose site may not be opened"""
    refused = {}
    for host in sorted({_host(p) for p in pages}):
        try:
            blocklist.refuse_saving(cursor, host)
        except ScrapeRefused as e:
            refused[host] = e.code
    return {p['id']: refused[_host(p)] for p in pages if _host(p) in refused}


def forget_titles(pages):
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
