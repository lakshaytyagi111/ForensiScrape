# The investigation chat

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
- **Scrape**: fills in the address on the scrape page. Nothing starts until you press Start

## Calling other agents

Administrators can type `@` to choose another agent, for example `@triage example.onion`. See [Agents](../admin/agents.md).

## Limits

- The chat reads only your own saved pages. It cannot open websites or search the internet.
- One question at a time in a chat.
- 200 questions a day, unless an administrator chose another [limit](../admin/users.md). The number used is shown below the message box. The day
  ends at midnight of the server. Deleting a chat does not give its questions back.
- Other users and administrators cannot open your chats in the app. Whoever runs the server can read its database. Deleting a chat deletes its questions and answers.
