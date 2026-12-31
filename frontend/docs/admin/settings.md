# Settings

## In the app

An administrator finds these under **Administration**, **Settings**. They work at once.

| Name | Meaning |
|---|---|
| Operator, Contact | Who runs this installation and how to reach them. Needed before you add users or open registration |
| Contact for abuse reports, Purpose | Optional |
| People can create an account themselves | Off at first. See [Users](users.md) |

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

`GENAI_MASTER_KEY` and `GENAI_SALT` protect a Gemini key saved in a profile. That key is not used for anything at present.

The remaining settings are in `app/config.py`.
