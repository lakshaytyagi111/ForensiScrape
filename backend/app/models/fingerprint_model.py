import json
from collections import defaultdict

import numpy

from app.db_pool import get_db_connection
from app.utils import identifiers
from app.utils.fingerprint import COMPARED_KINDS, IDENTITY_KINDS, VERSION, band_buckets, bucket, similarities, similarity

LOOKS_SAME = 0.7
MAX_CANDIDATES = 200  # compared in full

# At most this many hosts are read per bucket, so a search costs the same however many pages are
# stored. A form or script on more sites than its limit is a common framework and says nothing.
# A layout or wallet on many sites is a large family of mirrors or clones: read some of them.
HOSTS_PER_BUCKET = {'form': 25, 'asset': 25}
HOSTS_PER_BUCKET_DEFAULT = 200
LOOKUPS_PER_QUERY = 100

PAGES_PER_SITE = 100  # the newest ones describe a site
MAX_SITES = 50  # compared page by page


class FingerprintModel:

    @staticmethod
    def insert(cursor, session_id, page):
        """Part of the transaction that saves the session"""
        capture = page.capture
        cursor.execute(
            """INSERT INTO page_captures (session_id, host, fetched_at, body_sha256, body_bytes, charset, is_exact,
                                          response_headers, extractor_version, dom_signature, text_signature, content_sha256,
                                          plain_signature, identifiers_version, removed_data, saved_sha256)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (session_id, page.host, capture['fetched_at'], capture['body_sha256'], capture['body_bytes'],
             capture['charset'], capture['is_exact'], json.dumps(capture['response_headers']), VERSION,
             page.dom_signature, page.text_signature, capture['content_sha256'], page.plain_signature, identifiers.VERSION,
             capture['removed_data'], capture['saved_sha256']))
        FingerprintModel._index(cursor, session_id, page.host,
                                band_buckets(page.dom_signature, page.text_signature, page.plain_signature))
        FingerprintModel.add_values(cursor, session_id, page.host, page.fingerprints)

    @staticmethod
    def add_values(cursor, session_id, host, values):
        cursor.executemany('INSERT IGNORE INTO page_fingerprints (session_id, kind, value) VALUES (%s, %s, %s)',
                           [(session_id, kind, value) for kind, value in values])
        FingerprintModel._index(cursor, session_id, host, {bucket(k, v) for k, v in values if k in COMPARED_KINDS})

    @staticmethod
    def add_plain_layout(cursor, session_id, host, signature):
        """For a page saved before this signature existed"""
        cursor.execute('UPDATE page_captures SET plain_signature = %s WHERE session_id = %s', (signature, session_id))
        FingerprintModel._index(cursor, session_id, host, band_buckets(plain=signature))

    @staticmethod
    def _index(cursor, session_id, host, buckets):
        host_hash = bucket('host', host)
        # Sorted: workers saving similar pages then lock rows in the same order and cannot deadlock
        cursor.executemany(
            """INSERT INTO similarity_index (bucket, host_hash, session_id) VALUES (%s, %s, %s)
               ON DUPLICATE KEY UPDATE session_id = GREATEST(session_id, VALUES(session_id))""",
            [(b, host_hash, session_id) for b in sorted(buckets)])

    @staticmethod
    def _saved_buckets(cursor, ids):
        """{session id: (host, buckets it was indexed in)}"""
        if not ids:
            return {}
        cursor.execute('SELECT session_id, host, dom_signature, text_signature, plain_signature FROM page_captures WHERE session_id IN %s',
                       (tuple(ids),))
        found = {row['session_id']: (row['host'], set(band_buckets(row['dom_signature'], row['text_signature'], row['plain_signature'])))
                 for row in cursor.fetchall()}
        cursor.execute('SELECT session_id, kind, value FROM page_fingerprints WHERE session_id IN %s AND kind IN %s', (tuple(ids), COMPARED_KINDS))
        for row in cursor.fetchall():
            if row['session_id'] in found:
                found[row['session_id']][1].add(bucket(row['kind'], row['value']))
        return found

    @staticmethod
    def index_again(cursor, ids, only=None):
        """only: these buckets"""
        for start in range(0, len(ids), 100):
            for session_id, (host, buckets) in sorted(FingerprintModel._saved_buckets(cursor, ids[start:start + 100]).items()):
                FingerprintModel._index(cursor, session_id, host, buckets if only is None else buckets & only)

    @staticmethod
    def remove(cursor, session_id):
        """All that is known about how a page looked. The index names one page per site, so another one takes its place"""
        cursor.execute('SELECT 1 FROM page_captures WHERE session_id = %s FOR UPDATE', (session_id,))  # backfill.py may be adding to it
        host, buckets = FingerprintModel._saved_buckets(cursor, [session_id]).get(session_id, (None, set()))
        ordered, removed = sorted(buckets), 0
        for start in range(0, len(ordered), 500):
            removed += cursor.execute('DELETE FROM similarity_index WHERE bucket IN %s AND host_hash = %s AND session_id = %s',
                                      (tuple(ordered[start:start + 500]), bucket('host', host), session_id))
        cursor.execute('DELETE FROM page_fingerprints WHERE session_id = %s', (session_id,))
        cursor.execute('DELETE FROM page_captures WHERE session_id = %s', (session_id,))
        if removed:
            cursor.execute("""SELECT c.session_id FROM page_captures c JOIN visible_sessions s ON s.id = c.session_id
                              WHERE c.host = %s ORDER BY c.session_id DESC LIMIT 20""", (host,))
            FingerprintModel.index_again(cursor, [row['session_id'] for row in cursor.fetchall()], buckets)

    @staticmethod
    def values(session_id, kinds):
        """[{kind, value}] that were found on a page"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("""SELECT f.kind, f.value FROM page_fingerprints f JOIN visible_sessions s ON s.id = f.session_id
                              WHERE f.session_id = %s AND f.kind IN %s ORDER BY f.kind, f.value""", (session_id, tuple(kinds)))
            return list(cursor.fetchall())

    @staticmethod
    def get_capture(session_id):
        """Where, when and exactly what was received. None for sessions older than this feature."""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT c.host, c.fetched_at, c.body_sha256, c.body_bytes, c.charset, c.is_exact, c.response_headers, c.extractor_version,
                          c.removed_data, c.saved_sha256
                   FROM page_captures c JOIN visible_sessions s ON s.id = c.session_id WHERE c.session_id = %s""", (session_id,))
            capture = cursor.fetchone()
        if capture:
            capture['fetched_at'] = capture['fetched_at'].isoformat() + 'Z'
            capture['is_exact'] = bool(capture['is_exact'])
            capture['response_headers'] = json.loads(capture['response_headers'])
        return capture

    @staticmethod
    def find_related(session_id, among=None):
        """
        Other hosts that look like this page or share an operator hint, best first.
        among: compare with these sessions only, for example those of one user.
        """
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT * FROM page_captures WHERE session_id = %s', (session_id,))
            own = cursor.fetchone()
            if not own:
                return []

            cursor.execute('SELECT kind, value FROM page_fingerprints WHERE session_id = %s', (session_id,))
            own_values = [(row['kind'], row['value']) for row in cursor.fetchall() if row['kind'] in COMPARED_KINDS]
            if among is None:
                candidates, common = _find_candidates(cursor, own, own_values)
            else:
                candidates, common = _find_among(cursor, own, own_values, among), set()
            if not candidates:
                return []

            cursor.execute(
                """SELECT c.session_id, c.host, c.fetched_at, c.dom_signature, c.text_signature, c.plain_signature, s.final_url, s.title
                   FROM page_captures c JOIN visible_sessions s ON s.id = c.session_id
                   WHERE c.session_id IN %s""", (tuple(candidates),))
            captures = list(cursor.fetchall())
            cursor.execute(
                'SELECT session_id, kind, value FROM page_fingerprints WHERE session_id IN %s',
                ((session_id, *candidates),))
            values = defaultdict(lambda: defaultdict(set))
            for row in cursor.fetchall():
                values[row['session_id']][row['kind']].add(row['value'])

        telling = set(own_values) - common
        related = [r for r in (_compare(own, values[session_id], c, values[c['session_id']], telling) for c in captures) if r]
        return sorted(related, key=lambda r: (r['same_operator_hints'] != {}, r['similarity']), reverse=True)

    @staticmethod
    def find_same_structure(session_id, without=()):
        """
        Other sites built like the site of this page, whatever their content: all saved page types of
        both are compared. It shows the same software or template, not the same owner.
        """
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                'SELECT host, session_id, dom_signature, plain_signature FROM page_captures WHERE session_id = %s', (session_id,))
            own = cursor.fetchone()
            if not own or not (own['dom_signature'] or own['plain_signature']):
                return []
            mine = _page_types([own, *_load_sites(cursor, [own['host']])[own['host']]])

            lookups = list(dict.fromkeys((b, None, HOSTS_PER_BUCKET_DEFAULT) for page in mine
                                         for b in band_buckets(page['dom_signature'], plain=page['plain_signature'])))
            hits = defaultdict(list)  # host -> one of its pages for each bucket in common
            for rows in _look_up(cursor, own['host'], lookups).values():
                for host_hash, other in rows:
                    hits[host_hash].append(other)
            pages = [max(found) for found in sorted(hits.values(), key=len, reverse=True)[:MAX_SITES + len(without)]]
            if not pages:
                return []
            cursor.execute('SELECT DISTINCT host FROM page_captures WHERE session_id IN %s', (tuple(pages),))
            hosts = [row['host'] for row in cursor.fetchall() if row['host'] not in without][:MAX_SITES]
            if not hosts:
                return []

            found = {}
            for host, theirs in _load_sites(cursor, hosts).items():
                match = _compare_sites(mine, _page_types(theirs))
                if match:
                    found[match['session_id']] = {'host': host, **match}
            if not found:
                return []
            cursor.execute(
                """SELECT c.session_id, c.fetched_at, s.final_url, s.title FROM page_captures c
                   JOIN visible_sessions s ON s.id = c.session_id WHERE c.session_id IN %s""", (tuple(found),))
            sites = [{**found[row['session_id']], **row, 'fetched_at': row['fetched_at'].isoformat() + 'Z'}
                     for row in cursor.fetchall()]
        return sorted(sites, reverse=True, key=lambda s: (
            s['matching_page_types'], max(s['layout_similarity'] or 0, s['plain_layout_similarity'] or 0)))


