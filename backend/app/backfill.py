"""
Adds what newer versions read from a page to pages saved before, from their stored HTML. Runs by itself
after the start, or by hand:

    python -m app.backfill

Safe to stop and to run again. Nothing is downloaded and nothing saved earlier is changed.
"""
import json
import logging
import time

import gevent
from bs4 import BeautifulSoup

from app.db_pool import get_db_connection, transaction
from app.models.fingerprint_model import FingerprintModel
from app.models.site_model import SiteModel
from app.utils.crypto_addresses import find_crypto_addresses
from app.utils.fingerprint import plain_layout
from app.utils.identifiers import VERSION, find_identifiers

log = logging.getLogger(__name__)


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
                   FROM page_captures c JOIN scraping_sessions s ON s.id = c.session_id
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
            if row['no_layout']:
                FingerprintModel.add_plain_layout(cursor, last, row['host'], signature)
            FingerprintModel.add_values(cursor, last, row['host'], values)
            cursor.execute('UPDATE page_captures SET identifiers_version = %s WHERE session_id = %s', (VERSION, last))
        done += 1
        time.sleep(pause)


if __name__ == '__main__':
    print('Pages updated:', backfill())
