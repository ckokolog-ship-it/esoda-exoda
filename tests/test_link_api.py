"""test_link_api.py -- the links of ee-api (Link.java) with a little bank and a little mini market of their own
(fake_bank.py): the Z an income for each rate, a paid run of the payroll two expenses, the moves of an account
waiting to be matched (a fee an entry by itself), the payment of a visit an income (cancelled there: here too),
each once; the page of the links for an ADMIN only.

    EE_DSN=ee/<password>@localhost:1521/FREEPDB1 python3 -m pytest -q tests

Its things in 2097, with numbers of this run (an entry is never deleted: cancelled at the end, and its source
stays); the settings of the links put back as they were. Without EE_DSN, java or the jar: skipped.
"""
import datetime
import os
import subprocess
import time
import urllib.request

import pytest

import test_api
from fake_bank import FakeBank
from test_api import PW, ROLE, call, db, free_port, login

pytestmark = test_api.pytestmark
Y = 2097
N = int(time.time()) % 900000 + 100000          # the numbers of this run (Z, runs, moves at the bank)
IBAN = 'GR96081001000000%011d' % N


@pytest.fixture(scope='module')
def env():
    c = db()
    cur = c.cursor()
    for u, r in ROLE.items():
        cur.callproc('ee_auth.set_user', [u, 'Δοκιμή ' + u, r, 'Y'])
    cur.execute("select name, value from ee_setting where name like 'LINK\\_%' escape '\\' or name = 'PY_EMPLOYER'")
    before = dict(cur.fetchall())
    c.commit()
    bank = FakeBank(dict(PW, ee_link='pw-bank'), locked={'tst_lock'})
    mm = FakeBank({'ee_link': 'pw-mm'})
    rv = FakeBank({'ee_link': 'pw-bank'})              # (the appointments let in the users of the bank)
    user, rest = test_api.DSN.split('/', 1)
    pw, where = rest.rsplit('@', 1)
    port = free_port()
    e = dict(os.environ, EE_API_PORT=str(port), EE_API_BIND='127.0.0.1', EE_DB_URL='jdbc:oracle:thin:@//' + where,
             EE_DB_USER=user, EE_DB_PASSWORD=pw, EE_BANK_URL=bank.url, EE_LINK_FILE='/nonexistent',
             EE_LINK_BANK_USER='ee_link', EE_LINK_BANK_PASSWORD='pw-bank',
             EE_LINK_MM_URL=mm.url, EE_LINK_MM_USER='ee_link', EE_LINK_MM_PASSWORD='pw-mm', EE_LINK_RV_URL=rv.url,
             EE_LINK_MINUTES='0')
    proc = subprocess.Popen(['java', '-jar', test_api.JAR], env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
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
    yield {'base': base, 'bank': bank, 'mm': mm, 'rv': rv, 'db': c}
    proc.terminate()
    out = proc.communicate(timeout=10)[0].decode(errors='replace')
    bank.close()
    mm.close()
    rv.close()
    assert 'pw-bank' not in out and 'pw-mm' not in out                   # never a password in its log
    cur.execute("update ee_period set closed = 'N' where year = :y", y=Y)
    cur.execute("delete from ee_bank_move where account_id in (select id from ee_bank_account where iban = :i)", i=IBAN)
    for (i,) in cur.execute("select id from ee_entry where extract(year from entry_date) = :y and status = 'A'", y=Y).fetchall():
        cur.callproc('ee_core.cancel_entry', [i, 'τέλος της δοκιμής'])
    cur.execute('delete from ee_bank_account where iban = :i', i=IBAN)
    cur.execute("delete from ee_setting where name like 'LINK\\_%' escape '\\' or name = 'PY_EMPLOYER'")
    for k, v in before.items():
        cur.execute('insert into ee_setting (name, value) values (:1, :2)', [k, v])
    cur.execute("delete from ee_session where username like 'tst\\_%' escape '\\'")
    cur.execute("delete from ee_user where username like 'tst\\_%' escape '\\'")
    c.commit()
    c.close()


def day(s):
    return datetime.datetime.strptime(s, '%Y-%m-%d')


def entries(env, like):
    cur = env['db'].cursor()
    cur.execute('select source, kind, net, vat, doc_type, entry_date, paid_by from ee_entry where source like :s '
                "and status = 'A' order by source", s=like)
    return cur.fetchall()


def test_the_links(env):
    adm, ed, vw = login(env, 'tst_adm'), login(env, 'tst_ed'), login(env, 'tst_vw')
    assert call(env, 'link', token=ed)[0] == 403 and call(env, 'link/run', {}, ed)[0] == 403
    s, st = call(env, 'link', token=adm)
    assert s == 200 and st['where']['mm'].endswith('(ee_link)') and st['where']['minutes'] == 0
    s, r = call(env, 'link/settings', {'LINK_FROM': '%d-01-01' % Y, 'PY_EMPLOYER': 7}, adm)
    assert s == 200 and r['settings']['PY_EMPLOYER'] == '7' and r['link_from'] == '%d-01-01' % Y
    assert call(env, 'link/settings', {'LINK_FROM': 'χθες'}, adm)[1]['error'] == 'EE-133'
    s, r = call(env, 'link/accounts', {'iban': IBAN, 'name': 'Όψεως (lab)'}, adm)
    assert s == 200 and [a for a in r['accounts'] if a['iban'] == IBAN][0]['bank_id'] is None

    # what the others have: a Z (two rates), a paid run and one not yet, three moves of the account
    env['mm'].zs = [{'source': 'MM:Z:1-%d' % N, 'day': '%d-03-05T21:10' % Y, 'z_no': N, 'register_name': 'Ταμείο 1',
                     'cash': 130, 'card': 50.5, 'vat_rows': [{'vat_rate': 24, 'net': 100, 'vat': 24.02},
                                                              {'vat_rate': 13, 'net': 50, 'vat': 6.5}]}]
    env['bank'].runs = [{'id': N, 'employer_id': 7, 'employer': 'Μίνι μάρκετ (lab)', 'year': Y, 'month': 3, 'status': 'P',
                         'employees': [[{'item_code': 200, 'amount': 1500}, {'item_code': 320, 'amount': 330.6},
                                        {'item_code': 900, 'amount': 1100}],
                                       [{'item_code': 200, 'amount': 900}, {'item_code': 320, 'amount': 198.36}]]},
                        {'id': N + 1, 'employer_id': 7, 'year': Y, 'month': 4, 'status': 'C', 'employees': []}]
    env['bank'].accounts = [{'id': 501, 'iban': IBAN}]
    env['rv'].payments = [{'id': N, 'appt_id': 1, 'amount': 40.5, 'method': 'CARD', 'paid_at': '%d-03-09T10:20' % Y,
                           'paid_on': '%d-03-09' % Y, 'status': 'P', 'cancelled_at': None, 'cancel_reason': None,
                           'service_name': 'Επίσκεψη', 'resource_name': 'Ιατρός (lab)'}]
    env['bank'].statements = {501: [
        {'entry_id': N, 'kind': 'FEE', 'op': 'FEE', 'book_date': '%d-03-06' % Y, 'descr': 'Προμήθεια', 'debit': 2.5, 'credit': 0},
        {'entry_id': N + 1, 'kind': 'OUT', 'op': 'OUT', 'book_date': '%d-03-07' % Y, 'descr': 'Ενοίκιο', 'debit': 620, 'credit': 0},
        {'entry_id': N + 2, 'kind': 'DEP', 'op': 'DEP', 'book_date': '%d-03-07' % Y, 'descr': 'Κατάθεση', 'debit': 0, 'credit': 180.5}]}
    s, r = call(env, 'link/run', {}, adm)
    assert s == 200, r
    ran = {x['code']: x for x in r['ran']}
    assert (ran['MM']['added'], ran['PY']['added'], ran['BK']['added'], ran['RV']['added']) == (2, 1, 3, 1), ran
    assert all(x['failed'] == 0 and x['error'] is None for x in ran.values())
    assert [a for a in r['accounts'] if a['iban'] == IBAN][0]['bank_id'] == 501
    assert entries(env, 'MM:Z:1-%d:%%' % N) == [
        ('MM:Z:1-%d:13' % N, 'I', 50, 6.5, 'Ζ', day('%d-03-05' % Y), 'CASH'),
        ('MM:Z:1-%d:24' % N, 'I', 100, 24.02, 'Ζ', day('%d-03-05' % Y), 'CASH')]
    assert [(x[0], x[2], x[5].day) for x in entries(env, 'PY:%d:%%' % N)] == [
        ('PY:%d:EFKA' % N, 528.96, 31), ('PY:%d:GROSS' % N, 2400, 31)]
    assert entries(env, 'PY:%d:%%' % (N + 1)) == []                     # not paid: not yet
    assert entries(env, 'RV:PAY:%d' % N) == [('RV:PAY:%d' % N, 'I', 40.5, 0, 'ΑΠΥ', day('%d-03-09' % Y), 'CARD')]
    assert 't-ee_link' in env['rv'].logouts
    # again: nothing new; its token expired at the bank: logged in again
    env['bank'].expire()
    s, r = call(env, 'link/run', {}, adm)
    assert [(x['code'], x['added'], x['failed']) for x in r['ran']] == [('MM', 0, 0), ('PY', 0, 0), ('BK', 0, 0), ('RV', 0, 0)]
    assert env['bank'].logins.count('ee_link') >= 3 and 't-ee_link' in env['bank'].logouts

    # the moves: the fee an entry by itself; the rent an expense from the page; the deposit not for the book
    s, moves = call(env, 'bank/moves?status=ALL&from=%d-01-01&to=%d-12-31' % (Y, Y), token=vw)
    mine = {m['bank_entry_id']: m for m in moves if m['iban'] == IBAN}
    assert [mine[N + k]['status'] for k in range(3)] == ['A', 'N', 'N'] and mine[N]['entry_gross'] == 2.5
    rent, dep = mine[N + 1]['id'], mine[N + 2]['id']
    _, lists = call(env, 'lists', token=ed)
    cat = next(c['id'] for c in lists['categories'] if c['name'] == 'Ενοίκια')
    assert call(env, 'bank/moves/%d/entry' % rent, {'category_id': cat, 'vat_code': '24'}, vw)[0] == 403
    s, m = call(env, 'bank/moves/%d/entry' % rent, {'category_id': cat, 'vat_code': '24', 'doc_no': 'ΤΠΥ-3'}, ed)
    assert s == 200 and m['status'] == 'E' and m['own_entry'] == 'Y'
    s, e = call(env, 'entries/%d' % m['entry_id'], token=ed)
    assert (e['net'], e['vat'], e['gross'], e['kind'], e['created_by']) == (500, 120, 620, 'E', 'tst_ed')
    s, r = call(env, 'bank/moves/%d/ignore' % dep, {'note': ''}, ed)
    assert s == 400 and r['error'] == 'EE-139'
    s, m = call(env, 'bank/moves/%d/ignore' % dep, {'note': 'Τα μετρητά του Ζ %d' % N}, ed)
    assert s == 200 and m['status'] == 'X'
    s, r = call(env, 'bank/moves/%d/reopen' % rent, {}, ed)
    assert s == 400 and r['error'] == 'EE-132'                           # its entry first cancelled
    s, moves = call(env, 'bank/moves?from=%d-01-01&to=%d-12-31' % (Y, Y), token=vw)
    assert [m for m in moves if m['iban'] == IBAN] == []                 # nothing of it waits


def test_a_payment_cancelled_at_the_appointments(env):
    # cancelled there: its entry cancelled here (once); one cancelled before it came: nothing
    adm = login(env, 'tst_adm')
    rv = env['rv']
    rv.payments = [dict(rv.payments[0], status='C', cancelled_at='%d-03-10T09:00' % Y, cancel_reason='λάθος ποσό'),
                   {'id': N + 1, 'appt_id': 2, 'amount': 30, 'method': 'CASH', 'paid_on': '%d-03-10' % Y, 'status': 'C',
                    'cancelled_at': '%d-03-10T09:05' % Y, 'cancel_reason': 'δοκιμή', 'service_name': 'x', 'resource_name': 'y'},
                   {'id': N + 2, 'appt_id': 1, 'amount': 35, 'method': 'CASH', 'paid_on': '%d-03-10' % Y, 'status': 'P',
                    'cancelled_at': None, 'cancel_reason': None, 'service_name': 'Επίσκεψη', 'resource_name': 'Ιατρός (lab)'}]
    s, r = call(env, 'link/run', {'code': 'RV'}, adm)
    assert s == 200 and (r['ran'][0]['added'], r['ran'][0]['failed']) == (2, 0), r['ran']
    assert entries(env, 'RV:PAY:%d' % N) == [] and entries(env, 'RV:PAY:%d' % (N + 1)) == []
    assert [x[2] for x in entries(env, 'RV:PAY:%d' % (N + 2))] == [35]
    cur = env['db'].cursor()
    cur.execute("select status, cancel_reason from ee_entry where source = :s", s='RV:PAY:%d' % N)
    assert cur.fetchone() == ('X', 'Ακυρώθηκε στα ραντεβού: λάθος ποσό')
    s, r = call(env, 'link/run', {'code': 'RV'}, adm)
    assert (r['ran'][0]['added'], r['ran'][0]['failed']) == (0, 0)


def test_a_closed_month_an_error_of_the_run(env):
    adm = login(env, 'tst_adm')
    assert call(env, 'periods/%d/4/close' % Y, {}, adm)[0] == 200
    env['mm'].zs = [{'source': 'MM:Z:2-%d' % N, 'day': '%d-04-02' % Y, 'z_no': N, 'register_name': 'Ταμείο 2',
                     'cash': 12.4, 'card': 0, 'vat_rows': [{'vat_rate': 24, 'net': 10, 'vat': 2.4}]}]
    s, r = call(env, 'link/run', {'code': 'MM'}, adm)
    mm = r['ran'][0]
    assert s == 200 and (mm['added'], mm['failed']) == (0, 1) and mm['error'].startswith('EE-110')
    run = [x for x in r['runs'] if x['code'] == 'MM'][0]
    assert run['last_failed'] == 1 and run['last_error'].startswith('EE-110') and run['running_since'] is None
    assert call(env, 'link/run', {'code': 'XX'}, adm)[1]['error'] == 'bad_code'


def test_the_pages_of_the_links(env):
    import shutil
    if not shutil.which('node') or subprocess.run(['node', '-e', "require('playwright')"], capture_output=True).returncode:
        pytest.skip('no node or Playwright')
    env['bank'].statements[501] += [
        {'entry_id': N + 10, 'kind': 'OUT', 'op': 'OUT', 'book_date': '%d-06-12' % Y, 'descr': 'Λογαριασμός ρεύματος',
         'debit': 106, 'credit': 0},
        {'entry_id': N + 11, 'kind': 'TRF', 'op': 'TRI', 'book_date': '%d-06-13' % Y, 'descr': 'Μεταφορά', 'debit': 0, 'credit': 300}]
    e = dict(os.environ, BASE=env['base'], PW_ADM=PW['tst_adm'], SHOTS=os.environ.get('EE_WEB_SHOTS', ''))
    r = subprocess.run(['node', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'links_check.js')], env=e,
                       capture_output=True, text=True, timeout=180)
    print(r.stdout, r.stderr)
    assert r.returncode == 0, r.stdout + r.stderr
    cur = env['db'].cursor()
    cur.execute("select e.net, e.vat, e.vat_code, e.created_by from ee_bank_move m join ee_bank_account a on a.id = m.account_id "
                "join ee_entry e on e.id = m.entry_id where a.iban = :i and m.bank_entry_id = :b", i=IBAN, b=N + 10)
    assert cur.fetchone() == (100, 6, '6', 'tst_adm')
