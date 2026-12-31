"""
Unit tests need nothing. The database tests need an empty MySQL/MariaDB server:
    TEST_DB_PORT=3306 TEST_DB_USER=root TEST_DB_PASSWORD=... pytest
They create and drop their own database, and are skipped if TEST_DB_PORT is not set.
"""
from gevent import monkey
monkey.patch_all()

import os
import socketserver
import struct
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TEST_DB = f'forensiscrape_pytest_{os.getpid()}'  # test files can run at the same time


class FakeTor(socketserver.ThreadingTCPServer):
    """A SOCKS5 proxy that answers as the target site itself. The hostname picks the behaviour."""
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, port=0):
        self.seen = []   # (circuit login, hostname, request headers)
        self.pages = {}  # hostname -> bytes, or a function returning bytes
        super().__init__(('127.0.0.1', port), FakeTorHandler)
        self.port = self.server_address[1]
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def handle_error(self, request, client_address):
        pass  # clients hang up on purpose in many tests

    def stop(self):
        self.shutdown()
        self.server_close()


class FakeTorHandler(socketserver.StreamRequestHandler):
    def handle(self):
        read, write = self.rfile.read, self.wfile.write
        greeting = read(2)
        if len(greeting) < 2:
            return  # a port check, not a request
        read(greeting[1])
        write(b'\x05\x02')
        read(1)
        login = read(read(1)[0])
        read(read(1)[0])
        write(b'\x01\x00')
        assert read(4)[3] == 3, 'hostname was resolved locally: DNS leak'
        host = read(read(1)[0]).decode()
        struct.unpack('>H', read(2))
        write(b'\x05\x00\x00\x01\0\0\0\0\0\0')
        headers = []
        while line := self.rfile.readline().strip():
            headers.append(line.decode())
        self.server.seen.append((login, host, headers))
        host_and_path = host + headers[0].split(' ')[1]

        default = self.server.pages.get(host, b'<title>ok</title><a href="/x">x</a>')
        page = self.server.pages.get(host_and_path, default)
        page = page() if callable(page) else page
        if host == 'slow.test':
            write(b'HTTP/1.1 200 OK\r\n')
            for _ in range(100):
                write(b'X-Drip: 1\r\n')
                time.sleep(0.2)
        elif host == 'endless.test':
            write(b'HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n')
            while True:
                write(b'a' * 65536)
        elif page.startswith(b'HTTP/'):
            write(page)
        else:
            write(b'HTTP/1.1 200 OK\r\nSet-Cookie: id=1\r\nConnection: close\r\n\r\n' + page)


tor_server = FakeTor()
os.environ.update(
    PYTHON_DOTENV_DISABLED='1',  # a local .env must not change the tests
    SECRET_KEY='t' * 64, FLASK_ENV='testing', GENAI_MASTER_KEY='test', GENAI_SALT='test',
    TOR_SOCKS_HOST='127.0.0.1', TOR_SOCKS_PORT=str(tor_server.port),
    SCRAPE_TIMEOUT='2', SCRAPE_DEADLINE='3', MAX_HTML_SIZE='3000000', JOB_LEASE_SECONDS='2',
    DB_HOST='127.0.0.1', DB_PORT=os.getenv('TEST_DB_PORT', '1'), DB_NAME=TEST_DB, TEST_DB_NAME=TEST_DB,
    DB_USER=os.getenv('TEST_DB_USER', 'root'), DB_PASSWORD=os.getenv('TEST_DB_PASSWORD', ''),
    # Must be ignored: a proxy variable must never pull traffic out of Tor
    HTTP_PROXY='http://127.0.0.1:1', HTTPS_PROXY='http://127.0.0.1:1', ALL_PROXY='http://127.0.0.1:1',
)


@pytest.fixture
def tor():
    tor_server.seen.clear()
    tor_server.pages.clear()
    return tor_server


@pytest.fixture
def manager(tor):
    from app.utils.tor_manager import TorConnectionManager
    TorConnectionManager.down_since = None  # shared by all managers
    manager = TorConnectionManager()
    manager.connection_established = True
    return manager


