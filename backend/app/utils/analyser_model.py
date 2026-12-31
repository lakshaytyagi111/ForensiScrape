import hashlib
import itertools
import re
import string
from datetime import datetime, timezone
from functools import cached_property
from urllib.parse import urljoin, urlsplit

import charset_normalizer
from bs4 import BeautifulSoup
from bs4.dammit import EncodingDetector
from bs4.element import CData, NavigableString

from app.errors import ScrapeFailed
from app.utils.crawl_rules import page_to_crawl
from app.utils.crypto_addresses import find_crypto_addresses
from app.utils.embedded import has_embedded, remove_embedded
from app.utils.fingerprint import fingerprint_page, plain_layout
from app.utils.file_types import wide_charset
from app.utils.identifiers import find_identifiers
from app.utils.url_utils import same_address_key

MAX_ITEMS = 10000  # links or images kept per page
MAX_TAGS = 300000  # far above real pages; more would take minutes and gigabytes to parse
MAX_TITLE = 500  # as the column
MAX_DESCRIPTION = 2000
MAX_TEXT = 500  # of one link or heading
MAX_TEXT_PARTS = 200  # tags and strings read for it
MAX_LINK_TEXT = 1000000  # of all links together; enough for the 2,000 links the crawler looks at

# A page chooses its own charset label, so only accept real web charsets
WEB_CHARSET = re.compile(
    r'utf-?8|us-ascii|(windows-|cp)(125\d|874)|iso-8859-\d{1,2}|latin-?1|koi8-[ru]|gb2312|gbk|gb18030|big5'
    r'|shift[_-]jis|euc-(jp|kr)|iso-2022-jp|tis-620', re.I)

# E-mail searches look only around each "@" or "at". One regex over a whole hostile page
# could run for a long time, and Python cannot serve other requests during a regex call.
EMAIL_NAME = string.ascii_letters + string.digits + '._%+-'
EMAIL_DOMAIN = re.compile(r'@([a-zA-Z0-9.-]{1,190}\.[a-zA-Z]{2,24})\b')
NOT_EMAIL = re.compile(r'\.(png|jpe?g|gif|webp|svg|ico|css|js)$', re.I)  # logo@2x.png
SPELLED_AT = re.compile(r'[\[({]\s?at\s?[\])}]|\sat\s', re.I)
MAX_AT_SIGNS = 20000
OBFUSCATED_EMAIL = re.compile(
    r'\b[\w.+-]{1,64}\s{0,2}[\[({]\s?at\s?[\])}]\s{0,2}[\w.-]{1,190}?\s{0,2}'
    r'(?:[\[({]\s?dot\s?[\])}]|\.|\sdot\s)\s{0,2}[a-z]{2,24}\b'
    r'|\b[\w.+-]{1,64}\sat\s[\w-]{1,63}\sdot\s[a-z]{2,24}\b', re.I)


def decode_html(content, content_type=''):
    """Bytes to (text, charset): the declared charset if it fits, else UTF-8, else detection. Never fails."""
    wide = wide_charset(content)
    if wide:  # as UTF-8 it would seem to fit, with a NUL between the letters that hides everything from the searches
        return content.decode(wide, errors='replace'), wide
    header = re.search(r'charset=["\']?([\w-]+)', content_type or '', re.I)
    declared = [header.group(1) if header else None, EncodingDetector.find_declared_encoding(content, is_html=True)]
    candidates = [c for c in declared if c and WEB_CHARSET.fullmatch(c)] + ['utf-8']
    for charset in candidates:
        try:
            return content.decode(charset), charset
        except (UnicodeDecodeError, LookupError):
            pass
    if not any(declared):
        guess = charset_normalizer.from_bytes(content[:100000]).best()
        if guess:
            return content.decode(guess.encoding, errors='replace'), guess.encoding
    return content.decode('utf-8', errors='replace'), 'utf-8'


def find_emails(text):
    found = {}
    for match in itertools.islice(re.finditer('@', text), MAX_AT_SIGNS):
        at = match.start()
        before = text[max(0, at - 64):at]
        name = before[len(before.rstrip(EMAIL_NAME)):].lstrip('.%+-')
        domain = EMAIL_DOMAIN.match(text, at) if name else None
        if domain and not NOT_EMAIL.search(domain.group(1)):
            found[f'{name}@{domain.group(1)}'] = None
    return list(found)


