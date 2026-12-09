"""test_db.py -- the book of income and expenses (db/INSTALL.sql demo) in a live database:

    EE_DSN=ee/<password>@localhost:1521/FREEPDB1 python3 -m pytest -q tests

Each test works in its own transaction and rolls it back (a test that closes a month opens it again in
the same transaction): the database stays as it was. Without EE_DSN (or oracledb) the tests are skipped.
The dates of the tests: the year 2099, where the demo has nothing.
"""
import datetime
import os

import pytest

oracledb = pytest.importorskip('oracledb')

DSN = os.environ.get('EE_DSN')
pytestmark = pytest.mark.skipif(not DSN, reason='EE_DSN not set (user/password@host:port/service)')

D = datetime.date(2099, 3, 10)


@pytest.fixture(scope='module')
def conn():
    user, rest = DSN.split('/', 1)
    pw, where = rest.rsplit('@', 1)
    c = oracledb.connect(user=user, password=pw, dsn=where)
    yield c
    c.rollback()
    c.close()


@pytest.fixture
def cur(conn):
    c = conn.cursor()
    yield c
    conn.rollback()


def fn(cur, name, rtype, *args, **kw):
    return cur.callfunc('ee_core.' + name, rtype, list(args), kw)


def cat(cur, kind, name):
    cur.execute('select id from ee_category where kind = :1 and name = :2', [kind, name])
    return cur.fetchone()[0]


def entry(cur, kind_name, net, **kw):
    kind, name = kind_name
    return fn(cur, 'add_entry', int, cat(cur, kind, name), kw.pop('d', D), net, **kw)


def error_of(cur, f, *args, **kw):
    with pytest.raises(oracledb.DatabaseError) as e:
        f(cur, *args, **kw)
    return str(e.value)


SALES = ('I', 'Πωλήσεις εμπορευμάτων')
GOODS = ('E', 'Αγορές εμπορευμάτων')
RENT = ('E', 'Ενοίκια')


def test_all_objects_valid(cur):
    cur.execute("select count(*) from user_objects where status <> 'VALID'")
    assert cur.fetchone()[0] == 0
    cur.execute("select count(*) from user_tables where table_name like 'EE\\_%' escape '\\'")
    assert cur.fetchone()[0] == 12


def test_the_base_rows(cur):
    cur.execute('select code, rate from ee_vat order by rate desc')
    rates = dict(cur.fetchall())
    assert rates['24'] == 24 and rates['13'] == 13 and rates['6'] == 6 and rates['0'] == 0
    cur.execute("select count(*) from ee_category where kind = 'I'")
    assert cur.fetchone()[0] >= 3
    cur.execute("select count(*) from ee_category where kind = 'E'")
    assert cur.fetchone()[0] >= 9


def test_the_demo_is_lab_only(cur):
    cur.execute("select count(*) from ee_partner where name not like '%(lab)'")
    assert cur.fetchone()[0] == 0
    cur.execute('select count(*) from ee_partner where afm is not null or iban is not null')
    assert cur.fetchone()[0] == 0


def test_afm(cur):
    assert fn(cur, 'afm_ok', str, '123456783') == 'Y'      # (the check digit only)
    assert fn(cur, 'afm_ok', str, '123456784') == 'N'
    assert fn(cur, 'afm_ok', str, '12345') == 'N'
    assert fn(cur, 'afm_ok', str, '000000000') == 'N'
    assert 'EE-103' in error_of(cur, fn, 'new_partner', int, 'Κάποιος (lab)', '123456784')


def test_the_vat_from_the_net_and_the_kind_from_the_category(cur):
    i = entry(cur, SALES, 100)                             # the category's VAT: 24%
    cur.execute('select kind, vat_code, net, vat, gross from ee_entry where id = :1', [i])
    assert cur.fetchone() == ('I', '24', 100, 24, 124)
    i = entry(cur, GOODS, 33.33, p_vat_code='13')
    cur.execute('select kind, vat, gross from ee_entry where id = :1', [i])
    assert cur.fetchone() == ('E', 4.33, 37.66)


def test_the_vat_of_the_document_within_two_cents(cur):
    i = entry(cur, SALES, 10.05, p_vat=2.43)               # 24% of 10.05 = 2.41: the issuer rounded per line
    cur.execute('select vat, gross from ee_entry where id = :1', [i])
    assert cur.fetchone() == (2.43, 12.48)
    assert 'EE-112' in error_of(cur, entry, SALES, 100, p_vat=20)


def test_a_credit_note_negative(cur):
    i = entry(cur, SALES, -50, p_doc_type='ΠΙΣ')
    cur.execute('select vat, gross from ee_entry where id = :1', [i])
    assert cur.fetchone() == (-12, -62)
    with pytest.raises(oracledb.DatabaseError):            # net and VAT of different signs: never
        cur.execute("""insert into ee_entry (kind, entry_date, doc_type, category_id, vat_code, net, vat, gross)
                       values ('I', :d, 'ΛΟΙΠ', :c, '24', 10, -2.4, 7.6)""", d=D, c=cat(cur, *SALES))


def test_the_kind_must_be_that_of_the_category(cur):
    with pytest.raises(oracledb.DatabaseError) as e:       # an expense in a category of income
        cur.execute("""insert into ee_entry (kind, entry_date, doc_type, category_id, vat_code, net, vat, gross)
                       values ('E', :d, 'ΛΟΙΠ', :c, '24', 10, 2.4, 12.4)""", d=D, c=cat(cur, *SALES))
    assert 'EE_ENTRY_CATEGORY_FK' in str(e.value)


