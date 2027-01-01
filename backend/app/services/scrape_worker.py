import logging
import random
import threading
import time

import gevent
import pymysql

import app.extensions as extensions
from app.agents.pages import stop_terms
from app.backfill import backfill, fill_page_links
from app.config import Config
from app.errors import DatabaseUnavailable, ScrapeFailed, TorUnavailable
from app.migrate import migrate
from app.models.account_model import AccountModel
from app.models.deletion_model import delete_next
from app.models.job_model import ClaimLost, JobModel
from app.models.removal_model import RemovalModel
from app.models.request_model import RequestModel
from app.models.settings_model import SettingsModel
from app.models.watch_model import WatchModel
from app.services.retention import delete_logs, page_retention
from app.utils.analyser_model import Analyser
from app.utils.crawl_rules import has_stop_term

log = logging.getLogger(__name__)

POLL_SECONDS = 2
MAINTENANCE_SECONDS = 10
SWEEP_SECONDS = 600
PARSE_DEADLINE = 60
SAVE_ATTEMPTS = 5


def analyse(response):
    # Parsing is pure CPU work: a real thread keeps the web server responsive meanwhile
    with gevent.Timeout(PARSE_DEADLINE, ScrapeFailed('The page took too long to analyse')):
        return gevent.get_hub().threadpool.apply(lambda: Analyser(response).run())


def job_room(job_id):
    return f'job:{job_id}'


