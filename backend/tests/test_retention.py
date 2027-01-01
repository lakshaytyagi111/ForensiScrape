"""Deleting what is old: never without the operator, never what a case needs. All hosts and texts are invented"""
import threading
import time

import pytest

from tests.agent_helpers import add_site
from tests.test_accounts import second_connection
from tests.test_agents import ollama, work  # noqa: F401
from tests.test_chat import ask, own, reply, step, turns
from tests.test_crawler import admin, crawler, run, site, start  # noqa: F401
from tests.test_deletion import COLUMNS, GONE, SECRETS, URL, everything, hold, new_case, pause, places, world  # noqa: F401
from tests.test_jobs import count, worker  # noqa: F401
from tests.test_removal import hide, in_background, log, report, restore, state


@pytest.fixture(autouse=True)
def fresh(db, monkeypatch):
    from app.services import retention
    monkeypatch.setattr(retention, 'page_retention', retention.PageRetention())


def settings(admin, status=200, **changes):
    response = admin.put('/admin/settings', json=changes)
    assert response.status_code == status, response.text
    return response.json['data'] if status == 200 else response.json


def begin(db):
    """The seven days after the change are over"""
    db.execute('UPDATE install_settings SET keep_pages_since = keep_pages_since - INTERVAL 169 HOUR')


def switch_on(admin, db, days=30):
    settings(admin, keep_pages_days=days, confirm_retention=True)
    begin(db)


def clean():
    """All rounds until nothing is left"""
    from app.services.retention import delete_logs, page_retention
    page_retention._next = 0
    pages = 0
    while deleted := page_retention.run():
        pages += deleted
    return delete_logs(), pages


def age(db, *pages, days=400):
    db.execute(f"UPDATE scraping_sessions SET scraped_at = NOW() - INTERVAL {days} DAY {'WHERE id IN %s' if pages else ''}", (pages,) if pages else None)


def add_logs(db, *days):
    for day in days:
        db.execute("INSERT INTO request_logs (user_id, ip_address, endpoint, method, timestamp, status_code) VALUES (1, '10.0.0.1', 'x', 'GET', NOW() - INTERVAL %s DAY, 200)", (day,))


@pytest.fixture
def logs(db):
    db.execute('TRUNCATE request_logs')
    add_logs(db, 1, 5, 20, 100, 4000)


# ---- off until somebody turns it on ----

def test_nothing_is_deleted_by_itself(admin, db, world, logs):
    data = admin.get('/admin/settings').json['data']
    assert data['keep_logs_days'] is data['keep_pages_days'] is data['keep_pages_from'] is None
    age(db, days=9000)
    db.execute('SELECT COUNT(*) AS n FROM request_logs')
    before = db.fetchone()['n']
    assert clean() == (0, 0)
    db.execute('SELECT COUNT(*) AS n FROM request_logs')
    assert db.fetchone()['n'] >= before and count(db, 'scraping_sessions') == 2


def test_it_says_before_how_much_it_deletes(admin, db, logs):
    pages = [own(1, f'http://p{i}.test/', f'<p>{i}</p>') for i in range(6)]
    age(db, *pages[:5])
    new_case(admin, pages[0])
    hide(admin, pages[1])
    hide(admin, pages[2])
    restore(admin, pages[2])  # checked, so it is a page like any other
    answer = settings(admin, 409, keep_pages_days=365, purpose='Changed')
    assert answer == {'success': False, 'code': 'confirm_retention', 'logs': None, 'pages': 3, 'error': 'This deletes older data for good. Confirm it'}
    assert settings(admin, 409, keep_logs_days=90, keep_pages_days=500)['pages'] == 0
    answer = settings(admin, 409, keep_logs_days=90, confirm_retention=False)
    assert (answer['logs'], answer['pages']) == (2, None)
    data = admin.get('/admin/settings').json['data']
    assert data['purpose'] == '' and data['keep_logs_days'] is data['keep_pages_days'] is None and log(db, 'settings') == []

    data = settings(admin, keep_logs_days=90, keep_pages_days=365, purpose='Changed', confirm_retention=True)
    assert (data['keep_logs_days'], data['keep_pages_days'], data['purpose']) == (90, 365, 'Changed')
    assert abs(data['keep_pages_from'] - time.time() - 7 * 86400) < 60
    assert log(db, 'settings') == ['Changed settings: keep_logs_days = 90, keep_pages_days = 365, purpose']
    begin(db)
    assert clean() == (2, 3)  # exactly what was said


