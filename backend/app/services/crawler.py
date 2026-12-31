import logging
import random
import threading
import time

import gevent
import pymysql

from app.config import Config
from app.errors import DatabaseUnavailable, PageRemoved, ScrapeFailed, ScrapeRefused, TorUnavailable
from app.models.crawl_model import PAGE_REMOVED, CrawlModel
from app.models.job_model import ClaimLost
from app.models.removal_model import RemovalModel
from app.services.scrape_worker import SAVE_ATTEMPTS, analyse, scrape_worker
from app.utils.crawl_rules import Robots, has_stop_term, host_of, onion_site, page_to_crawl
from app.utils.embedded import remove_embedded
from app.utils.file_types import FileRefused, wide_charset
from app.utils.tor_manager import TorConnectionManager

log = logging.getLogger(__name__)

IDLE_SECONDS = 3
MAX_LINKS = 2000  # looked at per page
MAX_SITES = 200   # new sites recorded per page
MAX_BACKOFF = 24 * 3600


class OutOfScope(ScrapeFailed):
    """A redirect led to another site, or to a page we may not open"""

    def __init__(self, url):
        super().__init__(f'Redirects to {url[:200]}, which was not opened')
        self.url = url


def sort_links(site, robots, found):
    """(URLs to open on this site, [(host, start URL, link text, reason to block or None)] of other sites)"""
    links, sites = [], {}
    for link in found[:MAX_LINKS]:
        url = page_to_crawl(link['url'])
        if url and host_of(url) == site['host']:
            if robots.allows(url):
                links.append(url)
            continue
        other = onion_site(link['url'])
        if other and other[0] != site['host'] and len(sites) < MAX_SITES:
            block = 'A stop term was found in a link to it' if has_stop_term(site['stop_terms'], link['text']) else None
            if other[0] not in sites or block:
                sites[other[0]] = (*other, link['text'], block)
    return links, list(sites.values())


def in_thread(action, *args):
    """For work on what a site sent, which can take long: the web server stays responsive meanwhile"""
    return gevent.get_hub().threadpool.apply(action, args)


