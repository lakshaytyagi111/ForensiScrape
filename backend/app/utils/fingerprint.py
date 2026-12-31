"""
Fingerprints that survive a change of address. Pure functions: no network, no database.

Two questions are kept apart, because phishing clones copy a site exactly:
- does it LOOK the same?      dom_signature, plain_signature, text_signature, 'form', 'asset'
- is it the same OPERATOR?    IDENTITY_KINDS (hints, not proof: clones copy these too)
"""
import base64
import binascii
import hashlib
import re
import zlib
from urllib.parse import urljoin, urlsplit

import numpy

from app.utils.embedded import has_embedded, is_embedded

VERSION = 1  # raise when a change here makes old and new fingerprints incomparable

PERMUTATIONS = 64
BANDS = 16  # pages sharing any band are compared; finds >95% of pairs at least 70% similar
MIN_DOM_FEATURES = 12
MIN_TEXT_FEATURES = 20
MAX_FEATURES = 50000
MAX_VALUES = 200  # per kind

IDENTITY_KINDS = ('pgp', 'crypto', 'email', 'telegram', 'jabber', 'session', 'tox', 'analytics')
COMPARED_KINDS = ('form', 'asset', *IDENTITY_KINDS)  # the others (see identifiers.py) only describe a page


def _coefficients(name):
    raw = b''.join(hashlib.sha256(f'{name}:{i}'.encode()).digest()[:8] for i in range(PERMUTATIONS))
    return numpy.frombuffer(raw, dtype='<u8')


_MULTIPLY, _ADD = _coefficients('multiply') | numpy.uint64(1), _coefficients('add')


def minhash(features, minimum):
    """Fixed-size signature of a set of strings, or None if there are too few to compare"""
    hashes = sorted({zlib.crc32(f.encode('utf-8', 'replace')) for f in features})[:MAX_FEATURES]
    if len(hashes) < minimum:
        return None
    lowest = numpy.full(PERMUTATIONS, 0xFFFFFFFF, dtype='<u8')
    for start in range(0, len(hashes), 4096):
        chunk = numpy.array(hashes[start:start + 4096], dtype='<u8')[:, None]
        # 64-bit overflow is intended: this is multiply-shift hashing
        lowest = numpy.minimum(lowest, ((chunk * _MULTIPLY + _ADD) >> numpy.uint64(32)).min(axis=0))
    return lowest.astype('<u4').tobytes()


def similarity(first, second):
    """Estimated share of common features (0 to 1), or None if a page was too small"""
    if not first or not second or len(first) != len(second):
        return None
    return float(numpy.mean(numpy.frombuffer(first, '<u4') == numpy.frombuffer(second, '<u4')))


def similarities(first, second):
    """similarity() of every signature in one list with every one in another, as a matrix. -1: not comparable"""
    def load(signatures):
        usable = numpy.array([len(s or b'') == PERMUTATIONS * 4 for s in signatures], dtype=bool)
        rows = b''.join(s if ok else bytes(PERMUTATIONS * 4) for s, ok in zip(signatures, usable))
        return numpy.frombuffer(rows, '<u4').reshape(-1, PERMUTATIONS), usable
    (a, a_usable), (b, b_usable) = load(first), load(second)
    result = (a[:, None, :] == b[None, :, :]).mean(axis=2)
    result[~(a_usable[:, None] & b_usable[None, :])] = -1
    return result


def bucket(kind, value):
    """64-bit key for similarity_index. A chance collision only adds a candidate that is then compared."""
    return int.from_bytes(hashlib.blake2b(f'{kind}:{value}'.encode('utf-8', 'replace'), digest_size=8).digest(), 'big')


