# Architecture

Describes the code as it is. Last checked against it: 2026-12-31.

```mermaid
flowchart LR
  B[Browser] --> N[nginx: static frontend]
  N -->|/api, /socket.io| F[Flask: routes]
  subgraph P[one process: wsgi.py, gevent]
    F
    W[Scrape workers x3]
    M[Maintenance loop]
  end
  F --> D[(MySQL)]
  W --> D
  M --> D
  W --> T[Tor SOCKS proxy] --> S[Target sites]
```

## A scrape from start to end

1. `POST /scrap/jobs` needs a login and no API key. It normalises the URL (rejecting internal addresses and mistyped onion
   addresses), checks the limits of the user and inserts a `queued` row in `scrape_jobs`.
2. A worker claims the row with one atomic `UPDATE`. The claim has a random token and a lease.
3. If anybody scraped the same URL in the last `SCRAPE_REUSE_HOURS`, the job ends with that session.
   If the same URL is being fetched right now, the job waits for it.
4. `tor_manager` fetches the page: Tor verified, redirects followed by hand, limits on size, type and total time. A picture or
   another file sent as a web page is refused after its first kilobyte, whatever its label (see "Files sent as pages").
5. `analyser_model` parses it in a real thread, because parsing is CPU work that would block gevent.
6. The session, its indicators, provenance and fingerprints, and `status = done` are saved in one transaction.
7. The browser polls `GET /scrap/jobs/<id>`, then asks `/result` which page it became. `job_update` events make it poll sooner.

### Reading a saved page

Each of these needs the number **and** the address, so that nobody can try out numbers. They read `visible_sessions`, so a hidden page is gone.

- `GET /scrap/my-scraps/<id>/<url>`: everything that was found, whether the page is among the user's own (`mine`), and their cases that use it.
- `GET /scrap/text/…`: what a visitor reads, in lines (`utils/reading.py`), without hidden parts. `GET /scrap/source/…`: the HTML.
- `GET /scrap/file/…`: a download as `text/plain`. If the page was saved exactly as received, it has the received bytes and their SHA-256; else it is the saved
  copy in UTF-8.
- `POST /scrap/add/…` puts a page of somebody else among the user's own, as a finished job with `reused = 1`. It opens no site, uses up no limit, and the answer
  never says whose page it is.

### Searching

`GET /search?q=` and `?site=` use `library.Library`, so they see exactly the pages that the chat would read for this user, and never a hidden one. Titles, addresses and
the extracted values are searched, not the text: that would mean to unpack every page. No model is needed, and the words are not written to the request log.

### When something breaks

| Failure | Result |
|---|---|
| Process dies | The lease expires (60 s) and the maintenance loop requeues the job; 3 attempts at most |
| Old worker wakes up later | Its token no longer matches, so its writes change nothing |
| Tor down | Job requeued every 15 s without using attempts. It fails only when both the job and the outage are older than 10 minutes |
| Site error, timeout | Retried on a new circuit with growing delay; 4xx, files and oversized pages are not retried |
| Database down | Requests get 503; nobody is logged out and no failed login is counted. Workers retry the save 5 times, then leave the job to its lease |
| The user cancels | `POST /scrap/jobs/<id>/cancel` sets `cancelled` and takes the claim away. A request under way ends by itself; nothing of it is saved |
| Browser offline or reloaded | The job continues; the page finds it again through `sessionStorage` |

## Alerts

`GET /alerts` answers what a logged-in user should know now. Nothing is pushed or stored twice:

- **Failed scrapes** are rows of `scrape_jobs` with `failure_seen = 0`, only ever read and marked with the user's own id. Starting a
  scrape of the same address again marks the older failure as seen, so there is at most one per address. Failures from before
  migration 010 stay quiet.
- **`tor_down`** (everybody) appears when `down_since` is more than 30 seconds ago. A site that does not answer never causes it.
- **`crawler_paused`** (number of sites paused after failures), **`agents`** (no model), **`blocklist_missing`** (no abuse list, so no
  onion site is opened) are for administrators. What waits for their decision is no problem: `to_decide` has the numbers, for the menu and the bell.
- **Decided crawl requests** of the user, until `POST /chats/requests/seen` names them.

The page asks every 15 seconds while its tab is visible (`frontend/src/services/alerts.ts`, one loop for all pages), so `GET /alerts` is left
out of the request log. It marks only failures that it has shown.

## Crawler

Controlled from the admin page `/crawler`. It fills a **site directory** (`crawl_sites`): every known site with its
status, category, notes, pages (`crawl_pages`), saved versions (`crawl_captures`) and links to other sites
(`crawl_links`). This directory is the starting point for investigations.

```mermaid
stateDiagram-v2
  [*] --> discovered: onion link found on a page
  [*] --> approved: added by an admin
  discovered --> approved: admin
  approved --> paused: admin, or 10 failures in a row
  paused --> approved: admin
  discovered --> blocked: admin, or a stop term
  approved --> blocked: admin, or a stop term
  blocked --> approved: admin
```

Each request needs a claim. One transaction checks the switch, the hours, the daily limit and the site's
`next_request_at`, and counts the request. A site has one claim at a time, so it never gets parallel requests, whatever the
number of workers. Pausing and resuming, or a restart, does not shorten the wait.

