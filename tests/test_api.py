"""test_api.py -- ee-api (api/, ee-api.jar) on a live database, with a little bank of its own (fake_bank.py) for
the passwords:

    (cd api && mvn -q -B package -DskipTests)
    EE_DSN=ee/<password>@localhost:1521/FREEPDB1 python3 -m pytest -q tests

Its users tst_* (ADMIN, EDIT, VIEW) are made here and removed at the end. Its entries are in 2098 and stay,
cancelled (an entry is never deleted: the reports leave them out). Without EE_DSN, java or the jar: skipped.
"""
import json
import os
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

from fake_bank import FakeBank

oracledb = pytest.importorskip('oracledb')

HERE = os.path.dirname(os.path.abspath(__file__))
JAR = os.path.join(HERE, '..', 'api', 'target', 'ee-api.jar')
DSN = os.environ.get('EE_DSN')
pytestmark = pytest.mark.skipif(not DSN or not shutil.which('java') or not os.path.exists(JAR),
                                reason='EE_DSN, java and api/target/ee-api.jar needed')

PW = {'tst_adm': 'pa-adm', 'tst_ed': 'pa-ed', 'tst_vw': 'pa-vw', 'tst_out': 'pa-out', 'tst_lock': 'pa-lock'}
ROLE = {'tst_adm': 'ADMIN', 'tst_ed': 'EDIT', 'tst_vw': 'VIEW', 'tst_lock': 'EDIT'}
Y = 2098


def db():
    user, rest = DSN.split('/', 1)
    pw, where = rest.rsplit('@', 1)
    return oracledb.connect(user=user, password=pw, dsn=where)


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope='module')
def env():
    c = db()
    cur = c.cursor()
    for u, r in ROLE.items():
        cur.callproc('ee_auth.set_user', [u, 'Δοκιμή ' + u, r, 'Y'])
    c.commit()
    bank = FakeBank(PW, locked={'tst_lock'})
    user, rest = DSN.split('/', 1)
    pw, where = rest.rsplit('@', 1)
    port = free_port()
    e = dict(os.environ, EE_API_PORT=str(port), EE_API_BIND='127.0.0.1', EE_DB_URL='jdbc:oracle:thin:@//' + where,
             EE_DB_USER=user, EE_DB_PASSWORD=pw, EE_BANK_URL=bank.url)
    proc = subprocess.Popen(['java', '-jar', JAR], env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    base = 'http://127.0.0.1:%d' % port
    for _ in range(120):
        try:
            urllib.request.urlopen(base + '/api/health', timeout=2)
            break
        except OSError:
            time.sleep(0.5)
    else:
        proc.kill()
        pytest.fail('ee-api did not start: ' + proc.stdout.read().decode(errors='replace')[-2000:])
    yield {'base': base, 'bank': bank, 'db': c}
    proc.terminate()
    proc.wait(10)
    bank.close()
    # (the entries of the tests: cancelled; the months opened; the users out)
    cur.execute("update ee_period set closed = 'N' where year = :y", y=Y)
    for (i,) in cur.execute("select id from ee_entry where extract(year from entry_date) = :y and status = 'A'", y=Y).fetchall():
        cur.callproc('ee_core.cancel_entry', [i, 'τέλος της δοκιμής'])
    cur.execute("delete from ee_session where username like 'tst\\_%' escape '\\'")
    cur.execute("delete from ee_user where username like 'tst\\_%' escape '\\'")
    c.commit()
    c.close()


def call(env, path, body=None, token=None):
    req = urllib.request.Request(env['base'] + '/api/' + path, method='POST' if body is not None else 'GET',
                                 data=json.dumps(body).encode() if body is not None else None)
    req.add_header('Content-Type', 'application/json')
    if token:
        req.add_header('Authorization', 'Bearer ' + token)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b'{}')


def login(env, name):
    s, r = call(env, 'auth/login', {'username': name, 'password': PW[name]})
    assert s == 200, r
    return r['token']


