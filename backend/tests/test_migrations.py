"""Migrations 010 to 016 on databases of different age, in the order in which they can arrive"""
import os
import shutil

import pytest

from app.config import Config
from app.migrate import MIGRATIONS, migrate

NEW = ['010_job_alerts.sql', '011_saved_copy.sql']


@pytest.fixture
def old(database, monkeypatch, tmp_path):
    """A second, empty database, and a function that applies only the migrations it is given"""
    import pymysql
    name = f"{os.environ['TEST_DB_NAME']}_old"
    conn = pymysql.connect(host='127.0.0.1', port=int(os.environ['DB_PORT']), user=os.environ['DB_USER'], password=os.environ['DB_PASSWORD'],
                           autocommit=True, cursorclass=pymysql.cursors.DictCursor)
    cursor = conn.cursor()
    cursor.execute(f'DROP DATABASE IF EXISTS {name}')
    cursor.execute(f'CREATE DATABASE {name} CHARACTER SET utf8mb4')
    cursor.execute(f'USE {name}')
    monkeypatch.setattr(Config, 'DB_NAME', name)

    def apply(wanted):
        for path in MIGRATIONS.glob('*.sql'):
            if wanted(path.name):
                shutil.copy(path, tmp_path)
        return migrate(tmp_path)
    cursor.apply = apply
    yield cursor
    cursor.execute(f'DROP DATABASE {name}')
    conn.close()


def fill(cursor):
    cursor.execute("INSERT INTO users (id, username, email, password_hash, role_id, created_at) VALUES (50, 'a', 'a@x.io', 'x', 1, NOW())")
    cursor.execute("""INSERT INTO scrape_jobs (id, user_id, api_key_id, url, url_hash, status, message, run_after, created_at, updated_at)
                      VALUES ('f', 1, 1, 'u', 'h', 'failed', 'old', NOW(), NOW(), NOW()), ('q', 1, 1, 'u', 'i', 'queued', NULL, NOW(), NOW(), NOW())""")
    cursor.execute("""INSERT INTO page_captures (session_id, host, fetched_at, body_sha256, body_bytes, charset, is_exact, response_headers, extractor_version)
                      VALUES (1, 'a.test', NOW(), REPEAT('a', 64), 5, 'utf-8', 1, '[]', 1)""")


def check(cursor):
    cursor.execute('SELECT id, status, message, failure_seen FROM scrape_jobs ORDER BY id')
    assert [tuple(r.values()) for r in cursor.fetchall()] == [('f', 'failed', 'old', 1), ('q', 'queued', None, 1)]  # old failures stay quiet
    cursor.execute('SELECT body_sha256, is_exact, removed_data, saved_sha256 FROM page_captures')
    assert [tuple(r.values()) for r in cursor.fetchall()] == [('a' * 64, 1, 0, None)]  # nothing is claimed about older pages


@pytest.mark.parametrize('with_009', [True, False])
def test_a_database_with_data(old, with_009):
    old.apply(lambda name: name < '009')
    fill(old)
    applied = old.apply(lambda name: name < '012' and (with_009 or not name.startswith('009')))
    assert applied[-2:] == NEW and len(applied) == 2 + with_009
    check(old)
    assert old.apply(lambda name: name < '012' and (with_009 or not name.startswith('009'))) == []
    # Applied again after a crash before the note that they are done
    old.execute('DELETE FROM schema_migrations WHERE name IN %s', (NEW,))
    old.execute("UPDATE scrape_jobs SET failure_seen = 0 WHERE id = 'f'")
    assert old.apply(lambda name: name < '012' and (with_009 or not name.startswith('009'))) == NEW
    old.execute("SELECT failure_seen FROM scrape_jobs WHERE id = 'f'")
    assert old.fetchone()['failure_seen'] == 0
    if not with_009:  # it may still arrive later
        assert old.apply(lambda name: name < '012') == ['009_accounts.sql']


@pytest.mark.parametrize('with_009', [True, False])
def test_an_empty_database(old, with_009):
    assert old.apply(lambda name: name < '012' and (with_009 or not name.startswith('009')))[-2:] == NEW
    fill(old)
    check(old)


