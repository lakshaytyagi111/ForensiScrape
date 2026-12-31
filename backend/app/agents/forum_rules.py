"""Finds posts on saved forum pages with CSS selectors, and tests whether selectors are right"""
import re
from collections import Counter

from app.agents.pages import in_thread

# Tried before any model is asked. A wrong guess is harmless: every rule must pass test_rules()
KNOWN = {
    'phpbb': [('div.post', '.username-coloured, .username', 'p.author time'), ('div.post', '.username-coloured, .username', 'p.author')],
    'xenforo': [('article.message', '.message-name .username', '.message-attribution time')],
    'mybb': [('div.post', '.author_information .largetext', '.post_date')],
    'smf': [('div.post_wrapper', '.poster h4 a', '.postinfo a')],
}
MARKS = {'phpbb': ('phpbb', 'viewtopic.php'), 'xenforo': ('xenforo', 'data-xf-init'), 'mybb': ('mybb',),
         'smf': ('simple machines', 'smf_scripturl'), 'vbulletin': ('vbulletin',), 'discourse': ('discourse',)}
# No ":" or brackets: they allow slow searches, and simple selectors are easier to review
SELECTOR = re.compile(r'[\w\-.#> ,]{1,150}')
NOT_NAMES = {'guest', 'member', 'admin', 'moderator', 'reply', 'quote', 'login', 'register', 'posted by', 'author'}
MAX_POSTS = 200  # per page


def is_safe(selector):
    return bool(SELECTOR.fullmatch(selector)) and len(re.split(r'[ >,]+', selector)) <= 8


def guess_software(html):
    html = html.lower()
    found = Counter({name: sum(html.count(m) for m in marks) for name, marks in MARKS.items()})
    name, count = found.most_common(1)[0]
    return name if count else None


def find_posts(soup, rules):
    """[(username or None, date or None, text)]"""
    found = []
    for post in soup.select(rules['post'], limit=MAX_POSTS):
        name = post.select_one(rules['username'])
        date = post.select_one(rules['date']) if rules['date'] else None
        found.append((' '.join(name.get_text(' ').split()) if name else None,
                      (date.get('datetime') or ' '.join(date.get_text(' ').split()))[:60] if date else None,
                      ' '.join(post.get_text(' ').split())))
    return found


def _is_name(name):
    return bool(name) and 2 <= len(name) <= 40 and name.lower() not in NOT_NAMES and len(name.split()) <= 4


def test_rules(soups, rules):
    """(problem or None, numbers for the reviewer). Runs in a real thread."""
    if not is_safe(rules['post']) or not is_safe(rules['username']) or (rules['date'] and not is_safe(rules['date'])):
        return 'Selectors may only have tags, classes, ids, spaces, commas and ">", and at most 8 parts.', None
    try:
        pages = [p for p in in_thread(lambda: [find_posts(s, rules) for s in soups]) if len(p) > 1]
    except Exception:  # soupsieve refuses invalid selectors
        return 'A selector is not valid CSS.', None
    posts = [post for page in pages for post in page]
    if not posts:
        return f"`{rules['post']}` does not find several posts on any page.", None
    good = [name for name, _, _ in posts if _is_name(name)]
    if len(good) < 0.9 * len(posts):
        return (f"`{rules['post']}` finds {len(posts)} blocks, but `{rules['username']}` finds a name in only "
                f'{len(good)} of them.'), None
    if len(set(good)) < 2:
        return f"`{rules['username']}` finds the same text in every post, so it is not the author.", None
    # An author's name alone is not a post
    if sum(len(body) - len(name or '') > 10 for name, _, body in posts) < 0.8 * len(posts):
        return f"`{rules['post']}` finds blocks without text. Choose the element around author and text.", None
    dated = sum(bool(date and any(c.isdigit() for c in date)) for _, date, _ in posts)
    if rules['date'] and dated < 0.5 * len(posts):
        rules['date'] = ''  # a wrong date rule is worse than none
        dated = 0
    return None, {'pages_with_posts': len(pages), 'posts': len(posts), 'with_date': dated, 'authors': len(set(good))}


def outline(soup, lines=140):
    """The structure of a page in few words: repeated neighbours are counted, texts cut"""
    result = []

    def label(tag):
        classes = ''.join(f'.{c}' for c in (tag.get('class') or [])[:4])
        return tag.name + (f"#{tag['id']}" if tag.get('id') and not re.search(r'\d', tag['id']) else '') + classes

    def visit(tag, level):
        seen = Counter()
        children = [c for c in tag.children if getattr(c, 'name', None)]
        total = Counter(label(c) for c in children)
        for child in children:
            if len(result) >= lines:
                return
            name = label(child)
            seen[name] += 1
            if seen[name] > 2:
                if seen[name] == 3:
                    result.append(f"{' ' * level}... {total[name] - 2} more like {name}")
                continue
            own = ' '.join(' '.join(s for s in child.find_all(string=True, recursive=False)).split())
            shown = f' "{own[:40]}"' if own else ''
            result.append(f"{' ' * level}{name}{shown}")
            if level < 14:
                visit(child, level + 1)
    visit(soup.body or soup, 0)
    return '\n'.join(result)
