import hashlib
import json

from app.agents.guard import is_quote
from app.agents.library import Library, like
from app.agents.pages import in_thread, query, text_of
from app.db_pool import get_db_connection, retry_deadlocks, transaction
from app.models.log_model import LogModel
from app.models.removal_model import REMOVED, RemovalModel
from app.models.settings_model import admin_transaction, require_active
from app.models.site_model import SiteModel

MAX_CASES = 200  # per user
MAX_ITEMS = 500  # per case


class CaseRefused(Exception):
    """The message is shown to the user"""


class CaseOnHold(CaseRefused):
    def __init__(self):
        super().__init__('This case is on hold. Nothing in it can be changed or deleted until an administrator lifts the hold')


def _check_hold(cursor, user_id, case_id):
    """Lock the case for a change, so that a hold cannot be set meanwhile. False if it is not the user's"""
    cursor.execute('SELECT hold_at FROM cases WHERE id = %s AND user_id = %s FOR UPDATE', (case_id, user_id))
    case = cursor.fetchone()
    if case and case['hold_at']:
        raise CaseOnHold()
    return case is not None


class CaseModel:
    """Collected evidence of one user. Every method checks the owner; nobody else can read a case."""

    @staticmethod
    def create(user_id, title):
        with transaction() as conn, conn.cursor() as cursor:
            require_active(cursor, user_id)
            cursor.execute('SELECT COUNT(*) AS n FROM cases WHERE user_id = %s', (user_id,))
            if cursor.fetchone()['n'] >= MAX_CASES:
                raise CaseRefused(f'You can have {MAX_CASES} cases')
            cursor.execute("INSERT INTO cases (user_id, title, notes, created_at, updated_at) VALUES (%s, %s, '', NOW(), NOW())", (user_id, title))
            return cursor.lastrowid

    @staticmethod
    def list(user_id):
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("""SELECT c.id, c.title, c.closed, UNIX_TIMESTAMP(c.updated_at) AS updated_at, UNIX_TIMESTAMP(c.hold_at) AS hold_at,
                                     (SELECT COUNT(*) FROM case_items i WHERE i.case_id = c.id) AS items
                              FROM cases c WHERE c.user_id = %s ORDER BY c.closed, c.updated_at DESC, c.id DESC""", (user_id,))
            return [{**row, 'closed': bool(row['closed'])} for row in cursor.fetchall()]

    @staticmethod
    def get(user_id, case_id):
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("""SELECT c.id, c.title, c.notes, c.closed, UNIX_TIMESTAMP(c.created_at) AS created_at, UNIX_TIMESTAMP(c.hold_at) AS hold_at,
                                     h.username AS hold_by
                              FROM cases c LEFT JOIN users h ON h.id = c.hold_by WHERE c.id = %s AND c.user_id = %s""", (case_id, user_id))
            case = cursor.fetchone()
            if not case:
                return None
            cursor.execute("""SELECT id, kind, content, UNIX_TIMESTAMP(created_at) AS created_at FROM case_items
                              WHERE case_id = %s ORDER BY id""", (case_id,))
            items = [{**row, 'content': json.loads(row['content'])} for row in cursor.fetchall()]
            removed = RemovalModel.affected_items(cursor, [item['id'] for item in items])
        items = [{**item, 'kind': 'removed', 'content': {'text': REMOVED}} if item['id'] in removed and item['kind'] != 'removed' else item
                 for item in items]  # one of the kind `removed` says itself that its page was deleted
        return {**case, 'closed': bool(case['closed']), 'items': items}

    @staticmethod
    @retry_deadlocks
    def change(user_id, case_id, changes):
        """A case on hold can only be closed and opened"""
        with transaction() as conn, conn.cursor() as cursor:
            if changes.keys() - {'closed'} and not _check_hold(cursor, user_id, case_id):
                return False
            return cursor.execute(f"UPDATE cases SET {', '.join(f'{k} = %s' for k in changes)}, updated_at = NOW() WHERE id = %s AND user_id = %s",
                                  (*changes.values(), case_id, user_id)) > 0

    @staticmethod
    @retry_deadlocks
    def delete(user_id, case_id):
        with transaction() as conn, conn.cursor() as cursor:
            return _check_hold(cursor, user_id, case_id) and cursor.execute('DELETE FROM cases WHERE id = %s', (case_id,)) > 0

    @staticmethod
    @retry_deadlocks
    def hold(user_id, case_id):
        """By the owner, who cannot lift it. A page of the case that is being deleted at this moment is gone before, or stays"""
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT user_id, hold_at FROM cases WHERE id = %s FOR UPDATE', (case_id,))
            case = cursor.fetchone()
            if not case or case['user_id'] != user_id:
                return False
            _set_hold(cursor, user_id, case_id, case, True)
            return True

    @staticmethod
    @retry_deadlocks
    def hold_by_admin(actor, case_id, on):
        with admin_transaction(actor) as (cursor, _):
            cursor.execute('SELECT hold_at FROM cases WHERE id = %s FOR UPDATE', (case_id,))
            case = cursor.fetchone()
            if not case:
                return False
            _set_hold(cursor, actor['id'], case_id, case, on)
            return True

    @staticmethod
    def list_for_admins(held, offset, limit, search=''):
        """Never a title or what is in it: only its owner may read a case. held: only those on hold. search: a number, or the start of an owner's name"""
        where, params = ['c.hold_at IS NOT NULL'] if held else [], []
        if search:
            where.append('(c.id = %s OR u.username LIKE %s)')
            params += [int(search) if search.isascii() and search.isdigit() else 0, like(search)[1:]]
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                f"""SELECT c.id, u.username AS owner, UNIX_TIMESTAMP(c.created_at) AS created_at, UNIX_TIMESTAMP(c.hold_at) AS hold_at,
                           h.username AS hold_by
                    FROM cases c LEFT JOIN users u ON u.id = c.user_id LEFT JOIN users h ON h.id = c.hold_by
                    {'WHERE ' + ' AND '.join(where) if where else ''} ORDER BY c.id DESC LIMIT %s OFFSET %s""", (*params, limit, offset))
            return list(cursor.fetchall())

    @staticmethod
    def using(user_id, session_id):
        """[{id, title}] of this user's cases with an entry that uses the page"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("""SELECT DISTINCT c.id, c.title FROM case_item_pages p JOIN case_items i ON i.id = p.item_id JOIN cases c ON c.id = i.case_id
                              WHERE p.session_id = %s AND c.user_id = %s ORDER BY c.id DESC""", (session_id, user_id))
            return list(cursor.fetchall())

    @staticmethod
    @retry_deadlocks
    def add(user_id, case_id, run_id=None, session_id=None, note=None):
        """
        Add an answer from the user's chats, one of their pages, or a note. The content is read here and
        not taken from the browser, so that a case holds what was really saved. Returns False if anything is not theirs.
        """
        pages = set()  # if one of them is removed, the entry is not shown
        if run_id is not None:
            kind, (content, pages) = 'answer', CaseModel._answer(user_id, run_id)
        elif session_id is not None:
            kind, content, pages = 'page', evidence(Library(user_id), [session_id]).get(str(session_id)), {session_id}
        else:
            kind, content = 'note', {'text': note}
        if not content:
            return False
        with transaction() as conn, conn.cursor() as cursor:
            cursor.execute('SELECT closed FROM cases WHERE id = %s AND user_id = %s FOR UPDATE', (case_id, user_id))
            case = cursor.fetchone()
            if not case:
                return False
            if case['closed']:
                raise CaseRefused('This case is closed. Open it again first')
            cursor.execute('SELECT COUNT(*) AS n FROM case_items WHERE case_id = %s', (case_id,))
            if cursor.fetchone()['n'] >= MAX_ITEMS:
                raise CaseRefused(f'A case can hold {MAX_ITEMS} entries')
            if RemovalModel.any_removed(cursor, pages, lock=True):
                return False  # removed since it was read above
            # Saving the same thing twice keeps the first copy
            if cursor.execute("""INSERT IGNORE INTO case_items (case_id, run_id, session_id, kind, content, created_at)
                                 VALUES (%s, %s, %s, %s, %s, NOW())""", (case_id, run_id, session_id, kind, json.dumps(content))):
                item_id = cursor.lastrowid
                cursor.executemany('INSERT INTO case_item_pages (item_id, session_id) VALUES (%s, %s)', [(item_id, p) for p in sorted(pages)])
            cursor.execute('UPDATE cases SET updated_at = NOW() WHERE id = %s', (case_id,))
        return True

    @staticmethod
    def _answer(user_id, run_id):
        """(content, pages it depends on), or (None, None)"""
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute("""SELECT input, output, model, prompt_version, steps FROM agent_runs
                              WHERE id = %s AND requested_by = %s AND chat_id IS NOT NULL AND status = 'answered'""", (run_id, user_id))
            run = cursor.fetchone()
            if not run or RemovalModel.affected_runs(cursor, [run_id]):
                return None, None
            used = set(RemovalModel.pages_of_runs(cursor, [run_id])[run_id])
        output = json.loads(run['output'])
        findings = [{k: f.get(k) for k in ('claim', 'source', 'quote', 'url', 'title')} for f in output['findings']]
        sources = {int(f['source']) for f in findings if f['source'].isdigit()}
        return {'question': json.loads(run['input'])['question'], 'answer': output['answer'], 'not_found': output['not_found'],
                'findings': findings, 'warnings': output.get('warnings', []), 'steps': json.loads(run['steps'] or '[]'),
                'model': run['model'], 'prompt_version': run['prompt_version'],
                'pages': evidence(Library(user_id), sources)}, used | sources

    @staticmethod
    @retry_deadlocks
    def remove_item(user_id, case_id, item_id):
        with transaction() as conn, conn.cursor() as cursor:
            return _check_hold(cursor, user_id, case_id) and cursor.execute(
                'DELETE FROM case_items WHERE id = %s AND case_id = %s', (item_id, case_id)) > 0

    @staticmethod
    def verify(user_id, case):
        """
        Check the evidence of a case against the saved pages again:
        {page id: {hash_ok, copy_ok, saved_sha256, removed_data, quotes: {quote: found?}}}
        """
        library, quotes = Library(user_id), {}
        for item in case['items']:
            if item['kind'] == 'page':
                quotes.setdefault(item['content']['session_id'], set())
            for f in item['content'].get('findings', ()):
                if f['source'].isdigit():
                    quotes.setdefault(int(f['source']), set()).add(f['quote'])
        result = {}
        for session_id, wanted in quotes.items():
            loaded = library.load(session_id)
            text = text_of(loaded[1]) if loaded else ''
            result[session_id] = {**_hash_matches(library, session_id),
                                  'quotes': in_thread(lambda: {q: is_quote(q, text) for q in wanted})}
        return result


def _set_hold(cursor, user_id, case_id, case, on):
    if bool(case['hold_at']) == on:
        return  # keeps the first date
    cursor.execute('UPDATE cases SET hold_at = IF(%s, NOW(), NULL), hold_by = IF(%s, %s, NULL) WHERE id = %s', (on, on, user_id, case_id))
    LogModel.add(cursor, user_id, 'cases', f"{'Put case' if on else 'Lifted the hold of case'} {case_id}{' on hold' if on else ''}")


def evidence(library, ids):
    """{page id: where, when and exactly what was received}, for pages of this library"""
    result = {}
    for i in dict.fromkeys(ids):
        page, capture = library.pages.get(i), library.capture(i)
        if page:
            result[str(i)] = {'session_id': i, 'url': page['final_url'], 'title': page['title'], 'status_code': page['status_code'],
                              'fetched_at': capture['fetched_at'].isoformat() + 'Z' if capture else None,
                              'sha256': capture['body_sha256'] if capture else None}
    return result


def _hash_matches(library, session_id):
    """
    hash_ok: is the saved page still byte for byte what was received? copy_ok: if it was not saved byte for byte, is it
    still the text that was saved? None if that cannot be told.
    """
    result = {'hash_ok': None, 'copy_ok': None, 'saved_sha256': None, 'removed_data': 0}
    if session_id not in library.ids:
        return result
    rows = query("""SELECT s.soup_data, c.body_sha256, c.charset, c.is_exact, c.saved_sha256, c.removed_data FROM visible_sessions s
                    JOIN page_captures c ON c.session_id = s.id WHERE s.id = %s""", (session_id,))
    if not rows:
        return result
    row = rows[0]
    result |= {'saved_sha256': row['saved_sha256'], 'removed_data': row['removed_data']}
    if not row['soup_data'] or not (row['is_exact'] or row['saved_sha256']):
        return result
    name, charset, expected = ('hash_ok', row['charset'], row['body_sha256']) if row['is_exact'] else ('copy_ok', 'utf-8', row['saved_sha256'])
    try:
        result[name] = in_thread(lambda: hashlib.sha256(
            SiteModel.decompress_html(row['soup_data']).encode(charset, 'replace')).hexdigest()) == expected
    except (OSError, ValueError, EOFError):
        result[name] = False
    return result
