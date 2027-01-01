from flask import Blueprint, g, jsonify, request

from app.config import Config
from app.middlewares.auth_required import admin_required
from app.models.log_model import AREAS, LogModel
from app.models.settings_model import KEEP, LIMITS, SETTINGS, Refused, RetentionNotConfirmed, SettingsModel
from app.routes.admin_routes import Invalid, body, checked, invalid, ok, refused
from app.routes.limit_routes import checked_limits
from app.services.retention import would_delete

settings_bp = Blueprint('install_settings', __name__)
settings_bp.register_error_handler(Invalid, invalid)
settings_bp.register_error_handler(Refused, refused)


@settings_bp.errorhandler(RetentionNotConfirmed)
def confirm_retention(e):
    counts = would_delete(*(e.periods.get(name) for name in KEEP))
    return jsonify({'success': False, 'error': str(e), 'code': 'confirm_retention', **counts}), 409


# Anyone can read these without a login. Never add a version, the number of users, whether an administrator exists,
# the state of the abuse list, limits, or the state of crawler and agents
PUBLIC = ('registration_open', 'operator_name', 'operator_contact', 'abuse_contact', 'purpose', 'keep_logs_days', 'keep_pages_days')
LOG_PAGE = 50


@settings_bp.route('/about')
def about():
    """For the login page and the legal pages"""
    settings = SettingsModel.get()
    return ok({name: settings[name] for name in PUBLIC})


@settings_bp.route('/admin/settings')
@admin_required
def settings():
    """Also the ceiling of the server for active_scrapes, which nobody can change here"""
    return ok({**SettingsModel.get(), 'active_scrapes_ceiling': Config.MAX_ACTIVE_JOBS_PER_USER})


@settings_bp.route('/admin/settings', methods=['PUT'])
@admin_required
def change_settings():
    """Only the fields to change. A shorter keep_logs_days or keep_pages_days also needs "confirm_retention": true, else 409 says how much it deletes"""
    data = body()
    confirmed = data.pop('confirm_retention', False)
    if type(confirmed) is not bool:
        raise Invalid('confirm retention must be true or false')
    limits = {name: data.pop(name) for name in LIMITS if name in data}
    changes = checked_limits(limits) if limits else {}
    if data or not limits:
        changes.update(checked(data, SETTINGS))
    SettingsModel.update(g.user, changes, confirmed)
    return settings()


@settings_bp.route('/admin/log')
@admin_required
def log():
    """?area= and ?before= (the id of the last entry shown)"""
    area = request.args.get('area') or None
    if area and area not in AREAS:
        raise Invalid('Unknown area')
    rows = LogModel.list(area, request.args.get('before', type=int), LOG_PAGE + 1)
    return ok({'entries': rows[:LOG_PAGE], 'more': len(rows) > LOG_PAGE})
