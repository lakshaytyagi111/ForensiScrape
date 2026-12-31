"""
Checks a running installation from outside, as a browser would. CI uses it. It contacts no other site and needs only Python.

    python deploy/check_stack.py http://localhost:8080 NAME [--insecure] < SECRETS

SECRETS is one line with the password, and before it, for an account that is not set up yet, the line SETUP_LINK=...
--insecure accepts a certificate that this computer does not know.
"""
import base64
import http.cookiejar
import json
import os
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit


class Browser:
    def __init__(self, site, insecure):
        self.site = site
        self.tls = ssl.create_default_context()
        if insecure:
            self.tls.check_hostname = False
            self.tls.verify_mode = ssl.CERT_NONE
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=self.tls), urllib.request.HTTPCookieProcessor(self.cookies))

    def ask(self, path, body=None, **headers):
        """(status, headers, text)"""
        request = urllib.request.Request(self.site + path, headers={'Origin': self.site, **headers})
        if body is not None:
            request.data = json.dumps(body).encode()
            request.add_header('Content-Type', 'application/json')
        try:
            answer = self.opener.open(request, timeout=30)
        except urllib.error.HTTPError as e:
            answer = e
        with answer:
            return answer.status, answer.headers, answer.read().decode()

    def live_updates(self):
        """Whether the server accepts a live connection from this browser. The few parts of the WebSocket protocol this needs"""
        url = urlsplit(self.site)
        line = socket.create_connection((url.hostname, url.port or (443 if url.scheme == 'https' else 80)), timeout=15)
        with line if url.scheme == 'http' else self.tls.wrap_socket(line, server_hostname=url.hostname) as line, line.makefile('rb') as answer:
            line.sendall('\r\n'.join((
                'GET /socket.io/?EIO=4&transport=websocket HTTP/1.1', f'Host: {url.netloc}', f'Origin: {self.site}',
                'Connection: Upgrade', 'Upgrade: websocket', 'Sec-WebSocket-Version: 13',
                f'Sec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}',
                'Cookie: ' + '; '.join(f'{c.name}={c.value}' for c in self.cookies), '', '')).encode())
            status = answer.readline().decode()
            assert ' 101 ' in status, f'no WebSocket: {status}'
            while answer.readline().strip():
                pass  # headers

            def message():
                length = answer.read(2)[1]
                if length == 126:
                    length = int.from_bytes(answer.read(2), 'big')
                return answer.read(length).decode()
            assert message().startswith('0{'), 'no greeting'
            line.sendall(b'\x81\x82\0\0\0\x0040')  # the text "40", with an empty mask: connect
            reply = message()
            assert reply[:2] in ('40', '44'), f'unexpected answer {reply[:40]!r}'
            return reply.startswith('40')


def check(what, ok):
    print('ok  ' if ok else 'FAIL', what, flush=True)
    if not ok:
        sys.exit(1)


def wait_until_ready(browser):
    for _ in range(60):
        try:
            status = browser.ask('/api/about')[0]  # 503 while the tables are updated
        except OSError:
            status = None
        if status == 200:
            return True
        time.sleep(2)
    return False


def main(site, name, insecure):
    link, password = '', sys.stdin.readline().strip()
    if password.startswith('SETUP_LINK='):
        link, password = password.removeprefix('SETUP_LINK='), sys.stdin.readline().strip()
    browser = Browser(site, insecure)

    check('the app answers through the web server', wait_until_ready(browser))
    status, headers, page = browser.ask('/login')
    check('the login page', status == 200 and '<div id="root"' in page)
    check('the page forbids foreign scripts', "default-src 'self'" in (headers['Content-Security-Policy'] or ''))
    if site.startswith('https'):
        check('browsers are told to stay with HTTPS', 'max-age' in (headers['Strict-Transport-Security'] or ''))
    check('private data needs a login', browser.ask('/api/profile')[0] == 401)
    check('no live updates without a login', not browser.live_updates())

    if link:
        check('the setup link leads to this site', link.startswith(site + '/setup#'))
        new = {'token': link.partition('#')[2], 'password': password, 'confirm_password': password}
        check('the setup link works', browser.ask('/api/setup', new)[0] == 200)
        check('the setup link works only once', browser.ask('/api/setup', new)[0] == 404)
    check('writes from other sites are refused',
          browser.ask('/api/login', {'username': name, 'password': password}, Origin='https://evil.example')[0] == 403)
    check('login', browser.ask('/api/login', {'username': name, 'password': password})[0] == 200)
    check('the cookie is sent over HTTPS only, if there is HTTPS',
          len(browser.cookies) > 0 and all(c.secure == site.startswith('https') for c in browser.cookies))
    status, _, profile = browser.ask('/api/profile')
    check('the login is remembered', status == 200 and name in profile)
    check('live updates with a login', browser.live_updates())

    # Last, because it blocks this address for 15 minutes, or until the backend starts again. Wrong links count like wrong passwords
    answers = [Browser(site, insecure).ask('/api/setup', {'token': 'wrong'}, **{'X-Forwarded-For': f'203.0.113.{i}'})[0] for i in range(60)]
    check('a visitor cannot escape the login limit with a forged address', answers[0] == 404 and answers[-1] == 429)


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if a != '--insecure']
    if len(args) != 2:
        sys.exit(__doc__)
    main(args[0].rstrip('/'), args[1], '--insecure' in sys.argv)
