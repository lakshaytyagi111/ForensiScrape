# Scraping pages

## Start a scrape

Open **Start Scrap**, enter one address and press **Start**. Your newest API key is already chosen. You may leave the page: the scrape goes on, and
the result appears under **My Scraps**.

- Up to 5 of your scrapes can wait or run at the same time.
- If someone scraped the same address in the last 24 hours, you get that result at once. Tick **Scrape again even if a recent result exists** to fetch it anew.
- A failed visit is tried again by itself, up to 3 times.
- Only web pages are saved. Pictures and other files are listed by address but never downloaded.
- Addresses inside your own network, old onion addresses (version 2) and sites on the abuse list are refused.

## What you get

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
