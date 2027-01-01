# Scraping pages

## Start a scrape

Open **Start Scrap**, enter one address and press **Start**. You may leave the page: the scrape goes on, and the result appears
under **My Scraps**. If it fails while you are away, you get an [alert](alerts.md).

- If someone scraped the same address in the last 24 hours, you get that result at once. Tick **Scrape again even if a recent result exists** to fetch it anew.
- A failed visit is tried again by itself, up to 3 times.
- **Cancel** stops a scrape that waits or runs. Nothing is saved. If the site was contacted already, it still counts toward your limits.
- You can also scrape from the [chat](chat.md).
- Only web pages are saved. Pictures and other files are listed by address but never downloaded.
- Addresses inside your own network, old onion addresses (version 2) and sites on the abuse list or blocked by an administrator are refused.
- A page with a term that the operator excluded in its title or headings is not saved. A page that was [reported](results.md) is not saved again.

## Limits

An administrator decides how much each user may scrape. Unless they changed it, you can start **60 scrapes an hour and 300 a day**, and
5 can wait or run at the same time. What you have used is shown below the address and in your **Profile**.

- *An hour* means the last 60 minutes. *A day* ends at midnight of the server; the app shows the time on your clock.
- These do not count: a result that was reused, an address of yours that is already waiting or running, and a scrape that never reached the site because
  it was refused or Tor was away.
- A scrape that failed after reaching the site counts. Several attempts of one scrape count once.
- At a limit the app says which one it is and, if that is known, when you can go on. The address you typed stays.
- *The system is busy* is not your limit: too many scrapes of all users are waiting. Try again in a few minutes.

## What you get

At the end you see the number of the saved page, its final address and the time it was fetched. **Open the saved page** leads to the hash, related sites and
more; **Save to case** keeps it in a [case](cases.md). For an earlier copy the app says from when it is, and that the site was not opened now.


| Block | Content |
|---|---|
| HTML Content | Title, redirects, and the page source as text. Of a long source the first 100,000 characters are shown until you press **Show all** |
| Crypto Addresses | Wallets that passed a format check |
| E-mail addresses found | E-mail addresses, and apart from them possible ones rebuilt from disguised text |
| URLs Found | Links and their text |
| Images Found | Addresses and descriptions of pictures. The pictures are never downloaded |

## Who can see it

Saved pages are shared inside one installation, so that a site need not be visited twice. **Any logged-in user can open a saved
page if they know its number and address**, and saved pages of others can appear as related sites. The chat is different: it reads
only pages that you saved.

## Good to know

- Tor hides your address from the site. It does not hide what you ask for: do not put personal data into an address.
- Many sites show a bot check instead of their content. A page with almost no text is usually that.
- The app does not log in to sites, fill in forms or solve captchas.