def test_what_needs_a_confirmation(admin, db):
    settings(admin, keep_logs_days=90, confirm_retention=True)
    settings(admin, keep_logs_days=100)          # longer
    settings(admin, keep_logs_days=100)          # the same
    settings(admin, 409, keep_logs_days=99)
    settings(admin, keep_logs_days=None)         # off
    assert log(db, 'settings')[-1] == 'Changed settings: keep_logs_days = off'
    settings(admin, 409, keep_logs_days=100)     # on again
    settings(admin, purpose='x', confirm_retention=True)  # does not matter
    for bad in ({'keep_logs_days': 6}, {'keep_logs_days': 0}, {'keep_pages_days': 29}, {'keep_pages_days': -1}, {'keep_pages_days': '90'},
                {'keep_pages_days': True}, {'keep_pages_from': 1}, {'keep_pages_since': None}, {'keep_logs_days': 90, 'confirm_retention': 1}):
        settings(admin, 400, **bad)


def test_everybody_can_read_the_periods(admin, db, client):
    settings(admin, keep_logs_days=90, confirm_retention=True)
    data = client(2).get('/about').json['data']
    assert data['keep_logs_days'] == 90 and data['keep_pages_days'] is None and 'keep_pages_from' not in data


def test_everybody_is_told_in_the_days_before(admin, db, client):
    def told():
        return [(a['message'], a['since']) for a in client(2).get('/alerts').json['data']['system'] if a['key'] == 'pages_expire']
    settings(admin, keep_logs_days=90, confirm_retention=True)
    assert told() == []
    start = settings(admin, keep_pages_days=365, confirm_retention=True)['keep_pages_from']
    assert told() == [('Saved pages older than 365 days will be deleted. Put pages you need into a case', start)]
    settings(admin, keep_pages_days=None)
    assert told() == []
    settings(admin, keep_pages_days=365, confirm_retention=True)
    begin(db)
    from app.models.settings_model import SettingsModel
    SettingsModel.forget()
    assert told() == []  # it has begun


# ---- logs ----

def test_old_log_entries_go(admin, db, logs):
    settings(admin, keep_logs_days=7, confirm_retention=True)
    db.execute("INSERT INTO crawl_log (at, user_id, actor, area, action) VALUES (NOW() - INTERVAL 9 YEAR, 1, 'user1', 'users', 'Old')")
    from app.services.retention import delete_logs
    assert delete_logs() == 3 and delete_logs() == 0
    assert log(db, 'users') == ['Old']  # what administrators did is never deleted


def test_logs_go_in_steps(admin, db, logs, monkeypatch):
    from app.services import retention
    monkeypatch.setattr(retention, 'LOGS_AT_ONCE', 2)
    settings(admin, keep_logs_days=7, confirm_retention=True)
    assert [retention.delete_logs() for _ in range(3)] == [2, 1, 0]


# ---- pages ----

def test_a_page_goes_a_week_after_the_change(admin, db):
    page = own(1, URL, '<p>x</p>')
    age(db, page)
    settings(admin, keep_pages_days=100, confirm_retention=True)
    assert clean() == (0, 0)
    db.execute('UPDATE install_settings SET keep_pages_since = NOW() - INTERVAL 167 HOUR')
    assert clean() == (0, 0)
    begin(db)
    settings(admin, keep_pages_days=200)  # every change gives a new week
    assert clean() == (0, 0)
    begin(db)
    settings(admin, keep_pages_days=None)
    assert clean() == (0, 0) and admin.get('/admin/settings').json['data']['keep_pages_from'] is None
    switch_on(admin, db)
    assert clean() == (0, 1) and log(db)[-1] == 'Deleted 1 saved page because of their age'


