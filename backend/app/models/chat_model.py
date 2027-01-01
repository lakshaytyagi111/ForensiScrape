import json

from app.db_pool import get_db_connection, transaction
from app.models.agent_model import without_removed
from app.models.limit_model import LimitModel
from app.models.removal_model import RemovalModel
from app.models.request_model import RequestModel
from app.models.settings_model import require_active

ACTIVE_PER_USER = 2  # not a setting: more would only wait, because one task runs at a time


class ChatRefused(Exception):
    """The question was not accepted. The message is shown to the user."""

    def __init__(self, message, status):
        super().__init__(message)
        self.status = status


class ChatModel:
    """Chats of one user with the investigator. Every method checks the owner; nobody else can read them."""

    @staticmethod
    def ask(user_id, question, chat_id=None, agent='investigator', data=None, subject=''):
        """
        Add a message, to a new chat if chat_id is None. Returns the chat id, or None if it is not the user's.
        data: what the agent needs besides the question.
        """
        with transaction() as conn, conn.cursor() as cursor:
            require_active(cursor, user_id)  # counts below stay right
            cursor.execute('SELECT enabled FROM agent_settings WHERE id = 1')
            if not cursor.fetchone()['enabled']:
                raise ChatRefused('The agents are switched off. An administrator can start them on the Agents page', 503)
            if chat_id is not None:
                cursor.execute('SELECT id FROM chats WHERE id = %s AND user_id = %s', (chat_id, user_id))
                if not cursor.fetchone():
                    return None
            cursor.execute(
                """SELECT COALESCE(SUM(status IN ('queued', 'running')), 0) AS active,
                          COALESCE(SUM(status IN ('queued', 'running') AND chat_id <=> %s), 0) AS here
                   FROM agent_runs WHERE requested_by = %s AND chat_id IS NOT NULL""", (chat_id, user_id))
            counts = cursor.fetchone()
            if counts['here'] and chat_id is not None:
                raise ChatRefused('Wait for the answer to your last question, or stop it', 409)
            if counts['active'] >= ACTIVE_PER_USER:
                raise ChatRefused('You have questions waiting in other chats already', 429)
            LimitModel.take_question(cursor, user_id)
            if chat_id is None:
                cursor.execute('INSERT INTO chats (user_id, title, created_at, updated_at) VALUES (%s, %s, NOW(), NOW())',
                               (user_id, ' '.join(question.split())[:80]))
                chat_id = cursor.lastrowid
            else:
                cursor.execute('UPDATE chats SET updated_at = NOW() WHERE id = %s', (chat_id,))
            cursor.execute("""INSERT INTO agent_runs (agent, subject, input, requested_by, chat_id, created_at)
                              VALUES (%s, %s, %s, %s, %s, NOW())""",
                           (agent, subject, json.dumps({**(data or {}), 'question': question}), user_id, chat_id))
            return chat_id

    @staticmethod
    def list(user_id):
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("""SELECT id, title, UNIX_TIMESTAMP(updated_at) AS updated_at FROM chats
                              WHERE user_id = %s ORDER BY updated_at DESC, id DESC LIMIT 100""", (user_id,))
            return list(cursor.fetchall())

    @staticmethod
    def get(user_id, chat_id):
        """The chat with its newest 100 questions and answers, and its requests. None if it is not the user's"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT id, title FROM chats WHERE id = %s AND user_id = %s', (chat_id, user_id))
            chat = cursor.fetchone()
            if not chat:
                return None
            cursor.execute(
                """SELECT id, agent, input, status, steps, output, error, UNIX_TIMESTAMP(created_at) AS created_at
                   FROM agent_runs WHERE chat_id = %s ORDER BY id DESC LIMIT 100""", (chat_id,))
            chat['turns'] = _turns(cursor)
            chat['requests'] = RequestModel.of_chat(cursor, user_id, chat_id)
            return chat

    @staticmethod
    def history(run):
        """The investigator's finished turns before this one, for the model, with the `pages` they used"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("""SELECT id, input, status, steps, output, error FROM agent_runs
                              WHERE chat_id = %s AND requested_by = %s AND id < %s AND status = 'answered' AND agent = 'investigator' ORDER BY id DESC LIMIT 4""",
                           (run['chat_id'], run['requested_by'], run['id']))
            turns = _turns(cursor)
            pages = RemovalModel.pages_of_runs(cursor, [turn['id'] for turn in turns])
            return [{**turn, 'pages': () if turn['removed'] else pages[turn['id']]} for turn in turns]

    @staticmethod
    def stop(user_id, chat_id):
        with get_db_connection() as conn, conn.cursor() as cursor:
            return cursor.execute(
                """UPDATE agent_runs SET status = 'cancelled', claim_token = NULL, finished_at = NOW()
                   WHERE chat_id = %s AND requested_by = %s AND status IN ('queued', 'running')""", (chat_id, user_id)) > 0

    @staticmethod
    def delete(user_id, chat_id):
        with transaction() as conn, conn.cursor() as cursor:
            if not cursor.execute('DELETE FROM chats WHERE id = %s AND user_id = %s', (chat_id, user_id)):
                return False
            cursor.execute('DELETE FROM agent_runs WHERE chat_id = %s', (chat_id,))
            return True


def _turns(cursor):
    """The rows just read, newest first, as turns in the order of the talk"""
    rows = list(reversed(cursor.fetchall()))
    removed = RemovalModel.affected_runs(cursor, [row['id'] for row in rows])
    for row in rows:
        row['question'] = json.loads(row.pop('input'))['question']
        for name in ('steps', 'output'):
            row[name] = json.loads(row[name]) if row[name] else None
        without_removed(row, removed)
    return rows
