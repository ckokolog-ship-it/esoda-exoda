package ee.api;

import java.io.IOException;
import java.io.Reader;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.GeneralSecurityException;
import java.sql.CallableStatement;
import java.sql.Connection;
import java.sql.SQLException;
import java.sql.Types;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Properties;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

/**
 * The links of the book with the other systems of the lab (db/EE_LINK.sql says what each brings and how once):
 *
 * <pre>
 *   MM  the mini market (mm-api /api/reports/z): the closed Z, each rate an income
 *   PY  the payroll of the bank (bk-api /api/payroll/runs): the paid runs of PY_EMPLOYER, gross and contributions
 *   BK  the bank (bk-api /api/accounts/{id}/statement): the moves of the accounts of the business, to be matched
 *   RV  the appointments (rv-api /api/payments): each payment of a visit an income; cancelled there, here too
 * </pre>
 *
 * Each every EE_LINK_MINUTES (15; 0: only from the page), from the day of its last good run less 7 days (first:
 * LINK_FROM). Two ee-api: one runs a link at a time (EE_LINK_RUN). Where the systems are, and their users: the
 * file EE_LINK_FILE (/etc/ee-api/link.properties: bank.url, bank.user, bank.password, mm.url, mm.user,
 * mm.password, rv.url, rv.user, rv.password; a password sealed, "enc:...", its key apart: Seal), or the same as
 * EE_LINK_BANK_URL ... The bank of the logins (EE_BANK_URL) when bank.url is not given. The appointments let in the
 * users of the bank: rv.user and rv.password, when not given, those of the bank.
 */
final class Link {
    static final List<String> CODES = List.of("MM", "PY", "BK", "RV");
    private final Db db;
    private final Remote bank;
    private final Remote mm;
    private final Remote rv;
    private final int minutes;

    Link(Db db, Remote bank, Remote mm, Remote rv, int minutes) {
        this.db = db;
        this.bank = bank;
        this.mm = mm;
        this.rv = rv;
        this.minutes = minutes;
    }

    static Link fromEnvironment(Db db) {
        Properties p = new Properties();
        Path f = Path.of(Main.env("EE_LINK_FILE", "/etc/ee-api/link.properties"));
        if (Files.isReadable(f)) {
            try (Reader r = Files.newBufferedReader(f, StandardCharsets.UTF_8)) {
                p.load(r);
            } catch (IOException e) {
                System.err.println("== ee-api: " + f + ": " + e);
            }
        }
        Remote bank = new Remote("bank", value(p, f, "bank.url", Main.env("EE_BANK_URL", "")), value(p, f, "bank.user", ""),
                value(p, f, "bank.password", ""));
        Remote mm = new Remote("mini-market", value(p, f, "mm.url", ""), value(p, f, "mm.user", ""), value(p, f, "mm.password", ""));
        String bankUser = value(p, f, "bank.user", "");
        String rvUser = value(p, f, "rv.user", "");
        Remote rv = new Remote("appointments", value(p, f, "rv.url", ""), rvUser.isEmpty() ? bankUser : rvUser,
                rvUser.isEmpty() ? value(p, f, "bank.password", "") : value(p, f, "rv.password", ""));
        int minutes;
        try {
            minutes = Integer.parseInt(Main.env("EE_LINK_MINUTES", "15"));
        } catch (NumberFormatException e) {
            minutes = 15;
        }
        return new Link(db, bank, mm, rv, minutes);
    }

    /** a setting: its variable (EE_LINK_BANK_URL for bank.url), else the file; a password "enc:..." opened */
    private static String value(Properties p, Path file, String key, String fallback) {
        String env = System.getenv("EE_LINK_" + key.toUpperCase(java.util.Locale.ROOT).replace('.', '_'));
        String v = env != null && !env.isBlank() ? env : p.getProperty(key, fallback);
        if (v != null && key.endsWith(".password") && v.startsWith(Seal.PREFIX)) {
            try {
                return Seal.open(v, Seal.key(Seal.keyFile(file)));
            } catch (IOException | GeneralSecurityException | IllegalArgumentException e) {
                System.err.println("== ee-api: " + key + " not opened (its key: EE_LINK_KEY, /etc/ee-api/link.key): " + e);
                return "";
            }
        }
        return v == null ? "" : v.trim();
    }

