# The crawler

For administrators. The crawler visits approved sites by itself, follows links inside each site, and collects new onion
addresses for you to review. It is off until you press **Start**.

## Before the first run

1. Load the [abuse list](settings.md), so that known abuse sites are never opened.
2. Check the [stop terms](settings.md). **The terms at the start are English only**: add those of the languages you work with.
3. Set the hours and the number of requests per day. The start value is 2,000.

## Add sites

Enter addresses under **Add sites**. They are approved at once. Then press **Start**. Addresses that were refused stay in
the box, each with its reason below.

| Status | Meaning |
|---|---|
| discovered | Found through a link. Never visited until you approve it |
| approved | Is visited |
| paused | Stopped by you, or after repeated failures |
| blocked | Is never visited, by scrapes of users neither. Its saved pages are [hidden](hidden-pages.md) |

## Requests of users

Users can ask for a crawl in the [chat](../using/chat.md). It waits under **Crawler**, **Requests of users**, and the menu shows all administrators how many wait. You
see the name, the address and the numbers, never the chat.

- **Read the whole address.** You can change the number of pages and the link depth, and add a note that the user can read.
- **If you approve, the user can read all pages the crawler saved of this site, earlier ones included**, but not pages that only another user scraped.
- While the crawler is stopped, approved sites wait. The list and the card of the user say so.
- If the site is approved already, its settings stay as they are. If it is paused or blocked, change that first: the link in the request opens the site.
- If you lowered the most pages for users meanwhile, the app asks you to enter a number.

To take the access away again, open the site in the directory and press **Take access away** beside the name. It also ends when the site is blocked or the
account is deactivated. Who may ask at all is in the [settings](settings.md).

## Limits for each site

Open a site in the directory to change them:

| Limit | Start value |
|---|---|
| Link depth | 2 |
| Pages at most | 100 |
| Seconds between requests | 15, and at least 5 |
| Visit again after hours | 0, which means once |

A site gets one request at a time. If it is slow, the crawler waits longer by itself. The site's `robots.txt` is respected by default.

## Good to know

- Pages from the crawler belong to the administrator who approved the site. Only that person's chat can read them, and that of users whose request for the site was approved.
- The crawler never logs in, sends forms, solves captchas or follows a redirect to another site.
- The [log](maintenance.md) shows who changed what. Choose *Crawler* there.
- A name under **Links to** or **Linked by** opens that site in the directory.
- Never approve a site only because it was found. Read its name and link text first.
