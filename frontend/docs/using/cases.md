# Cases and watches

Both are in the menu. Other users and administrators cannot open yours in the app.

## Cases

A case collects answers, pages and notes about one topic.

1. Create a case, or press **Save to case** under an answer or on a saved page. Only your own saved pages can be added; a page of somebody else you can [add to yours](results.md) first.
2. Add notes and a summary.
3. Press **Save** beside the summary. Until then the app shows *Unsaved changes* and asks before you leave the case. It also asks if a note is typed but not added.
4. Press **Report** for one HTML file that opens in any browser and can be printed.

Answers in a case are written by a language model. They are leads, not findings.

The report lists every source with its address, time and SHA-256 hash. The hashes and page quotes are checked again at that
moment, and a mismatch is marked. For a page from which [embedded files](results.md) were removed, the hash of the saved copy is checked
instead, and the report says so. Anyone with the file can read it, so share it with care.

**Rename** changes the name. **Close** protects a case from new entries. **Delete** removes the case; the saved pages stay.

*This used a page that was removed* means that a page was [reported](results.md), or that its site was blocked. If an administrator shows the page again,
the entry comes back. If the page was deleted for good, the entry says so and stays empty.

### Put a case on hold

Press **Put on hold** when a case must be preserved, for example for a court. Then:

- title, summary and entries cannot be changed or removed, and the case cannot be deleted. You can still add entries;
- its saved pages cannot be deleted. **They can still be hidden**, if somebody reports them;
- **only an administrator can lift the hold.** Give them the case number, which is beside the title. They cannot see the title or content.

A hold is not a forensic seal: whoever runs the server can still change its database. Keep a copy of the report as well.

## Watches

Press **Watch** beside a wallet or contact on a saved page, or enter something under **Watches**. You get an alert when a page saved for you from now on fits a watch:

| Kind | Alert when |
|---|---|
| Word or phrase | a new page contains it |
| Wallet or contact | a new page contains this value |
| Site | the site changed since the last saved version |

A watch **does not visit sites itself**. To follow a site over time, save it again, or let an administrator add it to the
[crawler](../admin/crawler.md) with repeated visits. You can have 50 watches.
