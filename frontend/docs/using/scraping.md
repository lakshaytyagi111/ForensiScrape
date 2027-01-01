# Saving pages

## Save a page

Open **Saved pages**, enter one address and press **Save page**. It is opened through Tor. You may leave the page: the work goes on, and the
new page appears in the list below. If it fails while you are away, you get an [alert](alerts.md).

- If someone saved the same address in the last 24 hours, you get that copy at once. Tick **Fetch it again, even if a recent copy exists** to fetch it anew.
- A failed visit is tried again by itself, up to 3 times.
- **Cancel** stops a scrape that waits or runs. Nothing is saved. If the site was contacted already, it still counts toward your limits.
- You can also save pages from the [chat](chat.md), or press **Save this page…** beside a link on a saved page.
- Only web pages are saved. Pictures and other files are listed by address but never downloaded.
- Addresses inside your own network, old onion addresses (version 2) and sites on the abuse list or blocked by an administrator are refused.
- A page with a term that the operator excluded in its title or headings is not saved. A page that was [reported](results.md) is not saved again.

*Scrape* is the technical word for opening a page and saving what it contains. You find it in the limits and in the chat.

## When it is saved

You see the number of the saved page, its final address and when it was fetched. For an earlier copy the app says from when it is, and that the site
was not opened now. **Open page** leads to its [text, findings and proof](results.md). **Save to case** keeps it in a [case](cases.md).

## Your list

The list shows the newest copy of each address, with the number of earlier ones. Tick **Show earlier versions** to see them all. Pages that the
[crawler](../admin/crawler.md) saved are not in it, unless you added one.

If the operator lets old pages be [deleted](../admin/settings.md), a line above the list says after how many days. Pages in a case always stay.

## Search

Enter something in the field at the top, on any page: a word of a title, a part of an address, a wallet or contact, or the number of a page.

- **Titles, addresses, and the wallets and contacts found on your pages are searched, not their text.** A word can be on a page although it is missing in the results.
  The [chat](chat.md) can search the text.
- Only your own saved pages are searched, and the crawled pages of sites that were approved for you. At most the newest 5,000.
- **Find in your pages** beside a wallet or contact shows where else you saw it. The name of the site at the top of a saved page lists all your pages of this
  site, also those from the crawler.

## Limits

An administrator decides how much each user may scrape. Unless they changed it, you can start **60 scrapes an hour and 300 a day**, and
5 can wait or run at the same time. What you have used is shown below the address and in **Your account**, which opens with your name in the menu.

- *An hour* means the last 60 minutes. *A day* ends at midnight of the server; the app shows the time on your clock.
- These do not count: a copy that was reused, a page of somebody else that you added, an address of yours that is already waiting or running, and a
  scrape that never reached the site because it was refused or Tor was away.
- A scrape that failed after reaching the site counts. Several attempts of one scrape count once.
- At a limit the app says which one it is and, if that is known, when you can go on. The address you typed stays.
- *The system is busy* is not your limit: too many scrapes of all users are waiting. Try again in a few minutes.

## Who can see it

Saved pages are shared inside one installation, so that a site need not be visited twice. **Any logged-in user can open a saved
page if they know its number and address**, and saved pages of others can appear as related sites. The chat is different: it reads
only your own saved pages.

## Good to know

- Tor hides your address from the site. It does not hide what you ask for: do not put personal data into an address.
- Many sites show a bot check instead of their content. A page with almost no text is usually that.
- The app does not log in to sites, fill in forms or solve captchas.
