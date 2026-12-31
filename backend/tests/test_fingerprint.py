import hashlib
import re
import time

import pytest

from app.models.fingerprint_model import classify
from app.utils.fingerprint import band_buckets, minhash, pgp_fingerprints, similarities, similarity
from tests.test_analyser import page

BTC, BTC2 = '1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa', '1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2'
RULES = ('Welcome to the market. Always verify our signed message before you log in. Vendors must accept escrow for '
         'every order and answer buyers within two days. Disputes are decided by staff after both sides explain. '
         'Never share your mnemonic with anybody, support will not ask for it. Finalise only when goods arrive. ')
OTHER = ('This forum is about gardening in cold climates. Members share advice on soil, seeds and pruning fruit trees. '
         'Please search older topics before opening a new one and be kind to beginners who ask simple questions here. ')


def market(wallet=BTC, items=5, onion='a' * 56, token='1f2e3d4c5b6a7988', text=RULES):
    listing = ''.join(f'<div class="item card"><h3 class="name">Item {i}</h3><span class="price">${i * 7}</span></div>'
                      for i in range(items))
    return page(f'''<html><head><title>M</title><link rel="stylesheet" href="/static/mk.css"></head><body class="mk">
        <nav class="top"><ul class="menu"><li class="on"><a class="l" href="http://{onion}.onion/">Home</a></li></ul></nav>
        <form class="login" action="/login" method="post"><input name="user"><input type="password" name="pass">
        <input type="hidden" name="csrf_{token}" value="{token}"></form>
        <main class="grid">{listing}</main><footer class="foot"><p class="rules">{text}</p><p class="pay">{wallet}</p>
        <small>{onion}.onion 2026-12-{items}</small></footer></body></html>''')


FORUM = '''<html><body><table id="t"><tr><td><b>Topic</b></td><td><i>By</i></td></tr></table><dl><dt>a</dt><dd><em>b</em></dd></dl>
    <section><article><header><h1>x</h1></header><blockquote><pre><code>y</code></pre></blockquote></article></section><ol><li><u>q</u></li></ol>
    <p>''' + OTHER + '</p></body></html>'


def test_same_site_survives_new_address_tokens_and_listing():
    first, second = market(), market(items=40, onion='b' * 56, token='99aa88bb77cc66dd')
    assert similarity(first.dom_signature, second.dom_signature) > 0.9
    assert similarity(first.text_signature, second.text_signature) > 0.7
    kinds = lambda p, kind: {v for k, v in p.fingerprints if k == kind}
    assert kinds(first, 'form') == kinds(second, 'form') != set()
    assert kinds(first, 'asset') == {'/static/mk.css'}


def test_different_sites_do_not_match():
    first, second = market(), page(FORUM)
    assert similarity(first.dom_signature, second.dom_signature) < 0.3
    assert similarity(first.text_signature, second.text_signature) < 0.3


def test_signatures_are_stable_between_releases():
    # Stored signatures become useless if this changes: raise VERSION and plan a backfill
    signature = minhash([str(i) for i in range(100)], 10)
    assert hashlib.sha256(signature).hexdigest() == 'dfa6ae9292b6aab6388923262bab11da484419763ea2bc053642ca6441146c67'


def test_small_pages_are_not_compared():
    small = page('<p>Loading</p>')
    assert small.dom_signature is None and small.text_signature is None
    assert similarity(None, market().dom_signature) is None


@pytest.mark.parametrize('layout, text, hints, conflicts, relation', [
    (0.9, 0.9, {'pgp': ['X']}, [], 'likely_mirror'),
    (0.9, 0.9, {}, ['crypto'], 'possible_clone'),
    (0.9, 0.9, {'pgp': ['X']}, ['crypto'], 'possible_clone'),  # copied key, swapped wallet
    (0.9, 0.2, {}, [], 'same_template'),
    (0.1, 0.9, {}, [], 'same_content'),
    (0.1, 0.1, {'email': ['a@b.c']}, [], 'possible_same_operator'),
    (None, None, {}, [], None),
])
def test_relations(layout, text, hints, conflicts, relation):
    assert classify(layout, text, hints, conflicts) == relation


@pytest.mark.parametrize('junk', ['', 'AAAA', '!!!!', '\nVersion: x\n\n=abcd\n', 'mQ'])
def test_broken_pgp_blocks_are_ignored(junk):
    assert not list(pgp_fingerprints(f'-----BEGIN PGP PUBLIC KEY BLOCK-----{junk}-----END PGP PUBLIC KEY BLOCK-----'))


def test_capture_describes_the_exact_bytes():
    raw = '<title>Форум</title>'.encode('cp1251')
    result = page(raw, 'text/html; charset=windows-1251')
    assert result.capture['body_sha256'] == hashlib.sha256(raw).hexdigest()
    assert result.capture['is_exact'] and result.html.encode(result.capture['charset']) == raw