def test_the_written_rollback_works(old):
    import re
    old.apply(lambda name: name < '012')
    for name in NEW:
        text = (MIGRATIONS / name).read_text(encoding='utf-8')
        for statement in re.search('Rollback: (.*)', text)[1].split(';'):
            if statement.strip():
                old.execute(statement)
    old.execute("DELETE FROM schema_migrations WHERE name IN %s", (NEW,))
    assert old.apply(lambda name: name < '012') == NEW


LIMITS = {'scrapes_per_hour': 60, 'scrapes_per_day': 300, 'active_scrapes': 5, 'questions_per_day': 200}


def limits_of(cursor):
    cursor.execute(f"SELECT {', '.join(LIMITS)} FROM install_settings")
    return cursor.fetchall()


def test_limits_on_a_database_with_data(old):
    old.apply(lambda name: name < '012')
    fill(old)
    old.execute("""INSERT INTO scrape_jobs (id, user_id, api_key_id, url, url_hash, status, reused, run_after, created_at, updated_at)
                   VALUES ('r', 1, 1, 'u', 'j', 'done', 1, NOW(), NOW(), NOW())""")
    old.execute("UPDATE install_settings SET operator_name = 'Lab'")
    assert old.apply(lambda name: name < '013') == ['012_limits.sql']
    assert old.apply(lambda name: name < '013') == []
    assert limits_of(old) == [LIMITS]
    old.execute('SELECT id, api_key_id, counted FROM scrape_jobs ORDER BY id')
    assert [tuple(r.values()) for r in old.fetchall()] == [('f', 1, 1), ('q', 1, 1), ('r', 1, 0)]  # the key of old jobs stays
    old.execute('SELECT questions_day, questions_today FROM users WHERE id = 50')
    assert old.fetchone() == {'questions_day': None, 'questions_today': 0}

    # Applied again after a crash before the note that it is done
    old.execute('UPDATE install_settings SET scrapes_per_day = NULL, active_scrapes = 9')
    old.execute("INSERT INTO user_limits VALUES (50, 'scrapes_per_day', 7)")
    old.execute("UPDATE scrape_jobs SET counted = 0, api_key_id = NULL WHERE id = 'f'")
    old.execute("DELETE FROM schema_migrations WHERE name = '012_limits.sql'")
    assert old.apply(lambda name: name < '013') == ['012_limits.sql']
    assert limits_of(old) == [{**LIMITS, 'scrapes_per_day': None, 'active_scrapes': 9}]
    old.execute('SELECT value FROM user_limits')
    assert old.fetchall() == [{'value': 7}]
    old.execute("SELECT counted, api_key_id FROM scrape_jobs WHERE id = 'f'")
    assert old.fetchone() == {'counted': 0, 'api_key_id': None}
    old.execute("SELECT operator_name FROM install_settings")
    assert old.fetchone()['operator_name'] == 'Lab'


def test_limits_on_an_empty_database_and_back(old):
    import re
    assert old.apply(lambda name: name < '013')[-1] == '012_limits.sql'
    assert limits_of(old) == [LIMITS]
    comment = re.sub('^-- ?', '', (MIGRATIONS / '012_limits.sql').read_text(encoding='utf-8'), flags=re.M)
    for statement in re.search(r'Rollback: (.*?)\n\(', comment, re.S)[1].split(';'):
        if statement.strip():
            old.execute(statement)
    old.execute("""INSERT INTO scrape_jobs (id, user_id, api_key_id, url, url_hash, run_after, created_at, updated_at)
                   VALUES ('a', 1, 1, 'u', 'h', NOW(), NOW(), NOW())""")  # as the older version writes it
    old.execute("DELETE FROM schema_migrations WHERE name = '012_limits.sql'")
    assert old.apply(lambda name: name < '013') == ['012_limits.sql']
    assert limits_of(old) == [LIMITS]


REMOVED = '013_removed_pages.sql'


def new_settings(cursor):
    cursor.execute('SELECT require_blocklist, stop_terms_for_users, account_comparison, page_links_filled FROM install_settings')
    return tuple(cursor.fetchone().values())


