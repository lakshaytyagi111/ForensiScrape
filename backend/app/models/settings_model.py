import time
from contextlib import contextmanager

from app.db_pool import get_db_connection, transaction
from app.errors import LoginEnded
from app.models.log_model import LogModel

CACHE_SECONDS = 10

WHO_MAY = ['off', 'admins', 'everyone']
# What an administrator can change: bool, (lowest, highest), a list of words or the longest text
SETTINGS = {'registration_open': bool, 'operator_name': 200, 'operator_contact': 200, 'abuse_contact': 200, 'purpose': 2000,
            'require_blocklist': bool, 'stop_terms_for_users': bool, 'account_comparison': bool,
            'chat_scrape': WHO_MAY, 'chat_crawl': WHO_MAY, 'chat_crawl_pages': (1, 10000),
            'keep_logs_days': (7, 3650), 'keep_pages_days': (30, 36500)}
KEEP = ('keep_logs_days', 'keep_pages_days')  # NULL: nothing is deleted by itself. services/retention.py does it
WAIT_DAYS = 7  # from a change of keep_pages_days to the first deletion, so that everybody can put pages into a case
# Limits per user: (lowest, highest). They are defaults; limit_model.py has the exceptions and the checks
LIMITS = {'scrapes_per_hour': (0, 10000), 'scrapes_per_day': (0, 100000), 'active_scrapes': (0, 1000), 'questions_per_day': (0, 100000)}
UNLIMITED = 'unlimited'  # in the API; NULL in the database
LONG_TEXTS = ('purpose',)  # the log says only that they were changed


class Refused(Exception):
    """The change is not allowed. The message is shown to the administrator."""

    def __init__(self, message, status=409, code=None, **data):
        """data: more fields of the answer"""
        super().__init__(message)
        self.status, self.code, self.data = status, code, data


class RetentionNotConfirmed(Exception):
    """periods: {name: days} of KEEP that would delete more than before"""

    def __init__(self, periods):
        super().__init__('This deletes older data for good. Confirm it')
        self.periods = periods


def limit_text(value):
    return UNLIMITED if value is None else value


def lock_user(cursor, user_id):
    # The role comes from a subquery and not from a join, which would lock the role for everybody
    cursor.execute(
        """SELECT u.id, u.username, u.is_active, u.session_version, u.password_hash, u.deletion_at,
                  (SELECT r.name FROM roles r WHERE r.id = u.role_id) AS role
           FROM users u WHERE u.id = %s FOR UPDATE""", (user_id,))
    return cursor.fetchone()


def refuse_deleting(user):
    if user['deletion_at']:
        raise Refused('This user is being deleted', code='deleting')


def require_active(cursor, user_id):
    """
    First step of every transaction that saves something which belongs to a user. Locks the user, so that counts stay right, and
    nothing can be left behind by a request that was on the way while the user was deleted. Raises LoginEnded.
    """
    user = lock_user(cursor, user_id)
    if not user or not user['is_active']:
        raise LoginEnded()
    return user


@contextmanager
def admin_transaction(actor):
    """
    A change by an administrator: gives the cursor and the locked settings. One such change happens at a time, and the
    actor is read again after waiting. So nobody acts with a role or a login that somebody else has just ended.
    """
    with transaction() as conn, conn.cursor() as cursor:
        cursor.execute('SELECT * FROM install_settings WHERE id = 1 FOR UPDATE')
        settings = cursor.fetchone()
        user = lock_user(cursor, actor['id'])
        if (not user or not user['is_active'] or user['role'] != 'admin'
                or user['session_version'] != actor['session_version']):
            raise Refused('You do not have permission to do this', 403)
        yield cursor, settings


def require_operator(settings):
    """Users must be able to see who runs this installation, before there are any"""
    if not settings['operator_name'] or not settings['operator_contact']:
        raise Refused('Enter who operates this installation and how to reach them first (Settings)', code='operator_missing')


class SettingsModel:
    """The settings of this installation: one row, read often"""
    _cached, _until, _changes = None, 0, 0

    @staticmethod
    def get():
        if SettingsModel._cached is None or time.monotonic() > SettingsModel._until:
            changes = SettingsModel._changes
            with get_db_connection() as conn, conn.cursor() as cursor:
                cursor.execute(f'SELECT *, UNIX_TIMESTAMP(keep_pages_since + INTERVAL {WAIT_DAYS} DAY) AS keep_pages_from FROM install_settings WHERE id = 1')
                row = SettingsModel._clean(cursor.fetchone())
            if changes != SettingsModel._changes:
                return row  # changed while we were reading: this may be the old state, so do not keep it
            SettingsModel._cached, SettingsModel._until = row, time.monotonic() + CACHE_SECONDS
        return dict(SettingsModel._cached)

    @staticmethod
    def _clean(row):
        settings = {name: bool(row[name]) if rule is bool else row[name] for name, rule in SETTINGS.items()}
        return {**settings, **{name: limit_text(row[name]) for name in LIMITS}, 'keep_pages_from': row['keep_pages_from']}

    @staticmethod
    def forget():
        SettingsModel._cached = None
        SettingsModel._changes += 1

    @staticmethod
    def update(actor, changes, confirmed=False):
        """
        changes: checked against SETTINGS and LIMITS by the caller; an unlimited limit is None. confirmed: the administrator knows
        how much a shorter period deletes. Else RetentionNotConfirmed, and nothing is changed.
        """
        changes = {name: value.strip() if isinstance(value, str) else value for name, value in changes.items()}
        with admin_transaction(actor) as (cursor, settings):
            changes = {name: value for name, value in changes.items() if settings[name] != value}
            if not changes:
                return
            new = {**settings, **changes}
            shorter = {name: changes[name] for name in KEEP if changes.get(name) is not None
                       and (settings[name] is None or changes[name] < settings[name])}
            if shorter and not confirmed:
                raise RetentionNotConfirmed(shorter)
            if new['registration_open']:  # also when the operator's name is removed later
                require_operator(new)
            cursor.execute(f"UPDATE install_settings SET {', '.join(f'{name} = %s' for name in changes)} WHERE id = 1",
                           tuple(changes.values()))
            if 'keep_pages_days' in changes:
                cursor.execute('UPDATE install_settings SET keep_pages_since = IF(keep_pages_days IS NULL, NULL, NOW()) WHERE id = 1')
            LogModel.add(cursor, actor['id'], 'settings', 'Changed settings: ' + ', '.join(
                name if name in LONG_TEXTS else f"{name} = {'off' if name in KEEP and value is None else limit_text(value)}"
                for name, value in changes.items()))
        SettingsModel.forget()