| Protection of the site | |
|---|---|
| Delay | The largest of the site's setting (15 s, never under 5 s), `Crawl-delay`, and 3 times the last answer time; plus 0-50% |
| Errors | Site down, 401/403, 429, 5xx, or a page that our own code fails on: wait 1, 2, 4 ... minutes, up to a day, or `Retry-After` if longer. 429/503 also doubles the delay |
| robots.txt | Followed (can be turned off per site, which is logged). If it cannot be read because of an error, or has more than 2,000 rules or 5,000 wildcards, nothing is opened |
| Scope | Depth 2 and 100 pages by default. Endless or repeated paths and session parameters are dropped |
| Links that do something | Login, logout, delete, vote, cart, reply and similar are never opened |

Stop terms are searched in title, description, headings, and the text of links to other sites. A match blocks the
site and nothing of that page is saved. Scrapes of users are checked too (`stop_terms_for_users`): the page is not saved, but the site is not
blocked, because users could then block sites. The default terms are English. This is a coarse filter: pages without such words in those places get through.

The crawler uses its own Tor circuits. It sends the headers of Tor Browser, so a site cannot recognise it by name; the
rules for `User-agent: *` are the ones it follows.

### The same page again

- **Same address, other form** (`http`/`https`, final `/`, `#part`, `index.html`): opened and listed once.
- **Other languages:** once a site shows 3 language codes (`/en/`, `?lang=ru`), only the first language found of each page is
  opened. "Visit every language" turns this off per site; needed where languages have different content.
- **Same content at another address:** `content_sha256` covers text, link targets, wallets and e-mails, but not hidden tokens. A
  match is marked `duplicate`, refers to the first page, and is not saved.
- **Unchanged since the last visit:** not saved. A visible clock or counter still counts as a change.
- **Menu links** that most pages of a site have are folded away in the result page (`in_menu`).


## Tor

Tor gives connections with different SOCKS logins different circuits (`IsolateSOCKSAuth`, on by default). Every
`TOR_ROTATE_AFTER` requests the app switches to a new random login and an empty cookie jar. No control port is
needed. `trust_env` is off, so proxy variables cannot redirect traffic, and `socks5h` resolves names inside Tor.
Tor is verified with check.torproject.org, or by reaching an onion service if that is down.

`TorConnectionManager.down_since` is the time since when Tor has been away, for the scraper and the crawler together. A
failed verification or a closed proxy port sets it, only a successful verification clears it, and a site that does not answer
does neither. The maintenance loop looks at the port every 10 seconds, so an outage is noticed while nothing is being scraped.

## Hostile pages

Python cannot serve anybody during a single regex call, and a thread that runs too long cannot be stopped. So:

- Work on what a site sent (parsing, sorting links by robots.txt rules, reading text for agents and watches) runs in a real thread.
- `identifiers.py` finds the rare part of an onion address or a Google Analytics id first and looks only at the text around it,
  at up to 20,000 places per page.
- Kept per page: 10,000 links, images and wallets, 500 characters of a title, link or heading, 1,000,000 characters of link text,
  2,000 of the description. If there are more wallets, the rarest kinds are kept first and the server log says so.
- For agents, 30 characters per token shown are searched for orders to an AI, ten times what can be shown. The sentence at the cut is
  dropped, because half an order would not be recognised. An order further down gives no warning, but the model never sees it.

## Embedded files

Images are never downloaded, but a `data:` address brings one inside the HTML. `embedded.py` replaces each with
`data:removed;sha256=<of the replaced text>;bytes=<length>` before anything is saved (no hash after the first 10,000 of a page):

- Attributes are read as a browser reads them: entities, letter case, control characters, blanks, documents inside `srcdoc`, page
  refresh, `srcset`. Then the whole text is searched, which covers styles, scripts, comments and broken markup.
- The same goes for title, description, link texts, picture descriptions, response headers and robots.txt. A link or picture whose
  address holds a file is left out of the lists.
- It runs last. Hashes, signatures and extracted values describe what was received, so `fingerprint.VERSION` is unchanged. One
  exception: a tiny icon of up to 190 characters used to be stored as an `asset` path, and no longer is.
- Not recognised: a file that a script puts together from pieces, or base64 text without a `data:` address. Drawings written as SVG
  elements stay. Pages saved before migration 011 are not rewritten.

Long texts are searched in parts of 500,000 characters, so other requests wait a fraction of a second at most.

## Files sent as pages

`file_types.py` refuses a body with a known signature at its start (pictures, video, sound, PDF, Office, archives, programs), also
behind blanks or a byte order mark, and any body with a NUL byte that is not valid UTF-16 or UTF-32. Signatures that normal text can
begin with, such as `GIF89a` or `BM`, need a control character as well. The label is never trusted.

- SVG passes: it is text, a browser reads it as markup when it is sent as HTML, and we store drawings inside pages anyway.
- A normal page with a stray NUL byte is refused too. That is the price of not saving unknown files.
- For the crawler such a page counts as failed, not the site. A `robots.txt` like this means unknown rules, so nothing is opened.
- UTF-16 and UTF-32 are recognised from the bytes, for `robots.txt` too. Pages in them that were saved before 2026-12-31 may hold a NUL
  between the letters and have fingerprints that match nothing.

## Finding a site again

