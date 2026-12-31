# Problems and solutions

On Windows the log files are in `.local\logs`. The file that ends in `.err.log` usually names the cause.

## Installing and starting

| Message or problem | What to do |
|---|---|
| `Missing: …` | This file is not there. For `.env` or `.venv`, run `setup-local.ps1`. For `tor.exe`, see [step 4](../getting-started/install-windows.md) |
| `Port … is already in use` | The app is probably running in another window. Otherwise another program uses this port |
| `MariaDB is missing` | The ZIP was unpacked one folder too deep. The file must be `.local\mariadb\bin\mariadbd.exe` |
| `Python 3.13 or 3.11 is missing` | Install one of them. It can stay next to a newer Python |
| `Creating the database failed` | A half-made `.local\data` may be left. If you never used the app, delete that folder, then run the setup again |
| `Tor: False` for more than a minute | Your network may block Tor. Test with Tor Browser |
| *ForensiScrape is being updated* | The database is changed to a new version. The page continues by itself. If it says that this failed, look at `backend.err.log` |
| *Cannot reach the server* | The backend is still starting or has stopped. Look at its window and `backend.err.log` |

## Scraping

| Message | Meaning |
|---|---|
| Could not reach the site. It may be offline | Onion sites are often down. Try later |
| The site was too slow to respond | Same. A second try uses another Tor path |
| Waiting for Tor to come back | The scrape continues by itself when Tor works again |
| This onion address is not valid | A character is missing or wrong. Copy it again |
| This is an old v2 onion address | These no longer exist. Look for the site's new 56-character address |
| This URL is a file, not a web page | Files are never downloaded |
| This site is on the list of abuse sites | It is never opened. There is no way around this |
| No API key to choose | Create one. Keys end after 30 days |

## Chat and agents

| Message or problem | What to do |
|---|---|
| The agents are switched off | An administrator presses **Start** on the **Agents** page |
| Ollama does not answer | Start Ollama |
| The model list is empty | Run `ollama pull gemma4:e4b` |
| The computer may be short of memory | Close other programs and ask again |
| It does not find something you saw | Name the page number. Check under **My Scraps** that *you* saved this page |

## Accounts

| Problem | What to do |
|---|---|
| Too many failed logins | Wait 15 minutes |
| No **Sign Up** or **Register** | Registration is closed. An administrator [adds you](../admin/users.md) |
| The setup link is not valid | It works once, for 72 hours, and a newer link replaces it. Ask for a new one |
| The setup page asks for the link again | After a reload the link must be opened again |
| You were logged out suddenly | Your password was changed, or an administrator ended your sessions or changed your account. Log in again, or ask them |
| No **Crawler**, **Agents** or **Administration** in the menu | They are for administrators. Another administrator can give you the role |
| Forgotten password | An administrator makes a new setup link. If none can log in, see [Users](../admin/users.md) |
