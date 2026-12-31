"""Made-up sites, and a stand-in for Ollama that answers what a test tells it to"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import gevent

from tests.test_analyser import page

BTC = '1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa'
MODEL = {'name': 'gemma4:e4b', 'size': 5_000_000_000, 'details': {'format': 'gguf'}}


class FakeOllama(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        self.reset()
        super().__init__(('127.0.0.1', 0), Handler)
        self.url = f'http://127.0.0.1:{self.server_address[1]}'
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def reset(self):
        self.answers, self.requests, self.models, self.before = [], [], [MODEL], None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send({'models': self.server.models})

    def do_POST(self):
        self.server.requests.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
        if self.server.before:
            self.server.before()
        answer = self.server.answers.pop(0)
        if isinstance(answer, tuple):  # (status, reason)
            return self._send({'error': answer[1]}, answer[0])
        content = answer if isinstance(answer, str) else json.dumps(answer)
        self._send({'message': {'content': content}, 'done_reason': 'stop', 'prompt_eval_count': 100, 'eval_count': 10})


def longest_pause(action):
    """Seconds for which nothing else could run, such as requests of other users"""
    ticks = [time.monotonic()]

    def tick():
        while True:
            gevent.sleep(0.01)
            ticks.append(time.monotonic())
    ticker = gevent.spawn(tick)
    try:
        gevent.sleep(0.02)
        action()
        ticks.append(time.monotonic())
    finally:
        ticker.kill()
    return max(b - a for a, b in zip(ticks, ticks[1:]))


fake_ollama = FakeOllama()  # one for all tests, like the fake Tor


def save(url, html, headers=()):
    """Store a page as the crawler would. Returns the session id."""
    from app.db_pool import transaction
    from app.models.site_model import SiteModel
    result = page(html, url=url, headers=headers)
    with transaction() as conn, conn.cursor() as cursor:
        return SiteModel.insert_session(cursor, 1, None, url, result)


def add_site(db, host, link_text=None, category=None, status='discovered'):
    db.execute("""INSERT INTO crawl_sites (host, start_url, status, link_text, category, created_at)
                  VALUES (%s, %s, %s, %s, %s, NOW())""", (host, f'http://{host}/', status, link_text, category))
    return db.lastrowid


def thread(posts, css=('entry', 'nick', 'when')):
    """A thread of a home-made forum. posts: (author, text)"""
    block, name, date = css
    return '<html><head><title>Thread</title></head><body><h1>Talk</h1><div class="wrap">' + ''.join(
        f'<div class="{block}"><div class="side"><b class="{name}">{author}</b><i class="rank">Member</i></div>'
        f'<div class="main"><span class="{date}">2026-11-{i % 28 + 1:02d} 10:00</span><p>{text}</p></div></div>'
        for i, (author, text) in enumerate(posts)) + '</div></body></html>'
