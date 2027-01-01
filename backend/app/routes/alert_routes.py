"""What a logged-in user should know now: problems of the system, and their own failed scrapes and decided requests"""
import time

from flask import Blueprint, g, session

import app.extensions as extensions
from app.middlewares.auth_required import login_required
from app.models.agent_model import AgentModel
from app.models.crawl_model import CrawlModel
from app.models.job_model import JobModel
from app.models.removal_model import RemovalModel
from app.models.request_model import RequestModel
from app.models.settings_model import SettingsModel
from app.models.watch_model import WatchModel
from app.routes.admin_routes import Invalid, body, invalid, ok
from app.services.orchestrator import orchestrator
from app.utils.blocklist import blocklist

alert_bp = Blueprint('alerts', __name__)
alert_bp.register_error_handler(Invalid, invalid)

TOR_DOWN_SECONDS = 30  # a short hiccup ends by itself
MAX_IDS = 50


def _tor():
    # Not `connection_established`: one site that does not answer sets that to False while Tor works
    since = extensions.tor_manager.down_since
    if since and time.time() - since > TOR_DOWN_SECONDS:
        yield 'tor_down', 'Tor is not available. Scrapes wait until it works again', int(since)


def _pages_expire():
    """In the days before old pages are deleted, so that everybody can still put theirs into a case"""
    settings = SettingsModel.get()
    start = settings['keep_pages_from']
    if start and start > time.time():
        yield 'pages_expire', f"Saved pages older than {settings['keep_pages_days']} days will be deleted. Put pages you need into a case", int(start)


def _for_admins():
    if blocklist.missing():
        yield 'blocklist_missing', 'The abuse list is not loaded, so no onion site is opened. Load it on the Crawler page', None
    reported = RemovalModel.count_waiting()
    if reported:
        pages = '1 reported page waits' if reported == 1 else f'{reported} reported pages wait'
        yield 'pages_reported', f'{pages} for your decision', None
    requests = RequestModel.count_waiting()
    if requests:
        yield 'crawl_requests', f"{'1 crawl request waits' if requests == 1 else f'{requests} crawl requests wait'} for a decision", None
    paused = CrawlModel.count_paused_by_failures()
    if paused:
        sites = '1 site was' if paused == 1 else f'{paused} sites were'
        yield 'crawler_paused', f'{sites} paused after repeated failures. See the Crawler page', None
    if orchestrator.problem and AgentModel.settings()[0]['enabled']:
        yield 'agents', orchestrator.problem, None


@alert_bp.route('/alerts')
@login_required
def alerts():
    """Problems are calculated now and never stored, so each disappears by itself. `since` of pages_expire is when it starts"""
    user_id = session['user_id']
    system = [*_tor(), *_pages_expire(), *(_for_admins() if g.user['role_name'] == 'admin' else ())]
    jobs, count = JobModel.failures(user_id)
    return ok({'system': [{'key': key, 'message': message, 'since': since} for key, message, since in system],
               'jobs': jobs, 'job_count': count, 'watches': WatchModel.unseen(user_id),
               'requests': RequestModel.new_decisions(user_id)})


@alert_bp.route('/alerts/jobs/seen', methods=['POST'])
@login_required
def jobs_seen():
    """{"ids": ["..."]}: only the listed ones, because another failure may have arrived meanwhile"""
    ids = body().get('ids')
    if not isinstance(ids, list) or not 0 < len(ids) <= MAX_IDS or not all(isinstance(i, str) and 0 < len(i) <= 32 for i in ids):
        raise Invalid(f'Give 1 to {MAX_IDS} job ids')
    JobModel.mark_failures_seen(session['user_id'], ids)
    return ok()