def test_large_page_is_fingerprinted_quickly():
    start = time.monotonic()
    market(items=20000)
    assert time.monotonic() - start < 20


def test_related_sites_end_to_end(client, db, tor):
    from app.services.scrape_worker import ScrapeWorker
    from tests.test_jobs import run_next, status, submit
    worker, me = ScrapeWorker(), client()
    tor.pages.update({
        'shop.test': market().html.encode(), 'mirror.test': market(items=9, onion='c' * 56).html.encode(),
        'clone.test': market(wallet=BTC2, items=3).html.encode(), 'forum.test': FORUM.encode(),
        'rebrand.test': FORUM.replace('Topic', BTC).encode(),
    })
    jobs = {}
    for host in ('mirror', 'clone', 'forum', 'rebrand', 'shop'):
        jobs[host] = submit(me, f'http://{host}.test/')
        run_next(worker, db)
        assert status(me, jobs[host])['status'] == 'done', status(me, jobs[host])

    session = status(me, jobs['shop'])['session_id']
    related = me.get(f'/scrap/related/{session}/http://shop.test/').json['data']
    assert {r['host']: r['relation'] for r in related} == {
        'mirror.test': 'likely_mirror', 'clone.test': 'possible_clone', 'rebrand.test': 'possible_same_operator'}
    assert related[0]['host'] == 'mirror.test' and related[0]['same_operator_hints'] == {'crypto': [f'bitcoin:{BTC}']}

    detail = me.get(f'/scrap/my-scraps/{session}/http://shop.test/').json['data']['capture']
    assert detail['body_sha256'] == hashlib.sha256(tor.pages['shop.test']).hexdigest() and detail['is_exact']
    assert ['Set-Cookie', 'id'] in detail['response_headers']
    assert me.get(f'/scrap/related/{session}/http://wrong.test/').status_code == 404


@pytest.fixture
def shop_and(client, db, tor):
    """Save shop.test, then `count` copies of its index entries under other hosts"""
    from app.models.fingerprint_model import FingerprintModel
    from app.services.scrape_worker import ScrapeWorker
    from tests.test_jobs import run_next, status, submit

    def build(count, only=None):
        me = client()
        tor.pages['shop.test'] = market().html.encode()
        job = submit(me)
        run_next(ScrapeWorker(), db)
        session = status(me, job)['session_id']
        columns = """fetched_at, body_sha256, body_bytes, charset, is_exact, response_headers, extractor_version,
                     dom_signature, text_signature"""
        for i in range(1, count + 1):
            db.execute(f"""INSERT INTO scraping_sessions (id, user_id, original_url, final_url, scraped_at)
                           VALUES (%s, 1, 'x', 'x', NOW())""", (session + i,))
            db.execute(f"""INSERT INTO page_captures (session_id, host, {columns})
                           SELECT %s, %s, {columns} FROM page_captures WHERE session_id = %s""", (session + i, f'h{i}', session))
            db.execute("""INSERT INTO page_fingerprints SELECT %s, kind, value FROM page_fingerprints
                          WHERE session_id = %s""", (session + i, session))
            db.execute(f"""INSERT INTO similarity_index SELECT bucket, %s, %s FROM similarity_index
                           WHERE session_id = %s {'AND bucket = %s' if only else ''}""",
                       (i, session + i, session, *([only] if only else [])))
        return FingerprintModel.find_related(session)
    return build


def test_large_clone_family_is_found(shop_and):
    related = shop_and(60)
    assert len(related) == 60 and {r['relation'] for r in related} == {'likely_mirror'}
    assert related[0]['shared_forms'] == 0 and related[0]['shared_assets'] == []  # on too many hosts to mean anything


def test_common_script_alone_finds_nothing(shop_and):
    from app.utils.fingerprint import bucket
    assert shop_and(30, only=bucket('asset', '/static/mk.css')) == []


def test_scraping_again_does_not_grow_the_index(client, db, tor):
    from app.services.scrape_worker import ScrapeWorker
    from tests.test_jobs import count, run_next, submit
    me = client()
    tor.pages['shop.test'] = market().html.encode()
    sizes = []
    for _ in range(2):
        submit(me, force_refresh=True)
        run_next(ScrapeWorker(), db)
        sizes.append(count(db, 'similarity_index'))
    assert count(db, 'page_captures') == 2 and sizes[0] == sizes[1] > 30


def test_buckets_are_stable_between_releases():
    from app.utils.fingerprint import bucket
    assert bucket('crypto', 'bitcoin:x') == 8728710550470211613


def rename_classes(html):
    return re.sub(r'class="([^"]*)"', lambda m: 'class="' + ' '.join(
        'z' + hashlib.md5(c.encode()).hexdigest()[:6] for c in m[1].split()) + '"', html)


def test_layout_without_class_names():
    first, renamed, forum = market(), page(rename_classes(market(items=9).html)), page(FORUM)
    assert similarity(first.dom_signature, renamed.dom_signature) < 0.3
    assert similarity(first.plain_signature, renamed.plain_signature) > 0.9
    assert similarity(first.plain_signature, forum.plain_signature) < 0.3
    assert page('<p>Loading</p>').plain_signature == b''


