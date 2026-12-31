from flask import Blueprint, jsonify, request, session

from app.agents import model
from app.agents.context import AgentFailed, instructions
from app.agents.registry import AGENTS
from app.middlewares.auth_required import admin_required
from app.models.agent_model import STATUSES, AgentModel
from app.routes.admin_routes import Invalid, body, checked, invalid, ok
from app.services.orchestrator import orchestrator

agent_bp = Blueprint('agents', __name__)
agent_bp.register_error_handler(Invalid, invalid)
agent_bp.register_error_handler(AgentFailed, invalid)

SETTINGS_FIELDS = {'enabled': bool, 'auto_triage': bool, 'auto_forums': bool, 'model': 190, 'max_runs_per_day': (1, 10000)}


@agent_bp.route('/admin/agents')
@admin_required
def overview():
    settings, counts = AgentModel.settings()
    models, problem = [], orchestrator.problem
    try:
        models = model.local_models()
        if settings['model'] not in models:
            problem = f"The model {settings['model']} is not installed on this computer"
    except (model.ModelUnavailable, model.ModelRefused) as e:
        problem = str(e)
    return ok({'settings': settings, 'counts': counts, 'models': models, 'problem': problem})


@agent_bp.route('/admin/agents', methods=['PUT'])
@admin_required
def settings():
    changes = checked(body(), SETTINGS_FIELDS)
    if 'model' in changes:
        try:
            known = model.local_models()
        except (model.ModelUnavailable, model.ModelRefused) as e:
            raise Invalid(str(e)) from e
        if changes['model'] not in known:
            raise Invalid('This model is not installed on this computer')
    AgentModel.update_settings(session['user_id'], changes)
    return overview()


@agent_bp.route('/admin/agents/descriptions')
@admin_required
def descriptions():
    """What each agent is told and what it may do"""
    return ok([{'name': a.name, 'skills': a.skills, 'may': a.may, 'may_not': a.may_not, 'max_calls': a.max_calls,
                'max_minutes': a.max_seconds // 60, 'keep_days': a.keep_days,
                'instructions': instructions(a.name, a.skills)} for a in AGENTS.values()])


@agent_bp.route('/admin/agents/runs')
@admin_required
def runs():
    wanted = request.args.get('status', 'proposed').split(',')
    if not all(s in STATUSES for s in wanted):
        raise Invalid('Unknown status')
    rows = AgentModel.list_runs(wanted, request.args.get('before', type=int), 31)
    return ok({'runs': rows[:30], 'more': len(rows) > 30})


@agent_bp.route('/admin/agents/runs', methods=['POST'])
@admin_required
def request_run():
    """{"agent": "triage", "input": {"site_id": 1}}"""
    data = body()
    if data.get('agent') not in AGENTS or not isinstance(data.get('input'), dict):
        raise Invalid('Give a known agent and its input')
    return ok({'id': AgentModel.request(session['user_id'], data['agent'], data['input'])}, 201)


@agent_bp.route('/admin/agents/runs/<int:run_id>')
@admin_required
def one_run(run_id):
    run = AgentModel.get_run(run_id, session['user_id'])
    if not run:
        return jsonify({'success': False, 'error': 'Task not found'}), 404
    preview = getattr(AGENTS[run['agent']].module, 'preview', None)
    run['preview'] = preview(run) if preview and run['output'] else None
    return ok(run)


@agent_bp.route('/admin/agents/runs/<int:run_id>/decision', methods=['POST'])
@admin_required
def decision(run_id):
    """{"approve": true, "note": "..."}"""
    data = body()
    note = data.get('note') or ''
    if type(data.get('approve')) is not bool or not isinstance(note, str) or len(note) > 500:
        raise Invalid('approve must be true or false, note a text of up to 500 characters')
    if not AgentModel.decide(session['user_id'], run_id, data['approve'], note):
        return jsonify({'success': False, 'error': 'This proposal was decided already or does not exist'}), 409
    return ok()


@agent_bp.route('/admin/agents/runs/<int:run_id>/cancel', methods=['POST'])
@admin_required
def cancel(run_id):
    if not AgentModel.cancel(session['user_id'], run_id):
        return jsonify({'success': False, 'error': 'This task is finished already'}), 409
    return ok()
