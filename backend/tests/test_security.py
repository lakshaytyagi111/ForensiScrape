import os
import subprocess
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pymysql
import pytest
from dotenv import dotenv_values

from app.utils.rate_limiter import FailureLimiter
from tests.agent_helpers import save


@pytest.fixture
def anonymous(db):
    from app.run import app
    return app.test_client()


def login(client, password, username='user1', address='1.1.1.1'):
    return client.post('/login', json={'username': username, 'password': password},
                       headers={'X-Forwarded-For': address}).status_code


def test_password_guessing_is_blocked(anonymous):
    assert [login(anonymous, 'wrong') for _ in range(10)] == [401] * 10
    assert login(anonymous, 'password1') == 429
    assert login(anonymous, 'password1', address='2.2.2.2') == 200  # the owner is not locked out


def test_client_cannot_fake_its_address(anonymous):
    # Only the last entry comes from our own proxy; the client wrote the rest
    codes = [login(anonymous, 'wrong', address=f'9.9.9.{i}, 1.1.1.1') for i in range(11)]
    assert codes[-1] == 429


def test_success_clears_failures(anonymous):
    for _ in range(9):
        login(anonymous, 'wrong')
    assert login(anonymous, 'password1') == 200


@contextmanager
def broken_queries():
    """The connection is there but every query fails, as when the database restarts"""
    def execute(*_):
        raise pymysql.err.OperationalError(2013, 'Lost connection to MySQL server during query')
    with pytest.MonkeyPatch.context() as m:
        m.setattr(pymysql.cursors.DictCursor, 'execute', execute)
        yield


def test_database_errors_are_no_wrong_password(anonymous):
    with broken_queries():
        codes = [login(anonymous, 'password1') for _ in range(12)]
    assert codes == [503] * 12 and login(anonymous, 'password1') == 200  # no failed login was counted


def test_database_errors_do_not_log_out(client, db):
    db.execute('UPDATE users SET role_id = 2 WHERE id = 1')
    me = client()
    with broken_queries():
        codes = [me.get(path).status_code for path in ('/admin/stats', '/check-auth', '/profile')]
    assert codes == [503] * 3 and me.get('/admin/stats').status_code == 200


def test_limiter_expires_and_stays_small(monkeypatch):
    now = [0.0]
    monkeypatch.setattr('app.utils.rate_limiter.time.monotonic', lambda: now[0])
    limiter = FailureLimiter(max_failures=2, window_seconds=10, max_keys=5)
    limiter.add_failure('a')
    limiter.add_failure('a')
    assert limiter.is_blocked('a')
    now[0] = 11
    assert not limiter.is_blocked('a')
    for i in range(50):
        limiter.add_failure(i)
    assert len(limiter._failures) == 5


@pytest.mark.parametrize('origin, code', [
    ('https://evil.test', 403), ('null', 403), ('http://localhost:5173', 201), ('http://localhost', 201), (None, 201),
])
def test_writes_from_other_sites_are_refused(client, origin, code):
    assert client().post('/api-key', headers={'Origin': origin} if origin else {}).status_code == code


def test_admin_stats_need_the_admin_role(client, anonymous, db):
    assert anonymous.get('/admin/stats').status_code == 401
    me = client()
    assert me.get('/admin/stats').status_code == 403
    db.execute('UPDATE users SET role_id = 2 WHERE id = 1')
    me.post('/scrap/jobs', json={'url': 'http://a.test', 'api_key_key': 'key1'})
    stats = me.get('/admin/stats').json['data']
    assert stats['queued'] == 1 and stats['failed_24h'] == 0
    db.execute('UPDATE users SET is_active = 0 WHERE id = 1')
    assert me.get('/admin/stats').status_code == 401


def test_api_keys_are_not_logged(db, capsys, caplog):
    from app.models.api_model import ApiModel
    with broken_queries():
        assert ApiModel.delete_api_key('secretkey') is False
    out = capsys.readouterr()
    assert 'secretkey' not in out.out + out.err + caplog.text and 'revoking' in out.out + caplog.text


def test_times_are_sent_with_their_offset(client, db):
    me, now = client(), datetime.now(timezone.utc)
    me.post('/api-key')
    data = me.get('/api_keys').json['data']
    newest = max(data['api_keys'], key=lambda k: k['id'])
    for value, expected in ((data['now'], now), (newest['created_at'], now), (newest['expires_at'], now + timedelta(days=30))):
        # The format of JavaScript, with the offset of the server's clock
        assert abs(datetime.fromisoformat(value) - expected) < timedelta(seconds=30), value
        assert datetime.fromisoformat(value).utcoffset() == expected.astimezone().utcoffset()


