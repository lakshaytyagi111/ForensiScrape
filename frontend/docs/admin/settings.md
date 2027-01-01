# Settings

## In the app

An administrator finds these under **Settings** in the menu. They work at once.

### The abuse list

**Load the list from Ahmia** downloads it through Tor. Load it again now and then. If you have a list of your own, or Ahmia cannot be reached, open
**Upload a list of your own** and choose a text file:

- one MD5 hash of an onion address per line, as Ahmia publishes it, at most 400,000 lines. Never upload readable addresses: such a file is refused;
- it replaces the file uploaded before, not the list from Ahmia. Both are used together;
- **Remove the uploaded list** takes it away again. Entries that Ahmia lists too stay blocked, and pages hidden because of it stay hidden. If no other
  list is loaded, no onion site is opened until you load one, unless you changed that below.

Saved pages of sites on a new list are [hidden](hidden-pages.md) at once.

### Stop terms

One per line. The crawler blocks a site with one of them in a title or heading and does not save the page. A scrape of a user is only not saved. **The terms at the
start are English only**: add those of the languages you work with.

### The other settings

| Name | Meaning |
|---|---|
| Operator, Contact | Who runs this installation and how to reach them. Needed before you add users or open registration |
| Contact for abuse reports, Purpose | Optional |
| People can create an account themselves | Off at first. See [Users](users.md) |
| Open onion sites only when the abuse list is loaded | On. If you switch it off and no list is loaded, known abuse sites are not blocked. A loaded list is always used |
| Use the stop terms for scrapes of users too | On. A page with a stop term in its title, description or headings is not saved. The site is not blocked |
| Allow comparing forum accounts | Whether `@linking` of the [agents](agents.md) works. Off in a new installation; one that already used forum maps keeps it on. It processes personal data, so check your law first |
| Who may scrape from the chat, who may ask for a crawl | Everyone. Can be kept to administrators or switched off. A crawl that a user asks for always waits for your [approval](crawler.md) |
| Most pages in a crawl request of a user | 50. Administrators are not bound by it |
| Keep the request log (days), Keep saved pages (days) | Empty, so nothing is deleted. See below |
| Scrapes an hour | 60 for each user, counted over the last 60 minutes |
| Scrapes a day | 300 for each user, until midnight of the database |
| Scrapes at the same time | 5 for each user, waiting or running |
| Questions a day | 200 for each user in the chat |

Each limit can be a number, unlimited, or none allowed. They apply to everybody, also to administrators; for one person you can set
[something else](users.md). The crawler does not count. Lowering a limit stops nothing that already waits or runs.

**If you update from an older version:** 60 scrapes an hour, 300 a day and 5 at the same time now apply to every user, and also count the scrapes of
the hour and day before the update. Before, only the scrapes at the same time were limited. Change the numbers here if your users need more.
`MAX_ACTIVE_JOBS_PER_USER` in `.env` is now only the ceiling that no limit can pass. If you had raised it there, enter your number here as well.

### Delete old data automatically

Both fields are empty at first, also after an update: then nothing is deleted by itself.

| Field | What is deleted | What stays |
|---|---|---|
| Keep the request log, 7 to 3650 days | Older entries about who opened what kind of page, with the IP address. Starts at once | The admin log |
| Keep saved pages, 30 to 36500 days | Older pages of all users, with everything found in them. Starts 7 days after the last change | Pages in a [case](../using/cases.md), and [hidden pages](hidden-pages.md) |

If you enter a number or lower it, the app first says how much that deletes now, and saves nothing until you confirm. Until the
deletion starts, all users see a message and can put the pages they need into a case. A higher number, or an empty field, needs no confirmation.

**What is deleted cannot be brought back, except from your backups.** The app does not touch those, so delete old ones yourself. Some laws ask you to delete such data
after some time, others to keep it. The privacy page shows both numbers.

The policy and privacy pages show the texts, so **anyone who can open the login page can read them**. Read both pages and change what does
not fit your installation: they are in the folder `legal` of the frontend.

## In the file .env

With Docker, see [Install with Docker](../getting-started/install-docker.md): it uses another `.env`, in the top folder, and sets most of this itself.

All other settings are in the file `.env` in the backend folder. The Windows setup creates it; otherwise copy `.env.example`. Restart the app after a change.

**Never share this file or add it to Git.** It holds the passwords of your installation.

### Required

| Name | Meaning |
|---|---|
| `SECRET_KEY` | Protects logins. At least 32 random characters. Changing it logs everybody out |
| `DB_HOST`, `DB_PORT` | Where the database is |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD` | Name and login of the database |
| `DB_CHARSET` | `utf8mb4` |

### Often changed

| Name | Default | Meaning |
|---|---|---|
| `FLASK_ENV` | `development` | `production` on a server with HTTPS. Login then works over HTTPS only |
| `SITE_ADDRESS` | none | Where users open the app, for example `https://forensics.example.org`. `http://` is accepted for `localhost` only |
| `ALLOWED_ORIGINS` | `SITE_ADDRESS`, else `http://localhost:5173` | Only if there is more than one address: all of them, separated by commas |
| `TRUSTED_PROXIES` | 1 | Number of web servers in front of the backend. 0 on your own computer |
| `OLLAMA_URL` | `http://127.0.0.1:11434` | Where Ollama runs. Only local and private addresses are accepted |
| `TOR_SOCKS_HOST`, `TOR_SOCKS_PORT` | `127.0.0.1`, 9050 | Where Tor listens |
| `TOR_ROTATE_AFTER` | 10 | Requests until a new Tor path is used |
| `SCRAPE_REUSE_HOURS` | 24 | How long a result is reused. 0 is never |
| `SCRAPE_WORKERS` | 3 | Scrapes at the same time |
| `CRAWLER_WORKERS` | 2 | Sites crawled at the same time |
| `MAX_ACTIVE_JOBS_PER_USER` | 50 | Ceiling for the limit **Scrapes at the same time**, also if it is unlimited |
| `MAX_ACTIVE_JOBS` | 200 | Scrapes of all users together that can wait or run. Above it the app answers *The system is busy* |

`GENAI_MASTER_KEY` and `GENAI_SALT` protect Gemini keys that older versions saved. They are not used, and none can be entered any more.

The remaining settings are in `app/config.py`.
