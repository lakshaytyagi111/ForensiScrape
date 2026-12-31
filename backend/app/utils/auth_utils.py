import hashlib
import os
import secrets
import bcrypt

NO_PASSWORD = '!'  # saved instead of a hash while an account waits for its setup link

def hash_password(password):
    """
    Hash a password using bcrypt for secure storage
    
    Args:
        password: The password to hash
        
    Returns:
        str: Hashed password string
    """
    # Convert password to bytes if it's not already
    if isinstance(password, str):
        password = password.encode('utf-8')
    password = password[:72]  # bcrypt's limit; newer versions raise instead of cutting
    
    # Generate salt and hash the password
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password, salt)
    
    # Return the hashed password as a string
    return hashed.decode('utf-8')

def verify_password(password, hashed_password):
    """
    Verify a password against its hash
    
    Args:
        password: The password to check
        hashed_password: The hashed password to check against
        
    Returns:
        bool: True if password matches, False otherwise
    """
    if hashed_password == NO_PASSWORD:
        # Take as long as for a real password, so timing does not reveal accounts without one
        verify_password(password, NOBODY_HASH)
        return False

    # Convert password to bytes if it's not already
    if isinstance(password, str):
        password = password.encode('utf-8')
    password = password[:72]
    
    # Convert hashed_password to bytes if it's not already
    if isinstance(hashed_password, str):
        hashed_password = hashed_password.encode('utf-8')
    
    # Check if the password matches the hash
    return bcrypt.checkpw(password, hashed_password)


NOBODY_HASH = hash_password(secrets.token_hex(16))
