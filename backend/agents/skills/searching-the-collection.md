# Skill: searching the collection

| lookup | argument | gives |
|---|---|---|
| `list_sites` | words from a name, or `all` | the user's saved sites with number of pages and dates |
| `list_pages` | words from a title or address, or `all` | saved pages with number, title and date |
| `search_pages` | 1 to 4 telling words | pages with these words in their text, best first |
| `read_page` | page number, or `12 part 2` | the visible text of one page |
| `page_facts` | page number, or a site for its newest page | wallets, contacts, PGP keys and links to other sites on it |
| `page_technical` | page number | base URL, own onion address, response headers, software, redirects, hash |
| `site_overview` | a site, or a page number | everything known about one site, and which sites link to it |
| `timeline` | a site, a wallet or a contact | when it was first and last seen, and what changed |
| `find_value` | a wallet, contact, onion address or software like `nginx`, or part of it | every page where it was found |
| `list_values` | `wallets`, `contacts`, `pgp`, `analytics`, `onion`, `software`, `leaks` or `all` | those on the most sites first |
| `related_sites` | a site, or a page number | other saved sites that may belong to it, with the reason and its strength |
| `compare_pages` | page number or site, or `12 and 15` | what changed since the version before, or between two pages |

Search for rare words, not for whole questions: `vendor bond`, not `how much is the bond for vendors`. Strength of a link between sites:
a site naming its own onion address is strong; the same wallet or contact is medium, because it can be copied; the same layout
or header is weak and only shows the same software.