def test_the_login_through_the_bank(env):
    s, r = call(env, 'auth/login', {'username': 'TST_ED', 'password': PW['tst_ed']})
    assert s == 200 and r['role'] == 'EDIT' and r['username'] == 'tst_ed' and len(r['token']) > 30
    assert 't-tst_ed' in env['bank'].logouts                    # its session at the bank: closed at once
    cur = env['db'].cursor()
    cur.execute("select count(*) from ee_session where token_hash = standard_hash(:t, 'SHA256')", t=r['token'])
    assert cur.fetchone()[0] == 0                               # (the hash is hex lower case: not raw)
    cur.execute("select count(*) from ee_session where token_hash = lower(rawtohex(standard_hash(:t, 'SHA256')))", t=r['token'])
    assert cur.fetchone()[0] == 1                               # only its hash kept, never the token
    s, me = call(env, 'me', token=r['token'])
    assert s == 200 and me == {'username': 'tst_ed', 'role': 'EDIT'}
    assert call(env, 'auth/logout', {}, r['token'])[0] == 200
    assert call(env, 'me', token=r['token'])[0] == 401


def test_a_wrong_password_a_locked_one_not_a_user_the_bank_away(env):
    s, r = call(env, 'auth/login', {'username': 'tst_ed', 'password': 'wrong'})
    assert s == 401 and r['error'] == 'bad_login'
    s, r = call(env, 'auth/login', {'username': 'tst_lock', 'password': PW['tst_lock']})
    assert s == 423
    s, r = call(env, 'auth/login', {'username': 'tst_out', 'password': PW['tst_out']})   # right at the bank, not here
    assert s == 403 and 'ADMIN' in r['message']
    env['bank'].logins.clear()
    s, r = call(env, 'auth/login', {'username': 'tst_out', 'password': 'wrong'})         # asked of the bank all the same
    assert s == 401 and env['bank'].logins == ['tst_out']
    env['bank'].mode = 'gone'
    try:
        s, r = call(env, 'auth/login', {'username': 'tst_ed', 'password': PW['tst_ed']})
        assert s == 503
    finally:
        env['bank'].mode = 'up'
    assert call(env, 'entries')[0] == 401
    assert call(env, 'entries', token='not-a-token-at-all-really')[0] == 401


def test_an_entry_corrected_cancelled_and_who(env):
    t = login(env, 'tst_ed')
    _, lists = call(env, 'lists', token=t)
    sales = next(c['id'] for c in lists['categories'] if c['name'] == 'Πωλήσεις εμπορευμάτων')
    s, e = call(env, 'entries', {'category_id': sales, 'entry_date': f'{Y}-02-10', 'net': '100', 'doc_type': 'ΤΠ',
                                 'doc_no': 'T-1', 'descr': 'Δοκιμή API'}, t)
    assert s == 200, e
    assert (e['kind'], e['vat_code'], e['net'], e['vat'], e['gross']) == ('I', '24', 100, 24, 124)
    assert e['created_by'] == 'tst_ed' and e['book_no'] >= 1     # the user of the page, not EE
    s, e2 = call(env, 'entries/%d' % e['id'], {'category_id': sales, 'entry_date': f'{Y}-02-11', 'net': '50',
                                                'vat_code': '13', 'paid_by': 'CASH', 'doc_type': 'ΤΠ',
                                                'doc_no': 'T-1', 'descr': 'Δοκιμή API'}, t)
    assert s == 200 and (e2['net'], e2['vat'], e2['vat_code'], e2['paid_by']) == (50, 6.5, '13', 'CASH')
    assert e2['changed_by'] == 'tst_ed'
    s, r = call(env, 'entries', {'category_id': sales, 'entry_date': f'{Y}-02-10', 'net': '100', 'vat': '30'}, t)
    assert s == 400 and r['error'] == 'EE-112'                    # the words of the database
    s, r = call(env, 'entries/%d/cancel' % e['id'], {'reason': ''}, t)
    assert s == 400 and r['error'] == 'EE-116'
    s, r = call(env, 'entries/%d/cancel' % e['id'], {'reason': 'Λάθος'}, t)
    assert s == 200 and r['status'] == 'X' and r['book_no'] is None
    s, rows = call(env, f'entries?from={Y}-01-01&to={Y}-12-31&status=ALL&q=' + urllib.parse.quote('δοκιμή api'), token=t)
    assert e['id'] in [x['id'] for x in rows] and all('Δοκιμή API' in x['descr'] for x in rows)   # (earlier runs too)
    s, rows = call(env, f'entries?from={Y}-01-01&to={Y}-12-31', token=t)
    assert e['id'] not in [x['id'] for x in rows]


