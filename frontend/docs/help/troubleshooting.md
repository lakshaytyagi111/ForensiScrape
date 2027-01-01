# Problems and solutions

On Windows the log files are in `backend\.local\logs`. The file that ends in `.err.log` usually names the cause.

## Installing and starting

| Message or problem | What to do |
|---|---|
| `Port …, needed for …, is used by …` | Close the program that is named, or [choose another port](../getting-started/install-windows.md) |
| `ForensiScrape is already running in another window` | Use that window, or run `stop.cmd` |
| `Python 3.13 is missing` or `Node.js … is missing` | Answer `y` to install it, or install it yourself and start again. Python can stay next to a newer version |
| `Downloading … failed` | Check the internet connection and start again. You can also [download the file yourself](../getting-started/install-windows.md) |
| `… is not the expected file` | The download is damaged or was changed, so it was not used. Do what the message says |
| `Creating the database failed` | Look at the messages above it and start again. Nothing half-made is kept |
| `There is a database in … but no .env` or `There is a .env, but no database` | They belong together. Put back the missing one from your [backup](../admin/maintenance.md) |
| The app still runs after its window was closed | Run `stop.cmd` |
| `Tor: False` for more than a minute | Your network may block Tor. Test with Tor Browser |
| *ForensiScrape is being updated* | The database is changed to a new version. The page continues by itself |
| *The update did not finish* | Do not delete anything. Look at the last lines of `backend\.local\logs\backend.err.log`, or tell the operator |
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
| The abuse list is not loaded yet | An administrator loads it on the **Crawler** page |
| This site is blocked in this installation | An administrator, or a stop term, blocked it. Ask them if you need it |
| This page was not saved, because it contains a term the operator excluded | An administrator chose these [terms](../admin/crawler.md) |
| This page was removed here | Somebody reported it, or an administrator hid it. An administrator can [show it again](../admin/hidden-pages.md) |
| You have reached your limit of … | Wait until the time shown, or ask an administrator for [more](../admin/users.md) |
| You can have … in progress | Wait until one of your scrapes has ended |
| Your account may not start scrapes | An administrator set this limit to none. Ask them |
| The system is busy | Too many scrapes of all users are waiting. Try again in a few minutes |

## Chat and agents

| Message or problem | What to do |
|---|---|
| The agents are switched off | An administrator presses **Start** on the **Agents** page |
| Ollama does not answer | Start Ollama |
| The model list is empty | Run `ollama pull gemma4:e4b` |
| The computer may be short of memory | Close other programs and ask again |
| It does not find something you saw | Name the page number. Check under **My Scraps** that *you* saved this page |

## Scrape and crawl requests in the chat

| Message | What it means |
|---|---|
| Scraping from the chat is switched off here | Use the page **Start Scrap**. An administrator can [change it](../admin/settings.md) |
| An administrator has paused or blocked this site | The crawler may not visit it. Ask them if you need it |
| This request has expired | Nothing was opened. Press **Ask again** |
| At most … pages are allowed now | An administrator lowered the number after your request. Press **Make a new request** |
| You have 10 open crawl requests | Withdraw one, or wait for a decision |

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