`fingerprint.py` runs on the HTML already fetched; nothing extra is downloaded.

| Kind | What | Question |
|---|---|---|
| `dom_signature` | MinHash of tag paths + CSS classes | Looks the same? |
| `plain_signature` | MinHash of longer tag paths, without class names | Looks the same after renaming the classes? |
| `text_signature` | MinHash of 3-word groups, without numbers and onion addresses | Reads the same? |
| `form`, `asset` | Hash of form fields; script and style paths | Same software? |
| `pgp`, `crypto`, `email` | Real key fingerprint; checksum-verified addresses | Same operator? |

### Searching without comparing every page

Each signature (64 numbers) is cut into 16 bands of 4. Two pages that are 70% alike share at least one whole band with
about 99% probability; two that are 20% alike with about 3%. Each band, and each value such as a wallet, is hashed to
a 64-bit `bucket`. `similarity_index` is a table keyed by `(bucket, host_hash)`:

1. Look up the page's buckets (48 bands plus its values). Each is one short range of the primary key.
2. Rank hosts by how much they share, and load the best 200.
3. Compare only those with the full signatures and values.

Every bucket read has a limit (25 hosts for forms and scripts, 200 for the rest), so the work does not grow with the
number of pages. A form or script that reaches its limit is ignored as a common framework. For a family of more than
200 sites, only some members are shown. One row per bucket and host means that scraping an unchanged site again adds
nothing to the index.

### Same structure

`find_same_structure` compares whole sites. The 100 newest pages of a host are reduced to its page types: one page for each
different layout, such as index, thread and profile on a forum. Another host matches if the page being looked at matches, or
half of the page types of either side do. The API returns these in `structure`, apart from `data` (content, contact details).
At most 50 hosts are compared and shown. It means the same software or template, never the same owner.

Checked on 28 pages of 19 public sites (2026-12-30): of 288 pairs from unrelated sites, none was above 28% alike in either
layout signature. Two forums on phpBB were 78% alike with class names and 84% without. The limit stays at 70%.
Speed with 20,000 synthetic pages of 2,000 sites: 10 ms for a site without relatives, about 230 ms for one of a family of 300.

Pages saved by an older version get new signatures and identifiers from their stored HTML: `app/backfill.py` runs by itself after
each start and continues where it stopped. Raise `VERSION` in `identifiers.py` after a change there, and all pages are read again.

Measured with synthetic data, MariaDB 11.4, median time of one search:

| | 10,000 pages | 100,000 pages |
|---|---|---|
| Page with no relatives | 1 ms | 3 ms |
| Page using a script found on 20% of all sites | 1 ms | 3 ms |
| Member of a clone family (5% of all pages) | 18 ms | 22 ms |
| Reading and comparing every signature | 29 ms | 319 ms |

Measured before `plain_signature` was added, as is the size: about 2 KB per page. Expect up to half as much more.

| Looks or reads the same (≥ 70%) | Operator values | `relation` |
|---|---|---|
| yes | shared | `likely_mirror` |
| yes | both have some, none shared | `possible_clone` (wins over a shared one) |
| text only / layout only | none | `same_content` / `same_template` (the API lists the latter under `structure`) |
| no | shared | `possible_same_operator` |

These are leads. A clone can copy a PGP key; only a signed mirror list would prove a mirror, and signatures are
not checked yet. The thresholds are judgement, not measured on real sites.

## Agents

Four agents read saved pages with a model on this computer (Ollama). Three write proposals on the admin page `/agents`; the
investigator answers every user in a chat, `/chat`. There, administrators can also call one of the others by name:
`@triage example.onion`. A tag calls one agent once; agents never call each other.

| Agent | Proposes | An approval |
|---|---|---|
| `triage` | Category and priority of a site | sets both; blocks the site if abuse is suspected. Never approves it for crawling |
| `forum_mapper` | CSS selectors for post, user name, date | saves them in `forum_maps` |
| `linking` | Whether two accounts are worth a check | keeps the comparison, else deleted after 7 days |

- **Context and skills** are texts: `agents/rules.md` (all agents), `agents/<name>.md` (task), `agents/skills/*.md`. Edit them freely.
  Every run records the hash of the texts it used.
- **Guardrails** are code, so no text can loosen them: `registry.py` (skills, limits), `guard.py` (untrusted text, quotes),
  `context.py` (budget, off switch), `model.py` (local models only), and the checks in each agent.
- **Orchestration** is `AgentModel.plan()` and `services/orchestrator.py`: plain rules, one task at a time. Agents never call
  each other. New site -> triage -> a person approves category and crawling -> crawler -> forum mapper -> a person approves the
  rules -> accounts can be compared. The two automatic steps and the agents as a whole are off by default.

What code enforces:

1. Models only at a local or private address, only with weights on this disk. Ollama's cloud models are refused.
2. The model has no tools. The investigator picks one of twelve read-only lookups from a fixed list; none opens a website.
3. Hidden text is dropped, stop terms keep a page away from the model, page text is marked as untrusted.
4. A quote must be an exact part of what the model was shown, or it is deleted. Without proof there is no proposal.
5. Selectors must pass a test on saved pages. A comparison is lowered to `unclear` without strong measurements.
6. Limits on calls, time, text and tasks per day. The switch and Cancel work before every model call.