def test_what_stays_of_an_old_page(admin, client, db, world):
    """Nothing it contained. Its address stays with the crawler, which may open it again"""
    db.execute('DELETE FROM cases')
    age(db, world.page)
    switch_on(admin, db)
    assert clean() == (0, 1)
    # The second request only names the address, which its user typed
    kept = {'chat_requests': ('quokka',), 'crawl_pages': ('quokka',), 'crawl_sites': ('zanzibar', 'quokka', 'walrus'), 'scrape_jobs': ('quokka',), 'agent_runs': ('walrus',)}
    for table, text in everything(db).items():
        assert not [s for s in SECRETS if s in text and s not in kept.get(table, ())], table
    assert places(db, world.page) == {('run_pages', 'session_id'), ('scrape_jobs', 'session_id')}
    assert count(db, 'removed_pages') == 0
    turn = turns(admin, world.chat)[0]
    assert turn['question'] == 'What do they bake?' and turn['output'] is None
    assert admin.get('/scrap/jobs/done/result').status_code == 404
    db.execute("SELECT url, message FROM scrape_jobs WHERE id = 'done'")
    assert db.fetchone() == {'url': '', 'message': 'This page was deleted because of its age'}
    db.execute("SELECT status FROM scrape_jobs WHERE id = 'waiting'")
    assert db.fetchone()['status'] == 'queued'  # the address is not refused
    assert client(2).post('/scrap/jobs', json={'url': 'http://a.test/quokka-path'}).status_code == 202


def test_the_crawler_saves_it_again(admin, db, crawler, tor):
    """Although its content has not changed since the last visit"""
    tor.pages['a.test'] = b'<title>Same</title>'
    start(admin)
    admin.post('/admin/crawler/sites', json={'urls': ['http://a.test/'], 'respect_robots': False})
    run(crawler, db, 1)
    db.execute('SELECT id FROM scraping_sessions')
    page = db.fetchone()['id']
    admin.post(f"/admin/crawler/sites/{site(db)['id']}/crawl-again")
    run(crawler, db, 1)
    assert count(db, 'scraping_sessions') == 1
    age(db, page)
    switch_on(admin, db)
    assert clean() == (0, 1)
    assert admin.post(f"/admin/crawler/sites/{site(db)['id']}/crawl-again").status_code == 200
    assert count(db, 'scraping_sessions') == 0
    run(crawler, db, 1)
    assert count(db, 'scraping_sessions') == 1


def test_which_pages_stay(admin, client, db, work, ollama):
    names = ('case', 'answer', 'held', 'hidden', 'blocked', 'young', 'checked', 'old')
    pages = {name: own(2, f'http://{name}.test/', f'<p>text of {name}</p>') for name in names}
    age(db, *(p for name, p in pages.items() if name != 'young'))
    me = client(2)
    new_case(me, pages['case'])
    ask(me, 'What?')
    answer = work(step('read_page', pages['answer']), step('answer'), reply('text', pages['answer'], 'text of answer'))['id']
    me.post(f"/cases/{new_case(me)}/items", json={'run_id': answer})  # only an answer from it is in the case
    hold(me, new_case(me, pages['held']))
    report(me, pages['hidden'], 'http://hidden.test/')
    admin.put('/admin/crawler/sites', json={'ids': [add_site(db, 'blocked.test')], 'status': 'blocked'})
    hide(admin, pages['checked'])
    restore(admin, pages['checked'])
    switch_on(admin, db)
    assert clean() == (0, 2)
    db.execute('SELECT id FROM scraping_sessions')
    assert {row['id'] for row in db.fetchall()} == {pages[n] for n in names if n not in ('checked', 'old')}
    assert state(db, pages['hidden'])['state'] == state(db, pages['blocked'])['state'] == 'hidden' and state(db, pages['checked']) is None
    # Once the case is gone, it is a page like any other
    db.execute('DELETE FROM cases WHERE hold_at IS NULL')
    assert clean() == (0, 2)


def test_only_a_few_at_a_time(admin, db):
    from app.services.retention import page_retention
    for i in range(7):
        own(1, f'http://p{i}.test/', f'<p>{i}</p>')
    age(db)
    switch_on(admin, db)
    assert [page_retention.run() for _ in range(3)] == [5, 2, 0]
    assert log(db)[-1] == 'Deleted 7 saved pages because of their age'
    age(db, own(1, URL, '<p>x</p>'))
    assert page_retention.run() == 0  # it looks again after a while


def test_pages_that_fail_do_not_stop_the_others(admin, db, monkeypatch, caplog):
    from app.services import retention
    pages = [own(1, f'http://p{i}.test/', f'<p>{i}</p>') for i in range(12)]
    age(db)
    switch_on(admin, db)
    real = retention.remove_content

    def fails(cursor, session_id, **options):
        if session_id in pages[:6]:
            raise ValueError('quokka')
        real(cursor, session_id, **options)
    monkeypatch.setattr(retention, 'remove_content', fails)
    for _ in range(5):
        retention.page_retention._next = 0
        retention.page_retention.run()
    assert count(db, 'scraping_sessions') == 6 and 'quokka' not in caplog.text
    monkeypatch.setattr(retention, 'remove_content', real)
    assert clean() == (0, 6)


