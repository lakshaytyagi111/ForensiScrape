"""
Deletes the content of pages permanently. delete_next() touches only pages in the state `deleting`, and only
RemovalModel.delete(), a decision of an administrator, sets that state. services/retention.py uses remove_content() too.

One transaction per page: a stop in the middle undoes it, and the next round does it again. The page is hidden before,
during and after it. The row in removed_pages stays, with the number and the hashes that keep the page from coming back.
"""
import json
import logging
import time
from datetime import date
from urllib.parse import urlsplit

from app.db_pool import get_db_connection, retry_deadlocks, transaction
from app.errors import DatabaseUnavailable
from app.models.crawl_model import PAGE_REMOVED
from app.models.fingerprint_model import FingerprintModel
from app.models.log_model import LogModel
from app.models.removal_model import PAGE, REMOVED, forget_titles, held_pages
from app.utils.crawl_rules import onion_site
from app.utils.url_utils import url_hash

log = logging.getLogger(__name__)

# Rows that hold content of a page, besides page_captures, page_fingerprints and similarity_index (FingerprintModel.remove).
# The lists are named although they would cascade: a database from before 000_base.sql may not do that
CONTENT = ('scraped_emails', 'scraped_crypto_addresses', 'scraped_images', 'scraped_urls', 'scraped_redirects', 'crawl_captures', 'alerts')

PAGE_EXPIRED = 'This page was deleted because of its age'

_failed = set()  # tried last, so that a page that always takes too long keeps no other one waiting


def delete_next(seconds=5):
    """Delete waiting pages for a few seconds, so that the other maintenance is not held up. Returns their number"""
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute("SELECT session_id FROM removed_pages WHERE state = 'deleting' ORDER BY session_id LIMIT 1000")
        ids = sorted((row['session_id'] for row in cursor.fetchall()), key=lambda i: (i in _failed, i))
    deleted, end = 0, time.monotonic() + seconds
    for session_id in ids:
        try:
            deleted += _delete_page(session_id)
            _failed.discard(session_id)
        except DatabaseUnavailable:
            raise  # the next round tries again
        except Exception as e:  # the next round tries again. Without its message, which could quote the page
            _failed.add(session_id)
            log.error('Page %s could not be deleted and stays hidden: %s', session_id, type(e).__name__)
        if time.monotonic() > end:
            break
    return deleted


@retry_deadlocks
def _delete_page(session_id):
    with get_db_connection() as conn, conn.cursor() as cursor:
        if not held_pages(cursor, [session_id]):
            _clean_directory(cursor, session_id)
    with transaction() as conn, conn.cursor() as cursor:
        cursor.execute("SELECT url_hash FROM removed_pages WHERE session_id = %s AND state = 'deleting' FOR UPDATE", (session_id,))
        row = cursor.fetchone()
        if not row:
            return False  # another process was faster
        # The lock makes a hold that is being set wait, or this wait for it. So one of them wins completely
        if held_pages(cursor, [session_id], lock=True):
            cursor.execute("UPDATE removed_pages SET state = 'hidden' WHERE session_id = %s", (session_id,))
            LogModel.add(cursor, None, 'pages', f'Did not delete page {session_id}: a case on hold uses it. It stays hidden', 'server')
            return False
        remove_content(cursor, session_id, judged=row['url_hash'] is not None)
        cursor.execute("UPDATE removed_pages SET state = 'deleted', host = NULL WHERE session_id = %s", (session_id,))
        LogModel.add(cursor, None, 'pages', f'Deleted page {session_id} permanently', 'server')
    return True


def remove_content(cursor, session_id, judged=False, expired=False):
    """
    Everything that was saved of a page, in every table. judged: its address may not be opened again, so forget requests for it.
    expired: it was only too old (services/retention.py). Then the crawler still knows its address, and it can be saved again.
    """
    addresses = set() if expired else _addresses(cursor, session_id)
    FingerprintModel.remove(cursor, session_id)
    _empty_requests(cursor, session_id, addresses, judged)  # first: confirming a request locks it before crawl_pages and scrape_jobs
    _empty_crawl_pages(cursor, session_id, addresses, judged, expired)
    _empty_jobs(cursor, session_id, addresses, judged, PAGE_EXPIRED if expired else PAGE_REMOVED)
    _empty_runs(cursor, session_id)
    _empty_case_items(cursor, session_id)
    for table in CONTENT:
        cursor.execute(f'DELETE FROM {table} WHERE session_id = %s', (session_id,))
    cursor.execute('DELETE FROM scraping_sessions WHERE id = %s', (session_id,))