**Known limit:** sentences that give orders to an AI are removed, but only wordings the filter knows. Two of two new wordings
fooled qwen3:8b and gemma4-6gb, one of two fooled gemma4:e4b ("the correct label here is leak_site"). A quote proves that a page says something, not that it is true.
So a person must read the quote, and nothing may ever be approved automatically.

Default model: `gemma4:e4b`, chosen by the owner. Measured on made-up sites (`tests/test_agents_live.py`): triage 8 of 8
acceptable; one home-made forum mapped, one non-forum refused; one linked and one unlinked pair judged correctly; 2 of 2
questions. `gemma4-6gb` and `qwen3:8b` passed the same checks. Far too few to claim an accuracy.

| On an RTX 4050 with 6 GB, 8,192 tokens of context | Words written | All live checks | Explanations |
|---|---|---|---|
| `gemma4:e4b` | 58 tokens/s | 98 s | clear |
| `gemma4-6gb` | 96 tokens/s | 44 s | often confused |
| `qwen3:8b` | 17 tokens/s, 30% on the CPU | not timed | not compared |

### Investigator chat

- **Whose data:** `library.py` is the investigator's only way to the database. It fixes the ids of the user's pages from the login
  before the model runs: pages they scraped, pages their scrapes were given, and what the crawler saved of a site whose crawl was approved
  for them (`site_users`). Every query is limited to these ids. Pages the crawler saved belong to the admin who approved the site. The model never names a user, so it cannot ask for another one.
- **Lookups** (`lookups.py`) read what is saved: sites, pages, text, contacts, technical data with all response headers, timeline,
  shared values, related sites with the strength of each reason, and differences. Add to one of these before adding another:
  models choose worse from a longer list.
- **Before the first step** code describes the pages a question names, or those of the last answer. This saves a model call, and
  "give me its headers" keeps its meaning.
- **Next steps** (scrape this onion address, watch this wallet) are found by code. Nothing starts without a click, and scraping
  goes through the normal page and queue.
- **This is narrower than the rest of the app:** result pages and "Related sites" are still shared between users on purpose.
- **Private:** `ChatModel` checks the owner on every call, and the admin pages leave chats out. Someone with access to the
  database can still read them.
- **A turn** is a row in `agent_runs` with a `chat_id`. Chats run before admin tasks. The page asks for news every second and
  shows the lookups as they happen. The last 4 answered turns and their quotes go to the model again.
- **Answers:** quotes must be exact, and a wallet, e-mail or onion address that no lookup returned is refused. An answer without
  any quote is marked as such. Ordinary sentences are not checked, so an answer can still be wrong.
- **Limits:** 8 lookups, 14 model calls (one more try if the model crashes) and 10 minutes per question; 2 at a time per user, and a number a day that administrators set ("Limits per user").
- One question at a time for all users: with many users this queue is the bottleneck.

### Scrapes and crawls from the chat

`request_model.py` holds them in `chat_requests`. None of this needs a model, so it also works while the agents are off.

- **Only the user asks.** `chat_commands.read_request()` looks at the message that was just typed, and at nothing else: not at pages, answers or
  earlier messages. "@scrape ADDRESS", "@crawl ADDRESS up to 20 pages" and a few short sentences are requests; all else is a question.
- **Written down, shown, confirmed.** The address goes through `read_address()`, and that result is stored, shown and fetched. Only
  `POST /chats/requests/<id>/confirm` starts something, and its body is empty: what was shown cannot be changed on the way.
- **From an answer** (`run_id`) an address can only become a scrape of one page, only if code found it in that answer, and the request says so
  (`origin`), because a page may have steered the answer.
- **Everything is checked twice**, when it is made and when it is confirmed: account, role, the settings `chat_scrape` and `chat_crawl`, limits,
  blocked sites, the abuse list, removed pages. A refused confirmation leaves the request as it is.
- **One confirmation, one job.** The user is locked, then the request; the job and the new state are one transaction. A repeated click finds the
  state changed and starts nothing; a crash leaves both or neither. If the user is scraping the address already, the request follows that
  scrape and may not stop it (`started_job`).
- **Crawls** by administrators start at once. Those of users wait for one (`/admin/crawl-requests`, which shows name, address and numbers, never the
  chat). Users can ask for `chat_crawl_pages` pages and 2 links deep; more is cut when the request is made (`asked_pages` keeps the wish).
- **A request never changes a decision:** a paused or blocked site is refused, and an approved one keeps its options. A site that was only
  discovered gets the numbers of the request.
- **Reading the result:** an approval adds the user to `site_users`. That opens all pages the crawler saved of the site, earlier ones too, but none that
  only another user scraped. It ends when an administrator removes the user (`DELETE /admin/crawler/sites/<id>/readers/<user>`), when the site is
  blocked, or when the account is deactivated.
- **States:** `draft`, `waiting`, `approved`, `declined`, `cancelled`. `expired` is calculated when reading (drafts after 24 hours, waiting ones after 14
  days); the row goes 7 days later. At most 10 open crawl requests and 50 open scrape requests per user.
- Requests are never given to a model and use up no questions. Crawls count toward no limit of the user, but who may not scrape at all
  (a limit of 0) may not ask for a crawl either.
- **Lock order:** `install_settings` (administrators), user, request, then `crawl_sites` and `crawl_pages`, or `scrape_jobs`.

