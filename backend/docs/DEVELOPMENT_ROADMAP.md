# Roadmap

Statuses: NOT STARTED, IN PROGRESS, COMPLETED, BLOCKED. "Completed" means implemented and tested; nothing below has
run in production yet. Real Tor was tried locally on 2026-12-30, see the test record.

## Next task

See the CI job `docker` pass on Linux, then scrape through Tor in the containers, and try the installation by hand on a clean Linux server with
a domain and on a Mac (R1, R7).

The larger plan, with agents and OSINT sources, is in `PLATFORM_PROPOSAL.md`. It waits for the owner's decisions.

## Reliability

| # | Item | Status |
|---|---|---|
| R1 | Verify with real Tor (done locally) and the Docker images | IN PROGRESS: see R7 |
| R2 | Durable scrape jobs: retry, crash recovery, reuse | COMPLETED |
| R3 | Tor rotation, verification, no leaks | COMPLETED (leaks tested with a fake proxy only) |
| R4 | Database pool and outage recovery | COMPLETED |
| R5 | Migration runner; complete schema for an empty database | COMPLETED |
| R6 | Health checks and queue statistics (`/health/*`, `/admin/stats`) | COMPLETED |
| R7 | Tested deployment files for people who install it on their own server | IN PROGRESS: all steps passed on Docker Desktop on Windows; Linux, macOS and a real certificate are open (D2) |
| R8 | Alerts when jobs fail or Tor is down | COMPLETED (2026-12-31): `GET /alerts`, bell and banner in the frontend |
| R9 | Hostile pages and robots.txt cannot freeze the server, break the crawler or look like a database outage | COMPLETED (2026-12-31); the rest is in D8 |

## Forensic features

