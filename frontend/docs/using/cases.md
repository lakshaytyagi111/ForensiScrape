# Cases and watches

Both are tabs in the **Investigation chat**. Other users and administrators cannot open yours in the app.

## Cases

A case collects answers, pages and notes about one topic.

1. Create a case, or press **Save to case** under an answer or on a saved page. Only pages from your own scrapes can be added.
2. Add notes and a summary.
3. Press **Save** beside the summary. Until then the app shows *Unsaved changes* and asks before you leave the case. It also asks if a note is typed but not added.
4. Press **Report** for one HTML file that opens in any browser and can be printed.

Answers in a case are written by a language model. They are leads, not findings.

The report lists every source with its address, time and SHA-256 hash. The hashes and page quotes are checked again at that
moment, and a mismatch is marked. For a page from which [embedded files](results.md) were removed, the hash of the saved copy is checked
instead, and the report says so. Anyone with the file can read it, so share it with care.

**Close** protects a case from new entries. **Delete** removes the case; the saved pages stay.

## Watches

You get an alert when a page saved for you from now on fits a watch:

| Kind | Alert when |
|---|---|
| Word or phrase | a new page contains it |
| Wallet or contact | a new page contains this value |
| Site | the site changed since the last saved version |

A watch **does not visit sites itself**. To follow a site over time, scrape it again, or let an administrator add it to the
[crawler](../admin/crawler.md) with repeated visits. You can have 50 watches.