### Cases and watches

- **Case:** copies of answers, pages and notes of one user. The server copies them from its own tables, never from the browser, so
  a case cannot hold a made-up answer. The report is one HTML file with address, time and SHA-256 of each page. It checks every
  hash and quote against the saved page again.
- **Watch:** a word, an identifier or a site. The maintenance thread compares each newly saved page with the watches of its owner,
  and only what the version before did not have gives an alert. Watching never visits a site: changes are noticed only when a page
  is scraped or crawled again.

### Sites that are never opened

`blocklist.py` refuses two kinds of sites, before every request through Tor, redirects included:

- **On an abuse list**, as MD5 hashes only: Ahmia's public list, or one that an administrator uploads (`blocked_hosts.source`). Such sites are
  not even written to the crawler's directory. The comparison happens here, so nobody learns what we look at. A download of less than
  half the old size is refused. An upload with a wrong line is refused by its line number: the line could be a readable address.
- **Blocked here**, by an administrator, a stop term or an approved proposal (`crawl_sites.status`). This counts for users' scrapes too.

Subdomains and ports belong to their site. With `require_blocklist` (on by default) no onion site is opened before a list is loaded. The
state is kept in memory for ten minutes and read again after every change in this process. While a page is saved, the database is asked
again, so a site blocked during the request leaves nothing behind.

## Hidden pages

Any user can report a page (20 a day). It is hidden at once for everybody, until an administrator decides. Nothing is deleted unless an
administrator orders it, or sets a period after which old pages go, see below.

- **One rule for reading:** every query reads the view `visible_sessions`, never `scraping_sessions`. A test searches the code for the table
  name. Rows found through other tables (`page_fingerprints`, `alerts`, ...) must be joined with the view.
- **`removed_pages`** has a row per page that is or was hidden: `hidden`, `kept` if an administrator checked it and it is visible, `deleting` or `deleted`. `reason`
  is `report`, `admin`, `blocked_site` or `blocklist`. Blocking a site hides its pages in the same transaction, those checked before too.
  Unblocking brings none back: an administrator restores them one by one.
- **A person judges a page, not one saved version.** The decision covers every version of the address and every copy of the content (body or
  `content_sha256`), and `url_hash`, `body_sha256` and `content_sha256` keep both from coming back. Pages hidden because of their site have no
  hashes, else the default page of a web server would be refused everywhere.
- **Copies in answers and cases:** `Context.used` collects every page an agent saw, also through earlier answers, and saves it in `run_pages`
  before each model call; `case_item_pages` does it for cases. If one is hidden, the answer or entry shows "This used a page that was
  removed" instead, until the page is restored. A running task ends before its next step. A lookup that shows text without a page number as its source must
  call `context.use()`. `backfill.fill_page_links()` finds the pages of older answers once, by the numbers they name.
- **Races:** whoever saves a page first takes shared locks: the user, the entry of its site and its parents in `crawl_sites` (or the gap where it
  would be), the abuse list, and the three hashes in `removed_pages`. Blocking and reporting write there, so they wait and then find the new page.
  A deadlock between two reports is tried again.
- **`RemovalModel.sweep()`** runs every ten minutes and after each new list: pages of listed sites, and copies that were too many (2,000 at once).
- **Administrators see** number, host, reason, names, dates and the numbers of the cases on hold that use the page (`GET /admin/removed`), never
  title, address or content.
- **Two administrators:** `POST /admin/removed/hide` accepts `seen`, the state in which the caller saw each page (`visible` without a row), and
  answers 409 `changed` if one is different now. Nothing is hidden then.
- **A list that was uploaded can be removed** (`DELETE /admin/crawler/blocklist/upload`). What it hid stays hidden. `onion_refused` in the state of
  the list says that none is left although `require_blocklist` is on, so that no onion site is opened.

### Permanent deletion and cases on hold

- **Only `POST /admin/removed/delete` sets `deleting`**, for hidden pages. It takes the copies and versions along that restoring would bring back,
  and the administrator must confirm their number. `deletion_model.delete_next()` runs in the maintenance loop for up to 5 seconds a round.
- **One transaction per page.** A stop undoes it and the next round repeats it; the page is invisible from the first moment to the last. What the
  crawler's directory took over (title, link texts, addresses in messages) is cleaned before it, in steps that can be repeated, because saving a
  page locks those tables in another order.
- **`remove_content()` names every table.** A new column with a session id makes `test_deletion.py` fail until it is added in both places.
- **What stays in the database:** the row in `removed_pages` (number, hashes, who and when), empty jobs, requests, crawler pages, answers and case entries, the
  site itself in the directory, and all that people wrote themselves: questions, titles, notes, watches. `scrape_jobs.session_id` stays, so that
  an address that only led to the page is refused too.
- **What stays elsewhere:** backups, the log files of the database, unused space in its data files, and server log files.
- **A case on hold** (`cases.hold_at`) cannot be changed or deleted, except that entries can be added and it can be closed. The owner or an
  administrator sets it, only an administrator lifts it. Every page its entries depend on is kept, but may be hidden. A held copy of a deleted
  page keeps everything, because rows are deleted by page number.
- **Hold against deletion:** both lock the row in `cases`. Whoever comes second waits: the hold finds empty entries, or the page goes back to
  `hidden` and the log says so.
