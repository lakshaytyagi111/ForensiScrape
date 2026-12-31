"""
Starts the app with its background workers, for the Docker image and other servers:  python wsgi.py

One process on purpose: login limits and live connections are kept in its memory. This is the same server as in
`python -m app.run`, which runs the WebSockets too.
"""
from gevent import monkey
monkey.patch_all()  # must run before anything imports socket or threading

import os
import signal
import sys

import gevent

from app.extensions import socketio
from app.run import app
from app.services.crawler import crawler
from app.services.orchestrator import orchestrator
from app.services.scrape_worker import scrape_worker

if __name__ == '__main__':
    # The first process of a container gets no default action for these
    for name in (signal.SIGTERM, signal.SIGINT):
        gevent.signal_handler(name, sys.exit, 0)
    scrape_worker.start()
    crawler.start()
    orchestrator.start()
    # A scrape that is cut off here starts again when its lease ends
    socketio.run(app, host=os.getenv('LISTEN_HOST', '127.0.0.1'), port=int(os.getenv('LISTEN_PORT', 5000)))
