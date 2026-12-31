"""Answers questions in a chat, from the saved pages of the user who asks"""
import re

from app.agents.context import AgentFailed, Rejected, a_list, an_object, one_of, text
from app.agents.library import CONTACTS, Library
from app.agents.lookups import LOOKUPS, card
from app.utils.analyser_model import find_emails
from app.utils.blocklist import blocklist
from app.utils.crypto_addresses import find_crypto_addresses

MAX_LOOKUPS = 8
HISTORY_TURNS = 4
MAX_QUESTION = 1000
MAX_CARDS = 3
MAX_ACTIONS = 4

STEP = an_object(why=text(200), lookup=one_of(*LOOKUPS, 'answer'), argument=text(200))
ANSWER = an_object(findings=a_list(an_object(claim=text(300), source=text(20), quote=text(300)), 6),
                   answer=text(1500), not_found=text(400))
ONION = re.compile(r'\b(?:[a-z0-9-]{1,63}\.){0,3}[a-z2-7]{16,56}\.onion\b')


def check_question(question):
    if not isinstance(question, str) or not 2 <= len(question.strip()) <= MAX_QUESTION:
        raise AgentFailed(f'Write a question of 2 to {MAX_QUESTION} characters')
    return question.strip()


def from_chat(question):
    return {}, ''


def _identifiers(answer):
    """What a model must never make up: wallets, e-mails and onion addresses"""
    found = [a for addresses in find_crypto_addresses(answer).values() for a in addresses]
    return found + find_emails(answer) + ONION.findall(answer.lower())


def _earlier(context, history):
    """The last questions and answers, with their proven quotes, so that "it" and "that site" are understood"""
    lines = []
    for turn in history[-HISTORY_TURNS:]:
        lines.append(f"User: {turn['question'][:300]}")
        if turn['output']:
            lines.append(f"You: {turn['output']['answer'][:500]}")
            lines += [f"Quote from {f['source']}: {context.show(f['source'], f['quote'], 80)}" for f in turn['output']['findings'][:3]]
    return 'Earlier in this chat:\n' + '\n'.join(lines) + '\n\n' if lines else ''


def _meant_pages(library, question, history):
    """Pages a question is about, found by code: this saves the model a step and a wrong guess"""
    ids = [int(n) for n in re.findall(r'\bpages?\s+#?(\d{1,15})\b', question, re.I)]
    words = {w.strip('.,;:!?()"\'').lower() for w in question.split()}
    ids += [pages[0] for host, pages in library.hosts.items() if any(
        re.sub(r'^[a-z]+://', '', w).split('/')[0] in (host, host.removeprefix('www.')) for w in words)]
    ids += library.titled(question).values()
    if not ids and history:  # "give me its headers"
        last = history[-1]
        ids = [int(n) for n in re.findall(r'\bpages?\s+#?(\d{1,15})\b', last['question'], re.I)]
        ids += [int(f['source']) for f in (last['output'] or {}).get('findings', ()) if f['source'].isdigit()]
    return [i for i in dict.fromkeys(ids) if i in library.pages][:MAX_CARDS]


def _actions(library, answer):
    """What the user may do next with one click. Found by code; the model cannot start or suggest anything"""
    said = ' '.join([answer['answer'], *(f"{f['claim']} {f['quote']}" for f in answer['findings'])])
    actions = []
    for host in dict.fromkeys(ONION.findall(said.lower())):
        if host not in library.hosts and not blocklist.reason(host):
            actions.append({'type': 'scrape', 'value': f'http://{host}/'})
    for name in dict.fromkeys(_identifiers(said)):
        if not name.endswith('.onion') and any(r['kind'] in CONTACTS for r in library.find_value(name)):
            actions.append({'type': 'watch', 'value': name})
    return actions[:MAX_ACTIONS]


def run(context, data):
    library = Library(context.user_id)
    cards = [card(context, library, i) for i in _meant_pages(library, data['question'], context.history)]
    seen = [_earlier(context, context.history), *cards]
    known_pages = 'What is known already:\n' + '\n'.join(cards) + '\n\n' if cards else ''
    message = (f"{seen[0]}{known_pages}The user has {len(library.addresses())} saved pages of {len(library.hosts)} sites.\n"
               f"Question: {data['question']}\n\nWhich lookup first? Choose `answer` if none is needed.")
    done = set()
    for left in range(MAX_LOOKUPS, 0, -1):
        step = context.ask(message, STEP)
        if step['lookup'] == 'answer':
            message = ''
            break
        call = (step['lookup'], step['argument'].lower())
        if call in done:
            message = 'You did that lookup already. Choose another one, or `answer`.'
            continue
        done.add(call)
        context.log(step['lookup'], step['argument'])
        try:
            result = LOOKUPS[step['lookup']](context, library, step['argument'])
        except Rejected as e:
            result = str(e)
        seen.append(result)
        message = f'Result:\n{result}\n\n'
        if left > 1:
            message += f'{left - 1} lookups left. Next lookup, or `answer`?'

    known = '\n'.join([data['question'], *seen]).lower()

    def check(answer):
        # Some models fill in "N/A" instead of leaving the list empty
        answer['findings'] = [f for f in answer['findings'] if f['quote'].strip(' .').lower() not in ('', 'n/a', 'none')]
        given = len(answer['findings'])
        answer['findings'] = context.keep_real_quotes(answer['findings'])
        if given and not answer['findings']:
            raise Rejected('None of the quotes is an exact copy from its source. Without proof, say what was not found.')
        invented = [i for i in _identifiers(' '.join([answer['answer'], answer['not_found'], *(f['claim'] for f in answer['findings'])]))
                    if i.lower() not in known]
        if invented:
            raise Rejected(f'{invented[0]} is not in any result. Copy addresses exactly or leave them out.')
        if not answer['answer']:
            raise Rejected('`answer` is empty.')

    # After the last lookup, `message` still holds a result the model has not seen
    answer = context.ask(f"{message}Now answer: {data['question']}\nWrite `answer` to the user directly, in a few clear sentences, and name pages as "
                         '"page 12". It may only say what `findings` prove. Name sites, not only page numbers. '
                         'Put what the user asked for and you did not find in `not_found`, else leave it empty. No proof needed? Leave `findings` empty.',
                         ANSWER, check)
    pages = library.describe({int(f['source']) for f in answer['findings'] if f['source'].isdigit()})
    for finding in answer['findings']:
        page = pages.get(int(finding['source'])) if finding['source'].isdigit() else None
        finding.update(url=page['url'] if page else None, title=page['title'] if page else None)
    answer['actions'] = _actions(library, answer)
    return answer


def approve(cursor, user_id, row):
    pass  # only for tasks from before the chat existed
