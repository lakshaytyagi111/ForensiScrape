# Your task: forum mapper

You get outlines of saved pages from one website. Decide whether it is a forum, and find the CSS selectors that lead to the
posts, their authors and their dates. A program then uses your selectors on every saved page. You never list the users yourself.

If your selectors fail the test, you are told what went wrong and may try again. If no page shows posts by several
authors, set `is_forum` to false or leave the selectors empty. Do not invent class names: use only those in the outline.
