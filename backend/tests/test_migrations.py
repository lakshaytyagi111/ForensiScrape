"""Migrations 010 and 011 on databases of different age, in the order in which they can arrive"""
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
    cursor.execute("INSERT INTO users (id, username, email, password_hash, role_id, created_at) VALUES (1, 'a', 'a@x.io', 'x', 1, NOW())")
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
    assert migrate_again(old, with_009) == NEW
    old.execute("SELECT failure_seen FROM scrape_jobs WHERE id = 'f'")
    assert old.fetchone()['failure_seen'] == 0
    if not with_009:  # it may still arrive later
        assert old.apply(lambda name: name < '012') == ['009_accounts.sql']


def migrate_again(old, with_009):
    return old.apply(lambda name: name < '012' and (with_009 or not name.startswith('009')))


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
