#!/bin/bash
# ee_link.sh -- the links of the book of income and expenses (the Z of the mini market, the payroll and the moves of
# the bank): on forms1, as root (sudo), once (and again whenever wanted: new passwords each time). It makes
#   - in the database of the bank (the alias BK_DB of the wallet: no password) its user ee_link, a MANAGER (the payroll
#     of the bank is read only by a MANAGER);
#   - in the database of the mini market (MM_DB) its user ee_link with only the role EE_LINK: the screen REP_VAT,
#     reading (the closed Z with their VAT);
#   - in the database of the appointments (RV_DB), if there: the user of the bank ee_link let in as VIEW (the diary
#     and the payments, no phone, no AMKA, no files): its payments of the visits, with the password of the bank;
# each with a random password that no one sees or types; writes /etc/ee-api/link.properties (where ee-api finds them,
# the passwords sealed) and its key /etc/ee-api/link.key, only root reads them; asks the bank and the mini market
# whether they let ee_link in. Then to k3s and the DR site: lab_update --force ee (it takes link.properties when new).
# Without the appointments (no RV_DB, or not installed): the rest done, said so; again later for them.
#
#   sudo ./api/ee_link.sh
#   sudo ./api/ee_link.sh --bank-alias BK_DB --mm-alias MM_DB --rv-alias RV_DB --user ee_link
#   sudo ./api/ee_link.sh --check-bank http://192.168.178.211 --check-mm http://192.168.178.211:8300 --check-rv http://192.168.178.211:8700
#
# The addresses in link.properties are those inside k3s (bk-api and mm-api of the same cluster: on the DR site its
# own); --bank-url, --mm-url, --rv-url to change them. The passwords: in link.properties only sealed ("enc:...", AES-256-GCM, the
# key apart) and, as hashes, in the two databases; never on a command line, never printed. link.properties and
# link.key never in git. docs/ODIGIES.md §2β.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/.." && pwd)
BANK_ALIAS=BK_DB
MM_ALIAS=MM_DB
RV_ALIAS=RV_DB
LINK=ee_link
BANK_URL=http://bk-api.bank.svc.cluster.local
MM_URL=http://mm-api.mm.svc.cluster.local:8300
RV_URL=http://rv-api.rv.svc.cluster.local:8700
CHECK_BANK=http://192.168.178.211
CHECK_MM=http://192.168.178.211:8300
CHECK_RV=http://192.168.178.211:8700
OWNER=${EE_OWNER:-oracle}
FILE=${EE_LINK_FILE:-/etc/ee-api/link.properties}
KEY=${EE_LINK_KEY:-/etc/ee-api/link.key}
while [ $# -gt 0 ]; do
  case $1 in
    --bank-alias) BANK_ALIAS=${2:?--bank-alias <of the wallet>}; shift ;;
    --mm-alias) MM_ALIAS=${2:?--mm-alias <of the wallet>}; shift ;;
    --rv-alias) RV_ALIAS=${2:?--rv-alias <of the wallet>}; shift ;;
    --user) LINK=${2:?--user <name>}; shift ;;
    --bank-url) BANK_URL=${2:?--bank-url <bk-api for ee-api>}; shift ;;
    --mm-url) MM_URL=${2:?--mm-url <mm-api for ee-api>}; shift ;;
    --rv-url) RV_URL=${2:?--rv-url <rv-api for ee-api>}; shift ;;
    --check-bank) CHECK_BANK=${2:?--check-bank <bk-api from here>}; shift ;;
    --check-mm) CHECK_MM=${2:?--check-mm <mm-api from here>}; shift ;;
    --check-rv) CHECK_RV=${2:?--check-rv <rv-api from here>}; shift ;;
    -h|--help) sed -n '2,24p' "$0"; exit 0 ;;
    *) echo "== unknown: $1 (--help)"; exit 2 ;;
  esac
  shift
