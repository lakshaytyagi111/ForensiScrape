from urllib.parse import urlsplit

from flask import jsonify, request

from app.config import Config


def register_origin_check(app):
    """
    CSRF protection: browsers attach an Origin header to cross-site writes, so refuse
    writes from other sites. Clients that are not browsers send none and hold no cookie
    a third party could abuse.
    """
    @app.before_request
    def check_origin():
        origin = request.headers.get('Origin')
        if request.method in ('GET', 'HEAD', 'OPTIONS') or not origin:
            return None
        if origin in Config.ALLOWED_ORIGINS or urlsplit(origin).netloc == request.host:
            return None
        return jsonify({'success': False, 'error': 'Request from an unknown site was refused'}), 403
