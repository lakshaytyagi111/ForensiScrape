# Privacy

Last changed: 2 January 2027

This page explains what this installation of ForensiScrape stores about you and about others. It is run by {{operator}}, who is
responsible for the data.

## What is stored about you

| Data | Why | How long |
|---|---|---|
| Username, e-mail address, password as a bcrypt hash, role, date of registration | Your account | Until the operator deletes the account |
| API keys | From older versions. No longer needed for scrapes. Stored in readable form | A key works for 30 days. The entry stays |
| Gemini key, if you enter one | Stored encrypted. Not used or sent anywhere at present | Until the operator removes it |
| Your scrapes: address, time, result | So that you can find them again | Saved pages: see the top of this page. Failed scrapes: no automatic deletion |
| Chats, cases and watches | Your work | Until you delete them |
| Scrapes and crawls you ask for in a chat: address, numbers, the decision of an administrator | To confirm them, and to approve a crawl | Until you delete the chat. Expired ones are deleted after 7 days |
| Request log: account, IP address, browser name, function called, time, result | Security and finding faults | See the top of this page |

Administrators' changes to users, settings, the crawler and the agents are logged with their name.

## What is stored about other people

Saved pages can contain names, e-mail addresses, wallets, messenger names and texts of people who appear on them. These values are
extracted so that they can be searched. Administrators can compare two forum accounts. Such a comparison is deleted after 7 days
unless an administrator approves it.

## Who can see what

- **Saved pages are shared.** Any logged-in user can open one if they know its number and address, and add it to their own pages. They can appear in others' lists of related sites. The app does not tell users who saved a page.
- **Chats, cases and watches** are shown only to you, not to administrators in the app.
- **If you ask for a crawl**, administrators see your name, the address and the numbers, not the chat.
- **Whoever has access to the server or its database** can read everything except passwords and encrypted keys.

## Where data goes

- **Websites you scrape** receive a request through Tor. They see an address of the Tor network, not yours.
- **The Tor Project** (check.torproject.org) is asked through Tor whether the connection works.
- **Ahmia** sends its list of abuse sites, through Tor, when an administrator asks for it.
- **The language model** runs on the operator's own computer or network. Your questions and the page texts are not sent to an AI company.

There is no advertising, no analytics and no outside service that follows you on these pages.

## Cookies and browser storage

- One cookie, `session`, keeps you logged in. It holds your user number, name and role, and is signed against changes. It ends when you log out or close the browser.
- Your browser remembers the light or dark theme and, until you close the tab, the number of your running scrape.

All of this is needed for the app to work, so there is no cookie banner.

## Your choices

You can change your name and e-mail address in your profile, and delete chats, cases and watches. For anything else, such as a copy of
your data or its deletion, contact the operator. If the operator deletes your account, your chats, cases and watches are deleted too.
Your saved pages stay without your name, and the logs and older backups can still name you.
Depending on where you live, the law may give you further rights, including the right to complain to a data protection authority.

This also applies if you never used this app but think that a saved page contains data about you.

## Contact

{{contact}}
