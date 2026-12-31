"""
Takes embedded files ("data:" addresses) out of a page before it is saved. Images are never downloaded, but
such an address brings one inside the HTML. Pure functions: no network, no database.

A browser reads many spellings as "data:": any letter case, entities, control characters inside, CSS and script
escapes. So two steps: values of attributes are read as a browser reads them, documents inside them included, and
then the whole text is searched, which covers scripts, styles, comments and broken markup.

The work grows with the length of the text only: patterns do not backtrack, and `_finder` never searches a part twice.
"""
import hashlib
import html
import re

MAX_NESTED = 5  # documents inside documents; anything deeper is replaced as a whole
MAX_HASHED = 10000  # per page; more markers have no hash, or a page of tiny files would grow tenfold
NOWHERE = (float('inf'), float('inf'))

# "&" itself may be written as an entity, once per level of nested documents
_AMP = r'&(?:amp;?+|\#0*+38;?+|\#x0*+26;?+)*+'


def _entity(codes, names=''):
    numbers = '|'.join(str(c) for c in codes)
    hexadecimal = '|'.join(f'{c:x}' for c in codes)
    return rf'{_AMP}(?:\#0*+(?:{numbers})(?![0-9]);?+|\#x0*+(?:{hexadecimal})(?![0-9a-f]);?+{names})'


def _letter(char):
    codes = sorted({ord(char), ord(char.upper())})
    escape = '|'.join(f'{c:x}' for c in codes)
    names = '|colon;' if char == ':' else ''
    own = rf'\\?{char}' if char in 't:' else char  # "\a" and "\d" mean something else in CSS
    return rf'(?:{own}|{_entity(codes, names)}|\\(?:x|u00|u\{{)?0{{0,4}}+(?:{escape})\}}?+\s?+)'


_INVISIBLE = (rf'[\x00-\x1f\x7f]|{_AMP}(?:\#0*+(?:[12][0-9]|3[01]|127|[1-9])?(?![0-9x]);?+'
              rf'|\#x0*+(?:1[0-9a-f]|7f|[1-9a-f])?(?![0-9a-f]);?+|tab;|newline;)|\\[nr\r\n]')
_SPACE = rf'[\s\u200b-\u200d\u2060\ufeff\xad]|{_entity([32])}'


def _scheme(ignored):
    return re.compile(rf'(?:{ignored})*+'.join(map(_letter, 'data:')), re.I)


SCHEME = _scheme(_INVISIBLE)
LOOSE = _scheme(f'{_INVISIBLE}|{_SPACE}')  # no browser accepts blanks, but the file would be there all the same
MARKER = re.compile(r'removed;(?:sha256=[0-9a-f]{64};)?bytes=\d++(?![,;])')

# What tells an embedded file from words like "data: 5, 6" or {data:x,url:y} in a script
_COMMA = re.compile(rf',|\\(?:x|u00)?0{{0,4}}+2c\s?+|{_entity([44], "|comma;")}', re.I)
_FILE_TYPE = re.compile(rf'base64|(?<![\w.+*-])[a-z][\w.+*-]*+/|{_AMP}(?:\#|\w++;)|\\', re.I)
_KNOWN_TYPE = re.compile(rf'base64|(?:image|text|application|audio|video|font|multipart)/|{_AMP}(?:\#|\w++;)|\\', re.I)
_PERCENT = re.compile(r'%[0-9a-f]{2}', re.I)
_BLANK = re.compile(r'(?<![;\s])\s')  # an address without quotes has blanks only after ";"

_CLOSING = {'"': r'(?<!\\)"', "'": r"(?<!\\)'", '`': r'(?<!\\)`', '(': r'\)', '\\"': '"', "\\'": "'"}
_END = re.compile(rf'[\s"\'`<>)]|{_AMP}(?:quot|apos|lt|gt|\#0*+(?:34|39|60|62)(?![0-9])|\#x0*+(?:22|27|3c|3e)(?![0-9a-f]))', re.I)
_BASE64_LINES = re.compile(r'[\w+/%-]*+=*+(?:\s++[\w+/%-]{20,}+=*+)*+')

# Tags as browsers read them. A quote that is never closed ends with the text
_TAG = re.compile(r'<[a-z][^\s/>]*+[\s/]*+', re.I)
_ATTRIBUTE = (r'{}[^\s/>][^\s/>=]*+)(?:\s*+=\s*+({}"[^"]*+(?:"|\Z)|\'[^\']*+(?:\'|\Z)|[^\s>"\'][^\s>]*+)?+)?+[\s/]*+')
_ATTRIBUTES = re.compile('(?:' + _ATTRIBUTE.format('(?:', '?:') + '){1,2000}+')  # short calls: a regex blocks the server
_ATTRIBUTE = re.compile(_ATTRIBUTE.format('(', ''))
# <meta http-equiv=refresh content="0; url=data:...">
_LEAD = re.compile(r'[\x00-\x20\x7f]*+(?:[\d.]*+[\s;,]*+(?:url\s*+=\s*+)?+(["\']?)\s*+)', re.I)


def remove_embedded(text):
    """(text with a marker in place of each embedded file, number of them)"""
    found = []
    return _markup(text, found, 0), len(found)


def has_embedded(text):
    """Is there an embedded file anywhere in this address or value?"""
    found = []
    _search(text, found, LOOSE, address=True)
    return bool(found)


