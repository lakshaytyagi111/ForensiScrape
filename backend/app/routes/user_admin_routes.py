from flask import Blueprint, g

from app.middlewares.auth_required import admin_required
from app.models.account_model import PANEL_ROLES, AccountModel
from app.models.settings_model import Refused
from app.routes.admin_routes import Invalid, body, checked, invalid, ok, refused
from app.routes.scraping_routes import end_sockets

user_admin_bp = Blueprint('user_admin', __name__)
user_admin_bp.register_error_handler(Invalid, invalid)
user_admin_bp.register_error_handler(Refused, refused)


def _role(data):
    if 'role' in data and data['role'] not in PANEL_ROLES:
        raise Invalid('role must be user or admin')
    return data.get('role')


@user_admin_bp.route('/admin/users')
@admin_required
def users():
    return ok(AccountModel.list())


@user_admin_bp.route('/admin/users', methods=['POST'])
@admin_required
def add_user():
    """{"username": "...", "role": "user"}. The token in the answer is shown once; the browser builds the link."""
    data = checked(body(), {'username': 50, 'role': 20})
    if 'username' not in data:
        raise Invalid('Give a username')
    return ok(AccountModel.add(g.user, data['username'].strip(), _role(data) or 'user'), 201)


@user_admin_bp.route('/admin/users/<int:user_id>', methods=['PUT'])
@admin_required
def change_user(user_id):
    """{"role": "admin", "is_active": false}, one or both"""
    data = checked(body(), {'role': 20, 'is_active': bool})
    AccountModel.change(g.user, user_id, _role(data), data.get('is_active'))
    if data.get('is_active') is False:
        end_sockets(user_id)
    return ok()


@user_admin_bp.route('/admin/users/<int:user_id>', methods=['DELETE'])
@admin_required
def delete_user(user_id):
    """{"confirm": the user name}. Without it, 409 with what would be deleted. The maintenance thread finishes it"""
    confirm = body().get('confirm')
    if confirm is not None and not isinstance(confirm, str):
        raise Invalid('confirm must be the user name')
    AccountModel.delete(g.user, user_id, confirm)
    end_sockets(user_id)
    return ok({'deleting': True}, 202)


@user_admin_bp.route('/admin/users/<int:user_id>/link', methods=['POST'])
@admin_required
def new_link(user_id):
    link = AccountModel.reset(g.user, user_id)
    end_sockets(user_id)
    return ok(link)


@user_admin_bp.route('/admin/users/<int:user_id>/end-sessions', methods=['POST'])
@admin_required
def end_sessions(user_id):
    AccountModel.end_sessions(g.user, user_id)
    end_sockets(user_id)
    return ok()
