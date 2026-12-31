import pymysql
import datetime
from app.db_pool import get_db_connection
from app.utils.auth_utils import hash_password, verify_password
from app.utils.genai_utils import GeminiKeyEncryption
from app.config import Config


class GeminiKeyModel:
    @staticmethod
    def create(user_id, api_key, key_name=None, notes=None, set_as_default=False):

        encrypted_data = GeminiKeyModel.encrypt_gemini_key(api_key)
        
        with get_db_connection() as conn:
            try:
                with conn.cursor() as cursor:
                    
                    cursor.execute(
                            """INSERT INTO user_gemini_api_keys 
                            (user_id, encrypted_api_key, encryption_algorithm, key_hash, key_preview) 
                            VALUES (%s, %s, %s, %s, %s)""",
                            (   
                                user_id, 
                                encrypted_data["encrypted_api_key"],
                                encrypted_data["encryption_algorithm"],
                                encrypted_data["key_hash"],
                                encrypted_data["key_preview"]
                            )
                    )

                    conn.commit()

                    return True
            except pymysql.Error as e:
                print(f"Database error: {e}") 
                return None                 
        return False
        
    @staticmethod
    def get_by_user(user_id, get_clear_key=False, active_only=True):
        # Preview only. The clear key is for server-side Gemini calls; never send it to a client
        with get_db_connection() as conn:
            try:
                with conn.cursor() as cursor:
                    if active_only:
                        cursor.execute(
                            "SELECT key_name, encrypted_api_key, key_preview, created_at, is_active FROM user_gemini_api_keys WHERE user_id = %s AND is_active = 1 ORDER BY created_at DESC",
                            (user_id,)
                        )
                    else:
                        cursor.execute(
                            "SELECT key_name, encrypted_api_key, key_preview, created_at, is_active FROM user_gemini_api_keys WHERE user_id = %s ORDER BY created_at DESC",
                            (user_id,)
                        )
                    result = cursor.fetchone()
                    
                    if result:
                        encrypted_key = result.pop('encrypted_api_key')
                        if get_clear_key:
                            result['clear_api_key'] = GeminiKeyModel.decrypt_gemini_key(encrypted_key)
                    return result
                    
            except pymysql.Error as e:
                print(f"Database error: {e}")
                return None
        
    @staticmethod
    def update(user_id, api_key, key_name=None, notes=None, set_as_default=False):
        
        encrypted_data = GeminiKeyModel.encrypt_gemini_key(api_key)
        
        with get_db_connection() as conn:
            try:
                with conn.cursor() as cursor:
                    cursor.execute(
                        "SELECT key_hash FROM user_gemini_api_keys WHERE user_id = %s",
                        (user_id, )
                    )
                    if not cursor.fetchone():
                        GeminiKeyModel.create(user_id, api_key, key_name, notes, set_as_default)
                    else:
                        cursor.execute(
                            "UPDATE user_gemini_api_keys SET encrypted_api_key = %s, encryption_algorithm = %s, key_hash = %s, key_preview = %s WHERE user_id = %s",
                            ( 
                                encrypted_data["encrypted_api_key"],
                                encrypted_data["encryption_algorithm"],
                                encrypted_data["key_hash"],
                                encrypted_data["key_preview"],
                                user_id,
                            )                        
                        )

                        conn.commit()
                    return True
            except pymysql.Error as e:
                return None 
                
        return False
    
    @staticmethod
    def encrypt_gemini_key(api_key):
        """Utility function to encrypt a Gemini API key"""
        encryptor = GeminiKeyEncryption()
        
        # Validate first
        is_valid, message = encryptor.validate_gemini_api_key(api_key)
        if not is_valid:
            raise ValueError(f"Invalid API key: {message}")
        
        return encryptor.encrypt_api_key(api_key)

    @staticmethod     
    def decrypt_gemini_key(encrypted_data):
        """Utility function to decrypt a Gemini API key"""
        encryptor = GeminiKeyEncryption()
        return encryptor.decrypt_api_key(encrypted_data)
    