def visible(cursor):
    cursor.execute('SELECT id FROM visible_sessions ORDER BY id')
    return [row['id'] for row in cursor.fetchall()]


def add_pages(cursor):
    cursor.execute("""INSERT INTO scraping_sessions (id, user_id, original_url, final_url, title, scraped_at)
                      VALUES (1, 50, 'http://a.test/', 'http://a.test/', 'A', NOW()), (2, 50, 'http://b.test/', 'http://b.test/', 'B', NOW())""")


@pytest.mark.parametrize('compares', [True, False])
def test_removed_pages_on_a_database_with_data(old, compares):
    old.apply(lambda name: name < '013')
    fill(old)
    add_pages(old)
    old.execute("INSERT INTO blocked_hosts (host_md5) VALUES (UNHEX(MD5('x.onion')))")
    if compares:
        old.execute("INSERT INTO forum_maps (host, software, rules, run_id, approved_by, approved_at) VALUES ('a.test', 'other', '{}', 1, 50, NOW())")
    assert old.apply(lambda name: name < '014') == [REMOVED] and old.apply(lambda name: name < '014') == []
    assert new_settings(old) == (1, 1, int(compares), 0) and visible(old) == [1, 2]
    old.execute('SELECT source FROM blocked_hosts')
    assert old.fetchall() == [{'source': 1}]
    old.execute("INSERT INTO removed_pages (session_id, state, reason, hidden_at) VALUES (1, 'hidden', 'report', NOW()), (2, 'kept', 'report', NOW())")
    assert visible(old) == [2]

    # Applied again after an administrator decided otherwise
    old.execute('UPDATE install_settings SET account_comparison = 0, require_blocklist = 0, page_links_filled = 1')
    old.execute('DELETE FROM schema_migrations WHERE name = %s', (REMOVED,))
    assert old.apply(lambda name: name < '014') == [REMOVED]
    assert new_settings(old) == (0, 1, 0, 1) and visible(old) == [2]


def test_removed_pages_on_an_empty_database_and_back(old):
    import re
    assert old.apply(lambda name: name < '014')[-1] == REMOVED
    assert new_settings(old) == (1, 1, 0, 0)
    comment = re.search(r'Rollback: (.*?)\n-- \(', (MIGRATIONS / REMOVED).read_text(encoding='utf-8'), re.S)[1].replace('\n--', ' ')
    for statement in filter(str.strip, comment.split(';')):
        old.execute(statement)
    old.execute("""SELECT TABLE_NAME AS name FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()
                   AND TABLE_NAME IN ('removed_pages', 'run_pages', 'case_item_pages', 'visible_sessions')""")
    assert old.fetchall() == ()
    old.execute('DELETE FROM schema_migrations WHERE name = %s', (REMOVED,))
    assert old.apply(lambda name: name < '014') == [REMOVED]


HOLD = '014_case_hold.sql'


def hold_schema(cursor):
    cursor.execute("""SELECT CONCAT(TABLE_NAME, '.', COLUMN_NAME) AS name FROM information_schema.COLUMNS
                      WHERE TABLE_SCHEMA = DATABASE() AND COLUMN_NAME IN ('hold_at', 'hold_by')
                      UNION SELECT DISTINCT INDEX_NAME FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = DATABASE()
                      AND INDEX_NAME IN ('idx_jobs_session', 'idx_pages_session', 'idx_alerts_session')""")
    return {row['name'] for row in cursor.fetchall()}


def test_case_hold_on_a_database_with_data(old):
    old.apply(lambda name: name < '014')
    old.execute("INSERT INTO cases (id, user_id, title, notes, created_at, updated_at) VALUES (7, 1, 't', 'n', NOW(), NOW())")
    assert old.apply(lambda name: name < '015') == [HOLD] and old.apply(lambda name: name < '015') == []
    old.execute('UPDATE cases SET hold_at = NOW(), hold_by = 1')
    old.execute('DELETE FROM schema_migrations WHERE name = %s', (HOLD,))
    assert old.apply(lambda name: name < '015') == [HOLD]  # again after a stop: the hold stays
    old.execute('SELECT title, notes, hold_by, hold_at IS NULL AS free FROM cases')
    assert old.fetchall() == [{'title': 't', 'notes': 'n', 'hold_by': 1, 'free': 0}]