class ScrapeWorker:
    """
    Runs queued scrapes in the background.

    The database row is the truth; Socket.IO messages only make the page update sooner.
    If this process dies, its leases expire and any worker picks the jobs up again.
    """

    def __init__(self):
        self._wake = threading.Event()
        self._active = set()  # claim tokens this process is working on
        self.migrated = threading.Event()
        self.problem = None  # why the database could not be updated
        self._started = False

    def start(self):
        if self._started:
            return
        self._started = True
        threading.Thread(target=self._maintain, name='scrape-maintenance', daemon=True).start()
        threading.Thread(target=self._backfill, name='backfill', daemon=True).start()
        for number in range(Config.SCRAPE_WORKERS):
            threading.Thread(target=self._work, name=f'scrape-worker-{number}', daemon=True).start()

    def _backfill(self):
        self.migrated.wait()
        try:
            done = backfill(pause=0.2)  # leaves time for everything else
            if done:
                log.info('Updated %d older pages', done)
        except Exception as e:
            log.error('Updating older pages stopped, it continues after the next start: %r', e)

    def wake(self):
        """A job was just queued"""
        self._wake.set()

    # ---- loops: must survive anything, including a database outage ----

    def _work(self):
        self.migrated.wait()  # a page cannot be saved before its tables exist
        while True:
            try:
                job = JobModel.claim()
                if job:
                    self.process(job)
                else:
                    self._wake.wait(POLL_SECONDS)
                    self._wake.clear()
            except Exception as e:
                log.error('Scrape worker error, continuing: %r', e)
                time.sleep(POLL_SECONDS + random.random())

    def _maintain(self):
        swept = -SWEEP_SECONDS
        while True:
            try:
                if not self.migrated.is_set():
                    self._migrate()
                JobModel.renew_leases(set(self._active))
                recovered = JobModel.recover_crashed()
                if recovered:
                    log.warning('Recovered %d interrupted scrape(s)', recovered)
                self.check_tor()
                WatchModel.check_new()
                RequestModel.delete_expired()
                delete_next()  # only what an administrator decided to delete
                AccountModel.finish_deletions()  # the same
                delete_logs()  # these two only if the operator turned them on
                page_retention.run()
                if time.monotonic() > swept + SWEEP_SECONDS:  # last, so that an error in it stops nothing else
                    hidden = RemovalModel.sweep()
                    swept = time.monotonic()
                    if hidden:
                        log.info('Hid %d page(s) of blocked sites, or copies of removed pages', hidden)
            except Exception as e:
                log.error('Scrape maintenance error, continuing: %r', e)
            time.sleep(MAINTENANCE_SECONDS)

    def _migrate(self):
        try:
            migrate()
            fill_page_links()
        except RuntimeError:  # DatabaseUnavailable too
            raise  # an outage, or another process is updating: nothing has failed
        except Exception:
            self.problem = 'The database update failed. The reason is in the server log'
            raise
        self.problem = None
        self.migrated.set()

    @staticmethod
    def check_tor():
        """Notice an outage and its end, also while nothing is being scraped"""
        tor = extensions.tor_manager
        if tor.down_since or not tor.connection_established or not tor.proxy_listening():
            tor.setup_connection()

    # ---- one job ----

    def process(self, job):
        self._active.add(job['claim_token'])
        try:
            self._scrape(job)
        except ClaimLost:
            log.warning('Job %s was cancelled, or taken over by another worker', job['id'])
        except TorUnavailable as e:
            # Its age alone says little: the job may have been queued long before a restart
            down_since = extensions.tor_manager.down_since
            outage = time.time() - down_since if down_since else 0
            if min(job['age'], outage) < Config.TOR_WAIT_SECONDS:
                self._requeue(job, 15, 'Waiting for Tor to come back', count_attempt=False)
            else:
                self._fail(job, str(e), counted=job['attempts'] > 1)
        except ScrapeFailed as e:
            if e.retry and job['attempts'] < Config.JOB_MAX_ATTEMPTS:
                extensions.tor_manager.new_circuit()  # a bad circuit is a common cause
                self._requeue(job, 5 * 3 ** (job['attempts'] - 1) + random.randint(0, 3), f'{e}. Trying again')
            else:
                # Free only if no attempt, this one or an earlier one, sent anything to the site
                self._fail(job, str(e), counted=not e.before_contact or job['attempts'] > 1)
        except (DatabaseUnavailable, pymysql.err.OperationalError, pymysql.err.InterfaceError):
            raise  # cannot record anything now; the lease expires and the job runs again
        except Exception:
            log.exception('Job %s failed unexpectedly', job['id'])
            self._fail(job, 'Something went wrong while analysing this page')
        finally:
            self._active.discard(job['claim_token'])

    def _scrape(self, job):
        try:
            extensions.tor_manager.refuse(job['url'])
            RemovalModel.refuse_address(job['url'])  # it may have been removed while the job waited
        except ScrapeFailed as e:
            e.before_contact = True  # fetch_data asks again, but its error could also come from a redirect
            raise
        session_id = JobModel.find_reusable(job)
        if session_id:
            JobModel.finish_reused(job, session_id)
            self._notify(job, 'done', 'Loaded from an earlier scrape')
            return
        if not job['force_refresh'] and JobModel.is_already_running(job):
            self._requeue(job, 3, 'Another scrape of this site is running, waiting for its result', count_attempt=False)
            return

        self._progress(job, f"Fetching the page through Tor (attempt {job['attempts']} of {Config.JOB_MAX_ATTEMPTS})")
        response = extensions.tor_manager.fetch_data(job['url'])

        self._progress(job, 'Analysing the page')
        page = analyse(response)
        # Headlines only, as in the crawler. The site is not blocked for it: that would let users block sites
        if SettingsModel.get()['stop_terms_for_users'] and has_stop_term(stop_terms(), page.title, page.meta_description, *page.headings):
            raise ScrapeFailed('This page was not saved, because it contains a term the operator excluded')

        self._progress(job, 'Saving the results')
        self._save(job, page)
        self._notify(job, 'done', 'Analysis complete')

    def _save(self, job, page):
        """The fetch was the expensive part, so do not lose it to a short database outage"""
        for attempt in range(1, SAVE_ATTEMPTS + 1):
            try:
                return JobModel.finish_with_page(job, page)
            except (DatabaseUnavailable, pymysql.err.OperationalError, pymysql.err.InterfaceError) as e:
                if attempt == SAVE_ATTEMPTS:
                    raise
                log.warning('Saving job %s failed (%s), trying again', job['id'], e)
                time.sleep(2 ** attempt)

    def _progress(self, job, message):
        JobModel._update_claimed(job, 'message = %s', (message,))
        self._notify(job, 'running', message)

    def _requeue(self, job, delay, message, count_attempt=True):
        JobModel.requeue(job, delay, message, count_attempt)
        self._notify(job, 'queued', message)

    def _fail(self, job, message, counted=True):
        JobModel.fail(job, message, counted)
        self._notify(job, 'failed', message)

    def cancelled(self, job_id):
        """A user stopped this scrape. If a worker is busy with it, that one notices when it writes"""
        self._notify({'id': job_id}, 'cancelled', 'Cancelled')

    @staticmethod
    def _notify(job, status, message):
        try:
            extensions.socketio.emit(
                'job_update', {'id': job['id'], 'status': status, 'message': message}, to=job_room(job['id']))
        except Exception as e:
            log.warning('Could not send a live update: %s', e)  # the page also polls


scrape_worker = ScrapeWorker()
