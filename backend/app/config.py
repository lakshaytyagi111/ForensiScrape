import os
from urllib.parse import urlsplit
from dotenv import load_dotenv
import datetime
load_dotenv()
timeout = 10


def secret(name):
    """The variable NAME, else the content of the file that NAME_FILE names: with Docker, secrets are not in the environment"""
    value, path = os.getenv(name), os.getenv(f'{name}_FILE')
    if value or not path:
        return value
    try:
        with open(path, encoding='utf-8') as file:
            return file.read().strip()
    except OSError as e:
        raise RuntimeError(f'{name}_FILE cannot be read: {e}') from None


def site_address(value):
    """
    Where users open the app, as a browser writes it in Origin, or None if it is not set.

    Plain http is accepted for this computer only: production has Secure cookies, and passwords would be readable on the way.
    """
    if not value or not value.strip():
        return None
    value = value.strip().rstrip('/').lower()
    try:
        url = urlsplit(value)
        valid = url.scheme in ('http', 'https') and url.hostname and value == f'{url.scheme}://{url.netloc}' and '@' not in value
        url.port  # raises ValueError if it is no port
    except ValueError:
        valid = False
    if not valid:
        raise RuntimeError('SITE_ADDRESS must look like https://forensics.example.org, without a path')
    if url.scheme == 'http' and url.hostname not in ('localhost', '127.0.0.1'):
        raise RuntimeError('SITE_ADDRESS: use https:// for an address that other computers can reach')
    return value


class Config:
    """Base configuration"""
    # Application
    APP_NAME = 'ForensiScrape'
    
    # Security
    SITE_ADDRESS = site_address(os.getenv('SITE_ADDRESS'))
    SECRET_KEY = secret('SECRET_KEY')  # checked at startup by validate_secret_key()
    SESSION_COOKIE_SECURE = os.getenv('SESSION_COOKIE_SECURE', 'False').lower() == 'true'
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    # Reverse proxies in front of the app. Too high lets clients fake their address; 0 if there are none
    TRUSTED_PROXIES = int(os.getenv('TRUSTED_PROXIES', 1))
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_DURATION = datetime.timedelta(days=14)
    
    # SECRET_KEY            =       os.getenv('SECRET_KEY')

    DB_CHARSET              =       os.getenv('DB_CHARSET')
    DB_NAME                 =       os.getenv('DB_NAME')
    DB_HOST                 =       os.getenv('DB_HOST')
    DB_PASSWORD             =       secret('DB_PASSWORD')
    DB_PORT                 =       int(os.getenv('DB_PORT') or 3306)
    DB_USER                 =       os.getenv('DB_USER')
    DB_CONNECT_TIMEOUT      =       timeout
    DB_READ_TIMEOUT         =       timeout
    DB_WRITE_TIMEOUT        =       timeout
    DB_POOL_SIZE            =       int(os.getenv('DB_POOL_SIZE', 10))

    # GenAI Configuration
    GENAI_API_KEY = os.getenv('GENAI_API_KEY')
    GENAI_MODEL = os.getenv('GENAI_MODEL', 'default-model')
    GENAI_MASTER_KEY = secret('GENAI_MASTER_KEY')
    GENAI_SALT = secret('GENAI_SALT')
    
    # Agents: language model on this computer or the private network, never a public address
    OLLAMA_URL = os.getenv('OLLAMA_URL', 'http://127.0.0.1:11434')

    # Web Scraping
    MAX_HTML_SIZE = int(os.getenv('MAX_HTML_SIZE', 10 * 1024 * 1024))  # 10MB max HTML size
    SCRAPE_TIMEOUT = int(os.getenv('SCRAPE_TIMEOUT', 30))  # seconds without any data
    SCRAPE_DEADLINE = int(os.getenv('SCRAPE_DEADLINE', 90))  # seconds for a whole fetch, redirects included
    SCRAPE_REUSE_HOURS = int(os.getenv('SCRAPE_REUSE_HOURS', 24))  # share a finished scrape this long; 0 = never

    # Scrape queue
    SCRAPE_WORKERS = int(os.getenv('SCRAPE_WORKERS', 3))  # scrapes at the same time
    CRAWLER_WORKERS = int(os.getenv('CRAWLER_WORKERS', 2))  # sites crawled at the same time
    JOB_MAX_ATTEMPTS = int(os.getenv('JOB_MAX_ATTEMPTS', 3))
    JOB_LEASE_SECONDS = int(os.getenv('JOB_LEASE_SECONDS', 60))  # a crashed scrape restarts after this
    TOR_WAIT_SECONDS = int(os.getenv('TOR_WAIT_SECONDS', 600))  # how long a job waits for Tor to come back
    # Ceilings of the server. Administrators set the limits of users below them, in the panel
    MAX_ACTIVE_JOBS = int(os.getenv('MAX_ACTIVE_JOBS', 200))  # of everybody together
    MAX_ACTIVE_JOBS_PER_USER = int(os.getenv('MAX_ACTIVE_JOBS_PER_USER', 50))

    # Sites whose pages may open a live-update socket
    ALLOWED_ORIGINS = (os.getenv('ALLOWED_ORIGINS') or SITE_ADDRESS or 'http://localhost:5173').split(',')
    
    # Tor
    TOR_SOCKS_HOST = os.getenv('TOR_SOCKS_HOST', '127.0.0.1')
    TOR_SOCKS_PORT = int(os.getenv('TOR_SOCKS_PORT', 9050))
    TOR_ROTATE_AFTER = int(os.getenv('TOR_ROTATE_AFTER', 10))  # requests per circuit
    TOR_USER_AGENT = os.getenv(
        'TOR_USER_AGENT',
        'Mozilla/5.0 (Windows NT 10.0; rv:140.0) Gecko/20100101 Firefox/140.0'
    )

    # File Storage
    UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB max upload size
    
    # Logging
    LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO')
    

class DevelopmentConfig(Config):
    """Development configuration"""
    DEBUG = True
    LOG_LEVEL = 'DEBUG'
    TESTING = False


class TestingConfig(Config):
    """Testing configuration"""
    DEBUG = False
    TESTING = True
    # Use a test database
    DB_NAME = os.getenv('TEST_DB_NAME', 'forensiscrape_test')
    # Use in-memory session
    WTF_CSRF_ENABLED = False


class ProductionConfig(Config):
    """Production configuration"""
    DEBUG = False
    TESTING = False
    # Always, except on this computer without HTTPS: there, some browsers would drop the login
    SESSION_COOKIE_SECURE = not (Config.SITE_ADDRESS or '').startswith('http://')


# Configuration dictionary
config_dict = {
    'development': DevelopmentConfig,
    'testing': TestingConfig,
    'production': ProductionConfig
}

def validate_secret_key(key):
    """Refuse to start with a missing or guessable key: it signs the login sessions"""
    if not key or len(key) < 32 or key == 'development-secret-key':
        raise RuntimeError(
            'SECRET_KEY must be set to a random value of at least 32 characters. '
            'Generate one with: python -c "import secrets; print(secrets.token_hex(32))"'
        )

# Get the active configuration
def get_config():
    """Get the current configuration"""
    env = os.getenv('FLASK_ENV', 'development')
    return config_dict.get(env, DevelopmentConfig)