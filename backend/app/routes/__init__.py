from .auth_routes import auth_bp
from .user_routes import user_bp
from .admin_routes import admin_bp
from .user_admin_routes import user_admin_bp
from .settings_routes import settings_bp
from .limit_routes import limit_bp
from .agent_routes import agent_bp
from .chat_routes import chat_bp
from .case_routes import case_bp
from .alert_routes import alert_bp
from .removal_routes import removal_bp
from .search_routes import search_bp
from .scraping_routes import scrap_bp, register_socket_handlers
from flask import jsonify, redirect
from app.middlewares.auth_required import load_user

def init_routes(app):
    app.register_blueprint(auth_bp)
    app.register_blueprint(user_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(user_admin_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(limit_bp)
    app.register_blueprint(agent_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(case_bp)
    app.register_blueprint(alert_bp)
    app.register_blueprint(removal_bp)
    app.register_blueprint(search_bp)
    app.register_blueprint(scrap_bp)
    
    # Register socket handlers
    register_socket_handlers()
    
    def json_response(data=None, message=None, success=True, status=200):
        payload = {
            'success': success,
            'message': message,
            'data': data
        }
        return jsonify(payload), status

    @app.route('/')
    def index():
        try:
            if load_user():
                return json_response({'redirect': '/pages'}, message='authenticated')
        except:
            pass

        return json_response({'logged_in': False}, message='unauthenticated')