def test_case_hold_on_an_empty_database_and_back(old):
    import re
    assert old.apply(lambda name: name < '015')[-1] == HOLD
    whole = hold_schema(old)
    assert len(whole) == 5
    comment = re.search(r'Rollback: (.*?)\n-- \(', (MIGRATIONS / HOLD).read_text(encoding='utf-8'), re.S)[1].replace('\n--', ' ')
    for statement in filter(str.strip, comment.split(';')):
        old.execute(statement)
    assert hold_schema(old) == set()
    old.execute('DELETE FROM schema_migrations WHERE name = %s', (HOLD,))
    assert old.apply(lambda name: name < '015') == [HOLD] and hold_schema(old) == whole


REQUESTS = '015_chat_requests.sql'


def request_schema(cursor):
    cursor.execute("""SELECT TABLE_NAME AS t, COLUMN_NAME AS c FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                      AND (TABLE_NAME IN ('chat_requests', 'site_users') OR COLUMN_NAME LIKE 'chat\\_%'  AND TABLE_NAME = 'install_settings')""")
    return {(row['t'], row['c']) for row in cursor.fetchall()}


def test_chat_requests_on_a_database_with_data_and_back(old):
    import re
    old.apply(lambda name: name < '015')
    old.execute("INSERT INTO chats (id, user_id, title, created_at, updated_at) VALUES (7, 1, 't', NOW(), NOW())")
    assert old.apply(lambda name: name < '016') == [REQUESTS] and old.apply(lambda name: name < '016') == []
    old.execute('SELECT chat_scrape, chat_crawl, chat_crawl_pages FROM install_settings')
    assert old.fetchall() == [{'chat_scrape': 'everyone', 'chat_crawl': 'everyone', 'chat_crawl_pages': 50}]
    insert = "INSERT INTO chat_requests (chat_id, user_id, kind, url, url_hash, origin, created_at, expires_at) VALUES (7, 1, 'scrape', 'u', 'h', 'typed', NOW(), NOW())"
    old.execute(insert)
    old.execute("UPDATE install_settings SET chat_crawl = 'off'")
    old.execute('DELETE FROM schema_migrations WHERE name = %s', (REQUESTS,))
    assert old.apply(lambda name: name < '016') == [REQUESTS]  # again after a stop: nothing is lost
    old.execute('SELECT status, chat_crawl FROM chat_requests, install_settings')
    assert old.fetchall() == [{'status': 'draft', 'chat_crawl': 'off'}]
    old.execute('DELETE FROM chats')
    old.execute('SELECT COUNT(*) AS n FROM chat_requests')
    assert old.fetchone()['n'] == 0

    whole = request_schema(old)
    comment = re.search(r'Rollback: (.*?)\nCREATE', (MIGRATIONS / REQUESTS).read_text(encoding='utf-8'), re.S)[1].replace('\n--', ' ')
    for statement in filter(str.strip, comment.split(';')):
        old.execute(statement)
    assert request_schema(old) == set()
    old.execute('DELETE FROM schema_migrations WHERE name = %s', (REQUESTS,))
    assert old.apply(lambda name: name < '016') == [REQUESTS] and request_schema(old) == whole


RETENTION = '016_retention.sql'


def retention_schema(cursor):
    cursor.execute("""SELECT CONCAT(TABLE_NAME, '.', COLUMN_NAME) AS name FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                      AND (COLUMN_NAME LIKE 'keep\\_%' OR COLUMN_NAME LIKE 'deletion\\_%')
                      UNION SELECT DISTINCT INDEX_NAME FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = DATABASE()
                      AND INDEX_NAME = 'idx_sessions_time'""")
    return {row['name'] for row in cursor.fetchall()}


