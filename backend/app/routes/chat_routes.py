from flask import Blueprint, jsonify, request, session

from app.agents.context import AgentFailed
from app.agents.investigator import check_question
from app.agents.registry import AGENTS
from app.agents.tags import ADMIN_ONLY, offered, split_tag
from app.middlewares.auth_required import load_user, login_required
from app.models.agent_model import AgentModel
from app.models.chat_model import ChatModel, ChatRefused
from app.errors import ScrapeFailed, ScrapeRefused
from app.models.request_model import ADMIN_DEPTH, ADMIN_PAGES, RequestModel
from app.models.settings_model import Refused
from app.models.watch_model import WatchModel
from app.routes.admin_routes import Invalid, body, checked, invalid, ok
from app.routes.admin_routes import refused as request_refused
from app.services.orchestrator import orchestrator
from app.services.scrape_worker import scrape_worker
from app.utils.chat_commands import read_request

chat_bp = Blueprint('chats', __name__)
chat_bp.register_error_handler(Invalid, invalid)
chat_bp.register_error_handler(Refused, request_refused)
NOT_FOUND = 'Chat not found'  # the same for a chat of somebody else
REQUEST_FIELDS = {'max_pages': (1, ADMIN_PAGES), 'max_depth': (0, ADMIN_DEPTH)}
MAX_IDS = 50


def _error(message, status):
    return jsonify({'success': False, 'error': message}), status


@chat_bp.errorhandler(AgentFailed)
def bad_question(e):
    return _error(str(e), 400)


@chat_bp.errorhandler(ChatRefused)
def refused(e):
    return _error(str(e), e.status)


@chat_bp.errorhandler(ScrapeFailed)
def not_opened(e):
    answer = {'success': False, 'error': str(e)}
    return (jsonify({**answer, 'code': e.code}), 403) if isinstance(e, ScrapeRefused) else (jsonify(answer), 400)


def _is_admin():
    user = load_user()  # from the database, so losing the role counts at once
    return bool(user and user['role_name'] == 'admin')


def _request(kind, url, pages=None, **options):
    """Only writes it down. The user sees it in the chat and confirms it"""
    chat_id, request_id = RequestModel.create(session['user_id'], kind, url, pages=pages, **options)
    return ok({'id': chat_id, 'request_id': request_id}, 202)


def _ask(chat_id=None):
    data = request.get_json(silent=True)
    text = data.get('question') if isinstance(data, dict) else None
    # Only what the user wrote gets here, never an answer or a page. It works while the agents are off
    wanted = read_request(text) if isinstance(text, str) else None
    if wanted:
        return _request(*wanted, chat_id=chat_id)
    question = check_question(text)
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
        'enabled': AgentModel.settings()[0]['enabled'], 'requests': RequestModel.offered(session['user_id'])}})


@chat_bp.route('/chats', methods=['POST'])
@login_required
def new_chat():
    """
    {"question": "..."} starts a chat. Follow it with GET /chats/<id>. "@scrape ADDRESS" and "@crawl ADDRESS" write a request
    down instead, and the answer has its request_id.
    """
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


@chat_bp.route('/chats/requests', methods=['POST'])
@login_required
def new_request():
    """
    The form: {"kind": "scrape" or "crawl", "url", "chat_id" or null, and for a crawl "max_pages", "max_depth"}.
    The button of an answer sends its "run_id" as well, and can only ask for a scrape.
    """
    data = {name: value for name, value in body().items() if value is not None}
    kind, url, chat_id, run_id = (data.pop(name, None) for name in ('kind', 'url', 'chat_id', 'run_id'))
    if kind not in ('scrape', 'crawl'):
        raise Invalid('kind must be scrape or crawl')
    if not isinstance(url, str) or not all(i is None or (type(i) is int and i > 0) for i in (chat_id, run_id)):
        raise Invalid('Give an address as text, and ids as numbers')
    if kind == 'scrape' and data:
        raise Invalid('A scrape saves one page, so it has no other options')
    numbers = checked(data, REQUEST_FIELDS) if data else {}
    return _request(kind, url.strip(), numbers.get('max_pages'), chat_id=chat_id, depth=numbers.get('max_depth'), run_id=run_id)


@chat_bp.route('/chats/requests/<int:request_id>/confirm', methods=['POST'])
@login_required
def confirm_request(request_id):
    """Answers with the request. If it was confirmed or cancelled before, only that"""
    RequestModel.confirm(session['user_id'], request_id)
    scrape_worker.wake()
    return ok(RequestModel.get(session['user_id'], request_id))


@chat_bp.route('/chats/requests/<int:request_id>/cancel', methods=['POST'])
@login_required
def cancel_request(request_id):
    """Answers with the request, which is not `cancelled` if its scrape had ended before"""
    stopped = RequestModel.cancel(session['user_id'], request_id)
    if stopped:
        scrape_worker.cancelled(stopped)
    return ok(RequestModel.get(session['user_id'], request_id))


@chat_bp.route('/chats/requests/seen', methods=['POST'])
@login_required
def requests_seen():
    """{"ids": [1, 2]}: decisions of an administrator that were shown"""
    ids = body().get('ids')
    if not isinstance(ids, list) or not 0 < len(ids) <= MAX_IDS or not all(type(i) is int for i in ids):
        raise Invalid(f'Give 1 to {MAX_IDS} request ids')
    RequestModel.mark_seen(session['user_id'], ids)
    return ok()