def _addresses(cursor, session_id):
    """The address that was asked for and the one that answered. Empty if another saved version still needs them"""
    cursor.execute(PAGE.replace('s.title', 's.original_url') + ' WHERE s.id = %s', (session_id,))
    page = cursor.fetchone()
    if not page:
        return set()
    if page['host']:
        cursor.execute("""SELECT s.final_url FROM page_captures c JOIN scraping_sessions s ON s.id = c.session_id
                          WHERE c.host = %s AND s.final_url = %s AND s.id <> %s""", (page['host'], page['final_url'], session_id))
        if any(row['final_url'] == page['final_url'] for row in cursor.fetchall()):  # the database does not tell /a from /A
            return set()
    return {page['final_url'], page['original_url']}


def _empty_requests(cursor, session_id, addresses, judged):
    """
    Requests from chats: for this page, or with an address that an answer took from it. Open ones end, unless a person may
    still open that address.
    """
    cursor.execute(
        """SELECT r.id FROM chat_requests r JOIN scrape_jobs j ON j.id = r.job_id WHERE j.session_id = %s
           UNION SELECT r.id FROM run_pages p JOIN chat_requests r ON r.run_id = p.run_id WHERE p.session_id = %s AND r.status <> 'approved'""",
        (session_id, session_id))
    ids = {row['id'] for row in cursor.fetchall()}
    if addresses:
        cursor.execute(
            """SELECT r.id FROM chat_requests r LEFT JOIN scrape_jobs j ON j.id = r.job_id WHERE r.url_hash IN %s
               AND (%s OR NOT (r.status IN ('draft', 'waiting') OR COALESCE(j.status IN ('queued', 'running'), 0)))""",
            (tuple(map(url_hash, addresses)), judged))
        ids |= {row['id'] for row in cursor.fetchall()}
    if ids:
        cursor.execute("""UPDATE chat_requests SET url = '', note = NULL, status = IF(status IN ('draft', 'waiting'), 'cancelled', status)
                          WHERE id IN %s""", (tuple(sorted(ids)),))


def _empty_crawl_pages(cursor, session_id, addresses, judged, expired):
    """The hash of the address stays, so that a link does not queue it again. expired: the address too"""
    cursor.execute("""SELECT id, last_session_id FROM crawl_pages WHERE last_session_id = %s
                      UNION SELECT p.id, p.last_session_id FROM crawl_captures c JOIN crawl_pages p ON p.id = c.page_id
                      WHERE c.session_id = %s""", (session_id, session_id))
    empty = []
    for row in cursor.fetchall():
        cursor.execute('SELECT MAX(session_id) AS id FROM crawl_captures WHERE page_id = %s AND session_id <> %s', (row['id'], session_id))
        other = cursor.fetchone()['id']
        if not other:
            empty.append(row['id'])
        elif row['last_session_id'] == session_id:
            cursor.execute('UPDATE crawl_pages SET last_session_id = %s, last_sha256 = NULL WHERE id = %s', (other, row['id']))
    if addresses:
        # Known without a saved version of the crawler: scraped by a user, failed, or still waiting
        cursor.execute("SELECT id FROM crawl_pages WHERE url_hash IN %s AND last_session_id IS NULL AND (%s OR status <> 'queued')",
                       (tuple(map(url_hash, addresses)), judged))
        empty += [row['id'] for row in cursor.fetchall()]
    if expired and empty:
        # Without the hash of the content the next visit saves the page, also if it has not changed
        cursor.execute('UPDATE crawl_pages SET last_session_id = NULL, last_sha256 = NULL WHERE id IN %s', (tuple(empty),))
    else:
        empty_pages(cursor, empty)


def empty_pages(cursor, ids):
    if ids:
        cursor.execute("""UPDATE crawl_pages SET url = '', status = 'skipped', last_error = %s, last_session_id = NULL, last_sha256 = NULL,
                              next_fetch_at = NULL WHERE id IN %s""", (PAGE_REMOVED, tuple(sorted(set(ids)))))


def _empty_jobs(cursor, session_id, addresses, judged, message):
    """
    session_id stays: it has no content, tells the user what happened, and lets JobModel.create() refuse an address that led to
    the page by a redirect.
    """
    changes = "url = '', message = %s, failure_seen = 1"
    cursor.execute(f'UPDATE scrape_jobs SET {changes} WHERE session_id = %s', (message, session_id))
    if addresses:
        # Failed and cancelled attempts, by anybody. If the page may not come back, waiting ones end too: their worker gets ClaimLost
        cursor.execute(f"""UPDATE scrape_jobs SET {changes}, status = IF(status = 'cancelled', status, 'failed'), claim_token = NULL, lease_until = NULL
                           WHERE url_hash IN %s AND session_id IS NULL AND (%s OR status IN ('failed', 'cancelled'))""",
                       (message, tuple(map(url_hash, addresses)), judged))


