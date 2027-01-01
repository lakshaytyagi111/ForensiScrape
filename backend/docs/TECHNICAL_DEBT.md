# Technical debt

Severity: HIGH = fix before real use, MEDIUM = plan it, LOW = when nearby.

### D1. Base schema is a reconstruction (LOW, MOSTLY DONE)
- State: the original was never in git. `migrations/000_base.sql` was rebuilt from all queries in the history.
- Impact: if an old database turns up, its types and indexes may differ, and `000_base.sql` will not change it.
- Solution: if it is found, compare `mysqldump --no-data` with `000_base.sql` and write a migration for the differences.

### D2. The installation with Docker is new (MEDIUM, PARTLY DONE)
- State: `compose.yml`, `deploy/`, a guide, and a CI job that starts it, tests its borders, and restores a backup. All its
  steps passed by hand on Docker Desktop on Windows (2026-12-31), and Tor connected in its container. On Linux the job has not passed yet.
- Not tried by anybody: a scrape through Tor in the containers, a public server with a certificate from Let's Encrypt, macOS, SELinux, rootless
  Docker, a graphics card, a large database.
- Known limits: on one computer, somebody who can run own code in the container of nginx may reach the internet (not from the backend, and not
  on a server; see ARCHITECTURE.md). IPv6 visitors are not served (Docker can hide their addresses). Containers can reach programs of the host that listen on all
  addresses. The images are built on each computer; nobody publishes them. Package versions of Debian inside the Tor image are not fixed,
  so that a new build gets security updates.

### D3. API keys are stored and shown in plain text (LOW, OPEN)
- Impact: small since 2026-12-31, because no key opens anything and no route or page creates, lists or accepts one. Rows of older versions
  are still in `api_keys` in readable form, because jobs and pages refer to them.
- Solution: keys come back after the first release, stored as SHA-256 only. Remove the readable ones then.

### D6. Large result pages (LOW, PARTLY DONE)
- Impact: a result can hold 10,000 links in one response. My Scraps is paginated (`?limit=&before=`); without
  `limit` it still returns everything, for older clients.
- Solution: the same cursor pagination for links and images.

### D7. Not everything old can be deleted by itself (LOW, PARTLY DONE)
- State: since migration 016 operators can set how long saved pages and request logs (with IP addresses) are kept. Off unless they do.
- Impact: failed scrapes with the address that was tried, chats, and the log of administrators grow forever. A chat goes with its user or when the
  user deletes it. Deleted data stays in older backups.
- Solution: a period for failed scrapes, if operators ask for it.

### D8. One web process (LOW, OPEN)
- Impact: parsing shares one CPU core with the web server. Until 2026-12-31 crafted pages froze all requests for far longer than the
  3 seconds noted here before: 27 s (onion search) and 15 s (gtag search) on 10 MB, 31 s for nested headlines read by an agent, and 30 s
  or more for robots.txt wildcards. These are fixed. What is left: one regex call holds everything for up to about 1.5 s on 10 MB
  (`JABBER`, the onion pattern in `text_features`), and a page over `PARSE_DEADLINE` keeps its thread until it is done.
  Login limits and live updates are per process.
- Solution: run workers as a separate process (claims already allow it), with a Socket.IO message queue if live
  updates should stay.

### D9. Frontend quality checks (LOW, OPEN)
- Impact: unit tests cover only some helpers; no test opens the pages in a browser. `npm audit` still lists 7 moderate issues in
  development tools; none in what is shipped.
- Solution: add a browser test to CI.

### D10. Unused code (LOW, OPEN)
- `app/utils/hashing.py` (image hash, broken), `app/decorators.py`, `ai_analysis.py`, and the empty modules
  `admin_model`, `image_routes`, `ip_tools`.

### D11. Some database errors still look like an answer (LOW, OPEN)
- Impact: older methods of `user_model` catch errors and return None, False or an empty list. During an outage
  saving the profile gives 500 instead of 503. Login, session checks and registration are fixed.
- Solution: let the errors through; `app/run.py` answers 503.

### D12. Cut lists are not marked in the result (LOW, OPEN)
- Impact: a page with more than 10,000 links, images or wallets is saved without the rest. Only the server log says so, and only for wallets.
- Solution: a column with the names of the lists that were cut, shown on the result page. Needs a migration.

### D13. Logging out does not end a copied cookie (LOW, OPEN)
- Impact: `/logout` only removes the cookie from this browser. A copy of it works until the password is changed or an administrator
  ends the sessions. The cookie is `HttpOnly`, so a script cannot read it.
- Solution: "log out everywhere" for users, which raises `session_version`.

### D15. Pages saved before migration 011 can hold embedded pictures (MEDIUM, OPEN)
- Impact: they stay in `scraping_sessions.soup_data`. Rewriting them would end the match with the received hash.
- Solution: the owner decides. `remove_embedded()` could run once over the old pages and set `is_exact`, `removed_data` and `saved_sha256`.

### D16. Other processes learn of a blocked site late (LOW, OPEN)
- Impact: with several processes, another one can still open a site for up to ten minutes after it was blocked. What it fetched is not saved.
- Solution: none needed with one process (D8). Else a version number in the database, asked before each request.

### D17. The crawler's directory remembers words from hidden pages (LOW, OPEN)
- Impact: `crawl_sites.link_text` of another site, and sites first found through a hidden page, stay visible to administrators.
- State: permanent deletion removes the link texts, not the sites. Hiding removes neither.
- Solution: none planned. The site itself may be known from elsewhere too.

### D18. Watches do not look at crawled pages of others (LOW, OPEN)
- Impact: who got a crawl approved can read its pages and ask about them, but watches compare only pages the user owns or scraped. The pages of a
  crawl belong to the administrator who approved it.
- Solution: let `WatchModel.check_new()` ask for every reader of the site.

## Resolved

Tor rotation never worked · the clear Gemini key was sent to browsers · public fallback `SECRET_KEY` · scrapes lost on
disconnect or restart · partial saves · non-UTF-8 and untitled pages failed · crypto addresses missed or misreported ·
password change, `/settings` and role checks crashed · production frontend build failed · vulnerable dependencies ·
client addresses could be faked ·
pictures and other files sent as web pages were saved (D14) · UTF-16 pages were read as UTF-8, which hid embedded files · the old Jinja interface was still served (D5) · the server could not
end sessions (D4)
