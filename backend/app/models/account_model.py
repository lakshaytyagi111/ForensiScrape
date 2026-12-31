import hashlib
import secrets
from contextlib import contextmanager

from app.db_pool import get_db_connection, transaction
from app.models.limit_model import LimitModel
from app.models.log_model import LogModel
from app.models.settings_model import Refused, admin_transaction, lock_user, require_operator
from app.models.user_model import DELETED, NameTaken, UserModel, name_problem
from app.utils.auth_utils import NO_PASSWORD, hash_password

LINK_HOURS = 72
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
                """SELECT u.id, u.username, u.email, r.name AS role, u.is_active, u.password_hash <> %s AS has_password,
                          UNIX_TIMESTAMP(l.expires_at) AS link_expires_at, UNIX_TIMESTAMP(u.created_at) AS created_at
                   FROM users u JOIN roles r ON r.id = u.role_id LEFT JOIN setup_links l ON l.user_id = u.id
                   WHERE u.username <> %s ORDER BY u.username""", (NO_PASSWORD, DELETED))
            users = list(cursor.fetchall())
            limits = LimitModel.usage_of_all(cursor)
        for user in users:
            user.update(is_active=bool(user['is_active']), has_password=bool(user['has_password']), limits=limits.get(user['id'], []))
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
    def add(actor, username, role):
        with admin_transaction(actor) as (cursor, settings):
            require_operator(settings)
            user_id = AccountModel._create(cursor, username, role)
            LogModel.add(cursor, actor['id'], 'users', f'Added {username} as {role}, with a setup link')
            return AccountModel._new_link(cursor, user_id, actor['id'])

    @staticmethod
    def change(actor, user_id, role=None, is_active=None):
        with admin_transaction(actor) as (cursor, _):
            user = AccountModel._target(cursor, actor, user_id)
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
            user = AccountModel._target(cursor, actor, user_id)
            if not user['is_active']:
                raise Refused('This account is deactivated. Activate it first')
            cursor.execute('UPDATE users SET password_hash = %s, session_version = session_version + 1 WHERE id = %s',
                           (NO_PASSWORD, user_id))
            LogModel.add(cursor, actor['id'], 'users', f"Made a new setup link for {user['username']}")
            return AccountModel._new_link(cursor, user_id, actor['id'])

    @staticmethod
    def end_sessions(actor, user_id):
        with admin_transaction(actor) as (cursor, _):
            user = AccountModel._target(cursor, actor, user_id)
            cursor.execute('UPDATE users SET session_version = session_version + 1 WHERE id = %s', (user_id,))
            LogModel.add(cursor, actor['id'], 'users', f"Ended all sessions of {user['username']}")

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
        return lock_user(cursor, found['id']) if found else None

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
