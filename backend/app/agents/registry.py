"""
What each agent may do. The texts in agents/*.md can be edited freely; these limits hold whatever
the texts or the model say.
"""
from collections import namedtuple

from app.agents import forum_mapper, investigator, linking, triage

Agent = namedtuple('Agent', 'name module skills max_calls max_seconds keep_days may may_not')

AGENTS = {a.name: a for a in (
    Agent('triage', triage, ('judging-sites', 'citing-evidence'), 3, 600, None,
          'Read up to 3 saved pages and the link text of one site',
          'Approve a site for crawling, or give high priority from a link text alone'),
    Agent('forum_mapper', forum_mapper, ('forum-structure', 'citing-evidence'), 4, 900, None,
          'Read outlines of saved pages of one site and suggest CSS selectors, which code then tests',
          'Use selectors that fail the test, or store user names'),
    Agent('linking', linking, ('weighing-evidence', 'citing-evidence'), 3, 900, linking.KEEP_DAYS,
          'Read measurements and up to 6 saved posts of each of two accounts',
          'Say two accounts are one person, or suggest a check without strong measurements'),
    Agent('investigator', investigator, ('searching-the-collection', 'citing-evidence'), 14, 600, None,
          'Make up to 8 lookups per question in the saved pages of the user who asks',
          'See data of other users, open a website, or give a wallet or address that no lookup returned, or start anything by itself'),
)}
