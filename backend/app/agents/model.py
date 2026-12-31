"""The only code that talks to a language model. Local Ollama only: page text must not leave this machine."""
import ipaddress
import json
import logging
import re
import time
from urllib.parse import urlsplit

import requests

from app.config import Config

CONTEXT_TOKENS = 8192  # tested with gemma4:e4b on a 6 GB graphics card
CALL_SECONDS = 240
RETRY_SECONDS = 5

log = logging.getLogger(__name__)


class ModelUnavailable(Exception):
    """Ollama or the model is missing. Try again later."""


class ModelRefused(Exception):
    """The model must not be used, or gave nothing usable"""


def _is_local(url):
    host = urlsplit(url).hostname or ''
    # `ollama` is the service in compose.yml. A name without a dot cannot be a public address
    if host in ('localhost', 'host.docker.internal', 'ollama'):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_private


def _request(method, path, **options):
    if not _is_local(Config.OLLAMA_URL):
        raise ModelRefused('OLLAMA_URL must be an address on this computer or in the private network')
    with requests.Session() as http:
        http.trust_env = False  # a proxy variable must not send page text elsewhere
        try:
            response = http.request(method, Config.OLLAMA_URL.rstrip('/') + path, allow_redirects=False, **options)
        except requests.RequestException as e:
            raise ModelUnavailable('Ollama does not answer. Is it running?') from e
    if response.status_code != 200:
        try:
            reason = str(response.json()['error'])[:300]
        except (ValueError, KeyError, TypeError):
            reason = f'status {response.status_code}'
        if response.status_code < 500:
            raise ModelRefused(f'Ollama: {reason}')
        log.warning('Ollama failed: %s', reason)
        if re.search('memory|no longer running|terminated|failed to (load|init)', reason, re.I):
            reason = 'The model could not start or stopped. The computer may be short of memory: close other programs and ask again'
        raise ModelUnavailable(reason)
    try:
        return response.json()
    except ValueError as e:
        raise ModelRefused('Ollama sent no valid answer') from e


def local_models():
    """
    Names of the models whose weights are on this disk. Ollama lists models that run in its cloud
    in the same way, so everything that does not clearly look local is left out.
    """
    return sorted(
        m['name'] for m in _request('GET', '/api/tags', timeout=5).get('models', [])
        if (m.get('details') or {}).get('format') == 'gguf' and m.get('size', 0) > 50_000_000
        and not m.get('remote_host') and not m.get('remote_model') and not m['name'].lower().endswith('cloud'))


def _grammar(schema):
    """The schema without length limits, which make Ollama's grammar slow. conform() applies them."""
    if isinstance(schema, dict):
        return {k: _grammar(v) for k, v in schema.items() if k != 'maxLength'}
    return [_grammar(v) for v in schema] if isinstance(schema, list) else schema


def ask(model, messages, schema, max_tokens):
    """Return (answer matching schema, tokens read, tokens written)"""
    if model not in local_models():
        raise ModelUnavailable(f'The model {model} is not installed on this computer')
    call = lambda: _request('POST', '/api/chat', timeout=(5, CALL_SECONDS), json={
        'model': model, 'messages': messages, 'format': _grammar(schema), 'stream': False, 'think': False,
        'truncate': False,  # else Ollama silently drops the start of a long prompt
        'keep_alive': '5m',
        'options': {'temperature': 0, 'num_ctx': CONTEXT_TOKENS, 'num_predict': max_tokens},
    })
    try:
        reply = call()
    except ModelUnavailable:  # often a crash while loading, and the next start works
        time.sleep(RETRY_SECONDS)
        reply = call()
    if reply.get('done_reason') == 'length':
        raise ModelRefused('The answer was too long')
    try:
        answer = conform(json.loads(reply['message']['content']), schema)
    except (ValueError, KeyError, TypeError) as e:
        raise ModelRefused(f'The answer does not have the required form: {e}') from e
    return answer, reply.get('prompt_eval_count', 0), reply.get('eval_count', 0)


def conform(value, schema):
    """Check an answer again without trusting the model server. Unknown fields are dropped, long texts cut."""
    if 'enum' in schema:
        if value not in schema['enum']:
            raise ValueError(f'unexpected value {str(value)[:50]!r}')
        return value
    kind = schema['type']
    if kind == 'object':
        if not isinstance(value, dict):
            raise ValueError('object expected')
        return {k: conform(value[k], part) for k, part in schema['properties'].items()}
    if kind == 'array':
        if not isinstance(value, list):
            raise ValueError('list expected')
        return [conform(v, schema['items']) for v in value[:schema['maxItems']]]
    if kind == 'string':
        if not isinstance(value, str):
            raise ValueError('text expected')
        return value[:schema['maxLength']].strip()
    if kind == 'boolean' and isinstance(value, bool):
        return value
    raise ValueError(f'{kind} expected')
