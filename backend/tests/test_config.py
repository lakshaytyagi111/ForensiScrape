"""Settings of an installation with Docker: secrets in files, and one address from which the rest follows"""
import json
import os
import subprocess
import sys

import pytest

from app.config import secret, site_address
from tests.conftest import ROOT


def test_a_secret_can_be_in_a_file(tmp_path, monkeypatch):
    path = tmp_path / 'key'
    path.write_text('from the file\n')
    monkeypatch.delenv('SOME_KEY', raising=False)
    assert secret('SOME_KEY') is None
    monkeypatch.setenv('SOME_KEY_FILE', str(path))
    assert secret('SOME_KEY') == 'from the file'
    monkeypatch.setenv('SOME_KEY', 'from the variable')
    assert secret('SOME_KEY') == 'from the variable'


def test_an_unreadable_secret_stops_the_start(tmp_path, monkeypatch):
    monkeypatch.setenv('SOME_KEY_FILE', str(tmp_path / 'missing'))
    with pytest.raises(RuntimeError, match='SOME_KEY_FILE'):
        secret('SOME_KEY')


@pytest.mark.parametrize('value, result', [
    (None, None), ('', None), ('  ', None),
    ('http://localhost:8080', 'http://localhost:8080'), ('http://127.0.0.1', 'http://127.0.0.1'),
    ('https://Forensics.Example.org/', 'https://forensics.example.org'), ('https://10.0.0.5:8443', 'https://10.0.0.5:8443')])
def test_site_address(value, result):
    assert site_address(value) == result


@pytest.mark.parametrize('value', [
    'http://forensics.example.org', 'http://192.168.1.5:8080', 'http://localhost.evil.com', 'http://0.0.0.0:8080'])
def test_plain_http_only_on_this_computer(value):
    with pytest.raises(RuntimeError, match='use https://'):
        site_address(value)


@pytest.mark.parametrize('value', [
    'forensics.example.org', 'localhost:8080', 'https://', 'https://a.org/app', 'https://user@a.org', 'https://a.org:port', 'https://[',
    'ftp://a.org', 'https://a.org,https://b.org'])
def test_other_addresses_are_refused(value):
    with pytest.raises(RuntimeError, match='must look like'):
        site_address(value)


def settings(**env):
    """As a new process sees them. Empty values, so that a developer's .env cannot get in"""
    code = ('import json; from app.config import get_config; c = get_config();'
            'print(json.dumps([c.SESSION_COOKIE_SECURE, c.ALLOWED_ORIGINS, c.DEBUG]))')
    env = {**os.environ, 'ALLOWED_ORIGINS': '', 'SITE_ADDRESS': '', 'FLASK_ENV': 'production', **env}
    return json.loads(subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT, env=env, capture_output=True, check=True).stdout)


@pytest.mark.parametrize('env, expected', [
    ({}, [True, ['http://localhost:5173'], False]),
    ({'SITE_ADDRESS': 'http://localhost:8080'}, [False, ['http://localhost:8080'], False]),
    ({'SITE_ADDRESS': 'https://a.org'}, [True, ['https://a.org'], False]),
    ({'SITE_ADDRESS': 'https://a.org', 'ALLOWED_ORIGINS': 'https://b.org'}, [True, ['https://b.org'], False])])
def test_what_follows_from_the_address(env, expected):
    assert settings(**env) == expected
