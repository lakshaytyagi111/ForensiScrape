# routes/user_routes.py
import datetime
from app.models.api_model import ApiModel 
from app.middlewares.auth_required import login_required
from flask import Blueprint, jsonify, request, session

api_bp = Blueprint('api', __name__)

@api_bp.route('/api_keys', methods=['GET'])
@login_required
def list_api_keys():
    api_keys = ApiModel.get_api_keys_by_user_id(session['user_id'])
    
    return jsonify({'success': True, 'message': 'api keys list', 'data': {'api_keys': api_keys, 'now': datetime.datetime.now()}})
    

@api_bp.route('/api_keys/<string:api_key>', methods=['DELETE'])
@login_required
def delete_api_key(api_key):
    user_id = session['user_id']
    api_keys = ApiModel.get_api_key_by_key(api_key)
    if not api_keys or user_id != api_keys['user_id']:
        return jsonify({'error': 'API key not found or unauthorized'}), 404
        
    success = ApiModel.delete_api_key(api_key)
    if success:
        return jsonify({'message': 'API key deleted successfully'}), 200
    else:
        return jsonify({'error': 'API key not found or unauthorized'}), 404

