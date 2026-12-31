from flask import Blueprint, jsonify, request, session

from app.agents.context import AgentFailed
from app.agents.investigator import check_question
from app.agents.registry import AGENTS
from app.agents.tags import ADMIN_ONLY, offered, split_tag
from app.middlewares.auth_required import load_user, login_required
from app.models.agent_model import AgentModel
from app.models.chat_model import ChatModel, ChatRefused
from app.models.watch_model import WatchModel
from app.services.orchestrator import orchestrator

chat_bp = Blueprint('chats', __name__)
NOT_FOUND = 'Chat not found'  # the same for a chat of somebody else


def _error(message, status):
    return jsonify({'success': False, 'error': message}), status


@chat_bp.errorhandler(AgentFailed)
def bad_question(e):
    return _error(str(e), 400)


@chat_bp.errorhandler(ChatRefused)
def refused(e):
    return _error(str(e), e.status)


def _is_admin():
    user = load_user()  # from the database, so losing the role counts at once
    return bool(user and user['role_name'] == 'admin')


def _ask(chat_id=None):
    data = request.get_json(silent=True)
    question = check_question(data.get('question') if isinstance(data, dict) else None)
    agent, rest = split_tag(question)
    if agent in ADMIN_ONLY and not _is_admin():
        return _error(f'Only administrators can ask @{agent}', 403)
    details, subject = AGENTS[agent].module.from_chat(rest)
    chat_id = ChatModel.ask(session['user_id'], check_question(rest), chat_id, agent, details, subject)
    if chat_id is None:
        return _error(NOT_FOUND, 404)
    orchestrator.wake()
    return jsonify({'success': True, 'data': {'id': chat_id}}), 202


@chat_bp.route('/chats')
@login_required
def chats():
    return jsonify({'success': True, 'data': {
        'chats': ChatModel.list(session['user_id']), 'agents': offered(_is_admin()), 'unseen': WatchModel.unseen(session['user_id']),
        'enabled': AgentModel.settings()[0]['enabled']}})


@chat_bp.route('/chats', methods=['POST'])
@login_required
def new_chat():
    """{"question": "..."} starts a chat. Follow it with GET /chats/<id>."""
    return _ask()


@chat_bp.route('/chats/<int:chat_id>')
@login_required
def one_chat(chat_id):
    chat = ChatModel.get(session['user_id'], chat_id)
    return jsonify({'success': True, 'data': chat}) if chat else _error(NOT_FOUND, 404)


@chat_bp.route('/chats/<int:chat_id>/questions', methods=['POST'])
@login_required
def next_question(chat_id):
    return _ask(chat_id)


@chat_bp.route('/chats/<int:chat_id>/stop', methods=['POST'])
@login_required
def stop(chat_id):
    if not ChatModel.stop(session['user_id'], chat_id):
        return _error('There is nothing to stop', 409)
    return jsonify({'success': True})


@chat_bp.route('/chats/<int:chat_id>', methods=['DELETE'])
@login_required
def delete(chat_id):
    return jsonify({'success': True}) if ChatModel.delete(session['user_id'], chat_id) else _error(NOT_FOUND, 404)
