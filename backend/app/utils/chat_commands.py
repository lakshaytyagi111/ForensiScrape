"""
Recognises a request in a chat message: "@crawl example.onion up to 20 pages" or "please scrape example.onion".

Code decides this and never a model, because a model reads pages, and pages can lie. The whole message must be the
request. Everything else is a question, or is refused with a reason. Nothing here starts anything: the user sees the
address first and confirms it.
"""
import ipaddress
import re
from urllib.parse import unquote, urlsplit

import requests

from app.errors import ScrapeFailed
from app.utils.url_utils import normalise_url

MAX_MESSAGE = 2200  # an address of the greatest length and the words around it
MAX_PAGES = 10000
TAG = re.compile(r'@(scrape|crawl)(?=\s|$)', re.I)
FILLERS = ('the', 'this', 'site', 'page', 'website')
# Before the first slash: a dot and two letters. So "scrape 2.5" and "scrape results" are no addresses
ADDRESS = re.compile(r'[^/?#]*\.[^\W\d_]{2}')
URL_CHARACTERS = re.compile(r"[\w\-.~:/?#\[\]@!$&'()*+,;=%]+", re.ASCII)
SCHEME = re.compile(r'^[a-z][a-z0-9+.-]*://', re.I)
HOST = re.compile(r'(?:[a-z0-9_-]{1,63}\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]')


def read_request(message):
    """
    ('scrape' or 'crawl', address, pages or None), or None if this is a question.

    Raises ScrapeFailed, with a message for the user, if it is a request that cannot be accepted. The address is
    exactly what will be fetched.
    """
    message = message.strip()
    plain = message.isascii() and message.isprintable()  # one line, nothing invisible, no letters that look like others
    tag = TAG.match(message)
    if len(message) > MAX_MESSAGE:
        if tag:
            raise ScrapeFailed('The address is too long')
        return None
    if tag:
        if not plain:
            raise ScrapeFailed('Write the request on one line, with plain letters only. Copy the address from the address bar of a browser')
        return _tagged(tag[1].lower(), message[tag.end():].split())
    return _sentence(message) if plain else None


def _tagged(kind, words):
    """After @scrape or @crawl it is meant as a request, so everything unexpected is refused. The address is taken as written"""
    if sum(map(_looks_like_address, words)) > 1:
        raise ScrapeFailed('Give one address at a time')
    end = _read_end(_without_final_mark(words[1:]))
    if not words or not end:
        more = ' up to 20 pages' if kind == 'crawl' else ''
        raise ScrapeFailed(f'Write only an address after @{kind}, for example: @{kind} example.onion{more}')
    return _request(kind, words[0], end)


def _sentence(message):
    """Without a tag, only a few short sentences are requests"""
    words = _without_final_mark(message.split())
    lower = [word.lower() for word in words[:12]]  # more words than this cannot come before an address
    at = _skip(lower, 0, ('please',))
    if lower[at:at + 2] in (['can', 'you'], ['could', 'you']):
        at = _skip(lower, at + 2, ('please',))
    if at >= len(lower) or lower[at].rstrip(':') not in ('scrape', 'crawl'):
        return None
    kind = lower[at].rstrip(':')
    at += 1
    while at < len(lower) and (lower[at] == ':' or lower[at].removesuffix(':') in FILLERS):
        at += 1
    end = _read_end(words[at + 1:])
    if at >= len(lower) or not end or not _looks_like_address(words[at]):
        return None
    return _request(kind, words[at], end)


def _skip(words, at, names):
    return at + 1 if at < len(words) and words[at] in names else at


def _without_final_mark(words):
    return [*words[:-1], words[-1].rstrip('.!?')] if words else words


def _looks_like_address(word):
    return '://' in word or ADDRESS.match(word) is not None


def _read_end(words):
    """What may follow the address, each once: {'pages': text of the number, ...}, or None if there is anything else"""
    text = ' '.join(words[:9]).lower()  # all of it together has 9 words
    found = {'end': True}
    while text and len(words) <= 9:
        part = re.match(r'(?:(please)|(now)|(for me)|up to ([0-9]+) pages?)(?: |$)', text)
        name = part and ('pages' if part[4] else part[0].strip())
        if not part or name in found:
            return None
        found[name] = part[4]
        text = text[part.end():]
    return None if text else found


def _request(kind, written, end):
    pages = end.get('pages')
    if pages and kind == 'scrape':
        raise ScrapeFailed('A scrape saves one page. Use @crawl for several')
    if pages and (len(pages) > 5 or not 1 <= int(pages) <= MAX_PAGES):
        raise ScrapeFailed(f'Give a number of pages from 1 to {MAX_PAGES}')
    return kind, read_address(written), int(pages) if pages else None


def read_address(written):
    """The address as it will be sent, so that nobody confirms something else. Stricter than normalise_url"""
    if not URL_CHARACTERS.fullmatch(written):
        raise ScrapeFailed('The address contains characters that do not belong there. Copy it from the address bar of a browser')
    host, *rest = re.split('([/?#])', SCHEME.sub('', written), maxsplit=1)
    if '@' in host:
        raise ScrapeFailed('An address with a user name or password cannot be used')
    if '%' in host:  # ex%61mple.com would be sent as example.com
        raise ScrapeFailed('The URL is not valid')
    rest = unquote(unquote(''.join(rest))).lower()
    if '://' in rest or '.onion' in rest:
        raise ScrapeFailed('There is a second address inside this one. Give only the address to open')
    # requests changes some addresses again before it sends them: /a/../b, %7E, %zz. One that never settles is refused
    url = normalise_url(_as_sent(normalise_url(written)))
    if _as_sent(url) != url or not _is_public_name(urlsplit(url).hostname):
        raise ScrapeFailed('The URL is not valid')
    return url


def _as_sent(url):
    try:
        return requests.Request('GET', url).prepare().url
    except (requests.RequestException, ValueError):
        raise ScrapeFailed('The URL is not valid') from None


def _is_public_name(host):
    """Not 127.1 or 0x7f.1, which some programs read as numbers of an internal address"""
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return len(host) <= 253 and HOST.fullmatch(host) is not None
