"""
Scrapes and crawls requested in a chat.

A request is written down and shown first. Only confirm(), a click of the user, starts something, and only what was shown:
nothing of a request changes afterwards. Everything is checked when it is made and again when it is confirmed, because
rights, limits and blocked sites can change in between. Reading never writes.
"""
import json

from app.db_pool import get_db_connection, retry_deadlocks, transaction
from app.errors import LimitReached, PageRemoved, ScrapeFailed, ScrapeRefused
from app.models.crawl_model import CrawlModel
from app.models.job_model import JobModel
from app.models.limit_model import SCRAPES, LimitModel
from app.models.log_model import LogModel
from app.models.removal_model import RemovalModel
from app.models.settings_model import Refused, SettingsModel, admin_transaction, lock_user
from app.utils.blocklist import blocklist
from app.utils.chat_commands import read_address
from app.utils.crawl_rules import host_of
from app.utils.url_utils import url_hash

DRAFT_HOURS, WAITING_DAYS, KEEP_EXPIRED_DAYS = 24, 14, 7
MAX_OPEN = {'crawl': 10, 'scrape': 50}  # per user, not confirmed or not decided yet
DEFAULT_PAGES, DEFAULT_DEPTH = 100, 2  # as for a site that an administrator adds
USER_DEPTH = 2
ADMIN_PAGES, ADMIN_DEPTH = 10000, 10  # the range of the Crawler page
MAX_HOST = 190  # crawl_sites.host
SHOWN_REQUESTS, SHOWN_PAGES, SHOWN_DECISIONS = 100, 20, 20

NOT_FOUND = 'Request not found'  # the same for one of somebody else
SITE_CLOSED = 'An administrator has paused or blocked this site. Ask them if you need it'
EXPIRED = 'This request has expired. Nothing was opened'
OPEN = "status IN ('draft', 'waiting')"
IS_EXPIRED = f'({OPEN} AND expires_at <= NOW())'  # a lock is held where it matters, so it cannot expire half way
OFF = {
    'scrape': ('Scraping from the chat is switched off here. Use the page Saved pages',
               'Only administrators can scrape from the chat here. Use the page Saved pages'),
    'crawl': ('Crawl requests are switched off here', 'Only administrators can start a crawl here')}


