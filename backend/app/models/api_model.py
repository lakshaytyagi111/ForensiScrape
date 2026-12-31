import pymysql
import datetime
from app.db_pool import get_db_connection
from app.utils.auth_utils import hash_password, verify_password

class ApiModel:

    @staticmethod
    def generate_api_key(user_id, expires_in_days=30):
        """Generate a new API key for a user"""
        import secrets
        import string
        import datetime
        
        # Generate a random API key
        api_key = ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(40))
        
        # Calculate expiry date
        expires_at = datetime.datetime.now() + datetime.timedelta(days=expires_in_days)
        
        with get_db_connection() as conn:
            try:
                with conn.cursor() as cursor:
                    cursor.execute(
                        """INSERT INTO api_keys 
                        (user_id, api_key, created_at, expires_at, is_revoked) 
                        VALUES (%s, %s, %s, %s, %s)""",
                        (user_id, api_key, datetime.datetime.now(), expires_at, False)
                    )
                    conn.commit()
                    return api_key
            except pymysql.Error as e:
                print(f"Database error: {e}")
                return None
        
            
    
    @staticmethod
    def get_api_keys_by_user_id(user_id):
        """
        Fetch all API keys for a given user, including status (valid, revoked, expired).
        """
        
        with get_db_connection() as conn:
            try:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT 
                            a.id, a.api_key, a.created_at, a.expires_at, a.is_revoked,
                            CASE 
                                WHEN a.is_revoked = TRUE THEN 'revoked'
                                WHEN a.expires_at <= NOW() THEN 'expired'
                                ELSE 'valid'
                            END AS status
                        FROM api_keys a
                        WHERE a.user_id = %s
                        ORDER BY a.created_at DESC
                    """, (user_id,))
                    return cursor.fetchall()
            except Exception as e:
                print(f"Error fetching API keys for user {user_id}: {e}")
                return []
    @staticmethod
    def get_active_api_keys_by_user_id(user_id):
        """
        Fetch all API keys for a given user, including status (valid, revoked, expired).
        """
        
        with get_db_connection() as conn:
            try:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT 
                            a.id, a.api_key
                        FROM api_keys a
                        WHERE a.user_id = %s
                        AND a.expires_at >= NOW()
                        AND a.is_revoked != True
                        ORDER BY a.created_at DESC
                    """, (user_id,))
                    return cursor.fetchall()
            except Exception as e:
                print(f"Error fetching API keys for user {user_id}: {e}")
                return []

    @staticmethod
    def get_apikey_metadata_by_userid(user_id):
        """
        this will help the user to get metadata related to all the apis which are active and total api keys.
        """     
        with get_db_connection() as conn:
            try:
                with conn.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT 
                            a.id, a.api_key, a.created_at, a.expires_at, a.is_revoked,
                            CASE 
                                WHEN a.is_revoked = TRUE THEN 'revoked'
                                WHEN a.expires_at <= NOW() THEN 'expired'
                                ELSE 'valid'
                            END AS status
                        FROM api_keys a
                        WHERE a.user_id = %s
                        ORDER BY a.created_at DESC

                        SELECT 
                            a.id, a.api_key
                        FROM api_keys a
                        WHERE a.user_id = %s
                        AND a.expires_at >= NOW()
                        AND a.is_revoked != True
                        ORDER BY a.created_at DESC
                        """
                    )
                return cursor.fetchall()
            except Exception as e:
                raise e
    @staticmethod
    def get_api_key_by_key(api_key):
        """Get api key by it's id"""
        conn = None
        with get_db_connection() as conn:
            try:
                with conn.cursor() as cursor:
                    cursor.execute(
                        """SELECT a.*, u.id as user_id
                        FROM api_keys a
                        JOIN users u ON a.user_id = u.id
                        WHERE a.api_key = %s
                        AND a.expires_at > %s AND u.is_active = TRUE""",
                        (api_key, datetime.datetime.now())
                    )
                    result = cursor.fetchone()
                    return result
            except pymysql.Error as e:
                print(f"Database error: {e}")
                return None
        
                
    
    @staticmethod
    def get_valid_key_id(api_key, user_id):
        """Return the id of this user's API key if it is usable, else None"""
        if not isinstance(api_key, str):
            return None
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT a.id FROM api_keys a
                JOIN users u ON a.user_id = u.id
                WHERE a.api_key = %s AND a.user_id = %s AND a.is_revoked = FALSE
                AND a.expires_at > %s AND u.is_active = TRUE""",
                (api_key, user_id, datetime.datetime.now())
            )
            row = cursor.fetchone()
            return row['id'] if row else None

    @staticmethod
    def delete_api_key(api_key):
        """Soft-delete (revoke) an API key by setting is_revoked = TRUE"""
        with get_db_connection() as conn:
            try:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        UPDATE api_keys
                        SET is_revoked = TRUE
                        WHERE api_key = %s
                    """, (api_key,))
                    conn.commit()
                    return cursor.rowcount > 0  # Returns True if a row was updated
            except Exception as e:
                print(f"Error revoking an API key: {type(e).__name__}")  # never the key itself
                return False
        
                
