import re
import pymysql
import datetime
from app.db_pool import get_db_connection, transaction
from app.utils.auth_utils import NO_PASSWORD, hash_password, verify_password

DELETED = '(deleted)'  # owns the pages of deleted users, see migrations/009
RESERVED = ('deleted', 'server', 'crawler', 'orchestrator')  # shown in the log for something that is not a user
DUPLICATE_KEY = 1062


class NameTaken(Exception):
    """The user name or the e-mail address is in use"""


def name_problem(username):
    """Why this cannot be a new user name, or None. Whether it is taken is checked when it is saved."""
    if not re.fullmatch('[a-zA-Z0-9_]{3,20}', username):  # not match() with $, which accepts a line break at the end
        return 'Username must be 3-20 characters and contain only letters, numbers, and underscores'
    if username.strip('_').lower() in RESERVED:
        return 'This username is reserved'
    return None


class UserModel:
    @staticmethod
    def is_username_taken (username, excluded_id=None):
        conn = None
        with get_db_connection() as conn:
            try:
                with conn.cursor() as cursor:
                    if excluded_id:
                        cursor.execute(
                            "SELECT id FROM users WHERE LOWER(username) = LOWER(%s) AND id != %s", 
                            (username, excluded_id)
                        )
                    else:
                        cursor.execute("SELECT id FROM users WHERE LOWER(username) = LOWER(%s)", (username,))


                    if cursor.fetchone():
                        return True # User Exists

                    return False
            except pymysql.Error as e:
                print(f"Database error: {e}") 
                return None 
                
        return False
    
    @staticmethod
    def is_email_taken (email, excluded_id = None):
        
        with get_db_connection() as conn:
            try:
                with conn.cursor() as cursor:
                    if excluded_id:
                        cursor.execute(
                            "SELECT id FROM users WHERE email = %s AND id != %s", 
                            (email, excluded_id)
                        )
                    else:
                        cursor.execute("SELECT id FROM users WHERE email = %s", (email,))

                    if cursor.fetchone():
                        return True # User Exists

                    return False
            except pymysql.Error as e:
                print(f"Database error: {e}") 
                return None   
                
        return False

    @staticmethod
    def insert(cursor, username, email, password_hash, role):
        """A new active user with default settings. Raises NameTaken if the name or the e-mail address is in use."""
        # The unique keys decide between two requests at the same time. This also finds names that differ only by
        # case, if an older database compares them exactly
        cursor.execute('SELECT 1 FROM users WHERE LOWER(username) = LOWER(%s) OR email = %s', (username, email))
        if cursor.fetchone():
            raise NameTaken()
        try:
            cursor.execute(
                """INSERT INTO users (username, email, password_hash, role_id, created_at, is_active)
                   VALUES (%s, %s, %s, (SELECT id FROM roles WHERE name = %s), NOW(), 1)""",
                (username, email, password_hash, role))
        except pymysql.err.IntegrityError as e:
            if e.args[0] != DUPLICATE_KEY:
                raise
            raise NameTaken() from None
        user_id = cursor.lastrowid
        cursor.execute(
            """INSERT INTO user_settings (user_id, theme, language, notifications_enabled, created_at, updated_at)
               VALUES (%s, 'light', 'en', 1, NOW(), NOW())""", (user_id,))
        return user_id

    @staticmethod
    def create_user(username, email, password):
        """Create a normal user. Returns the id, or None if the name or the e-mail address is in use."""
        password_hash = hash_password(password)
        try:
            with transaction() as conn, conn.cursor() as cursor:
                return UserModel.insert(cursor, username, email, password_hash, 'user')
        except NameTaken:
            return None

    @staticmethod
    def get_user_by_username(username):
        """Get user by username"""
        with get_db_connection() as conn:
            try:
                with conn.cursor() as cursor:
                    cursor.execute(
                        """SELECT u.*, r.name as role_name 
                        FROM users u
                        JOIN roles r ON u.role_id = r.id
                        WHERE u.username = %s""",
                        (username,)
                    )
                    return cursor.fetchone()
            except pymysql.Error as e:
                print(f"Database error: {e}")
                return None
        
            
    
    @staticmethod
    def get_user_by_email(email):
        """Get user by email"""
        with get_db_connection() as conn:
            try:
                with conn.cursor() as cursor:
                    cursor.execute(
                        """SELECT u.*, r.name as role_name 
                        FROM users u
                        JOIN roles r ON u.role_id = r.id
                        WHERE u.email = %s""",
                        (email,)
                    )
                    return cursor.fetchone()
            except pymysql.Error as e:
                print(f"Database error: {e}")
                return None
        
            
    
    @staticmethod
    def get_user_by_id(user_id):
        """Get user by ID. A database error is not caught: None would mean "no such user" and end the login."""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT u.*, r.name as role_name
                FROM users u
                JOIN roles r ON u.role_id = r.id
                WHERE u.id = %s""",
                (user_id,)
            )
            return cursor.fetchone()
        
            

    @staticmethod
    def get_role_name(user_id):
        """
        Get the role name of a user by their user ID.
        """
        with get_db_connection() as conn:
            try:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT r.name 
                        FROM users u
                        JOIN roles r ON u.role_id = r.id
                        WHERE u.id = %s
                    """, (user_id,))
                result = cursor.fetchone()
                return result['name'] if result else None
            except Exception as e:
                print(f"Error getting role name for user {user_id}: {e}")
                return None
        
                

    # Update user profile from admin
    @staticmethod
    def update_user(user_id, data):
        """Update user information"""
        allowed_fields = ['username', 'email']
        update_fields = []
        params = []
        
        for field in allowed_fields:
            if field in data:
                update_fields.append(f"{field} = %s")
                params.append(data[field])
        
        if not update_fields:
            return False
        
        params.append(user_id)
        query = f"UPDATE users SET {', '.join(update_fields)} WHERE id = %s"
        
        with get_db_connection() as conn:
            try:
                with conn.cursor() as cursor:
                    cursor.execute(query, tuple(params))
                    conn.commit()
                    return True
            except pymysql.Error as e:
                print(f"Database error: {e}")
                return False

    @staticmethod
    def get_login(user_id):
        """What decides whether a login is still valid, without the password hash. Database errors are raised."""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT u.id, u.username, u.email, u.is_active, u.session_version, r.name AS role_name
                   FROM users u JOIN roles r ON u.role_id = r.id WHERE u.id = %s""", (user_id,))
            return cursor.fetchone()

    @staticmethod
    def change_password(user_id, session_version, new_password):
        """
        Change the password and end all logins. Returns the new session version, or None if the account changed since
        this version was read: an administrator may just have reset it, and the old password must not undo that.
        """
        password_hash = hash_password(new_password)
        with transaction() as conn, conn.cursor() as cursor:
            if not cursor.execute(
                    """UPDATE users SET password_hash = %s, session_version = session_version + 1
                       WHERE id = %s AND session_version = %s AND is_active = 1""", (password_hash, user_id, session_version)):
                return None
            cursor.execute('DELETE FROM setup_links WHERE user_id = %s', (user_id,))
        return session_version + 1

    @staticmethod
    def authenticate_user(username, password):
        """
        Authenticate a user with username and password
        Returns user data if authentication successful, None otherwise. A database error is
        not caught: None would count as a wrong password.
        """
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT u.*, r.name as role_name
                FROM users u
                JOIN roles r ON u.role_id = r.id
                WHERE u.username = %s AND u.is_active = TRUE""",
                (username,)
            )
            user = cursor.fetchone()

            if not user:
                # Take as long as for a real user, so timing does not reveal usernames
                verify_password(password, NO_PASSWORD)
                return None
            if verify_password(password, user['password_hash']):
                # Remove password hash from returned user data
                user.pop('password_hash', None)
                return user
            return None
        
    @staticmethod
    def get_dashboard_metadata(user_id: int) -> dict:
        """
        Fetch dashboard metadata in a SINGLE query:
        - total API keys
        - active API keys
        - total scraping sessions
        """

        query = """
        SELECT
            -- total api keys
            (
                SELECT COUNT(*)
                FROM api_keys
                WHERE user_id = %s
            ) AS api_key_count,

            -- active api keys
            (
                SELECT COUNT(*)
                FROM api_keys
                WHERE user_id = %s
                  AND expires_at >= NOW()
                  AND is_revoked != TRUE
            ) AS active_api_key_count,

            -- total scraping sessions
            (
                SELECT COUNT(*)
                FROM scraping_sessions
                WHERE user_id = %s
            ) AS scrap_counts
        """

        with get_db_connection() as conn:
            try:
                with conn.cursor() as cursor:
                    cursor.execute(query, (user_id, user_id, user_id))
                    return cursor.fetchone() or {
                        'api_key_count': 0,
                        'active_api_key_count': 0,
                        'scrap_counts': 0
                    }
            except Exception as e:
                print(f"[DashboardModel] Error: {e}")
                return {
                    'api_key_count': 0,
                    'active_api_key_count': 0,
                    'scrap_counts': 0
                }

    SETTINGS = {'theme': str, 'language': str, 'notifications_enabled': bool}

    @staticmethod
    def get_user_settings(user_id):
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                "SELECT theme, language, notifications_enabled FROM user_settings WHERE user_id = %s", (user_id,))
            settings = cursor.fetchone()
        if settings:
            settings['notifications_enabled'] = bool(settings['notifications_enabled'])
        return settings

    @staticmethod
    def update_user_settings(user_id, data):
        """Update the given settings. Returns False if any is unknown or of the wrong type."""
        if not isinstance(data, dict) or not data:
            return False
        for name, value in data.items():
            if type(value) is not UserModel.SETTINGS.get(name) or (isinstance(value, str) and not 0 < len(value) <= 10):
                return False
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                f"UPDATE user_settings SET {', '.join(f'{name} = %s' for name in data)}, updated_at = %s WHERE user_id = %s",
                (*data.values(), datetime.datetime.now(), user_id))
        return True
