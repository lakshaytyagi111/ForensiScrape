"""Which agent a chat message is for: "@triage example.onion". Without a tag it is the investigator."""
import re

from app.agents.registry import AGENTS
from app.models.settings_model import SettingsModel

NAMES = {'investigator': 'investigator', 'triage': 'triage', 'forum_mapper': 'forum_mapper', 'forum-mapper': 'forum_mapper',
         'mapper': 'forum_mapper', 'linking': 'linking'}
HELP = {
    'investigator': ('Answers questions about your saved pages', 'Which wallets appear on more than one site?'),
    'triage': ('Suggests a category and priority for a site in the crawler', 'example.onion'),
    'forum_mapper': ('Finds out where a crawled forum shows its posts', 'example.onion'),
    'linking': ('Compares two accounts on mapped forums', 'alice on one.onion and bob on two.onion'),
}
ADMIN_ONLY = AGENTS.keys() - {'investigator'}  # they read the crawler's data, which belongs to the administrators
TAG = re.compile(r'(?:^|(?<=\s))@([a-z_-]+)\b(?![.@])', re.I)


def split_tag(message):
    """(agent, message without the tag). An unknown @name is part of the question, for example a Telegram name."""
    for match in TAG.finditer(message):
        agent = NAMES.get(match[1].lower())
        if agent:
            return agent, ' '.join((message[:match.start()] + message[match.end():]).split())
    return 'investigator', message


def offered(is_admin):
    hidden = set() if is_admin else set(ADMIN_ONLY)
    if not SettingsModel.get()['account_comparison']:
        hidden.add('linking')
    return [{'name': name, 'does': does, 'example': example} for name, (does, example) in HELP.items() if name not in hidden]
