import hashlib
import logging
import secrets
import time
from contextlib import contextmanager

from app.db_pool import get_db_connection, retry_deadlocks, transaction
from app.errors import DatabaseUnavailable
from app.models.limit_model import LimitModel
from app.models.log_model import LogModel
from app.models.settings_model import Refused, admin_transaction, lock_user, refuse_deleting, require_operator
from app.models.user_model import DELETED, NameTaken, UserModel, name_problem
from app.utils.auth_utils import NO_PASSWORD, hash_password

log = logging.getLogger(__name__)

LINK_HOURS = 72
MOVED_AT_ONCE = 500  # pages or scrapes of a deleted user
# Who did something that concerns others. It then says `(deleted)`: NULL would mean the server or the orchestrator
ACTORS = (('agent_runs', 'requested_by'), ('agent_runs', 'decided_by'), ('forum_maps', 'approved_by'), ('cases', 'hold_by'),
          ('chat_requests', 'decided_by'), ('setup_links', 'created_by'), ('removed_pages', 'hidden_by'), ('removed_pages', 'decided_by'),
          ('users', 'deletion_by'))
PANEL_ROLES = ('user', 'admin')  # LEA exists in older installations: kept, but never given


def _digest(token):
    return hashlib.sha256(token.encode()).digest()


