"""Passwords and keys of an installation with Docker. Nothing here needs Docker or a database."""
import os
import stat
import threading

import pytest

from app import make_secrets
from app.make_secrets import FOR_APP, FOR_DATABASE, SecretsLost


@pytest.fixture
def volumes(tmp_path, monkeypatch):
    """The three folders, and who got which file. Changing the owner needs root, so it is only recorded"""
    protected = {}
    monkeypatch.setattr(make_secrets, '_protect', lambda path, owner, mode: protected.__setitem__(path.name.split('-')[0], (owner, mode)))
    folders = [tmp_path / name for name in ('secrets', 'db_secrets', 'db_data')]
    for folder in folders:
        folder.mkdir()
    folders[2].joinpath('lost+found').mkdir()  # an empty disk of its own has this
    return folders, protected


def content(folders):
    return {f'{folder.name}/{path.name}': path.read_text() for folder in folders[:2] for path in folder.iterdir()}


def test_everything_is_made_once(volumes):
    folders, protected = volumes
    assert len(make_secrets.make(*folders)) == 6
    first = content(folders)
    assert set(first) == {f'secrets/{name}' for name in FOR_APP} | {f'db_secrets/{name}' for name in FOR_DATABASE}
    assert all(len(value) == 64 for value in first.values())
    assert first['secrets/db_password'] == first['db_secrets/db_password']
    assert len(set(first.values())) == 5
    assert protected['.secret_key'] == (make_secrets.APP_USER, 0o400)
    assert protected['.db_root_password'] == (0, 0o400)
    assert protected['secrets'] == (make_secrets.APP_USER, 0o500)
    assert protected['db_secrets'] == (0, 0o500)

    (folders[2] / 'ibdata1').touch()  # the database has started since
    assert make_secrets.make(*folders) == []
    assert content(folders) == first


@pytest.mark.parametrize('lost', [f'secrets/{name}' for name in FOR_APP] + [f'db_secrets/{name}' for name in FOR_DATABASE])
def test_a_lost_secret_beside_a_database_stops(volumes, tmp_path, lost):
    folders, _ = volumes
    make_secrets.make(*folders)
    (folders[2] / 'ibdata1').touch()
    (tmp_path / lost).unlink()
    before = content(folders)
    with pytest.raises(SecretsLost) as e:
        make_secrets.make(*folders)
    assert lost in str(e.value) and 'restore --secrets' in str(e.value)
    assert not any(value in str(e.value) for value in before.values())
    assert content(folders) == before


def test_a_missing_volume_is_not_an_empty_database(volumes, tmp_path):
    folders, _ = volumes
    with pytest.raises(FileNotFoundError):
        make_secrets.make(folders[0], folders[1], tmp_path / 'not mounted')
    assert content(folders) == {}


def test_a_start_that_was_cut_off_is_completed(volumes):
    folders, _ = volumes
    (folders[0] / 'secret_key').write_text('kept')
    (folders[1] / 'db_password').write_text('kept too')
    make_secrets.make(*folders)
    now = content(folders)
    assert now['secrets/secret_key'] == 'kept'
    assert now['secrets/db_password'] == now['db_secrets/db_password'] == 'kept too'
    assert len(now) == 6


def test_simultaneous_starts_agree(volumes):
    folders, _ = volumes
    go, seen, problems = threading.Barrier(8), [], []

    def start():
        go.wait()
        try:
            make_secrets.make(*folders)
            seen.append((folders[1] / 'db_password').read_text())
        except Exception as e:
            problems.append(e)
    threads = [threading.Thread(target=start) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert problems == []
    now = content(folders)
    assert set(seen) == {now['secrets/db_password']}
    assert len(now) == 6  # and no unfinished files


def test_nothing_unfinished_is_left_after_an_error(volumes, monkeypatch):
    folders, _ = volumes

    def full(fd):
        raise OSError('disk full')
    monkeypatch.setattr(os, 'fsync', full)
    with pytest.raises(OSError):
        make_secrets.make(*folders)
    assert content(folders) == {}


@pytest.mark.skipif(os.name == 'nt', reason='Windows has no such modes')
def test_only_the_owner_can_read(tmp_path, monkeypatch):
    monkeypatch.setattr(os, 'chown', lambda *args: None)
    path = tmp_path / 'key'
    assert make_secrets._write_once(path, 'x', 0)
    assert stat.S_IMODE(path.stat().st_mode) == 0o400
    assert not make_secrets._write_once(path, 'y', 0)
    assert path.read_text() == 'x'
