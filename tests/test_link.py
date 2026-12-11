"""test_link.py -- the package EE_LINK (db/EE_LINK.sql): what ee-api brings from the mini market, the payroll and
the bank, in the database alone; as test_db.py, each test rolled back; the year 2099.
"""
import datetime

import pytest

from test_db import DSN, conn, cur, cat, error_of  # noqa: F401  (the fixtures)

oracledb = pytest.importorskip('oracledb')
pytestmark = pytest.mark.skipif(not DSN, reason='EE_DSN not set')

D = datetime.date(2099, 4, 7)


def lk(cur, name, rtype, *args, **kw):
    return cur.callfunc('ee_link.' + name, rtype, list(args), kw)


def lp(cur, name, *args, **kw):
    cur.callproc('ee_link.' + name, list(args), kw)


def row(cur, sql, *binds):
    cur.execute(sql, list(binds))
    return cur.fetchone()


def test_the_categories_of_the_links_set(cur):
    for name, kind, cname in (('LINK_CAT_Z', 'I', 'Πωλήσεις εμπορευμάτων'), ('LINK_CAT_PY_GROSS', 'E', 'Αμοιβές προσωπικού'),
                              ('LINK_CAT_PY_EFKA', 'E', 'Εισφορές εργοδότη'),
                              ('LINK_CAT_BANK_FEE', 'E', 'Προμήθειες και έξοδα τράπεζας'),
                              ('LINK_CAT_RV', 'I', 'Παροχή υπηρεσιών')):
        assert row(cur, 'select value from ee_setting where name = :1', name)[0] == str(cat(cur, kind, cname))
    assert row(cur, 'select count(*) from ee_link_run')[0] == 4


def test_a_visit_paid_an_income_without_vat_once(cur):
    a = lk(cur, 'add_visit', int, 990101, D, 40.5, 'CARD', 'Επίσκεψη: Έλεγχος - Ιατρός (lab)')
    assert lk(cur, 'add_visit', int, 990101, D, 40.5, 'CARD', 'Επίσκεψη') == a                 # again: the same
    assert row(cur, 'select kind, net, vat, gross, vat_code, doc_type, doc_no, paid_by, source, descr from ee_entry where id = :1', a) == (
        'I', 40.5, 0, 40.5, '0', 'ΑΠΥ', '990101', 'CARD', 'RV:PAY:990101', 'Επίσκεψη: Έλεγχος - Ιατρός (lab)')
    b = lk(cur, 'add_visit', int, 990102, D, 30, 'cash', None)
    assert row(cur, 'select paid_by, descr from ee_entry where id = :1', b) == ('CASH', 'Επίσκεψη')
    assert 'EE-131' in error_of(cur, lk, 'add_visit', int, 990103, D, 0, 'CASH', 'x')
    # cancelled at the appointments: its entry cancelled, once; one that never came: nothing
    assert lk(cur, 'cancel_visit', int, 990101, 'λάθος ποσό') == 1
    assert row(cur, 'select status, cancel_reason from ee_entry where id = :1', a) == ('X', 'Ακυρώθηκε στα ραντεβού: λάθος ποσό')
    assert lk(cur, 'cancel_visit', int, 990101, 'ξανά') == 0
    assert lk(cur, 'cancel_visit', int, 990199, None) == 0
    lp(cur, 'set_setting', 'LINK_CAT_RV', str(cat(cur, 'I', 'Λοιπά έσοδα')))
    assert 'EE-133' in error_of(cur, lp, 'set_setting', 'LINK_CAT_RV', str(cat(cur, 'E', 'Ενοίκια')))