def _load_sites(cursor, hosts):
    """{host: its newest pages, newest first}"""
    # Each SELECT reads a short range of idx_captures_host
    cursor.execute(
        ' UNION ALL '.join(['(SELECT c.host, c.session_id, c.dom_signature, c.plain_signature FROM page_captures c'
                            ' WHERE c.host = %s AND EXISTS (SELECT 1 FROM visible_sessions s WHERE s.id = c.session_id)'
                            ' ORDER BY c.session_id DESC LIMIT %s)'] * len(hosts)),
        [p for host in hosts for p in (host, PAGES_PER_SITE)])
    sites = defaultdict(list)
    for row in cursor.fetchall():
        sites[row['host']].append(row)
    return {host: sorted(rows, key=lambda r: -r['session_id']) for host, rows in sites.items()}


def _layouts(first, second):
    """Similarity of all pages of one list with all of another: (with class names, without)"""
    return tuple(similarities([p[kind] for p in first], [p[kind] for p in second])
                 for kind in ('dom_signature', 'plain_signature'))


def _page_types(pages):
    """One page for each different layout of a site: on a forum its index, a thread, a profile, ..."""
    pages = [p for p in pages if p['dom_signature'] or p['plain_signature']]
    if not pages:
        return []
    same = numpy.maximum(*_layouts(pages, pages)) >= LOOKS_SAME
    kept = []
    for i in range(len(pages)):
        if not same[i, kept].any():
            kept.append(i)
    return [pages[i] for i in kept]


