import re
from app.models.account_model import AccountModel
from app.models.settings_model import SettingsModel
from app.models.user_model import UserModel, name_problem
from app.models.api_model import ApiModel
from app.middlewares.auth_required import load_user, login_required
from app.utils.auth_utils import verify_password
from app.utils.rate_limiter import FailureLimiter
from flask import Blueprint, request, session, jsonify

auth_bp = Blueprint('auth', __name__)

# Per account and address: guessing one password. Per address: trying many accounts.
account_failures = FailureLimiter(max_failures=10, window_seconds=15 * 60)
address_failures = FailureLimiter(max_failures=50, window_seconds=15 * 60)
new_accounts = FailureLimiter(max_failures=10, window_seconds=60 * 60)  # per address


def _get_req_val(field_name):
    """Get value from JSON body or form data (compat helper)."""
    try:
        j = request.get_json(silent=True)
    except Exception:
        j = None
    value = j[field_name] if isinstance(j, dict) and field_name in j else request.form.get(field_name)
    if not isinstance(value, str):
        return None
    try:
        value.encode()
    except UnicodeEncodeError:
        return None  # half of a character pair: cannot be hashed or saved
    return value


def _refuse(message, status, code=None):
    answer = {'success': False, 'error': message, 'errors': [message]}
    return jsonify({**answer, 'code': code} if code else answer), status


def _new_password_problem(password, confirm_password):
    if password != confirm_password:
        return 'Passwords do not match'
    if len(password) < 8:
        return 'Password must be at least 8 characters long'
    return None

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    """Handle user login"""
    # If user is already logged in, redirect to dashboard
    if load_user():
        return jsonify({'success': True, 'redirect': '/dashboard'}), 200
    
    if request.method == 'POST':
        username = _get_req_val('username')
        password = _get_req_val('password')
        
        # form validation
        if not username or not password:
            return jsonify({'success': False, 'errors': ['Please enter both username and password']}), 400
        
        account = (username.lower(), request.remote_addr)
        if account_failures.is_blocked(account) or address_failures.is_blocked(request.remote_addr):
            return jsonify({'success': False, 'errors': ['Too many failed logins. Try again in 15 minutes']}), 429
        
        # Authenticate user
        user = UserModel.authenticate_user(username, password)
        
        if user:
            account_failures.reset(account)
            # Store user info in session
            session.clear()
            session['user_id'] = user['id']
            session['version'] = user['session_version']
            session['username'] = user['username']
            session['role'] = user['role_name']
            
            # Redirect based on role
            redirect_to = '/admin' if user['role_name'] == 'admin' else '/dashboard'
            return jsonify({'success': True, 'redirect': redirect_to}), 200
        else:
            account_failures.add_failure(account)
            address_failures.add_failure(request.remote_addr)
            return jsonify({'success': False, 'errors': ['Invalid username or password']}), 401
    return jsonify({'success': True, 'message': 'login page'}), 200