def band_buckets(dom=None, text=None, plain=None):
    return [bucket(f'{kind}{i}', signature[i * len(signature) // BANDS:(i + 1) * len(signature) // BANDS].hex())
            for kind, signature in (('dom', dom), ('text', text), ('plain', plain)) if signature
            for i in range(BANDS)]


def dom_features(soup):
    """Each element's tag path and CSS classes. Text and the number of repeats do not matter."""
    for tag in soup.find_all(True, limit=MAX_FEATURES):
        path, node = [], tag
        while node is not None and node.name != '[document]' and len(path) < 4:
            path.append(node.name)
            node = node.parent
        classes = tag.get('class') or []
        yield '/'.join(path) + '.' + '.'.join(sorted(classes if isinstance(classes, list) else [classes]))


def plain_layout(soup):
    """
    Signature of the tag paths alone, for copies that rename their CSS classes. Empty if the page is
    too small. The paths are longer than in dom_features, to make up for the missing names.
    """
    paths = set()
    for tag in soup.find_all(True, limit=MAX_FEATURES):
        path, node = [], tag
        while node is not None and node.name != '[document]' and len(path) < 6:
            path.append(node.name)
            node = node.parent
        paths.add('/'.join(path))
    return minhash(paths, MIN_DOM_FEATURES) or b''


def text_features(text):
    """Groups of three words, without what changes between copies: addresses, numbers, tokens"""
    text = re.sub(r'[a-z2-7]{56}\.onion', ' ', text.lower())
    words = [w for w in re.findall(r'[^\W\d_]+', text) if len(w) <= 30]
    return (' '.join(words[i:i + 3]) for i in range(len(words) - 2))


def form_signatures(soup, base_url):
    # One pass over the page, giving each field to the last form opened before it. Asking
    # every form for its fields would be very slow on a page of nested forms.
    forms = []
    for tag in soup.find_all(('form', 'input', 'select', 'textarea')):
        if tag.name == 'form':
            if len(forms) == MAX_VALUES:
                break
            forms.append((tag, set()))
        elif forms and tag.get('name') and len(forms[-1][1]) < 100:
            name = re.sub('[0-9a-f]{8,}|[0-9]+', '#', str(tag['name']).lower())
            forms[-1][1].add(f"{tag.get('type', tag.name)}:{name}")
    for form, fields in forms:
        if len(fields) >= 2:
            action = _path(form.get('action', ''), base_url) or ''
            description = f"{str(form.get('method', 'get')).lower()} {action} {' '.join(sorted(fields))}"
            yield hashlib.sha256(description.encode('utf-8', 'replace')).hexdigest()


def asset_paths(soup, base_url):
    """Paths of scripts, styles and icons. Only the address in the page; nothing is downloaded."""
    for tag in soup.find_all(('script', 'link'), limit=1000):
        address = tag.get('src') or tag.get('href') or ''
        path = _path(address, base_url)
        # A tiny embedded icon is a file, not a path. VERSION stays: nothing else changes, and assets never decide a relation
        if path and path != '/' and not is_embedded(address) and not has_embedded(path):
            yield path


def _path(url, base_url):
    try:
        return urlsplit(urljoin(base_url, str(url).strip())).path
    except ValueError:
        return None


def pgp_fingerprints(text):
    """Real OpenPGP fingerprints of the public keys printed on a page"""
    # Split instead of a regex: a page full of unclosed blocks would make that very slow
    for part in text.split('-----BEGIN PGP PUBLIC KEY BLOCK-----', 20)[1:]:
        block, end, _ = part[:200000].partition('-----END PGP PUBLIC KEY BLOCK-----')
        if not end:
            continue
        # Skip "Version: ..." headers and the "=abcd" checksum line
        lines = [line.strip() for line in block.splitlines() if ':' not in line]
        body = ''.join(line for line in lines if not re.fullmatch(r'=[A-Za-z0-9+/]{4}', line))
        try:
            fingerprint = _first_key_fingerprint(base64.b64decode(body, validate=True))
        except (binascii.Error, ValueError, IndexError):
            continue
        if fingerprint:
            yield fingerprint


def _first_key_fingerprint(data):
    if data[0] & 0x40:  # new packet format
        tag, first = data[0] & 0x3F, data[1]
        if first < 192:
            length, start = first, 2
        elif first < 224:
            length, start = ((first - 192) << 8) + data[2] + 192, 3
        elif first == 255:
            length, start = int.from_bytes(data[2:6], 'big'), 6
        else:
            return None
    else:
        tag, size = (data[0] >> 2) & 0x0F, 1 << (data[0] & 3)
        if size == 8:
            return None
        length, start = int.from_bytes(data[1:1 + size], 'big'), 1 + size
    key = data[start:start + length]
    if tag != 6 or not key or len(key) != length:
        return None
    if key[0] == 4:
        return hashlib.sha1(b'\x99' + length.to_bytes(2, 'big') + key).hexdigest().upper()
    if key[0] == 6:
        return hashlib.sha256(b'\x9b' + length.to_bytes(4, 'big') + key).hexdigest().upper()
    return None


def fingerprint_page(soup, html, text, base_url, crypto_addresses, emails):
    """Return (dom_signature, text_signature, [(kind, value), ...])"""
    dom = minhash(dom_features(soup), MIN_DOM_FEATURES)
    words = minhash(text_features(text), MIN_TEXT_FEATURES)
    kinds = {
        'form': form_signatures(soup, base_url),
        'asset': asset_paths(soup, base_url),
        'pgp': pgp_fingerprints(html),
        'crypto': [f'{chain}:{a}' for chain, found in crypto_addresses.items() for a in found],
        'email': [m.lower() for m in emails],
    }
    values = [(kind, value) for kind, found in kinds.items()
              for value in list(dict.fromkeys(v for v in found if len(v) <= 190))[:MAX_VALUES]]
    return dom, words, values