def test_a_z_an_income_for_each_rate_once(cur):
    a = lk(cur, 'add_z', int, 'MM:Z:1-501', D, 501, 'Ταμείο 1', 24, 100, 24.03, 80, 44.03)
    b = lk(cur, 'add_z', int, 'MM:Z:1-501', D, 501, 'Ταμείο 1', 13, 50, 6.5, 80, 44.03)
    assert a != b
    assert lk(cur, 'add_z', int, 'MM:Z:1-501', D, 501, 'Ταμείο 1', 24, 100, 24.03, 80, 44.03) == a   # again: the same
    cur.execute("insert into ee_vat (code, rate, descr) values ('T10', 10, 'Δοκιμή 10%')")
    ten = lk(cur, 'add_z', int, 'MM:Z:1-501', D, 501, 'Ταμείο 1', 10, 10, 1, 80, 44.03)
    six = lk(cur, 'add_z', int, 'MM:Z:1-501', D, 501, 'Ταμείο 1', 6.5, 10, 0.65, 80, 44.03) if row(cur, "select count(*) from ee_vat where rate = 6.5")[0] else None
    assert row(cur, 'select source from ee_entry where id = :1', ten)[0] == 'MM:Z:1-501:10' and six is None
    k, doc, no, vat, code, paid, src = row(cur, 'select kind, doc_type, doc_no, vat, vat_code, paid_by, source from ee_entry where id = :1', a)
    assert (k, doc, no, vat, code, paid, src) == ('I', 'Ζ', '501', 24.03, '24', 'CASH', 'MM:Z:1-501:24')
    # the VAT of a Z: its receipts each rounded -- up to 0.5% of the net off the rate, not more
    assert 'EE-112' in error_of(cur, lk, 'add_z', int, 'MM:Z:1-502', D, 502, 'Ταμείο 1', 24, 100, 25, 0, 0)
    assert 'EE-130' in error_of(cur, lk, 'add_z', int, 'MM:Z:1-503', D, 503, 'Ταμείο 1', 21, 100, 21, 0, 0)
    assert 'EE-131' in error_of(cur, lk, 'add_z', int, 'ZZ', D, 1, 'x', 24, 1, 0.24, 0, 0)


def test_a_payroll_run_two_expenses_at_the_end_of_its_month(cur):
    lp(cur, 'add_payroll', 9901, 2099, 2, 3000, 660)
    lp(cur, 'add_payroll', 9901, 2099, 2, 3000, 660)                       # again: nothing new
    cur.execute("select source, entry_date, net, vat, doc_type, kind from ee_entry where source like 'PY:9901:%' order by source")
    rows = cur.fetchall()
    assert [(r[0], r[1].date(), r[2], r[3], r[4], r[5]) for r in rows] == [
        ('PY:9901:EFKA', datetime.date(2099, 2, 28), 660, 0, 'ΕΦΚΑ', 'E'),
        ('PY:9901:GROSS', datetime.date(2099, 2, 28), 3000, 0, 'ΜΙΣΘ', 'E')]


def test_a_closed_month_not_written(cur):
    cur.callproc('ee_core.close_month', [2099, 5])
    assert 'EE-110' in error_of(cur, lk, 'add_z', int, 'MM:Z:2-9', datetime.date(2099, 5, 3), 9, 'Ταμείο 2', 24, 10, 2.4, 0, 0)