def find_obfuscated_emails(text):
    found = {}
    for at in itertools.islice(SPELLED_AT.finditer(text), MAX_AT_SIGNS):
        start = max(0, at.start() - 66)
        for match in OBFUSCATED_EMAIL.finditer(text[start:at.end() + 230]):
            if start + match.start() < at.start() < start + match.end():
                found[match.group()] = None
    return list(found)


def short_text(tag):
    """
    The start of a tag's text, like get_text(' ', strip=True). Links and headings can be nested: a page
    with thousands of open ones would otherwise repeat its whole text for each of them.
    """
    words, length = [], 0
    for part in itertools.islice(tag.descendants, MAX_TEXT_PARTS):
        # The exact types leave out comments, scripts and styles, as get_text() does
        text = part[:4 * MAX_TEXT].strip() if type(part) in (NavigableString, CData) else ''
        if text:
            words.append(text)
            length += len(text) + 1
            if length > MAX_TEXT:
                break
    return ' '.join(words)[:MAX_TEXT]


class Analyser:
    """Extracts everything we store from one fetched page. Does no network or database work."""

    def __init__(self, response):
        self.final_url = response.url
        self.status_code = response.status_code
        self.redirects = [{'url': r.url} for r in response.history]
        self.host = urlsplit(self.final_url).hostname or ''
        self.html, charset = decode_html(response.content, response.headers.get('Content-Type'))
        self.capture = {
            'fetched_at': datetime.now(timezone.utc).replace(tzinfo=None),
            'body_sha256': hashlib.sha256(response.content).hexdigest(),
            'body_bytes': len(response.content),
            'charset': charset,
            'is_exact': self.html.encode(charset, 'replace') == response.content,
            # Cookie values identify our visit, not the site: keep only their names
            'response_headers': [[k, v.split('=')[0] if k.lower() == 'set-cookie' else v]
                                 for k, v in response.headers.items()],
        }
        if self.html.count('<') > MAX_TAGS:
            raise ScrapeFailed('The page is too complex to analyse')
        try:
            self._soup = BeautifulSoup(self.html, 'html.parser')
        except Exception as e:  # the parser gives up on some malformed markup
            raise ScrapeFailed('The page could not be parsed') from e
        base = self._soup.find('base', href=True)
        self._base_url = self._join(self.final_url, base['href']) or self.final_url if base else self.final_url

    @staticmethod
    def _join(base, href):
        try:
            return urljoin(base, href.strip())
        except ValueError:
            return None

    def _absolute(self, href):
        """Absolute URL, or None for anything that is not a link to somewhere"""
        if not href.strip() or href.strip().startswith('#'):
            return None
        url = self._join(self._base_url, href)
        if not url or url.split(':', 1)[0].lower() in ('javascript', 'vbscript', 'data', 'about', 'blob'):
            return None
        return url

    @cached_property
    def title(self):
        tag = self._soup.find('title')
        return ' '.join(tag.get_text().split())[:MAX_TITLE] or None if tag else None

    @cached_property
    def meta_description(self):
        tag = self._soup.find('meta', attrs={'name': re.compile('^description$', re.I)})
        content = tag.get('content') if tag else None
        return content and content[:MAX_DESCRIPTION]

    @cached_property
    def headings(self):
        return [short_text(tag) for tag in self._soup.find_all(('h1', 'h2'), limit=50)]

    @cached_property
    def favicon(self):
        tag = self._soup.find('link', rel='icon', href=True)
        return self._absolute(tag['href']) if tag else None

    @cached_property
    def urls(self):
        host = urlsplit(self.final_url).hostname
        found, room = {}, MAX_LINK_TEXT
        for tag in self._soup.find_all('a', href=True):
            url = self._absolute(tag['href'])
            key = url and same_address_key(url)
            if url and key not in found:
                try:
                    internal = urlsplit(url).hostname == host
                except ValueError:
                    continue
                text = short_text(tag)[:room]
                room -= len(text)
                found[key] = {'text': text, 'url': url, 'type': 'internal' if internal else 'external'}
                if len(found) >= MAX_ITEMS:
                    break
        return list(found.values())

    @cached_property
    def images(self):
        """Image addresses only; the images themselves are never fetched"""
        found = {}
        for tag in self._soup.find_all('img', src=True):
            url = self._absolute(tag['src'])
            if url and url not in found:
                found[url] = {'alt': tag.get('alt', ''), 'url': url, 'seen_before': False}
                if len(found) >= MAX_ITEMS:
                    break
        return list(found.values())

    @cached_property
    def _text(self):
        # The separator stops text of neighbouring elements from merging into one word
        return self._soup.get_text(' ')

    @cached_property
    def content_sha256(self):
        """
        Hash of what a visitor gets: text, link targets, wallets and e-mails. Unlike the hash of the
        bytes, it ignores hidden tokens. None for a page without text, which says too little.
        """
        text = ' '.join(self._text.split())
        if not text:
            return None
        links = sorted(page_to_crawl(u['url']) or same_address_key(u['url']) for u in self.urls)
        parts = [text, *links, *sorted(a for found in self.crypto_addresses.values() for a in found),
                 *sorted(self.regular_mails)]
        return hashlib.sha256('\n'.join(parts).encode('utf-8', 'replace')).hexdigest()

    @cached_property
    def crypto_addresses(self):
        # Attributes cover "bitcoin:..." links, copy buttons and read-only inputs
        parts = [self._text]
        for tag in self._soup.find_all(True):
            for name, value in tag.attrs.items():
                if isinstance(value, str) and (name in ('href', 'value') or name.startswith('data-')):
                    parts.append(value)
        return find_crypto_addresses(' '.join(parts))

    @cached_property
    def regular_mails(self):
        return find_emails(self.html)

    @cached_property
    def maybe_mails(self):
        return find_obfuscated_emails(self._text)

    def summary(self):
        return {
            'title': self.title,
            'meta_description': self.meta_description,
            'final_url': self.final_url,
            'redirect_count': len(self.redirects),
            'response_error': None,
            'total_urls': len(self.urls),
            'total_images': len(self.images),
            'total_crypto_addresses': sum(len(v) for v in self.crypto_addresses.values()),
            'total_regular_emails': len(self.regular_mails),
            'total_maybe_obfuscated_emails': len(self.maybe_mails),
            'favicon_available': bool(self.favicon),
        }

    def _take_out_files(self):
        """
        Images inside the page must not be saved. Runs last: hashes, signatures and values describe what was received.
        `is_exact` says whether the saved text still gives body_sha256; saved_sha256 describes the saved text itself.
        """
        def clean(text):
            return text and remove_embedded(text)[0]

        self.html, removed = remove_embedded(self.html)
        self.capture['removed_data'] = removed
        self.capture['is_exact'] = self.capture['is_exact'] and not removed
        self.capture['saved_sha256'] = hashlib.sha256(self.html.encode('utf-8', 'replace')).hexdigest()
        self.capture['response_headers'] = [[k, clean(v)] for k, v in self.capture['response_headers']]
        self.title, self.meta_description = clean(self.title), clean(self.meta_description)
        if self.favicon and has_embedded(self.favicon):
            self.favicon = None
        # Addresses are left out, not changed: the crawler must never open one that no page contains
        self.urls = [{**u, 'text': clean(u['text'])} for u in self.urls if not has_embedded(u['url'])]
        self.images = [{**i, 'alt': clean(i['alt'])} for i in self.images if not has_embedded(i['url'])]
        self.fingerprints = [(kind, value) for kind, value in self.fingerprints if not has_embedded(value)]

    def run(self):
        """Do all the parsing now. Called in a real thread so the web server stays responsive."""
        try:
            self.summary()
            self.capture['content_sha256'] = self.content_sha256
            self.dom_signature, self.text_signature, self.fingerprints = fingerprint_page(
                self._soup, self.html, self._text, self._base_url, self.crypto_addresses, self.regular_mails)
            self.plain_signature = plain_layout(self._soup)
            self.fingerprints += find_identifiers(
                self._soup, self.html, self._text, self.capture['response_headers'], self.final_url)
            self._take_out_files()
            return self
        except RecursionError as e:
            raise ScrapeFailed('The page is nested too deeply to analyse') from e