class AccountModel:
    """
    Users as administrators and the server command manage them.

    An administrator can never change the own account here, so the one who acts stays an active administrator and
    nobody has to count how many are left.
    """

    # ---- one-time links: the only way to a first or a new password ----

    @staticmethod
    def _new_link(cursor, user_id, created_by):
        """Replaces an older link. The token is returned once and only its hash is saved."""
        token = secrets.token_urlsafe(32)
        cursor.execute(
            f"""REPLACE INTO setup_links (user_id, token_sha256, expires_at, created_by)
                VALUES (%s, %s, NOW() + INTERVAL {LINK_HOURS} HOUR, %s)""", (user_id, _digest(token), created_by))
        cursor.execute('SELECT UNIX_TIMESTAMP(expires_at) AS expires_at FROM setup_links WHERE user_id = %s', (user_id,))
        return {'id': user_id, 'token': token, 'expires_at': cursor.fetchone()['expires_at']}

    @staticmethod
    def link_user(token):
        """id and username of the active user a valid link is for, or None"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT u.id, u.username FROM setup_links l JOIN users u ON u.id = l.user_id
                   WHERE l.token_sha256 = %s AND l.expires_at > NOW() AND u.is_active = 1""", (_digest(token),))
            return cursor.fetchone()

    @staticmethod
    def use_link(token, password):
        """Set the password and end all logins. False if the link is not valid (any more)."""
        user = AccountModel.link_user(token)
        if not user:
            return False
        password_hash = hash_password(password)  # slow on purpose, so before the locks
        with transaction() as conn, conn.cursor() as cursor:
            # The user first, as everywhere: an administrator may be replacing this link right now
            user = lock_user(cursor, user['id'])
            cursor.execute(
                'SELECT 1 FROM setup_links WHERE user_id = %s AND token_sha256 = %s AND expires_at > NOW() FOR UPDATE',
                (user['id'] if user else None, _digest(token)))
            if not cursor.fetchone() or not user['is_active']:
                return False
            cursor.execute('UPDATE users SET password_hash = %s, session_version = session_version + 1 WHERE id = %s',
                           (password_hash, user['id']))
            cursor.execute('DELETE FROM setup_links WHERE user_id = %s', (user['id'],))
            LogModel.add(cursor, user['id'], 'users', 'Set a password with a setup link')
            return True

    # ---- used by the admin panel. actor: the row in g.user ----

    @staticmethod
    def list():
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT u.id, u.username, u.email, r.name AS role, u.is_active, u.password_hash <> %s AS has_password, u.deletion_at IS NOT NULL AS deleting,
                          UNIX_TIMESTAMP(l.expires_at) AS link_expires_at, UNIX_TIMESTAMP(u.created_at) AS created_at
                   FROM users u JOIN roles r ON r.id = u.role_id LEFT JOIN setup_links l ON l.user_id = u.id
                   WHERE u.username <> %s ORDER BY u.username""", (NO_PASSWORD, DELETED))
            users = list(cursor.fetchall())
            limits = LimitModel.usage_of_all(cursor)
        for user in users:
            user.update(is_active=bool(user['is_active']), has_password=bool(user['has_password']), deleting=bool(user['deleting']),
                        limits=limits.get(user['id'], []))
        return users

    @staticmethod
    def _role_id(cursor, role):
        cursor.execute('SELECT id FROM roles WHERE name = %s', (role,))
        return cursor.fetchone()['id']

    @staticmethod
    def _create(cursor, username, role):
        problem = name_problem(username)
        if problem:
            raise Refused(problem, 400)
        try:
            return UserModel.insert(cursor, username, None, NO_PASSWORD, role)
        except NameTaken:
            raise Refused('This user name is taken') from None

    @staticmethod
    def _target(cursor, actor, user_id):
        if user_id == actor['id']:
            raise Refused('You cannot change your own account here')
        user = lock_user(cursor, user_id)
        if not user or user['username'] == DELETED:
            raise Refused('User not found', 404)
        return user

    @staticmethod
    def _editable(cursor, actor, user_id):
        user = AccountModel._target(cursor, actor, user_id)
        refuse_deleting(user)
        return user

    @staticmethod
    def add(actor, username, role):
        with admin_transaction(actor) as (cursor, settings):
            require_operator(settings)
            user_id = AccountModel._create(cursor, username, role)
            LogModel.add(cursor, actor['id'], 'users', f'Added {username} as {role}, with a setup link')
            return AccountModel._new_link(cursor, user_id, actor['id'])

    @staticmethod
    def change(actor, user_id, role=None, is_active=None):
        with admin_transaction(actor) as (cursor, _):
            user = AccountModel._editable(cursor, actor, user_id)
            if role is not None and role != user['role']:
                cursor.execute('UPDATE users SET role_id = %s WHERE id = %s', (AccountModel._role_id(cursor, role), user_id))
                LogModel.add(cursor, actor['id'], 'users', f"Changed the role of {user['username']} from {user['role']} to {role}")
            if is_active is not None and is_active != bool(user['is_active']):
                if is_active:
                    cursor.execute('UPDATE users SET is_active = 1 WHERE id = %s', (user_id,))
                else:
                    cursor.execute('UPDATE users SET is_active = 0, session_version = session_version + 1 WHERE id = %s', (user_id,))
                    # Else an old link would work again after a later activation
                    cursor.execute('DELETE FROM setup_links WHERE user_id = %s', (user_id,))
                    cursor.execute('DELETE FROM site_users WHERE user_id = %s', (user_id,))  # the crawled pages somebody approved
                LogModel.add(cursor, actor['id'], 'users', f"{'Activated' if is_active else 'Deactivated'} {user['username']}")

    @staticmethod
    def reset(actor, user_id):
        """A new link. The old password and all logins end now, not when the link is used."""
        with admin_transaction(actor) as (cursor, _):
            user = AccountModel._editable(cursor, actor, user_id)
            if not user['is_active']:
                raise Refused('This account is deactivated. Activate it first')
            cursor.execute('UPDATE users SET password_hash = %s, session_version = session_version + 1 WHERE id = %s',
                           (NO_PASSWORD, user_id))
            LogModel.add(cursor, actor['id'], 'users', f"Made a new setup link for {user['username']}")
            return AccountModel._new_link(cursor, user_id, actor['id'])

    @staticmethod
    def end_sessions(actor, user_id):
        with admin_transaction(actor) as (cursor, _):
            user = AccountModel._editable(cursor, actor, user_id)
            cursor.execute('UPDATE users SET session_version = session_version + 1 WHERE id = %s', (user_id,))
            LogModel.add(cursor, actor['id'], 'users', f"Ended all sessions of {user['username']}")

    # ---- deleting a user ----

    @staticmethod
    @retry_deadlocks
    def delete(actor, user_id, confirm):
        """
        Decide it, end every login, and delete what belongs to the user alone, all in one transaction. So a hold on one of the
        cases comes before all of it, or finds no case. finish_deletions() does the rest. confirm: the user name.
        """
        with admin_transaction(actor) as (cursor, _):
            user = AccountModel._target(cursor, actor, user_id)
            if user['deletion_at']:
                return  # decided before
            cursor.execute('SELECT id, hold_at FROM cases WHERE user_id = %s ORDER BY id FOR UPDATE', (user_id,))
            cases = list(cursor.fetchall())
            held = [case['id'] for case in cases if case['hold_at']]
            if held:
                raise Refused(f"{user['username']} has cases on hold: {', '.join(map(str, held))}. Lift the hold first, or only deactivate the user",
                              code='on_hold', cases=held)
            if (confirm or '').strip() != user['username']:
                cursor.execute("""SELECT (SELECT COUNT(*) FROM chats WHERE user_id = %s) AS chats,
                                         (SELECT COUNT(*) FROM scraping_sessions WHERE user_id = %s) AS pages""", (user_id, user_id))
                raise Refused('Enter the user name to delete this user for good', code='confirm', username=user['username'],
                              cases=len(cases), **cursor.fetchone())
            cursor.execute("""UPDATE users SET is_active = 0, session_version = session_version + 1, password_hash = %s, email = NULL,
                                  deletion_at = NOW(), deletion_by = %s WHERE id = %s""", (NO_PASSWORD, actor['id'], user_id))
            # Their workers get ClaimLost, so no new page arrives
            cursor.execute("DELETE FROM scrape_jobs WHERE user_id = %s AND status IN ('queued', 'running')", (user_id,))
            _delete_private(cursor, user_id)
            LogModel.add(cursor, actor['id'], 'users', f"Ordered the deletion of {user['username']}")

    @staticmethod
    def finish_deletions(seconds=5):
        """Used by the maintenance thread: small steps that can be repeated, so a stop at any point does no harm. Returns the number of users"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT id FROM users WHERE deletion_at IS NOT NULL ORDER BY deletion_at, id')
            ids = [row['id'] for row in cursor.fetchall()]
        finished, end = 0, time.monotonic() + seconds
        for user_id in ids:
            try:
                while _hand_over(user_id):
                    if time.monotonic() > end:
                        return finished
                finished += _delete_user(user_id)
            except DatabaseUnavailable:
                raise  # the next round tries again
            except Exception as e:  # must not keep the others waiting
                log.error('User %s could not be deleted yet: %s', user_id, type(e).__name__)
        return finished

    # ---- used by app/make_admin.py, only on the server. A token is returned if there is a link to show ----

    @staticmethod
    @contextmanager
    def _server_transaction():
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT id FROM install_settings WHERE id = 1 FOR UPDATE')  # the same lock as in the panel
            yield cursor

    @staticmethod
    def _find(cursor, username):
        cursor.execute('SELECT id FROM users WHERE LOWER(username) = LOWER(%s) AND username <> %s', (username, DELETED))
        found = cursor.fetchone()
        user = lock_user(cursor, found['id']) if found else None
        if user:
            refuse_deleting(user)
        return user

    @staticmethod
    def _log_server(cursor, action):
        LogModel.add(cursor, None, 'users', action, actor='server')

    @staticmethod
    def _make_admin(cursor, user):
        if user['role'] != 'admin' or not user['is_active']:
            cursor.execute('UPDATE users SET role_id = %s, is_active = 1 WHERE id = %s',
                           (AccountModel._role_id(cursor, 'admin'), user['id']))
            AccountModel._log_server(cursor, f"Made {user['username']} an active administrator")

    @staticmethod
    def _create_admin(cursor, username):
        user_id = AccountModel._create(cursor, username, 'admin')
        AccountModel._log_server(cursor, f'Added {username} as admin, with a setup link')
        return AccountModel._new_link(cursor, user_id, None)['token']

    @staticmethod
    def server_make_admin(username):
        with AccountModel._server_transaction() as cursor:
            user = AccountModel._find(cursor, username)
            if not user:
                return AccountModel._create_admin(cursor, username)
            AccountModel._make_admin(cursor, user)

    @staticmethod
    def server_link(username):
        """The password keeps working until the link is used: a mistake here must not lock out the last administrator"""
        with AccountModel._server_transaction() as cursor:
            user = AccountModel._find(cursor, username)
            if not user:
                raise Refused(f'There is no user "{username}"')
            if not user['is_active']:
                raise Refused(f'The account "{username}" is deactivated')
            AccountModel._log_server(cursor, f"Made a new setup link for {user['username']}")
            return AccountModel._new_link(cursor, user['id'], None)['token']

    @staticmethod
    def server_remove(username):
        with AccountModel._server_transaction() as cursor:
            user = AccountModel._find(cursor, username)
            if not user:
                raise Refused(f'There is no user "{username}"')
            if user['role'] != 'admin':
                return
            cursor.execute(
                """SELECT 1 FROM users u JOIN roles r ON r.id = u.role_id
                   WHERE r.name = 'admin' AND u.is_active = 1 AND u.id <> %s LIMIT 1""", (user['id'],))
            if user['is_active'] and not cursor.fetchone():
                raise Refused(f'"{username}" is the last active administrator')
            cursor.execute('UPDATE users SET role_id = %s WHERE id = %s', (AccountModel._role_id(cursor, 'user'), user['id']))
            AccountModel._log_server(cursor, f"Changed the role of {user['username']} from admin to user")

    @staticmethod
    def server_first_admin():
        """Only while nobody can log in"""
        with AccountModel._server_transaction() as cursor:
            cursor.execute('SELECT 1 FROM users WHERE password_hash <> %s LIMIT 1', (NO_PASSWORD,))
            if cursor.fetchone():
                return None
            # An administrator who has not used the link yet may have another name
            cursor.execute(
                """SELECT u.username FROM users u JOIN roles r ON r.id = u.role_id WHERE r.name = 'admin' AND u.is_active = 1
                   ORDER BY u.username = 'admin' DESC, u.id LIMIT 1""")
            username = (cursor.fetchone() or {'username': 'admin'})['username']
            user = AccountModel._find(cursor, username)
            if not user:
                return AccountModel._create_admin(cursor, username)
            if user['password_hash'] != NO_PASSWORD:
                return None  # the link was used a moment ago
            AccountModel._make_admin(cursor, user)
            AccountModel._log_server(cursor, f'Made a new setup link for {username}')
            return AccountModel._new_link(cursor, user['id'], None)['token']


