import base64
import hashlib
import ipaddress
import re
from urllib.parse import urlsplit, urlunsplit

from app.errors import ScrapeFailed

MAX_URL_LENGTH = 2000


def is_valid_onion_v3(label):
    """Check the checksum built into every v3 onion address, so typos fail at once"""
    if not re.fullmatch(r'[a-z2-7]{56}', label):
        return False
    raw = base64.b32decode(label.upper())
    pubkey, checksum, version = raw[:32], raw[32:34], raw[34:]
    return version == b'\x03' and hashlib.sha3_256(b'.onion checksum' + pubkey + version).digest()[:2] == checksum


def normalise_url(raw):
    """Return one canonical form of a http(s) URL, or raise ScrapeFailed"""
    if not isinstance(raw, str) or not raw.strip():
        raise ScrapeFailed('Please enter a URL')
    raw = raw.strip()
    if len(raw) > MAX_URL_LENGTH:
        raise ScrapeFailed('The URL is too long')
    if re.search(r'[\s\x00-\x1f\x7f\\]', raw):
        raise ScrapeFailed('The URL contains invalid characters')
    if '://' not in raw.split('?', 1)[0]:
        raw = 'http://' + raw

    try:
        parts = urlsplit(raw)
        host, port = parts.hostname, parts.port
    except ValueError:
        raise ScrapeFailed('The URL is not valid') from None

    scheme = parts.scheme.lower()
    if scheme not in ('http', 'https'):
        raise ScrapeFailed('Only http and https URLs are supported')
    # ":" is an IPv6 address: never an onion service, and not a valid URL without its brackets
    if not host or '.' not in host.strip('.') or ':' in host or parts.username is not None:
        raise ScrapeFailed('The URL is not valid')

    try:
        is_internal = not ipaddress.ip_address(host).is_global
    except ValueError:
        is_internal = host.endswith(('.localhost', '.local', '.internal'))
    if is_internal:  # Tor refuses these too; this gives a clear answer and a second barrier
        raise ScrapeFailed('Internal network addresses cannot be scraped')

    if host.endswith('.onion'):
        label = host.split('.')[-2]
        if len(label) == 16:
            raise ScrapeFailed('This is an old v2 onion address. Tor no longer supports these')
        if not is_valid_onion_v3(label):
            raise ScrapeFailed('This onion address is not valid. Check it for typos')

    if port and port != {'http': 80, 'https': 443}[scheme]:
        host = f'{host}:{port}'
    return urlunsplit((scheme, host, parts.path or '/', parts.query, ''))


def same_address_key(url):
    """Equal for addresses that practically always show the same page: http or https, a final slash, #section"""
    rest = url.split('#', 1)[0].split('://', 1)[-1]
    path, mark, query = rest.partition('?')
    path = re.sub(r'/(index\.(html?|php))?$', '', path)
    host, slash, path = path.partition('/')
    return host.lower() + slash + path + mark + query


def url_hash(url):
    return hashlib.sha256(url.encode()).hexdigest()
