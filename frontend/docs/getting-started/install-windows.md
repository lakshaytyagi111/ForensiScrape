# Install on Windows

This runs everything on your own computer. Nobody else can reach it. You do not need administrator rights, except to install
Node.js if you do not have it.

## What you need

- 64-bit Windows 10 or 11, and 2 GB of free disk space. The optional chat needs about 8 GB more
- An internet connection
- [Node.js](https://nodejs.org) 22.12 or newer, and [Python](https://www.python.org/downloads/) 3.13 or 3.11.
  If one is missing, the setup offers to install it and asks you first

The database (MariaDB) and Tor are downloaded for you and checked. They stay inside the project folder.

## 1. Get the code

Download the project as a ZIP file from its GitHub page (**Code**, then **Download ZIP**) and unpack it, or use `git clone`.

Choose a short place such as `C:\ForensiScrape`. Do not use a network drive, or a folder that OneDrive copies to the cloud.

## 2. Start

Double-click **`start.cmd`** in the project folder. Windows may warn about a file from the internet, because it is not signed.

The first start takes several minutes: it downloads the programs and packages, creates an empty database, and writes random
passwords to `backend\.env`. Later starts take seconds.

Wait for `database: True`. The first time, your browser then opens a page where you choose the password of the first administrator,
`admin`. The window shows the same link. It works once, within 72 hours. Do not share it: whoever opens it first controls the installation.
If you do not use it, the next start shows a new one.

After that, `start.cmd` opens [http://localhost:5173](http://localhost:5173). Scrapes also need `Tor: True`, which can take a minute longer.

If something fails, the window says why. Solve it and double-click `start.cmd` again: finished steps are not repeated, and an existing
database or `.env` is never replaced.

## 3. Stop

Press **Ctrl+C** in the window, or double-click **`stop.cmd`**. If you close the window instead, the app keeps running in the
background until you run `stop.cmd` or start it again.

## 4. Optional: the language model

The chat needs [Ollama](https://ollama.com/download). Install it and get the model, a download of about 7 GB:

```powershell
ollama pull gemma4:e4b
```

It was tested on a graphics card with 6 GB of memory. Everything except the chat and the agents works without it.

Next: [First steps after installing](first-run.md)

## Special cases

**The computer cannot download the database or Tor.** The error message shows the address of the file. Download it on another
computer and put it into `backend\.local\downloads` without renaming it. It is checked in the same way. The Python and frontend packages
still need internet.

**Another program uses a port.** Before the first start, choose other ports in PowerShell. They are kept in `backend\.env`:

```powershell
.\start.cmd -DatabasePort 3407 -TorPort 9350 -BackendPort 5300 -FrontendPort 5273
```

After the first start, change `DB_PORT`, `TOR_SOCKS_PORT`, `BACKEND_PORT` or `FRONTEND_PORT` in `backend\.env` instead. For `FRONTEND_PORT`, also
change the port in `ALLOWED_ORIGINS`.

**You want to use another Tor program**, such as the one of Tor Browser:

```powershell
.\start.cmd -Tor "D:\Tor Browser\Browser\TorBrowser\Tor\tor.exe"
```
