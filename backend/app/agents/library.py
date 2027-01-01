"""
The saved pages of one user, read only. The investigator reaches the database through this class alone.

The ids a user may see are fixed here from the login, before the model says anything. Every query
below is limited to them, so no question, answer or page text can reach the data of somebody else.
"""
import json
import re
from collections import Counter, defaultdict
from functools import cached_property
from urllib.parse import urlsplit

from app.agents.pages import in_thread, load_soup, query, stop_terms, text_of
from app.models.fingerprint_model import FingerprintModel
from app.models.site_model import SiteModel
from app.utils.crawl_rules import has_stop_term
from app.utils.fingerprint import IDENTITY_KINDS

MAX_PAGES = 5000  # newest ones
CONTACTS = (*IDENTITY_KINDS, 'own_onion', 'leak')
# Differ with every visit or say nothing about the server
COMMON_HEADERS = {'date', 'content-length', 'content-type', 'connection', 'set-cookie', 'expires', 'age', 'cf-ray', 'report-to', 'nel',
                  'transfer-encoding', 'keep-alive', 'onion-location', 'server-timing', 'vary', 'location', 'content-encoding'}


class Library:

    def __init__(self, user_id):
        # Of a site whose crawl was approved for this user: what the crawler saved, never what only another user scraped
        rows = query(
            """SELECT id FROM visible_sessions WHERE user_id = %s
               UNION SELECT s.id FROM scrape_jobs j JOIN visible_sessions s ON s.id = j.session_id WHERE j.user_id = %s AND j.status = 'done'
               UNION SELECT s.id FROM site_users u JOIN crawl_pages p ON p.site_id = u.site_id JOIN crawl_captures c ON c.page_id = p.id
                     JOIN visible_sessions s ON s.id = c.session_id WHERE u.user_id = %s
               ORDER BY id DESC LIMIT %s""", (user_id, user_id, user_id, MAX_PAGES))
        self.ids = frozenset(row['id'] for row in rows)
        self._in = tuple(self.ids) or (0,)  # "IN ()" is not valid SQL

    @cached_property
    def pages(self):
        """{id: {id, final_url, host, title, status_code, scraped_at}}, newest first"""
        rows = query('SELECT id, final_url, title, status_code, scraped_at FROM visible_sessions WHERE id IN %s ORDER BY id DESC', (self._in,))
        terms = stop_terms()
        return {r['id']: {**r, 'host': _host(r['final_url'])} for r in rows if not has_stop_term(terms, r['title'])}

    @cached_property
    def hosts(self):
        """{host: ids of its pages, newest first}"""
        result = defaultdict(list)
        for page in self.pages.values():
            result[page['host']].append(page['id'])
        return dict(result)

    def load(self, session_id):
        """(address, page), or None if it is not this user's, is missing, or has a stop term"""
        return load_soup(session_id) if session_id in self.ids else None

    def find_host(self, text):
        """The host meant by a page number, an address or a part of a name, or None if unknown or unclear"""
        text = text.strip().lower()
        number = re.fullmatch(r'(?:page\s*)?(\d{1,15})', text)
        if number:
            page = self.pages.get(int(number[1]))
            return page['host'] if page else None
        name = re.sub(r'^[a-z]+://', '', text).split('/')[0].split(':')[0]
        if name in self.hosts:
            return name
        matches = [h for h in self.hosts if len(name) >= 3 and name in h] or list(self.titled(text))
        return matches[0] if len(matches) == 1 else None

    def titled(self, text):
        """{host: newest page whose title is named in this text}"""
        text, found = ' '.join(text.lower().split()), {}
        for page in self.pages.values():
            title = (page['title'] or '').lower()
            if len(title) >= 5 and re.search(rf'(?<!\w){re.escape(title)}(?!\w)', text):
                found.setdefault(page['host'], page['id'])
        return found

    def addresses(self, words=''):
        """Newest version of each address, newest first, with the number of versions"""
        words, found = words.lower().split(), {}
        for page in self.pages.values():
            if page['final_url'] in found:
                found[page['final_url']]['versions'] += 1
            else:
                found[page['final_url']] = {**page, 'versions': 1}
        return [p for p in found.values() if all(w in f"{p['title'] or ''} {p['final_url']}".lower() for w in words)]

    def versions(self, session_id):
        """All saved versions of the same address, newest first"""
        page = self.pages.get(session_id)
        return [p for p in self.pages.values() if p['final_url'] == page['final_url']] if page else []

    def search(self, words, limit):
        """[(id, address, text around the words, all words found?)], best first"""
        phrase, words = ' '.join(words), list(dict.fromkeys(words))
        ids = [p['id'] for p in self.addresses()]
        ranked = []
        for start in range(0, len(ids), 100):
            rows = query('SELECT id, soup_data FROM visible_sessions WHERE id IN %s AND soup_data IS NOT NULL', (tuple(ids[start:start + 100]),))
            # A quick look at the raw HTML first; only the best are parsed
            ranked += in_thread(_count_words, rows, words, phrase)
        found = []
        for _, session_id in sorted(ranked, reverse=True)[:limit * 3]:
            loaded = self.load(session_id)
            body = text_of(loaded[1]) if loaded else ''
            lower = body.lower()
            present = [w for w in words if w in lower]
            if present and (len(present) * 2 > len(words) or len(present) == len(words)):
                at = lower.find(phrase)
                if at < 0:
                    at = lower.find(max(present, key=len))
                found.append((phrase in lower, len(present), session_id, loaded[0], body[max(0, at - 120):at + 220]))
        found.sort(key=lambda f: f[:3], reverse=True)
        return [(i, url, snippet, count == len(words)) for _, count, i, url, snippet in found[:limit]]

    def find_value(self, value):
        """Pages where an identifier was extracted. Part of it is enough."""
        return query(
            """SELECT kind, value, session_id AS id FROM page_fingerprints
               WHERE session_id IN %s AND kind IN %s AND LOWER(value) LIKE LOWER(%s)
               ORDER BY session_id DESC LIMIT 300""", (self._in, (*CONTACTS, 'onion', 'software'), like(value)))

    def values(self, kinds):
        """The identifiers of some kinds found on the most sites: [{kind, value, sites: {host: [page ids]}}]"""
        result = defaultdict(lambda: defaultdict(list))
        for row in query("""SELECT kind, value, session_id AS id FROM page_fingerprints WHERE session_id IN %s AND kind IN %s
                            ORDER BY session_id DESC LIMIT 20000""", (self._in, tuple(kinds))):
            if row['id'] in self.pages:
                result[row['kind'], row['value']][self.pages[row['id']]['host']].append(row['id'])
        return sorted(({'kind': k, 'value': v, 'sites': dict(sites)} for (k, v), sites in result.items()), key=lambda r: -len(r['sites']))

    def values_on(self, ids, kinds=CONTACTS):
        """Identifiers on some pages: [{kind, value, id}]"""
        ids = tuple(self.ids.intersection(ids)) or (0,)
        return query('SELECT kind, value, session_id AS id FROM page_fingerprints WHERE session_id IN %s AND kind IN %s ORDER BY kind, session_id DESC',
                     (ids, tuple(kinds)))

    def crawled(self, ids):
        """How many of these pages the crawler saved"""
        ids = tuple(self.ids.intersection(ids)) or (0,)
        return query('SELECT COUNT(DISTINCT session_id) AS n FROM crawl_captures WHERE session_id IN %s', (ids,))[0]['n']

    def capture(self, session_id):
        """How the page was received, or None"""
        if session_id not in self.ids:
            return None
        rows = query("""SELECT host, fetched_at, body_sha256, body_bytes, is_exact, content_sha256, response_headers
                        FROM page_captures WHERE session_id = %s""", (session_id,))
        return {**rows[0], 'response_headers': json.loads(rows[0]['response_headers'])} if rows else None

    def redirects(self, session_id):
        if session_id not in self.ids:
            return []
        return [r['redirect_url'] for r in query(
            'SELECT redirect_url FROM scraped_redirects WHERE session_id = %s ORDER BY redirect_order LIMIT 10', (session_id,))]

    def links_from(self, ids):
        """Links to other sites on some pages: [{url, url_text, id}], onion sites first"""
        ids = tuple(self.ids.intersection(ids)) or (0,)
        return query("""SELECT url, url_text, session_id AS id FROM scraped_urls WHERE session_id IN %s AND url_type = 'external'
                        ORDER BY url LIKE '%%.onion%%' DESC, id LIMIT 2000""", (ids,))

    def links_to(self, host):
        """{other host of this user: id of a page that links to host}"""
        rows = query("SELECT session_id AS id, url FROM scraped_urls WHERE session_id IN %s AND url_type = 'external' AND url LIKE %s LIMIT 2000",
                     (self._in, like(host)))
        return {self.pages[r['id']]['host']: r['id'] for r in rows
                if r['id'] in self.pages and _host(r['url']) == host and self.pages[r['id']]['host'] != host}

    def related(self, session_id):
        """
        Other sites of this user that look like the page, share contact details, or are named as its own
        onion address. None if the page is not theirs. `named_on`: the pages with that onion address.
        """
        if session_id not in self.pages:
            return None
        found = FingerprintModel.find_related(session_id, among=self._in)
        host = self.pages[session_id]['host']
        named = defaultdict(set)
        for r in self.values_on(self.hosts[host], ['own_onion']):
            named[r['value']].add(r['id'])
        for r in self.find_value(host):
            if r['kind'] == 'own_onion' and r['value'] == host and r['id'] in self.pages:
                named[self.pages[r['id']]['host']].add(r['id'])
        return [{'session_id': self.hosts[h][0], 'host': h, 'named_on': named[h]}
                for h in sorted(named.keys() & self.hosts.keys() - {host})], found

    def rare_headers(self, session_id):
        """[(header, value, other hosts)] for response headers that only few of the user's sites send. Needs 10 sites."""
        host = self.pages[session_id]['host'] if session_id in self.pages else None
        newest = {h: ids[0] for h, ids in list(self.hosts.items())[:500]}
        if not host or len(newest) < 10:
            return []
        sent = defaultdict(set)
        for row in query("""SELECT c.session_id AS id, c.response_headers FROM page_captures c WHERE c.session_id IN %s""",
                         ((session_id, *newest.values()),)):
            for name, value in json.loads(row['response_headers']):
                if name.lower() not in COMMON_HEADERS:
                    sent[name.lower(), value[:150]].add(self.pages[row['id']]['host'])
        few = max(2, len(newest) // 20)
        return [(name, value, sorted(hosts - {host})) for (name, value), hosts in sent.items() if host in hosts and 2 <= len(hosts) <= few + 1]

    def titles(self, host):
        """[(title, number of pages, newest page with it)], that of the front page first"""
        ids = self.hosts.get(host, ())
        front = next((self.pages[i]['title'] for i in ids if urlsplit(self.pages[i]['final_url']).path in ('', '/')), None)
        counts = Counter(self.pages[i]['title'] or 'no title' for i in ids)
        newest = {self.pages[i]['title'] or 'no title': i for i in reversed(ids)}
        return sorted(((t, n, newest[t]) for t, n in counts.items()), key=lambda t: (t[0] != front, -t[1]))

    def describe(self, ids):
        """{id: address and title}, to link quotes to their page"""
        return {i: {'url': self.pages[i]['final_url'], 'title': self.pages[i]['title']} for i in ids if i in self.pages}


def _host(url):
    try:
        return (urlsplit(url).hostname or '').lower()
    except ValueError:
        return ''


def like(value):
    return '%' + value.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'


def _count_words(rows, words, phrase):
    """[((phrase found?, number of words found), id)] for pages with more than half of the words"""
    result = []
    for row in rows:
        try:
            html = re.sub(r'\s+', ' ', SiteModel.decompress_html(row['soup_data']).lower())
        except (OSError, ValueError, EOFError):
            continue
        count = sum(w in html for w in words)
        if count * 2 > len(words):
            result.append(((phrase in html, count), row['id']))
    return result
