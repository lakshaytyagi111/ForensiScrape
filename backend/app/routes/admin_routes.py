from flask import Blueprint, g, jsonify, request, session

import app.extensions as extensions
from app.errors import ScrapeFailed, ScrapeRefused
from app.middlewares.auth_required import admin_required
from app.models.crawl_model import STATUSES, CrawlModel
from app.models.job_model import JobModel
from app.models.request_model import RequestModel
from app.models.settings_model import KEEP, Refused
from app.services.crawler import crawler, in_thread
from app.utils.blocklist import blocklist, read_list
from app.utils.crawl_rules import host_of
from app.utils.url_utils import normalise_url

admin_bp = Blueprint('admin', __name__)

# name -> (lowest, highest) for numbers, allowed words, or longest text
SITE_FIELDS = {'max_depth': (0, 10), 'max_pages': (1, 10000), 'delay_seconds': (5, 3600), 'recrawl_hours': (0, 8760),
               'respect_robots': bool, 'all_languages': bool, 'category': 50, 'notes': 10000}
SETTINGS_FIELDS = {'enabled': bool, 'active_from': (0, 23), 'active_to': (0, 23), 'max_requests_per_day': (1, 100000),
                   'stop_terms': 5000}
DECISION_FIELDS = {'approve': bool, 'note': 500, 'max_pages': SITE_FIELDS['max_pages'], 'max_depth': SITE_FIELDS['max_depth']}
NULLABLE = ('active_from', 'active_to', 'category', 'notes', *KEEP)
MAX_URLS = 500


class Invalid(Exception):
    pass


@admin_bp.errorhandler(Invalid)
def invalid(e):
    return jsonify({'success': False, 'error': str(e)}), 400


@admin_bp.errorhandler(Refused)
def refused(e):
    """For the blueprints that change users and settings"""
    answer = {'success': False, 'error': str(e), **e.data}
    return jsonify({**answer, 'code': e.code} if e.code else answer), e.status


def ok(data=None, status=200):
    return jsonify({'success': True, 'data': data}), status


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise Invalid('A JSON object is required')
    return data


def checked(data, fields):
    """Only known fields with valid values may reach the database"""
    for name, value in data.items():
        rule = fields.get(name)
        if rule is None:
            raise Invalid(f'Unknown field: {name[:50]}')
        if value is None and name in NULLABLE:
            continue
        if rule is bool:
            valid, hint = type(value) is bool, 'true or false'
        elif isinstance(rule, tuple):
            valid, hint = type(value) is int and rule[0] <= value <= rule[1], f'a number from {rule[0]} to {rule[1]}'
        elif isinstance(rule, list):
            valid, hint = isinstance(value, str) and value in rule, f"one of {', '.join(rule)}"
        else:
            valid, hint = isinstance(value, str) and len(value) <= rule, f'a text of up to {rule} characters'
        if not valid:
            raise Invalid(f"{name.replace('_', ' ')} must be {hint}")
    if not data:
        raise Invalid('Nothing to change')
    return data


@admin_bp.route('/admin/stats')
@admin_required
def stats():
    """Health of the scrape queue, for operators"""
    return ok({**JobModel.stats(), 'tor_connected': extensions.tor_manager.connection_established})


@admin_bp.route('/admin/crawler')
@admin_required
def crawler_overview():
    return ok({**CrawlModel.overview(), 'tor_connected': crawler.tor.connection_established, 'blocklist': blocklist.status()})


@admin_bp.route('/admin/crawler/blocklist', methods=['POST'])
@admin_required
def update_blocklist():
    """Download the public list of abuse sites. GET /admin/crawler shows the progress."""
    blocklist.update_later(session['user_id'])
    return ok(blocklist.status(), 202)


@admin_bp.route('/admin/crawler/blocklist/upload', methods=['POST'])
@admin_required
def upload_blocklist():
    """{"text": "..."}: one MD5 of a host per line. Replaces the list uploaded before, not the downloaded one"""
    try:
        hashes = in_thread(read_list, body().get('text'))
    except ValueError as e:
        raise Invalid(str(e)) from None
    blocklist.upload(session['user_id'], hashes)
    return ok(blocklist.status())


@admin_bp.route('/admin/crawler/blocklist/upload', methods=['DELETE'])
@admin_required
def remove_uploaded_blocklist():
    """Pages that were hidden because of it stay hidden. onion_refused in the answer: no list is left, and this installation needs one"""
    if not blocklist.remove_upload(session['user_id']):
        return jsonify({'success': False, 'error': 'No list was uploaded'}), 404
    return ok(blocklist.status())


@admin_bp.route('/admin/crawler', methods=['PUT'])
@admin_required
def crawler_settings():
    """Start, stop, hours, daily limit and stop terms"""
    CrawlModel.update_settings(session['user_id'], checked(body(), SETTINGS_FIELDS))
    return crawler_overview()


