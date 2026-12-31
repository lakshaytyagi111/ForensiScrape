"""
Adds what newer versions read from a page to pages saved before, from their stored HTML. Runs by itself
after the start, or by hand:

    python -m app.backfill

Safe to stop and to run again. Nothing is downloaded and nothing saved earlier is changed.
"""
import json
import logging
import re
import time
from collections import deque

import gevent
from bs4 import BeautifulSoup

from app.agents.pages import pages_of, query
from app.db_pool import get_db_connection, transaction
from app.models.fingerprint_model import FingerprintModel
from app.models.site_model import SiteModel
from app.utils.crypto_addresses import find_crypto_addresses
from app.utils.fingerprint import plain_layout
from app.utils.identifiers import VERSION, find_identifiers

log = logging.getLogger(__name__)


def fill_page_links():
    """
    Which pages the answers and case entries of older versions used, so that they disappear with a page. Once, before anything
    else starts. Not found: a page whose content an answer repeats without a source or its number.
    """
    if query('SELECT page_links_filled FROM install_settings WHERE id = 1')[0]['page_links_filled']:
        return
    earlier = {}  # chat: pages of its last answers, which the next answer builds on
    used_by_run = {}
    for row in query('SELECT id FROM agent_runs ORDER BY id'):  # one at a time: each can hold much text
        run = query('SELECT id, agent, chat_id, input, output, steps, status FROM agent_runs WHERE id = %s', (row['id'],))
        if not run:
            continue
        run, used = run[0], set()
        output, data = _json(run['output']), _json(run['input'])
        for part in (output, _json(run['steps'])):
            used |= _pages_named(part)
        if run['agent'] == 'linking' and isinstance(data, dict) and run['output']:  # it measured all pages of both forums
            hosts = [side.get('host') for side in (data.get('a'), data.get('b')) if isinstance(side, dict)]
            used |= {page for host in hosts if isinstance(host, str) for page in pages_of(host, 100)}
        if run['chat_id'] and run['agent'] == 'investigator' and run['status'] == 'answered':
            last = earlier.setdefault(run['chat_id'], deque(maxlen=4))
            used = used.union(*last)
            last.append(used)
        used_by_run[run['id']] = used
        _save_links('run_pages', 'run_id', run['id'], used)
    for row in query('SELECT id FROM case_items ORDER BY id'):
        for item in query('SELECT id, run_id, session_id, content FROM case_items WHERE id = %s', (row['id'],)):
            content = _json(item['content'])
            used = _pages_named(content) | used_by_run.get(item['run_id'], set()) | ({item['session_id']} if item['session_id'] else set())
            pages = content.get('pages') if isinstance(content, dict) else None
            used |= {int(i) for i in pages if NUMBER.fullmatch(i)} if isinstance(pages, dict) else set()
            _save_links('case_item_pages', 'item_id', item['id'], used)
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute('UPDATE install_settings SET page_links_filled = 1 WHERE id = 1')


NUMBER = re.compile(r'\d{1,15}')


def _json(text):
    try:
        return json.loads(text) if text else None
    except ValueError:
        return None


def _pages_named(value, name=None):
    """Numbers of pages in saved JSON: as the source of a quote, in a lookup, or in a sentence (page 12)"""
    if isinstance(value, dict):
        found = (_pages_named(v, k) for k, v in value.items())
    elif isinstance(value, list):
        found = (_pages_named(v, name) for v in value)
    elif isinstance(value, str):
        if name in ('source', 'detail'):
            return {int(n) for n in re.findall(r'(?<![\w.-])#?(\d{1,15})(?=$|[\s,;:)])', value)}
        return {int(n) for n in re.findall(r'\bpages?\s+#?(\d{1,15})\b', value, re.I)}
    else:
        return set()
    return set().union(*found)


def _save_links(table, column, owner, pages):
    with transaction() as conn, conn.cursor() as cursor:
        cursor.executemany(f'INSERT IGNORE INTO {table} ({column}, session_id) VALUES (%s, %s)', [(owner, page) for page in sorted(pages)])


def _read(row):
    html = SiteModel.decompress_html(row['soup_data']) if row['soup_data'] else ''
    soup = BeautifulSoup(html or '', 'html.parser')
    text = soup.get_text(' ')
    values = find_identifiers(soup, html or '', text, json.loads(row['response_headers']), row['final_url'])
    values += [('crypto', f'{chain}:{a}') for chain, found in find_crypto_addresses(text).items() for a in found]
    return plain_layout(soup), values


def backfill(pause=0):
    """Return the number of pages done"""
    done, last = 0, 0
    while True:
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT c.session_id, c.host, c.response_headers, c.plain_signature IS NULL AS no_layout, s.final_url, s.soup_data
                   FROM page_captures c JOIN visible_sessions s ON s.id = c.session_id
                   WHERE (c.identifiers_version < %s OR c.plain_signature IS NULL) AND c.session_id > %s
                   ORDER BY c.session_id LIMIT 1""", (VERSION, last))
            row = cursor.fetchone()
        if not row:
            return done
        last = row['session_id']
        try:
            # A real thread: parsing would otherwise stop the web server
            signature, values = gevent.get_hub().threadpool.apply(_read, (row,))
        except Exception as e:  # one unreadable page must not stop the rest
            log.warning('Page %s cannot be read again: %s', last, type(e).__name__)
            signature, values = b'', []
        with transaction() as conn, conn.cursor() as cursor:
            if not cursor.execute('SELECT 1 FROM page_captures WHERE session_id = %s FOR UPDATE', (last,)):
                continue  # deleted while it was read
            if row['no_layout']:
                FingerprintModel.add_plain_layout(cursor, last, row['host'], signature)
            FingerprintModel.add_values(cursor, last, row['host'], values)
            cursor.execute('UPDATE page_captures SET identifiers_version = %s WHERE session_id = %s', (VERSION, last))
        done += 1
        time.sleep(pause)


if __name__ == '__main__':
    print('Pages updated:', backfill())