    void start() {
        System.out.println("== ee-api: the links -- bank " + (bank.configured() ? bank.where() : "not set")
                + ", mini market " + (mm.configured() ? mm.where() : "not set")
                + ", appointments " + (rv.configured() ? rv.where() : "not set")
                + (minutes > 0 ? ", every " + minutes + " minutes" : ", only from the page"));
        if (minutes <= 0 || !(bank.configured() || mm.configured() || rv.configured())) {
            return;
        }
        ScheduledExecutorService s = Executors.newSingleThreadScheduledExecutor(r -> {
            Thread t = new Thread(r, "ee-link");
            t.setDaemon(true);
            return t;
        });
        s.scheduleWithFixedDelay(() -> {
            for (String code : CODES) {
                try {
                    run(code);
                } catch (RuntimeException e) {
                    System.err.println("== ee-api: the link " + code + ": " + e);
                }
            }
        }, 1, minutes, TimeUnit.MINUTES);
    }

    /** whether each system is set (for the page) */
    Map<String, Object> where() {
        Map<String, Object> w = new LinkedHashMap<>();
        w.put("bank", bank.configured() ? bank.where() : null);
        w.put("mm", mm.configured() ? mm.where() : null);
        w.put("rv", rv.configured() ? rv.where() : null);
        w.put("minutes", minutes);
        return w;
    }

    /** a link run now: what it added, what failed and the first error; or why not (not set, another runs it) */
    synchronized Map<String, Object> run(String code) {
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("code", code);
        Remote r = switch (code) {
            case "MM" -> mm;
            case "RV" -> rv;
            default -> bank;
        };
        if (!r.configured()) {
            out.put("skipped", "not_set");
            return out;
        }
        int[] n = {0, 0};
        String[] err = {null};
        try (Connection c = db.connection()) {
            Db.exec(c, "begin dbms_session.set_identifier('link'); end;");
            if (!"Y".equals(Db.rows(c, "select ee_link.take(?) t from dual", code).get(0).get("t"))) {
                out.put("skipped", "running");
                return out;
            }
            try {
                LocalDate from = start(c, code);
                switch (code) {
                    case "MM" -> zs(c, from, n, err);
                    case "PY" -> payroll(c, from, n, err);
                    case "RV" -> visits(c, from, n, err);
                    default -> moves(c, from, n, err);
                }
            } catch (IOException | RuntimeException e) {
                err[0] = err[0] == null ? String.valueOf(e.getMessage()) : err[0];
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                err[0] = "interrupted";
            } finally {
                r.logout();
                Db.exec(c, "begin ee_link.done(?, ?, ?, ?); end;", code, n[0], n[1], err[0]);
                Db.exec(c, "begin dbms_session.clear_identifier; end;");
            }
        } catch (SQLException e) {
            err[0] = e.getMessage();
        }
        out.put("added", n[0]);
        out.put("failed", n[1]);
        out.put("error", err[0]);
        return out;
    }

    /** the first day to bring: the last good run less 7 days, not before LINK_FROM */
    private static LocalDate start(Connection c, String code) throws SQLException {
        Object d = Db.rows(c, """
                select to_char(greatest(ee_link.link_from, nvl(trunc(last_ok) - 7, date '1900-01-01')), 'YYYY-MM-DD') d
                from ee_link_run where code = ?""", code).get(0).get("d");
        return LocalDate.parse(String.valueOf(d));
    }

    /** one thing written (and committed), or its error counted (the first kept) */
    private interface Write {
        boolean apply(Connection c) throws SQLException;
    }

    private static void write(Connection c, int[] n, String[] err, Write w) throws SQLException {
        try {
            if (w.apply(c)) {
                n[0]++;
            }
            c.commit();
        } catch (SQLException e) {
            c.rollback();
            n[1]++;
            if (err[0] == null) {
                Http.Fail f = Http.fromSql(e);
                err[0] = f.code.startsWith("EE-") ? f.code + ": " + f.getMessage() : f.getMessage();
            }
        }
    }

    private static boolean known(Connection c, String source) throws SQLException {
        return !Db.rows(c, "select 1 from ee_entry where source = ?", source).isEmpty();
    }

    // -- the mini market: the Z -------------------------------------------------------------------------------

