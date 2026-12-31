from app.db_pool import get_db_connection

AREAS = ('crawler', 'users', 'settings', 'agents', 'pages', 'cases')
WHO = "COALESCE(l.actor, IF(l.user_id IS NULL, 'crawler', 'deleted user'))"


class LogModel:
    """What administrators and the server changed. Never passwords, tokens, API keys, page titles or page text."""

    @staticmethod
    def add(cursor, user_id, area, action, actor=None):
        """Part of the transaction that makes the change. actor: a name for something that is not a user, such as `server`"""
        if actor is None and user_id is not None:
            # Not as a part of the INSERT: that would lock the user, after rows that must be locked later than users
            cursor.execute('SELECT username FROM users WHERE id = %s', (user_id,))
            actor = (cursor.fetchone() or {}).get('username')
        cursor.execute('INSERT INTO crawl_log (at, user_id, actor, area, action) VALUES (NOW(), %s, %s, %s, %s)',
                       (user_id, actor, area, action[:500]))

    @staticmethod
    def list(area=None, before=None, limit=50):
        with get_db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                f"""SELECT l.id, UNIX_TIMESTAMP(l.at) AS at, l.user_id, {WHO} AS who, l.area, l.action FROM crawl_log l
                    WHERE (%s IS NULL OR l.area = %s) AND (%s IS NULL OR l.id < %s) ORDER BY l.id DESC LIMIT %s""",
                (area, area, before, before, limit))
            return list(cursor.fetchall())
