# Install on Linux or by hand

Use this if you are not on Windows, or if you already have a database. These steps are less tested than the
[Windows setup](install-windows.md).

## What you need

- Python 3.11 or 3.13, Node.js 22 or newer
- MariaDB 11.4. MySQL 8 is meant to work but was not tested
- Tor, listening on port 9050. The `tor` package of most Linux systems does this by default

## 1. Database

Run this as the database administrator, with your own password:

```sql
CREATE DATABASE forensiscrape CHARACTER SET utf8mb4;
CREATE USER 'forensiscrape'@'localhost' IDENTIFIED BY 'your-password';
GRANT ALL ON forensiscrape.* TO 'forensiscrape'@'localhost';
```

The backend creates and updates the tables itself each time it starts.

## 2. Backend

```bash
git clone https://github.com/lakshaytyagi111/ForensiScrape.git
cd ForensiScrape/backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
```

In `.env`, fill in `DB_PASSWORD` and `SECRET_KEY`. The other values fit the steps above; [Settings](../admin/settings.md) explains each.
With a web server in front of the backend, set `TRUSTED_PROXIES` too. Create the secret key with:

```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
```

Then start it:

```bash
.venv/bin/python -m app.run
```

## 3. Frontend

In a second terminal:

```bash
cd ForensiScrape/frontend
npm ci
DEV_LOCAL=1 npm run dev
```

`DEV_LOCAL=1` keeps the page reachable from this computer only. Open [http://localhost:5173](http://localhost:5173).

## 4. Check it

[http://localhost:5000/health/ready](http://localhost:5000/health/ready) should answer `"database": true` and, after a short while, `"tor": true`.

Next: [First steps after installing](first-run.md)
