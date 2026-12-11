"""api/ee_link.sh: the users ee_link at the bank and the mini market, link.properties sealed; no password shown."""
import os
import shutil
import subprocess

import pytest

F = os.path.join(os.path.dirname(__file__), '..', 'api', 'ee_link.sh')


def text():
    return open(F, encoding='utf-8').read()


def test_bash():
    subprocess.run(['bash', '-n', F], check=True)
    assert os.access(F, os.X_OK)


@pytest.mark.skipif(not shutil.which('shellcheck'), reason='no shellcheck')
def test_shellcheck():
    subprocess.run(['shellcheck', F], check=True)


def test_the_users_and_their_rights():
    t = text()
    # the bank: a MANAGER (its payroll); the mini market: only the role EE_LINK, the screen REP_VAT for reading
    assert "bk_auth.create_user('$LINK', 'Σύνδεση του βιβλίου εσόδων-εξόδων', 'MANAGER', '$PW_BANK')" in t
    assert "mm_rights.set_grant('EE_LINK', 'REP_VAT', null, 'R')" in t
    assert "mm_rights.drop_user_role('$LINK', 'CASHIER')" in t and "mm_rights.add_user_role('$LINK', 'EE_LINK')" in t
    assert t.index("drop_user_role") < t.index("add_user_role")
    # through the wallet: no password of the databases anywhere
    assert 'sqlplus -s -L /@$1' in t and 'BK_DB' in t and 'MM_DB' in t
    # the appointments: the same user of the bank, only VIEW; without them the rest goes on
    assert "rv_auth.set_user('$LINK', 'Σύνδεση του βιβλίου εσόδων-εξόδων', 'VIEW', 'Y')" in t and 'RV_DB' in t
    assert '[ -z "$RV_LINE" ] || printf' in t and 'let_in appointments "$CHECK_RV" "$PW_BANK"' in t


def test_the_passwords_never_shown():
    t = text()
    # sealed before the databases change; the file only for root; never echoed
    assert t.index('[[ $S_BANK == enc:* && $S_MM == enc:* ]]') < t.index('bk_auth.create_user')
    assert 'bank.password=%s' in t and '"$S_BANK"' in t and '"$S_MM"' in t
    assert 'chmod 600 "$TMP"' in t and 'umask 077' in t
    for line in t.splitlines():
        if line.lstrip().startswith('echo'):
            assert '$PW_' not in line and '$S_' not in line, line
    # the errors of sqlplus shown without them
    assert 'grep -v -e "$PW_BANK" -e "$PW_MM"' in t


def test_help():
    out = subprocess.run(['bash', F, '--help'], capture_output=True, text=True, check=True).stdout
    assert 'ee_link.sh' in out and 'lab_update --force ee' in out