def _empty_runs(cursor, session_id):
    cursor.execute('SELECT run_id FROM run_pages WHERE session_id = %s LOCK IN SHARE MODE', (session_id,))
    empty_runs(cursor, [row['run_id'] for row in cursor.fetchall()])


def empty_runs(cursor, ids):
    """What an agent wrote. The question stays: a person wrote it. A waiting task may still be done, without the page"""
    if ids:
        cursor.execute("""UPDATE agent_runs SET output = NULL, steps = NULL, error = %s, decision_note = NULL, claim_token = NULL, lease_until = NULL,
                              status = IF(status = 'queued', 'queued', 'cancelled'), finished_at = COALESCE(finished_at, NOW())
                          WHERE id IN %s""", (REMOVED, tuple(sorted(ids))))


def _empty_case_items(cursor, session_id):
    text = f'This entry used a page that was deleted permanently on {date.today().isoformat()}'
    cursor.execute("""UPDATE case_items i JOIN case_item_pages p ON p.item_id = i.id
                      SET i.kind = 'removed', i.content = %s, i.run_id = NULL, i.session_id = NULL WHERE p.session_id = %s""",
                   (json.dumps({'text': text}), session_id))


def _clean_directory(cursor, session_id):
    """
    What the crawler's directory took over from the page. Before the transaction, because saving a page locks these tables in
    another order. It can be repeated, and needs the page, so it must not come after it.
    """
    cursor.execute(PAGE + ' WHERE s.id = %s', (session_id,))
    page = cursor.fetchone()
    if not page:
        return
    forget_titles([page])
    _clean_link_texts(cursor, session_id)
    addresses = _addresses(cursor, session_id)
    if not addresses:
        return
    cursor.execute('SELECT p.url FROM crawl_captures c JOIN crawl_pages p ON p.id = c.page_id WHERE c.session_id = %s', (session_id,))
    addresses |= {row['url'] for row in cursor.fetchall()} - {''}

    # Exactly as crawler.py writes them. Read first and changed by id, because the messages have no key
    same = {f'Another address or language of {url}'[:255] for url in addresses}
    others = {text[:255] for url in addresses for text in (f'Same page as {url}', f'Redirects to {url[:200]}, which was not opened')}
    for table in ('crawl_pages', 'crawl_sites'):
        cursor.execute(f'SELECT id, last_error FROM {table} WHERE last_error IN %s', (tuple(same | others),))
        rows = cursor.fetchall()
        empty_pages(cursor, [row['id'] for row in rows if row['last_error'] in same])
        for row in rows:
            if row['last_error'] in others:
                cursor.execute(f'UPDATE {table} SET last_error = NULL WHERE id = %s', (row['id'],))

    hashes, host = set(map(url_hash, addresses)), page['host'] or urlsplit(page['final_url']).hostname or ''
    cursor.execute('SELECT id, start_url FROM crawl_sites WHERE host = %s OR host LIKE %s', (host, host.replace('_', '\\_') + ':%'))
    for site in cursor.fetchall():
        if url_hash(site['start_url']) in hashes:  # the site stays known, by its front page
            parts = urlsplit(site['start_url'])
            cursor.execute('UPDATE crawl_sites SET start_url = %s WHERE id = %s', (f'{parts.scheme}://{parts.netloc}/', site['id']))


def _clean_link_texts(cursor, session_id):
    """Other sites are known by the text of the first link to them. It is text of this page if this page has the same one"""
    cursor.execute("SELECT url, url_text FROM scraped_urls WHERE session_id = %s AND url_type = 'external' AND url_text <> ''", (session_id,))
    texts = {}
    for link in cursor.fetchall():
        site = onion_site(link['url'])
        if site:
            texts.setdefault(site[0], set()).add(link['url_text'][:255].strip())
    if not texts:
        return
    cursor.execute('SELECT id, host, link_text FROM crawl_sites WHERE host IN %s AND link_text IS NOT NULL', (tuple(texts),))
    sites = [site for site in cursor.fetchall() if site['link_text'].strip() in texts[site['host']]]
    if not sites:
        return
    # The triage agent may have quoted it. First, because after a stop the text is what leads here again
    cursor.execute("SELECT id, output FROM agent_runs WHERE agent = 'triage' AND subject IN %s AND output IS NOT NULL",
                   (tuple(site['host'] for site in sites),))
    empty_runs(cursor, [run['id'] for run in cursor.fetchall()
                        if any(e.get('source') == 'link' for e in json.loads(run['output']).get('evidence', ()))])
    cursor.execute('UPDATE crawl_sites SET link_text = NULL WHERE id IN %s', (tuple(site['id'] for site in sites),))