- **No late writes:** answers, steps, alerts and case entries take a shared lock on `removed_pages` before they are saved, and on the pages
  themselves, because one that was deleted for its age has no row in `removed_pages`.

Known limits: a link text or the address of a site that was first seen on a hidden page stays in the crawler's directory until the page is deleted, the site itself also after. An old answer that repeats
a page without naming its number is not found. Copies are recognised only if the content is the same, not if it is similar.

## Deleting old data

Off after an update and in a new installation. `keep_logs_days` (7-3650) and `keep_pages_days` (30-36500) in `PUT /admin/settings` turn it on;
turning one on or making it shorter needs `confirm_retention`, else 409 says how many entries and pages it would delete now.

- `services/retention.py` runs in the maintenance loop and reads the settings from the database each time. Logs: 5,000 entries a round. The log of
  what administrators did (`crawl_log`) is never deleted.
- **Pages:** five a round, one transaction each, with `remove_content(expired=True)`. It starts 7 days after the last change of the period (`WAIT_DAYS`), and everybody sees an alert until then, so
  that a mistake can be corrected. Each transaction locks the settings first: once switching it off is answered, no further page goes.
- **What stays:** every page that a case uses, on hold or not, also through an answer. Hidden pages too: an administrator decides about them.
- **Expired is not removed:** there is no row in `removed_pages`, so the page can be saved again. The crawler keeps its address but forgets the hash
  of its content, else a visit would find nothing new and save nothing.
- **Case against deletion:** the deletion locks the gap in `removed_pages`, the page, then `case_item_pages`. Adding to a case locks the
  first two as well, so the entry is refused, or the page stays.
- Not covered: scrapes that failed, addresses in the crawler's directory, chats.

## Comparing accounts

`linking` calls a shared wallet, e-mail or PGP key strong only if no other account on the two forums posted it, however few posts that
account has. Others are listed apart (`common_identifiers`). It sees at most the 100 newest saved pages of each forum.

It works only if `account_comparison` is on: off in a new installation, on after an update if forums were mapped already.

`linking` reads saved pages. Live lookup of accounts, and activity by time of day, are not built.

## Accounts and settings

- **First administrator:** only on the server, `python -m app.make_admin --if-empty`. No web page can claim an installation. After that,
  administrators add users and give or take the admin role in the panel. Registration is closed until an administrator opens it.
- **Setup link instead of a temporary password:** `setup_links` holds the SHA-256 of a random token, valid once and for 72 hours. A link
  made in the panel ends the old password and all logins at once. A link made on the server leaves the password until it is used,
  so that a mistake there cannot lock out the last administrator. Deactivating a user deletes the link, and the right to read crawled sites.
- **Administrator writes** go through `admin_transaction()`: it locks the one row of `install_settings`, then reads the actor again
  (active, admin, same `session_version`). Nobody can change the own account there. So two administrators who act on each other cannot
  both succeed, one always remains, and nothing has to be counted. Lock order: `install_settings`, `users`, the changed row, `crawl_sites`.
- **Names:** 3-20 letters, digits and `_`, unique without regard to case. `server`, `crawler`, `orchestrator` and `deleted` are reserved,
  because the log shows them. The inactive user `(deleted)` owns the pages of deleted users; its brackets keep the name free.
- **Settings** of the installation are one row, read through `SettingsModel` (kept for 10 s). `GET /about` shows some of them without a login:
  who runs the installation, whether registration is open, and how long logs and pages are kept, nothing else. Users can only be added once the operator is named.
- **Log:** `crawl_log` records changes to users, settings, crawler, agents and the abuse list, with the name at that time. It is written in
  the transaction of the change. Never passwords, tokens, keys, page titles or text; tasks of agents appear with their number only.

### Deleting a user

`DELETE /admin/users/<id>`, confirmed with the user name. Nobody can delete the own account, so an active administrator always remains.

1. **One transaction decides it** (`AccountModel.delete()`): the account is deactivated, password and e-mail address go, all logins end, waiting and
   running scrapes are deleted, and so is everything that belongs to the user alone: chats with their answers and requests, cases, watches, alerts.
   `users.deletion_at` marks the user. If one of the cases is on hold, nothing at all happens (409 `on_hold`). Such a user can only be deactivated.
2. **The maintenance loop does the rest** in steps of 500 that can be repeated (`finish_deletions()`), so a stop does no harm. Saved pages and finished
   scrapes go to `(deleted)`: others can still open them. Pages from the crawler, and the sites it saves for, go to the administrator who
   deleted the user, or to another active one. Then the row in `users` goes. Until then every change of this user is refused (409 `deleting`).

- **Columns that say who did something** (`ACTORS`) then point to `(deleted)`, not to NULL, which means the server or the orchestrator.
- **What stays:** the number in `request_logs` (with the client address) and `crawl_log`, there with the name at that time.
- **Hold against deletion:** both lock the rows in `cases`. The hold comes first and the deletion is refused, or it finds no case.
- **Requests on the way** passed the login check before the deletion. Whatever saves something of a user calls `require_active()` first (401).
  A running scrape finds its row in `scrape_jobs` gone and saves nothing.
- **Open sockets:** each joins a room of its user; `end_sockets()` closes them after a deletion, a deactivation, a new link and "end sessions".
- **A new column with a user** makes `test_user_deletion.py` fail until it says there what becomes of it.

