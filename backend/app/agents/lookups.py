"""
What the investigator can look up: (context, library, argument) -> text for the model.

All of them read, only from the user's library, and none opens a website. Text of strangers goes through
context.show(), which marks it as untrusted and remembers it, so that quotes can be checked. If its source is not a page
number, context.use() names the pages it comes from: an answer disappears when one of them is removed.
"""
import re
from collections import Counter
from urllib.parse import urlsplit

from app.agents.context import Rejected
from app.agents.pages import text_of

RESULTS = 8
RESULT_TOKENS = 750
PAGE_LETTERS = 2200
ALMOST_EMPTY = 200  # letters
RELATED_VERSIONS = 10
NO_PAGE = 'There is no such page.'
KINDS = {  # what the user may call it: the kinds in the database
    'wallet': ['crypto'], 'crypto': ['crypto'], 'mail': ['email'], 'pgp': ['pgp'], 'telegram': ['telegram'], 'jabber': ['jabber'],
    'xmpp': ['jabber'], 'session': ['session'], 'tox': ['tox'], 'analytic': ['analytics'], 'leak': ['leak'], 'onion': ['own_onion', 'onion'],
    'software': ['software'], 'server': ['software'], 'contact': ['email', 'telegram', 'jabber', 'session', 'tox'],
    'all': ['crypto', 'email', 'pgp', 'telegram', 'jabber', 'session', 'tox', 'analytics', 'leak', 'own_onion']}
NAMES = {'own_onion': 'own onion address', 'onion': 'mentions onion', 'crypto': 'wallet', 'leak': 'possible leak', 'pgp': 'PGP key'}
FIRST_HEADERS = ('onion-location', 'server', 'x-powered-by', 'via', 'content-type', 'last-modified', 'etag', 'retry-after')


NUMBER = re.compile(r'(?<![\w.-])#?(\d{1,15})(?=$|[\s,;)])')  # not the digits in a site name


def _page_number(library, argument):
    """A page number, or the newest page of a site"""
    match = NUMBER.search(argument)
    if match:
        return int(match[1])
    host = library.find_host(argument)
    if not host:
        raise Rejected('Give the number of a page.')
    return library.hosts[host][0]


def _site(library, argument):
    host = library.find_host(argument)
    if not host:
        raise Rejected('No saved site matches, or several do. Give its full name or the number of one of its pages.')
    return host


def _day(page):
    return f"{page['scraped_at']:%Y-%m-%d}"


def _name(row):
    return f"{NAMES.get(row['kind'], row['kind'])}: {row['value']}"


def base_url(url):
    parts = urlsplit(url)
    return f'{parts.scheme}://{parts.netloc}'


def card(context, library, session_id):
    """The first things to know about a page, or None. Given before the first lookup when a question names a page."""
    page = library.pages.get(session_id)
    if not page:
        return None
    lines = [f"Title: {page['title'] or 'none'}", f"Address: {page['final_url'][:300]}", f"Base URL: {base_url(page['final_url'])}",
             f"Saved: {page['scraped_at']:%Y-%m-%d %H:%M}, HTTP status {page['status_code']}"]
    lines += [f"Own onion address, named by the site itself: {r['value']}" for r in library.values_on([session_id], ['own_onion'])]
    loaded = library.load(session_id)
    if loaded and len(text_of(loaded[1])) < ALMOST_EMPTY:
        lines.append('Almost no visible text. This may be a bot check, a login or an error page instead of the real content.')
    return f'Page {session_id}:\n' + context.show(session_id, '\n'.join(lines), 300)


def list_pages(context, library, argument):
    words = '' if argument.lower().strip() in ('all', 'any', '*') else argument
    rows = library.addresses(words)
    if not rows:
        return 'No saved page has this in its title or address. Use `all` to list everything, or `search_pages` for words in the text.'
    context.use(*(r['id'] for r in rows[:20]))
    lines = [f"Page {r['id']}: {r['title'] or 'no title'} | {r['final_url'][:110]} | saved {_day(r)}"
             + (f" | {r['versions']} versions" if r['versions'] > 1 else '') for r in rows[:20]]
    return f'{len(rows)} addresses match, the newest {len(lines)}:\n' + context.show('pages', '\n'.join(lines), RESULT_TOKENS)


