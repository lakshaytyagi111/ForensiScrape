import os
import base64
import secrets
import hashlib
from app.config import Config
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

class GeminiKeyEncryption:
    def __init__(self):
        """Initialize encryption with key from environment"""
        self.master_key = Config.GENAI_MASTER_KEY
        if not self.master_key:
            raise ValueError("GENAI_MASTER_KEY not found in environment variables")
        
        self.salt = Config.GENAI_SALT
    
    def _generate_salt(self):
        """Generate a random salt (run once and store in .env)"""
        salt = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
        print(f"Generated salt for .env: GEMINI_SALT={salt}")
        return salt
    
    def _derive_key(self, salt=None):
        """Derive encryption key from master key using PBKDF2"""
        if salt is None:
            salt = self.salt
        
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=100000,  # High iteration count for security
        )
        key = base64.urlsafe_b64encode(kdf.derive(self.master_key.encode()))
        return key
    
    def encrypt_api_key(self, api_key):
        """
        Encrypt Gemini API key
        Returns: dict with encrypted_data and metadata
        """
        try:
            # Generate unique salt for this encryption
            unique_salt = secrets.token_bytes(32)
            
            # Derive encryption key
            derived_key = self._derive_key(unique_salt)
            cipher_suite = Fernet(derived_key)
            
            # Encrypt the API key
            encrypted_data = cipher_suite.encrypt(api_key.encode())
            
            # Encode salt and encrypted data for storage
            salt_b64 = base64.urlsafe_b64encode(unique_salt).decode()
            encrypted_b64 = base64.urlsafe_b64encode(encrypted_data).decode()
            
            # Combine salt and encrypted data
            combined = f"{salt_b64}.{encrypted_b64}"
            
            return {
                'encrypted_api_key': combined,
                'encryption_algorithm': 'AES-256-GCM-PBKDF2',
                'key_hash': self.generate_key_hash(api_key),
                'key_preview': self.generate_key_preview(api_key)
            }
            
        except Exception as e:
            raise Exception(f"Encryption failed: {str(e)}")
    
    def decrypt_api_key(self, encrypted_data):
        """
        Decrypt Gemini API key
        Args: encrypted_data (string) - Combined salt.encrypted_data
        Returns: decrypted API key string
        """
        try:
            # Split salt and encrypted data
            if '.' not in encrypted_data:
                raise ValueError("Invalid encrypted data format")
            
            salt_b64, encrypted_b64 = encrypted_data.split('.', 1)
            
            # Decode salt and encrypted data
            salt = base64.urlsafe_b64decode(salt_b64.encode())
            encrypted_key = base64.urlsafe_b64decode(encrypted_b64.encode())
            
            # Derive the same key used for encryption
            derived_key = self._derive_key(salt)
            cipher_suite = Fernet(derived_key)
            
            # Decrypt the API key
            decrypted_data = cipher_suite.decrypt(encrypted_key)
            return decrypted_data.decode()
            
        except Exception as e:
            raise Exception(f"Decryption failed: {str(e)}")
    
    def generate_key_hash(self, api_key):
        """Generate SHA-256 hash of API key for duplicate detection"""
        return hashlib.sha256(api_key.encode()).hexdigest()
    
    def generate_key_preview(self, api_key):
        """Generate preview of API key for UI display"""
        if len(api_key) >= 8:
            return api_key[:4] + '*' * (len(api_key) - 8) + api_key[-4:]
        elif len(api_key) >= 4:
            return api_key[:4] + '*' * (len(api_key) - 4)
        else:
            return '*' * len(api_key)
    
    def validate_gemini_api_key(self, api_key):
        """Validate Gemini API key format"""
        if not api_key or not isinstance(api_key, str):
            return False, "API key must be a non-empty string"
        
        api_key = api_key.strip()
        
        # Gemini API keys start with 'AIza' and are 39 characters long
        if not api_key.startswith('AIza'):
            return False, "Gemini API key must start with 'AIza'"
        
        if len(api_key) != 39:
            return False, "Gemini API key must be exactly 39 characters long"
        
        # Check if it contains only valid characters
        import re
        if not re.match(r'^AIza[A-Za-z0-9_-]{35}$', api_key):
            return False, "Invalid characters in API key"
        
        return True, "Valid Gemini API key"