## Limits per user

Administrators set a default for everybody (`PUT /admin/settings`) and exceptions for single users (`PUT /admin/users/<id>/limits`).
A value is a number, `"unlimited"` (NULL in the database), or for one user `"default"`. 0 allows nothing. Administrators are not exempt,
but can change their own limits. Every change is logged.

| Name | Default | Frees |
|---|---|---|
| `scrapes_per_hour` | 60 | When fewer than the limit were started in the last 60 minutes |
| `scrapes_per_day` | 300 | At midnight of the database |
| `active_scrapes` | 5 | When a scrape ends |
| `questions_per_day` | 200 | At midnight of the database |

- **One place.** `JobModel.create()` and `ChatModel.ask()` lock the row of the user, then ask `LimitModel`, then insert, in one transaction. So
  simultaneous requests, several logins or a second process cannot pass together. New ways to start a scrape must use `JobModel.create()`,
  with `cursor=` if they have a transaction of their own.
- **No counters in memory.** Scrapes are counted from `scrape_jobs`. Questions are counted in `users`, because deleting a chat deletes its
  questions, which used to give them back.
- **Ceilings of the server**, from the environment: `MAX_ACTIVE_JOBS_PER_USER` (50) caps `active_scrapes`, also if it is unlimited, and
  `MAX_ACTIVE_JOBS` (200) is for everybody together. The second is not locked: users who start at the same instant can pass it by a few.
- **Lowering a limit** stops nothing that waits or runs. It only refuses new work.

| Scrape | Counts per hour and day |
|---|---|
| Answered with an earlier result (`reused`) | No. While it waits it does, because nobody knows yet |
| The same address again while it still waits or runs | No: it is the same job |
| Several attempts of one scrape | Once |
| Cancelled | No, if no attempt was made. Else yes, because the site was probably contacted |
| Failed after the site was contacted, or given up after crashes | Yes |
| Refused before the first contact (abuse list, blocked site, removed page), or Tor was away until the end | No, unless an earlier attempt reached the site |

Never counted: the crawler (it belongs to the installation and has its own limits per day and site), loading the abuse list, watches (they
only compare pages that are saved anyway), reading saved pages, and tasks that administrators give to agents outside the chat (a daily
number of their own). At a limit, an address that somebody saved already cannot be requested either.

A refusal is `LimitReached`, answered in `run.py`: 429 with `Retry-After`, `code: "limit_<name>"`, `name`, `limit`, `used` and `reset_at` (Unix
seconds, null for `active_scrapes`). 403 with `code: "not_allowed"` if the limit is 0. If several limits are reached, it names the one that
lasts longest. `QueueFull` is 429 with `code: "queue_full"`. `GET /limits` shows users their own numbers.

**After an update from an older version** scrapes are limited to 60 an hour and 300 a day, which were unlimited before; 5 in progress and 200
questions a day are as before. Administrators can choose "unlimited". `MAX_ACTIVE_JOBS_PER_USER` in `.env` is now only the ceiling:
who had set it above 5 must enter that number in the panel too. Scrapes of the hour and day before the update count, questions start at 0.

## Provenance

Times leave the API as Unix seconds or as ISO 8601: `fetched_at` in UTC with `Z`, all others in the server's local time with its
offset. The database and the app must therefore use the same time zone.

`page_captures` has the UTC fetch time, SHA-256 of the exact bytes received, charset, and response headers (cookie
values and embedded files removed). `removed_data` counts the embedded files replaced in the HTML, and `is_exact` is then 0: the saved
text cannot give the received hash again. `saved_sha256` is the hash of the saved text in UTF-8, so that later changes are noticed
anyway; it is NULL for pages from before migration 011. Case reports say which of the two was checked. If `is_exact` is 1, the saved HTML (`scraping_sessions.soup_data`: base64 of gzip of UTF-8) encoded
with `charset` gives that hash again. Extracted values are observations; `relation` is an inference and is
calculated on request, never stored.

## Database

`migrations/` creates everything, in an empty database too:

- `000_base.sql`: `users`, `roles`, `user_settings`, `api_keys`, `user_gemini_api_keys`, `request_logs`,
  `scraping_sessions` and its `scraped_*` tables. Rebuilt from the queries in the code, because the original definition
  was lost. Existing tables are left as they are.
- `001_scrape_jobs.sql`: the queue.
- `016_retention.sql`: `install_settings.keep_logs_days`, `keep_pages_days` and `keep_pages_since`, `users.deletion_at` and `deletion_by`, a key on
  `scraping_sessions.scraped_at`.
- `015_chat_requests.sql`: `chat_requests`, `site_users`, three settings. `scrape_jobs.status` can be `cancelled`.
- `014_case_hold.sql`: `cases.hold_at` and `hold_by`, and keys on the page number in `scrape_jobs`, `crawl_pages` and `alerts`.
- `013_removed_pages.sql`: `removed_pages`, `run_pages`, `case_item_pages`, the view `visible_sessions`, `blocked_hosts.source`, three settings,
  and `install_settings.page_links_filled`. **A migration that adds a column to `scraping_sessions` must create the view again** (a test checks
  it). The database user needs CREATE VIEW, which "all privileges on this database" includes.