    private void zs(Connection c, LocalDate from, int[] n, String[] err) throws IOException, InterruptedException, SQLException {
        // (to: tomorrow -- or a year after the first day, a clock of the lab set ahead)
        LocalDate to = LocalDate.now().plusDays(1);
        if (to.isBefore(from.plusYears(1))) {
            to = from.plusYears(1);
        }
        Object r = mm.get("/api/reports/z?from=" + from + "&to=" + to);
        for (Map<?, ?> z : rows(r)) {
            String source = String.valueOf(z.get("source"));
            for (Map<?, ?> v : list(z.get("vat_rows"))) {
                BigDecimal rate = dec(v.get("vat_rate"));
                String full = source + ":" + rate.stripTrailingZeros().toPlainString();
                write(c, n, err, k -> {
                    if (known(k, full)) {
                        return false;
                    }
                    try (CallableStatement cs = k.prepareCall("begin ? := ee_link.add_z(?, ?, ?, ?, ?, ?, ?, ?, ?); end;")) {
                        cs.registerOutParameter(1, Types.NUMERIC);
                        cs.setString(2, source);
                        cs.setDate(3, java.sql.Date.valueOf(day(z.get("day"))));
                        cs.setBigDecimal(4, dec(z.get("z_no")));
                        cs.setString(5, String.valueOf(z.get("register_name")));
                        cs.setBigDecimal(6, rate);
                        cs.setBigDecimal(7, money(v.get("net")));
                        cs.setBigDecimal(8, money(v.get("vat")));
                        cs.setBigDecimal(9, money(z.get("cash")));
                        cs.setBigDecimal(10, money(z.get("card")));
                        cs.execute();
                    }
                    return true;
                });
            }
        }
    }

    // -- the appointments: the payments of the visits --------------------------------------------------------------

    private void visits(Connection c, LocalDate from, int[] n, String[] err) throws IOException, InterruptedException, SQLException {
        LocalDate end = LocalDate.now().plusDays(1);
        if (end.isBefore(from.plusYears(1))) {
            end = from.plusYears(1);
        }
        // (a year at a time: the service gives at most 800 days)
        for (LocalDate a = from; !a.isAfter(end); a = a.plusYears(1)) {
            LocalDate b = a.plusYears(1).minusDays(1);
            for (Map<?, ?> p : rows(rv.get("/api/payments?from=" + a + "&to=" + (b.isAfter(end) ? end : b)))) {
                long id = dec(p.get("id")).longValue();
                if ("C".equals(p.get("status"))) {          // cancelled there: its entry here too (if it came)
                    String why = p.get("cancel_reason") == null ? null : String.valueOf(p.get("cancel_reason"));
                    write(c, n, err, k -> {
                        try (CallableStatement cs = k.prepareCall("begin ? := ee_link.cancel_visit(?, ?); end;")) {
                            cs.registerOutParameter(1, Types.NUMERIC);
                            cs.setLong(2, id);
                            cs.setString(3, why);
                            cs.execute();
                            return cs.getInt(1) == 1;
                        }
                    });
                    continue;
                }
                String descr = "Επίσκεψη: " + p.get("service_name") + " - " + p.get("resource_name");
                write(c, n, err, k -> {
                    if (known(k, "RV:PAY:" + id)) {
                        return false;
                    }
                    try (CallableStatement cs = k.prepareCall("begin ? := ee_link.add_visit(?, ?, ?, ?, ?); end;")) {
                        cs.registerOutParameter(1, Types.NUMERIC);
                        cs.setLong(2, id);
                        cs.setDate(3, java.sql.Date.valueOf(day(p.get("paid_on"))));
                        cs.setBigDecimal(4, money(p.get("amount")));
                        cs.setString(5, String.valueOf(p.get("method")));
                        cs.setString(6, descr);
                        cs.execute();
                    }
                    return true;
                });
            }
        }
    }

    // -- the payroll: the paid runs of the employer -------------------------------------------------------------

    private void payroll(Connection c, LocalDate from, int[] n, String[] err) throws IOException, InterruptedException, SQLException {
        Object er = Db.rows(c, "select ee_link.setting('PY_EMPLOYER') v from dual").get(0).get("v");
        if (er == null) {
            err[0] = "Δεν έχει οριστεί ο εργοδότης της μισθοδοσίας (PY_EMPLOYER)";
            return;
        }
        int last = Math.max(LocalDate.now().getYear(), from.getYear()) + 1;
        for (int y = from.getYear(); y <= last; y++) {
            for (Map<?, ?> run : list(bank.get("/api/payroll/runs?employer=" + Remote.enc(String.valueOf(er)) + "&year=" + y))) {
                int month = dec(run.get("month")).intValue();
                if (!"P".equals(run.get("status")) || LocalDate.of(y, month, 1).plusMonths(1).isBefore(from.withDayOfMonth(1))) {
                    continue;
                }
                long id = dec(run.get("id")).longValue();
                if (known(c, "PY:" + id + ":GROSS") || known(c, "PY:" + id + ":EFKA")) {
                    continue;
                }
                Object full = bank.get("/api/payroll/runs/" + id);
                BigDecimal gross = BigDecimal.ZERO;
                BigDecimal efka = BigDecimal.ZERO;
                if (full instanceof Map<?, ?> m) {
                    for (Map<?, ?> e : list(m.get("employees"))) {
                        for (Map<?, ?> line : list(e.get("payslip"))) {
                            int item = dec(line.get("item_code")).intValue();
                            if (item == 200) {
                                gross = gross.add(money(line.get("amount")));
                            } else if (item == 320) {
                                efka = efka.add(money(line.get("amount")));
                            }
                        }
                    }
                }
                BigDecimal g = gross;
                BigDecimal f = efka;
                int year = y;
                String descr = "Μισθοδοσία " + String.format("%02d/%d", month, y)
                        + (run.get("employer") == null ? "" : " - " + run.get("employer"));
                write(c, n, err, k -> {
                    Db.exec(k, "begin ee_link.add_payroll(?, ?, ?, ?, ?, ?); end;", id, year, month, g, f,
                            descr.length() > 100 ? descr.substring(0, 100) : descr);
                    return true;
                });
            }
        }
    }

