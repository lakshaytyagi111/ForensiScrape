# ForensiScrape

Saves public web pages, mainly onion sites, through the Tor network, and helps you see what is in them and which sites belong together.
You install it on your own computer or server; there is no central service.

**Status: in development.** Features and the database can still change. Do not rely on it as your only record.

## Who it is for

People who are allowed to look into such sites as part of their work: security teams, investigators, journalists and researchers.

## What it does

- Opens pages only through Tor, and keeps the HTML with its time, address, response headers and SHA-256 hash
- Finds wallets, e-mail addresses, PGP keys and other contacts. Addresses with a checksum are verified
- Finds the same site at another address, and sites that share an operator's wallet or key, with the evidence next to it
- Crawls sites that an administrator approved, slowly and within limits
- Cases, reports, and alerts when a page changes
- Accounts that your own administrators manage, with one-time links instead of passwords to pass on, and a log of what they change
- Optional: a chat about the pages you saved, with a language model on your own computer (Ollama)

## What it does not do

- It does not log in, fill in forms, solve captchas, or download pictures and files. So it sees only what a visitor sees without an account
- It does not prove who runs a site. Similar pages and matching accounts can have harmless reasons
- The chat can be wrong. It was measured on a few made-up pages only
- Known abuse sites are blocked only after an administrator loads the list, and no list is complete
- Saved pages, chats and cases are stored unencrypted, and nothing is deleted after a certain time
- Accounts can be deactivated but not deleted yet, and there are no limits per user
- Running it on a server is untested. Do not put it on the internet yet
- It has run on Windows. Linux is less tested, and the installation with Docker is new: nobody has used it with real data yet

Known problems are listed in [backend/docs/TECHNICAL_DEBT.md](backend/docs/TECHNICAL_DEBT.md).

## Install

- [On Windows](frontend/docs/getting-started/install-windows.md)
- [With Docker](frontend/docs/getting-started/install-docker.md), on Linux, macOS or a server
- [By hand](frontend/docs/getting-started/install-other.md)

Then follow [First steps after installing](frontend/docs/getting-started/first-run.md). All guides are in
[frontend/docs](frontend/docs/README.md); the app shows them too.

## Take part

[CONTRIBUTING.md](CONTRIBUTING.md) explains how to run the checks and send a change. Report security problems as described in
[SECURITY.md](SECURITY.md), not in a public issue.

| Folder | Contents |
|---|---|
| [backend](backend) | Python, Flask, MariaDB: scraping, analysis, crawler, agents |
| [frontend](frontend) | React, TypeScript: the web pages, and the user guides |

## Disclaimer

ForensiScrape is intended for lawful, authorised security research and forensic work. It collects pages from unknown sites, which can hold illegal, harmful or personal content. Whoever installs it runs it, and is responsible for following the laws that apply to them and to their users. The authors run no service, receive no data from installations and give no legal advice. Results, including related sites, matching accounts and answers of a language model, are leads and can be wrong. The software comes without warranty; see LICENSE. This text explains the project and does not change the licence.

## Licence

[Apache License 2.0](LICENSE). Licences of the packages it uses: [backend](THIRD_PARTY_NOTICES),
[frontend](frontend/public/THIRD_PARTY_NOTICES.txt).
