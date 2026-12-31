# routes/user_routes.py
import re
from app.models.api_model import ApiModel
from app.models.user_model import UserModel, name_problem
from app.models.site_model import SiteModel
from app.models.gemini_model import GeminiKeyModel
from app.middlewares.auth_required import login_required
from app.utils.genai_utils import GeminiKeyEncryption
from flask import Blueprint, g, jsonify, request, session

user_bp = Blueprint('user', __name__)


@user_bp.route('/dashboard')
@login_required
def dashboard():
    """User dashboard route"""
    user_id = session.get('user_id')
    
    user = UserModel.get_user_by_id(user_id)
    if not user:
        return jsonify({'error': 'User not found'}), 404
    
    role = UserModel.get_role_name(user_id=user_id)

    user_data = {
        'username': user['username'],
        'email': user['email'],
        'role': role,
        'dashboard_info': 'Welcome to your dashboard!'
    }
    dashboard_meta = UserModel.get_dashboard_metadata(user_id)

    return jsonify({
        'success': True,
        'message': 'user dashboard',
        'data': {
            'user_data': user_data,
            **dashboard_meta
        }
    })
    

@user_bp.route('/settings', methods=['GET'])
@login_required
def get_user_settings():
    settings = UserModel.get_user_settings(session['user_id'])
    if not settings:
        return jsonify({'error': 'Settings not found'}), 404
    return jsonify(settings), 200

@user_bp.route('/settings', methods=['PUT'])
@login_required
def update_user_settings():
    data = request.get_json(silent=True)
    success = UserModel.update_user_settings(session['user_id'], data)
    if success:
        return jsonify({'message': 'Settings updated successfully'}), 200
    else:
        return jsonify({'error': 'Unknown setting or invalid value'}), 400

# User profile (view and update)
@user_bp.route('/profile', methods=['GET'])
@login_required
def get_user_profile():
    user = UserModel.get_user_by_id(session['user_id'])
    if not user:
        return jsonify({'error': 'User not found'}), 404

    gemini_key = GeminiKeyModel.get_by_user(session['user_id'])
    user = {
        'username': user['username'],
        'email': user['email'],
        'geminiApiKey': gemini_key
    }

    return jsonify({'success': True, 'message': 'user profile', 'data': user})

@user_bp.route('/profile', methods=['PUT'])
@login_required
def update_user_profile():
    
    try:
        data = request.get_json()
        
        if not data:
            return jsonify({'error': 'No data provided'}), 400
        
        if 'user_id' not in session:
            return jsonify({'error': 'Unauthorized'}), 401
    
        errors = {}
        
        username = str(data.get('username') or '').strip()
        if not username:
            errors['username'] = 'Username is required'
        elif username == g.user['username']:
            pass  # may be older than the rule for new names
        elif name_problem(username):
            errors['username'] = name_problem(username)
        else:
            
            if UserModel.is_username_taken(username, session['user_id']):
                errors['username'] = 'Username is already taken'
        
        
        email = str(data.get('email') or '').strip().lower() or None
        if not email:
            pass  # optional, and never used by the app
        elif not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
            errors['email'] = 'Please enter a valid email address'
        elif len(email) > 100:
            errors['email'] = 'Email must be less than 100 characters'
        else:
            
            if UserModel.is_email_taken(email, session['user_id']):
                errors['email'] = 'Email is already registered'

        # Blank means "keep the saved key": the client only ever sees a preview of it
        gemini_key = (data.get('apikey') or '').strip()
        if gemini_key:
            is_valid, message = GeminiKeyEncryption().validate_gemini_api_key(gemini_key)
            if not is_valid:
                errors['apikey'] = message
        
        # Return validation errors if any
        if errors:
            return jsonify({'errors': errors}), 400
        
        update_data = {
            'username': username,
            'email': email
        }
        
        success = UserModel.update_user(session['user_id'], update_data)
        success2 = True
        if gemini_key:
            success2 = GeminiKeyModel.update(user_id=session['user_id'], api_key=gemini_key)

        if success and success2:
            session['username'] = username
            session['email'] = email
            
            return jsonify({
                'success': True,
                'message': 'Profile updated successfully',
                'user': {
                    'username': username,
                    'email': email
                }
            }), 200
        else:
            return jsonify({'error': 'Failed to update profile. Please try again.'}), 500
            
    except Exception as e:
        print(f"Error in update_profile: {e}")
        return jsonify({'error': 'An unexpected error occurred'}), 500