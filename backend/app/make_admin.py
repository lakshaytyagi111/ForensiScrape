"""
Administrators, on the server. The first one can only be made here, never through the web.

    python -m app.make_admin NAME            give NAME the admin role; a new name gets an account and a setup link
    python -m app.make_admin --link NAME     a new setup link, for example for a forgotten password
    python -m app.make_admin --remove NAME   take the admin role
    python -m app.make_admin --if-empty      a setup link for the first administrator, only while nobody can log in

A link is the only thing printed to standard output, as SETUP_LINK=... It works once, for 72 hours: do not save it.
Exit codes: 0 done or nothing to do, 1 refused, 3 the database is not ready yet, try again.
"""
import sys

import pymysql

from app.config import Config
from app.errors import DatabaseUnavailable
from app.migrate import pending
from app.models.account_model import AccountModel
from app.models.settings_model import Refused

DONE, REFUSED, NOT_READY = 0, 1, 3


def _run(args):
    """Returns the token of a new link, or None"""
    if args == ['--if-empty']:
        return AccountModel.server_first_admin()
    if len(args) == 2 and args[0] == '--link':
        return AccountModel.server_link(args[1])
    if len(args) == 2 and args[0] == '--remove':
        return AccountModel.server_remove(args[1])
    if len(args) == 1 and not args[0].startswith('-'):
        return AccountModel.server_make_admin(args[0])
    raise Refused(__doc__)


def main(args):
    try:
        if pending():
            print('The tables are not up to date yet. Start the app, or run: python -m app.migrate', file=sys.stderr)
            return NOT_READY
        token = _run(args)
    except Refused as e:
        print(e, file=sys.stderr)
        return REFUSED
    except (DatabaseUnavailable, pymysql.err.OperationalError, pymysql.err.InterfaceError) as e:
        print(f'The database is not available: {e}', file=sys.stderr)
        return NOT_READY
    if token:
        print(f"SETUP_LINK={Config.ALLOWED_ORIGINS[0].strip().rstrip('/')}/setup#{token}", flush=True)
    elif args != ['--if-empty']:
        print('Done', file=sys.stderr)
    return DONE


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
