# Start here

ForensiScrape saves public web pages, mainly onion sites, through the Tor network. It keeps proof of what it received,
finds contacts and wallets in it, and helps you see which sites belong together. Use it only for lawful, authorised research.

## Your first hour

1. [Install it on Windows](getting-started/install-windows.md), [with Docker](getting-started/install-docker.md) on Linux, macOS or a server, or
   [by hand](getting-started/install-other.md).
2. [Set it up](getting-started/first-run.md): administrator, abuse list, and your first saved page.
3. [Ask the investigator](using/chat.md) about what you saved.

If something does not work, see [Problems and solutions](help/troubleshooting.md).

## How it fits together

| Part | What it does |
|---|---|
| Frontend | The pages you see in the browser |
| Backend | Does the work: scraping, analysis, crawler, agents |
| Database (MariaDB) | Keeps accounts, saved pages, chats and cases |
| Tor | Every visit to a website goes through it. Without Tor nothing is fetched |
| Ollama, optional | Runs the language model for the chat on your own computer |

The code is in one project, [ForensiScrape](https://github.com/lakshaytyagi111/ForensiScrape), with the folders `backend` and `frontend`.

## Words used here

- **Scrape**: open one page once and save it.
- **Crawler**: visits approved sites by itself and follows their links. Only administrators control it.
- **Saved page**: the HTML as received, with its time, address and SHA-256 hash. Pictures and files are never downloaded, and
  files embedded in the page are removed before saving.
- **Fingerprint**: a short description of a page's structure, text or contacts, used to recognise the same site at another address.
- **Agent**: a language model with one task. It reads and proposes; a person decides.