def test_the_moves_of_the_bank(cur):
    acc = lk(cur, 'set_account', int, None, 'gr16 0110 1250 0000 0001 2300 695', 'Όψεως (lab)')
    assert row(cur, 'select iban from ee_bank_account where id = :1', acc)[0] == 'GR1601101250000000012300695'
    assert 'EE-135' in error_of(cur, lk, 'set_account', int, None, 'GR16 0110 1250 0000 0001 2300 695', 'x')
    assert 'EE-135' in error_of(cur, lk, 'set_account', int, None, 'not an iban', 'x')
    # a fee: an expense by itself; again: the same move
    fee = lk(cur, 'add_move', int, acc, 70001, D, D, 'Προμήθεια εμβάσματος', -2.5, 'FEE', 'FEE')
    assert lk(cur, 'add_move', int, acc, 70001, D, D, 'Προμήθεια εμβάσματος', -2.5, 'FEE', 'FEE') == fee
    st, eid = row(cur, 'select status, entry_id from ee_bank_move where id = :1', fee)
    assert st == 'A' and row(cur, 'select kind, gross, doc_type from ee_entry where id = :1', eid) == ('E', 2.5, 'ΤΡΑΠ')
    # rent paid: an expense made from it, its VAT out of the amount (24%)
    rent = lk(cur, 'add_move', int, acc, 70002, D, D, 'Ενοίκιο Απριλίου', -620, 'OUT', 'OUT')
    assert row(cur, 'select status from ee_bank_move where id = :1', rent)[0] == 'N'
    e = lk(cur, 'move_to_entry', int, rent, cat(cur, 'E', 'Ενοίκια'), '24')
    assert row(cur, 'select net, vat, gross, kind, source from ee_entry where id = :1', e) == (500, 120, 620, 'E', 'BK:%d:1' % rent)
    assert 'EE-132' in error_of(cur, lp, 'move_reopen', rent)               # its entry first cancelled
    cur.callproc('ee_core.cancel_entry', [e, 'λάθος κατηγορία'])
    lp(cur, 'move_reopen', rent)
    e2 = lk(cur, 'move_to_entry', int, rent, cat(cur, 'E', 'Λοιπά έξοδα') if row(cur, "select count(*) from ee_category where name = 'Λοιπά έξοδα'")[0] else cat(cur, 'E', 'Ενοίκια'))
    assert e2 != e and row(cur, 'select source from ee_entry where id = :1', e2)[0] == 'BK:%d:2' % rent
    # money in from a customer: linked to the income there is; the cash of a Z deposited: not for the book
    inc = cur.callfunc('ee_core.add_entry', int, [cat(cur, 'I', 'Πωλήσεις εμπορευμάτων'), D, 100])
    pay = lk(cur, 'add_move', int, acc, 70003, D, D, 'Έμβασμα πελάτη', 124, 'INC', 'INC')
    lp(cur, 'move_link', pay, inc)
    assert row(cur, 'select status, entry_id, own_entry from ee_bank_move where id = :1', pay) == ('E', inc, 'N')
    dep = lk(cur, 'add_move', int, acc, 70004, D, D, 'Κατάθεση μετρητών', 500, 'DEP', 'DEP')
    assert 'EE-139' in error_of(cur, lp, 'move_ignore', dep, ' ')
    lp(cur, 'move_ignore', dep, 'Τα μετρητά του Ζ 501')
    assert 'EE-138' in error_of(cur, lp, 'move_ignore', dep, 'πάλι')
    lp(cur, 'move_reopen', dep)
    assert row(cur, 'select status, note from ee_bank_move where id = :1', dep) == ('N', None)


def test_settings_checked(cur):
    lp(cur, 'set_setting', 'LINK_FROM', '2099-01-01')
    assert lk(cur, 'link_from', datetime.datetime).date() == datetime.date(2099, 1, 1)
    assert 'EE-133' in error_of(cur, lp, 'set_setting', 'LINK_FROM', '01/01/2099')
    assert 'EE-133' in error_of(cur, lp, 'set_setting', 'LINK_CAT_Z', str(cat(cur, 'E', 'Ενοίκια')))
    assert 'EE-133' in error_of(cur, lp, 'set_setting', 'PASSWORD', 'x')


def test_a_run_taken_by_one(cur, conn):
    assert lk(cur, 'take', str, 'MM') == 'Y'
    assert lk(cur, 'take', str, 'MM') == 'N'                                # another ee-api: not now
    lp(cur, 'done', 'MM', 3, 1, 'EE-110: ο μήνας είναι κλειστός')
    assert row(cur, "select running_since, last_added, last_failed, last_ok from ee_link_run where code = 'MM'")[:3] == (None, 3, 1)
    assert lk(cur, 'take', str, 'MM') == 'Y'
    lp(cur, 'done', 'MM', 0, 0, None)
    assert row(cur, "select last_error, last_ok from ee_link_run where code = 'MM'")[1] is not None