@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    """Handle user registration"""
    # If user is already logged in, redirect to dashboard
    if load_user():
        return jsonify({'success': True, 'redirect': '/dashboard'}), 200
    
    if request.method == 'POST':
        if not SettingsModel.get()['registration_open']:
            return _refuse('Registration is closed. Ask an administrator of this installation for an account', 403,
                           'registration_closed')
        username = _get_req_val('username')
        email = (_get_req_val('email') or '').strip().lower() or None
        password = _get_req_val('password')
        confirm_password = _get_req_val('confirm_password')
        
        # Basic form validation
        errors = []
        
        if not username or not password or not confirm_password:
            return jsonify({'success': False, 'errors': ['All fields except the email address are required']}), 400
        
        errors += filter(None, (_new_password_problem(password, confirm_password), name_problem(username)))
        
        # Email validation
        if email and (len(email) > 100 or not re.fullmatch(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', email)):
            errors.append('Please enter a valid email address')
        
        if errors:
            return jsonify({'success': False, 'errors': errors, 'data': {'username': username, 'email': email}}), 400
        
        # Counted before it is created, so that requests at the same time cannot pass the limit together
        if not new_accounts.take(request.remote_addr):
            return _refuse('Too many new accounts from your address. Try again in an hour', 429)
        user_id = None
        try:
            user_id = UserModel.create_user(username, email, password)
        finally:
            if not user_id:
                new_accounts.give_back(request.remote_addr)
        
        if user_id:
            return jsonify({'success': True, 'message': 'Registration successful, please log in', 'redirect': '/login'}), 201
        else:
            return jsonify({'success': False, 'errors': ['Username or email already exists']}), 400

    return jsonify({'success': True, 'message': 'register page'}), 200

@auth_bp.route('/check-auth', methods=['GET'])
def check_auth():
    """Check if user is authenticated"""
    # From the database, so a changed role or a deactivated account shows at once
    user = load_user()
    if user:
        return jsonify({
            'success': True,
            'authenticated': True,
            'user': {'id': user['id'], 'username': user['username'], 'role': user['role_name']}
        }), 200
    return jsonify({
        'success': True,
        'authenticated': False
    }), 200

@auth_bp.route('/setup/check', methods=['POST'])
def check_setup_link():
    """Whose setup link this is: {"token": "..."}"""
    user, refusal = _setup_user()
    return refusal or (jsonify({'success': True, 'data': {'username': user['username']}}), 200)


@auth_bp.route('/setup', methods=['POST'])
def setup():
    """Choose a password with a one-time link: {"token", "password", "confirm_password"}. Does not log in."""
    user = load_user()
    if user:
        return _refuse(f"You are logged in as {user['username']}. Log out first to use a setup link", 409, 'logged_in')
    user, refusal = _setup_user()
    if refusal:
        return refusal
    password, confirm_password = _get_req_val('password'), _get_req_val('confirm_password')
    if not password or not confirm_password:
        return _refuse('All fields are required', 400)
    problem = _new_password_problem(password, confirm_password)
    if problem:
        return _refuse(problem, 400)
    if not AccountModel.use_link(_get_req_val('token'), password):
        return _refuse(BAD_LINK, 404)
    return jsonify({'success': True, 'message': 'Password saved, please log in', 'redirect': '/login'}), 200


BAD_LINK = 'This link is not valid. It may have expired, been used already or been replaced. Ask for a new one'


def _setup_user():
    """(user, None) or (None, answer). Wrong tokens count like failed logins."""
    if address_failures.is_blocked(request.remote_addr):
        return None, _refuse('Too many failed attempts. Try again in 15 minutes', 429)
    token = _get_req_val('token')
    user = AccountModel.link_user(token) if token else None
    if not user:
        address_failures.add_failure(request.remote_addr)
        return None, _refuse(BAD_LINK, 404)
    return user, None


@auth_bp.route('/logout')
def logout():
    """Handle user logout"""
    session.clear()
    resp = jsonify({"success": True})

    # Explicitly expire session cookie
    resp.delete_cookie('session', path='/')

    return resp

@auth_bp.route('/api-key', methods=['GET', 'POST'])
@login_required
def generate_new_api_key():
    """Generate API key for user"""
    if request.method == 'POST':
        # Generate new API key
        api_key = ApiModel.generate_api_key(session['user_id'])
        api_keys = ApiModel.get_api_keys_by_user_id(session['user_id'])
        
        if api_key and api_keys:
            return jsonify({'success': True, 'message': 'New API key generated', 'data': {'api_key': api_key, 'api_keys': api_keys}}), 201
        else:
            return jsonify({'success': False, 'errors': ['Error generating API key']}), 500
    api_keys = ApiModel.get_api_keys_by_user_id(session['user_id'])
    return jsonify({'success': True, 'data': {'api_keys': api_keys}}), 200
    
@auth_bp.route('/change_password', methods=['GET', 'POST'])
@login_required
def change_password():
    """Handle password change"""
    if request.method == 'POST':
        current_password = _get_req_val('current_password')
        new_password = _get_req_val('new_password')
        confirm_password = _get_req_val('confirm_password')
        
        # Basic validation
        if not current_password or not new_password or not confirm_password:
            return jsonify({'success': False, 'errors': ['All fields are required']}), 400
        
        if new_password != confirm_password:
            return jsonify({'success': False, 'errors': ['New passwords do not match']}), 400
        
        if len(new_password) < 8:
            return jsonify({'success': False, 'errors': ['New password must be at least 8 characters long']}), 400
        
        # Get user from database
        user = UserModel.get_user_by_id(session['user_id'])
        
        # Verify current password
        if not user or not verify_password(current_password, user['password_hash']):
            return jsonify({'success': False, 'errors': ['Current password is incorrect']}), 401
        
        # Ends every other login; this one goes on with the new version
        version = UserModel.change_password(user['id'], user['session_version'], new_password)
        if version is not None:
            session['version'] = version
            return jsonify({'success': True, 'message': 'Password changed successfully', 'redirect': '/dashboard'}), 200
        else:
            return jsonify({'success': False, 'errors': ['Your account was changed meanwhile. Log in again']}), 409

    return jsonify({'success': True, 'message': 'change password page'}), 200