def _compare_sites(mine, theirs):
    """mine, theirs: page types, mine starting with the page being looked at. None if the sites differ."""
    named, plain = _layouts(mine, theirs)
    best = numpy.maximum(named, plain)
    same = best >= LOOKS_SAME
    here, there = int(same.any(axis=1).sum()), int(same.any(axis=0).sum())
    # The other site may be known by one page only, so half of either side is enough
    if not (same[0].any() or here * 2 >= len(mine) or there * 2 >= len(theirs)) or not here:
        return None
    # Show the page most like the one being looked at, else the best pair
    row = 0 if same[0].any() else int(best.max(axis=1).argmax())
    column = int(best[row].argmax())
    score = lambda matrix: float(matrix[row, column]) if matrix[row, column] >= 0 else None
    return {
        'session_id': theirs[column]['session_id'],
        'page_types': len(mine), 'matching_page_types': here,
        'their_page_types': len(theirs), 'their_matching_page_types': there,
        'layout_similarity': score(named),
        'plain_layout_similarity': score(plain),
        'renamed_classes': bool(named[row, column] < LOOKS_SAME),
    }


def _look_up(cursor, host, lookups):
    """lookups: (bucket, value, limit). Returns {position in lookups: [(host_hash, session_id), ...]}, other hosts only"""
    host = bucket('host', host)
    found = defaultdict(list)
    for start in range(0, len(lookups), LOOKUPS_PER_QUERY):
        part = range(start, min(start + LOOKUPS_PER_QUERY, len(lookups)))
        # Each SELECT reads one short, adjacent range of the primary key
        cursor.execute(
            ' UNION ALL '.join(['(SELECT %s AS n, host_hash, session_id FROM similarity_index'
                                ' WHERE bucket = %s AND host_hash <> %s LIMIT %s)'] * len(part)),
            [p for n in part for p in (n, lookups[n][0], host, lookups[n][2])])
        for row in cursor.fetchall():
            found[row['n']].append((row['host_hash'], row['session_id']))
    return found


