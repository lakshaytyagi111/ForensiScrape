"""Finds out where a forum shows posts and user names. Stores the structure, not the users."""
import json

from app.agents.context import EVIDENCE, AgentFailed, Rejected, an_object, text
from app.agents.forum_rules import KNOWN, find_posts, guess_software, outline, test_rules
from app.agents.pages import hosts_in, in_thread, load_soup, pages_of, query

ANSWER = an_object(is_forum={'type': 'boolean'}, reason=text(400), evidence=EVIDENCE,
                   post=text(150), username=text(150), date=text(150))
MAX_PAGES = 25  # used to test the rules
SHOWN = 2       # outlines given to the model


def check_input(data):
    host = data.get('host')
    if not isinstance(host, str) or not pages_of(host, 1):
        raise AgentFailed('No page of this site is saved. Crawl it first')
    return {'host': host}, host


def from_chat(message):
    hosts = hosts_in(message)
    if not hosts:
        raise AgentFailed('Name a crawled forum, like: @forum_mapper example.onion')
    return check_input({'host': hosts[0]})


def _load(host):
    return {session_id: loaded for session_id in pages_of(host, MAX_PAGES) if (loaded := load_soup(session_id))}


def _thread_first(item):
    """Pages where one block repeats often and holds much text are most likely threads"""
    url, soup = item[1]
    named = any(word in url.lower() for word in ('topic', 'thread', 'viewtopic', '/t/', 'post'))
    return named, len(soup.get_text())


def _result(host, software, rules, numbers, **more):
    return {'is_forum': True, 'software': software, 'rules': rules, 'tested': numbers,
            'action': f"Use these rules to read posts on {host}. The site is not visited, and no users are stored", **more}


def run(context, data):
    pages = _load(data['host'])
    context.use(*pages)  # the rules are tested on all of them
    soups = [soup for _, soup in pages.values()]
    if not pages:
        raise AgentFailed('No saved page of this site can be read')
    software = in_thread(lambda: guess_software(' '.join(str(s) for s in soups[:3])))
    for post, username, date in KNOWN.get(software, ()):
        rules = {'post': post, 'username': username, 'date': date}
        problem, numbers = test_rules(soups, rules)
        if not problem:
            context.log('known software', f'{software}: the usual rules work, no model was asked')
            return _result(data['host'], software, rules, numbers, evidence=[],
                           reason=f'The markup is that of {software}, and its usual rules passed the test.')

    parts = [f'Page {url}\n' + context.show(session_id, in_thread(outline, soup), 2300)
             for session_id, (url, soup) in in_thread(lambda: sorted(pages.items(), key=_thread_first, reverse=True)[:SHOWN])]
    hint = f'The markup mentions {software}.' if software else 'The markup names no known forum software.'
    numbers = {}

    def check(answer):
        answer['evidence'] = context.keep_real_quotes(answer['evidence'])
        if answer['is_forum']:
            rules = {k: answer[k] for k in ('post', 'username', 'date')}
            problem, tested = test_rules(soups, rules)
            if problem:
                raise Rejected(problem + ' If there are no posts by several authors in the outline, set is_forum to false.')
            answer['date'] = rules['date']
            numbers.update(tested)

    answer = context.ask(f'{hint}\n\n' + '\n\n'.join(parts), ANSWER, check)
    if not answer['is_forum']:
        return {'is_forum': False, 'reason': answer['reason'], 'evidence': answer['evidence'],
                'action': 'Nothing changes. Saved pages of this site show no forum posts'}
    # The name of the software is for code to find, not for the model to guess
    return _result(data['host'], software or 'other', {k: answer[k] for k in ('post', 'username', 'date')}, numbers,
                   reason=answer['reason'], evidence=answer['evidence'])


def preview(row):
    """A few posts read with the proposed rules, for the reviewer. Calculated when shown, not stored."""
    if not row['output'].get('rules'):
        return None
    for session_id in pages_of(row['input']['host'], MAX_PAGES):
        loaded = load_soup(session_id)
        posts = in_thread(find_posts, loaded[1], row['output']['rules']) if loaded else []
        if len(posts) > 1:
            return {'url': loaded[0], 'posts': [{'username': n, 'date': d, 'text': t[:120]} for n, d, t in posts[:5]]}
    return None


def approve(cursor, user_id, row):
    output = row['output']
    if output['is_forum']:
        cursor.execute(
            """REPLACE INTO forum_maps (host, software, rules, run_id, approved_by, approved_at)
               VALUES (%s, %s, %s, %s, %s, NOW())""",
            (row['input']['host'], output['software'], json.dumps(output['rules']), row['id'], user_id))


def rules_for(host):
    rows = query('SELECT rules FROM forum_maps WHERE host = %s', (host,))
    return json.loads(rows[0]['rules']) if rows else None