def _delete_private(cursor, user_id):
    """What belongs to the user alone. alerts, case_items, case_item_pages, run_pages go with their rows"""
    cursor.execute('DELETE FROM chat_requests WHERE user_id = %s', (user_id,))
    cursor.execute('SELECT id FROM chats WHERE user_id = %s', (user_id,))
    chats = [row['id'] for row in cursor.fetchall()]
    for start in range(0, len(chats), MOVED_AT_ONCE):
        cursor.execute('DELETE FROM agent_runs WHERE chat_id IN %s', (tuple(chats[start:start + MOVED_AT_ONCE]),))
    for table in ('chats', 'cases', 'watches', 'site_users', 'setup_links', 'user_limits', 'user_gemini_api_keys'):
        cursor.execute(f'DELETE FROM {table} WHERE user_id = %s', (user_id,))


def _placeholder(cursor):
    cursor.execute('SELECT id FROM users WHERE username = %s', (DELETED,))
    return cursor.fetchone()['id']


def _heir(cursor, user_id):
    """The administrator who deleted the user, or another active one. Locked, so that it cannot be deleted in this transaction"""
    cursor.execute("""SELECT u.id FROM users u JOIN roles r ON r.id = u.role_id JOIN users d ON d.id = %s
                      WHERE r.name = 'admin' AND u.is_active = 1 ORDER BY u.id = d.deletion_by DESC, u.id""", (user_id,))
    for row in cursor.fetchall():
        heir = lock_user(cursor, row['id'])
        if heir and heir['is_active'] and heir['role'] == 'admin':
            return heir['id']
    return _placeholder(cursor)


