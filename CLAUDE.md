# ForensiScrape

Collects publicly reachable pages (mainly onion services) through Tor for authorised security research and
forensic work. It extracts indicators, records provenance, and finds the same site again when its address changes.

Open source (Apache-2.0). Everybody runs their own installation; there is no central service.

One project with two folders: `backend/` (Flask) and `frontend/` (React). These docs cover both.

- `backend/docs/ARCHITECTURE.md`: how it works and why
- `backend/docs/DEVELOPMENT_ROADMAP.md`: status and next task. Update it after each milestone
- `backend/docs/PLATFORM_PROPOSAL.md`: larger plan for OSINT features, partly built
- `backend/docs/TECHNICAL_DEBT.md`: known problems
- `frontend/README.md`: layout and commands of the frontend
- Frontend `docs/` and `legal/`: user documentation, policy and privacy. When stored data, outside contacts, retention or
  visible behaviour change, update them too

## Stack

Python 3.11, Flask, Flask-SocketIO on gevent, PyMySQL (no ORM), MySQL/MariaDB, `requests` over Tor SOCKS5.
React 19, TypeScript, Vite, Tailwind. nginx serves the frontend and maps `/api/x` to `/x` on the backend.

## Layout

Paths here and in the rules start in `backend/`, unless they say frontend.

```
wsgi.py                      production entry point: app + scrape workers
app/run.py                   create_app(), error handlers, health checks; dev server
app/config.py                every setting, from environment variables
app/errors.py                ScrapeFailed(message, retry) and friends
app/migrate.py               applies migrations/*.sql
app/services/scrape_worker.py  background jobs: fetch, analyse, save, retry
app/services/crawler.py      visits approved sites; crawl_model = its queue and limits, crawl_rules = what it may open
app/services/orchestrator.py  runs agent tasks; agent_model = their queue and proposals
app/agents/                  the agents and their guardrails; agents/*.md = the texts they get
app/models/                  SQL, one class per area. job_model = queue, fingerprint_model = similarity
app/routes/                  HTTP endpoints (thin)
app/middlewares/             login/role checks, origin check, request log
app/utils/tor_manager.py     the only code that contacts targets
app/utils/analyser_model.py  parsing; crypto_addresses.py and fingerprint.py help it
app/utils/ai_analysis.py     NOT CALLED: AI is out of scope for now
../scripts/third_party_notices.py  licences of the packages; run it after changing a dependency
```

## Commands

In `backend/`:

```bash
pip install -r requirements.txt pytest
python -m app.run                       # dev server on :5000 (needs SECRET_KEY, DB_*, Tor on :9050)
python -m app.make_admin USERNAME       # the first admin
python -m app.migrate                   # creates all tables in an empty database; also runs at startup
python -m pytest                        # unit tests; database tests are skipped
TEST_DB_PORT=3306 TEST_DB_USER=root TEST_DB_PASSWORD=x python -m pytest   # everything
```

In `frontend/`:

```bash
npm ci
DEV_LOCAL=1 npm run dev                 # http://localhost:5173, reachable from this computer only
npm run lint
npm test
npm run build                           # type check and production build
```

On Windows, `start.cmd` in the root folder installs and starts everything.

Tests create and drop their own database and use a fake Tor proxy (`tests/conftest.py`), so they never touch the
network. Test files are independent and can run in parallel. CI: `.github/workflows/ci.yml` in the root folder.

## Rules

Security and anonymity
- Contact targets only through `TorConnectionManager.fetch_data()`. Never fall back to a direct request.
- The crawler contacts a site only with a claim from `CrawlModel.claim()`, once per claim. All limits live there.
- The crawler opens only sites an admin approved. It never logs in, sends forms, solves captchas or follows a redirect
  to another site.
- Never download images or files, and never execute page content. Pages can hold illegal material.
- Page content is hostile. No regex over a whole page that can backtrack or run long: Python cannot serve other
  requests during a regex call. Add new cases to `test_hostile_pages_are_analysed_in_time`.
- Never send the clear Gemini key to a client. Never log keys, passwords or session data.
- Limit every read, loop and queue that a target or user controls.
- The first admin is created only on the server (`app.make_admin`). After that, an active admin can give or take the role in the
  panel. No request without an admin's login can create an admin. The one exception is redeeming a one-time link that an admin or
  the server command made.

Agents
- An agent reads and proposes. Only `AgentModel.decide()`, called by a person, changes anything. Never approve automatically.
- A scrape or crawl from the chat starts only from an address the user entered or picked, and only after the user confirmed it.
  A model's output never creates or confirms a request.
- `identifiers.py` runs on hostile pages: every pattern needs a bounded length, and a test in `test_hostile_pages_do_not_block`.
- The investigator reads the database only through `library.Library`, whose page ids come from the login. New lookups must
  use its ids. Extend `test_nothing_of_another_user_reaches_the_model` with each one.
- Put limits in code, not in `agents/*.md`. Never give a model a lookup that writes or takes a web address.
- Show page text to a model only through `Context.show()`, and keep only quotes that pass `keep_real_quotes()`.
- After changing `agents/*.md` or the model: `AGENT_EVAL=MODEL TEST_DB_PORT=... python -m pytest -s tests/test_agents_live.py`

Data
- `scrape_jobs` is the truth about a scrape; Socket.IO messages are only a faster hint.
- A worker writes a job only through `JobModel._update_claimed`, which checks its claim token.
- Save a page and finish its job in one transaction.
- Job times are database time (`NOW()`); `page_captures.fetched_at` is UTC.
- Schema changes: a new numbered file in `migrations/`, safe to run twice, with its rollback in a comment.
- Changing how a fingerprint is computed breaks comparison with stored ones: raise `fingerprint.VERSION`.
- Similarity search goes through `similarity_index` with a limit per bucket. Never scan or count all signatures.

Product decisions by the owner
- Scrapes are shared between users on purpose, so a site is not fetched again.
- All users share Tor circuits. That is accepted.
- The old Gemini analysis is out of scope. Agents use local models only (Ollama).
- Accounts are compared for a person to check. Do not build a store of forum users.
- "Related sites" are leads, not findings. Keep evidence (shared values, scores) next to every conclusion.

Code
- Simple functions and plain SQL with `%s` parameters. Comments say why, not what.
- User-facing errors: `{"success": false, "error": "..."}` with a correct status code.

Frontend
- Everything scraped is untrusted. Render it as text only, and never make it a link: offer Copy address.

Public project
- Never add real data: no saved pages, names, wallets or addresses from an investigation, no keys. Tests use made-up pages and
  well-known public examples.
