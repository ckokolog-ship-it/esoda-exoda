package ee.api;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

import java.io.IOException;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.sql.CallableStatement;
import java.sql.Connection;
import java.sql.SQLException;
import java.sql.Types;
import java.time.LocalDate;
import java.time.format.DateTimeParseException;
import java.util.Base64;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * The REST service of the book (/api/...). Every call but the login with the token of a session (Authorization:
 * Bearer ...); what each role may do: db/EE_AUTH.sql (VIEW reads, EDIT writes entries and partners, ADMIN the
 * categories, the months, the users). The rules themselves are in the database (EE_CORE): its errors EE-1xx come
 * back as 400 with their words.
 *
 * <pre>
 *   POST /api/auth/login {username, password}       the password asked of the bank; a session here
 *   POST /api/auth/logout                GET /api/me
 *   GET  /api/lists                      VAT codes, kinds of documents, categories, partners (for the forms)
 *   GET  /api/entries?from&to&kind&category_id&partner_id&q&status (A, X, ALL)     GET /api/entries/{id}
 *   POST /api/entries {category_id, entry_date, net, vat_code, vat, doc_type, doc_no, partner_id, descr, paid_by}
 *   POST /api/entries/{id} {same}        POST /api/entries/{id}/cancel {reason}
 *   GET  /api/reports?year               the months, the VAT to pay, the categories, the result
 *   GET  /api/periods?year               POST /api/periods/{year}/{month}/close | open
 *   GET  /api/partners                   POST /api/partners {name, afm, iban}   POST /api/partners/{id} {+ active}
 *   GET  /api/categories                 POST /api/categories {kind, name, vat_code, e3_code}   POST /api/categories/{id}
 *   GET  /api/users                      POST /api/users {username, full_name, role, active}
 *   GET  /api/link                       the links (Link): their runs, settings, accounts at the bank   (ADMIN)
 *   POST /api/link/run {code}            a link now (MM, PY, BK, RV; none: all)                          (ADMIN)
 *   POST /api/link/settings {name: value, ...}    POST /api/link/accounts {id, iban, name, active}       (ADMIN)
 *   GET  /api/bank/moves?status (N, E, X, A, ALL)&from&to     the moves of the bank, to be matched
 *   POST /api/bank/moves/{id}/entry {category_id, vat_code, doc_type, doc_no, partner_id, descr}   (EDIT)
 *   POST /api/bank/moves/{id}/link {entry_id}    /ignore {note}    /reopen                          (EDIT)
 *   GET  /api/health                     (no login) the service and its database
 * </pre>
 */
final class Api {
    private static final SecureRandom RANDOM = new SecureRandom();
    private static final List<String> ROLES = List.of("VIEW", "EDIT", "ADMIN");
    private final Db db;
    private final Bank bank;
    private final Link link;

    Api(Db db, Bank bank, Link link) {
        this.db = db;
        this.bank = bank;
        this.link = link;
    }

    record User(String username, String role, String tokenHash) {
        boolean may(String need) {
            return ROLES.indexOf(role) >= ROLES.indexOf(need);
        }
    }

    void register(HttpServer server) {
        server.createContext("/api/", this::handle);
    }

    private void handle(HttpExchange ex) throws IOException {
        try {
            String method = ex.getRequestMethod();
            String[] p = ex.getRequestURI().getPath().substring("/api/".length()).split("/");
            Object out;
            try (Connection c = db.connection()) {
                try {
                    out = route(c, ex, method, p);
                    c.commit();
                } catch (SQLException | RuntimeException e) {
                    c.rollback();
                    throw e;
                } finally {
                    Db.exec(c, "begin dbms_session.clear_identifier; end;");
                }
            }
            Http.send(ex, 200, out);
        } catch (Http.Fail f) {
            Http.send(ex, f.status, Http.error(f.code, f.getMessage()));
        } catch (SQLException e) {
            Http.Fail f = Http.fromSql(e);
            Http.send(ex, f.status, Http.error(f.code, f.getMessage()));
        } catch (RuntimeException | Error e) {
            System.err.println("== ee-api: " + e);
            e.printStackTrace();
            Http.send(ex, 500, Http.error("error", "internal error"));
        } finally {
            ex.close();                         // (after the answer: an error too gets its words)
        }
    }