class Crawler:
    """
    Visits approved sites, one request at a time per site. Reads pages only: it never sends
    forms, logs in, solves captchas, or downloads images and files.
    """

    def __init__(self):
        self._tor = None
        self._started = False

    @property
    def tor(self):
        # Its own circuits and cookies, so crawling cannot be linked to scrapes by users
        if self._tor is None:
            self._tor = TorConnectionManager()
        return self._tor

    def start(self):
        if self._started:
            return
        self._started = True
        for number in range(Config.CRAWLER_WORKERS):
            threading.Thread(target=self._work, name=f'crawler-{number}', daemon=True).start()

    def _work(self):
        scrape_worker.migrated.wait()
        while True:
            try:
                if not self.step():
                    time.sleep(IDLE_SECONDS)
            except Exception as e:
                # The claim expires by itself, and the site is left alone until then
                log.error('Crawler error, continuing: %r', e)
                time.sleep(IDLE_SECONDS + random.random())

    def step(self):
        """At most one request. Returns False if there is nothing to do now."""
        site = CrawlModel.claim()
        if not site:
            return False
        row = None
        try:
            if site['respect_robots'] and site['robots_due']:
                self._fetch_robots(site)
            else:
                row, robots = self._choose_page(site)
                if row:
                    self._fetch_page(site, row, robots)
                else:
                    CrawlModel.release(site, 0)
        except TorUnavailable:
            self._quietly(CrawlModel.release, site, 30)  # not the site's fault
        except ClaimLost:
            log.info('%s was paused or blocked during a request; the result was dropped', site['host'])
            CrawlModel.drop_claim(site)
        except (DatabaseUnavailable, pymysql.err.OperationalError, pymysql.err.InterfaceError):
            raise  # cannot record anything now; the claim expires
        except Exception:
            # Our mistake, but the same page would cause it again: back off and give up as for a broken site
            log.exception('Crawling %s failed unexpectedly', site['host'])
            self._quietly(self._site_trouble, site, row, ScrapeFailed('Something went wrong with this page', retry=True))
        return True

    @staticmethod
    def _quietly(action, *args):
        try:
            action(*args)
        except ClaimLost:
            CrawlModel.drop_claim(args[0])

    # ---- one request ----

    def _fetch_robots(self, site):
        scheme = site['start_url'].split('://')[0]
        started = time.monotonic()
        try:
            response = self.tor.fetch_data(f"{scheme}://{site['host']}/robots.txt", self._same_site(site))
            text = response.content.decode(wide_charset(response.content) or 'utf-8', 'replace')[:500_000].lstrip('\ufeff')
            if text.lstrip().startswith('<'):
                text = ''  # an error page
            text = in_thread(remove_embedded, text)[0]  # it is saved, and could carry a file too
        except TorUnavailable:
            raise
        except ScrapeFailed as e:
            if e.retry or isinstance(e, FileRefused):  # unknown rules: do not crawl
                return self._site_trouble(site, None, e)
            text = ''  # no robots.txt, so no rules
        took = time.monotonic() - started
        robots = in_thread(Robots, text)
        if robots.too_complex:
            return self._site_trouble(site, None, ScrapeFailed('It has too many rules to check', retry=True))
        CrawlModel.save_robots(site, text, self._delay(site, robots, took))

    @staticmethod
    def _choose_page(site):
        """(next page or None, the site's rules)"""
        robots = in_thread(Robots, site['robots_txt'] if site['respect_robots'] else '')
        while True:
            row = CrawlModel.next_page(site)
            if not row:
                return None, robots
            known = CrawlModel.known_before(site, row) if row['depth'] else None
            if known:
                CrawlModel.skip_page(row, f'Another address or language of {known}'[:255])
            elif not robots.allows(row['url']):
                CrawlModel.skip_page(row, 'Not allowed by robots.txt')
            elif Crawler._is_removed(row['url']):
                CrawlModel.skip_page(row, PAGE_REMOVED)
            else:
                return row, robots

    @staticmethod
    def _is_removed(url):
        try:
            RemovalModel.refuse_address(url)
        except PageRemoved:
            return True

    def _fetch_page(self, site, row, robots):
        started = time.monotonic()
        try:
            response = self.tor.fetch_data(row['url'], self._same_site(site, robots))
            took = time.monotonic() - started
            page = analyse(response)
        except TorUnavailable:
            raise
        except OutOfScope as e:
            other = onion_site(e.url)
            sites = [(*other, None, None)] if other and other[0] != site['host'] else []
            return CrawlModel.page_redirected(site, row, str(e), self._delay(site, robots), sites)
        except ScrapeFailed as e:
            return self._site_trouble(site, row, e, robots)

        # Headlines only: the rules page of a normal site also names what it forbids
        term = has_stop_term(site['stop_terms'], page.title, page.meta_description, *page.headings)
        if term:
            return CrawlModel.block(site, 'A stop term was found. The page was not saved')

        links, sites = in_thread(sort_links, site, robots, page.urls)
        delay = self._delay(site, robots, took)
        try:
            self._save(site, row, page, delay, links, sites)
        except PageRemoved:
            CrawlModel.page_removed(site, row, delay)
        except ScrapeRefused as e:  # its site was blocked during the request
            self._site_trouble(site, row, e, robots)

    @staticmethod
    def _save(*args):
        for attempt in range(1, SAVE_ATTEMPTS + 1):
            try:
                return CrawlModel.save_page(*args)
            except (DatabaseUnavailable, pymysql.err.OperationalError, pymysql.err.InterfaceError) as e:
                if attempt == SAVE_ATTEMPTS:
                    raise
                log.warning('Saving a crawled page failed (%s), trying again', e)
                time.sleep(2 ** attempt)

    @staticmethod
    def _same_site(site, robots=None):
        def check(url):
            if host_of(url) != site['host'] or (robots and not robots.allows(url)):
                raise OutOfScope(url)
        return check

    @staticmethod
    def _delay(site, robots=None, took=0):
        """Seconds until the next request. A slow answer may mean a busy server, so wait longer then."""
        wait = max(site['delay_seconds'], robots.delay if robots else 0, 3 * took)
        return wait * random.uniform(1, 1.5)

    def _site_trouble(self, site, row, error, robots=None):
        code = error.status_code
        # 404 and similar concern one page. The rest means the site is down, busy, or refuses us
        site_failed = error.retry or code in (401, 403)
        delay = self._delay(site, robots)
        if site_failed:
            delay = max(delay, min(60 * 2 ** site['failures'], MAX_BACKOFF), min(error.retry_after or 0, MAX_BACKOFF))
        if code in (429, 503):
            CrawlModel.slow_down(site)
        if error.retry and code is None:
            self.tor.new_circuit()  # a bad circuit is a common cause
        if row:
            CrawlModel.page_failed(site, row, str(error), delay, error.retry, site_failed)
        else:
            CrawlModel.robots_failed(site, f'robots.txt: {error}', delay)


crawler = Crawler()