def is_embedded(address):
    """Is the whole address an embedded file?"""
    return _whole(address, []) is not None


def _marker(removed, found):
    raw = removed.encode('utf-8', 'replace')
    found.append(len(raw))
    digest = f'sha256={hashlib.sha256(raw).hexdigest()};' if len(found) <= MAX_HASHED else ''
    return f'data:removed;{digest}bytes={len(raw)}'


def _finder(pattern, text):
    """The first match at or after a position, for positions that only grow. Reads the text once in total."""
    span = (-1, -1)

    def find(position):
        nonlocal span
        if span[0] < position:
            match = pattern.search(text, position)
            span = match.span() if match else NOWHERE
        return span
    return find


def _markup(text, found, depth):
    """A document or a value that may hold one"""
    hit = _finder(LOOSE, text)
    if hit(0) is NOWHERE:
        return text
    if depth > MAX_NESTED:
        return _marker(text, found)
    parts, done, position = [], 0, 0
    while tag := _TAG.search(text, position):
        start = position = tag.end()
        if hit(tag.start()) is NOWHERE:
            break
        while more := _ATTRIBUTES.match(text, position):
            position = more.end()
        if hit(start)[0] >= position:
            continue
        for attribute in _ATTRIBUTE.finditer(text, start, position):
            first, last = attribute.span(2)
            if first < 0 or hit(first)[0] >= last:
                continue
            new = _value(attribute[1].lower(), attribute[2], found, depth)
            if new != attribute[2]:
                parts += [text[done:first], new]
                done = last
    parts.append(text[done:])
    return _search(''.join(parts), found, SCHEME)


def _value(name, raw, found, depth):
    """The value of an attribute, with its quotes"""
    quote = raw[0] if raw[0] in '"\'' else ''
    inside = raw[1:-1] if quote and len(raw) > 1 and raw[-1] == quote else raw[len(quote):]
    try:
        value = html.unescape(inside)
    except ValueError:  # an entity with thousands of digits
        return f'{quote}{_marker(inside, found)}{quote}'
    new = None if name.endswith('srcset') else _whole(value, found)  # srcset is a list of addresses
    if new is None:
        new = _markup(value, found, depth + 1)
    if new == value:
        return raw
    if value == inside:  # no entities, so nothing to escape again
        return f'{quote}{new}{quote}'
    return f'"{html.escape(new)}"'


def _whole(value, found):
    """An attribute that is one address: everything up to its end belongs to the file, blanks and quotes too"""
    lead = _LEAD.match(value)
    scheme = LOOSE.match(value, lead.end())
    if not scheme or MARKER.match(value, scheme.end()):
        return None
    end = len(value)
    if lead[1] and value.rstrip().endswith(lead[1]):
        end = len(value.rstrip()) - 1
    comma = _COMMA.search(value, scheme.end(), end)
    if not comma or not value[comma.end():end].strip():
        return None
    kind = _FILE_TYPE.search(value, scheme.end(), comma.start())
    if not kind and value[scheme.end():comma.start()].strip() and not _PERCENT.search(value, comma.end(), end):
        return None
    return value[:scheme.start()] + _marker(value[scheme.start():end], found) + value[end:]


def _search(text, found, scheme, address=False):
    """Embedded files anywhere in a text, such as url(...) in a style or a string in a script. An address has no quotes around it"""
    hit = scheme.search(text)
    if not hit:
        return text
    comma, percent, blank, end = (_finder(p, text) for p in (_COMMA, _PERCENT, _BLANK, _END))
    # Without quotes it may be a script such as {data:a/b,x:1}, so only types that a file can have count
    kinds = {True: _finder(_FILE_TYPE, text), False: _finder(_KNOWN_TYPE, text)}
    closing = {opening: _finder(re.compile(pattern), text) for opening, pattern in _CLOSING.items()}
    parts, done, position = [], 0, 0
    while hit := scheme.search(text, position):
        start, position = hit.span()
        ours = MARKER.match(text, position)
        if ours:
            position = ours.end()
            continue
        type_end, data = comma(position)
        if data == float('inf'):
            break  # no file without a comma
        before = text[max(0, start - 50):start].rstrip()
        opening = before[-2:] if before[-2:] in closing else before[-1:]
        stop = closing[opening](position)[0] if opening in closing else NOWHERE[0]
        quoted = stop != NOWHERE[0]
        if address:
            stop = len(text)
        elif not quoted:
            stop = NOWHERE[0] if blank(position)[0] < type_end else min(end(data)[0], len(text))
            if stop == NOWHERE[0] or end(position)[0] < type_end and text[int(end(position)[0])] in '"\'`<>)':
                continue
        if type_end >= stop or not (
                kinds[quoted](position)[0] < type_end or percent(data)[0] < stop
                or type_end - position < 50 and not text[position:type_end].strip()):
            continue
        if not quoted and 'base64' in text[position:type_end].lower():
            stop = max(stop, _BASE64_LINES.match(text, data).end())
        while stop > data and text[stop - 1] in ('\\' if quoted else '\\,'):
            stop -= 1
        if not text[data:stop].strip():
            continue
        parts += [text[done:start], _marker(text[start:stop], found)]
        done = position = stop
    parts.append(text[done:])
    return ''.join(parts)
