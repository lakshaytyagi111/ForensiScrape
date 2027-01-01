# The chat

Ask questions about the pages you saved, in normal language. An administrator must have [started the agents](../admin/agents.md) first. If the chat is
switched off, the page says so above the message box.

## Questions to try

- What have I saved so far?
- Give me the onion address and the headers of page 86
- Which wallets appear on more than one site?
- Which of my sites are related, and why?
- What changed on example.onion?
- Which sites use nginx?

Use a page number or a site name when you can: the answer gets faster and more exact. Follow-up questions such as "and the headers?" work too.

## Reading an answer

- **Quotes** come from your saved pages. The app checks that each quote really is there. Open the page to see it in context.
- *No quote from a page backs this answer*, shown above the answer, means you should not rely on it without checking.
- *This used a page that was removed* stands where an answer was, if one of its pages was [reported](results.md) or its site blocked. Your question stays.
- The steps above the answer show what was looked up.
- **The answers can be incomplete or wrong.** Treat them as a hint where to look, not as a finding.

## Buttons under an answer

- **Save to case**: keep it in a [case](cases.md)
- **Watch**: get an alert when this value appears again
- **Scrape**: makes a card for this address, see below. If scraping from the chat is switched off, it opens **Saved pages** with the address filled in

## Scrape or crawl from the chat

This also works while the chat is switched off or Ollama is missing. An administrator can switch it off, or keep it to administrators.

1. Press **Scrape or crawl** below the message box and fill in the form. Or type `@scrape example.onion`, or `@crawl example.onion up to 20 pages`.
2. A card appears with the full address. **Nothing has been opened yet.** Compare the address: the card shows exactly what will be opened.
3. Press the button on the card. Enter in the message box never confirms a card, and a card you do not confirm expires after 24 hours.

If the card says **This address comes from a saved page, not from you**, a website may have put it there. Check it well. If it says that the name
contains special letters, the site may imitate the name of another one.

**Scrape** saves one page. The card shows the progress and then the saved page. **Stop** ends it: then nothing is saved. It counts toward your
[limits](scraping.md) like any other scrape. If you are scraping the address already, the card only follows that scrape, and stopping the card does not stop it.

**Crawl** visits the pages of one site. Unless you are an administrator, one has to approve it. They see your name, the address and the numbers, never the
chat. You can withdraw the request while it waits; without a decision it expires after 14 days. The decision appears on the card and as an
[alert](alerts.md). After an approval:

- you can ask about all pages the crawler saved of this site, earlier ones included, and open the newest 20 from the card, until an administrator takes that away or blocks the site;
- if the crawler is stopped, the card says so, and the pages come once an administrator starts it;
- only an administrator can pause the crawl;
- if the site was approved before, its settings stay and your numbers are not used.

You can have 10 open crawl requests. Such requests do not use up questions, and no language model decides about them.

## Calling other agents

Administrators can type `@` to choose another agent, for example `@triage example.onion`. See [Agents](../admin/agents.md).

## Limits

- The investigator reads only your own saved pages, and the crawled pages of sites that were approved for you. It cannot open websites or search the internet.
- One question at a time in a chat.
- 200 questions a day, unless an administrator chose another [limit](../admin/users.md). The number used is shown below the message box. The day
  ends at midnight of the server. Deleting a chat does not give its questions back.
- Other users and administrators cannot open your chats in the app. Whoever runs the server can read its database. Deleting a chat deletes its questions and answers.
