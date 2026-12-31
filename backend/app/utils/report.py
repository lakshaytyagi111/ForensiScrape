"""A case as one HTML file that can be read and printed without this system. Page text is only ever shown as text."""
from datetime import datetime, timezone
from html import escape

STYLE = ('body{font:15px/1.5 system-ui,sans-serif;max-width:50rem;margin:2rem auto;padding:0 1rem;color:#111}'
         'h1{font-size:1.6rem}h2{font-size:1.15rem;margin-top:2rem;border-top:1px solid #ccc;padding-top:1rem}'
         'blockquote{margin:.5rem 0;padding-left:1rem;border-left:3px solid #999}p,td,blockquote{overflow-wrap:anywhere;white-space:pre-wrap}'
         'table{border-collapse:collapse;width:100%;font-size:13px}td,th{border:1px solid #ccc;padding:.3rem;text-align:left;vertical-align:top}'
         '.bad{color:#b00}.note{color:#555;font-size:13px}')
HASH = {True: 'matches the saved page', False: '<b class="bad">DOES NOT MATCH the saved page</b>', None: 'cannot be checked'}
COPY = {True: 'The saved copy is unchanged since it was saved', False: '<b class="bad">The saved copy HAS CHANGED since it was saved</b>'}


def _check(result):
    """What the check of one page showed. A page that was not saved byte for byte must not look like one that was."""
    if result.get('copy_ok') is None:
        return HASH[result.get('hash_ok')]
    removed = result['removed_data']
    if removed:
        files = '1 embedded file was' if removed == 1 else f'{removed} embedded files were'
        why = f'{files} removed before saving, so the hash of the received page cannot be computed again'
    else:
        why = 'The received bytes do not fit the character set of the page, so their hash cannot be computed again'
    return f"{why}. {COPY[result['copy_ok']]} (SHA-256 of its text in UTF-8: {escape(result['saved_sha256'])})."


def _when(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime('%Y-%m-%d %H:%M UTC')


def build(case, checks, author):
    e = lambda value: escape(str(value if value is not None else 'unknown'))
    pages, parts = {}, []
    for number, item in enumerate(case['items'], 1):
        c = item['content']
        parts.append(f"<h2>{number}. {e({'answer': 'Question', 'page': 'Saved page', 'note': 'Note', 'removed': 'Removed'}[item['kind']])}</h2>"
                     f"<p class=note>Added {_when(item['created_at'])}</p>")
        if item['kind'] in ('note', 'removed'):
            parts.append(f"<p>{e(c['text'])}</p>")
        elif item['kind'] == 'page':
            pages[c['session_id']] = c
            parts.append(f"<p>Page {c['session_id']}: {e(c['title'])}\n{e(c['url'])}</p>")
        else:
            pages.update((p['session_id'], p) for p in c['pages'].values())
            parts.append(f"<p><b>{e(c['question'])}</b></p><p>{e(c['answer'])}</p>")
            for f in c['findings']:
                source = int(f['source']) if f['source'].isdigit() else None
                found = checks.get(source, {}).get('quotes', {}).get(f['quote'])
                where = f"page {source}, {'found in its visible text again' if found else 'from its technical data or extracted values'}" \
                    if source else f"from the lookup “{e(f['source'])}”"
                parts.append(f"<p>{e(f['claim'])}</p><blockquote>{e(f['quote'])}</blockquote><p class=note>Source: {where}</p>")
            if not c['findings']:
                parts.append('<p class=bad>No quote backs this answer.</p>')
            if c['not_found']:
                parts.append(f"<p>Not found: {e(c['not_found'])}</p>")
            parts.append(f"<p class=note>Written by the language model {e(c['model'])}, instructions {e(c['prompt_version'])}. "
                         f"Lookups: {e('; '.join(s['kind'] + ' ' + s['detail'] for s in c['steps']) or 'none')}</p>")
    rows = ''.join(f"<tr><td>{i}<td>{e(p['url'])}<td>{e(p['fetched_at'])}<td>{e(p['sha256'])}<br>{_check(checks.get(i, {}))}</tr>"
                   for i, p in sorted(pages.items()))
    sources = f'<h2>Sources</h2><table><tr><th>Page<th>Address<th>Received<th>SHA-256 of the received bytes</tr>{rows}</table>' if rows else ''
    notes = f"<h2>Notes</h2><p>{e(case['notes'])}</p>" if case['notes'] else ''
    return (f"<!doctype html><html lang=en><meta charset=utf-8><title>{e(case['title'])}</title><style>{STYLE}</style><h1>{e(case['title'])}</h1>"
            f"<p class=note>Exported {_when(datetime.now().timestamp())} by {e(author)}. Case opened {_when(case['created_at'])}.\n"
            'Answers were written by a language model. They are leads, not findings of fact, and must be checked against the sources.</p>'
            f"{notes}{''.join(parts)}{sources}</html>")
