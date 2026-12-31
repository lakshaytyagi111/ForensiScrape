"""
Applies migrations/*.sql in name order, each once. Runs at startup, or by hand:

    python -m app.migrate

MySQL cannot roll back CREATE/ALTER TABLE, so a file that fails half way is run again
from the top. Every statement must therefore be safe to repeat (IF NOT EXISTS; adding a
column or key that is already there is skipped).
"""
import logging
import re
from pathlib import Path

import pymysql

from app.config import Config
from app.db_pool import DatabasePool, get_db_connection

log = logging.getLogger(__name__)
ALREADY_THERE = (1060, 1061)  # duplicate column name, duplicate key name
NO_SUCH_TABLE = 1146
SLOWEST_STATEMENT = 3600  # seconds; an ALTER of a large table can take long
MIGRATIONS = Path(__file__).resolve().parents[1] / 'migrations'


def _statements(sql):
    sql = re.sub(r'--[^\n]*', '', sql)
    return [s.strip() for s in sql.split(';') if s.strip()]


def pending(folder=MIGRATIONS):
    """Names of the migrations that are not applied yet"""
    with get_db_connection() as conn, conn.cursor() as cursor:
        try:
            cursor.execute('SELECT name FROM schema_migrations')
        except pymysql.err.ProgrammingError as e:
            if e.args[0] != NO_SUCH_TABLE:
                raise
            done = set()
        else:
            done = {row['name'] for row in cursor.fetchall()}
    return sorted(path.name for path in folder.glob('*.sql') if path.name not in done)


def migrate(folder=MIGRATIONS):
    """Return the names of the migrations applied now"""
    # Its own connection: with the short timeout of the others, a slow statement would fail again and again
    pool = DatabasePool(
        size=1, host=Config.DB_HOST, port=Config.DB_PORT, user=Config.DB_USER, password=Config.DB_PASSWORD, database=Config.DB_NAME,
        connect_timeout=Config.DB_CONNECT_TIMEOUT, read_timeout=SLOWEST_STATEMENT, write_timeout=Config.DB_WRITE_TIMEOUT)
    try:
        return _migrate(pool, folder)
    finally:
        pool.close_all()


def _migrate(pool, folder):
    applied = []
    with pool.connection() as conn, conn.cursor() as cursor:
        # Two servers may start together; only one may migrate
        cursor.execute("SELECT GET_LOCK('forensiscrape_migrate', 5) AS locked")
        if not cursor.fetchone()['locked']:
            raise RuntimeError('Another process is migrating the database')
        try:
            cursor.execute(
                """CREATE TABLE IF NOT EXISTS schema_migrations (
                       name VARCHAR(190) NOT NULL PRIMARY KEY, applied_at DATETIME NOT NULL)""")
            cursor.execute('SELECT name FROM schema_migrations')
            done = {row['name'] for row in cursor.fetchall()}
            for path in sorted(folder.glob('*.sql')):
                if path.name in done:
                    continue
                log.info('Applying migration %s', path.name)
                for statement in _statements(path.read_text(encoding='utf-8')):
                    try:
                        cursor.execute(statement)
                    except pymysql.MySQLError as e:
                        if e.args[0] not in ALREADY_THERE:
                            raise
                cursor.execute('INSERT INTO schema_migrations VALUES (%s, NOW())', (path.name,))
                applied.append(path.name)
        finally:
            cursor.execute("DO RELEASE_LOCK('forensiscrape_migrate')")
    return applied


if __name__ == '__main__':
    print('Applied:', ', '.join(migrate()) or 'nothing, already up to date')
