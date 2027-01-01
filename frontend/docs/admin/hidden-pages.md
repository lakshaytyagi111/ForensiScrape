# Hidden pages, deletion and cases on hold

For administrators, under **Hidden pages** and **Cases on hold** in the menu.

**Hiding is not deleting.** A hidden page cannot be opened by anybody in the app, but it is still in the database and you can show it again.
Only **Delete for good** removes its content.

## How a page gets hidden

| Reason | What happens |
|---|---|
| Somebody [reported](../using/results.md) it | It is hidden at once and waits for your decision. An alert tells all administrators |
| Its site is blocked in the [crawler](crawler.md), or is on the abuse list | All saved pages of this site are hidden at once |

Copies with the same content are hidden together with a reported page, and so are other saved versions of its address. It then disappears from
lists, search and related sites. Answers and case entries that used it say only that a page was removed. A reported page also cannot be
saved again, not even from another address.

A new answer remembers every page it used. For answers from before this function, the app knows only the pages they quote, so a title mentioned in
one of them can still be there.

## Decide

Open **Hidden pages**. For your protection you see the number, the site, the reason and who reported the page, but never its title,
full address or content. Ask the person who reported it.

| Button | What happens |
|---|---|
| Keep hidden | The page stays hidden. You can still change this later |
| Show again | Everybody can open it again. Later reports do not hide it, but you can. This is refused while its site is blocked or on the abuse list |
| Delete for good | See below |

If another administrator has decided about a page meanwhile, nothing is changed and you are told.

**Show** above the list changes what is listed: pages to decide, that stay hidden, that were shown again, that are being deleted, or are deleted.

## Delete for good

**This cannot be undone. In some countries you must report or preserve such material first.** Ask a lawyer or the hotline in your country before you
delete it. If you are not sure, keep the page hidden.

1. Press **Delete for good** at a hidden page, or select several.
2. The app says how many pages really go. This can be more than you selected, because copies and other saved versions go too.
3. Type this number. If it changes in the meantime, nothing is deleted and you are asked again.

The deletion runs in the background, a few pages at a time, and cannot be stopped.

**Deleted are** the saved page, everything found in it, and the answers and case entries that used it.

**What stays:**

- **Backups and the log files of the database still hold the page.** The app cannot reach them. Delete old backups yourself, if you may.
- **A restored backup brings deleted pages back.** If you must restore one from before the deletion, first write down the
  numbers of the deleted pages from the **Log**, because the log goes back in time too. Then hide and delete these pages again.
- The page number, the site in the crawler's directory, who decided and when, and for reported pages the hashes that keep them from being saved again.
- What people typed themselves: questions, notes, titles of cases and chats, watches. If the address or a quote is in there, they must delete it.

## Cases on hold

A hold is for a case that must be preserved, for example for a court. The owner sets it in the [case](../using/cases.md), or you do it under
**Cases on hold**. Enter the case number or the owner to find a case. **Only an administrator can lift it.** You see the number and owner of each case, never its title or content.

While a case is on hold:

- its title, summary and entries cannot be changed or removed, and it cannot be deleted. New entries are possible;
- **no page that its entries used can be deleted for good.** The list shows the numbers of these cases. If you select such a page, nothing is deleted. Copies of a page that are in such a
  case stay hidden while the rest is deleted;
- **its pages can still be hidden.** The entry then shows only that a page was removed, until the page is shown again.

The owner's account cannot be deleted either. If a hold is set while pages are waiting to be deleted, those of the case are kept and return to **Stay hidden**.

A hold is not a forensic seal: whoever runs the server can still change its database.