def test_a_source_once(cur):
    a = entry(cur, RENT, 800, p_source='TEST:rent:1')
    b = entry(cur, RENT, 999, p_source='TEST:rent:1')       # sent again: the one there is, unchanged
    assert a == b
    cur.execute("select count(*), max(net) from ee_entry where source = 'TEST:rent:1'")
    assert cur.fetchone() == (1, 800)


def test_cancelled_not_in_the_reports(cur):
    a = entry(cur, SALES, 100)
    b = entry(cur, SALES, 40)
    cur.execute('select income_net, income_vat, entries from ee_month where year = 2099 and month = 3')
    assert cur.fetchone() == (140, 33.6, 2)
    assert 'EE-116' in error_of(cur, lambda c: c.callproc('ee_core.cancel_entry', [b, ' ']))
    cur.callproc('ee_core.cancel_entry', [b, 'Λάθος ποσό'])
    cur.execute('select income_net, entries from ee_month where year = 2099 and month = 3')
    assert cur.fetchone() == (100, 1)
    cur.execute('select count(*) from ee_book where id = :1', [b])
    assert cur.fetchone()[0] == 0
    assert 'EE-115' in error_of(cur, lambda c: c.callproc(
        'ee_core.set_entry', [b, cat(c, *SALES), D, 10, None, None, None, None, None, None, None]))
    assert a


def test_never_deleted(cur):
    a = entry(cur, SALES, 100)
    with pytest.raises(oracledb.DatabaseError) as e:
        cur.execute('delete from ee_entry where id = :1', [a])
    assert 'EE-111' in str(e.value)


def test_a_closed_month(cur):
    a = entry(cur, SALES, 100)
    cur.callproc('ee_core.close_month', [2099, 3])
    assert 'EE-110' in error_of(cur, entry, SALES, 5)                         # the package
    with pytest.raises(oracledb.DatabaseError) as e:                          # SQL, past the package
        cur.execute('update ee_entry set net = 200, gross = 200 + vat where id = :1', [a])
    assert 'EE-110' in str(e.value)
    assert 'EE-110' in error_of(cur, lambda c: c.callproc('ee_core.cancel_entry', [a, 'x']))
    b = entry(cur, SALES, 7, d=datetime.date(2099, 4, 1))                     # the next month: open
    with pytest.raises(oracledb.DatabaseError):                               # into the closed one: no
        cur.callproc('ee_core.set_entry', [b, cat(cur, *SALES), D, 7, None, None, None, None, None, None, None])
    cur.callproc('ee_core.open_month', [2099, 3])
    cur.callproc('ee_core.cancel_entry', [a, 'Ανοιχτός ξανά'])


def test_the_vat_due_by_month_and_quarter(cur):
    entry(cur, SALES, 1000)                                                   # 240 owed
    entry(cur, GOODS, 500, p_vat_code='13')                                   # 65 to deduct
    entry(cur, RENT, 800)                                                     # no VAT
    entry(cur, SALES, 100, d=datetime.date(2099, 2, 1))                       # 24 owed, February
    cur.execute('select vat_out, vat_in, due from ee_vat_due where year = 2099 and month = 3')
    assert cur.fetchone() == (240, 65, 175)
    cur.execute('select sum(due) from ee_vat_due where year = 2099 and quarter = 1')
    assert cur.fetchone()[0] == 199
    cur.execute("""select vat_code, kind, net, vat from ee_vat_period where year = 2099 and month = 3
                   order by kind, vat_code""")
    assert cur.fetchall() == [('0', 'E', 800, 0), ('13', 'E', 500, 65), ('24', 'I', 1000, 240)]


def test_the_book_numbers_and_the_result(cur):
    ids = [entry(cur, SALES, 10, d=datetime.date(2099, 1, d)) for d in (20, 5, 12)]
    cur.execute('select id from ee_book where year = 2099 order by book_no')
    assert [r[0] for r in cur.fetchall()][:3] == [ids[1], ids[2], ids[0]]     # by date, not by id
    entry(cur, RENT, 25, d=datetime.date(2099, 1, 6))
    cur.execute('select income, expenses, result from ee_result where year = 2099')
    assert cur.fetchone() == (30, 25, 5)
    cur.execute("""select category, net from ee_category_year where year = 2099 order by kind desc""")
    assert cur.fetchall() == [('Πωλήσεις εμπορευμάτων', 30), ('Ενοίκια', 25)]


def test_categories(cur):
    i = fn(cur, 'new_category', int, 'E', 'Δοκιμαστική κατηγορία', '24', '999')
    assert 'EE-108' in error_of(cur, fn, 'new_category', int, 'E', 'Δοκιμαστική κατηγορία')
    assert 'EE-106' in error_of(cur, fn, 'new_category', int, 'X', 'Άλλη')
    assert 'EE-101' in error_of(cur, fn, 'new_category', int, 'E', 'Άλλη', '99')
    cur.callproc('ee_core.set_category', [i, 'Δοκιμαστική κατηγορία', '24', '999', 'N'])
    assert 'EE-118' in error_of(cur, fn, 'add_entry', int, i, D, 10)          # inactive: no new entry
