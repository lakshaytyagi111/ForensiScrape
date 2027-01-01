"""Search in the user's own saved pages, without the language model. Library decides what those are, as for the chat"""
import re

from flask import Blueprint, request, session

from app.agents.library import MAX_PAGES, Library
from app.middlewares.auth_required import login_required
from app.routes.admin_routes import Invalid, invalid, ok

search_bp = Blueprint('search', __name__)
search_bp.register_error_handler(Invalid, invalid)

PER_PAGE, MAX_VALUES, SHORTEST, LONGEST = 50, 300, 3, 200


def _row(page):
    return {'id': page['id'], 'url': page['final_url'], 'title': page['title'], 'host': page['host'], 'saved_at': page['scraped_at'],
            'versions': page.get('versions', 1)}


def _value(found):
    """Wallets are kept as `bitcoin:ADDRESS`"""
    chain, _, address = found['value'].partition(':') if found['kind'] == 'crypto' else (None, None, found['value'])
    return {'kind': found['kind'], 'chain': chain, 'value': address}


@search_bp.route('/search')
@login_required
def search():
    """
    ?q= looks in titles, addresses, page numbers, and the wallets and contacts that were found, not in the text of the pages.
    ?site= lists the pages of one host, those of the crawler too. Both with &offset=. `values` only with the first page.
    """
    words, site = request.args.get('q', '').strip()[:LONGEST], request.args.get('site', '').strip().lower()[:LONGEST]
    offset = min(max(request.args.get('offset', 0, type=int), 0), MAX_PAGES)
    number = re.fullmatch(r'(?:page\s*)?(\d{1,15})', words, re.I)
    if not site and not number and len(words) < SHORTEST:
        raise Invalid(f'Type at least {SHORTEST} characters')
    library = Library(session['user_id'])
    answer = {'values': [], 'page': None, 'from_crawler': None, 'library_full': len(library.ids) >= MAX_PAGES}
    if site:
        pages = [page for page in library.addresses() if page['host'] == site]
        answer['from_crawler'] = library.crawled([page['id'] for page in pages])
    else:
        pages = library.addresses(words) if len(words) >= SHORTEST else []
        if number and int(number[1]) in library.pages:
            answer['page'] = _row(library.pages[int(number[1])])
        if offset == 0 and len(words) >= SHORTEST:
            found = library.find_value(words)
            answer['values'] = [{**_value(f), **_row(library.pages[f['id']])} for f in found if f['id'] in library.pages]
            answer['values_cut'] = len(found) >= MAX_VALUES
    return ok({**answer, 'total': len(pages), 'pages': [_row(page) for page in pages[offset:offset + PER_PAGE]]})
