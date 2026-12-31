import datetime
import logging
import queue
import threading

from flask import g, request, session

from app.db_pool import get_db_connection

log = logging.getLogger(__name__)


class RequestLogger:
    """
    Saves every request to request_logs from a background thread, so logging never
    slows down or breaks a request. If the database is down, entries are dropped.
    """

    def __init__(self, app):
        self._queue = queue.Queue(maxsize=1000)
        self._thread = None
        app.after_request(self._after_request)

    def _after_request(self, response):
        if request.path.startswith('/health/'):
            return response
        if request.path == '/alerts' and request.method == 'GET':
            return response  # every open page asks every few seconds, which says nothing about its user
        user_id = session.get('user_id') or getattr(g, 'user', {}).get('id')
        entry = (
            user_id,
            request.remote_addr,  # already corrected for our own proxies, see TRUSTED_PROXIES
            request.headers.get('User-Agent', '')[:255],
            request.endpoint or 'empty',
            request.method,
            datetime.datetime.now(),
            response.status_code,
        )
        if self._thread is None:
            self._thread = threading.Thread(target=self._write, name='request-log', daemon=True)
            self._thread.start()
        try:
            self._queue.put_nowait(entry)
        except queue.Full:
            pass
        return response

    def _write(self):
        while True:
            entry = self._queue.get()
            try:
                with get_db_connection() as conn, conn.cursor() as cursor:
                    cursor.execute(
                        """INSERT INTO request_logs
                        (user_id, ip_address, user_agent, endpoint, method, timestamp, status_code)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)""", entry)
            except Exception as e:
                log.warning('Request log entry dropped: %s', e)