def test_capture_time_stays_utc(client, db):
    session_id = save('http://a.test/', '<title>x</title>')
    data = client().get(f'/scrap/my-scraps/{session_id}/http://a.test/').json['data']
    saved, captured = data['session_data']['scraped_at'], data['capture']['fetched_at']
    assert captured.endswith('Z')
    assert abs(datetime.fromisoformat(saved) - datetime.fromisoformat(captured)) < timedelta(seconds=30)
    assert abs(datetime.fromisoformat(captured) - datetime.now(timezone.utc)) < timedelta(seconds=30)


def test_strange_times_can_be_sent():
    from app.run import app
    with app.app_context():
        assert app.json.dumps(datetime(9999, 12, 31)) == '"9999-12-31T00:00:00.000"'  # Windows cannot convert it
        assert app.json.dumps(datetime(2026, 1, 2, 3, 4, 5, 678901, timezone.utc)) == '"2026-01-02T03:04:05.678+00:00"'


def test_settings(client, db):
    db.execute("INSERT INTO user_settings VALUES (1, 'light', 'en', 1, NOW(), NOW())")
    me = client()
    assert me.put('/settings', json={'theme': 'dark', 'notifications_enabled': False}).status_code == 200
    assert me.get('/settings').json == {'theme': 'dark', 'language': 'en', 'notifications_enabled': False}
    for bad in ({'user_id': 2}, {'theme': 5}, {'theme': 'x' * 99}, {}, [], {'theme = 1, user_id': 'x'}):
        assert me.put('/settings', json=bad).status_code == 400


def test_session_cookie_flags(anonymous):
    response = anonymous.post('/login', json={'username': 'user1', 'password': 'password1'})
    cookie = response.headers['Set-Cookie']
    assert 'HttpOnly' in cookie and 'SameSite=Lax' in cookie


def test_interrupted_migration_can_run_again(db, tmp_path):
    from app.migrate import migrate
    (tmp_path / '900_x.sql').write_text('CREATE TABLE IF NOT EXISTS t900 (a INT); BROKEN;')
    with pytest.raises(Exception):
        migrate(tmp_path)
    (tmp_path / '900_x.sql').write_text('CREATE TABLE IF NOT EXISTS t900 (a INT); -- note; with semicolon\nINSERT INTO t900 VALUES (1);')
    assert migrate(tmp_path) == ['900_x.sql'] and migrate(tmp_path) == []


def test_check_auth_uses_the_current_role(client, db, monkeypatch):
    me = client()
    assert me.get('/check-auth').json['user']['role'] == 'user'
    db.execute('UPDATE users SET role_id = 2 WHERE id = 1')
    assert me.get('/check-auth').json['user']['role'] == 'admin'
    db.execute('UPDATE users SET is_active = 0 WHERE id = 1')
    assert me.get('/check-auth').json['authenticated'] is False


def test_migration_that_adds_a_column_can_run_again(db, tmp_path):
    from app.migrate import migrate
    (tmp_path / '901_x.sql').write_text('CREATE TABLE IF NOT EXISTS t901 (a INT); ALTER TABLE t901 ADD COLUMN b INT;')
    assert migrate(tmp_path) == ['901_x.sql']
    db.execute("DELETE FROM schema_migrations WHERE name = '901_x.sql'")  # as if it stopped before being recorded
    assert migrate(tmp_path) == ['901_x.sql']


def test_example_settings_can_be_used():
    backend = Path(__file__).resolve().parents[1]
    example = dotenv_values(backend / '.env.example')

    def start(**filled_in):
        code = 'from app.config import get_config, validate_secret_key as v; c = get_config(); v(c.SECRET_KEY); print(c.DB_PORT)'
        return subprocess.run([sys.executable, '-B', '-c', code], cwd=backend, env={**os.environ, **example, **filled_in},
                              capture_output=True, text=True)

    assert start(SECRET_KEY='k' * 64).stdout.strip() == '3306'
    # An example must never work as a real key
    assert 'SECRET_KEY must be set' in start().stderr
    assert not any(example[name] for name in ('SECRET_KEY', 'DB_PASSWORD', 'GENAI_MASTER_KEY', 'GENAI_SALT'))
