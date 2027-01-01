import secrets

from app.db_pool import get_db_connection, transaction
from app.models.job_model import ClaimLost
from app.models.log_model import WHO, LogModel
from app.models.removal_model import RemovalModel
from app.models.settings_model import require_active
from app.models.site_model import SiteModel
from app.utils.blocklist import blocklist
from app.utils.crawl_rules import KnownPages
from app.utils.url_utils import url_hash

LEASE_SECONDS = 300  # longer than the slowest request with its analysis
MAX_DISCOVERED = 20000  # sites waiting for review; more are not recorded
PAUSE_AFTER_FAILURES = 10
PAGE_ATTEMPTS = 3
PAGE_REMOVED = 'This page was removed'
STATUSES = ('discovered', 'approved', 'paused', 'blocked')

IN_HOURS = """(active_from IS NULL OR active_to IS NULL OR active_from = active_to OR IF(active_from < active_to,
    HOUR(NOW()) >= active_from AND HOUR(NOW()) < active_to, HOUR(NOW()) >= active_from OR HOUR(NOW()) < active_to))"""
BELOW_LIMIT = '(requests_day IS NULL OR requests_day <> CURDATE() OR requests_today < max_requests_per_day)'


class CrawlModel:
    """
    Site directory and crawl queue in MySQL.

    A worker must claim a site before each single request. The claim checks the switch, the
    hours, the daily limit and the site's own delay in one transaction, so no crash, restart
    or second worker can make the crawler exceed them.
    """

    # ---- used by the crawler ----

    @staticmethod
    def claim():
        """Permission for one request to one site, or None"""
        token = secrets.token_hex(16)
        with transaction() as conn, conn.cursor() as cursor:
            # Settings first: every worker takes these locks in the same order
            if not cursor.execute(
                    f"""UPDATE crawler_settings
                        SET requests_today = IF(requests_day = CURDATE(), requests_today, 0) + 1, requests_day = CURDATE()
                        WHERE id = 1 AND enabled = 1 AND {IN_HOURS} AND {BELOW_LIMIT}"""):
                return None
            if not cursor.execute(
                    """UPDATE crawl_sites SET claim_token = %s, lease_until = NOW() + INTERVAL %s SECOND
                       WHERE status = 'approved' AND next_request_at <= NOW()
                         AND (lease_until IS NULL OR lease_until < NOW())
                       ORDER BY next_request_at LIMIT 1""", (token, LEASE_SECONDS)):
                conn.rollback()  # no request, so do not count one
                return None
            cursor.execute(
                """SELECT s.*, c.stop_terms,
                          s.robots_fetched_at IS NULL OR s.robots_fetched_at < NOW() - INTERVAL 1 DAY AS robots_due
                   FROM crawl_sites s JOIN crawler_settings c ON c.id = 1 WHERE s.claim_token = %s""", (token,))
            return cursor.fetchone()

    @staticmethod
    def next_page(site):
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT * FROM crawl_pages WHERE site_id = %s AND next_fetch_at <= NOW()
                   ORDER BY depth, id LIMIT 1""", (site['id'],))
            return cursor.fetchone()

    @staticmethod
    def known_before(site, page):
        """An older entry of this site that is the same page under another address, or None"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            return CrawlModel._known_pages(cursor, site['id'], site['all_languages'], page['id']).find(page['url'])

    @staticmethod
    def _known_pages(cursor, site_id, all_languages, before_id=None):
        """The site's pages, or those older than one of them"""
        cursor.execute("SELECT id, url, status FROM crawl_pages WHERE site_id = %s AND url <> '' ORDER BY id", (site_id,))
        known = KnownPages(all_languages=all_languages)
        for row in cursor.fetchall():
            known.learn_language(row['url'])
            if row['status'] not in ('skipped', 'failed') and (before_id is None or row['id'] < before_id):
                known.add(row['url'])
        return known

    @staticmethod
    def skip_page(page, reason):
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("UPDATE crawl_pages SET status = 'skipped', last_error = %s, next_fetch_at = NULL WHERE id = %s",
                           (reason, page['id']))

    @staticmethod
    def release(site, delay, assignments='', params=(), cursor=None):
        """Give the site back. Its next request is after `delay` seconds and when a page is due."""
        if cursor is None:
            with transaction() as conn, conn.cursor() as own_cursor:
                return CrawlModel.release(site, delay, assignments, params, own_cursor)
        if not cursor.execute(
                f"""UPDATE crawl_sites SET {assignments + ',' if assignments else ''} claim_token = NULL, lease_until = NULL,
                        next_request_at = GREATEST(NOW() + INTERVAL %s SECOND,
                                                   (SELECT MIN(next_fetch_at) FROM crawl_pages WHERE site_id = %s))
                    WHERE id = %s AND claim_token = %s AND status = 'approved'""",
                (*params, int(delay), site['id'], site['id'], site['claim_token'])):
            raise ClaimLost(site['host'])

    @staticmethod
    def drop_claim(site):
        """After the site was paused or blocked during a request"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute('UPDATE crawl_sites SET claim_token = NULL, lease_until = NULL WHERE claim_token = %s',
                           (site['claim_token'],))

    @staticmethod
    def save_robots(site, text, delay):
        CrawlModel.release(site, delay, 'robots_txt = %s, robots_fetched_at = NOW()', (text,))

    @staticmethod
    def save_page(site, row, page, delay, links, sites):
        """
        Save a fetched page with what it links to, in one transaction.
        links: URLs on the same site. sites: (host, start URL, link text, reason to block or None).
        May raise ScrapeRefused. Returns the session id, or None if nothing was saved: the page has not changed since the last
        visit, or the site shows the same page under another address.
        """
        # Who approved it may have been deleted since the claim. Not in the transaction: its first read must be one that waits
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT approved_by FROM crawl_sites WHERE id = %s', (site['id'],))
            owner = cursor.fetchone()['approved_by']
        with transaction() as conn, conn.cursor() as cursor:
            RemovalModel.refuse_saving(cursor, owner, page)
            CrawlModel.release(site, 0, 'failures = 0, last_error = NULL, last_success_at = NOW()'
                               + (', title = LEFT(%s, 255)' if row['depth'] == 0 else ''),
                               (page.title,) if row['depth'] == 0 else (), cursor)

            session_id, status, note = None, 'done', None
            original = CrawlModel._find_same_content(cursor, row, page)
            if original and original['url'] == page.final_url:
                pass  # a user scraped this page already: use that session
            elif original:
                status, note = 'duplicate', f"Same page as {original['url']}"[:255]
                links = []  # the original has the same ones
            elif not CrawlModel._is_unchanged(cursor, row, page):
                session_id = SiteModel.insert_session(cursor, owner, None, row['url'], page)
                cursor.execute('INSERT INTO crawl_captures (session_id, page_id) VALUES (%s, %s)', (session_id, row['id']))
            cursor.execute(
                """UPDATE crawl_pages SET status = %s, attempts = 0, last_error = %s, fetched_at = NOW(),
                       last_sha256 = %s, last_session_id = COALESCE(%s, last_session_id),
                       next_fetch_at = IF(%s > 0, NOW() + INTERVAL %s HOUR, NULL) WHERE id = %s""",
                (status, note, page.capture['body_sha256'], original['session_id'] if original else session_id, site['recrawl_hours'], site['recrawl_hours'], row['id']))

            if row['depth'] < site['max_depth']:
                cursor.execute("SELECT COUNT(*) AS n FROM crawl_pages WHERE site_id = %s AND status <> 'skipped'", (site['id'],))
                room = max(site['max_pages'] - cursor.fetchone()['n'], 0)
                CrawlModel._add_pages(cursor, site['id'], links, row['depth'] + 1, room, site['all_languages'])
            CrawlModel._add_discovered(cursor, site['id'], sites)

            # Again, now that the new pages exist
            cursor.execute(
                """UPDATE crawl_sites SET next_request_at = GREATEST(NOW() + INTERVAL %s SECOND,
                       (SELECT MIN(next_fetch_at) FROM crawl_pages WHERE site_id = %s)) WHERE id = %s""",
                (int(delay), site['id'], site['id']))
        if any(blocked for *_, blocked in sites):
            blocklist.forget()
        return session_id

    @staticmethod
    def _find_same_content(cursor, row, page):
        """A saved page of this site with the same content: from another address, or scraped by a user"""
        cursor.execute(
            """SELECT c.session_id, s.final_url AS url FROM page_captures c
               JOIN visible_sessions s ON s.id = c.session_id
               LEFT JOIN crawl_captures k ON k.session_id = c.session_id
               WHERE c.host = %s AND (c.body_sha256 = %s OR c.content_sha256 = %s)
                 AND (k.page_id IS NULL OR k.page_id <> %s) ORDER BY s.final_url = %s DESC, c.session_id LIMIT 1""",
            (page.host, page.capture['body_sha256'], page.capture['content_sha256'], row['id'], page.final_url))
        return cursor.fetchone()

    @staticmethod
    def _is_unchanged(cursor, row, page):
        if page.capture['body_sha256'] == row['last_sha256']:
            return True
        cursor.execute('SELECT content_sha256 FROM page_captures WHERE session_id = %s', (row['last_session_id'],))
        last = cursor.fetchone()
        return bool(last and last['content_sha256'] and last['content_sha256'] == page.capture['content_sha256'])

    @staticmethod
    def _add_pages(cursor, site_id, urls, depth, room, all_languages=False):
        if urls and room and depth:  # what an admin entered (depth 0) is always taken
            known = CrawlModel._known_pages(cursor, site_id, all_languages)
            # A language menu must be recognised before its first link is added
            for url in urls:
                known.learn_language(url)
            new = []
            for url in urls:
                if not known.find(url):
                    known.add(url)
                    new.append(url)
            urls = new
        hashes = {url_hash(url): url for url in urls}
        if not hashes or not room:
            return
        cursor.execute('SELECT url_hash FROM crawl_pages WHERE url_hash IN %s', (tuple(hashes),))
        known = {row['url_hash'] for row in cursor.fetchall()}
        cursor.executemany(
            """INSERT IGNORE INTO crawl_pages (site_id, url, url_hash, depth, next_fetch_at)
               VALUES (%s, %s, %s, %s, NOW())""",
            [(site_id, url, h, depth) for h, url in hashes.items() if h not in known][:room])

    @staticmethod
    def _add_discovered(cursor, from_site_id, sites):
        sites = [s for s in sites if not blocklist.has(s[0])]  # not even their address is kept
        blocked = [s[0] for s in sites if s[3]]
        if not sites:
            return
        cursor.execute("SELECT COUNT(*) AS n FROM crawl_sites WHERE status = 'discovered'")
        if cursor.fetchone()['n'] < MAX_DISCOVERED:
            cursor.executemany(
                """INSERT IGNORE INTO crawl_sites (host, start_url, link_text, status, status_reason, created_at)
                   VALUES (%s, %s, LEFT(%s, 255), %s, %s, NOW())""",
                [(host, url, None if block else text, 'blocked' if block else 'discovered', block)
                 for host, url, text, block in sorted(sites, key=lambda s: s[0])])
        if blocked:  # not those that were in the list already, whatever their state
            cursor.execute("SELECT host FROM crawl_sites WHERE host IN %s AND status = 'blocked'", (tuple(blocked),))
            RemovalModel.hide_hosts(cursor, [row['host'] for row in cursor.fetchall()])
        cursor.execute('SELECT id FROM crawl_sites WHERE host IN %s AND id <> %s ORDER BY id',
                       (tuple(s[0] for s in sites), from_site_id))
        for row in cursor.fetchall():
            if cursor.execute('INSERT IGNORE INTO crawl_links VALUES (%s, %s, NOW())', (from_site_id, row['id'])):
                cursor.execute('UPDATE crawl_sites SET linked_from = linked_from + 1 WHERE id = %s', (row['id'],))

    @staticmethod
    def page_failed(site, row, message, delay, retry, site_failed):
        """site_failed: the site is down or wants us to go away, so back off from all of it"""
        with transaction() as conn, conn.cursor() as cursor:
            retry = retry and row['attempts'] + 1 < PAGE_ATTEMPTS
            cursor.execute(
                """UPDATE crawl_pages SET status = %s, attempts = attempts + 1, last_error = LEFT(%s, 255), fetched_at = NOW(),
                       next_fetch_at = CASE WHEN %s THEN NOW() + INTERVAL 5 MINUTE
                                            WHEN %s > 0 THEN NOW() + INTERVAL %s HOUR END WHERE id = %s""",
                ('queued' if retry else 'failed', message, retry, site['recrawl_hours'], site['recrawl_hours'], row['id']))
            CrawlModel._site_result(cursor, site, message, delay, site_failed)

    @staticmethod
    def page_redirected(site, row, message, delay, sites):
        """The page leads to another site. Record that one for review instead of following."""
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute(
                """UPDATE crawl_pages SET status = 'skipped', last_error = LEFT(%s, 255), fetched_at = NOW(),
                       next_fetch_at = NULL WHERE id = %s""", (message, row['id']))
            CrawlModel._add_discovered(cursor, site['id'], sites)
            CrawlModel._site_result(cursor, site, message, delay, False)
        if any(blocked for *_, blocked in sites):
            blocklist.forget()

    @staticmethod
    def page_removed(site, row, delay):
        """A person removed this page, or one with the same content. It says nothing about the rest of the site"""
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute("""UPDATE crawl_pages SET status = 'skipped', last_error = %s, fetched_at = NOW(), next_fetch_at = NULL
                              WHERE id = %s""", (PAGE_REMOVED, row['id']))
            CrawlModel._site_result(cursor, site, None, delay, False)

    @staticmethod
    def robots_failed(site, message, delay):
        with transaction() as conn, conn.cursor() as cursor:
            CrawlModel._site_result(cursor, site, message, delay, True)

    @staticmethod
    def _site_result(cursor, site, message, delay, failed):
        failures = site['failures'] + 1 if failed else 0
        CrawlModel.release(site, delay, 'failures = %s, last_error = LEFT(%s, 255)', (failures, message), cursor)
        if failures >= PAUSE_AFTER_FAILURES:
            reason = f'Paused after {failures} failures in a row'
            cursor.execute("UPDATE crawl_sites SET status = 'paused', status_reason = %s WHERE id = %s", (reason, site['id']))
            CrawlModel._log(cursor, None, f"{site['host']}: {reason}")

    @staticmethod
    def slow_down(site):
        """The site said it is overloaded. An admin can set the delay back."""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute('UPDATE crawl_sites SET delay_seconds = LEAST(delay_seconds * 2, 3600) WHERE id = %s', (site['id'],))

    @staticmethod
    def block(site, reason):
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute(
                """UPDATE crawl_sites SET status = 'blocked', status_reason = %s, title = NULL, link_text = NULL,
                       claim_token = NULL, lease_until = NULL WHERE id = %s""", (reason, site['id']))
            cursor.execute('DELETE FROM site_users WHERE site_id = %s', (site['id'],))
            RemovalModel.hide_hosts(cursor, [site['host']])
            CrawlModel._log(cursor, None, f"{site['host']}: blocked. {reason}")
        blocklist.forget()

    # ---- used by the admin panel ----

    @staticmethod
    def _log(cursor, user_id, action):
        LogModel.add(cursor, user_id, 'crawler', action)

    @staticmethod
    def count_paused_by_failures():
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("""SELECT COUNT(*) AS n FROM crawl_sites
                              WHERE status = 'paused' AND status_reason LIKE 'Paused after%'""")
            return cursor.fetchone()['n']

    @staticmethod
    def overview():
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                f"""SELECT enabled, active_from, active_to, max_requests_per_day, stop_terms, {IN_HOURS} AS in_hours,
                           {BELOW_LIMIT} AS below_limit, IF(requests_day = CURDATE(), requests_today, 0) AS requests_today,
                           DATE_FORMAT(NOW(), '%H:%i') AS server_time FROM crawler_settings WHERE id = 1""")
            settings = cursor.fetchone()
            cursor.execute('SELECT status, COUNT(*) AS n FROM crawl_sites GROUP BY status')
            sites = {**dict.fromkeys(STATUSES, 0), **{r['status']: r['n'] for r in cursor.fetchall()}}
            cursor.execute(
                """SELECT host FROM crawl_sites WHERE claim_token IS NOT NULL AND lease_until > NOW() ORDER BY host""")
            active = [r['host'] for r in cursor.fetchall()]
            cursor.execute(
                """SELECT COUNT(*) AS n, UNIX_TIMESTAMP(MIN(next_request_at)) AS at FROM crawl_sites
                   WHERE status = 'approved' AND next_request_at IS NOT NULL""")
            waiting = cursor.fetchone()
            cursor.execute(
                f"""SELECT UNIX_TIMESTAMP(l.at) AS at, {WHO} AS who, l.action
                    FROM crawl_log l WHERE l.area = 'crawler' ORDER BY l.id DESC LIMIT 20""")
            log = list(cursor.fetchall())
        for name in ('enabled', 'in_hours', 'below_limit'):
            settings[name] = bool(settings[name])
        state = ('stopped' if not settings['enabled'] else 'outside_hours' if not settings.pop('in_hours')
                 else 'daily_limit' if not settings.pop('below_limit') else 'running' if active or waiting['n'] else 'idle')
        settings.pop('in_hours', None)
        settings.pop('below_limit', None)
        return {'state': state, 'settings': settings, 'sites': sites, 'active': active,
                'next_request_at': waiting['at'], 'log': log}

    @staticmethod
    def update_settings(user_id, changes):
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute(f"UPDATE crawler_settings SET {', '.join(f'{k} = %s' for k in changes)} WHERE id = 1",
                           tuple(changes.values()))
            if 'enabled' in changes:
                CrawlModel._log(cursor, user_id, 'Started the crawler' if changes['enabled'] else 'Stopped the crawler')
            others = [f'{k} = {v}' for k, v in changes.items() if k not in ('enabled', 'stop_terms')]
            others += ['stop terms'] if 'stop_terms' in changes else []
            if others:
                CrawlModel._log(cursor, user_id, 'Changed settings: ' + ', '.join(others))

    @staticmethod
    def add_site(user_id, url, host, options):
        """Add or approve a site and queue this URL. Returns its id, or None if the site is blocked."""
        if blocklist.reason(host):
            return None
        with transaction() as conn, conn.cursor() as cursor:
            require_active(cursor, user_id)  # the pages will belong to this user
            cursor.execute("""INSERT IGNORE INTO crawl_sites (host, start_url, status, created_at)
                              VALUES (%s, %s, 'discovered', NOW())""", (host, url))
            cursor.execute('SELECT id, status FROM crawl_sites WHERE host = %s FOR UPDATE', (host,))
            site = cursor.fetchone()
            if site['status'] == 'blocked':
                return None
            if options:
                cursor.execute(f"UPDATE crawl_sites SET {', '.join(f'{k} = %s' for k in options)} WHERE id = %s",
                               (*options.values(), site['id']))
            CrawlModel._add_pages(cursor, site['id'], [url], 0, 1)
            CrawlModel._set_status(cursor, user_id, [site['id']], 'approved')
            return site['id']

    @staticmethod
    def approve_requested(cursor, admin_id, url, host, options):
        """
        As add_site, for a request from a chat, which never changes what an administrator decided: a paused or blocked site
        gives None, an approved one keeps its options. Returns (id, whether it kept them).
        """
        cursor.execute("""INSERT IGNORE INTO crawl_sites (host, start_url, status, created_at)
                          VALUES (%s, %s, 'discovered', NOW())""", (host, url))
        cursor.execute('SELECT id, status FROM crawl_sites WHERE host = %s FOR UPDATE', (host,))
        site = cursor.fetchone()
        if site['status'] in ('paused', 'blocked'):
            return None
        kept = site['status'] == 'approved'
        if not kept:
            cursor.execute(f"UPDATE crawl_sites SET {', '.join(f'{k} = %s' for k in options)} WHERE id = %s", (*options.values(), site['id']))
        CrawlModel._add_pages(cursor, site['id'], [url], 0, 1)
        CrawlModel._set_status(cursor, admin_id, [site['id']], 'approved')
        return site['id'], kept

    @staticmethod
    def states(cursor, hosts):
        """{host: status} of those that are in the directory"""
        if not hosts:
            return {}
        cursor.execute('SELECT host, status FROM crawl_sites WHERE host IN %s', (tuple(hosts),))
        return {row['host']: row['status'] for row in cursor.fetchall()}

    @staticmethod
    def remove_reader(user_id, site_id, reader_id):
        """The user cannot read the crawled pages any more. False if that was so before"""
        with transaction() as conn, conn.cursor() as cursor:
            if not cursor.execute('DELETE FROM site_users WHERE site_id = %s AND user_id = %s', (site_id, reader_id)):
                return False
            cursor.execute('SELECT (SELECT host FROM crawl_sites WHERE id = %s) AS host, (SELECT username FROM users WHERE id = %s) AS reader',
                           (site_id, reader_id))
            names = cursor.fetchone()
            CrawlModel._log(cursor, user_id, f"{names['host']}: {names['reader'] or 'a deleted user'} cannot read its pages any more")
            return True

    @staticmethod
    def update_site(user_id, site_id, changes):
        """Change limits, category or notes. False if there is no such site."""
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT host FROM crawl_sites WHERE id = %s', (site_id,))
            site = cursor.fetchone()
            if not site:
                return False
            cursor.execute(f"UPDATE crawl_sites SET {', '.join(f'{k} = %s' for k in changes)} WHERE id = %s",
                           (*changes.values(), site_id))
            CrawlModel._log(cursor, user_id, f"{site['host']}: changed "
                            + ', '.join(k if k == 'notes' else f'{k} = {v}' for k, v in changes.items()))
            return True

    @staticmethod
    def crawl_again(user_id, site_id):
        """Visit all known pages of an approved site again, for example after raising its limits"""
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT host FROM crawl_sites WHERE id = %s AND status = 'approved'", (site_id,))
            site = cursor.fetchone()
            if not site:
                return False
            cursor.execute("""UPDATE crawl_pages SET status = 'queued', attempts = 0, next_fetch_at = NOW()
                              WHERE site_id = %s AND url <> ''""", (site_id,))  # empty: deleted permanently
            cursor.execute('UPDATE crawl_sites SET next_request_at = GREATEST(COALESCE(next_request_at, NOW()), NOW()) WHERE id = %s',
                           (site_id,))
            CrawlModel._log(cursor, user_id, f"{site['host']}: crawl again")
            return True

    @staticmethod
    def set_status(user_id, site_ids, status):
        with transaction() as conn, conn.cursor() as cursor:
            if status == 'approved':
                require_active(cursor, user_id)  # the pages will belong to this user
            changed = CrawlModel._set_status(cursor, user_id, site_ids, status)
        blocklist.forget()
        return changed

    @staticmethod
    def _set_status(cursor, user_id, site_ids, status):
        """The caller calls blocklist.forget() after its transaction"""
        cursor.execute('SELECT id, host, start_url FROM crawl_sites WHERE id IN %s AND status <> %s ORDER BY id FOR UPDATE',
                       (tuple(site_ids), status))
        sites = list(cursor.fetchall())
        for site in sites:
            cursor.execute('UPDATE crawl_sites SET status = %s, status_reason = NULL WHERE id = %s', (status, site['id']))
            if status == 'approved':
                CrawlModel._add_pages(cursor, site['id'], [site['start_url']], 0, 1)
                cursor.execute("""UPDATE crawl_pages SET status = 'queued', attempts = 0, next_fetch_at = NOW()
                                  WHERE site_id = %s AND status = 'failed'""", (site['id'],))
                cursor.execute('UPDATE crawl_sites SET approved_by = %s, failures = 0 WHERE id = %s', (user_id, site['id']))
            CrawlModel._log(cursor, user_id, f"{site['host']}: {status}")
        if status == 'blocked' and sites:
            cursor.execute('UPDATE crawl_sites SET title = NULL, link_text = NULL WHERE id IN %s', (tuple(s['id'] for s in sites),))
            cursor.execute('DELETE FROM site_users WHERE site_id IN %s', (tuple(s['id'] for s in sites),))
            RemovalModel.hide_hosts(cursor, [s['host'] for s in sites])
        if status == 'approved':
            # Also for a site that was approved already and got a new page. Never earlier than planned:
            # pausing and resuming must not get around the delay
            cursor.execute(
                """UPDATE crawl_sites s SET next_request_at = GREATEST(COALESCE(next_request_at, NOW()),
                       (SELECT MIN(next_fetch_at) FROM crawl_pages p WHERE p.site_id = s.id)) WHERE id IN %s""",
                (tuple(site_ids),))
        return len(sites)

    @staticmethod
    def list_sites(status, search, offset, limit):
        where, params = ['status = %s'], [status]
        if search:
            like = '%' + search.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
            where.append('(host LIKE %s OR title LIKE %s OR link_text LIKE %s OR category LIKE %s OR notes LIKE %s)')
            params += [like] * 5
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                f"""SELECT id, host, start_url, status, status_reason, title, link_text, category, priority, linked_from, failures,
                           last_error, UNIX_TIMESTAMP(last_success_at) AS last_success_at,
                           UNIX_TIMESTAMP(next_request_at) AS next_request_at,
                           (SELECT COUNT(*) FROM crawl_pages p WHERE p.site_id = s.id AND p.status = 'done') AS pages_done,
                           (SELECT COUNT(*) FROM crawl_pages p WHERE p.site_id = s.id AND p.status = 'queued') AS pages_queued
                    FROM crawl_sites s WHERE {' AND '.join(where)} ORDER BY linked_from DESC, id DESC LIMIT %s OFFSET %s""",
                (*params, limit, offset))
            return _without_blocked_names(cursor.fetchall())

    @staticmethod
    def find_site(host):
        """{id, status} or None"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT id, status FROM crawl_sites WHERE host = %s', (host,))
            return cursor.fetchone()

    @staticmethod
    def get_site(site_id):
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT id, host, start_url, status, status_reason, title, link_text, category, notes, linked_from, max_depth,
                          max_pages, delay_seconds, recrawl_hours, respect_robots, all_languages, robots_txt, failures, last_error
                   FROM crawl_sites WHERE id = %s""", (site_id,))
            site = cursor.fetchone()
            if not site:
                return None
            site['respect_robots'] = bool(site['respect_robots'])
            site['all_languages'] = bool(site['all_languages'])
            site['robots_txt'] = (site['robots_txt'] or '')[:5000]
            cursor.execute(
                """SELECT p.id, p.url, p.depth, p.status, p.last_error, UNIX_TIMESTAMP(p.fetched_at) AS fetched_at,
                          p.last_session_id AS session_id, s.final_url, s.title,
                          (SELECT COUNT(*) FROM crawl_captures c WHERE c.page_id = p.id) AS versions
                   FROM crawl_pages p LEFT JOIN visible_sessions s ON s.id = p.last_session_id
                   WHERE p.site_id = %s ORDER BY p.depth, p.id LIMIT 200""", (site_id,))
            site['pages'] = list(cursor.fetchall())
            CrawlModel._leave_out_removed(cursor, site)
            cursor.execute('SELECT u.id, u.username FROM site_users r JOIN users u ON u.id = r.user_id WHERE r.site_id = %s ORDER BY u.username',
                           (site_id,))
            site['readers'] = list(cursor.fetchall())  # who got its pages through a request in a chat
            for name, here, there in (('links_to', 'from_site_id', 'to_site_id'), ('linked_by', 'to_site_id', 'from_site_id')):
                cursor.execute(
                    f"""SELECT s.id, s.host, s.status, COALESCE(s.title, s.link_text) AS title
                        FROM crawl_links l JOIN crawl_sites s ON s.id = l.{there}
                        WHERE l.{here} = %s ORDER BY s.linked_from DESC LIMIT 100""", (site_id,))
                site[name] = _without_blocked_names(cursor.fetchall())
            return _without_blocked_names([site])[0]

    @staticmethod
    def _leave_out_removed(cursor, site):
        """The addresses of removed pages are not shown, only how many there are"""
        cursor.execute(
            """SELECT p.id, p.url FROM crawl_pages p WHERE p.site_id = %s AND ((p.status = 'skipped' AND p.last_error = %s)
                   OR EXISTS (SELECT 1 FROM removed_pages r WHERE r.session_id = p.last_session_id AND r.state <> 'kept')
                   OR EXISTS (SELECT 1 FROM removed_pages r WHERE r.url_hash = p.url_hash AND r.state <> 'kept'))""", (site['id'], PAGE_REMOVED))
        removed = {row['id']: row['url'] for row in cursor.fetchall()}
        site['removed_pages'] = len(removed)
        site['pages'] = [page for page in site['pages'] if page.pop('id') not in removed]
        starts = {url[:200] for url in removed.values() if url}  # the reason why another page was skipped is cut
        for page in site['pages']:
            if page['last_error'] and any(start in page['last_error'] for start in starts):
                page['last_error'] = 'Another address of a removed page'


def _without_blocked_names(sites):
    """What a blocked site is called is not shown. It can be a subdomain of a blocked one, without being blocked itself here"""
    for site in sites:
        if blocklist.reason(site['host']):
            site['title'] = None
            if 'link_text' in site:
                site['link_text'] = None
    return list(sites)
