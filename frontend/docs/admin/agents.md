# Agents

For administrators. Agents are language models with one task each. They run on your own computer through Ollama; cloud models are refused.

## Switch them on

Open **Agents**, choose a model and press **Start**. **Stop** works at any time, also for the chat of all users. The tested model is `gemma4:e4b`.

## The four agents

| Call it with | Task | What your approval does |
|---|---|---|
| no tag | Answers questions about your saved pages | nothing to approve |
| `@triage example.onion` | Suggests category and priority for a site in the crawler | sets both, or blocks the site if abuse is suspected |
| `@forum_mapper example.onion` | Finds where a crawled forum shows posts, names and dates | saves these positions |
| `@linking alice on one.onion and bob on two.onion` | Compares two accounts on mapped forums | keeps the comparison. Otherwise it is deleted after 7 days |

`@linking` works only if comparing accounts is allowed in the [settings](settings.md).

The usual order is: crawl the forum, map it, then compare accounts.

## Decide about proposals

A proposal changes nothing until you press **Approve**. Read the quotes first. Automatic proposals wait in the **Proposals** tab of the chat.

**A website can contain text that tries to steer the model.** Most of it is filtered out, but not all. This is why a person decides.

A match between two accounts is a reason to look closer. It is never proof that they are the same person.

## Limits

Outside the chat there are 200 tasks a day. In the chat each user can ask 200 questions a day; administrators can change this in the
[settings](settings.md) and for [one user](users.md). Only one task runs at a time. The page also shows what each agent may do and its full instructions.
