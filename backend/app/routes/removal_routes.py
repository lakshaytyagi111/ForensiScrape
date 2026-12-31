"""Reporting a page, and what administrators decide about hidden ones"""
from flask import Blueprint, g, jsonify, request, session

from app.middlewares.auth_required import admin_required, login_required
from app.models.removal_model import REPORTS_PER_DAY, RemovalModel, ReportLimit
from app.models.settings_model import Refused
from app.routes.admin_routes import Invalid, body, invalid, ok, refused

removal_bp = Blueprint('removals', __name__)
removal_bp.register_error_handler(Invalid, invalid)
removal_bp.register_error_handler(Refused, refused)

STATES = ('hidden', 'kept', 'deleting', 'deleted')
MESSAGES = {'hidden': 'The page is hidden for everyone until an administrator decides', 'kept': 'An administrator already checked this page'}
MAX_IDS = 500
PER_PAGE = 50


@removal_bp.errorhandler(ReportLimit)
def too_many(e):
    answer = jsonify({'success': False, 'error': str(e), 'code': 'limit_reports_per_day', 'name': 'reports_per_day', 'limit': REPORTS_PER_DAY,
                      'used': REPORTS_PER_DAY, 'reset_at': e.reset_at})
    return answer, 429, {'Retry-After': e.wait}


def _ids():
    ids = body().get('ids')
    if not isinstance(ids, list) or not 0 < len(ids) <= MAX_IDS or not all(type(i) is int and 0 < i < 2 ** 63 for i in ids):
        raise Invalid(f'Give 1 to {MAX_IDS} page numbers')
    return ids


@removal_bp.route('/scrap/report/<int:session_id>/<path:url>', methods=['POST'])
@login_required
def report(session_id, url):
    """Number and address together, as for reading a page, so nobody can hide pages by counting"""
    state = RemovalModel.report(session['user_id'], session_id, url)
    if not state:
        return jsonify({'success': False, 'error': 'Page not found'}), 404
    return ok({'state': state, 'message': MESSAGES[state]})


@removal_bp.route('/admin/removed')
@admin_required
def removed():
    """?state= (all if missing) and ?offset="""
    state = request.args.get('state')
    if state and state not in STATES:
        raise Invalid('Unknown state')
    offset = min(max(request.args.get('offset', 0, type=int), 0), 10 ** 9)
    rows = RemovalModel.list([state] if state else STATES, offset, PER_PAGE + 1)
    return ok({'pages': rows[:PER_PAGE], 'more': len(rows) > PER_PAGE, 'waiting': RemovalModel.count_waiting()})


@removal_bp.route('/admin/removed/hide', methods=['POST'])
@admin_required
def hide():
    """{"ids": [1, 2]}: hide pages, or decide that reported ones stay hidden"""
    return ok({'changed': RemovalModel.hide_by_admin(g.user, _ids())})


@removal_bp.route('/admin/removed/restore', methods=['POST'])
@admin_required
def restore():
    return ok({'changed': RemovalModel.restore(g.user, _ids())})
