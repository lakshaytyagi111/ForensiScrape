import json
import secrets

from app.agents.context import AgentFailed
from app.agents.registry import AGENTS
from app.db_pool import get_db_connection, retry_deadlocks, transaction
from app.models.log_model import LogModel
from app.models.removal_model import REMOVED, RemovalModel
from app.utils.blocklist import blocklist

LEASE_MINUTES = 10
MAX_ATTEMPTS = 2
MAX_WAITING = 200
STATUSES = ('queued', 'running', 'proposed', 'approved', 'rejected', 'failed', 'cancelled')


class AgentModel:
    """Queue, proposals and settings of the agents. The database row is the truth, as for scrapes."""

    # ---- used by the orchestrator ----

    @staticmethod
    def claim():
        """The next task, or None if there is none, the agents are off, or today's limit is reached"""
        with transaction() as conn, conn.cursor() as cursor:
            # Locks the row, so that the limit holds with several servers
            cursor.execute('SELECT *, runs_day <=> CURDATE() AS is_today FROM agent_settings WHERE id = 1 FOR UPDATE')
            settings = cursor.fetchone()
            if not settings['enabled']:
                return None
            full = bool(settings['is_today'] and settings['runs_today'] >= settings['max_runs_per_day'])
            cursor.execute("""UPDATE agent_runs SET status = 'failed', claim_token = NULL, finished_at = NOW(),
                                  error = 'Stopped twice without a result'
                              WHERE status = 'running' AND lease_until < NOW() AND attempts >= %s""", (MAX_ATTEMPTS,))
            # Somebody waits in a chat, so chats come first. They have their own daily limit
            cursor.execute(
                """SELECT * FROM agent_runs WHERE (status = 'queued' OR (status = 'running' AND lease_until < NOW()))
                     AND (chat_id IS NOT NULL OR NOT %s)
                   ORDER BY chat_id IS NULL, requested_by IS NULL, id LIMIT 1 FOR UPDATE""", (full,))
            run = cursor.fetchone()
            if not run:
                return None
            run.update(claim_token=secrets.token_hex(16), model=settings['model'], input=json.loads(run['input']))
            cursor.execute(
                """UPDATE agent_runs SET status = 'running', attempts = attempts + 1, claim_token = %s, model = %s,
                       lease_until = NOW() + INTERVAL %s MINUTE WHERE id = %s""",
                (run['claim_token'], run['model'], LEASE_MINUTES, run['id']))
            cursor.execute('DELETE FROM run_pages WHERE run_id = %s', (run['id'],))  # of an attempt that was interrupted
            if not run['chat_id']:
                cursor.execute('UPDATE agent_settings SET runs_today = IF(%s, runs_today, 0) + 1, runs_day = CURDATE() WHERE id = 1',
                               (settings['is_today'],))
            return run

    @staticmethod
    @retry_deadlocks
    def still_wanted(run, steps, pages=()):
        """
        Asked before every model call. Also extends the claim and saves the steps, so that a chat can show them, with the pages
        they came from. Raises AgentFailed if one of those was removed meanwhile.
        """
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute("""SELECT r.id FROM agent_runs r JOIN agent_settings s ON s.id = 1 AND s.enabled = 1
                              WHERE r.claim_token = %s AND r.status = 'running' FOR UPDATE""", (run['claim_token'],))
            if not cursor.fetchone():
                return False
            _add_pages(cursor, run['id'], pages)
            removed = RemovalModel.any_removed(cursor, pages, lock=True)
            cursor.execute('UPDATE agent_runs SET lease_until = NOW() + INTERVAL %s MINUTE, steps = %s WHERE id = %s',
                           (LEASE_MINUTES, json.dumps([] if removed else steps), run['id']))
        if removed:
            raise AgentFailed(REMOVED)
        return True

    @staticmethod
    @retry_deadlocks
    def finish(run, context, output=None, error=None):
        """Save the proposal or the reason why there is none. Ignored if the task was cancelled meanwhile."""
        days, steps, pages = AGENTS[run['agent']].keep_days, context.steps if context else [], context.used if context else ()
        with transaction() as conn, conn.cursor() as cursor:
            if not cursor.execute("SELECT id FROM agent_runs WHERE claim_token = %s AND status = 'running' FOR UPDATE", (run['claim_token'],)):
                return
            _add_pages(cursor, run['id'], pages)  # one removed from now on is found through this
            if RemovalModel.any_removed(cursor, pages, lock=True):
                output, error, steps = None, REMOVED, []
            cursor.execute(
                """UPDATE agent_runs SET status = %s, claim_token = NULL, lease_until = NULL, finished_at = NOW(),
                       output = %s, error = LEFT(%s, 500), steps = %s, tokens_in = %s, tokens_out = %s, prompt_version = %s,
                       expires_at = NOW() + INTERVAL %s DAY
                   WHERE claim_token = %s AND status = 'running'""",
                (('answered' if run['agent'] == 'investigator' else 'proposed') if output else 'failed', json.dumps(output) if output else None, error,
                 json.dumps(steps), context.tokens_in if context else 0,
                 context.tokens_out if context else 0, context.version if context else None, days, run['claim_token']))

    @staticmethod
    def put_back(run):
        """Not the task's fault (switched off, or no model): try again later. It does not count for today's limit."""
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT id FROM agent_settings WHERE id = 1 FOR UPDATE')  # the same order of locks as in claim()
            if (cursor.execute("""UPDATE agent_runs SET status = 'queued', attempts = GREATEST(attempts - 1, 0), claim_token = NULL,
                                  lease_until = NULL WHERE claim_token = %s AND status = 'running'""", (run['claim_token'],))
                    and not run['chat_id']):
                cursor.execute("""UPDATE agent_settings SET runs_today = runs_today - 1
                                  WHERE id = 1 AND runs_day = CURDATE() AND runs_today > 0""")

    @staticmethod
    def plan():
        """Queue what the settings allow. This is the whole orchestration: which agent works next is decided by code."""
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute("DELETE FROM agent_runs WHERE expires_at < NOW() AND status <> 'approved'")
            cursor.execute('SELECT enabled, auto_triage, auto_forums FROM agent_settings WHERE id = 1 FOR UPDATE')
            settings = cursor.fetchone()
            if not settings['enabled']:
                return 0
            planned = []
            if settings['auto_triage']:
                # Again once pages are saved, because the first time there was only a link text
                cursor.execute(
                    """SELECT s.id, s.host FROM crawl_sites s
                       WHERE s.status <> 'blocked' AND s.category IS NULL AND (s.link_text <> '' OR s.last_success_at IS NOT NULL)
                         AND NOT EXISTS (SELECT 1 FROM agent_runs r WHERE r.agent = 'triage' AND r.subject = s.host
                                         AND (r.status IN ('queued', 'running', 'proposed') OR s.last_success_at IS NULL
                                              OR r.created_at > s.last_success_at))
                       ORDER BY s.last_success_at IS NULL, s.linked_from DESC, s.id LIMIT 5""")
                planned += [('triage', r['host'], {'site_id': r['id']}) for r in cursor.fetchall()]
            if settings['auto_forums']:
                # A thread is needed, so wait until the crawler has several pages and nothing is left to fetch
                cursor.execute(
                    """SELECT s.host FROM crawl_sites s
                       WHERE s.category = 'forum' AND s.status IN ('approved', 'paused')
                         AND (SELECT COUNT(*) FROM crawl_pages p WHERE p.site_id = s.id AND p.status = 'done') >= 3
                         AND NOT EXISTS (SELECT 1 FROM crawl_pages p WHERE p.site_id = s.id AND p.status = 'queued')
                         AND NOT EXISTS (SELECT 1 FROM forum_maps m WHERE m.host = s.host)
                         AND NOT EXISTS (SELECT 1 FROM agent_runs r WHERE r.agent = 'forum_mapper' AND r.subject = s.host)
                       LIMIT 5""")
                planned += [('forum_mapper', r['host'], {'host': r['host']}) for r in cursor.fetchall()]
            for agent, subject, data in planned:
                AgentModel._insert(cursor, agent, subject, data, None)
            return len(planned)

    @staticmethod
    def _insert(cursor, agent, subject, data, user_id):
        cursor.execute('INSERT INTO agent_runs (agent, subject, input, requested_by, created_at) VALUES (%s, %s, %s, %s, NOW())',
                       (agent, subject, json.dumps(data), user_id))
        return cursor.lastrowid

    # ---- used by the admin panel ----

    @staticmethod
    def request(user_id, agent, data):
        """Queue a task for a person. Raises AgentFailed if the input cannot work."""
        if agent == 'investigator':
            raise AgentFailed('Ask the investigator in its chat')
        data, subject = AGENTS[agent].module.check_input(data)
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT id FROM agent_settings WHERE id = 1 FOR UPDATE')
            cursor.execute("SELECT COUNT(*) AS n, MAX(IF(agent = %s AND subject = %s, id, NULL)) AS same FROM agent_runs"
                           " WHERE chat_id IS NULL AND status IN ('queued', 'running')", (agent, subject))
            waiting = cursor.fetchone()
            if waiting['same']:
                return waiting['same']
            if waiting['n'] >= MAX_WAITING:
                raise AgentFailed('Too many tasks are waiting')
            run_id = AgentModel._insert(cursor, agent, subject, data, user_id)
            LogModel.add(cursor, user_id, 'agents', f'Requested task {run_id} ({agent})')
            return run_id

    @staticmethod
    def decide(user_id, run_id, approve, note):
        """Approve or reject a proposal, once. An approval does what the proposal's `action` says, in the same transaction."""
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT * FROM agent_runs WHERE id = %s AND status = 'proposed'"
                           ' AND (chat_id IS NULL OR requested_by = %s) FOR UPDATE', (run_id, user_id))
            run = cursor.fetchone()
            if not run:
                return False
            if approve:
                if RemovalModel.affected_runs(cursor, [run_id]):
                    raise AgentFailed(REMOVED + '. It can only be rejected')
                run.update(input=json.loads(run['input']), output=json.loads(run['output']))
                AGENTS[run['agent']].module.approve(cursor, user_id, run)
            cursor.execute('UPDATE agent_runs SET status = %s, decided_by = %s, decided_at = NOW(), decision_note = %s WHERE id = %s',
                           ('approved' if approve else 'rejected', user_id, note, run_id))
            # The number only: the subject of a task from a chat is private
            LogModel.add(cursor, user_id, 'agents', f"{'Approved' if approve else 'Rejected'} task {run_id} ({run['agent']})")
        blocklist.forget()  # the approval may have blocked a site
        return True

    @staticmethod
    def cancel(user_id, run_id):
        with transaction() as conn, conn.cursor() as cursor:
            if not cursor.execute("""UPDATE agent_runs SET status = 'cancelled', claim_token = NULL, finished_at = NOW()
                                     WHERE id = %s AND chat_id IS NULL AND status IN ('queued', 'running')""", (run_id,)):
                return False
            LogModel.add(cursor, user_id, 'agents', f'Cancelled task {run_id}')
            return True

    @staticmethod
    def count_proposals():
        """Those that the agents made by themselves and that wait for a decision. Proposals in a chat belong to that chat"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS n FROM agent_runs WHERE chat_id IS NULL AND status = 'proposed'")
            return cursor.fetchone()['n']

    @staticmethod
    def settings():
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("""SELECT enabled, auto_triage, auto_forums, model, max_runs_per_day,
                                     IF(runs_day <=> CURDATE(), runs_today, 0) AS runs_today FROM agent_settings WHERE id = 1""")
            row = cursor.fetchone()
            cursor.execute('SELECT status, COUNT(*) AS n FROM agent_runs WHERE chat_id IS NULL GROUP BY status')
            counts = {r['status']: r['n'] for r in cursor.fetchall()}
        for name in ('enabled', 'auto_triage', 'auto_forums'):
            row[name] = bool(row[name])
        return row, {s: counts.get(s, 0) for s in STATUSES}

    @staticmethod
    def update_settings(user_id, changes):
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute(f"UPDATE agent_settings SET {', '.join(f'{k} = %s' for k in changes)} WHERE id = 1", tuple(changes.values()))
            LogModel.add(cursor, user_id, 'agents', 'Changed settings: ' + ', '.join(f'{k} = {v}' for k, v in changes.items()))

    @staticmethod
    def list_runs(statuses, before, limit):
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT r.id, r.agent, r.subject, r.status, r.error, r.output, UNIX_TIMESTAMP(r.created_at) AS created_at,
                          UNIX_TIMESTAMP(r.expires_at) AS expires_at, COALESCE(u.username, 'orchestrator') AS requested_by
                   FROM agent_runs r LEFT JOIN users u ON u.id = r.requested_by
                   WHERE r.chat_id IS NULL AND r.status IN %s AND (%s IS NULL OR r.id < %s) ORDER BY r.id DESC LIMIT %s""",
                (statuses, before, before, limit))
            rows = list(cursor.fetchall())
            removed = RemovalModel.affected_runs(cursor, [row['id'] for row in rows])
        for row in rows:
            row['output'] = json.loads(row['output']) if row['output'] else None
            without_removed(row, removed)
        return rows

    @staticmethod
    def get_run(run_id, user_id):
        """One task. Those from a chat are only for the person who asked."""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """SELECT r.id, r.agent, r.subject, r.input, r.status, r.model, r.prompt_version, r.steps, r.tokens_in,
                          r.tokens_out, r.output, r.error, r.decision_note, d.username AS decided_by,
                          UNIX_TIMESTAMP(r.decided_at) AS decided_at, UNIX_TIMESTAMP(r.expires_at) AS expires_at
                   FROM agent_runs r LEFT JOIN users d ON d.id = r.decided_by 
                   WHERE r.id = %s AND (r.chat_id IS NULL OR r.requested_by = %s)""", (run_id, user_id))
            run = cursor.fetchone()
            removed = RemovalModel.affected_runs(cursor, [run_id])
        if run:
            for name in ('input', 'steps', 'output'):
                run[name] = json.loads(run[name]) if run[name] else None
            without_removed(run, removed)
        return run


def _add_pages(cursor, run_id, pages):
    cursor.executemany('INSERT IGNORE INTO run_pages (run_id, session_id) VALUES (%s, %s)', [(run_id, page) for page in sorted(pages)])


def without_removed(row, removed):
    """Nothing of an agent task whose id is in `removed` may be shown, except that it existed. Sets row['removed']"""
    row['removed'] = row['id'] in removed
    if row['removed']:
        row.update(output=None, error=REMOVED)
        if 'steps' in row:
            row['steps'] = []
