from flask import Blueprint, g

from app.middlewares.auth_required import admin_required, login_required
from app.models.limit_model import DEFAULT, LimitModel
from app.models.settings_model import LIMITS, UNLIMITED, Refused
from app.routes.admin_routes import Invalid, body, invalid, ok, refused

limit_bp = Blueprint('limits', __name__)
limit_bp.register_error_handler(Invalid, invalid)
limit_bp.register_error_handler(Refused, refused)


def checked_limits(data, words=(UNLIMITED,)):
    """Numbers and the allowed words. `unlimited` becomes None, as in the database"""
    for name, value in data.items():
        if name not in LIMITS:
            raise Invalid(f'Unknown field: {name[:50]}')
        lowest, highest = LIMITS[name]
        if value not in words if isinstance(value, str) else type(value) is not int or not lowest <= value <= highest:
            raise Invalid(f"{name.replace('_', ' ')} must be a number from {lowest} to {highest}, or {' or '.join(words)}")
    if not data:
        raise Invalid('Nothing to change')
    return {name: None if value == UNLIMITED else value for name, value in data.items()}


@limit_bp.route('/limits')
@login_required
def limits():
    """The own limits, and what is used of them"""
    return ok(LimitModel.usage(g.user['id']))


@limit_bp.route('/admin/users/<int:user_id>/limits', methods=['PUT'])
@admin_required
def change_limits(user_id):
    """{"scrapes_per_day": 50}, or "unlimited", or "default" to remove the exception"""
    LimitModel.change(g.user, user_id, checked_limits(body(), (UNLIMITED, DEFAULT)))
    return ok(LimitModel.usage(user_id))