| # | Item | Status |
|---|---|---|
| F1 | Checksum-verified crypto addresses | COMPLETED (Solana has no checksum) |
| F2 | Provenance: hash, headers, UTC time | COMPLETED |
| F3 | Fingerprints and related sites, indexed search | COMPLETED (measured up to 100,000 pages) |
| F4 | Tune the 70% and 25-host thresholds on real, labelled pages | NOT STARTED, needs R1 |
| F5 | Fingerprint sessions saved before F3, from their stored HTML | NOT STARTED, needs R1. The original bytes are gone, so these must not get a body hash |
| F6 | Verify PGP-signed mirror lists: the only real proof of a mirror | NOT STARTED |
| F7 | More identifiers: Telegram, Jabber, Tox, Session, `Onion-Location`, Tron addresses, analytics accounts, server leaks | COMPLETED |
| F8 | Compare several pages per site, not only the one submitted | COMPLETED for structure (`find_same_structure`); content and contact details are still compared per page |
| F9 | Crawler with admin panel, site directory, scheduled visits, saved versions | COMPLETED |
| F9b | Show what changed between versions; alert on a new address | COMPLETED: timeline and watches |
| F10 | Search across all collected indicators; export with provenance | COMPLETED in the chat, for one's own pages; case reports as HTML |
| F13 | Read user names per forum by tested rules | IN PROGRESS: rules are found, tested and approved (`forum_mapper`). Live lookup of a user is missing |
| F14 | Compare accounts across sites by evidence, confirmed by a person | IN PROGRESS: works on saved pages (`linking`). Not measured on real forums |
| F15 | Agents with context, skills and guardrails, on a local model | COMPLETED, measured on made-up sites only |
| F16 | Chat with the investigator for every user, limited to their own pages | COMPLETED, measured on 5 made-up pages only |
| F17 | Cases, watches, all agents in one chat by `@name` | COMPLETED |
| F18 | Refuse known abuse sites (Ahmia's list) | COMPLETED: onion scrapes wait for the list by default; own lists can be uploaded (2026-12-31) |
| F19 | Outside lookups approved one by one: wallet labels, certificates | NOT STARTED |
| F20 | Take embedded files out of pages before saving, with honest hashes | COMPLETED (2026-12-31) |
| F22 | Refuse pictures and other files that are sent as web pages | COMPLETED (2026-12-31) |
| F21 | Identifiers that others post too are not a strong link between accounts | COMPLETED (2026-12-31) |
| F23 | Report, hide and restore pages; blocked sites for users too; no return of removed pages | COMPLETED (2026-12-31), with the pages in the frontend |
| F24 | Permanent deletion by an administrator; cases on hold | COMPLETED (2026-12-31), with the pages in the frontend |
| F25 | Request scrapes and crawls in the chat, confirmed by the user, crawls approved by an administrator; cancel a scrape | COMPLETED (2027-01-02), with the pages in the frontend |
| F26 | Delete a user: what is private goes, saved pages stay without the name | COMPLETED (2027-01-02), with the pages in the frontend |
| F27 | One page to save and find pages; cases, watches and chats with their own address; one menu for administrators | COMPLETED (2027-01-02) |
| F28 | Read a saved page as text and source, all contacts, download with the hash, add a page of a colleague | COMPLETED (2027-01-02) |
| F29 | Search one's own saved pages without the model | COMPLETED (2027-01-02) |
| F11 | AI analysis | NOT STARTED: out of scope by owner's decision |
| F12 | Image hashing | NOT STARTED: images are not fetched, by owner's decision |

## Security and API

| # | Item | Status |
|---|---|---|
| S1 | Gemini key exposure, secret key, sessions, origin check, login limits | COMPLETED |
| S2 | Working role checks | COMPLETED |
| S3 | Store API keys hashed | NOT STARTED: keys open nothing now, and come back hashed after the first release (D3) |
| S4 | End sessions on password change, deactivation or by an administrator; over sockets too | COMPLETED (2026-12-31) |
| S5 | Pagination | IN PROGRESS: My Scraps done, large result pages not (D6) |
| S6 | Retention policy for pages and request logs | COMPLETED (2027-01-02), with the pages in the frontend. Off unless the operator sets a period |
| S7 | Users managed by administrators: setup links, roles, settings of the installation, log of changes | COMPLETED (2026-12-31), with the pages in the frontend |
| S8 | Limits per user, set by administrators; scraping without an API key | COMPLETED (2026-12-31), with the pages in the frontend. The pages and routes for API keys are removed |

## Test record

2027-01-01, requests from the chat (migration 015), Python 3.13.14, MariaDB 11.4, Windows: 1328 passed, 0 failed, 11 skipped (10 need a model), one file
at a time (two older tests had to learn the new routes and the field `requests` of the alerts). New: `test_chat_requests.py` (55), with simultaneous
transactions, and `test_chat_commands.py` (183). Six protections were taken out one by one, and each time a test failed. A minute of random requests,
confirmations, cancellations, decisions, scrapes and deletions at once: 894 requests, 358 scrapes, no error and no scrape started twice. Not run: MySQL 8, a
browser, Docker, a real process killed in the middle.

2026-12-31, permanent deletion and cases on hold (migration 014), Python 3.13.14, MariaDB 11.4, Windows: every test file passed, in two runs
(two older tests had to learn the new routes and the field `on_hold`). New: `test_deletion.py` (39): a stop before each single query, a hold and
a deletion at the same time in both orders, a search for the page's words in every table. The race tests fail if the locks are taken out. 200 small pages with
300,000 addresses in the crawler's directory: 39 s in 8 rounds. Not run: MySQL 8, a browser, Docker.

2026-12-31, hidden pages (migration 013), Python 3.13.14, MariaDB 11.4, Windows: 1228 passed, 0 failed, 11 skipped (10 need a model). New:
`test_removal.py` (89), with simultaneous transactions; four of the race tests fail if the shared locks are taken out. 013 was applied to an empty
database, to one with data, twice, back and again, and by a user with rights on this one database only. With 100,000 pages (best of 5): the list of a user takes
69 ms through the view and 64 ms without it (each address once), 14 ms (one page of the list); `sweep()` 0.16 s; an upload of 400,000 entries 1.7 s. Not run: MySQL 8,
a browser, Docker, real lists.

2026-12-31, limits (migration 012), Python 3.13.14, MariaDB 11.4, Windows: 948 passed, 1 failed, 11 skipped. The failure was in
`test_embedded.py`, whose code was being changed at that moment; run again alone, all 99 passed. New: `test_limits.py` (57), with
simultaneous requests. Not run: MySQL 8, a browser, the update of a large database.

2026-12-31, the steps of the CI job `docker` by hand on Docker Desktop on Windows (Engine 29.10.2, Compose 5.8.1): all passed. Build, first start,
login, live updates, not root, secrets, restarts, backup and restore, lost passwords, HTTPS with a test certificate, no way out for backend and
database. Tor reached 100% in its container, without the backend.
- Found by it: a file that Python 3.11 cannot read (tests run on 3.13), now a step of its own in CI. The web server could reach the internet,
  because Docker Desktop translates addresses itself; now its ordinary connections fail, and on a server it has no way out at all.
- Not run: a scrape through Tor in the containers, macOS, a certificate from Let's Encrypt. The job has not passed on GitHub yet.

2026-12-31, installation with Docker (B10), before Docker was there. Checked on Windows without containers:
- Compose files against the schema of the Compose specification; shell syntax; unit tests of the secrets and settings.
- `wsgi.py` behind the real nginx 1.30.9 and Caddy 2.11.9 with the configuration of the images: `deploy/check_stack.py` passed for plain
  HTTP and HTTPS, and failed as it should when nginx believed a forged address.
- `backup.sh` and `restore.sh` with the tools of MariaDB 11.4.14 against a server 11.4.4, including damaged files and a running app.

2026-12-31, accounts (migration 009), Python 3.13.14, MariaDB 11.4, Windows: 426 passed, 0 failed, 10 live model checks skipped. New:
`test_accounts.py` (79), with real simultaneous connections for the races. Not run: MySQL 8, a browser, the update of a large database.

2026-12-31, separate public project (`backend` and `frontend` in one repository):
- Frontend: type check, lint and build without errors, 23 unit tests passed. `npm audit --omit=dev`: 0. `pip-audit`: no known
  vulnerabilities.
- Not run: the new CI workflow (MySQL 8 and MariaDB 11.4), the Docker images.

2026-12-31, Python 3.13.14, MariaDB 11.4, Windows:
- Backend: 348 passed, 0 failed, 10 live model checks skipped (analyser 56, identifiers 30, fetching 38, fingerprint 28, jobs 25,
  security 22, crawl rules 36, cases 12, crawler 29, agents 57, chat 15).
- The new onion and gtag searches gave the same results as the old patterns on 88,943 random texts.

2026-12-30, Python 3.11.18, MariaDB 11.4, Windows:
- Backend: 291 passed, 0 failed (analyser 47, identifiers 19, fetching 35, fingerprint 28, jobs 23, security 16, crawl rules 24,
  cases 12, crawler 23, agents 49, chat 15). The 10 live model checks are skipped unless `AGENT_EVAL` names a model. Python 3.13.
- Ahmia's list loaded through real Tor into an empty database: 60,652 entries in 6 s.
- Crawler through the admin page with real Tor: 4 pages of the Tor Project's onion site, 7-16 s apart.
- Browser and HTTP checks through nginx (Chrome): 19 passed, starting from an empty database and including killing the
  backend during a scrape. This
  script is not in the repository.
- `pip-audit`: no known vulnerabilities. `npm audit --omit=dev`: 0. With development tools: 7 moderate (D9).
- Local run with real Tor 0.4.9 (Windows, Python 3.13, `start-local.ps1`): 3 of 3 pages scraped in 3-4 s each. The Tor
  Project's onion and normal sites were found to have the same content. With rotation every 2 requests, 8 requests used
  4 different exits.
- Not run: the Docker images, gunicorn (does not run on Windows), both CI workflows, MySQL 8.
- Regression found and fixed: the origin check refused every write when nginx ran on a port other than 80 or 443,
  because nginx removed the port from `Host`. The browser test had hidden it by allowing its own address.