    private Object route(Connection c, HttpExchange ex, String method, String[] p) throws SQLException, IOException {
        boolean get = "GET".equals(method);
        if (!get && !"POST".equals(method)) {
            throw new Http.Fail(405, "method", "GET or POST");
        }
        if (get && p.length == 1 && "health".equals(p[0])) {
            Db.rows(c, "select 1 from dual");
            return Map.of("ok", true);
        }
        if (!get && p.length == 2 && "auth".equals(p[0]) && "login".equals(p[1])) {
            return login(c, ex, Http.body(ex));
        }
        User u = user(c, ex);
        Db.exec(c, "begin dbms_session.set_identifier(?); end;", u.username());
        Map<String, String> q = Http.query(ex);
        return get ? get(c, u, p, q) : post(c, u, p, Http.body(ex));
    }

    // -- the login -------------------------------------------------------------------------------------------

    private Object login(Connection c, HttpExchange ex, Map<String, Object> in) throws SQLException {
        String name = Http.text(in, "username", true).trim().toLowerCase(java.util.Locale.ROOT);
        String pw = Http.text(in, "password", true);
        if (Db.rows(c, "select 1 from ee_user where username = ? and active = 'Y'", name).isEmpty()) {
            // (asked of the bank all the same: a wrong password is counted there, whoever it is)
            bank.check(name, pw);
            throw new Http.Fail(403, "EE-120", "Ο χρήστης " + name + " δεν έχει πρόσβαση στα έσοδα-έξοδα: τον προσθέτει ένας ADMIN");
        }
        bank.check(name, pw);
        byte[] t = new byte[32];
        RANDOM.nextBytes(t);
        String token = Base64.getUrlEncoder().withoutPadding().encodeToString(t);
        try (CallableStatement cs = c.prepareCall("begin ee_auth.open_session(?, ?, ?, ?, ?); end;")) {
            cs.setString(1, name);
            cs.setString(2, hash(token));
            cs.setString(3, client(ex));
            cs.registerOutParameter(4, Types.VARCHAR);
            cs.registerOutParameter(5, Types.TIMESTAMP);
            cs.execute();
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("token", token);
            out.put("username", name);
            out.put("role", cs.getString(4));
            out.put("expires", cs.getTimestamp(5).toLocalDateTime().toString());
            return out;
        }
    }

    private User user(Connection c, HttpExchange ex) throws SQLException {
        String h = ex.getRequestHeaders().getFirst("Authorization");
        if (h == null || !h.startsWith("Bearer ") || h.length() < 20) {
            throw new Http.Fail(401, "login", "Χρειάζεται σύνδεση");
        }
        String th = hash(h.substring("Bearer ".length()).trim());
        try (CallableStatement cs = c.prepareCall("begin ee_auth.check_session(?, ?, ?); end;")) {
            cs.setString(1, th);
            cs.registerOutParameter(2, Types.VARCHAR);
            cs.registerOutParameter(3, Types.VARCHAR);
            cs.execute();
            return new User(cs.getString(2), cs.getString(3), th);
        }
    }

