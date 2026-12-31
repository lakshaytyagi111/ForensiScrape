# Contributing

Thank you for helping. For larger changes, open an issue first, so that nobody works for nothing.

## Rules

- Read [CLAUDE.md](CLAUDE.md). Its rules apply to people as well as to coding assistants: what may contact a site, what an agent may do,
  how data is saved.
- Keep a change to one topic, in the style of the code around it. Add tests for new behaviour and for how it can fail.
- Update the documentation that the change makes wrong.
- **Never add real data:** no abuse material, no saved pages, names, wallets or addresses from an investigation, no passwords.
  Tests use made-up pages and well-known public examples.
- Tests must not contact any site. They use a fake Tor proxy.

## Run the checks

Backend, with Python 3.11 or 3.13, in `backend`:

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt pytest       # Windows: .venv\Scripts\pip
.venv/bin/python -m pytest                             # database tests are skipped
```

The Docker image runs Python 3.11, which does not accept everything that 3.13 does. If you have a newer version, check with Docker, in the
top folder, that 3.11 can read all files. CI does the same:

```bash
docker run --rm --network none -v "$PWD:/src:ro" -e PYTHONPYCACHEPREFIX=/tmp python:3.11-slim \
    python -m compileall -q -x '/\.' /src/backend /src/deploy /src/scripts
```

The database tests need an empty MariaDB or MySQL server for tests only. They create and delete their own database:

```bash
TEST_DB_PORT=3306 TEST_DB_USER=root TEST_DB_PASSWORD=x .venv/bin/python -m pytest
```

Frontend, with Node.js 22 or newer, in `frontend`:

```bash
npm ci
npm run lint
npm test
npm run build
```

After changing a dependency, update the licences with `scripts/third_party_notices.py`; its first lines explain how.

## Sign your commits off

We use the [Developer Certificate of Origin](https://developercertificate.org). With a sign-off you state that you wrote the change or
may pass it on under the [licence](LICENSE) of this project. Add it with `git commit -s`, which writes a line like this:

```
Signed-off-by: Your Name <you@example.org>
```

Name and address become public with the commit. An address that GitHub hides for you (`...@users.noreply.github.com`) is fine.
