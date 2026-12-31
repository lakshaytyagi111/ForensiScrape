import logging
import threading
import time
from collections import deque
from contextlib import contextmanager
from functools import wraps

import pymysql
from pymysql.cursors import DictCursor

from app.config import Config
from app.errors import DatabaseUnavailable

log = logging.getLogger(__name__)


class DatabasePool:
    """
    Bounded MySQL pool.

    Connections open on demand, so the app starts (and recovers) with the database
    down. A connection that saw an error is closed, never reused.
    """

    PING_AFTER_IDLE = 30  # seconds

    def __init__(self, size, acquire_timeout=5, **connect_args):
        self._connect_args = connect_args
        self._acquire_timeout = acquire_timeout
        self._idle = deque()  # (connection, time returned)
        self._slots = threading.BoundedSemaphore(size)

    def _connect(self):
        try:
            return pymysql.connect(cursorclass=DictCursor, autocommit=True, charset='utf8mb4', **self._connect_args)
        except pymysql.Error as e:
            log.error('Database connection failed: %s', e)
            raise DatabaseUnavailable('The database is not available') from e

    def _checkout(self):
        while self._idle:
            conn, returned_at = self._idle.pop()
            if time.monotonic() - returned_at < self.PING_AFTER_IDLE:
                return conn
            try:
                conn.ping(reconnect=False)
                return conn
            except Exception:
                self._close(conn)
        return self._connect()

    @staticmethod
    def _close(conn):
        try:
            conn.close()
        except Exception:
            pass  # already closed

    @contextmanager
    def connection(self):
        if not self._slots.acquire(timeout=self._acquire_timeout):
            raise DatabaseUnavailable('The database is busy')
        conn = None
        healthy = False
        try:
            conn = self._checkout()
            yield conn
            healthy = conn.open
        finally:
            if conn is not None:
                if healthy:
                    self._idle.append((conn, time.monotonic()))
                else:
                    self._close(conn)
            self._slots.release()

    def close_all(self):
        while self._idle:
            self._close(self._idle.pop()[0])


db_pool = DatabasePool(
    size=Config.DB_POOL_SIZE,
    host=Config.DB_HOST,
    port=Config.DB_PORT,
    user=Config.DB_USER,
    password=Config.DB_PASSWORD,
    database=Config.DB_NAME,
    connect_timeout=Config.DB_CONNECT_TIMEOUT,
    read_timeout=Config.DB_READ_TIMEOUT,
    write_timeout=Config.DB_WRITE_TIMEOUT,
)


def get_db_connection():
    """Context manager: an autocommit connection from the pool"""
    return db_pool.connection()


DEADLOCK = 1213


def retry_deadlocks(action):
    """
    For a function that is one transaction. Two that lock the same rows in different order would wait for each other for ever, so
    the database undoes one of them. That one can simply be done again.
    """
    @wraps(action)
    def run(*args, **options):
        for attempt in range(5):
            try:
                return action(*args, **options)
            except pymysql.err.OperationalError as e:
                if e.args[0] != DEADLOCK or attempt == 4:
                    raise
    return run


@contextmanager
def transaction():
    """Context manager: everything inside is saved, or nothing is"""
    with db_pool.connection() as conn:
        conn.begin()
        yield conn  # on an exception the pool closes the connection, which rolls back
        conn.commit()
