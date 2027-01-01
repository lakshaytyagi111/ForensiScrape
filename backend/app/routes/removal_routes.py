"""Reporting a page, and what administrators decide about hidden ones"""
from flask import Blueprint, g, jsonify, request, session

from app.middlewares.auth_required import admin_required, login_required
from app.models.removal_model import REPORTS_PER_DAY, VISIBLE, NotConfirmed, RemovalModel, ReportLimit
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


@removal_bp.errorhandler(NotConfirmed)
def not_confirmed(e):
    return jsonify({'success': False, 'error': str(e), 'code': 'confirm', 'pages': e.pages, 'held': e.held}), 409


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
    """
    {"ids": [1, 2]}: hide pages, or decide that reported ones stay hidden. With "seen": {"1": "kept"}, 409 if a page is in
    another state now than the administrator saw.
    """
    ids, seen = _ids(), body().get('seen')
    if seen is not None and not (isinstance(seen, dict) and set(seen) <= set(map(str, ids)) and all(s in (VISIBLE, *STATES) for s in seen.values())):
        raise Invalid('seen must name the state of some of these pages')
    return ok({'changed': RemovalModel.hide_by_admin(g.user, ids, {int(i): state for i, state in (seen or {}).items()})})


@removal_bp.route('/admin/removed/restore', methods=['POST'])
@admin_required
def restore():
    return ok({'changed': RemovalModel.restore(g.user, _ids())})


@removal_bp.route('/admin/removed/delete', methods=['POST'])
@admin_required
def delete():
    """
    {"ids": [1, 2], "confirm": 3}: delete hidden pages permanently, soon. confirm is the number of all pages that go, copies
    included. Without it the answer is 409 with that number.
    """
    ids, confirm = _ids(), body().get('confirm')
    if confirm is not None and type(confirm) is not int:
        raise Invalid('confirm must be the number of pages')
    pages, held = RemovalModel.delete(g.user, ids, confirm)
    return ok({'deleting': pages, 'held': held})
