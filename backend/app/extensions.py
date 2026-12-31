# extensions.py
from flask_socketio import SocketIO

from app.config import Config

socketio = SocketIO(cors_allowed_origins=Config.ALLOWED_ORIGINS, async_mode="gevent", transports=["websocket"])
tor_manager = None