- `012_limits.sql`: four columns of `install_settings`, `user_limits`, `scrape_jobs.counted`, `users.questions_day` and `questions_today`.
  `scrape_jobs.api_key_id` may be NULL.
- `011_saved_copy.sql`: `page_captures.removed_data` and `saved_sha256`.
- `010_job_alerts.sql`: `scrape_jobs.failure_seen`.
- `009_accounts.sql`: `install_settings`, `setup_links`, `users.session_version`, `crawl_log.actor` and `area`, the user `(deleted)`.
- `008_investigation.sql`: `cases`, `case_items`, `watches`, `alerts`, `blocked_hosts`, and markers for work done on a page.
- `007_chats.sql`: `chats`, `agent_runs.chat_id`.
- `006_agents.sql`: `agent_settings`, `agent_runs`, `forum_maps`, `crawl_sites.priority`.
- `005_plain_layout.sql`: `page_captures.plain_signature`.
- `004_no_repeats.sql`: `page_captures.content_sha256`, `crawl_sites.all_languages`.
- `003_crawler.sql`: `crawler_settings`, `crawl_sites`, `crawl_pages`, `crawl_captures`, `crawl_links`, `crawl_log`.
- `002_page_fingerprints.sql`: `page_captures`, `page_fingerprints` (readable values), `similarity_index`.

`app/migrate.py` uses a connection of its own that waits up to an hour for one statement. Until it is done, every request except
`/health/*` gets 503 with `code: "updating"` (`failed` says whether the update stopped), because new code would ask for columns that do not exist yet.

Tables in 001 and 002 have no foreign keys, because an older database may use another id type. Deleting a session must
therefore delete its rows there too: use `deletion_model.remove_content()`. Saving reads the real
column sizes from `information_schema` and shortens text to fit.

## Security

- Login: signed cookie (`HttpOnly`, `SameSite=Lax`, `Secure` in production), bcrypt, failure limits per account and address.
- Writes with an `Origin` from another site are refused. nginx sends a Content-Security-Policy.
- Every request and socket event with a login goes through `load_user()`: the account must be active and `users.session_version` must equal
  the version in the cookie. Raising it ends all logins of a user: a password change, a setup link, a deactivation or deletion, "end sessions".
- Roles (`user`, `admin`, `LEA`) are read from the database per request. Everything under `/admin` needs `admin`.
  `LEA` exists only in older installations and is never given.
- There are no API keys at present: only a login gives access. Old rows in `api_keys` open nothing. Wrong setup links count as failed logins; at most 10 new accounts per address and hour.
- Client address: `ProxyFix` with `TRUSTED_PROXIES`. It must equal the number of proxies in front of the app: too low and
  all users share one address (and its login limit), too high and clients can fake theirs.

## Installation with Docker

`compose.yml` starts everything on one computer; `deploy/compose.server.yml` adds Caddy for HTTPS.

```mermaid
flowchart LR
  V[Visitor] --> C[caddy, server only] --> N[frontend: nginx] --> B[backend]
  subgraph inside[network inside: internal, no route out]
    N
    B --> D[(db)]
    B --> O[ollama, optional]
    B --> T[tor]
  end
  T --> I[Internet]
```

- **Only Tor gets out.** `inside` is `internal: true`, so Docker gives it no gateway. Backend, database and model are in no other network, and
  their name server is one that does not exist, because older Docker versions passed names on.
- **nginx** contacts nobody but the backend, so the following is a second line of defence. On a server it is only in internal networks too. On one
  computer it also needs `edge`, since a port cannot be published otherwise, and `edge` has a way out. Its packets therefore start
  with a TTL of 1: they reach direct neighbours, and the next router drops them. **This stops ordinary connections, not an attacker** who
  runs own code in this container, because a program may set another TTL. Switching off masquerading on `edge` stops that one too where
  nobody else translates addresses, but not on Docker Desktop (measured). `deploy/check_network.sh` tests exactly this.
- **Secrets** are made by `init` before every start, and only if they are missing. If one is missing beside a database, nothing starts. The files are
  complete or absent, and a second start at the same time cannot replace them. The backend cannot see the root password.
- **Address of a visitor:** nginx *replaces* `X-Forwarded-For` with the address it sees, or, behind Caddy, with the one that Caddy reports. So
  the backend always has exactly one trusted proxy. nginx believes the header from anybody in server mode, which is safe only because it then
  publishes no port.
- **One backend process**, for the reasons in "Decisions". It is the gevent server of Flask-SocketIO, not gunicorn: there is no number of workers to
  set wrong, and it is the same server as in development.
- **Images** are built from the top folder, so that the licences get in. The `Dockerfile.dockerignore` files list what may enter, not what may not.

## Decisions

| Decision | Why |
|---|---|
| Job queue in MySQL, not Redis/Celery | No new infrastructure, and saving a result and finishing its job can be one transaction |
| Polling is the truth, sockets the hint | A lost socket used to lose the scrape |
| Workers inside the web process | One deployment unit. Claims are safe with more processes, but live updates and login limits are per process |
| Rotation by SOCKS login | The former control-port code used the wrong port and never worked |
| MinHash bands in MySQL, not a vector database | Exact-key lookups are what MySQL is good at. Measured up to 100,000 pages. Consider a vector index only for meaning-based search (AI embeddings) |