done
die() { echo "== $*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || [ -n "${EE_LINK_SQLPLUS:-}" ] || die "as root: sudo $0 $*"
[[ $LINK =~ ^[a-z][a-z0-9._-]{2,29}$ ]] || die "--user: 3 to 30 small letters, digits, . _ -, from a letter"
[[ $BANK_ALIAS =~ ^[A-Za-z0-9_.]+$ && $MM_ALIAS =~ ^[A-Za-z0-9_.]+$ && $RV_ALIAS =~ ^[A-Za-z0-9_.]+$ ]] || die "an alias: letters, digits, _ ."
BANK_URL=${BANK_URL%/}; MM_URL=${MM_URL%/}; RV_URL=${RV_URL%/}
CHECK_BANK=${CHECK_BANK%/}; CHECK_MM=${CHECK_MM%/}; CHECK_RV=${CHECK_RV%/}

# sqlplus to an alias of the wallet of the domain, as oracle (no password); the tests: EE_LINK_SQLPLUS <alias>
sql_at() {
  if [ -n "${EE_LINK_SQLPLUS:-}" ]; then "$EE_LINK_SQLPLUS" "$1"
  else sudo -iu "$OWNER" bash -c "NLS_LANG=AMERICAN_AMERICA.AL32UTF8 sqlplus -s -L /@$1"; fi
}
# the errors of sqlplus, without the password
said() { grep -E 'ORA-|BK-|MM-|SP2-|PLS-' | grep -v -e "$PW_BANK" -e "$PW_MM" | head -5 | sed 's/^/   /'; }

# the passwords: letters and digits (no quote to escape), 26 of them, one for each
pw() { local p; p=$(head -c 32 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 24)k7; [ ${#p} -eq 26 ] && echo "$p"; }
PW_BANK=$(pw) || die "no random password"
PW_MM=$(pw) || die "no random password"

# sealed (ee.api.Seal) before the databases: if this fails, nothing changed there. The key: made once
JAR=${EE_JAR:-$ROOT/api/target/ee-api.jar}
if [ ! -r "$JAR" ]; then
  echo "== the jar (as $OWNER; the first time Maven downloads: some minutes)"
  runuser -u "$OWNER" -- bash -c "cd '$ROOT/api' && ./mvnw -q -B -DskipTests package" || die "no $JAR"
fi
JAVA=${EE_JAVA:-$(command -v java)}
[ -x "${JAVA:-}" ] || JAVA=$(sed -n 's/^exec "\([^"]*\/bin\/java\)".*/\1/p' /u01/app/oracle/scripts/mm-api.sh 2>/dev/null)
[ -x "${JAVA:-}" ] || die "no java (dnf install java-17-openjdk-headless)"
if [ ! -s "$KEY" ]; then
  echo "== the key of the passwords: $KEY (new)"
  ( umask 077; mkdir -p "$(dirname "$KEY")" && head -c 32 /dev/urandom | base64 > "$KEY" ) || die "the key not written"
  restorecon -R "$(dirname "$KEY")" 2>/dev/null || true
fi
seal() { printf '%s' "$1" | EE_LINK_KEY="$KEY" "$JAVA" -cp "$JAR" ee.api.Seal 2>/dev/null; }
S_BANK=$(seal "$PW_BANK"); S_MM=$(seal "$PW_MM")
[[ $S_BANK == enc:* && $S_MM == enc:* ]] || die "the passwords not sealed (the jar: $JAR)"

echo "== the bank (/@$BANK_ALIAS): its user $LINK, MANAGER, a new password"
out=$(sql_at "$BANK_ALIAS" 2>&1 <<EOF
whenever sqlerror exit failure
set feedback off heading off pagesize 0 verify off
declare
  v number;
begin
  begin
    select id into v from bk_user where username = '$LINK';
    bk_auth.set_password(v, '$PW_BANK');
    bk_auth.set_role(v, 'MANAGER');
    bk_auth.set_active(v, 'Y');
  exception
    when no_data_found then
      v := bk_auth.create_user('$LINK', 'Σύνδεση του βιβλίου εσόδων-εξόδων', 'MANAGER', '$PW_BANK');
  end;
  commit;
end;
/
exit
EOF
) || { echo "$out" | said; die "the bank: not done (the alias $BANK_ALIAS in the wallet of the domain?)"; }

echo "== the mini market (/@$MM_ALIAS): its user $LINK, only the role EE_LINK (REP_VAT: reading), a new password"
out=$(sql_at "$MM_ALIAS" 2>&1 <<EOF
whenever sqlerror exit failure
set feedback off heading off pagesize 0 verify off
declare
  n number;
  v number;
begin
  select count(*) into n from mm_role where code = 'EE_LINK';
  if n = 0 then
    v := mm_rights.create_role('EE_LINK', 'Σύνδεση έσοδα-έξοδα: τα Ζ');
  end if;
  mm_rights.set_grant('EE_LINK', 'REP_VAT', null, 'R');
  select count(*) into n from mm_user where username = '$LINK';
  if n = 0 then
    v := mm_auth.create_user('$LINK', 'Σύνδεση του βιβλίου εσόδων-εξόδων', 'CASHIER', '$PW_MM');
  else
    mm_auth.set_auth('$LINK', 'MM', '$PW_MM');
    mm_auth.set_role('$LINK', 'CASHIER');
    mm_auth.set_active('$LINK', 'Y');
    mm_auth.unlock('$LINK');
  end if;
  -- only what it reads: not the screens of a cashier
  mm_rights.drop_user_role('$LINK', 'CASHIER');
  mm_rights.add_user_role('$LINK', 'EE_LINK');
  commit;
end;
/
exit
EOF
) || { echo "$out" | said; die "the mini market: not done (the alias $MM_ALIAS in the wallet of the domain?)"; }

echo "== the appointments (/@$RV_ALIAS): the user of the bank $LINK let in, VIEW (the payments of the visits)"
RV_LINE=
if out=$(sql_at "$RV_ALIAS" 2>&1 <<EOF
whenever sqlerror exit failure
set feedback off heading off pagesize 0 verify off
begin
  rv_auth.set_user('$LINK', 'Σύνδεση του βιβλίου εσόδων-εξόδων', 'VIEW', 'Y');
  commit;
end;
/
exit
EOF
); then
  RV_LINE="rv.url=$RV_URL"
else
  echo "$out" | said
  echo "   [!] the appointments: not done (the alias $RV_ALIAS in the wallet? ranteuou installed?) -- the rest goes on;"
  echo "       again later, when they are there"
fi

echo "== $FILE (only root reads it; the passwords sealed)"
mkdir -p "$(dirname "$FILE")" || die "no $(dirname "$FILE")"
chmod 700 "$(dirname "$FILE")"
TMP=$(mktemp "$(dirname "$FILE")/.link.XXXXXX") || die "mktemp"
trap 'rm -f "$TMP"' EXIT
printf '# the links of the book of income and expenses (api/ee_link.sh, %s)\nbank.url=%s\nbank.user=%s\nbank.password=%s\nmm.url=%s\nmm.user=%s\nmm.password=%s\n' \
  "$(date '+%F %T')" "$BANK_URL" "$LINK" "$S_BANK" "$MM_URL" "$LINK" "$S_MM" > "$TMP"
# (the appointments: the user and the password of the bank)
[ -z "$RV_LINE" ] || printf '%s\n' "$RV_LINE" >> "$TMP"
chmod 600 "$TMP"
mv -f "$TMP" "$FILE" || die "$FILE not written"
restorecon "$FILE" 2>/dev/null || true

# do they let it in (from here: the addresses of the nodes)
let_in() {
  local name=$1 url=$2 pw=$3 code tok
  code=$(printf '{"username":"%s","password":"%s"}' "$LINK" "$pw" | curl -s -o "$TMP" -w '%{http_code}' --max-time 20 \
    -H 'Content-Type: application/json' --data-binary @- "$url/api/auth/login")
  if [ "$code" = 200 ]; then
    tok=$(sed -n 's/.*"token" *: *"\([^"]*\)".*/\1/p' "$TMP")
    [ -n "$tok" ] && curl -s -o /dev/null --max-time 10 -X POST -H "Authorization: Bearer $tok" "$url/api/auth/logout"
    echo "   $name ($url): yes"
  else
    echo "   [!] $name ($url): no ($code) -- on the same database as its alias? (link.properties is written; again later)"
  fi
  rm -f "$TMP"
}
echo "== do they let $LINK in"
let_in bank "$CHECK_BANK" "$PW_BANK"
let_in "mini market" "$CHECK_MM" "$PW_MM"
[ -z "$RV_LINE" ] || let_in appointments "$CHECK_RV" "$PW_BANK"
echo "== done. To k3s and the DR site: lab_update --force ee"
echo "   In the pages (http://192.168.178.211:8600/, ADMIN): Συνδέσεις -- the employer of the payroll, the accounts (IBAN)"
