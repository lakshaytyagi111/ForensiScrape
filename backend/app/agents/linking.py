"""
Compares two accounts. Code measures, the model explains, a person decides.
Works on saved pages of forums whose rules were approved. Results are deleted after a week unless approved.
"""
import math
import re
from collections import Counter, defaultdict

from app.agents.context import AgentFailed, Rejected, a_list, an_object, one_of, text
from app.agents.forum_mapper import rules_for
from app.agents.forum_rules import find_posts
from app.agents.pages import in_thread, load_soup, pages_of
from app.models.settings_model import SettingsModel
from app.utils.analyser_model import find_emails
from app.utils.crypto_addresses import find_crypto_addresses
from app.utils.fingerprint import pgp_fingerprints

POINTS = a_list(an_object(point=text(300), source=text(20), quote=text(300)), 4)
ANSWER = an_object(for_link=POINTS, against_link=a_list(an_object(point=text(300)), 4), summary=text(600),
                   verdict=one_of('worth_checking', 'unclear', 'unlikely'))
MIN_POSTS = 5
MIN_OTHERS = 10  # fewer accounts to compare with say nothing
MAX_PAGES = 100
COPIED_WORDS = 10
KEEP_DAYS = 7


def _check_allowed():
    if not SettingsModel.get()['account_comparison']:
        raise AgentFailed('Account comparison is switched off')


def check_input(data):
    _check_allowed()
    accounts = []
    for side in ('a', 'b'):
        account = data.get(side)
        if not isinstance(account, dict) or not all(isinstance(account.get(k), str) and 0 < len(account[k]) <= 190
                                                    for k in ('host', 'username')):
            raise AgentFailed('Give a host and a username for both accounts')
        if not rules_for(account['host']):
            raise AgentFailed(f"There are no approved forum rules for {account['host']}. Run the forum mapper first")
        accounts.append({k: account[k].strip() for k in ('host', 'username')})
    if accounts[0] == accounts[1]:
        raise AgentFailed('These are the same account')
    names = ' and '.join(f"{a['username']} on {a['host']}" for a in accounts)
    return {'a': accounts[0], 'b': accounts[1]}, names[:500]


def from_chat(message):
    _check_allowed()
    accounts = re.findall(r'(?:"([^"]{1,190})"|(\S{1,190}))\s+on\s+([\w.:-]{3,190})', message)
    if len(accounts) != 2:
        raise AgentFailed('Name two accounts, like: @linking alice on one.onion and bob on two.onion')
    return check_input({side: {'host': host.rstrip('.,').lower(), 'username': quoted or name}
                        for side, (quoted, name, host) in zip('ab', accounts)})


def _accounts(context, host):
    """{username: [post text]} from the saved pages of a forum, without quotes of other people"""
    rules, found = rules_for(host), defaultdict(dict)

    def read(soup):
        for quote in soup.find_all(['blockquote']):
            quote.decompose()
        return find_posts(soup, rules)
    for session_id in pages_of(host, MAX_PAGES):
        loaded = load_soup(session_id)
        context.use(session_id)
        for name, _, body in in_thread(read, loaded[1]) if loaded else ():
            if name:
                found[name][body.replace(name, ' ').strip()] = None
    return {name: list(posts) for name, posts in found.items()}


def _style(texts):
    """Groups of three characters: spelling and punctuation, hardly the subject"""
    joined = re.sub(r'\d+', '0', re.sub(r'\s+', ' ', ' '.join(texts)))
    return Counter(joined[i:i + 3] for i in range(len(joined) - 2))


def _topics(texts):
    return Counter(w for w in re.findall(r'[^\W\d_]{5,30}', ' '.join(texts).lower()))


def _cosine(first, second):
    size = math.sqrt(sum(v * v for v in first.values()) * sum(v * v for v in second.values()))
    return sum(v * second[k] for k, v in first.items() if k in second) / size if size else 0.0


def _passages(texts):
    return {' '.join(words[i:i + COPIED_WORDS]) for t in texts for words in [re.findall(r'\w+', t.lower())]
            for i in range(len(words) - COPIED_WORDS + 1)}


def _one_spelling(chain, address):
    """Some addresses can be written in several ways. Else one posted by many, but in capitals, would look rare."""
    if chain in ('ethereum', 'bitcoin_cash') or address.startswith('BC1'):
        return address.lower().split(':')[-1]
    return address


