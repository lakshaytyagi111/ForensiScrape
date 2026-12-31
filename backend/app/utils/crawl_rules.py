"""What the crawler may request. Pure functions: no network, no database."""
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.errors import ScrapeFailed
from app.utils.url_utils import normalise_url, same_address_key

MAX_ROBOTS_SIZE = 500_000
MAX_ROBOTS_RULES = 2000
MAX_ROBOTS_WILDCARDS = 5000  # in all rules together; each costs time for every link

FILES = re.compile(
    r'\.(jpe?g|png|gif|webp|svg|ico|bmp|tiff?|avif|mp[34]|m4[av]|avi|mkv|mov|webm|wav|ogg|flac|zip|rar|7z|t?gz|tar|bz2|xz'
    r'|iso|dmg|exe|msi|apk|deb|rpm|bin|pdf|docx?|xlsx?|pptx?|csv|sql|db|css|js|woff2?|ttf|torrent|asc|sig)$', re.I)
# Following a link must never change anything on the site, or enter an account
ACTIONS = re.compile(
    r'(^|[/_=&?.-])(log-?(in|out)|sign-?(in|out|up)|register|delete|remove|edit|vote|report|buy|cart|checkout|order'
    r'|pay|withdraw|deposit|reply|post(ing|reply)|subscribe|unsubscribe|captcha|ucp|mark)([/_=&?.-]|$)', re.I)
SESSION_PARAMETERS = re.compile(r'^(phpsessid|jsessionid|sid|session(_?id)?|token|csrf.*|utm_.*|ref|_|t|ts|timestamp)$', re.I)


def host_of(url):
    return urlsplit(url).netloc


def page_to_crawl(url):
    """Canonical URL if a link is worth following, else None. Also avoids endless generated pages."""
    try:
        parts = urlsplit(normalise_url(url))
    except ScrapeFailed:
        return None
    segments = [s for s in parts.path.split('/') if s]
    query = sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not SESSION_PARAMETERS.match(k))
    if (len(url) > 500 or len(segments) > 8 or len(query) > 4
            or any(segments.count(s) > 2 for s in segments)  # /a/b/a/b/a/b
            or FILES.search(parts.path) or ACTIONS.search(parts.path) or ACTIONS.search('?' + urlencode(query))):
        return None
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ''))


LANGUAGE = re.compile(
    r'(af|ar|az|be|bg|bn|bs|ca|cs|cy|da|de|el|en|eo|es|et|eu|fa|fi|fr|ga|gl|he|hi|hr|hu|hy|id|is|it|ja|ka|kk|km|ko|ku|lt|lv'
    r'|mk|ml|mn|mr|ms|my|nb|ne|nl|nn|no|pa|pl|pt|ro|ru|sk|sl|sq|sr|sv|sw|ta|te|th|tl|tr|uk|ur|uz|vi|zh)([-_][a-z]{2,4})?', re.I)
MIN_LANGUAGES = 3  # so that a section called /it/ or /my/ is not taken for a language


class KnownPages:
    """The addresses known on one site, to recognise a new one that shows a page we already have"""

    def __init__(self, urls=(), all_languages=False):
        self._languages, self._addresses, self._pages = set(), {}, {}
        self._all_languages = all_languages
        for url in urls:
            self.add(url)

    def learn_language(self, url):
        language, page = _split_language(url)
        if language:
            self._languages.add(language)
        return page

    def add(self, url):
        page = self.learn_language(url)
        self._addresses.setdefault(same_address_key(url), url)
        self._pages.setdefault(page, url)

    def find(self, url):
        """A known address of the same page, or None"""
        known = self._addresses.get(same_address_key(url))
        if not known and not self._all_languages and len(self._languages) >= MIN_LANGUAGES:
            known = self._pages.get(_split_language(url)[1])
        return known


def _split_language(url):
    """(language, address without it) for /es/page and ?lang=es"""
    parts = urlsplit(url)
    first, _, rest = parts.path.lstrip('/').partition('/')
    language = None
    if LANGUAGE.fullmatch(first):
        language, parts = first.lower(), parts._replace(path='/' + rest)
    query = parse_qsl(parts.query, keep_blank_values=True)
    for name, value in query:
        if name.lower() in ('lang', 'language', 'locale', 'hl') and LANGUAGE.fullmatch(value):
            language = value.lower()
            query.remove((name, value))
            parts = parts._replace(query=urlencode(query))
            break
    return language, same_address_key(urlunsplit(parts))


def onion_site(url):
    """(host, start URL) of the onion service a link points to, else None"""
    try:
        host = urlsplit(normalise_url(url)).hostname
    except ScrapeFailed:
        return None
    if not host.endswith('.onion'):
        return None
    # Without subdomains: a page could invent any number of them for one service
    host = '.'.join(host.split('.')[-2:])
    return host, f'http://{host}/'


def has_stop_term(terms, *texts):
    """The first stop term found as a whole word, or None"""
    text = ' ' + re.sub(r'[\W_]+', ' ', ' '.join(t for t in texts if t).lower()) + ' '
    for term in terms.splitlines():
        words = re.sub(r'[\W_]+', ' ', term.lower()).strip()
        if words and (f' {words} ' in text or f' {words}s ' in text):
            return words
    return None


class Robots:
    """
    robots.txt rules for all crawlers ("*"), after RFC 9309. With more rules than we can check nothing is
    allowed: leaving some out could open what the site forbids.
    """

    def __init__(self, text):
        rules, self.delay = [], 0
        applies, reading_agents = False, False
        for line in (text or '')[:MAX_ROBOTS_SIZE].splitlines():
            name, _, value = line.split('#', 1)[0].partition(':')
            name, value = name.strip().lower(), value.strip()
            if name == 'user-agent':
                applies = value == '*' or (applies and reading_agents)
                reading_agents = True
                continue
            if name in ('allow', 'disallow', 'crawl-delay'):
                reading_agents = False
            if not applies:
                continue
            if name in ('allow', 'disallow') and value and len(rules) <= MAX_ROBOTS_RULES:
                rules.append((value[:500], name == 'allow'))
            elif name == 'crawl-delay' and re.fullmatch(r'\d{1,6}(\.\d*)?', value):
                self.delay = min(float(value), 3600)
        self.too_complex = len(rules) > MAX_ROBOTS_RULES or sum(p.count('*') for p, _ in rules) > MAX_ROBOTS_WILDCARDS
        if not self.too_complex:
            # The longest matching rule wins; on a tie, allow
            rules.sort(key=lambda r: (len(r[0]), r[1]), reverse=True)
            self._rules = [(allow, *_split_pattern(pattern)) for pattern, allow in rules]

    def allows(self, url):
        parts = urlsplit(url)
        path = parts.path + ('?' + parts.query if parts.query else '')
        return not self.too_complex and next((allow for allow, *pattern in self._rules if _matches(path, *pattern)), True)


def _split_pattern(pattern):
    """(start, parts between the wildcards, end or None). Without parts (None) the start is the whole path."""
    first, *rest = pattern.rstrip('$').split('*')
    if not pattern.endswith('$'):
        return first, rest, None
    return (first, rest[:-1], rest[-1]) if rest else (first, None, None)


def _matches(path, first, middle, last):
    # No regex: a hostile pattern of many "*" would make one extremely slow
    if middle is None:
        return path == first
    if not path.startswith(first):
        return False
    position = len(first)
    for part in middle:
        found = path.find(part, position)
        if found < 0:
            return False
        position = found + len(part)
    return last is None or (path.endswith(last) and len(path) - len(last) >= position)