def test_similarities_agree_with_similarity():
    a, b = [market().dom_signature, None, b''], [page(FORUM).dom_signature, market(items=9).dom_signature]
    result = similarities(a, b)
    assert result.shape == (3, 2) and [result[0, i] for i in (0, 1)] == [similarity(a[0], s) for s in b]
    assert (result[1:] == -1).all()


WORDS = 'winter soil copper engine river paper music travel cotton stone light garden metal ocean bread window'.split()


def forum_pages(host, seed):
    """Index, thread and profile of one forum software, with other text for each seed"""
    def words(n):
        return ' '.join(WORDS[(seed * 7 + i * (seed + 3)) % 16] + 'abcdefghij'[(i * seed) % 10] for i in range(n))

    def whole(body):
        return (f'<html><head><title>{words(2)}</title></head><body class="b"><nav class="bar"><ul class="u"><li class="i">'
                f'<a class="k" href="/thread">T</a></li></ul></nav><main class="m">{body}</main></body></html>')
    row = (f'<tr class="row"><td class="topic"><a class="t"><b>{words(9)}</b></a></td><td class="by"><i>{words(3)}</i>'
           '</td></tr>')
    post = (f'<article class="post"><header><h3 class="who">{words(2)}</h3></header><div class="body"><p>{words(60)}</p>'
            f'<blockquote><p>{words(9)}</p></blockquote></div><footer><ol><li><em>x</em></li></ol></footer></article>')
    facts = (f'<section class="card"><div><h1>{words(2)}</h1><dl class="facts"><dt class="n">{words(2)}</dt><dd class="v">'
             f'<span>{words(4)}</span></dd></dl><figure><figcaption><small>{words(3)}</small></figcaption></figure></div></section>')
    return {f'{host}/': whole(f'<table class="list"><thead><tr><th>a</th></tr></thead><tbody>{row * (5 + seed)}</tbody></table>'),
            f'{host}/thread': whole(post * (2 + seed)), f'{host}/member': whole(facts)}


@pytest.fixture
def save(client, db, tor):
    from app.services.scrape_worker import ScrapeWorker
    from tests.test_jobs import run_next, status, submit
    me = client()

    def save(address, html):
        tor.pages[address] = html.encode()
        job = submit(me, f'http://{address}')
        run_next(ScrapeWorker(), db)
        return status(me, job)['session_id']
    save.related = lambda session, address: me.get(f'/scrap/related/{session}/http://{address}').json
    return save


def test_sites_are_compared_by_all_their_page_types(save):
    for address, html in {**forum_pages('b.test', 1),
                          **{a: rename_classes(h) for a, h in forum_pages('renamed.test', 2).items()},
                          'one.test/member': forum_pages('one.test', 4)['one.test/member'], 'garden.test/': FORUM}.items():
        save(address, html)
    sessions = {address: save(address, html) for address, html in forum_pages('a.test', 3).items()}
    found = save.related(sessions['a.test/'], 'a.test/')
    assert found['data'] == []
    result = {s['host']: (s['matching_page_types'], s['page_types'], s['their_matching_page_types'], s['their_page_types'],
                          s['renamed_classes']) for s in found['structure']}
    # one.test is only known by its profile page, which the index page alone would not match
    assert result == {'b.test': (3, 3, 3, 3, False), 'renamed.test': (3, 3, 3, 3, True), 'one.test': (1, 3, 1, 1, False)}
    assert {s['final_url'] for s in found['structure']} == {'http://b.test/', 'http://renamed.test/', 'http://one.test/member'}


def test_copy_with_renamed_classes_and_other_wallet_is_a_clone(save):
    save('copy.test/', rename_classes(market(wallet=BTC2, text=OTHER).html))
    session = save('shop.test/', market().html)
    found = save.related(session, 'shop.test/')
    assert [(s['host'], s['relation']) for s in found['data']] == [('copy.test', 'possible_clone')] and found['structure'] == []


def test_older_pages_get_the_new_signature(save, db):
    from app.backfill import backfill
    old = save('old.test/', rename_classes(forum_pages('old.test', 1)['old.test/']))
    save('tiny.test/', '<p>x</p>')
    db.execute('SELECT plain_signature AS s FROM page_captures WHERE session_id = %s', (old,))
    before = db.fetchone()['s']
    db.execute('UPDATE page_captures SET plain_signature = NULL')
    db.execute('DELETE FROM similarity_index WHERE bucket IN %s', (tuple(band_buckets(plain=before)),))
    session = save('new.test/', forum_pages('new.test', 2)['new.test/'])
    assert save.related(session, 'new.test/')['structure'] == []
    assert backfill() == 2 and backfill() == 0
    assert [s['host'] for s in save.related(session, 'new.test/')['structure']] == ['old.test']
