"""
Recognises pictures and other files that a site sends as a web page. Pure functions: no network, no database.

Two signs: a known signature at the start, or NUL bytes, which text only has in UTF-16 and UTF-32. SVG is text and passes:
sent as HTML, a browser reads it like the drawings inside other pages, and we never draw it.
"""
import codecs
import re

from app.errors import ScrapeFailed

HEAD = 1024

_BLANK = rb'(?:\xef\xbb\xbf|\xff\xfe|\xfe\xff|[\t\n\x0b\x0c\r ])*+'
_SIGNATURE = re.compile(_BLANK + rb'(?:' + rb'|'.join((
    rb'\x89PNG', rb'\xff\xd8\xff', rb'RIFF.{4}(?:WEBP|WAVE|AVI |ACON|RMID)',  # pictures, sound, video
    rb'\x1aE\xdf\xa3', rb'FLV\x01', rb'.{4}ftyp',
    rb'%PDF-[0-9]', rb'%!PS-Adobe', rb'\{\\rtf[0-9]', rb'\xd0\xcf\x11\xe0',  # documents
    rb'PK(?:\x03\x04|\x05\x06|\x07\x08)', rb'Rar!\x1a\x07', rb'7z\xbc\xaf', rb'\x1f\x8b', rb'BZh[1-9](?:1AY&SY|\x17rE8P)',  # archives
    rb'\xfd7zXZ', rb'\x28\xb5\x2f\xfd',
    rb'\x7fELF', rb'\xca\xfe\xba\xbe', rb'[\xce\xcf]\xfa\xed\xfe', rb'\xfe\xed\xfa[\xce\xcf]',  # programs
)) + rb')', re.S)
# Text can begin like this too ("GIF89a is ...", or Russian in windows-1251), so it needs a second sign
_MAYBE = re.compile(_BLANK + rb'(?:GIF8[79]a|BM|MZ|ID3|OggS|fLaC|wOF[F2]|[FCZ]WS|II\*|MM|\xff\x0a|\xff[\xe2-\xe7\xf2-\xff])')
_CONTROL = re.compile(rb'[\x00-\x08\x0e-\x1a\x1c-\x1f]')  # never in text, see the WHATWG standard "MIME Sniffing"

_WIDE = {'utf-32-le': codecs.BOM_UTF32_LE, 'utf-32-be': codecs.BOM_UTF32_BE, 'utf-16-le': codecs.BOM_UTF16_LE, 'utf-16-be': codecs.BOM_UTF16_BE}
_NOT_TEXT = re.compile('[\x00-\x08\x0e-\x1a\x1c-\x1f\ufffe\uffff]')


class FileRefused(ScrapeFailed):
    def __init__(self):
        super().__init__('This URL is a file, not a web page')


def refuse_file(body):
    """Raise FileRefused unless this is text. Works on the start of a body too."""
    maybe = _MAYBE.match(body)
    if (_SIGNATURE.match(body) or maybe and _CONTROL.search(body, maybe.start(), maybe.end() + HEAD)
            or b'\0' in body and not wide_charset(body)):
        raise FileRefused()


def wide_charset(body):
    """
    The kind of UTF-16 or UTF-32 a text is really in, or None. The label is not asked: a site can send a picture
    with any label, and pages without one exist. Without a byte order mark some of the text must be ASCII, such as its tags.
    """
    marked = next((charset for charset, mark in _WIDE.items() if body.startswith(mark)), None)
    if not marked and b'\0' not in body:
        return None
    for charset in [marked] if marked else _WIDE:
        try:
            text = codecs.getincrementaldecoder(charset)().decode(body)  # the end may be cut
        except UnicodeDecodeError:
            continue
        start = text[:20000]
        if text and not _NOT_TEXT.search(text) and (marked or sum(map(str.isascii, start)) > len(start) / 10):
            return charset
    return None
