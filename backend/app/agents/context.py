import hashlib
import time
from pathlib import Path

from app.agents import guard, model

FOLDER = Path(__file__).resolve().parents[2] / 'agents'
ANSWER_TOKENS = 1200
SEARCHED = 30  # characters searched for orders per token shown, ten times what fit() can keep


class Stopped(Exception):
    """Switched off or cancelled by a person"""


class AgentFailed(Exception):
    """No proposal. The message is shown to the user."""


class Rejected(Exception):
    """An answer broke a rule. The model gets the message and may try again."""


def instructions(agent, skills):
    """The text an agent always gets: rules for all, its task, its skills"""
    files = [FOLDER / 'rules.md', FOLDER / f'{agent}.md', *(FOLDER / 'skills' / f'{s}.md' for s in skills)]
    return '\n\n'.join(f.read_text(encoding='utf-8').strip() for f in files)


class Context:
    """What one run may use: a number of model calls, a time, and the sources shown so far"""

    def __init__(self, spec, model_name, still_wanted, user_id=None, history=()):
        self.system = instructions(spec.name, spec.skills)
        self.version = hashlib.sha256(self.system.encode()).hexdigest()[:12]
        self.model = model_name
        self.user_id, self.history = user_id, history  # whose data, and earlier turns of a chat
        self.shown = {}  # source id -> all text of it the model has seen
        # Pages the answer depends on, also through earlier answers. If one is removed, nobody may read the answer
        self.used = {i for turn in history for i in turn.get('pages', ())}
        self.steps, self.warnings = [], []
        self.tokens_in = self.tokens_out = 0
        self._still_wanted = still_wanted
        self._calls_left, self._end = spec.max_calls, time.monotonic() + spec.max_seconds
        self._talk = []

    def log(self, kind, detail):
        self.steps.append({'kind': kind, 'detail': str(detail)[:500]})

    def use(self, *pages):
        """For text that comes from saved pages without naming one as its source"""
        self.used.update(pages)

    def show(self, source, text, limit):
        """Mark text as untrusted and remember it, so that quotes can be checked"""
        # Cut first: searching all of a huge page would stop the server, and only the start is shown
        text, order = guard.remove_orders(guard.in_plain_text(guard.beginning(text, SEARCHED * limit)))
        source, text = str(source), guard.fit(text, limit)
        if source.isdigit():
            self.use(int(source))
        self.shown[source] = self.shown.get(source, '') + '\n' + text
        if order and len(self.warnings) < 10:
            self.warnings.append(f'Source {source} may try to give orders to an AI: "{order}". The sentence was removed')
        return guard.wrap(source, text)

    def ask(self, text, schema, check=None):
        """
        Ask the model. check(answer) may change the answer or raise Rejected; the model then hears why
        and tries again while it has calls left.
        """
        self._talk.append({'role': 'user', 'content': text})
        while True:
            if not self._still_wanted(self.steps):
                raise Stopped()
            if self._calls_left <= 0 or time.monotonic() > self._end:
                raise AgentFailed('The agent used up its steps or time without a usable result')
            self._calls_left -= 1
            try:
                answer, read, written = model.ask(
                    self.model, [{'role': 'system', 'content': self.system}, *self._fitting()], schema, ANSWER_TOKENS)
            except model.ModelRefused as e:
                self.log('refused', e)
                if 'Ollama:' in str(e) or 'OLLAMA_URL' in str(e):
                    raise AgentFailed(str(e)) from e
                self._talk.append({'role': 'user', 'content': f'{e}. Answer again, shorter.'})
                continue
            self.tokens_in += read
            self.tokens_out += written
            try:
                if check:
                    check(answer)
            except Rejected as e:
                self.log('refused', e)
                self._talk += [{'role': 'assistant', 'content': str(answer)[:1500]},
                               {'role': 'user', 'content': f'Not accepted: {e} Answer again.'}]
                continue
            self._talk.append({'role': 'assistant', 'content': str(answer)[:1500]})
            return answer

    def _fitting(self):
        """The talk so far. If it is too long for the model, the oldest long messages are left out."""
        room = model.CONTEXT_TOKENS - ANSWER_TOKENS - guard.tokens(self.system) - 300
        talk = list(self._talk)
        for i in range(1, len(talk) - 1):  # never the question or the newest message
            if sum(guard.tokens(m['content']) for m in talk) <= room:
                break
            if len(talk[i]['content']) > 300:
                talk[i] = {**talk[i], 'content': '[an older result, left out to save space]'}
        return talk

    @property
    def calls_left(self):
        return self._calls_left

    def keep_real_quotes(self, items):
        """Only the items whose quote really is in the source it names"""
        kept = []
        for item in items:
            item['source'] = item['source'].strip().removeprefix('source ').strip()
            if item['source'] in self.shown and guard.is_quote(item['quote'], self.shown[item['source']]):
                kept.append(item)
            else:
                self.log('quote removed', f"{item['source']}: {item['quote']}")
        return kept


def text(length):
    return {'type': 'string', 'maxLength': length}


def one_of(*values):
    return {'type': 'string', 'enum': list(values)}


def a_list(item, longest):
    return {'type': 'array', 'items': item, 'maxItems': longest}


def an_object(**properties):
    return {'type': 'object', 'properties': properties, 'required': list(properties)}


EVIDENCE = a_list(an_object(source=text(20), quote=text(300)), 4)
