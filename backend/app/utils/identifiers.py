"""
Contact names, analytics accounts and leaks on a page. Pure functions: no network, no database.
Every pattern has a bounded length, because pages are hostile and a regex blocks the server. Where that
is not enough, a quick search finds the rare part first, and the full pattern sees only the text around it.
"""
import ipaddress
import itertools
import re
from urllib.parse import urljoin, urlsplit

from app.utils.url_utils import is_valid_onion_v3

VERSION = 1  # raise after a change here: app/backfill.py then updates the older pages
MAX_VALUES = 200  # per kind
MAX_FOUND = 20000  # places looked at per page by the searches in two steps

ONION = re.compile(r'\b((?:[a-z0-9-]{1,63}\.){0,3}[a-z2-7]{56}\.onion)\b', re.I)
ONION_END = re.compile(r'\.onion\b(?<=\b[a-z2-7]{56}\.onion)', re.I)  # every match of ONION ends like this
ONION_START = 3 * 64 + 56  # the most that ONION allows before ".onion"
TELEGRAM_LINK = re.compile(r'\b(?:t|telegram)\.me/(?:s/|joinchat/)?(\+?[A-Za-z0-9_-]{4,40})')
TELEGRAM_NAME = re.compile(r'\b(?:telegram|tg)\b\s{0,3}[:\-]?\s{0,3}@([A-Za-z][A-Za-z0-9_]{4,31})\b', re.I)
TELEGRAM_PAGES = {'share', 'addstickers', 'addemoji', 'proxy', 'socks', 'login', 'joinchat', 'setlanguage'}
JABBER = re.compile(r'(?:\bxmpp:|\b(?:jabber|xmpp|jid)\b\s{0,3}[:\-]?\s{0,3})([\w.+-]{1,64}@[a-z0-9.-]{1,190}\.[a-z]{2,24})\b', re.I)
SESSION = re.compile(r'\b05[0-9a-f]{64}\b', re.I)
TOX = re.compile(r'\b[0-9a-f]{76}\b', re.I)
ANALYTICS = (
    re.compile(r'\b(UA-\d{4,10})-\d{1,4}\b'), re.compile(r'\b(GTM-[A-Z0-9]{5,8})\b'), re.compile(r'\b(ca-pub-\d{16})\b'))
GTAG = re.compile(r'\bG-[A-Z0-9]{8,12}\b')
YANDEX = re.compile(r'\bmc\.yandex\.ru/(?:watch|metrika)/(\d{5,12})\b')
FOOTER = re.compile(r'\bServer at ([a-z0-9.-]{4,190}) Port \d{1,5}\b', re.I)  # what Apache writes on its error pages
IP = re.compile(r'(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.]*\d)')
VERSION_NUMBER = re.compile(r'(version|ver|release|build|v)[\s:./-]{0,3}$', re.I)


def find_onions(text):
    """All matches of ONION, as findall() returns them"""
    done = 0
    for end in itertools.islice(ONION_END.finditer(text), MAX_FOUND):
        at = end.start()
        # Behind it too: an address can continue, as in "name.onion.name.onion"
        match = ONION.search(text, max(done, at - ONION_START), at + ONION_START + 10) if at >= done else None
        if match:
            done = match.end()
            yield match[1]


def find_gtags(html):
    """Google Analytics ids up to 200 characters after "gtag" or "googletagmanager" with no tag between them"""
    done = 0
    for match in itertools.islice(GTAG.finditer(html), MAX_FOUND):
        at = match.start()
        before = html[max(done, at - 216):at]
        before = before[max(before.rfind('<'), before.rfind('>')) + 1:]
        if 'gtag' in before[-204:] or 'googletagmanager' in before:
            done = match.end()
            yield match[0]


def _is_tox(text):
    """The last two bytes of a Tox id are a checksum of the rest"""
    raw = bytes.fromhex(text)
    check = [0, 0]
    for i, byte in enumerate(raw[:-2]):
        check[i % 2] ^= byte
    return bytes(check) == raw[-2:]


def _addresses(text):
    for match in IP.finditer(text):
        try:
            public = ipaddress.ip_address(match[0]).is_global
        except ValueError:
            continue
        if public and not VERSION_NUMBER.search(text[max(0, match.start() - 12):match.start()]):
            yield f'ip {match[0]}'


def own_onion(soup, headers, url):
    """The onion address a site names as its own: the Onion-Location header or the same as a meta tag"""
    values = [v for k, v in headers if k.lower() == 'onion-location']
    values += [tag.get('content', '') for tag in soup.find_all('meta', attrs={'http-equiv': re.compile('^onion-location$', re.I)}, limit=5)]
    for value in values:
        try:
            host = urlsplit(urljoin(url, value.strip())).hostname or ''
        except ValueError:
            continue
        if host.endswith('.onion') and is_valid_onion_v3(host.split('.')[-2]):
            yield host


def _software(soup, headers):
    for name, value in headers:
        if name.lower() in ('server', 'x-powered-by', 'x-generator'):
            yield value
    for tag in soup.find_all('meta', attrs={'name': re.compile('^generator$', re.I)}, limit=5):
        yield tag.get('content', '')


def find_identifiers(soup, html, text, headers, url):
    """[(kind, value)]. text: what a visitor reads, html: also what they do not see"""
    own = urlsplit(url).hostname
    telegram = itertools.chain(TELEGRAM_LINK.findall(html), TELEGRAM_NAME.findall(text))
    kinds = {
        'telegram': (n if n.startswith('+') else n.lower() for n in telegram if n.lower() not in TELEGRAM_PAGES),
        'jabber': (m.lower() for m in JABBER.findall(html)),
        'session': (m.lower() for m in SESSION.findall(text)),
        'tox': (m.upper() for m in TOX.findall(text) if _is_tox(m)),
        'analytics': itertools.chain(*(p.findall(html) for p in ANALYTICS), find_gtags(html), (f'yandex-{n}' for n in YANDEX.findall(html))),
        'own_onion': own_onion(soup, headers, url),
        'onion': (h for h in (m.lower() for m in find_onions(html)) if h != own and is_valid_onion_v3(h.split('.')[-2])),
        'software': _software(soup, headers),
        'leak': itertools.chain((f'host {h.lower()}' for h in FOOTER.findall(text) if h.lower() != own), _addresses(html)),
    }
    return [(kind, value) for kind, found in kinds.items() for value in itertools.islice(
        dict.fromkeys(v for v in (' '.join(v.split()) for v in found) if 0 < len(v) <= 190), MAX_VALUES)]