def list_sites(context, library, argument):
    words = [] if argument.lower().strip() in ('all', 'any', '*') else argument.lower().split()
    rows, onions = [], {}
    for r in library.values_on(library.ids, ['own_onion']):
        if r['id'] in library.pages:
            onions.setdefault(library.pages[r['id']]['host'], r)
    for host, ids in library.hosts.items():
        title, _, titled = library.titles(host)[0]
        if all(w in f'{host} {title}'.lower() for w in words):
            if len(rows) < 20:
                context.use(ids[0], titled, *([onions[host]['id']] if host in onions else ()))
            rows.append(f"{host} | {len({library.pages[i]['final_url'] for i in ids})} pages | saved {_day(library.pages[ids[-1]])} to "
                        f"{_day(library.pages[ids[0]])} | {title[:60]} | newest is page {ids[0]}"
                        + (f" | has an onion version: {onions[host]['value']}" if host in onions else ''))
    return f'{len(rows)} sites match, the newest {min(len(rows), 20)}:\n' + context.show('sites', '\n'.join(rows[:20]), RESULT_TOKENS) \
        if rows else 'No saved site matches.'


def search_pages(context, library, argument):
    words = re.findall(r'[^\s,;"“”?]{2,}', argument.lower())[:6]
    if not words:
        raise Rejected('Search for at least one word.')
    found = library.search(words, RESULTS)
    return '\n'.join(f"Page {i}, {url[:120]}{'' if complete else ' (only some of the words)'}:\n{context.show(i, snippet, 130)}"
                     for i, url, snippet, complete in found) or 'No saved page has these words.'