def test_the_roles(env):
    v = login(env, 'tst_vw')
    _, lists = call(env, 'lists', token=v)
    rent = next(c['id'] for c in lists['categories'] if c['name'] == 'Ενοίκια')
    assert call(env, f'entries?from={Y}-01-01&to={Y}-12-31', token=v)[0] == 200
    assert call(env, 'reports?year=%d' % Y, token=v)[0] == 200
    s, r = call(env, 'entries', {'category_id': rent, 'entry_date': f'{Y}-03-01', 'net': '10'}, v)
    assert s == 403
    ed = login(env, 'tst_ed')
    assert call(env, 'periods/%d/3/close' % Y, {}, ed)[0] == 403
    assert call(env, 'categories', {'kind': 'E', 'name': 'Από EDIT'}, ed)[0] == 403
    assert call(env, 'users', token=ed)[0] == 403
    assert call(env, 'partners', {'name': 'Συνεργάτης δοκιμής (lab)'}, ed)[0] == 200


def test_a_closed_month_and_the_reports(env):
    a = login(env, 'tst_adm')
    _, lists = call(env, 'lists', token=a)
    cat = {c['name']: c['id'] for c in lists['categories']}
    for d, c, net in ((f'{Y}-05-03', 'Πωλήσεις εμπορευμάτων', 1000), (f'{Y}-05-04', 'Αγορές εμπορευμάτων', 500),
                      (f'{Y}-05-05', 'Ενοίκια', 300)):
        assert call(env, 'entries', {'category_id': cat[c], 'entry_date': d, 'net': net}, a)[0] == 200
    s, r = call(env, 'reports?year=%d' % Y, token=a)
    may = next(m for m in r['months'] if m['month'] == 5)
    assert (may['income_net'], may['expense_net'], may['result']) == (1000, 800, 200)
    assert next(v for v in r['vat'] if v['month'] == 5)['due'] == 120          # 240 - 120
    s, r = call(env, 'periods/%d/5/close' % Y, {}, a)
    assert s == 200 and r['closed'] == 'Y'
    s, ps = call(env, 'periods?year=%d' % Y, token=a)
    m5 = ps[4]
    assert (m5['month'], m5['closed'], m5['entries'], m5['closed_by']) == (5, 'Y', 3, 'tst_adm')
    s, r = call(env, 'entries', {'category_id': cat['Ενοίκια'], 'entry_date': f'{Y}-05-20', 'net': 1}, a)
    assert s == 400 and r['error'] == 'EE-110'
    assert call(env, 'periods/%d/5/open' % Y, {}, a)[0] == 200


def test_users_and_categories_by_an_admin(env):
    a = login(env, 'tst_adm')
    s, r = call(env, 'users', {'username': 'TST_OUT', 'role': 'VIEW', 'full_name': 'Δοκιμή'}, a)
    assert s == 200 and r == {'username': 'tst_out', 'full_name': 'Δοκιμή', 'role': 'VIEW', 'active': 'Y'}
    assert call(env, 'auth/login', {'username': 'tst_out', 'password': PW['tst_out']})[0] == 200
    t = login(env, 'tst_out')
    assert call(env, 'users', {'username': 'tst_out', 'role': 'VIEW', 'active': 'N'}, a)[0] == 200
    assert call(env, 'me', token=t)[0] == 401                     # out: his sessions closed
    s, r = call(env, 'users', {'username': 'x y', 'role': 'VIEW'}, a)
    assert s == 400 and r['error'] == 'EE-123'
    s, c = call(env, 'categories', {'kind': 'E', 'name': 'Κατηγορία δοκιμής API', 'vat_code': '24'}, a)
    assert s == 200
    s, c2 = call(env, 'categories/%d' % c['id'], {'name': c['name'], 'vat_code': '24', 'e3_code': '999', 'active': 'N'}, a)
    assert s == 200 and (c2['e3_code'], c2['active']) == ('999', 'N')
    env['db'].cursor().execute('delete from ee_category where id = :1', [c['id']])
    env['db'].commit()


def test_the_pages_are_served(env):
    with urllib.request.urlopen(env['base'] + '/web/') as r:
        assert r.status == 200 and 'app.js' in r.read().decode()
        assert "default-src 'self'" in r.headers['Content-Security-Policy']
    with urllib.request.urlopen(env['base'] + '/web/app.js') as r:
        assert 'javascript' in r.headers['Content-Type']
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(env['base'] + '/web/../pom.xml')
