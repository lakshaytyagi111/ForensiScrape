"""The text of a saved page for a person who reads it: in lines as on the page, without the parts that a visitor does not see"""
import re

from bs4 import BeautifulSoup
from bs4.element import NavigableString, PreformattedString

from app.agents.guard import in_plain_text, is_hidden

BLOCKS = frozenset("""address article aside blockquote body br caption center dd details dialog div dl dt fieldset figcaption figure footer form h1 h2 h3
                      h4 h5 h6 header hr legend li main nav ol option p pre section summary table tbody tfoot thead tr ul""".split())
CELLS = frozenset(('td', 'th', 'button', 'label', 'select'))
KEEPS_LINES = frozenset(('pre', 'textarea'))  # such as a PGP key
LINE, SPACE = '\n', ' '


def readable(html):
    """
    Pure CPU work, for in_thread(). Pages are hostile: each part of the tree is looked at once, and the tree is not changed,
    because both an insertion and a recursion become slow or fail with a page that is nested or repeated absurdly often.
    """
    parts, todo = [], [(BeautifulSoup(html, 'html.parser'), False)]
    while todo:
        node, keep = todo.pop()
        if type(node) is str:
            parts.append(node)
        elif isinstance(node, NavigableString):
            if not isinstance(node, PreformattedString):  # a comment and the like
                parts.append(str(node) if keep else re.sub(r'\s+', SPACE, node))
        elif node.name != 'title' and not is_hidden(node):
            around = LINE if node.name in BLOCKS else SPACE if node.name in CELLS else None
            if around:
                parts.append(around)
                todo.append((around, keep))
            keep = keep or node.name in KEEPS_LINES
            todo.extend((child, keep) for child in reversed(node.contents))
    lines = (SPACE.join(line.split()) for line in in_plain_text(''.join(parts)).split(LINE))
    return re.sub(r'\n{3,}', '\n\n', LINE.join(lines)).strip()