def read_page(context, library, argument):
    session_id = _page_number(library, argument)
    part = re.search(r'part\s*(\d{1,3})', argument)
    part = max(int(part[1]), 1) if part else 1
    loaded = library.load(session_id)
    if not loaded:
        return 'There is no such page, or it cannot be read.'
    body = text_of(loaded[1])
    parts = max((len(body) - 1) // PAGE_LETTERS + 1, 1)
    piece = body[(part - 1) * PAGE_LETTERS:part * PAGE_LETTERS]
    note = 'This is all visible text of the page.\n' if len(body) < ALMOST_EMPTY else ''
    return f'Page {session_id}, part {part} of {parts}, {loaded[0][:150]}\n{note}{context.show(session_id, piece, RESULT_TOKENS)}'


def page_facts(context, library, argument):
    session_id = _page_number(library, argument)
    if session_id not in library.pages:
        return NO_PAGE
    values = [_name(r) for r in library.values_on([session_id])]
    links = library.links_from([session_id])
    lines = values[:30] or ['No wallet, contact or PGP key was found.']
    lines += [f"Link to another site: {link['url'][:120]} ({(link['url_text'] or '')[:40]})" for link in links[:15]]
    if len(links) > 15:
        lines.append(f'{len(links)} such links in total')
    return f'Page {session_id}:\n{context.show(session_id, chr(10).join(lines), RESULT_TOKENS)}'


def page_technical(context, library, argument):
    session_id = _page_number(library, argument)
    page, capture = library.pages.get(session_id), library.capture(session_id)
    if not page:
        return NO_PAGE
    if not capture:
        return 'This page was saved by an old version, without technical data.'
    lines = [f"Base URL: {base_url(page['final_url'])}", f"HTTP status: {page['status_code']}",
             f"Received: {capture['fetched_at']:%Y-%m-%d %H:%M:%S} UTC, {capture['body_bytes']} bytes", f"SHA-256: {capture['body_sha256']}"]
    lines += [f'Redirected from: {url[:150]}' for url in library.redirects(session_id)]
    lines += [_name(r) for r in library.values_on([session_id], ['own_onion', 'software', 'leak', 'analytics'])]
    headers = sorted(capture['response_headers'], key=lambda h: FIRST_HEADERS.index(h[0].lower()) if h[0].lower() in FIRST_HEADERS else 99)
    lines += ['Response headers:'] + [f'{name}: {value[:110]}' for name, value in headers[:40]]
    return f'Page {session_id}:\n{context.show(session_id, chr(10).join(lines), RESULT_TOKENS)}'


def site_overview(context, library, argument):
    host = _site(library, argument)
    ids = library.hosts[host]
    lines = [f"Site: {host}", f"{len({library.pages[i]['final_url'] for i in ids})} addresses in {len(ids)} saved versions, "
             f"from {_day(library.pages[ids[-1]])} to {_day(library.pages[ids[0]])}",
             'Titles: ' + ', '.join(f'{t[:60]} ({n})' for t, n, _ in library.titles(host)[:5])]
    context.use(ids[0], ids[-1], *(i for *_, i in library.titles(host)[:5]))
    seen = {}
    for row in library.values_on(ids, (*KINDS['all'], 'software')):
        seen.setdefault((row['kind'], row['value']), row)
    context.use(*(r['id'] for r in list(seen.values())[:25]))
    lines += [f"{_name(r)} (page {r['id']})" for r in list(seen.values())[:25]]
    out, linked_on = Counter(), {}
    for link in library.links_from(ids[:200]):
        other = urlsplit(link['url']).hostname or ''
        out[other] += 1
        linked_on.setdefault(other, link['id'])
    linking = list(library.links_to(host).items())[:10]
    context.use(*(linked_on[h] for h, _ in out.most_common(12)), *(i for _, i in linking))
    lines.append('Links to: ' + (', '.join(f"{h}{' (saved)' if h in library.hosts else ''}" for h, _ in out.most_common(12) if h) or 'no other site'))
    lines.append('Your saved sites that link to it: ' + (', '.join(f'{h} (page {i})' for h, i in linking) or 'none'))
    return context.show('site', '\n'.join(lines), RESULT_TOKENS)


def timeline(context, library, argument):
    host = library.find_host(argument)
    if host:
        ids, events = list(reversed(library.hosts[host])), []
        values, contents = {}, {}
        for row in library.values_on(ids):
            values.setdefault(row['id'], set()).add(_name(row))
        for i in ids:
            contents[i] = library.capture(i) if len(ids) <= 300 else None
        last, new = {}, Counter()
        for i in ids:
            page, before = library.pages[i], last.get(library.pages[i]['final_url'])
            last[page['final_url']] = i
            if before is None:
                new[_day(page)] += 1
                continue
            changes = [f'{v} appeared' for v in sorted(values.get(i, set()) - values.get(before, set()))]
            changes += [f'{v} disappeared' for v in sorted(values.get(before, set()) - values.get(i, set()))]
            if page['title'] != library.pages[before]['title']:
                changes.append(f"title became {page['title']}")
            if not changes and contents[i] and contents[before] and contents[i]['content_sha256'] != contents[before]['content_sha256']:
                changes.append('the content changed')
            if changes:
                events.append((_day(page), f"page {i} (before: page {before}): {'; '.join(changes)[:300]}"))
        context.use(*ids)
        events += [(day, f'{n} address(es) saved for the first time') for day, n in new.items()]
        lines = [f'{day}: {what}' for day, what in sorted(events)]
        return f'Timeline of {host}, {len(lines)} events:\n' + context.show('timeline', '\n'.join(lines[-30:]), RESULT_TOKENS)
    if len(argument.strip()) < 5:
        raise Rejected('Give a site, the number of a page, or a wallet or contact.')
    rows = [r for r in reversed(library.find_value(argument.strip())) if r['id'] in library.pages]
    if not rows:
        return 'No saved site or identifier matches.'
    sites = {}
    for row in rows:
        sites.setdefault((library.pages[row['id']]['host'], _name(row)), []).append(row['id'])
    context.use(*(i for ids in list(sites.values())[:25] for i in (ids[0], ids[-1])))
    lines = [f"{_day(library.pages[ids[0]])} to {_day(library.pages[ids[-1]])}: {what} on {host}, first page {ids[0]}, last page {ids[-1]}"
             for (host, what), ids in sites.items()]
    return 'First and last seen:\n' + context.show('timeline', '\n'.join(lines[:25]), RESULT_TOKENS)


def find_value(context, library, argument):
    value = argument.strip()
    if len(value) < 3:
        raise Rejected('Give at least 3 characters of the wallet, contact, address or software.')
    rows, seen = library.find_value(value), set()
    lines = []
    for r in rows:
        page = library.pages.get(r['id'])
        if page and (page['final_url'], r['value']) not in seen and len(lines) < 15:  # not every version
            seen.add((page['final_url'], r['value']))
            lines.append(f"Page {r['id']}, {page['final_url'][:120]}: {context.show(r['id'], _name(r), 100)}")
    return '\n'.join(lines) or 'This value was not extracted from any saved page. `search_pages` looks at the text itself.'


def list_values(context, library, argument):
    kinds = list(dict.fromkeys(k for word, found in KINDS.items() if word in argument.lower() for k in found))
    if not kinds:
        raise Rejected('The argument must be one of: ' + ', '.join(KINDS))
    rows = library.values(kinds)
    context.use(*(i for r in rows[:20] for pages in list(r['sites'].values())[:5] for i in pages[:3]))
    lines = [f"{_name(r)} | on {len(r['sites'])} site(s): " + ', '.join(
        f"{host} (page {', '.join(map(str, pages[:3]))})" for host, pages in list(r['sites'].items())[:5]) for r in rows[:20]]
    return f'{len(rows)} found, most shared first:\n' + context.show('values', '\n'.join(lines), RESULT_TOKENS) if lines else 'None were extracted.'


def related_sites(context, library, argument):
    number = NUMBER.search(argument)
    # Of a site, look at several versions: a wallet may be gone from the newest one
    ids = [int(number[1])] if number else library.hosts[_site(library, argument)][:RELATED_VERSIONS]
    if ids[0] not in library.pages:
        return NO_PAGE
    session_id, named, best = ids[0], [], {}
    for i in ids:
        named, found = library.related(i)
        context.use(i, *(p for r in named for p in (r['session_id'], *r['named_on'])))
        for r in found:
            key = (r['same_operator_hints'] != {}, r['similarity'])
            if r['host'] not in best or key > best[r['host']][0]:
                best[r['host']] = key, r
    found = [r for _, r in sorted(best.values(), key=lambda b: b[0], reverse=True)]
    lines = [f"Page {r['session_id']} on {r['host']}: strong: one of them names the other as its own onion address" for r in named]
    context.use(*(r['session_id'] for r in found[:10]))
    for r in found[:10]:
        shared = [f"{NAMES.get(kind, kind)} {v}" for kind, values in r['same_operator_hints'].items() for v in values[:3]]
        strength = 'medium: same ' + ', '.join(shared) if shared else 'weak' if r['relation'] == 'same_template' else 'medium'
        lines.append(f"Page {r['session_id']} on {r['host']}: {strength}; {r['relation'].replace('_', ' ')}, {r['similarity']:.0%} alike"
                     + (f"; but different {', '.join(r['different_operator_hints'])}" if r['different_operator_hints'] else ''))
    rare = library.rare_headers(session_id)[:5]
    context.use(*(library.hosts[h][0] for *_, hosts in rare for h in hosts))
    lines += [f"{', '.join(hosts)}: weak: same rare header {name}: {value[:80]}" for name, value, hosts in rare]
    return context.show('related', '\n'.join(lines), RESULT_TOKENS) if lines else 'No other saved site is related to it.'


def compare_pages(context, library, argument):
    numbers = list(dict.fromkeys(int(n) for n in NUMBER.findall(argument)))[:2] or [_page_number(library, argument)]
    new_id = numbers[0]
    if len(numbers) == 2:
        old_id = numbers[1]
    else:
        versions = [v['id'] for v in library.versions(new_id)]
        if not versions:
            return NO_PAGE
        older = [v for v in versions if v < new_id]
        if not older:
            if versions[0] == new_id:
                return 'Only one version of this address is saved.'
            new_id, older = versions[0], versions[1:]  # the oldest was named: show what came after it
        old_id = older[0]
    new, old = library.load(new_id), library.load(old_id)
    if not new or not old:
        return 'One of the pages does not exist or cannot be read.'
    now, before = ([' '.join(s.split()) for s in soup.stripped_strings] for _, soup in (new, old))
    added, removed = ([line for line in dict.fromkeys(a) if line not in set(b)][:15] for a, b in ((now, before), (before, now)))
    when = _day(library.pages[old_id])
    context.use(new_id, old_id)
    if not added and not removed:
        return f'The text of page {new_id} is the same as that of page {old_id} from {when}.'
    return (f'Compared with page {old_id} from {when}.\nOnly in page {new_id}:\n'
            + (context.show(new_id, '\n'.join(added), 350) if added else 'nothing')
            + f'\nOnly in page {old_id}:\n' + (context.show(old_id, '\n'.join(removed), 350) if removed else 'nothing'))


# Models choose worse from a longer list. Extend one of these before adding another
LOOKUPS = {f.__name__: f for f in (list_sites, list_pages, search_pages, read_page, page_facts, page_technical, site_overview, timeline,
                                   find_value, list_values, related_sites, compare_pages)}