def _identifiers(texts):
    joined = '\n'.join(texts)
    return {f'{kind} {_one_spelling(kind, v)}' for kind, values in find_crypto_addresses(joined).items() for v in values} | {
        f'e-mail {m.lower()}' for m in find_emails(joined)} | {f'PGP {f}' for f in pgp_fingerprints(joined)}


def measure(mine, theirs, others):
    """others: posts of every other account on the two forums, the yardstick for what is normal"""
    common_passages = set().union(*(_passages(p) for p in others))
    # Accounts with few posts count here too: what a third person posts as well says nothing about these two
    common = set().union(*(_identifiers(p) for p in others))
    shared = _identifiers(mine) & _identifiers(theirs)
    others = [p for p in others if len(p) >= MIN_POSTS]
    result = {'shared_identifiers': sorted(shared - common)[:10],
              'common_identifiers': sorted(shared & common)[:10],
              'copied_passages': sorted((_passages(mine) & _passages(theirs)) - common_passages)[:3],
              'compared_with': len(others)}
    for name, features in (('style', _style), ('topics', _topics)):
        own = features(mine)
        score = _cosine(own, features(theirs))
        result[f'{name}_closer_than'] = sum(score > _cosine(own, features(p)) for p in others)
    result['strong'] = bool(result['shared_identifiers'] or result['copied_passages'])
    result['medium'] = len(others) >= MIN_OTHERS and all(
        result[f'{n}_closer_than'] >= 0.95 * len(others) for n in ('style', 'topics'))
    return result


def _samples(posts, other):
    """The posts closest to the other account, so that the model sees the best case"""
    topics = _topics(other)
    return sorted(posts, key=lambda p: _cosine(_topics([p]), topics), reverse=True)[:6]


def run(context, data):
    _check_allowed()  # it may have waited for days
    a, b = data['a'], data['b']
    forums = {host: _accounts(context, host) for host in {a['host'], b['host']}}
    mine, theirs = (forums[x['host']].get(x['username'], []) for x in (a, b))
    for account, posts in ((a, mine), (b, theirs)):
        if len(posts) < MIN_POSTS:
            raise AgentFailed(f"Only {len(posts)} different posts of {account['username']} are saved. "
                              f'At least {MIN_POSTS} are needed for a fair comparison')
    others = [posts for host, accounts in forums.items() for name, posts in accounts.items()
              if (host, name) not in ((a['host'], a['username']), (b['host'], b['username']))]
    facts = in_thread(measure, mine, theirs, others)
    n = facts['compared_with']
    report = [
        f'Posts compared: {len(mine)} of A, {len(theirs)} of B.',
        'Shared identifiers: ' + (', '.join(facts['shared_identifiers']) or 'none'),
        'Shared, but others posted it too: ' + (', '.join(facts['common_identifiers']) or 'none'),
        'Same long text that nobody else posted: ' + ('; '.join(facts['copied_passages']) or 'none'),
        f"Style: B is closer to A than {facts['style_closer_than']} of {n} other accounts are.",
        f"Topics: B is closer to A than {facts['topics_closer_than']} of {n} other accounts are.",
    ]
    if n < MIN_OTHERS:
        report.append(f'Fewer than {MIN_OTHERS} other accounts are saved, so the last two lines mean little.')

    def check(answer):
        answer['for_link'] = context.keep_real_quotes(answer['for_link'])
        if not answer['against_link']:
            raise Rejected('Give at least one point against the link.')
        if answer['verdict'] == 'worth_checking' and not (facts['strong'] or facts['medium']):
            answer['verdict'] = 'unclear'
            context.log('lowered', 'worth_checking needs a strong measurement, so it became unclear')

    # The strangers' posts come in as sources; the measurements are ours, but contain text of theirs
    answer = context.ask('\n\n'.join([
        'Measurements:\n' + context.show('facts', '\n'.join(report), 700),
        'Posts of account A:\n' + context.show('A', '\n---\n'.join(p[:700] for p in _samples(mine, theirs)), 1700),
        'Posts of account B:\n' + context.show('B', '\n---\n'.join(p[:700] for p in _samples(theirs, mine)), 1700)]), ANSWER, check)
    return {**answer, 'measurements': facts, 'evidence': [],
            'action': 'Keep this comparison as a lead. It does not say that the accounts belong to one person'}


def approve(cursor, user_id, row):
    pass  # the kept run is the lead