class RequestModel:

    # ---- for the user. Every method checks the owner ----

    @staticmethod
    def offered(user_id):
        """What the form in the chat may offer"""
        settings = SettingsModel.get()
        with get_db_connection() as conn, conn.cursor() as cursor:
            is_admin = _is_admin(cursor, user_id)
        return {**{kind: _problem(settings, kind, is_admin) is None for kind in OFF}, 'needs_approval': not is_admin,
                'max_pages': ADMIN_PAGES if is_admin else settings['chat_crawl_pages'], 'max_depth': ADMIN_DEPTH if is_admin else USER_DEPTH}

    @staticmethod
    def create(user_id, kind, url, chat_id=None, pages=None, depth=None, run_id=None):
        """
        Write a request down. Returns (chat id, request id). Without a chat id it gets a new chat.

        url: any text; what read_address() makes of it is stored. run_id: the answer whose button was used. Raises Refused,
        ScrapeFailed or LimitReached.
        """
        url = read_address(url)
        if kind == 'crawl' and len(host_of(url)) > MAX_HOST:
            raise ScrapeFailed('The URL is not valid')
        _refuse_site(kind, url)
        return RequestModel._create(user_id, kind, url, chat_id, pages, depth, run_id)

    @staticmethod
    @retry_deadlocks
    def _create(user_id, kind, url, chat_id, pages, depth, run_id):
        with transaction() as conn, conn.cursor() as cursor:
            user = lock_user(cursor, user_id)  # the counts below stay right
            settings = _check(cursor, user, kind, url)
            if run_id is not None:
                chat_id = _chat_of_answer(cursor, user_id, run_id, kind, url)
            if kind == 'scrape' and not JobModel.find_active(cursor, user_id, url):
                LimitModel.check_scrape(cursor, user_id)
            cursor.execute(f'SELECT COUNT(*) AS n FROM chat_requests WHERE user_id = %s AND kind = %s AND {OPEN} AND expires_at > NOW()',
                           (user_id, kind))
            if cursor.fetchone()['n'] >= MAX_OPEN[kind]:
                raise Refused('You have 10 open crawl requests. Withdraw one, or wait for a decision' if kind == 'crawl'
                              else f'You have {MAX_OPEN[kind]} scrapes that you did not confirm. Confirm or cancel some of them', 429, 'too_many_requests')
            asked = pages
            if kind == 'crawl':
                most_pages, most_depth = _most(settings, user)
                pages = min(pages or DEFAULT_PAGES, most_pages)
                depth = min(DEFAULT_DEPTH if depth is None else depth, most_depth)

            if chat_id is None:
                cursor.execute('INSERT INTO chats (user_id, title, created_at, updated_at) VALUES (%s, %s, NOW(), NOW())',
                               (user_id, f'{kind.capitalize()} {host_of(url)}'[:80]))
                chat_id = cursor.lastrowid
            elif cursor.execute('SELECT id FROM chats WHERE id = %s AND user_id = %s FOR UPDATE', (chat_id, user_id)):
                cursor.execute('UPDATE chats SET updated_at = NOW() WHERE id = %s', (chat_id,))
            else:
                raise Refused('Chat not found', 404)
            cursor.execute(
                f"""INSERT INTO chat_requests (chat_id, user_id, kind, url, url_hash, origin, run_id, asked_pages, max_pages, max_depth,
                                               created_at, expires_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW() + INTERVAL {DRAFT_HOURS} HOUR)""",
                (chat_id, user_id, kind, url, url_hash(url), 'typed' if run_id is None else 'answer', run_id, asked, pages, depth))
            return chat_id, cursor.lastrowid

    @staticmethod
    def confirm(user_id, request_id):
        """
        The click of the user. Starts the scrape, or the crawl of an administrator; sends the crawl of a user to them.

        Doing it again changes nothing, so a double click or a lost answer starts one job. If it is refused, the request
        stays as it is and can be confirmed later. Raises Refused, ScrapeFailed, LimitReached or QueueFull.
        """
        request = _read(user_id, request_id)
        if request['status'] == 'draft' and not request['expired']:
            _refuse_site(request['kind'], request['url'])
        RequestModel._confirm(user_id, request_id)

    @staticmethod
    @retry_deadlocks
    def _confirm(user_id, request_id):
        with transaction() as conn, conn.cursor() as cursor:
            user = lock_user(cursor, user_id)
            request = _lock(cursor, request_id, user_id)
            if request['status'] != 'draft':
                return
            if request['expired']:
                raise Refused(EXPIRED, 410, 'expired')
            settings = _check(cursor, user, request['kind'], request['url'])
            if request['run_id'] and RemovalModel.affected_runs(cursor, [request['run_id']]):
                raise PageRemoved()
            if request['kind'] == 'scrape':
                running = JobModel.find_active(cursor, user_id, request['url'])
                # The job and the request are saved together: after a crash there are both or none
                job_id = running or JobModel.create(user_id, request['url'], cursor=cursor)
                _change(cursor, request_id, "status = 'approved', job_id = %s, started_job = %s", (job_id, not running))
                return
            most_pages, most_depth = _most(settings, user)
            if request['max_pages'] > most_pages or request['max_depth'] > most_depth:
                raise Refused(f"At most {most_pages} pages and {most_depth} links deep are allowed now, but this request is for "
                              f"{request['max_pages']} and {request['max_depth']}. Make a new request", 409, 'limit_lowered')
            if user['role'] == 'admin':
                _approve(cursor, user_id, request, request['max_pages'], request['max_depth'])
            else:
                _change(cursor, request_id, f"status = 'waiting', expires_at = NOW() + INTERVAL {WAITING_DAYS} DAY")

    @staticmethod
    @retry_deadlocks
    def cancel(user_id, request_id):
        """
        Withdraw a request, or stop the scrape that it started. Returns the id of the job that was stopped, or None.
        What has ended already stays as it is.
        """
        with transaction() as conn, conn.cursor() as cursor:
            lock_user(cursor, user_id)
            request = _lock(cursor, request_id, user_id)
            stopped = None
            if request['status'] == 'approved':
                if request['kind'] == 'crawl':
                    raise Refused('Only an administrator can pause the crawl')
                if request['started_job']:
                    if not JobModel.cancel(request['job_id'], user_id, cursor):
                        return None
                    stopped = request['job_id']
                elif JobModel.find_active(cursor, user_id, request['url']) != request['job_id']:
                    return None
            elif request['status'] not in ('draft', 'waiting') or request['expired']:
                return None
            cursor.execute("UPDATE chat_requests SET status = 'cancelled' WHERE id = %s", (request_id,))
            return stopped

    @staticmethod
    def get(user_id, request_id):
        """One request as the page shows it, or None"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            return next(iter(_views(cursor, user_id, 'r.id = %s', request_id)), None)

    @staticmethod
    def of_chat(cursor, user_id, chat_id):
        """The newest requests of a chat, oldest first"""
        return _views(cursor, user_id, 'r.chat_id = %s', chat_id)

    @staticmethod
    def new_decisions(user_id):
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT r.id, r.chat_id, r.url, r.status, s.host FROM chat_requests r LEFT JOIN crawl_sites s ON s.id = r.site_id
                   WHERE r.user_id = %s AND r.status IN ('approved', 'declined') AND r.decision_seen = 0 ORDER BY r.id DESC LIMIT %s""",
                (user_id, SHOWN_DECISIONS))
            return [{'id': r['id'], 'chat_id': r['chat_id'], 'host': r['host'] or host_of(r['url']) or None, 'status': r['status']}
                    for r in cursor.fetchall()]

    @staticmethod
    def mark_seen(user_id, ids):
        """Ids of other users, or without a decision, change nothing"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("UPDATE chat_requests SET decision_seen = 1 WHERE id IN %s AND user_id = %s AND status IN ('approved', 'declined')",
                           (tuple(ids), user_id))

    # ---- for administrators: only confirmed crawl requests, and nothing about the chat ----

    @staticmethod
    def count_waiting():
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS n FROM chat_requests WHERE status = 'waiting' AND expires_at > NOW()")
            return cursor.fetchone()['n']

    @staticmethod
    def crawler_on():
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT enabled FROM crawler_settings WHERE id = 1')
            return bool(cursor.fetchone()['enabled'])

    @staticmethod
    def waiting(limit=100):
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT r.id, u.username AS user, r.url, r.max_pages, r.max_depth, UNIX_TIMESTAMP(r.confirmed_at) AS confirmed_at,
                          UNIX_TIMESTAMP(r.expires_at) AS expires_at
                   FROM chat_requests r JOIN users u ON u.id = r.user_id
                   WHERE r.status = 'waiting' AND r.expires_at > NOW() ORDER BY r.id LIMIT %s""", (limit,))
            rows = list(cursor.fetchall())
            for row in rows:
                row['host'] = host_of(row['url'])
            states = CrawlModel.states(cursor, [row['host'] for row in rows])
        return [{**row, 'site_status': states.get(row['host'])} for row in rows]

    @staticmethod
    def decide(actor, request_id, approve, note=None, pages=None, depth=None):
        """pages, depth: other numbers than the user asked for. Raises Refused or ScrapeFailed"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT url FROM chat_requests WHERE id = %s AND status = 'waiting' AND expires_at > NOW()", (request_id,))
            request = cursor.fetchone()
        if request and approve:
            _refuse_site('crawl', request['url'])
        inactive = RequestModel._decide(actor, request_id, approve, (note or '').strip() or None, pages, depth)
        if inactive:
            raise Refused(f'{inactive} is deactivated, so the request was declined', 409, 'user_inactive')

    @staticmethod
    @retry_deadlocks
    def _decide(actor, request_id, approve, note, pages, depth):
        """Returns the name of the requester if the request was declined because the account is not active"""
        with admin_transaction(actor) as (cursor, settings):
            # Users are locked before requests everywhere, so this one is read first. It never changes
            cursor.execute("SELECT user_id FROM chat_requests WHERE id = %s AND kind = 'crawl' AND confirmed_at IS NOT NULL", (request_id,))
            request = cursor.fetchone()
            if not request:
                raise Refused(NOT_FOUND, 404)
            user = lock_user(cursor, request['user_id'])
            request = _lock(cursor, request_id, request['user_id'])
            if request['status'] != 'waiting':
                raise Refused('This request was withdrawn' if request['status'] == 'cancelled' else 'This request was decided already')
            if request['expired']:
                raise Refused('This request has expired', 410, 'expired')
            name, host = user['username'] if user else 'The user', host_of(request['url'])
            inactive = not user or not user['is_active']
            if approve and not inactive:
                if pages is None and request['max_pages'] > settings['chat_crawl_pages']:
                    raise Refused(f"At most {settings['chat_crawl_pages']} pages are allowed now, but this request is for {request['max_pages']}. "
                                  'Enter the number of pages to approve it', 409, 'limit_lowered')
                RemovalModel.refuse_address(request['url'], cursor)
                _approve(cursor, actor['id'], request, request['max_pages'] if pages is None else pages,
                         request['max_depth'] if depth is None else depth, note, seen=False)
            else:
                cursor.execute("""UPDATE chat_requests SET status = 'declined', decided_by = %s, decided_at = NOW(), note = %s, decision_seen = 0
                                  WHERE id = %s""", (actor['id'], note, request_id))
            LogModel.add(cursor, actor['id'], 'crawler', f"{'Approved' if approve and not inactive else 'Declined'} the crawl request of {name} for {host}")
            return name if approve and inactive else None

    # ---- used by the maintenance thread ----

    @staticmethod
    def delete_expired():
        with get_db_connection() as conn, conn.cursor() as cursor:
            # Read first and then deleted by id, so that nobody who makes a request has to wait
            cursor.execute(f'SELECT id FROM chat_requests WHERE {OPEN} AND expires_at < NOW() - INTERVAL {KEEP_EXPIRED_DAYS} DAY LIMIT 1000')
            ids = [row['id'] for row in cursor.fetchall()]
            return cursor.execute('DELETE FROM chat_requests WHERE id IN %s', (tuple(ids),)) if ids else 0


# ---- checks ----

def _problem(settings, kind, is_admin):
    """Why this installation does not allow it, or None"""
    allowed = settings[f'chat_{kind}']
    if allowed == 'off':
        return OFF[kind][0]
    return OFF[kind][1] if allowed == 'admins' and not is_admin else None


def _check(cursor, user, kind, url):
    """What must hold when a request is made and when it is confirmed. The caller locked the user. Returns the settings"""
    if not user or not user['is_active']:
        raise Refused('This account is not active', 403)
    # Not SettingsModel.get(), which may be some seconds old
    cursor.execute('SELECT chat_scrape, chat_crawl, chat_crawl_pages FROM install_settings WHERE id = 1')
    settings = cursor.fetchone()
    problem = _problem(settings, kind, user['role'] == 'admin')
    if problem:
        raise Refused(problem, 403, 'not_offered')
    RemovalModel.refuse_address(url, cursor)
    if kind == 'crawl':
        limits = LimitModel.effective(cursor, user['id'])
        for name in SCRAPES:
            if limits[name] == 0:  # who may not open any page cannot get around it with a crawl
                raise LimitReached(name, 0, 0)
        if CrawlModel.states(cursor, [host_of(url)]).get(host_of(url)) in ('paused', 'blocked'):
            raise Refused(SITE_CLOSED, 409, 'site_closed')
    return settings


def _refuse_site(kind, url):
    """Outside the transactions, because it can read the whole list again. The worker and the crawler ask before every request"""
    try:
        blocklist.refuse(url)
    except ScrapeRefused as e:
        if kind == 'crawl' and e.code == 'site_blocked':
            raise Refused(SITE_CLOSED, 409, 'site_closed') from None
        raise


def _most(settings, user):
    return (ADMIN_PAGES, ADMIN_DEPTH) if user['role'] == 'admin' else (settings['chat_crawl_pages'], USER_DEPTH)


def _chat_of_answer(cursor, user_id, run_id, kind, url):
    """
    The chat of an answer that offered to scrape this address. A page can have steered the answer, so such an address is only
    good for one page, and the request says where it comes from.
    """
    cursor.execute("""SELECT chat_id, output FROM agent_runs
                      WHERE id = %s AND requested_by = %s AND chat_id IS NOT NULL AND status = 'answered'""", (run_id, user_id))
    run = cursor.fetchone()
    if not run:
        raise Refused('Answer not found', 404)
    if RemovalModel.affected_runs(cursor, [run_id]):
        raise PageRemoved()
    actions = json.loads(run['output'] or '{}').get('actions') or []
    if kind != 'scrape' or not any(a['type'] == 'scrape' and a['value'] == url for a in actions):
        raise Refused('This answer does not offer that', 400)
    return run['chat_id']


# ---- rows ----

def _read(user_id, request_id):
    with get_db_connection() as conn, conn.cursor() as cursor:
        return _find(cursor, request_id, user_id)


def _lock(cursor, request_id, user_id):
    return _find(cursor, request_id, user_id, ' FOR UPDATE')


def _find(cursor, request_id, user_id, lock=''):
    cursor.execute(f'SELECT *, {IS_EXPIRED} AS expired FROM chat_requests WHERE id = %s AND user_id = %s{lock}', (request_id, user_id))
    request = cursor.fetchone()
    if not request:
        raise Refused(NOT_FOUND, 404)
    return request


def _change(cursor, request_id, assignments, params=()):
    cursor.execute(f'UPDATE chat_requests SET {assignments}, confirmed_at = NOW() WHERE id = %s', (*params, request_id))


def _approve(cursor, admin_id, request, pages, depth, note=None, seen=True):
    host = host_of(request['url'])
    site = CrawlModel.approve_requested(cursor, admin_id, request['url'], host, {'max_pages': pages, 'max_depth': depth})
    if site is None:
        raise Refused('This site is paused or blocked. Change that first', 409, 'site_closed')
    site_id, kept = site
    cursor.execute('INSERT IGNORE INTO site_users (user_id, site_id) VALUES (%s, %s)', (request['user_id'], site_id))
    cursor.execute(
        """UPDATE chat_requests SET status = 'approved', site_id = %s, kept_settings = %s, approved_pages = %s, approved_depth = %s,
               decided_by = %s, decided_at = NOW(), note = %s, decision_seen = %s, confirmed_at = COALESCE(confirmed_at, NOW()) WHERE id = %s""",
        (site_id, kept, None if kept else pages, None if kept else depth, admin_id, note, seen, request['id']))


# ---- what the page shows ----

def _is_admin(cursor, user_id):
    cursor.execute('SELECT r.name FROM users u JOIN roles r ON r.id = u.role_id WHERE u.id = %s', (user_id,))
    return (cursor.fetchone() or {}).get('name') == 'admin'


def _views(cursor, user_id, where, value):
    cursor.execute(
        f"""SELECT r.id, r.kind, r.url, r.origin, r.run_id, r.asked_pages, r.max_pages, r.max_depth, r.job_id, r.started_job, r.site_id,
                   r.kept_settings, r.approved_pages, r.approved_depth, r.note, r.decision_seen, d.username AS decided_by,
                   IF({IS_EXPIRED}, 'expired', r.status) AS status, r.status AS saved_status, r.chat_id,
                   UNIX_TIMESTAMP(r.created_at) AS created_at, UNIX_TIMESTAMP(r.confirmed_at) AS confirmed_at,
                   UNIX_TIMESTAMP(r.expires_at) AS expires_at, UNIX_TIMESTAMP(r.decided_at) AS decided_at
            FROM chat_requests r LEFT JOIN users d ON d.id = r.decided_by
            WHERE {where} AND r.user_id = %s ORDER BY r.id DESC LIMIT %s""", (value, user_id, SHOWN_REQUESTS))
    rows = list(reversed(cursor.fetchall()))
    if not rows:
        return []
    is_admin = _is_admin(cursor, user_id)
    jobs = _jobs(cursor, [row['job_id'] for row in rows if row['job_id']])
    sites = {site_id: _site(cursor, user_id, site_id) for site_id in {row['site_id'] for row in rows if row['site_id']}}
    states = CrawlModel.states(cursor, [host_of(r['url']) for r in rows if r['kind'] == 'crawl' and r['url']]) if is_admin else {}
    removed = RemovalModel.affected_runs(cursor, [row['run_id'] for row in rows if row['run_id']])
    cursor.execute('SELECT enabled FROM crawler_settings WHERE id = 1')
    crawler_on = bool(cursor.fetchone()['enabled'])
    for row in rows:
        # Taken from an answer that nobody may see now, so its address is not shown either, unless it became a scrape of the user
        gone = not row['url'] or (row['run_id'] in removed and row['saved_status'] != 'approved')
        site, host = sites.get(row.pop('site_id')), None if gone else host_of(row['url'])
        started, job_id = row.pop('started_job'), row.pop('job_id')
        row.update(url=None if gone else row['url'], host=host or (site or {}).get('host'), removed=gone, kept_settings=bool(row['kept_settings']),
                   decision_seen=bool(row['decision_seen']), already_running=bool(job_id and not started),
                   job=jobs.get(job_id), site=site)
        if is_admin and row['kind'] == 'crawl':
            row.update(site_status=states.get(host), crawler_on=crawler_on)
        elif row['kind'] == 'crawl':
            row['crawl_waits'] = not crawler_on  # another name, because the page knows an administrator by the other one
        del row['saved_status'], row['run_id']
    return rows


def _jobs(cursor, ids):
    if not ids:
        return {}
    cursor.execute(
        """SELECT j.id, j.status, j.message, j.reused, s.id AS session_id, s.final_url, c.fetched_at, s.scraped_at, j.session_id AS saved_as
           FROM scrape_jobs j LEFT JOIN visible_sessions s ON s.id = j.session_id LEFT JOIN page_captures c ON c.session_id = s.id
           WHERE j.id IN %s""", (tuple(ids),))
    jobs = {}
    for job in cursor.fetchall():
        fetched, scraped, saved_as = job.pop('fetched_at'), job.pop('scraped_at'), job.pop('saved_as')
        jobs[job['id']] = {**job, 'reused': bool(job['reused']), 'removed': bool(saved_as and not job['session_id']),
                           'fetched_at': fetched.isoformat() + 'Z' if fetched else scraped}  # as in FingerprintModel.get_capture
    return jobs


def _site(cursor, user_id, site_id):
    """The progress of a crawl. Only the state if the user may not read its pages (any more)"""
    cursor.execute(
        """SELECT s.host, s.status, IF(s.failures > 0, s.last_error, NULL) AS last_error, u.user_id IS NOT NULL AS readable
           FROM crawl_sites s LEFT JOIN site_users u ON u.site_id = s.id AND u.user_id = %s WHERE s.id = %s""", (user_id, site_id))
    site = cursor.fetchone()
    if not site:
        return None
    site['readable'] = bool(site['readable'])
    if not site['readable']:
        return {**site, 'last_error': None, 'pages_saved': None, 'pages_waiting': None, 'pages': []}
    pages = """FROM crawl_pages p JOIN crawl_captures c ON c.page_id = p.id JOIN visible_sessions s ON s.id = c.session_id WHERE p.site_id = %s"""
    cursor.execute(f'SELECT COUNT(DISTINCT p.id) AS n {pages}', (site_id,))
    site['pages_saved'] = cursor.fetchone()['n']
    cursor.execute("SELECT COUNT(*) AS n FROM crawl_pages WHERE site_id = %s AND status = 'queued'", (site_id,))
    site['pages_waiting'] = cursor.fetchone()['n']
    cursor.execute(f'SELECT s.id, s.final_url, s.title {pages} ORDER BY c.session_id DESC LIMIT %s', (site_id, SHOWN_PAGES))
    site['pages'] = list(cursor.fetchall())
    return site
