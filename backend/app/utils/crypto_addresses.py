"""Find cryptocurrency addresses. Everything with a checksum is verified, not just matched."""
import hashlib
import logging
import re

from Crypto.Hash import keccak

log = logging.getLogger(__name__)

MAX_ADDRESSES = 10000  # kept per page, of all chains together

BASE58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
RIPPLE58 = 'rpshnaf39wBUDNEGHJKLM4PQRST7VWXYZ2bcdeCg65jkm8oFqi1tuvAxyz'
BECH32 = 'qpzry9x8gf2tvdw0s3jn54khce6mua7l'


def _keccak256(data):
    return keccak.new(digest_bits=256, data=data).digest()


def _base58_decode(text, alphabet=BASE58):
    number = 0
    for char in text:
        index = alphabet.find(char)
        if index < 0:
            return b''
        number = number * 58 + index
    zeros = len(text) - len(text.lstrip(alphabet[0]))
    return b'\0' * zeros + number.to_bytes((number.bit_length() + 7) // 8, 'big')


def _base58check(*versions, alphabet=BASE58):
    def check(address):
        raw = _base58_decode(address, alphabet)
        if len(raw) != 25 or raw[0] not in versions:
            return False
        return hashlib.sha256(hashlib.sha256(raw[:-4]).digest()).digest()[:4] == raw[-4:]
    return check


def _bech32(address):
    if address not in (address.lower(), address.upper()):
        return False
    prefix, _, data = address.lower().rpartition('1')
    values = [ord(c) >> 5 for c in prefix] + [0] + [ord(c) & 31 for c in prefix]
    for char in data:
        index = BECH32.find(char)
        if index < 0:
            return False
        values.append(index)
    checksum = 1
    for value in values:
        top = checksum >> 25
        checksum = (checksum & 0x1ffffff) << 5 ^ value
        for i, generator in enumerate((0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3)):
            if top >> i & 1:
                checksum ^= generator
    return checksum in (1, 0x2bc830a3)  # bech32, bech32m


def _bitcoin(address):
    return _bech32(address) if address.lower().startswith('bc1') else _base58check(0x00, 0x05)(address)


def _litecoin(address):
    return _bech32(address) if address.lower().startswith('ltc1') else _base58check(0x30)(address)


def _bitcoin_cash(address):
    data = address.lower().split(':')[-1]
    checksum = 1
    for value in [ord(c) & 31 for c in 'bitcoincash'] + [0] + [BECH32.index(c) for c in data]:
        top = checksum >> 35
        checksum = (checksum & 0x07ffffffff) << 5 ^ value
        for i, generator in enumerate((0x98f2bc8e61, 0x79b76d99e2, 0xf33e5fb3c4, 0xae2eabe2a8, 0x1e4f43e470)):
            if top >> i & 1:
                checksum ^= generator
    return checksum == 1


def _ethereum(address):
    body = address[2:]
    if body in (body.lower(), body.upper()):
        return True  # written without the optional checksum
    digest = _keccak256(body.lower().encode()).hex()
    return all(c.isdigit() or c.isupper() == (int(h, 16) >= 8) for c, h in zip(body, digest))


def _monero(address):
    # Monero encodes blocks of 8 bytes as 11 characters; the last 5 bytes are 7 characters
    blocks = [address[i:i + 11] for i in range(0, 95, 11)]
    try:
        raw = b''.join(
            int.from_bytes(_base58_decode(block), 'big').to_bytes(8 if len(block) == 11 else 5, 'big')
            for block in blocks
        )
    except OverflowError:
        return False
    return _keccak256(raw[:-4])[:4] == raw[-4:]


def _solana(address):
    # Solana has no checksum: only accept 32-byte values that do not look like plain words
    return (len(_base58_decode(address)) == 32
            and all(re.search(p, address) for p in ('[0-9]', '[a-z]', '[A-Z]')))


# An ETH address is also valid on Polygon, BSC etc., so it is reported once
CHAINS = {
    'bitcoin': (r'\b(?:[13][1-9A-HJ-NP-Za-km-z]{25,34}|(?:bc1[a-z0-9]{39,59}|BC1[A-Z0-9]{39,59}))\b', _bitcoin),
    'ethereum': (r'\b0x[a-fA-F0-9]{40}\b', _ethereum),
    'litecoin': (r'\b(?:[LM][1-9A-HJ-NP-Za-km-z]{26,33}|ltc1[a-z0-9]{39,59})\b',
                 lambda a: _litecoin(a) or _base58check(0x32)(a)),
    'dogecoin': (r'\bD[1-9A-HJ-NP-Za-km-z]{33}\b', _base58check(0x1e)),
    'bitcoin_cash': (r'\b(?:bitcoincash:)?[qp][qpzry9x8gf2tvdw0s3jn54khce6mua7l]{41}\b', _bitcoin_cash),
    'tron': (r'\bT[1-9A-HJ-NP-Za-km-z]{33}\b', _base58check(0x41)),
    'monero': (r'\b[48][1-9A-HJ-NP-Za-km-z]{94}\b', _monero),
    'ripple': (r'\br[1-9A-HJ-NP-Za-km-z]{24,34}\b', _base58check(0x00, alphabet=RIPPLE58)),
    'cardano': (r'\baddr1[a-z0-9]{53,98}\b', _bech32),
    'solana': (r'\b[1-9A-HJ-NP-Za-km-z]{32,44}\b', _solana),
}


def find_crypto_addresses(text):
    """Return {chain: [addresses]} for the chains found, in page order"""
    found, seen = {}, set()
    for chain, (pattern, is_valid) in CHAINS.items():
        matches = [a for a in dict.fromkeys(re.findall(pattern, text)) if a not in seen and is_valid(a)]
        if matches:
            found[chain] = matches
            seen.update(matches)
    return _limited(found)


def _limited(found):
    """At most MAX_ADDRESSES. The rarest chains are kept first, so that a flood of one cannot hide the others."""
    total, room = sum(map(len, found.values())), MAX_ADDRESSES
    if total <= room:
        return found
    for done, chain in enumerate(sorted(found, key=lambda c: len(found[c]))):
        found[chain] = found[chain][:room // (len(found) - done)]
        room -= len(found[chain])
    log.warning('A page has too many crypto addresses, kept %d of %d', MAX_ADDRESSES - room, total)
    return found