@admin_bp.route('/admin/crawler/sites')
@admin_required
def sites():
    status = request.args.get('status', 'approved')
    if status not in STATUSES:
        raise Invalid('Unknown status')
    offset = max(request.args.get('offset', 0, type=int), 0)
    rows = CrawlModel.list_sites(status, request.args.get('q', '')[:100].strip(), offset, 51)
    return ok({'sites': rows[:50], 'more': len(rows) > 50})


@admin_bp.route('/admin/crawler/find')
@admin_required
def find_site():
    """?host= gives the number and status of this site, so that a link can lead to it"""
    found = CrawlModel.find_site(request.args.get('host', '')[:190].strip().lower())
    return ok(found) if found else (jsonify({'success': False, 'error': 'This site is not in the directory'}), 404)


@admin_bp.route('/admin/crawler/sites', methods=['POST'])
@admin_required
def add_sites():
    """Add and approve sites: {"urls": ["http://..."], and any of SITE_FIELDS}"""
    data = body()
    urls = data.pop('urls', None)
    if not isinstance(urls, list) or not 0 < len(urls) <= MAX_URLS:
        raise Invalid(f'Give 1 to {MAX_URLS} addresses')
    options = checked(data, SITE_FIELDS) if data else {}
    added, errors = 0, []
    for raw in urls:
        try:
            url = normalise_url(raw)
            if CrawlModel.add_site(session['user_id'], url, host_of(url), options):
                added += 1
            else:
                errors.append({'url': raw, 'error': 'This site is blocked'})
        except ScrapeFailed as e:
            errors.append({'url': str(raw)[:200], 'error': str(e)})
    return ok({'added': added, 'errors': errors}, 201 if added else 400)


@admin_bp.route('/admin/crawler/sites', methods=['PUT'])
@admin_required
def set_status():
    """Approve, pause or block: {"ids": [1, 2], "status": "approved"}"""
    data = body()
    ids, status = data.get('ids'), data.get('status')
    if status not in ('approved', 'paused', 'blocked'):
        raise Invalid('Unknown status')
    if not isinstance(ids, list) or not 0 < len(ids) <= 500 or not all(type(i) is int for i in ids):
        raise Invalid('Give 1 to 500 site ids')
    return ok({'changed': CrawlModel.set_status(session['user_id'], ids, status)})


@admin_bp.route('/admin/crawler/sites/<int:site_id>')
@admin_required
def site(site_id):
    data = CrawlModel.get_site(site_id)
    return ok(data) if data else (jsonify({'success': False, 'error': 'Site not found'}), 404)


@admin_bp.route('/admin/crawler/sites/<int:site_id>', methods=['PUT'])
@admin_required
def update_site(site_id):
    CrawlModel.update_site(session['user_id'], site_id, checked(body(), SITE_FIELDS))
    return site(site_id)


@admin_bp.route('/admin/crawler/sites/<int:site_id>/crawl-again', methods=['POST'])
@admin_required
def crawl_again(site_id):
    if not CrawlModel.crawl_again(session['user_id'], site_id):
        return jsonify({'success': False, 'error': 'Only an approved site can be crawled'}), 409
    return site(site_id)


@admin_bp.route('/admin/crawler/sites/<int:site_id>/readers/<int:user_id>', methods=['DELETE'])
@admin_required
def remove_reader(site_id, user_id):
    """Take back what an approved crawl request gave: reading the crawled pages of the site"""
    if not CrawlModel.remove_reader(session['user_id'], site_id, user_id):
        return jsonify({'success': False, 'error': 'This user cannot read the pages of this site anyway'}), 404
    return site(site_id)


@admin_bp.route('/admin/crawl-requests')
@admin_required
def crawl_requests():
    """Requests of users that wait for a decision, oldest first. Nothing about the chat. crawler_on: an approved site is opened now"""
    return ok({'requests': RequestModel.waiting(), 'count': RequestModel.count_waiting(), 'crawler_on': RequestModel.crawler_on()})


@admin_bp.route('/admin/crawl-requests/<int:request_id>/decision', methods=['POST'])
@admin_required
def decide_crawl_request(request_id):
    """{"approve": true, "note": "...", "max_pages": 50, "max_depth": 2}. All but approve are optional"""
    data = checked({name: value for name, value in body().items() if value is not None}, DECISION_FIELDS)
    if 'approve' not in data:
        raise Invalid('approve must be true or false')
    try:
        RequestModel.decide(g.user, request_id, data['approve'], data.get('note'), data.get('max_pages'), data.get('max_depth'))
    except ScrapeRefused as e:
        return jsonify({'success': False, 'error': str(e), 'code': e.code}), 403
    return ok()
