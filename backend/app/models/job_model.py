import secrets

from app.config import Config
from app.db_pool import get_db_connection, retry_deadlocks, transaction
from app.errors import QueueFull
from app.models.limit_model import LimitModel
from app.models.removal_model import RemovalModel
from app.models.settings_model import require_active
from app.models.site_model import SiteModel
from app.utils.url_utils import url_hash

LEASE = f'NOW() + INTERVAL {Config.JOB_LEASE_SECONDS} SECOND'


class ClaimLost(Exception):
    """Another worker took this job over (or finished it); drop our result"""


class JobModel:
    """
    Durable scrape queue in MySQL.

    Each claim gets a new token, and every write by a worker checks it. A worker that
    stalled and lost its job therefore cannot overwrite the newer attempt.
    """

    @staticmethod
    def create(user_id, url, force_refresh=False, api_key_id=None, cursor=None):
        """
        Queue a scrape and return its id. Repeating a request that is still active returns the same job.

        Raises PageRemoved, LimitReached or QueueFull. cursor: to do it in the transaction of the caller. An API key is not needed.
        """
        if cursor is None:
            with transaction() as conn, conn.cursor() as cursor:
                return JobModel.create(user_id, url, force_refresh, api_key_id, cursor)
        digest = url_hash(url)
        # One request of a user at a time: else two could pass the limits together
        require_active(cursor, user_id)
        active = JobModel.find_active(cursor, user_id, url)
        if active:
            return active
        RemovalModel.refuse_address(url, cursor)

        LimitModel.check_scrape(cursor, user_id)
        cursor.execute("SELECT COUNT(*) AS n FROM scrape_jobs WHERE status IN ('queued', 'running')")
        if cursor.fetchone()['n'] >= Config.MAX_ACTIVE_JOBS:
            raise QueueFull()

        # Trying again answers the alert about the last failure. Reading first and then changing by id locks
        # nothing in the queue; there is hardly ever something to change
        cursor.execute(
            """SELECT id FROM scrape_jobs
               WHERE user_id = %s AND url_hash = %s AND status = 'failed' AND failure_seen = 0""", (user_id, digest))
        failed = [row['id'] for row in cursor.fetchall()]
        if failed:
            cursor.execute('UPDATE scrape_jobs SET failure_seen = 1 WHERE id IN %s', (tuple(failed),))

        job_id = secrets.token_hex(16)
        cursor.execute(
            """INSERT INTO scrape_jobs (id, user_id, api_key_id, url, url_hash, force_refresh,
                                        message, run_after, created_at, updated_at)
               VALUES (%s, %s, %s, %s, %s, %s, 'Waiting to start', NOW(), NOW(), NOW())""",
            (job_id, user_id, api_key_id, url, digest, bool(force_refresh)))
        return job_id

    @staticmethod
    @retry_deadlocks
    def add_saved(user_id, session_id, url):
        """
        Give the user a page that somebody else saved, as if their own scrape had found it. Nothing is opened, and it uses up no
        limit. False if there is no such page. They must know its address, so that nobody can try out numbers.
        """
        with transaction() as conn, conn.cursor() as cursor:
            require_active(cursor, user_id)
            # Hiding and deleting the page wait, or are found here
            if RemovalModel.any_removed(cursor, [session_id], lock=True):
                return False
            if not cursor.execute('SELECT 1 FROM visible_sessions WHERE id = %s AND final_url = %s', (session_id, url)):
                return False
            if cursor.execute("SELECT 1 FROM scrape_jobs WHERE user_id = %s AND session_id = %s AND status = 'done' LIMIT 1", (user_id, session_id)):
                return True
            cursor.execute(
                """INSERT INTO scrape_jobs (id, user_id, url, url_hash, status, message, session_id, reused, counted, run_after, created_at, updated_at)
                   VALUES (%s, %s, %s, %s, 'done', 'Added from a saved page', %s, 1, 0, NOW(), NOW(), NOW())""",
                (secrets.token_hex(16), user_id, url, url_hash(url), session_id))
            return True

    @staticmethod
    def find_active(cursor, user_id, url):
        """Id of the scrape of this address that the user is waiting for, or None"""
        cursor.execute(
            """SELECT id FROM scrape_jobs
               WHERE user_id = %s AND url_hash = %s AND status IN ('queued', 'running') LIMIT 1""", (user_id, url_hash(url)))
        return (cursor.fetchone() or {}).get('id')

    @staticmethod
    def cancel(job_id, user_id, cursor=None):
        """
        False if it has ended already. A request that is under way is not cut off, but its worker lost the claim and saves
        nothing. It is free only if nothing was sent to the site.
        """
        if cursor is None:
            with get_db_connection() as conn, conn.cursor() as cursor:
                return JobModel.cancel(job_id, user_id, cursor)
        return cursor.execute(
            """UPDATE scrape_jobs SET status = 'cancelled', message = 'Cancelled', claim_token = NULL, lease_until = NULL,
                   counted = IF(attempts = 0, 0, counted), updated_at = NOW()
               WHERE id = %s AND user_id = %s AND status IN ('queued', 'running')""", (job_id, user_id)) > 0

    @staticmethod
    def get(job_id, user_id):
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT id, url, status, message, attempts, session_id, reused
                   FROM scrape_jobs WHERE id = %s AND user_id = %s""", (job_id, user_id))
            return cursor.fetchone()

    @staticmethod
    def claim():
        """Take the oldest job that is due, or None. Safe with any number of workers."""
        token = secrets.token_hex(16)
        with get_db_connection() as conn, conn.cursor() as cursor:
            taken = cursor.execute(
                f"""UPDATE scrape_jobs
                    SET status = 'running', claim_token = %s, claimed_at = NOW(6), lease_until = {LEASE},
                        attempts = attempts + 1, updated_at = NOW()
                    WHERE status = 'queued' AND run_after <= NOW()
                    ORDER BY run_after, created_at LIMIT 1""", (token,))
            if not taken:
                return None
            cursor.execute(
                """SELECT *, TIMESTAMPDIFF(SECOND, created_at, NOW()) AS age
                   FROM scrape_jobs WHERE claim_token = %s""", (token,))
            return cursor.fetchone()

    @staticmethod
    def find_reusable(job):
        """Session id of a recent successful scrape of the same URL, by anyone, or None"""
        if job['force_refresh'] or Config.SCRAPE_REUSE_HOURS <= 0:
            return None
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                f"""SELECT j.session_id FROM scrape_jobs j
                    JOIN visible_sessions s ON s.id = j.session_id
                    WHERE j.url_hash = %s AND j.status = 'done' AND j.reused = 0
                      AND j.updated_at > NOW() - INTERVAL {Config.SCRAPE_REUSE_HOURS} HOUR
                    ORDER BY j.updated_at DESC LIMIT 1""", (job['url_hash'],))
            row = cursor.fetchone()
            return row['session_id'] if row else None

    @staticmethod
    def is_already_running(job):
        """True if an earlier claim is fetching the same URL right now"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT 1 FROM scrape_jobs
                   WHERE url_hash = %s AND status = 'running' AND lease_until > NOW() AND id <> %s
                     AND (claimed_at < %s OR (claimed_at = %s AND id < %s)) LIMIT 1""",
                (job['url_hash'], job['id'], job['claimed_at'], job['claimed_at'], job['id']))
            return cursor.fetchone() is not None

    @staticmethod
    def _update_claimed(job, assignments, params=(), cursor=None):
        sql = f"""UPDATE scrape_jobs SET {assignments}, updated_at = NOW()
                  WHERE id = %s AND claim_token = %s AND status = 'running'"""
        params = (*params, job['id'], job['claim_token'])
        if cursor:
            changed = cursor.execute(sql, params)
        else:
            with get_db_connection() as conn, conn.cursor() as own_cursor:
                changed = own_cursor.execute(sql, params)
        if not changed:
            raise ClaimLost(job['id'])

    @staticmethod
    def finish_with_page(job, page):
        """Save the page and mark the job done in one transaction: both happen or neither does. May raise ScrapeRefused"""
        with transaction() as conn, conn.cursor() as cursor:
            RemovalModel.refuse_saving(cursor, job['user_id'], page)
            # Before the page: a deleted user has no row that it could belong to
            if not cursor.execute('SELECT 1 FROM scrape_jobs WHERE id = %s AND claim_token = %s', (job['id'], job['claim_token'])):
                raise ClaimLost(job['id'])
            session_id = SiteModel.insert_session(cursor, job['user_id'], job['api_key_id'], job['url'], page)
            JobModel._update_claimed(
                job, "status = 'done', message = 'Analysis complete', session_id = %s", (session_id,), cursor)
        return session_id

    @staticmethod
    def finish_reused(job, session_id):
        JobModel._update_claimed(
            job, "status = 'done', message = 'Loaded from an earlier scrape', session_id = %s, reused = 1, counted = 0",
            (session_id,))

    @staticmethod
    def fail(job, message, counted=True):
        """counted: whether it uses up the limits of the user"""
        JobModel._update_claimed(
            job, "status = 'failed', message = %s, failure_seen = 0, counted = %s", (message[:500], bool(counted)))

    @staticmethod
    def failures(user_id, limit=20):
        """(newest failed scrapes this user has not seen, number of all of them)"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT id, url, message, UNIX_TIMESTAMP(updated_at) AS failed_at FROM scrape_jobs
                   WHERE user_id = %s AND status = 'failed' AND failure_seen = 0
                   ORDER BY updated_at DESC, id LIMIT %s""", (user_id, limit))
            jobs = list(cursor.fetchall())
            if len(jobs) < limit:
                return jobs, len(jobs)
            cursor.execute(
                """SELECT COUNT(*) AS n FROM scrape_jobs
                   WHERE user_id = %s AND status = 'failed' AND failure_seen = 0""", (user_id,))
            return jobs, cursor.fetchone()['n']

    @staticmethod
    def mark_failures_seen(user_id, ids):
        """Ids of other users' jobs, or of jobs that did not fail, change nothing"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("UPDATE scrape_jobs SET failure_seen = 1 WHERE id IN %s AND user_id = %s AND status = 'failed'",
                           (tuple(ids), user_id))

    @staticmethod
    def requeue(job, delay, message, count_attempt=True):
        JobModel._update_claimed(
            job, "status = 'queued', message = %s, run_after = NOW() + INTERVAL %s SECOND, attempts = attempts - %s",
            (message[:500], int(delay), 0 if count_attempt else 1))

    @staticmethod
    def renew_leases(tokens):
        if tokens:
            with get_db_connection() as conn, conn.cursor() as cursor:
                cursor.execute(
                    f"""UPDATE scrape_jobs SET lease_until = {LEASE}
                        WHERE status = 'running' AND claim_token IN %s""", (tuple(tokens),))

    @staticmethod
    def recover_crashed():
        """Requeue jobs whose worker died. A job that keeps killing its worker is given up."""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """UPDATE scrape_jobs
                   SET status = IF(attempts >= %s, 'failed', 'queued'),
                       message = IF(attempts >= %s, 'The scrape was interrupted too many times', 'Restarting after an interruption'),
                       failure_seen = IF(attempts >= %s, 0, failure_seen),
                       claim_token = NULL, run_after = NOW(), updated_at = NOW()
                   WHERE status = 'running' AND lease_until < NOW()""",
                (Config.JOB_MAX_ATTEMPTS,) * 3)
            return cursor.rowcount

    @staticmethod
    def stats():
        """Queue size, how long the oldest due job has waited, and results of the last 24 hours"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT status, COUNT(*) AS jobs FROM scrape_jobs
                   WHERE status IN ('queued', 'running') OR updated_at > NOW() - INTERVAL 1 DAY GROUP BY status""")
            counts = {row['status']: row['jobs'] for row in cursor.fetchall()}
            cursor.execute(
                """SELECT COALESCE(MAX(TIMESTAMPDIFF(SECOND, run_after, NOW())), 0) AS wait
                   FROM scrape_jobs WHERE status = 'queued' AND run_after <= NOW()""")
            wait = int(cursor.fetchone()['wait'])
            cursor.execute(
                """SELECT message, COUNT(*) AS jobs FROM scrape_jobs
                   WHERE status = 'failed' AND updated_at > NOW() - INTERVAL 1 DAY
                   GROUP BY message ORDER BY jobs DESC LIMIT 10""")
            return {
                'queued': counts.get('queued', 0), 'running': counts.get('running', 0),
                'done_24h': counts.get('done', 0), 'failed_24h': counts.get('failed', 0),
                'oldest_wait_seconds': wait, 'failure_reasons_24h': list(cursor.fetchall()),
            }
