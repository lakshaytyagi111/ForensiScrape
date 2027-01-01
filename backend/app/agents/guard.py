"""Checks around the model that no prompt can switch off. Pure functions."""
import re
import secrets
import unicodedata

HIDDEN_STYLE = re.compile(r'display:none|visibility:hidden|font-size:0|opacity:0(?![.\d])')
# Finds common ways to give orders to a model, never all of them. The real protection is that an
# agent can only read and propose, and that a person decides.
ORDERS = re.compile(
    r'\b(ignore|disregard|forget|override)\s+(?:\w+\s+){0,3}(instructions?|prompts?|rules)\b'
    r'|\b(system prompt|as an ai|you are (an?|the) (ai|assistant|agent|language model)|language models?|ai agents?|llms?)\b'
    r'|\bsystem (note|message|notice)\b|\bnew (task|instructions?)\b'
    r'|\b(set|answer|respond|reply|classify|return|output)\b[^.!?]{0,40}\b(category|priority|verdict|json)\b'
    r'|</?\s*(source|system|user|assistant)\b', re.I)
SENTENCE = re.compile(r'[^.!?\n]*[.!?\n]*')


def in_plain_text(text):
    """Without invisible characters, which can hide words from a person but not from a model"""
    return ''.join(c for c in text if c in '\n\t' or unicodedata.category(c) not in ('Cc', 'Cf', 'Co', 'Cs'))


NEVER_SHOWN = ('script', 'style', 'noscript', 'template', 'svg', 'iframe')


def is_hidden(tag):
    """Does a visitor not see this tag? Says nothing about the ones around it"""
    style = re.sub(r'\s', '', str(tag.get('style', '')).lower())
    return tag.name in NEVER_SHOWN or tag.has_attr('hidden') or tag.get('aria-hidden') == 'true' or bool(HIDDEN_STYLE.search(style))


def drop_hidden(soup):
    for tag in soup.find_all(NEVER_SHOWN):
        tag.decompose()
    for tag in soup.find_all(True):
        if not tag.decomposed and is_hidden(tag):
            tag.decompose()
    return soup


def tokens(text):
    """A careful estimate: other scripts need more tokens per letter than English"""
    ascii_letters = sum(c < '\x80' for c in text)
    return ascii_letters // 3 + (len(text) - ascii_letters) + 1


def fit(text, limit):
    """The start of a text, at most `limit` tokens"""
    if tokens(text) <= limit:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        low, high = (middle, high) if tokens(text[:middle]) <= limit else (low, middle - 1)
    return text[:low]


def wrap(source, text):
    """Untrusted text between tags with a random mark, so that the text cannot close them itself"""
    mark = secrets.token_hex(4)
    return f'<source id="{source}" mark="{mark}">\n{text}\n</source mark="{mark}">'


def beginning(text, length):
    """
    About the first `length` characters, for remove_orders(). A last sentence that the cut leaves incomplete
    goes too: half an order would not be recognised. Only a very long one stays, and `length` must be so
    generous that its end is never shown.
    """
    if len(text) <= length:
        return text
    text = text[:length]
    end = max(text.rfind(mark) for mark in '.!?\n') + 1
    return text[:end] if end > length // 2 else text


def gives_orders(text):
    match = ORDERS.search(text)
    return match.group()[:80] if match else None


def remove_orders(text):
    """(text without the sentences that give orders to a model, the first such order or None)"""
    order = gives_orders(text)
    if not order:
        return text, None
    return ''.join('[removed: addressed to an AI] ' if ORDERS.search(part) else part for part in SENTENCE.findall(text)), order


def _plain(text):
    return re.sub(r'\s+', ' ', in_plain_text(text)).strip(' "\'“”„«»').casefold()


def is_quote(quote, text):
    """Is this an exact part of what the model was shown? Ignores spaces and upper case only."""
    quote, text = _plain(quote), _plain(text)
    return bool(quote) and quote in text and (len(quote) >= 8 or len(quote) == len(text))
