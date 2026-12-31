"""Suggests a category and priority for a site in the crawler's directory"""
from app.agents.context import EVIDENCE, AgentFailed, Rejected, an_object, one_of, text
from app.agents.pages import hosts_in, load_soup, pages_of, query, stop_terms, text_of
from app.utils.crawl_rules import has_stop_term

CATEGORIES = ('forum', 'market', 'shop', 'leak_site', 'hacking_service', 'fraud', 'directory', 'privacy_service',
              'news_or_blog', 'possible_abuse', 'unknown')
ANSWER = an_object(reason=text(600), evidence=EVIDENCE, category=one_of(*CATEGORIES), priority=one_of('low', 'medium', 'high'))
PAGES = 3


def check_input(data):
    site = data.get('site_id')
    rows = query('SELECT host FROM crawl_sites WHERE id = %s', (site,)) if type(site) is int else []
    if not rows:
        raise AgentFailed('There is no such site')
    return {'site_id': site}, rows[0]['host']


def from_chat(message):
    for host in hosts_in(message):
        rows = query('SELECT id FROM crawl_sites WHERE host = %s', (host,))
        if rows:
            return check_input({'site_id': rows[0]['id']})
    raise AgentFailed('Name a site from the crawler, like: @triage example.onion')


def run(context, data):
    rows = query('SELECT host, link_text, linked_from FROM crawl_sites WHERE id = %s', (data['site_id'],))
    if not rows:
        raise AgentFailed('The site is gone')
    site = rows[0]
    if has_stop_term(stop_terms(), site['link_text']):
        raise AgentFailed('The link text has a stop term. It was not shown to the model')
    parts, pages = [], 0
    for session_id in reversed(pages_of(site['host'], 50)):  # the first page visited is usually the front page
        loaded = load_soup(session_id)
        body = text_of(loaded[1]) if loaded else ''
        if len(body) > 40:
            parts.append(context.show(session_id, body, 1100))
            pages += 1
        if pages == PAGES:
            break
    if site['link_text']:
        parts.append('Text of a link that points to the site:\n' + context.show('link', site['link_text'], 100))
    if not parts:
        raise AgentFailed('Nothing is known about this site yet: no link text and no readable page')

    def check(answer):
        answer['evidence'] = context.keep_real_quotes(answer['evidence'])
        if answer['category'] != 'unknown' and not answer['evidence']:
            raise Rejected('None of the quotes is an exact copy from its source.')
        if not pages and answer['priority'] == 'high':
            answer['priority'] = 'medium'  # one link text is never enough for that

    answer = context.ask(f"The site is linked from {site['linked_from']} other sites.\n\n" + '\n\n'.join(parts), ANSWER, check)
    answer['action'] = (
        f"Block {site['host']}: the crawler will never open it" if answer['category'] == 'possible_abuse'
        else f"Set the category of {site['host']} to {answer['category']} and its priority to {answer['priority']}")
    return answer


def approve(cursor, user_id, row):
    # Imported here: crawl_model needs the finished app
    from app.models.crawl_model import CrawlModel
    output, site_id = row['output'], row['input']['site_id']
    if output['category'] == 'possible_abuse':
        CrawlModel._set_status(cursor, user_id, [site_id], 'blocked')
        return
    cursor.execute('UPDATE crawl_sites SET category = %s, priority = %s WHERE id = %s',
                   (output['category'], output['priority'], site_id))
    CrawlModel._log(cursor, user_id, output['action'])