    // -- the bank: the moves of the accounts of the business -----------------------------------------------------

    private void moves(Connection c, LocalDate from, int[] n, String[] err) throws IOException, InterruptedException, SQLException {
        for (Map<String, Object> a : Db.rows(c, "select id, iban, bank_id from ee_bank_account where active = 'Y' order by id")) {
            long account = ((Number) a.get("id")).longValue();
            Object bankId = a.get("bank_id");
            if (bankId == null) {                       // its id at the bank, by its IBAN
                String iban = String.valueOf(a.get("iban"));
                for (Map<?, ?> x : rows(bank.get("/api/accounts?q=" + Remote.enc(iban)))) {
                    if (iban.equals(x.get("iban"))) {
                        bankId = dec(x.get("id")).longValue();
                    }
                }
                if (bankId == null) {
                    n[1]++;
                    err[0] = err[0] == null ? "Ο λογαριασμός " + iban + " δεν βρέθηκε στην τράπεζα" : err[0];
                    continue;
                }
                Db.exec(c, "begin ee_link.set_bank_id(?, ?); end;", account, bankId);
                c.commit();
            }
            Object st = bank.get("/api/accounts/" + bankId + "/statement?from=" + from);
            for (Map<?, ?> m : rows(st)) {
                BigDecimal amount = money(m.get("credit")).subtract(money(m.get("debit")));
                if (amount.signum() == 0) {
                    continue;
                }
                long entry = dec(m.get("entry_id")).longValue();
                write(c, n, err, k -> {
                    if (!Db.rows(k, "select 1 from ee_bank_move where account_id = ? and bank_entry_id = ?", account, entry).isEmpty()) {
                        return false;
                    }
                    try (CallableStatement cs = k.prepareCall("begin ? := ee_link.add_move(?, ?, ?, ?, ?, ?, ?, ?); end;")) {
                        cs.registerOutParameter(1, Types.NUMERIC);
                        cs.setLong(2, account);
                        cs.setLong(3, entry);
                        cs.setDate(4, java.sql.Date.valueOf(day(m.get("book_date"))));
                        LocalDate vd = m.get("value_date") == null ? null : day(m.get("value_date"));
                        if (vd == null) {
                            cs.setNull(5, Types.DATE);
                        } else {
                            cs.setDate(5, java.sql.Date.valueOf(vd));
                        }
                        cs.setString(6, m.get("descr") == null ? null : String.valueOf(m.get("descr")));
                        cs.setBigDecimal(7, amount);
                        cs.setString(8, m.get("kind") == null ? null : String.valueOf(m.get("kind")));
                        cs.setString(9, m.get("op") == null ? null : String.valueOf(m.get("op")));
                        cs.execute();
                    }
                    return true;
                });
            }
        }
    }

    // -- the JSON of the others -----------------------------------------------------------------------------------

    /** the rows of an answer: {rows: [...]} or [...] */
    private static List<Map<?, ?>> rows(Object o) {
        return list(o instanceof Map<?, ?> m ? m.get("rows") : o);
    }

    private static List<Map<?, ?>> list(Object o) {
        List<Map<?, ?>> out = new ArrayList<>();
        if (o instanceof List<?> l) {
            for (Object x : l) {
                if (x instanceof Map<?, ?> m) {
                    out.add(m);
                }
            }
        }
        return out;
    }

    private static BigDecimal dec(Object o) {
        if (o == null) {
            return BigDecimal.ZERO;
        }
        return o instanceof Number num ? new BigDecimal(num.toString()) : new BigDecimal(String.valueOf(o).trim());
    }

    private static BigDecimal money(Object o) {
        return dec(o).setScale(2, RoundingMode.HALF_UP);
    }

    /** a day of JSON: "YYYY-MM-DD", or with a time after it */
    private static LocalDate day(Object o) {
        String s = String.valueOf(o);
        return LocalDate.parse(s.length() > 10 ? s.substring(0, 10) : s);
    }
}
