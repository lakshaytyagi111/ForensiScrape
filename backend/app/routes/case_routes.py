"""Cases and watches of the logged-in user"""
from flask import Blueprint, Response, g, jsonify, request, session

from app.errors import ScrapeFailed
from app.middlewares.auth_required import admin_required, login_required
from app.models.case_model import CaseModel, CaseOnHold, CaseRefused
from app.models.user_model import UserModel
from app.models.watch_model import KINDS, WatchModel, WatchRefused
from app.models.settings_model import Refused
from app.routes.admin_routes import Invalid, body, checked, invalid, ok, refused
from app.utils.report import build

case_bp = Blueprint('cases', __name__)
for error in (Invalid, CaseRefused, WatchRefused, ScrapeFailed):
    case_bp.register_error_handler(error, invalid)
case_bp.register_error_handler(Refused, refused)

CASES_PER_PAGE = 50


@case_bp.errorhandler(CaseOnHold)
def on_hold(e):
    return jsonify({'success': False, 'error': str(e), 'code': 'on_hold'}), 409


def _found(result):
    """The same answer for something missing and something of another user"""
    return ok() if result else (jsonify({'success': False, 'error': 'Not found'}), 404)


def _text(data, name, longest):
    value = data.get(name)
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= longest:
        raise Invalid(f'{name} must be a text of up to {longest} characters')
    return value.strip()


@case_bp.route('/cases')
@login_required
def cases():
    return ok(CaseModel.list(session['user_id']))


@case_bp.route('/cases', methods=['POST'])
@login_required
def new_case():
    return ok({'id': CaseModel.create(session['user_id'], _text(body(), 'title', 150))}, 201)


@case_bp.route('/cases/<int:case_id>')
@login_required
def one_case(case_id):
    case = CaseModel.get(session['user_id'], case_id)
    return ok(case) if case else _found(None)


@case_bp.route('/cases/<int:case_id>', methods=['PUT'])
@login_required
def change_case(case_id):
    changes = checked(body(), {'title': 150, 'notes': 10000, 'closed': bool})
    if 'title' in changes:
        changes['title'] = _text(changes, 'title', 150)
    return _found(CaseModel.change(session['user_id'], case_id, changes))


@case_bp.route('/cases/<int:case_id>', methods=['DELETE'])
@login_required
def delete_case(case_id):
    return _found(CaseModel.delete(session['user_id'], case_id))


def _on():
    data = body()
    if list(data) != ['on'] or type(data['on']) is not bool:
        raise Invalid('on must be true or false')
    return data['on']


@case_bp.route('/cases/<int:case_id>/hold', methods=['PUT'])
@login_required
def hold(case_id):
    """{"on": true}: keep the case, and the pages in it, as they are"""
    if not _on():
        return jsonify({'success': False, 'error': 'Only an administrator can lift a hold', 'code': 'admin_only'}), 403
    return _found(CaseModel.hold(session['user_id'], case_id))


@case_bp.route('/admin/cases')
@admin_required
def all_cases():
    """?held=1, ?q= (a case number or an owner) and ?offset=. Numbers, owners and dates, never a title"""
    offset = min(max(request.args.get('offset', 0, type=int), 0), 10 ** 9)
    rows = CaseModel.list_for_admins(request.args.get('held') == '1', offset, CASES_PER_PAGE + 1, request.args.get('q', '').strip()[:18])
    return ok({'cases': rows[:CASES_PER_PAGE], 'more': len(rows) > CASES_PER_PAGE})


@case_bp.route('/admin/cases/<int:case_id>/hold', methods=['PUT'])
@admin_required
def hold_by_admin(case_id):
    return _found(CaseModel.hold_by_admin(g.user, case_id, _on()))


@case_bp.route('/cases/<int:case_id>/items', methods=['POST'])
@login_required
def add_item(case_id):
    """One of {"run_id": 5} (an answer from a chat), {"session_id": 12} (a page) or {"note": "..."}"""
    data = body()
    if list(data) == ['note']:
        item = {'note': _text(data, 'note', 5000)}
    elif list(data) in (['run_id'], ['session_id']) and all(type(v) is int for v in data.values()):
        item = data
    else:
        raise Invalid('Give a run_id, a session_id or a note')
    return _found(CaseModel.add(session['user_id'], case_id, **item))


@case_bp.route('/cases/<int:case_id>/items/<int:item_id>', methods=['DELETE'])
@login_required
def remove_item(case_id, item_id):
    return _found(CaseModel.remove_item(session['user_id'], case_id, item_id))


@case_bp.route('/cases/<int:case_id>/report')
@login_required
def report(case_id):
    user_id = session['user_id']
    case = CaseModel.get(user_id, case_id)
    if not case:
        return _found(None)
    html = build(case, CaseModel.verify(user_id, case), UserModel.get_user_by_id(user_id)['username'])
    # A download, and without any rights if a browser opens it
    return Response(html, mimetype='text/html', headers={
        'Content-Disposition': f'attachment; filename="case-{case_id}.html"', 'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; sandbox"})


@case_bp.route('/watches')
@login_required
def watches():
    return ok(WatchModel.list(session['user_id']))


@case_bp.route('/watches', methods=['POST'])
@login_required
def new_watch():
    data = body()
    if data.get('kind') not in KINDS:
        raise Invalid('kind must be word, value or site')
    WatchModel.add(session['user_id'], data['kind'], _text(data, 'value', 190))
    return ok(None, 201)


@case_bp.route('/watches/<int:watch_id>', methods=['DELETE'])
@login_required
def remove_watch(watch_id):
    return _found(WatchModel.remove(session['user_id'], watch_id))


@case_bp.route('/watches/seen', methods=['POST'])
@login_required
def seen():
    WatchModel.mark_seen(session['user_id'])
    return ok()