@pytest.mark.parametrize('filled', [True, False])
def test_retention_is_off_after_an_update_and_back(old, filled):
    import re
    old.apply(lambda name: name < '016')
    if filled:
        fill(old)
        old.execute("UPDATE install_settings SET operator_name = 'Lab'")
        old.execute("INSERT INTO request_logs (endpoint, method, timestamp, status_code) VALUES ('x', 'GET', '2020-01-01', 200)")
        old.execute("INSERT INTO scraping_sessions (user_id, original_url, final_url, scraped_at) VALUES (50, 'u', 'u', '2020-01-01')")
    assert old.apply(lambda name: name < '017') == [RETENTION] and old.apply(lambda name: name < '017') == []
    old.execute('SELECT keep_logs_days, keep_pages_days, keep_pages_since FROM install_settings')
    assert old.fetchall() == [{'keep_logs_days': None, 'keep_pages_days': None, 'keep_pages_since': None}]
    old.execute('SELECT COUNT(*) AS n FROM users WHERE deletion_at IS NOT NULL')
    assert old.fetchone()['n'] == 0

    old.execute('UPDATE install_settings SET keep_logs_days = 90')
    old.execute('DELETE FROM schema_migrations WHERE name = %s', (RETENTION,))
    assert old.apply(lambda name: name < '017') == [RETENTION]  # again after a stop
    old.execute('SELECT keep_logs_days FROM install_settings')
    assert old.fetchone() == {'keep_logs_days': 90}
    for table in ('request_logs', 'scraping_sessions'):
        old.execute(f'SELECT COUNT(*) AS n FROM {table}')
        assert old.fetchone()['n'] == int(filled)

    whole = retention_schema(old)
    assert len(whole) == 6
    comment = re.search(r'Rollback: (.*?)\n-- \(', (MIGRATIONS / RETENTION).read_text(encoding='utf-8'), re.S)[1].replace('\n--', ' ')
    for statement in filter(str.strip, comment.split(';')):
        old.execute(statement)
    assert retention_schema(old) == set()
    old.execute('DELETE FROM schema_migrations WHERE name = %s', (RETENTION,))
    assert old.apply(lambda name: name < '017') == [RETENTION] and retention_schema(old) == whole


def test_the_view_has_every_column(old):
    """A later migration that adds a column to scraping_sessions must create the view again"""
    old.apply(lambda name: True)
    old.execute("""SELECT COLUMN_NAME AS name, TABLE_NAME AS part FROM information_schema.COLUMNS
                   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('scraping_sessions', 'visible_sessions')""")
    columns = {}
    for row in old.fetchall():
        columns.setdefault(row['part'], set()).add(row['name'])
    assert columns['visible_sessions'] == columns['scraping_sessions']


def test_the_rights_of_a_normal_installation_are_enough(old, monkeypatch):
    """setup-local.ps1 and the MariaDB image give their user all rights on this one database, and nothing else"""
    import pymysql
    name = Config.DB_NAME
    old.execute("DROP USER IF EXISTS 'fs_test'@'%'")
    old.execute("CREATE USER 'fs_test'@'%' IDENTIFIED BY 'invented'")
    old.execute(f"GRANT ALL PRIVILEGES ON `{name}`.* TO 'fs_test'@'%'")
    try:
        monkeypatch.setattr(Config, 'DB_USER', 'fs_test')
        monkeypatch.setattr(Config, 'DB_PASSWORD', 'invented')
        assert old.apply(lambda n: True)[-4:] == [REMOVED, HOLD, REQUESTS, RETENTION]
        old.execute('DELETE FROM schema_migrations WHERE name IN (%s, %s, %s, %s)', (REMOVED, HOLD, REQUESTS, RETENTION))
        assert old.apply(lambda n: True) == [REMOVED, HOLD, REQUESTS, RETENTION]  # CREATE OR REPLACE needs DROP as well
        conn = pymysql.connect(host='127.0.0.1', port=Config.DB_PORT, user='fs_test', password='invented', database=name, autocommit=True)
        with conn.cursor() as cursor:
            cursor.execute('SELECT COUNT(*) FROM visible_sessions')
            assert cursor.fetchone() == (0,)
        conn.close()
    finally:
        old.execute("DROP USER 'fs_test'@'%'")
