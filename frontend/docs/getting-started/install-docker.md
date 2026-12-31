# Install with Docker

For Linux, macOS, or a server. Docker starts all parts, makes the passwords, and keeps the app away from the internet except through Tor.
On Windows, the [Windows setup](install-windows.md) is easier.

**New:** starting, restarting, backup, restore and HTTPS with a test certificate were tried with Docker Desktop on Windows. Not tried yet: a scrape
through Tor in the containers, a Mac, and a public server with a real certificate. Keep backups.

## What you need

- Docker Engine 25 or newer with Docker Compose 2.24.4 or newer (`docker compose version`), or Docker Desktop
- About 3 GB of disk space, and more for the pages you save. The language model needs about 10 GB more

## Start it

```bash
git clone https://github.com/lakshaytyagi111/ForensiScrape.git
cd ForensiScrape
docker compose up -d
docker compose exec backend python -m app.make_admin YOUR_NAME
```

The first start takes some minutes. If the last command says that the database is not ready, repeat it after a moment. It prints a line
that starts with `SETUP_LINK=`. Open the address after it: it works once, for 72 hours. Do not save or send it.

The app is at [http://localhost:8080](http://localhost:8080), and only this computer can open it. Continue with step 2 of
[First steps after installing](first-run.md). Where a guide says `.venv/bin/python`, write `docker compose exec backend python`.

If port 8080 is taken, write `FRONTEND_PORT=8090` in a file named `.env` in the top folder, and run `docker compose up -d` again. Other
[settings](../admin/settings.md) go there too: `SCRAPE_WORKERS`, `CRAWLER_WORKERS`, `SCRAPE_REUSE_HOURS`, `MAX_ACTIVE_JOBS`,
`MAX_ACTIVE_JOBS_PER_USER`, `LOG_LEVEL` and `TZ`, for example `TZ=Europe/Berlin`. Choose `TZ` before the first start: saved times do not move with it.

## Useful commands

Run them in the top folder.

| Command | What it does |
|---|---|
| `docker compose ps` | Shows what is running |
| `docker compose logs --tail 100 backend` | The latest messages. `tor`, `db`, `frontend` and `init` have their own |
| `docker compose down` | Stops everything and keeps the data |
| `docker compose down -v` | **Deletes everything**: accounts, saved pages, passwords |

## Language model, optional

Everything except the chat and the agents works without it.

**Linux.** Download the model, about 7 GB, then start it. The download does not go through Tor.

```bash
docker compose run --rm download-model
docker compose --profile model up -d
```

Without a graphics card it is very slow. For one from NVIDIA, install the NVIDIA Container Toolkit and write
`COMPOSE_FILE=compose.yml:deploy/compose.gpu.yml` in `.env`.

**macOS.** Containers cannot use the graphics chip. Install [Ollama](https://ollama.com) normally, run `ollama pull gemma4:e4b`, write
`COMPOSE_FILE=compose.yml:deploy/compose.host-model.yml` in `.env`, and run `docker compose up -d`.

## On a server, for several people

You need a domain name that points to the server, and the ports 80 and 443 open to your users. Write this in `.env` in the top folder:

```
COMPOSE_FILE=compose.yml:deploy/compose.server.yml
SITE_ADDRESS=https://forensics.example.org
```

Then run `docker compose up -d`. Caddy, a small web server in front, gets the HTTPS certificate from Let's Encrypt and renews it. Your domain
name then appears in public lists of certificates.

- **Use an IPv4 address only** (an `A` record and no `AAAA` record). With IPv6, Docker can hide who a visitor is, and one person who types wrong
  passwords would lock out everybody.
- **For a name that exists only in your network**, add the line `CADDY_TLS=tls internal`. Browsers warn until the root certificate of
  Caddy is installed on the computers: `docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt .`
- **Do not put another proxy or CDN in front.** The app would see its address instead of the visitors' addresses.
- Docker opens its ports past firewalls such as `ufw`. To limit who can reach the server, use the firewall of your provider or network.
- To combine files, put more of them in `COMPOSE_FILE`, with `:` between them.
- Enter your name and contact before others use it: **Administration**, **Settings**.

## Backup

```bash
docker compose run --rm backup
```

This works while the app runs. It writes a folder such as `backups/2026-12-31T093000Z` with the database, the passwords and the keys.
**It holds everything, private chats included, and is not encrypted.** Copy it to another computer, encrypted, and delete old ones yourself.
`BACKUP_DIR` in `.env` chooses another folder.

## Restore

```bash
docker compose stop frontend backend
docker compose run --rm restore 2026-12-31T093000Z
docker compose up -d
```

This replaces the whole database with the one from the backup. The present one is saved as a new backup first. On a new computer, run
`docker compose up -d` once, copy the backup into `backups`, then do the same.

**If the start stops with "these passwords or keys are missing"**, the database is still there but its passwords are lost. Take the latest backup
of this same installation:

```bash
docker compose run --rm --no-deps restore --secrets 2026-12-31T093000Z
docker compose up -d
```

## Update

```bash
docker compose run --rm backup
git rev-parse HEAD
git pull
docker compose up -d --build
```

Write down what the second command prints: it is your old version. The database is changed by itself, and the pages wait until that is done.
New versions of Tor and of the other parts come with updates of the project. `docker compose build --pull --no-cache tor` gets the newest Tor at any time.

**To go back**, an older version needs the older database:

```bash
docker compose stop frontend backend
git checkout THE_OLD_VERSION
docker compose run --rm restore THE_BACKUP
docker compose up -d --build
```

What was added after the backup is then only in the new backup that the restore made. Later, `git checkout main` returns to the newest version.
Do not change the version of MariaDB in `compose.yml` yourself: an older one cannot open the data of a newer one.

## What protects what

- The backend, the database, and the language model are in a network without a way out. Only the Tor container is connected to the
  internet, so an error in the app cannot visit a site directly.
- The web server, nginx, passes requests on to the backend and contacts nobody else. On a server it has no way out either. On your own computer
  its ordinary connections to the internet are stopped, but somebody who breaks into this one container could get around that.
- This does not separate them from **your own computer**: programs on it that listen on all addresses can be reached from the containers.
- The passwords are made on the first start, in two Docker volumes. The app never sees the main password of the database.
  Administrators of the computer, and everybody who may use Docker on it, can read everything.
- Only one backend may run. Do not use `--scale`.
