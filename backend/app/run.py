if __name__ == '__main__':
    from gevent import monkey
    monkey.patch_all()  # must run before anything imports socket or threading

import atexit
import logging
import os
from datetime import datetime

import pymysql
from flask import Flask, jsonify, request
from flask.json.provider import DefaultJSONProvider
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

import app.extensions as extensions
from app.config import get_config, validate_secret_key
from app.db_pool import db_pool, get_db_connection
from app.errors import DatabaseUnavailable, LimitReached, LoginEnded, QueueFull
from app.extensions import socketio
from app.middlewares.log_request import RequestLogger
from app.middlewares.origin_check import register_origin_check
from app.routes import init_routes
from app.services.crawler import crawler
from app.services.orchestrator import orchestrator
from app.services.scrape_worker import scrape_worker
from app.utils.blocklist import blocklist
from app.utils.tor_manager import TorConnectionManager

log = logging.getLogger(__name__)
atexit.register(db_pool.close_all)


class JSONProvider(DefaultJSONProvider):
    """
    Sends times in the format of JavaScript. Times without a zone are local time (NOW() in the database,
    datetime.now() here), but Flask would label them GMT. page_captures.fetched_at is UTC and leaves the
    models as text that ends in "Z".
    """

    @staticmethod
    def default(value):
        if not isinstance(value, datetime):
            return DefaultJSONProvider.default(value)
        if value.tzinfo is None:
            try:
                value = value.astimezone()
            except (OSError, OverflowError):
                pass  # Windows refuses distant years; without an offset a browser reads local time
        return value.isoformat(timespec='milliseconds')


def create_app(config_class=None):
    """Create and configure the Flask application. Needs neither the database nor Tor to be up."""
    app = Flask(__name__, static_folder=None)  # the web pages are served by the frontend
    app.json = JSONProvider(app)
    app.config.from_object(config_class or get_config())
    validate_secret_key(app.config['SECRET_KEY'])
    logging.basicConfig(level=app.config['LOG_LEVEL'], format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    for noisy in ('urllib3', 'charset_normalizer', 'geventwebsocket'):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=app.config['TRUSTED_PROXIES'])
    RequestLogger(app)
    register_origin_check(app)

    @app.before_request
    def wait_for_migrations():
        """New code would ask for columns that do not exist yet"""
        if not scrape_worker._started or scrape_worker.migrated.is_set() or request.path.startswith('/health/'):
            return None
        failed = bool(getattr(scrape_worker, 'problem', None))
        message = ('The database update failed. The operator finds the reason in the server log' if failed
                   else 'The database is being updated. This page continues by itself')
        return jsonify({'success': False, 'error': message, 'errors': [message], 'code': 'updating', 'failed': failed}), 503

    init_routes(app)
    socketio.init_app(app)
    TorConnectionManager.refuse = staticmethod(blocklist.refuse)
    extensions.tor_manager = TorConnectionManager()

    def error(message, status):
        return jsonify({'success': False, 'error': message, 'errors': [message]}), status

    @app.errorhandler(HTTPException)
    def http_error(e):
        return error(e.description, e.code)

    @app.errorhandler(LimitReached)
    def limit_reached(e):
        answer = jsonify({'success': False, 'error': str(e), 'code': e.code, 'name': e.name, 'limit': e.limit, 'used': e.used,
                          'reset_at': e.reset_at})
        return (answer, 429, {'Retry-After': e.wait}) if e.limit else (answer, 403)

    @app.errorhandler(LoginEnded)
    def login_ended(e):
        return error(str(e), 401)

    @app.errorhandler(QueueFull)
    def queue_full(e):
        return jsonify({'success': False, 'error': str(e), 'code': 'queue_full'}), 429, {'Retry-After': 60}

    @app.errorhandler(DatabaseUnavailable)
    @app.errorhandler(pymysql.Error)
    def database_error(e):
        log.error('Database error: %r', e)
        return error('The service is temporarily unavailable. Please try again', 503)

    @app.errorhandler(Exception)
    def unexpected_error(e):
        log.exception('Unhandled error')
        return error('Something went wrong', 500)

    @app.route('/health/live')
    def live():
        """The process answers. Use for restarts."""
        return jsonify({'status': 'ok'})

    @app.route('/health/ready')
    def ready():
        """Dependencies. Tor being down is reported but not fatal: jobs wait for it."""
        try:
            with get_db_connection() as conn, conn.cursor() as cursor:
                cursor.execute('SELECT 1')
            database = True
        except (DatabaseUnavailable, pymysql.Error):
            database = False
        body = {'database': database, 'tor': extensions.tor_manager.connection_established}
        return jsonify(body), 200 if database else 503

    return app


app = create_app()

if __name__ == '__main__':
    scrape_worker.start()
    crawler.start()
    orchestrator.start()
    socketio.run(app, host='127.0.0.1', port=int(os.getenv('BACKEND_PORT') or 5000), debug=False)
