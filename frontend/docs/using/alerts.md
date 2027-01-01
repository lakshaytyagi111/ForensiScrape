# Alerts

The bell at the top shows how much is new. The number also stands in the title of the browser tab. The app looks every 15 seconds,
but not while its tab is hidden: then it looks as soon as you come back. There is no sound and no e-mail.

## Problems of the system

A bar under the header shows them on every page. You cannot dismiss them: they disappear by themselves when the problem is over.

| Message | Who sees it | What to do |
|---|---|---|
| Tor is not available | everybody | Nothing. Waiting scrapes go on when Tor works again; then the app says so for a moment. If it lasts, tell the operator |
| Saved pages older than … days will be deleted | everybody, in the seven days before it starts | Put the pages you need into a [case](cases.md) |
| Sites were paused after repeated failures | administrators | Open the [crawler](../admin/crawler.md), check the sites and start them again |
| A problem of the agents, such as a missing model | administrators | Open **Agents**. See [Problems and solutions](../help/troubleshooting.md) |
| Reported pages wait for your decision | administrators | Open [Hidden pages](../admin/hidden-pages.md) and decide |
| Crawl requests wait for a decision | administrators | Open **Crawler**, **Requests of users**. See [The crawler](../admin/crawler.md) |
| The abuse list is not loaded | administrators | Load it on the **Crawler** page. Until then no onion site is opened |
| The app does not answer | everybody | Check your connection. On your own computer, start it again (on Windows: double-click `start.cmd`) |

A single site that does not answer is not a problem of the system. That scrape fails, and you find it under the bell.

## Your failed scrapes

Only you see them, with address, reason and time. If you watched a scrape fail on the page **Saved pages**, it does not appear here.

- **Try again** opens **Saved pages** with this address filled in. Nothing starts until you press **Save page**.
- **Dismiss** removes the entry. **Dismiss these** removes exactly the listed ones: a failure that arrives meanwhile stays.
- Starting the same address again removes its older failure too.

The newest 20 are listed. After dismissing them the next ones appear.

## Your crawl requests

You are told when an administrator approved or declined a [crawl you asked for](chat.md). **Open the chat** leads to it. The alert ends when the card was on your screen.

## Your watches

A line tells you when a page fits one of your [watches](cases.md). Opening the watches marks them as seen.