@pytest.fixture(scope='session')
def database():
    if not os.getenv('TEST_DB_PORT'):
        pytest.skip('TEST_DB_PORT is not set')
    import pymysql
    from pymysql.constants import CLIENT
    conn = pymysql.connect(host='127.0.0.1', port=int(os.environ['DB_PORT']), user=os.environ['DB_USER'],
                           password=os.environ['DB_PASSWORD'], autocommit=True,
                           client_flag=CLIENT.MULTI_STATEMENTS, cursorclass=pymysql.cursors.DictCursor)
    cursor = conn.cursor()
    cursor.execute(f'DROP DATABASE IF EXISTS {TEST_DB}; CREATE DATABASE {TEST_DB} CHARACTER SET utf8mb4; USE {TEST_DB}')
    while cursor.nextset():
        pass
    from app.migrate import migrate
    assert migrate() and not migrate()
    yield cursor
    from app.db_pool import db_pool
    db_pool.close_all()
    cursor.execute(f'DROP DATABASE {TEST_DB}')


@pytest.fixture
def db(database, manager):
    """Clean tables, two users with an API key each, and a ready Tor manager"""
    import app.extensions as extensions
    import app.run  # noqa: F401  (creates the app)
    extensions.tor_manager = manager
    database.execute('SET FOREIGN_KEY_CHECKS = 0')  # else TRUNCATE is refused
    for table in ('scrape_jobs', 'scraping_sessions', 'scraped_urls', 'scraped_images', 'scraped_emails',
                  'scraped_crypto_addresses', 'scraped_redirects', 'users', 'api_keys', 'user_gemini_api_keys', 'user_settings',
                  'page_captures', 'page_fingerprints', 'similarity_index', 'crawl_sites', 'crawl_pages', 'crawl_captures',
                  'crawl_links', 'crawl_log', 'agent_runs', 'forum_maps', 'chats', 'cases', 'case_items', 'watches', 'alerts',
                  'blocked_hosts', 'setup_links', 'user_limits', 'removed_pages', 'run_pages', 'case_item_pages',
                  'chat_requests', 'site_users'):
        database.execute(f'TRUNCATE {table}')
    database.execute('SET FOREIGN_KEY_CHECKS = 1')
    database.execute("""UPDATE crawler_settings SET enabled = 0, active_from = NULL, active_to = NULL,
                        max_requests_per_day = 2000, requests_today = 0, requests_day = NULL""")
    database.execute("""UPDATE agent_settings SET enabled = 0, auto_triage = 0, auto_forums = 0, model = 'gemma4:e4b',
                        max_runs_per_day = 200, runs_today = 0, runs_day = NULL""")
    database.execute('REPLACE INTO install_settings (id) VALUES (1)')
    database.execute("""INSERT INTO users (id, username, password_hash, role_id, created_at, is_active)
                        VALUES (99, '(deleted)', '!', 1, NOW(), 0)""")  # as in migrations/009
    from app.models.settings_model import SettingsModel
    from app.utils.blocklist import blocklist
    SettingsModel.forget()
    blocklist.forget()
    from app.routes import auth_routes
    from app.utils.auth_utils import hash_password
    auth_routes.account_failures._failures.clear()
    auth_routes.address_failures._failures.clear()
    auth_routes.new_accounts._failures.clear()
    for user in (1, 2):
        database.execute("""INSERT INTO users (id, username, email, password_hash, role_id, created_at, is_active)
                            VALUES (%s, %s, %s, %s, 1, NOW(), 1)""",
                         (user, f'user{user}', f'u{user}@x.io', hash_password('password1')))
        database.execute('INSERT INTO api_keys VALUES (%s, %s, %s, NOW(), NOW() + INTERVAL 9 DAY, 0)',
                         (user, user, f'key{user}'))
    return database


@pytest.fixture
def client(db):
    from app.run import app

    def login(user_id=1):
        client = app.test_client()
        with client.session_transaction() as session:
            session['user_id'] = user_id
        return client
    return login