def _find_candidates(cursor, own, own_values):
    """Return (session ids worth comparing, one per host; own values that are too common to mean anything)"""
    lookups = [(b, None, HOSTS_PER_BUCKET_DEFAULT) 
               for b in band_buckets(own['dom_signature'], own['text_signature'], own['plain_signature'])]
    lookups += [(bucket(*v), v, HOSTS_PER_BUCKET.get(v[0], HOSTS_PER_BUCKET_DEFAULT)) for v in own_values]
    found = _look_up(cursor, own['host'], lookups)

    common = set()
    scores = defaultdict(lambda: defaultdict(int))  # host -> session -> score
    for n, rows in found.items():
        _, value, limit = lookups[n]
        if value and value[0] in HOSTS_PER_BUCKET and len(rows) >= limit:
            common.add(value)
            continue
        # One shared wallet is worth more than a few shared bands
        weight = 8 if value and value[0] in IDENTITY_KINDS else 1
        for host_hash, session_id in rows:
            scores[host_hash][session_id] += weight
    best = [max(sessions.items(), key=lambda s: (s[1], s[0])) for sessions in scores.values()]
    best.sort(key=lambda s: (s[1], s[0]), reverse=True)
    return [session_id for session_id, _ in best[:MAX_CANDIDATES]], common


def _find_among(cursor, own, own_values, among):
    """The best page of each other host among the given sessions. Compares all of them, so give a limited number."""
    cursor.execute("""SELECT session_id, host, dom_signature, text_signature, plain_signature FROM page_captures
                      WHERE session_id IN %s AND host <> %s""", (tuple(among), own['host']))
    pages = list(cursor.fetchall())
    if not pages:
        return []
    kinds = ('dom_signature', 'text_signature', 'plain_signature')
    scores = numpy.max([similarities([own[k]], [p[k] for p in pages])[0] for k in kinds], axis=0)
    hints = [value for kind, value in own_values if kind in IDENTITY_KINDS]
    sharing = set()
    if hints:
        cursor.execute("""SELECT DISTINCT session_id FROM page_fingerprints
                          WHERE session_id IN %s AND kind IN %s AND value IN %s""", (tuple(among), IDENTITY_KINDS, tuple(hints)))
        sharing = {row['session_id'] for row in cursor.fetchall()}
    best = {}
    for page, score in zip(pages, scores):
        rank = (page['session_id'] in sharing, float(score), page['session_id'])
        if rank[0] or score >= LOOKS_SAME:
            best[page['host']] = max(best.get(page['host'], rank), rank)
    return [rank[2] for rank in sorted(best.values(), reverse=True)[:MAX_CANDIDATES]]


def _compare(own, mine, other, theirs, telling):
    layout = similarity(own['dom_signature'], other['dom_signature'])
    plain = similarity(own['plain_signature'], other['plain_signature'])
    text = similarity(own['text_signature'], other['text_signature'])
    shared = {}
    for kind in COMPARED_KINDS:
        common = sorted(v for v in mine[kind] & theirs[kind] if (kind, v) in telling)
        if common:
            shared[kind] = common
    hints = {kind: shared[kind] for kind in IDENTITY_KINDS if kind in shared}

    relation = classify(max(layout or 0, plain or 0), text, hints, _conflicts(mine, theirs))
    if not relation:
        return None
    return {
        'session_id': other['session_id'],
        'host': other['host'],
        'final_url': other['final_url'],
        'title': other['title'],
        'fetched_at': other['fetched_at'].isoformat() + 'Z',
        'relation': relation,  # a lead to check, never a finding
        'similarity': max(layout or 0, plain or 0, text or 0),
        'layout_similarity': layout,
        'plain_layout_similarity': plain,
        'text_similarity': text,
        'same_operator_hints': hints,
        'different_operator_hints': _conflicts(mine, theirs),
        'shared_forms': len(shared.get('form', [])),
        'shared_assets': shared.get('asset', []),
    }


def _conflicts(mine, theirs):
    """Kinds both pages have with nothing in common: typical for a clone that swaps the wallet"""
    conflicts = []
    if mine['pgp'] and theirs['pgp'] and not mine['pgp'] & theirs['pgp']:
        conflicts.append('pgp')
    chains = {v.split(':')[0] for v in mine['crypto']} & {v.split(':')[0] for v in theirs['crypto']}
    if chains and not mine['crypto'] & theirs['crypto']:
        conflicts.append('crypto')
    return conflicts


def classify(layout, text, hints, conflicts):
    looks_same = (layout or 0) >= LOOKS_SAME
    reads_same = (text or 0) >= LOOKS_SAME
    if (looks_same or reads_same) and conflicts:
        return 'possible_clone'
    if (looks_same or reads_same) and hints:
        return 'likely_mirror'
    if reads_same:
        return 'same_content'
    if looks_same:
        return 'same_template'
    if hints:
        return 'possible_same_operator'
    return None
