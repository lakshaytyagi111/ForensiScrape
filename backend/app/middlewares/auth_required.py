from functools import wraps

from flask import g, jsonify, session

from app.models.user_model import UserModel


def _error(message, status):
    return jsonify({'success': False, 'error': message}), status


def load_user():
    """
    The logged-in user from the database, or None. Kept in g.user for this request.

    A login ends when the account is deactivated or its session_version was raised. Database errors are raised (503),
    so an outage logs nobody out.
    """
    if 'user_id' not in session:
        return None
    if 'user' not in g:
        user = UserModel.get_login(session['user_id'])
        # Cookies from before versions existed have none
        if not user or not user['is_active'] or user['session_version'] != session.get('version', 0):
            session.clear()
            return None
        g.user = user
    return g.user


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not load_user():
            return _error('Please log in', 401)
        return f(*args, **kwargs)
    return decorated_function


def role_required(*role_names):
    """Require one of these roles. Read from the database, so losing a role takes effect at once."""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            user = load_user()
            if not user:
                return _error('Please log in', 401)
            if user['role_name'] not in role_names:
                return _error('You do not have permission to do this', 403)
            return f(*args, **kwargs)
        return decorated_function
    return decorator


admin_required = role_required('admin')