@retry_deadlocks
def _hand_over(user_id):
    """
    Some of what others need: saved pages, and scrapes whose result can be used again. It stays under `(deleted)`; what the
    crawler saved, and the sites it saves for, go to an administrator. Returns how much it was, 0 if nothing is left.
    """
    with transaction() as conn, conn.cursor() as cursor:
        heir, nobody = _heir(cursor, user_id), _placeholder(cursor)
        cursor.execute('SELECT id FROM crawl_sites WHERE approved_by = %s LIMIT %s', (user_id, MOVED_AT_ONCE))
        sites = [row['id'] for row in cursor.fetchall()]
        if sites:
            cursor.execute('UPDATE crawl_sites SET approved_by = %s WHERE id IN %s', (heir, tuple(sites)))
        cursor.execute("""SELECT s.id, EXISTS (SELECT 1 FROM crawl_captures c WHERE c.session_id = s.id) AS crawled
                          FROM scraping_sessions s WHERE s.user_id = %s LIMIT %s""", (user_id, MOVED_AT_ONCE))
        pages = list(cursor.fetchall())
        for owner, crawled in ((heir, 1), (nobody, 0)):
            ids = sorted(page['id'] for page in pages if page['crawled'] == crawled)
            if ids:
                cursor.execute('UPDATE scraping_sessions SET user_id = %s, api_key_id = NULL WHERE id IN %s', (owner, tuple(ids)))
        # Without a saved page, a scrape says only what the user tried to open
        cursor.execute('SELECT id, session_id FROM scrape_jobs WHERE user_id = %s LIMIT %s', (user_id, MOVED_AT_ONCE))
        jobs = list(cursor.fetchall())
        kept, useless = ([job['id'] for job in jobs if (job['session_id'] is not None) == saved] for saved in (True, False))
        if kept:
            cursor.execute('UPDATE scrape_jobs SET user_id = %s, api_key_id = NULL WHERE id IN %s', (nobody, tuple(kept)))
        if useless:
            cursor.execute('DELETE FROM scrape_jobs WHERE id IN %s', (tuple(useless),))
        return len(sites) + len(pages) + len(jobs)


@retry_deadlocks
def _delete_user(user_id):
    with get_db_connection() as conn, conn.cursor() as cursor:
        nobody = _placeholder(cursor)
        for table, column in ACTORS:
            # Read first: the columns have no key, and a change locks every row that it looks at
            cursor.execute(f'SELECT 1 FROM {table} WHERE {column} = %s LIMIT 1', (user_id,))
            if cursor.fetchone():
                cursor.execute(f'UPDATE {table} SET {column} = %s WHERE {column} = %s', (nobody, user_id))
    with transaction() as conn, conn.cursor() as cursor:
        user = lock_user(cursor, user_id)
        if not user or not user['deletion_at']:
            return False  # another process was faster
        _delete_private(cursor, user_id)  # there is nothing, but a user must not go and leave something behind
        for table in ('api_keys', 'user_settings'):
            cursor.execute(f'DELETE FROM {table} WHERE user_id = %s', (user_id,))
        cursor.execute('DELETE FROM users WHERE id = %s', (user_id,))  # refused by the database while a page belongs to the user
        LogModel.add(cursor, None, 'users', f"Deleted {user['username']}", 'server')
    return True
