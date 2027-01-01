# routes/scraping_routes.py
import pymysql
from flask import Blueprint, Response, jsonify, request, session
from flask_socketio import disconnect, join_room

from app.agents.library import CONTACTS
from app.agents.pages import in_thread
from app.errors import DatabaseUnavailable, PageRemoved, ScrapeFailed, ScrapeRefused
from app.extensions import socketio
from app.middlewares.auth_required import load_user, login_required
from app.models.case_model import CaseModel
from app.models.fingerprint_model import FingerprintModel
from app.models.gemini_model import GeminiKeyModel
from app.models.job_model import JobModel
from app.models.removal_model import RemovalModel
from app.models.site_model import SiteModel
from app.services.scrape_worker import job_room, scrape_worker
from app.utils.blocklist import blocklist
from app.utils.reading import readable
from app.utils.url_utils import normalise_url

scrap_bp = Blueprint('scrapper', __name__)

# Wallets and e-mail addresses come from their own tables
SHOWN_CONTACTS = [kind for kind in (*CONTACTS, 'software') if kind not in ('crypto', 'email')]


def user_room(user_id):
    return f'user:{user_id}'


def end_sockets(user_id):
    """After the logins of a user were ended. Else open pages would still get updates of jobs they joined"""
    for sid, _ in list(socketio.server.manager.get_participants('/', user_room(user_id))):
        socketio.server.disconnect(sid)


def register_socket_handlers():
    @socketio.on('connect')
    def handle_connect():
        """False rejects the connection. The page polls as well, so an outage only makes it slower"""
        try:
            if 'user_id' in session:
                join_room(user_room(session['user_id']))  # before the check: end_sockets() finds it, or the check fails
            return load_user() is not None
        except (DatabaseUnavailable, pymysql.Error):
            return False

    @socketio.on('join_job')
    def handle_join_job(job_id):
        """Get live updates for one of your own jobs"""
        user = load_user()
        if not user:
            disconnect()  # also ends the updates of jobs joined earlier
        elif isinstance(job_id, str) and JobModel.get(job_id, user['id']):
            join_room(job_room(job_id))


@scrap_bp.route('/scrap')
@login_required
def scrap():
    user_id = session['user_id']
    return jsonify({
        'success': True,
        'message': 'scrap index data',
        'data': {
            'gemini_api_key': GeminiKeyModel.get_by_user(user_id)
        }
    })


