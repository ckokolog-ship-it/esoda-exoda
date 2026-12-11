"""fake_bank.py -- a little bank and a little mini market for the tests: only what ee-api asks of them. The bank:
the login of a user (its password checked, a wrong one 401, a locked user 423) and the logout of the session it
gave (mode 'gone': 500); for the links, its accounts (?q=IBAN), their statements, the runs of the payroll. The
mini market: its login and its closed Z (/api/reports/z). The appointments: the payments of the visits
(/api/payments, paid or cancelled in the days asked). A token: 't-<user>'; expire(): the next call 401."""
import http.server
import json
import threading
import urllib.parse


class FakeBank:
    def __init__(self, people, locked=()):
        self.people = dict(people)          # username -> password
        self.locked = set(locked)
        self.mode = 'up'
        self.logins = []
        self.logouts = []
        self.gets = []
        self.accounts = []                  # {id, iban}
        self.statements = {}                # account id -> rows {entry_id, kind, op, book_date, descr, debit, credit}
        self.runs = []                      # {id, employer_id, employer, year, month, status, employees: [payslip]}
        self.zs = []                        # {source, day, z_no, register_name, cash, card, vat_rows}
        self.payments = []                  # {id, amount, method, paid_on, status, cancelled_at, cancel_reason, ...}
        self.expired = False
        bank = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def answer(self, status, body):
                b = json.dumps(body).encode()
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                u = urllib.parse.urlparse(self.path)
                q = dict(urllib.parse.parse_qsl(u.query))
                p = u.path.strip('/').split('/')
                bank.gets.append(self.path)
                t = (self.headers.get('Authorization') or '')[len('Bearer '):]
                if bank.expired or not t.startswith('t-') or t[2:] not in bank.people:
                    bank.expired = False
                    return self.answer(401, {'error': 'login', 'message': 'login'})
                if p == ['api', 'accounts']:
                    return self.answer(200, {'rows': [a for a in bank.accounts if q.get('q', '') in a['iban']]})
                if len(p) == 4 and p[:2] == ['api', 'accounts'] and p[3] == 'statement':
                    rows = [r for r in bank.statements.get(int(p[2]), []) if r['book_date'] >= q.get('from', '')]
                    return self.answer(200, {'rows': rows})
                if p == ['api', 'payroll', 'runs']:
                    return self.answer(200, [{k: v for k, v in r.items() if k != 'employees'} for r in bank.runs
                                             if str(r['employer_id']) == q.get('employer') and str(r['year']) == q.get('year')])
                if len(p) == 4 and p[:3] == ['api', 'payroll', 'runs']:
                    r = [x for x in bank.runs if str(x['id']) == p[3]]
                    if r:
                        return self.answer(200, dict(r[0], employees=[{'payslip': s} for s in r[0]['employees']]))
                if p == ['api', 'payments']:
                    return self.answer(200, {'rows': [x for x in bank.payments
                                                      if q['from'] <= x['paid_on'][:10] <= q['to']
                                                      or x.get('cancelled_at') and q['from'] <= x['cancelled_at'][:10] <= q['to']]})
                if p == ['api', 'reports', 'z']:
                    return self.answer(200, {'rows': [z for z in bank.zs if q['from'] <= z['day'][:10] <= q['to']]})
                return self.answer(404, {'error': 'not_found'})

            def do_POST(self):
                n = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(n) or b'{}')
                if self.path == '/api/auth/login':
                    name = body.get('username')
                    bank.logins.append(name)
                    if bank.mode == 'gone':
                        return self.answer(500, {'error': 'db_error', 'message': 'down'})
                    if name in bank.locked:
                        return self.answer(423, {'error': 'locked', 'message': 'locked'})
                    if bank.people.get(name) != body.get('password'):
                        return self.answer(401, {'error': 'bad_login', 'message': 'wrong'})
                    return self.answer(200, {'token': 't-' + name, 'username': name, 'role': 'TELLER'})
                if self.path == '/api/auth/logout':
                    bank.logouts.append((self.headers.get('Authorization') or '')[len('Bearer '):])
                    return self.answer(200, {'ok': True})
                return self.answer(404, {'error': 'not_found'})

        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.url = 'http://127.0.0.1:%d' % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def expire(self):
        self.expired = True

    def close(self):
        self.server.shutdown()