# ---- at the same moment ----

def test_a_page_is_put_into_a_case_while_it_is_deleted(admin, db, monkeypatch):
    """The deletion was first: the entry waits, and is refused"""
    from app.services import retention
    page, case = own(1, URL, '<p>Quokka</p>'), new_case(admin)
    hold(admin, case)
    age(db, page)
    switch_on(admin, db)
    paused = pause(monkeypatch, retention, 'remove_content')
    deleting, deleted = in_background(clean)
    assert paused.reached.wait(10)
    adding, added = in_background(lambda: admin.post(f'/cases/{case}/items', json={'session_id': page}).status_code)
    time.sleep(0.4)
    assert not added
    paused.go.set()
    deleting.join(15), adding.join(15)
    assert deleted == [(0, 1)] and added == [404] and count(db, 'case_items') == 0


def test_a_page_is_deleted_while_it_is_put_into_a_case(admin, db):
    """The entry was first, but is not saved yet: the page stays"""
    page, case = own(1, URL, '<p>Quokka</p>'), new_case(admin)
    age(db, page)
    switch_on(admin, db)
    with second_connection(db) as conn:
        cursor = conn.cursor()
        conn.begin()
        cursor.execute("INSERT INTO case_items (id, case_id, session_id, kind, content, created_at) VALUES (1, %s, %s, 'page', '{}', NOW())", (case, page))
        cursor.execute('INSERT INTO case_item_pages (item_id, session_id) VALUES (1, %s)', (page,))
        deleting, deleted = in_background(clean)
        time.sleep(0.4)
        assert not deleted
        conn.commit()
        deleting.join(15)
    assert deleted == [(0, 0)] and count(db, 'scraping_sessions') == 1


def test_an_answer_and_an_alert_from_a_page_that_has_just_gone(admin, db):
    from app.db_pool import transaction
    from app.models.removal_model import RemovalModel
    page = own(1, URL, '<p>Quokka</p>')
    with transaction() as conn, conn.cursor() as cursor:
        assert RemovalModel.any_removed(cursor, [page, page], lock=True) is False
        assert RemovalModel.any_removed(cursor, [page, 999], lock=True) and not RemovalModel.any_removed(cursor, [999])


def test_switching_it_off_waits_and_then_nothing_more_goes(admin, db, monkeypatch):
    from app.services import retention
    pages = [own(1, f'http://p{i}.test/', f'<p>{i}</p>') for i in range(3)]
    age(db)
    switch_on(admin, db)
    paused = pause(monkeypatch, retention, 'remove_content')
    deleting, deleted = in_background(clean)
    assert paused.reached.wait(10)
    changing, changed = in_background(lambda: settings(admin, keep_pages_days=None))
    time.sleep(0.4)
    assert not changed
    paused.go.set()
    changing.join(15)
    left = count(db, 'scraping_sessions')
    deleting.join(15)
    assert changed and count(db, 'scraping_sessions') == left and left < len(pages)


def test_a_stop_in_the_middle(admin, db, world, monkeypatch):
    """Before each single query: the page is whole or gone"""
    import pymysql

    from tests.test_deletion import Stop
    db.execute('DELETE FROM cases')
    age(db, world.page)
    switch_on(admin, db)
    real, left, stopped, whole, here = pymysql.cursors.DictCursor.execute, [0], 0, everything(db), threading.get_ident()

    def execute(cursor, *args):
        if threading.get_ident() == here:  # not the thread that writes the request log
            left[0] -= 1
            if left[0] == 0:
                raise Stop()
        return real(cursor, *args)
    from app.services import retention
    while count(db, 'scraping_sessions') == 2:
        with monkeypatch.context() as patch:
            left[0] = stopped + 1
            patch.setattr(pymysql.cursors.DictCursor, 'execute', execute)
            try:
                retention.PageRetention().run()
            except Stop:
                if count(db, 'scraping_sessions') == 2:
                    now = everything(db)
                    assert {t for t in now if now[t] != whole[t]} <= {'request_logs'}
        stopped += 1
    assert stopped > 25
