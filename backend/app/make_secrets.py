"""
Makes the passwords and keys of an installation with Docker, once. The service `init` runs it before every start:

    python -m app.make_secrets

/secrets is for the backend. /db_secrets is for the database, with the password of its root user, which the backend
never sees. A file that exists is never replaced, and no value is ever printed.
"""
import os
import secrets
import sys
from pathlib import Path

APP_USER = 10001  # see backend/Dockerfile
FOR_APP = ('secret_key', 'db_password', 'genai_master_key', 'genai_salt')
FOR_DATABASE = ('db_password', 'db_root_password')

LOST = '''The database exists, but these passwords or keys are missing: {}
New ones would not open it, so nothing was changed. Restore them from a backup:

    docker compose run --rm --no-deps restore --secrets NAME_OF_THE_BACKUP

Only if you do not need the old data: docker compose down, then docker volume rm forensiscrape_db_data'''


class SecretsLost(Exception):
    pass


def _write_once(path, value, owner):
    """Create the file with its whole content, or leave the one that is there. Safe if two run at the same time."""
    new = path.with_name(f'.{path.name}-{secrets.token_hex(8)}')
    try:
        with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as file:
            file.write(value)
            file.flush()
            os.fsync(file.fileno())  # the database must never reach the disk before its password
        _protect(new, owner, 0o400)
        try:
            os.link(new, path)  # unlike a rename, this fails if the name is taken
            return True
        except FileExistsError:
            return False
    finally:
        new.unlink(missing_ok=True)


def _protect(path, owner, mode):
    os.chmod(path, mode)
    if hasattr(os, 'chown'):
        os.chown(path, owner, owner)


def make(app=Path('/secrets'), database=Path('/db_secrets'), data=Path('/db_data')):
    """Returns the names of the files made now"""
    # Before looking for the files: a database seen here was started with files that are complete
    has_database = any(entry.name != 'lost+found' for entry in data.iterdir())
    wanted = [app / name for name in FOR_APP] + [database / name for name in FOR_DATABASE]
    missing = [path for path in wanted if not path.exists()]
    if missing and has_database:
        raise SecretsLost(LOST.format(', '.join(f'{path.parent.name}/{path.name}' for path in missing)))

    new = {name: secrets.token_hex(32) for name in FOR_APP}
    copy = database / 'db_password'
    if copy.exists():
        new['db_password'] = copy.read_text()  # left from a database that was removed
    made = [name for name in FOR_APP if _write_once(app / name, new[name], APP_USER)]
    # Read again: if two run at the same time, the first one decides
    for name, value in (('db_password', (app / 'db_password').read_text()), ('db_root_password', secrets.token_hex(32))):
        if _write_once(database / name, value, 0):
            made.append(f'{name} (database)')
    _protect(app, APP_USER, 0o500)
    _protect(database, 0, 0o500)
    return made


if __name__ == '__main__':
    try:
        print('Made:', ', '.join(make()) or 'nothing, everything is there')
    except (SecretsLost, OSError) as e:
        sys.exit(str(e))
