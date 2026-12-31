"""Reads saved pages for agents. Read only: nothing here contacts a website or writes to the database."""
import re

import gevent
from bs4 import BeautifulSoup

from app.agents.guard import drop_hidden, in_plain_text
from app.db_pool import get_db_connection
from app.models.site_model import SiteModel
from app.utils.crawl_rules import has_stop_term


def in_thread(action, *args):
    """Parsing is pure CPU work: a real thread keeps the web server responsive meanwhile"""
    return gevent.get_hub().threadpool.apply(action, args)


def query(sql, params=()):
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute(sql, params)
        return list(cursor.fetchall())


HEADLINES = ('h1', 'h2')
HOST = re.compile(r'(?:[a-z0-9-]{1,63}\.){1,5}[a-z]{2,24}(?::\d{1,5})?', re.I)


def hosts_in(text):
    """Site names in a chat message"""
    return list(dict.fromkeys(h.lower() for h in HOST.findall(text)))


def stop_terms():
    return query('SELECT stop_terms FROM crawler_settings WHERE id = 1')[0]['stop_terms']


def load_soup(session_id):
    """(address, page without hidden parts), or None if it is missing, unreadable, or has a stop term in a headline"""
    rows = query('SELECT final_url, title, soup_data FROM scraping_sessions WHERE id = %s AND soup_data IS NOT NULL', (session_id,))
    if not rows:
        return None
    terms = stop_terms()

    def read():
        soup = drop_hidden(BeautifulSoup(SiteModel.decompress_html(rows[0]['soup_data']), 'html.parser'))
        # The text of a headline inside another one is part of that one: reading it again could take minutes
        headlines = [tag.get_text(' ') for tag in soup.find_all(HEADLINES, limit=50) if not tag.find_parent(HEADLINES)]
        return None if has_stop_term(terms, rows[0]['title'], *headlines) else soup
    try:
        soup = in_thread(read)
    except Exception:  # damaged data or absurd nesting
        return None
    return soup and (rows[0]['final_url'], soup)


def text_of(soup):
    """What a visitor reads. Not for use inside in_thread()."""
    return in_thread(lambda: in_plain_text(' '.join(soup.get_text(' ').split())))


def pages_of(host, limit):
    """Ids of the newest saved version of each page of a host"""
    return [row['id'] for row in query(
        """SELECT MAX(c.session_id) AS id FROM page_captures c JOIN scraping_sessions s ON s.id = c.session_id
           WHERE c.host = %s GROUP BY s.final_url ORDER BY id DESC LIMIT %s""", (host, limit))]
