# Reading a saved page

Open **Saved pages** and choose a page. At the top you see its number, its address, the address you asked for if the site forwarded you, and
when it was fetched: your local time, and UTC in brackets.

## Found on this page

Wallets, e-mail addresses, PGP keys, Telegram and other contacts, analytics accounts, possible leaks and software. Rules found them: they show that
something is on the page, not whom it belongs to. **Find in your pages** shows where else you saw a value, and **Watch** tells you when a new page has it, see [watches](cases.md).

## The page

- **Text** is what a visitor reads, in lines. Hidden parts are left out.
- **Source** is the HTML as it was saved, always as plain text. Of a long page the first 100,000 characters are shown until you press **Show all**.

## Addresses

Addresses of pages and pictures can only be copied, not opened from here. **Open addresses only in Tor Browser.** A normal
browser shows your own address to the site. See [Working safely](../help/safety.md).

E-mail addresses that were written in a disguised way are rebuilt by the app and listed apart as *possible addresses*. The
result can be wrong, so check them on the page.

## Proof

This is the proof of what was received:

- **Fetched**: when
- **SHA-256 of the page as received**: a hash of the exact bytes. If one byte changed, the hash would be different
- **Response headers**: what the server said about itself

Some pages carry pictures or other files inside their own text. These embedded files are removed before the page is saved, and a short
note stands in their place. The app then says how many were removed. The hash of the page as received still describes the original,
but cannot be computed again from the saved text. So there is a second one, **SHA-256 of the saved copy**, which shows whether the saved text was changed later.
Pages saved by older versions can still contain such files, and have no second hash.

**Download as a text file** gives you the source for somebody who wants to check it. The app says which of the two hashes the file has. Open it in a text
editor: a browser could load pictures from the internet without Tor.

It proves what your installation received. It does not prove who runs the site or that its content is true.

## Related sites

The page is compared with all saved pages. The label tells you what was found:

| Label | Meaning |
|---|---|
| Possible mirror | Looks the same and shares contact or payment details. A clone can copy these too |
| Possible clone | Looks the same but has other payment details or another PGP key. Typical of phishing copies |
| Same content | The text is nearly the same. Nothing was found about who runs it |
| Possible same operator | Looks different but shares contact or payment details |

**Same structure, other content** lists sites built the same way. That often only means that they use the same software.

*Not comparable* means that one of the two pages has no data for this comparison, mostly because it is too small. *Not compared*
means that the page was saved before comparison existed: press **Fetch again…** to compare it.

All of these are leads. Look at the shared values before you draw a conclusion.

## Report a page

Press **Report this page** if a page should not be here, for example because it is harmful. It is hidden at once for everybody, you included, and an
administrator decides whether it stays hidden. Copies of it are hidden too, and nobody can save it again.

- **Hiding is not deleting.** The page stays in the database until an administrator [deletes it for good](../admin/hidden-pages.md).
- If an administrator already checked the page and kept it, it stays visible. Talk to them if you disagree.
- You can report 20 pages a day. If one more must disappear now, tell an administrator.
- **If it shows abuse of children**, do not open it again, copy it or pass it on. See [Working safely](../help/safety.md).

## Old summaries

Pages saved by old versions can have an *Old summary by a language model*. It is a lead, not a finding, and nobody checked it.

## Long pages

Lists show 100 entries at first. **Show 100 more** adds the next ones. The field **Filter** above a longer list searches all of them, which the search of your browser does not.

## Next

- **Save to case** keeps the page in one of your [cases](cases.md). The page then shows which of your cases use it.
- **Ask in the chat** opens the [chat](chat.md) with the page number filled in.
- **Fetch again…** fills in the address on **Saved pages**. Nothing starts until you press **Save page** there.
- **Watch this site** tells you when it changed. It does not visit the site.

If another user or the crawler saved the page, press **Add to my saved pages** first. The site is not opened, it uses up none of your limits, and the app does not
say who saved it.
