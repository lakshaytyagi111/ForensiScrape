from app.config import Config
from app.db_pool import get_db_connection
from app.errors import LimitReached
from app.models.log_model import LogModel
from app.models.settings_model import LIMITS, Refused, admin_transaction, limit_text, lock_user, refuse_deleting
from app.models.user_model import DELETED

DEFAULT = 'default'  # what an exception is set to, to remove it
SCRAPES = ('scrapes_per_hour', 'scrapes_per_day', 'active_scrapes')
ACTIVE_WAIT = 30  # seconds until asking again makes sense; nobody knows when a scrape ends


class LimitModel:
    """
    What each user may do: the default of the installation, or an exception for this user. None is unlimited.

    scrape_jobs and users are the only counters, so a restart or a second process changes nothing. The two checks run in
    the transaction that creates the work, after the lock on the user: simultaneous requests cannot pass together.
    """

    # ---- checks. The caller holds the lock on the user ----

    @staticmethod
    def effective(cursor, user_id):
        """{name: number or None}"""
        return _apply(_defaults(cursor), _own(cursor, user_id).get(user_id, {}))

    @staticmethod
    def check_scrape(cursor, user_id):
        """Every way to start a scrape comes through here. Raises LimitReached"""
        limits = LimitModel.effective(cursor, user_id)
        for name in SCRAPES:
            if limits[name] == 0:
                raise LimitReached(name, 0, 0)
        used = _used(cursor, user_id)[user_id]
        reached = [(name, *_reset(cursor, user_id, name, limits[name])) for name in SCRAPES
                   if limits[name] is not None and used[name] >= limits[name]]
        if reached:
            # The one that lasts longest: when it ends, the others have ended too
            name, reset_at, wait = max(reached, key=lambda r: r[1] or 0)
            raise LimitReached(name, limits[name], used[name], reset_at, wait)

    @staticmethod
    def take_question(cursor, user_id):
        """Check and count one question. Raises LimitReached"""
        name = 'questions_per_day'
        limit = LimitModel.effective(cursor, user_id)[name]
        if limit == 0:
            raise LimitReached(name, 0, 0)
        used = _used(cursor, user_id)[user_id][name]
        if limit is not None and used >= limit:
            raise LimitReached(name, limit, used, *_reset(cursor, user_id, name, limit))
        cursor.execute('UPDATE users SET questions_day = CURDATE(), questions_today = %s WHERE id = %s', (used + 1, user_id))

    # ---- shown to the user and to administrators ----

    @staticmethod
    def usage(user_id):
        """[{name, limit, used, reset_at, own}]. reset_at: when a limit that is reached frees again, if that is known"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            rows = LimitModel.usage_of_all(cursor, user_id)[user_id]
            for row in rows:
                full = row['limit'] != limit_text(None) and row['used'] >= row['limit'] > 0
                row['reset_at'] = _reset(cursor, user_id, row['name'], row['limit'])[0] if full else None
            return rows

    @staticmethod
    def usage_of_all(cursor, user_id=None):
        """{user id: [{name, limit, used, own}]}, of one user or of all. own can be sent back as it is"""
        defaults, own, result = _defaults(cursor), _own(cursor, user_id), {}
        for user, used in _used(cursor, user_id).items():
            exceptions = own.get(user, {})
            limits = _apply(defaults, exceptions)
            result[user] = [{'name': name, 'limit': limit_text(limits[name]), 'used': used[name],
                             'own': limit_text(exceptions[name]) if name in exceptions else DEFAULT} for name in LIMITS]
        return result

    @staticmethod
    def change(actor, user_id, changes):
        """changes: {name: number, None or DEFAULT}, checked by the caller. Also for the own account. Stops no running work"""
        with admin_transaction(actor) as (cursor, _):
            user = lock_user(cursor, user_id)  # so that the next scrape or question sees the change
            if not user or user['username'] == DELETED:
                raise Refused('User not found', 404)
            refuse_deleting(user)
            own = _own(cursor, user_id).get(user_id, {})
            changes = {name: value for name, value in changes.items() if own.get(name, DEFAULT) != value}
            for name, value in changes.items():
                if value == DEFAULT:
                    cursor.execute('DELETE FROM user_limits WHERE user_id = %s AND name = %s', (user_id, name))
                else:
                    cursor.execute('REPLACE INTO user_limits (user_id, name, value) VALUES (%s, %s, %s)', (user_id, name, value))
            if changes:
                LogModel.add(cursor, actor['id'], 'users', f"Changed limits of {user['username']}: " + ', '.join(
                    f'{name} = {limit_text(value)}' for name, value in changes.items()))


def _defaults(cursor):
    cursor.execute(f"SELECT {', '.join(LIMITS)} FROM install_settings WHERE id = 1")
    return cursor.fetchone()


def _own(cursor, user_id=None):
    """{user id: {name: number or None}}, only what is an exception"""
    cursor.execute('SELECT user_id, name, value FROM user_limits WHERE %s IS NULL OR user_id = %s', (user_id, user_id))
    own = {}
    for row in cursor.fetchall():
        own.setdefault(row['user_id'], {})[row['name']] = row['value']
    return own


def _apply(defaults, own):
    limits = {name: own.get(name, defaults[name]) for name in LIMITS}
    ceiling = Config.MAX_ACTIVE_JOBS_PER_USER  # of the server; no administrator can go above it
    limits['active_scrapes'] = ceiling if limits['active_scrapes'] is None else min(limits['active_scrapes'], ceiling)
    return limits


def _used(cursor, user_id=None):
    """{user id: {name: number}}, of one user or of all"""
    cursor.execute(
        """SELECT id, IF(questions_day = CURDATE(), questions_today, 0) AS questions_per_day FROM users
           WHERE %s IS NULL OR id = %s""", (user_id, user_id))
    used = {row['id']: {**dict.fromkeys(SCRAPES, 0), 'questions_per_day': row['questions_per_day']} for row in cursor.fetchall()}
    mine, params = ('AND user_id = %s', (user_id, user_id)) if user_id is not None else ('', ())
    cursor.execute(
        f"""SELECT user_id, SUM(this_hour) AS scrapes_per_hour, SUM(today) AS scrapes_per_day, SUM(active) AS active_scrapes
            FROM (SELECT user_id, created_at > NOW() - INTERVAL 1 HOUR AS this_hour, created_at >= CURDATE() AS today, 0 AS active
                  FROM scrape_jobs WHERE counted = 1 AND created_at >= LEAST(TIMESTAMP(CURDATE()), NOW() - INTERVAL 1 HOUR) {mine}
                  UNION ALL
                  SELECT user_id, 0, 0, 1 FROM scrape_jobs WHERE status IN ('queued', 'running') {mine}) AS jobs
            GROUP BY user_id""", params)
    for row in cursor.fetchall():
        if row['user_id'] in used:
            used[row['user_id']].update({name: int(row[name]) for name in SCRAPES})
    return used


def _reset(cursor, user_id, name, limit):
    """(when a reached limit frees again as Unix seconds, or None; seconds until then)"""
    if name == 'active_scrapes':
        return None, ACTIVE_WAIT
    if name == 'scrapes_per_hour':
        # Free when fewer than `limit` are left, also after the limit was lowered
        cursor.execute(
            """SELECT UNIX_TIMESTAMP(created_at + INTERVAL 1 HOUR) AS at, UNIX_TIMESTAMP() AS now FROM scrape_jobs
               WHERE user_id = %s AND counted = 1 AND created_at > NOW() - INTERVAL 1 HOUR
               ORDER BY created_at DESC LIMIT 1 OFFSET %s""", (user_id, limit - 1))
    else:
        cursor.execute('SELECT UNIX_TIMESTAMP(CURDATE() + INTERVAL 1 DAY) AS at, UNIX_TIMESTAMP() AS now')
    row = cursor.fetchone()
    if not row:  # it became free between two queries
        return None, 1
    return int(row['at']), max(1, int(row['at'] - row['now']))