    static String hash(String token) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(token.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    private static String client(HttpExchange ex) {
        String f = ex.getRequestHeaders().getFirst("X-Forwarded-For");
        return f != null ? f.split(",")[0].trim() : ex.getRemoteAddress().getAddress().getHostAddress();
    }

    private static void need(User u, String role) {
        if (!u.may(role)) {
            throw new Http.Fail(403, "forbidden", "Χρειάζεται ρόλος " + role);
        }
    }

    // -- reads -------------------------------------------------------------------------------------------------

    private static final String ENTRY = """
            select e.id, b.book_no, e.kind, to_char(e.entry_date, 'YYYY-MM-DD') entry_date, e.doc_type, e.doc_no,
                   e.partner_id, p.name partner, e.category_id, c.name category, e.descr, e.vat_code, e.net, e.vat,
                   e.gross, e.paid_by, e.source, e.status, e.cancel_reason, e.created_by,
                   to_char(e.created_at, 'YYYY-MM-DD"T"HH24:MI') created_at, e.changed_by,
                   to_char(e.changed_at, 'YYYY-MM-DD"T"HH24:MI') changed_at,
                   (select closed from ee_period where year = extract(year from e.entry_date)
                      and month = extract(month from e.entry_date)) closed
            from ee_entry e
            join ee_category c on c.id = e.category_id
            left join ee_partner p on p.id = e.partner_id
            left join ee_book b on b.id = e.id
            """;

    private Object get(Connection c, User u, String[] p, Map<String, String> q) throws SQLException {
        int n = p.length;
        switch (p[0]) {
            case "me":
                return Map.of("username", u.username(), "role", u.role());
            case "lists": {
                Map<String, Object> r = new LinkedHashMap<>();
                r.put("vat", Db.rows(c, "select code, rate, descr from ee_vat order by rate desc, code"));
                r.put("doc_types", Db.rows(c, "select code, descr from ee_doc_type order by descr"));
                r.put("categories", Db.rows(c, "select id, kind, name, vat_code, e3_code, active from ee_category order by kind desc, name"));
                r.put("partners", Db.rows(c, "select id, name, afm, active from ee_partner order by name"));
                return r;
            }
            case "entries": {
                if (n == 2) {
                    List<Map<String, Object>> r = Db.rows(c, ENTRY + " where e.id = ?", Http.id(p[1]));
                    if (r.isEmpty()) {
                        throw new Http.Fail(404, "not_found", "Δεν υπάρχει η εγγραφή " + p[1]);
                    }
                    return r.get(0);
                }
                LocalDate to = Http.date(q, "to", LocalDate.now());
                LocalDate from = Http.date(q, "from", to.withDayOfYear(1));
                String status = q.getOrDefault("status", "A");
                String kind = q.getOrDefault("kind", "");
                String like = q.getOrDefault("q", "").trim();
                return Db.rows(c, ENTRY + """
                         where e.entry_date between ? and ?
                           and (? = 'ALL' or e.status = ?)
                           and (? is null or e.kind = ?)
                           and (? is null or e.category_id = ?)
                           and (? is null or e.partner_id = ?)
                           and (? is null or lower(e.descr || ' ' || e.doc_no || ' ' || p.name) like '%' || lower(?) || '%')
                         order by e.entry_date desc, e.id desc
                         fetch first 2000 rows only""",
                        from, to, status, status, blank(kind), blank(kind), num(q.get("category_id")), num(q.get("category_id")),
                        num(q.get("partner_id")), num(q.get("partner_id")), blank(like), blank(like));
            }
            case "reports": {
                int year = Http.number(q, "year", LocalDate.now().getYear(), 2000, 2100);
                Map<String, Object> r = new LinkedHashMap<>();
                r.put("year", year);
                r.put("months", Db.rows(c, "select * from ee_month where year = ? order by month", year));
                r.put("vat", Db.rows(c, "select * from ee_vat_due where year = ? order by month", year));
                r.put("vat_rates", Db.rows(c, "select * from ee_vat_period where year = ? order by month, kind desc, rate desc", year));
                r.put("categories", Db.rows(c, "select * from ee_category_year where year = ? order by kind desc, category", year));
                List<Map<String, Object>> res = Db.rows(c, "select * from ee_result where year = ?", year);
                r.put("result", res.isEmpty() ? null : res.get(0));
                return r;
            }
            case "periods": {
                int year = Http.number(q, "year", LocalDate.now().getYear(), 2000, 2100);
                return Db.rows(c, """
                        select m.month, nvl(p.closed, 'N') closed, to_char(p.closed_at, 'YYYY-MM-DD"T"HH24:MI') closed_at,
                               p.closed_by, nvl(x.entries, 0) entries, v.due vat_due
                        from (select level month from dual connect by level <= 12) m
                        left join ee_period p on p.year = ? and p.month = m.month
                        left join ee_month x on x.year = ? and x.month = m.month
                        left join ee_vat_due v on v.year = ? and v.month = m.month
                        order by m.month""", year, year, year);
            }
            case "partners":
                return Db.rows(c, """
                        select p.id, p.name, p.afm, p.iban, p.active, count(e.id) entries
                        from ee_partner p left join ee_entry e on e.partner_id = p.id and e.status = 'A'
                        group by p.id, p.name, p.afm, p.iban, p.active order by p.name""");
            case "categories":
                return Db.rows(c, """
                        select c.id, c.kind, c.name, c.vat_code, c.e3_code, c.active, count(e.id) entries
                        from ee_category c left join ee_entry e on e.category_id = c.id and e.status = 'A'
                        group by c.id, c.kind, c.name, c.vat_code, c.e3_code, c.active order by c.kind desc, c.name""");
            case "link": {
                need(u, "ADMIN");
                return linkState(c);
            }
            case "bank": {
                if (n != 2 || !"moves".equals(p[1])) {
                    break;
                }
                LocalDate to = Http.date(q, "to", LocalDate.of(2999, 12, 31));
                LocalDate from = Http.date(q, "from", LocalDate.of(1900, 1, 1));
                String status = q.getOrDefault("status", "N");
                return Db.rows(c, """
                        select id, account_id, iban, account, bank_entry_id, to_char(book_date, 'YYYY-MM-DD') book_date,
                               descr, amount, kind, op, status, entry_id, own_entry, note, changed_by,
                               to_char(changed_at, 'YYYY-MM-DD"T"HH24:MI') changed_at, to_char(entry_date, 'YYYY-MM-DD') entry_date,
                               doc_type, doc_no, entry_gross, entry_status, category
                        from ee_bank_move_v where book_date between ? and ? and (? = 'ALL' or status = ?)
                        order by book_date desc, id desc fetch first 2000 rows only""", from, to, status, status);
            }
            case "users":
                need(u, "ADMIN");
                return Db.rows(c, """
                        select username, full_name, role, active, to_char(last_login, 'YYYY-MM-DD"T"HH24:MI') last_login
                        from ee_user order by username""");
            default:
                break;
        }
        throw new Http.Fail(404, "not_found", "no such call");
    }

    private Map<String, Object> linkState(Connection c) throws SQLException {
        Map<String, Object> r = new LinkedHashMap<>();
        r.put("where", link.where());
        r.put("runs", Db.rows(c, """
                select code, to_char(running_since, 'YYYY-MM-DD"T"HH24:MI') running_since,
                       to_char(last_run, 'YYYY-MM-DD"T"HH24:MI') last_run, to_char(last_ok, 'YYYY-MM-DD"T"HH24:MI') last_ok,
                       last_added, last_failed, last_error
                from ee_link_run order by decode(code, 'MM', 1, 'PY', 2, 'BK', 3, 4)"""));
        Map<String, Object> st = new LinkedHashMap<>();
        for (Map<String, Object> x : Db.rows(c, "select name, value from ee_setting where name like 'LINK\\_%' escape '\\' or name = 'PY_EMPLOYER'")) {
            st.put(String.valueOf(x.get("name")), x.get("value"));
        }
        st.putIfAbsent("LINK_FROM", null);
        st.putIfAbsent("PY_EMPLOYER", null);
        r.put("settings", st);
        r.put("link_from", Db.rows(c, "select to_char(ee_link.link_from, 'YYYY-MM-DD') d from dual").get(0).get("d"));
        r.put("accounts", Db.rows(c, """
                select a.id, a.iban, a.name, a.bank_id, a.active,
                       (select count(*) from ee_bank_move m where m.account_id = a.id and m.status = 'N') waiting
                from ee_bank_account a order by a.id"""));
        return r;
    }

    // -- writes ------------------------------------------------------------------------------------------------

    private Object post(Connection c, User u, String[] p, Map<String, Object> in) throws SQLException {
        int n = p.length;
        if ("auth".equals(p[0]) && n == 2 && "logout".equals(p[1])) {
            Db.exec(c, "begin ee_auth.close_session(?); end;", u.tokenHash());
            return Map.of("ok", true);
        }
        switch (p[0]) {
            case "entries": {
                need(u, "EDIT");
                if (n == 3 && "cancel".equals(p[2])) {
                    long id = Http.id(p[1]);
                    Db.exec(c, "begin ee_core.cancel_entry(?, ?); end;", id, Http.text(in, "reason", false));
                    return get(c, u, new String[] {"entries", String.valueOf(id)}, Map.of());
                }
                long id;
                if (n == 1) {
                    try (CallableStatement cs = c.prepareCall("""
                            begin ? := ee_core.add_entry(p_category_id => ?, p_date => ?, p_net => ?, p_vat_code => ?,
                                    p_vat => ?, p_doc_type => ?, p_doc_no => ?, p_partner_id => ?, p_descr => ?,
                                    p_paid_by => ?); end;""")) {
                        cs.registerOutParameter(1, Types.NUMERIC);
                        entryBinds(cs, 2, in);
                        cs.execute();
                        id = cs.getLong(1);
                    }
                } else if (n == 2) {
                    id = Http.id(p[1]);
                    try (CallableStatement cs = c.prepareCall("begin ee_core.set_entry(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?); end;")) {
                        cs.setLong(1, id);
                        entryBinds(cs, 2, in);
                        cs.execute();
                    }
                } else {
                    break;
                }
                return get(c, u, new String[] {"entries", String.valueOf(id)}, Map.of());
            }
            case "periods": {
                need(u, "ADMIN");
                if (n == 4 && ("close".equals(p[3]) || "open".equals(p[3]))) {
                    int year = (int) Http.id(p[1]);
                    int month = (int) Http.id(p[2]);
                    Db.exec(c, "begin ee_core." + p[3] + "_month(?, ?); end;", year, month);
                    return Map.of("year", year, "month", month, "closed", "close".equals(p[3]) ? "Y" : "N");
                }
                break;
            }
            case "partners": {
                need(u, "EDIT");
                long id;
                if (n == 1) {
                    try (CallableStatement cs = c.prepareCall("begin ? := ee_core.new_partner(?, ?, ?); end;")) {
                        cs.registerOutParameter(1, Types.NUMERIC);
                        cs.setString(2, Http.text(in, "name", false));
                        cs.setString(3, Http.text(in, "afm", false));
                        cs.setString(4, Http.text(in, "iban", false));
                        cs.execute();
                        id = cs.getLong(1);
                    }
                } else if (n == 2) {
                    id = Http.id(p[1]);
                    Db.exec(c, "begin ee_core.set_partner(?, ?, ?, ?, ?); end;", id, Http.text(in, "name", false),
                            Http.text(in, "afm", false), Http.text(in, "iban", false), yn(in, "active"));
                } else {
                    break;
                }
                return Db.rows(c, "select id, name, afm, iban, active from ee_partner where id = ?", id).get(0);
            }
            case "categories": {
                need(u, "ADMIN");
                long id;
                if (n == 1) {
                    try (CallableStatement cs = c.prepareCall("begin ? := ee_core.new_category(?, ?, ?, ?); end;")) {
                        cs.registerOutParameter(1, Types.NUMERIC);
                        cs.setString(2, Http.text(in, "kind", false));
                        cs.setString(3, Http.text(in, "name", false));
                        cs.setString(4, Http.text(in, "vat_code", false));
                        cs.setString(5, Http.text(in, "e3_code", false));
                        cs.execute();
                        id = cs.getLong(1);
                    }
                } else if (n == 2) {
                    id = Http.id(p[1]);
                    Db.exec(c, "begin ee_core.set_category(?, ?, ?, ?, ?); end;", id, Http.text(in, "name", false),
                            Http.text(in, "vat_code", false), Http.text(in, "e3_code", false), yn(in, "active"));
                } else {
                    break;
                }
                return Db.rows(c, "select id, kind, name, vat_code, e3_code, active from ee_category where id = ?", id).get(0);
            }
            case "link": {
                need(u, "ADMIN");
                if (n == 2 && "run".equals(p[1])) {
                    String code = Http.text(in, "code", false);
                    List<Object> runs = new java.util.ArrayList<>();
                    for (String k : Link.CODES) {
                        if (code == null || code.isBlank() || k.equalsIgnoreCase(code)) {
                            runs.add(link.run(k));
                        }
                    }
                    if (runs.isEmpty()) {
                        throw new Http.Fail(400, "bad_code", "code: MM, PY, BK, RV");
                    }
                    Map<String, Object> r = linkState(c);
                    r.put("ran", runs);
                    return r;
                }
                if (n == 2 && "settings".equals(p[1])) {
                    for (Map.Entry<String, Object> e : in.entrySet()) {
                        Db.exec(c, "begin ee_link.set_setting(?, ?); end;", e.getKey(),
                                e.getValue() == null ? null : e.getValue() instanceof Double d && d == Math.rint(d)
                                        ? String.valueOf(d.longValue()) : String.valueOf(e.getValue()).trim());
                    }
                    return linkState(c);
                }
                if (n == 2 && "accounts".equals(p[1])) {
                    BigDecimal id = Http.decimal(in, "id", null);
                    Db.exec(c, "declare v number; begin v := ee_link.set_account(?, ?, ?, nvl(?, 'Y')); end;",
                            id, Http.text(in, "iban", false), Http.text(in, "name", false), yn(in, "active"));
                    return linkState(c);
                }
                break;
            }
            case "bank": {
                need(u, "EDIT");
                if (n != 4 || !"moves".equals(p[1])) {
                    break;
                }
                long id = Http.id(p[2]);
                switch (p[3]) {
                    case "entry" -> {
                        try (CallableStatement cs = c.prepareCall("""
                                begin ? := ee_link.move_to_entry(?, ?, ?, nvl(?, 'ΤΡΑΠ'), ?, ?, ?); end;""")) {
                            cs.registerOutParameter(1, Types.NUMERIC);
                            cs.setLong(2, id);
                            setNum(cs, 3, Http.decimal(in, "category_id", null));
                            cs.setString(4, Http.text(in, "vat_code", false));
                            cs.setString(5, Http.text(in, "doc_type", false));
                            cs.setString(6, Http.text(in, "doc_no", false));
                            setNum(cs, 7, Http.decimal(in, "partner_id", null));
                            cs.setString(8, Http.text(in, "descr", false));
                            cs.execute();
                        }
                    }
                    case "link" -> Db.exec(c, "begin ee_link.move_link(?, ?); end;", id, Http.decimal(in, "entry_id", null));
                    case "ignore" -> Db.exec(c, "begin ee_link.move_ignore(?, ?); end;", id, Http.text(in, "note", false));
                    case "reopen" -> Db.exec(c, "begin ee_link.move_reopen(?); end;", id);
                    default -> throw new Http.Fail(404, "not_found", "no such call");
                }
                return Db.rows(c, "select id, status, entry_id, own_entry, note from ee_bank_move where id = ?", id).get(0);
            }
            case "users": {
                need(u, "ADMIN");
                if (n != 1) {
                    break;
                }
                String name = Http.text(in, "username", true).trim().toLowerCase(java.util.Locale.ROOT);
                Db.exec(c, "begin ee_auth.set_user(?, ?, ?, ?); end;", name, Http.text(in, "full_name", false),
                        Http.text(in, "role", false), yn(in, "active"));
                return Db.rows(c, "select username, full_name, role, active from ee_user where username = ?", name).get(0);
            }
            default:
                break;
        }
        throw new Http.Fail(404, "not_found", "no such call");
    }

    /** the fields of an entry, from position k: category, date, net, VAT code, VAT, document, number, partner,
     *  description, paid by */
    private static void entryBinds(CallableStatement cs, int k, Map<String, Object> in) throws SQLException {
        setNum(cs, k, Http.decimal(in, "category_id", null));
        String d = Http.text(in, "entry_date", false);
        try {
            if (d == null) {
                cs.setNull(k + 1, Types.DATE);
            } else {
                cs.setDate(k + 1, java.sql.Date.valueOf(LocalDate.parse(d)));
            }
        } catch (DateTimeParseException e) {
            throw new Http.Fail(400, "bad_date", "entry_date: YYYY-MM-DD");
        }
        setNum(cs, k + 2, Http.decimal(in, "net", null));
        cs.setString(k + 3, Http.text(in, "vat_code", false));
        setNum(cs, k + 4, Http.decimal(in, "vat", null));
        cs.setString(k + 5, Http.text(in, "doc_type", false));
        cs.setString(k + 6, Http.text(in, "doc_no", false));
        setNum(cs, k + 7, Http.decimal(in, "partner_id", null));
        cs.setString(k + 8, Http.text(in, "descr", false));
        cs.setString(k + 9, Http.text(in, "paid_by", false));
    }

    private static void setNum(CallableStatement cs, int k, BigDecimal v) throws SQLException {
        if (v == null) {
            cs.setNull(k, Types.NUMERIC);
        } else {
            cs.setBigDecimal(k, v);
        }
    }

    private static String yn(Map<String, Object> in, String name) {
        Object v = in.get(name);
        if (v == null) {
            return null;
        }
        if (v instanceof Boolean b) {
            return b ? "Y" : "N";
        }
        String s = String.valueOf(v);
        if (!"Y".equals(s) && !"N".equals(s)) {
            throw new Http.Fail(400, "bad_flag", name + ": Y or N");
        }
        return s;
    }

    private static String blank(String s) {
        return s == null || s.isBlank() ? null : s;
    }

    private static Long num(String s) {
        if (s == null || s.isBlank()) {
            return null;
        }
        try {
            return Long.parseLong(s);
        } catch (NumberFormatException e) {
            throw new Http.Fail(400, "bad_number", "a number: " + s);
        }
    }
}