@scrap_bp.route('/scrap/jobs', methods=['POST'])
@login_required
def create_job():
    """
    Queue a scrape: {"url", "force_refresh"}. The client then follows it with GET /scrap/jobs/<id>.

    The login is enough. Older pages also send an API key: it is ignored, so an expired one cannot stop a scrape.
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'success': False, 'error': 'A JSON body is required'}), 400

    try:
        url = normalise_url(data.get('url'))
        blocklist.refuse(url)  # the worker asks again; this only tells the user now
        job_id = JobModel.create(session['user_id'], url, data.get('force_refresh') is True)
    except ScrapeRefused as e:
        return jsonify({'success': False, 'error': str(e), 'code': e.code}), 403
    except ScrapeFailed as e:
        return jsonify({'success': False, 'error': str(e)}), 400

    scrape_worker.wake()
    return jsonify({'success': True, 'data': {'job_id': job_id}}), 202


@scrap_bp.route('/scrap/jobs/<string:job_id>', methods=['GET'])
@login_required
def job_status(job_id):
    job = JobModel.get(job_id, session['user_id'])
    if not job:
        return jsonify({'success': False, 'error': 'Scrape not found'}), 404
    return jsonify({'success': True, 'data': job})


@scrap_bp.route('/scrap/jobs/<string:job_id>/cancel', methods=['POST'])
@login_required
def cancel_job(job_id):
    """Stop a scrape. Answers with its state, which is not `cancelled` if it had ended before"""
    if JobModel.cancel(job_id, session['user_id']):
        scrape_worker.cancelled(job_id)
    return job_status(job_id)


@scrap_bp.route('/scrap/jobs/<string:job_id>/result', methods=['GET'])
@login_required
def job_result(job_id):
    """Which page it became. Its content: GET /scrap/my-scraps/<number>/<address>"""
    job = JobModel.get(job_id, session['user_id'])
    saved = SiteModel.get_session(job['session_id']) if job and job['status'] == 'done' else None
    if not saved:
        if job and job['session_id'] and RemovalModel.is_removed(job['session_id']):
            return jsonify({'success': False, 'error': 'This page was removed', 'code': PageRemoved().code}), 404
        return jsonify({'success': False, 'error': 'No result for this scrape'}), 404

    page, capture = saved['session_data'], FingerprintModel.get_capture(job['session_id'])
    return jsonify({'success': True, 'data': {
        'session_id': page['id'], 'final_url': page['final_url'], 'title': page['title'],
        'fetched_at': capture['fetched_at'] if capture else page['scraped_at']}})


@scrap_bp.route('/scrap/my-scraps', methods=['GET'])
@login_required
def my_scraps():
    """Everything by default. ?limit=50 returns one page; pass its next_before as ?before= for the next.
    &latest=1 lists each address once. `total`, in the first page only: how many there are."""
    try:
        limit, before = (int(request.args[k]) if k in request.args else None for k in ('limit', 'before'))
    except ValueError:
        return jsonify({'success': False, 'error': 'limit and before must be numbers'}), 400
    if limit is None:
        return jsonify({'success': True, 'message': 'my scraps',
                        'data': SiteModel.list_for_user(session['user_id'], before=before)})
    limit = min(max(limit, 1), 100)
    latest = 'latest' in request.args
    rows = SiteModel.list_for_user(session['user_id'], limit=limit + 1, before=before, latest=latest)
    more = len(rows) > limit
    rows = rows[:limit]
    return jsonify({'success': True, 'message': 'my scraps', 'data': rows,
                    'next_before': rows[-1]['id'] if more else None,
                    'total': SiteModel.count_for_user(session['user_id'], latest) if before is None else None})


@scrap_bp.route('/scrap/my-scraps/<int:session_id>/<path:url>', methods=['GET'])
@login_required
def scrap_information(url, session_id):
    data = SiteModel.get_session(session_id, final_url=url)
    if not data:
        return jsonify({'success': False, 'message': 'Session not found'}), 404
    page = data['session_data']
    data['has_source'] = bool(page.pop('soup_data') and page['soup_compressed'])  # large, so GET /scrap/source has it
    data['capture'] = FingerprintModel.get_capture(session_id)
    data['contacts'] = FingerprintModel.values(session_id, SHOWN_CONTACTS)
    # Only of this user. Never say whose page it is instead
    data['mine'] = SiteModel.is_in_library(session['user_id'], session_id)
    data['cases'] = CaseModel.using(session['user_id'], session_id)
    menu = SiteModel.menu_links(session_id)
    for link in data['urls']:
        link['in_menu'] = link['url'] in menu
    return jsonify({'success': True, 'message': 'scrap session data', 'data': data})


def _source(session_id, url):
    """(the saved page, None) or (None, the answer). Number and address are needed, so that nobody can try out numbers"""
    found = SiteModel.source(session_id, url)
    if not found:
        return None, (jsonify({'success': False, 'error': 'Page not found'}), 404)
    if found['html'] is None:
        return None, (jsonify({'success': False, 'error': 'The source of this page was not kept', 'code': 'no_source'}), 404)
    return found, None


@scrap_bp.route('/scrap/text/<int:session_id>/<path:url>', methods=['GET'])
@login_required
def page_text(url, session_id):
    """What a visitor reads on a saved page, in lines"""
    found, refused = _source(session_id, url)
    return refused or jsonify({'success': True, 'data': {'text': in_thread(readable, found['html'])}})


@scrap_bp.route('/scrap/source/<int:session_id>/<path:url>', methods=['GET'])
@login_required
def page_source(url, session_id):
    found, refused = _source(session_id, url)
    return refused or jsonify({'success': True, 'data': {'source': found['html']}})


@scrap_bp.route('/scrap/file/<int:session_id>/<path:url>', methods=['GET'])
@login_required
def page_file(url, session_id):
    """
    The source as a file, so that somebody else can check its SHA-256: the bytes that were received if they were kept exactly, else
    the saved copy in UTF-8. Text and a download, never a page: in a browser it could run, and load things without Tor.
    """
    found, refused = _source(session_id, url)
    return refused or Response(found['html'].encode(found['charset'] if found['is_exact'] else 'utf-8', 'replace'), content_type='text/plain', headers={
        'Content-Disposition': f'attachment; filename="page-{session_id}.html.txt"', 'X-Content-Type-Options': 'nosniff',
        'Content-Security-Policy': "default-src 'none'; sandbox", 'Cache-Control': 'no-store'})


@scrap_bp.route('/scrap/add/<int:session_id>/<path:url>', methods=['POST'])
@login_required
def add_page(url, session_id):
    """Put a page that somebody else saved among one's own. The site is not opened"""
    if not JobModel.add_saved(session['user_id'], session_id, url):
        return jsonify({'success': False, 'error': 'Page not found'}), 404
    return jsonify({'success': True})


@scrap_bp.route('/scrap/related/<int:session_id>/<path:url>', methods=['GET'])
@login_required
def related_sites(url, session_id):
    """Other addresses that may be the same site, a clone of it, or run by the same people"""
    if not SiteModel.exists(session_id, url):
        return jsonify({'success': False, 'error': 'Session not found'}), 404
    # A layout in common says nothing about the content or the owner, so it is a list of its own
    related = [site for site in FingerprintModel.find_related(session_id) if site['relation'] != 'same_template']
    structure = FingerprintModel.find_same_structure(session_id, without={site['host'] for site in related})
    return jsonify({'success': True, 'data': related, 'structure': structure})
