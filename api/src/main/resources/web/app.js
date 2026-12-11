// app.js -- the pages of the book of income and expenses: they speak to /api/ (ee-api) with the token of their
// login (sessionStorage: this tab only). The rules are in the database; a page only shows them and asks.

// a part of a page that is not there (null, undefined, false) is left out, also where children are replaced or
// added (else the DOM writes the word "null")
for (const name of ['replaceChildren', 'append', 'prepend']) {
  const dom = Element.prototype[name];
  Element.prototype[name] = function (...kids) {
    return dom.apply(this, kids.filter((k) => k !== null && k !== undefined && k !== false));
  };
}

function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.className = v;
    else if (k === 'value') e.value = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...kids.flat().map((k) => (k === null || k === undefined || k === false || k instanceof Node ? k : String(k))));
  return e;
}
const $ = (q) => document.querySelector(q);
const main = () => $('#main');
function show(...kids) { main().replaceChildren(...kids); }

const EUR = new Intl.NumberFormat('el-GR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const money = (v) => (v === null || v === undefined || v === '' ? '' : EUR.format(Number(v)));
const MONTHS = ['Ιαν', 'Φεβ', 'Μαρ', 'Απρ', 'Μάι', 'Ιουν', 'Ιουλ', 'Αυγ', 'Σεπ', 'Οκτ', 'Νοε', 'Δεκ'];
const KIND = { I: 'Έσοδο', E: 'Έξοδο' };
const PAID = { BANK: 'Τράπεζα', CASH: 'Μετρητά', CARD: 'Κάρτα', NONE: 'Επί πιστώσει' };
function day(iso) {
  if (!iso) return '';
  const [d, t] = String(iso).split('T');
  const [y, m, dd] = d.split('-');
  return `${dd}/${m}/${y}` + (t ? ' ' + t.slice(0, 5) : '');
}
const today = () => new Date().toISOString().slice(0, 10);
const thisYear = () => new Date().getFullYear();

// -- the session and the service -----------------------------------------------------------------------------

let session = null;
try { session = JSON.parse(sessionStorage.getItem('ee.session') || 'null'); } catch (e) { session = null; }
const ROLES = ['VIEW', 'EDIT', 'ADMIN'];
const may = (role) => !!session && ROLES.indexOf(session.role) >= ROLES.indexOf(role);

async function api(path, body) {
  const opts = { headers: {} };
  if (session) opts.headers.Authorization = 'Bearer ' + session.token;
  if (body !== undefined) {
    opts.method = 'POST';
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  }
  const r = await fetch('/api/' + path, opts);
  let data = null;
  try { data = await r.json(); } catch (e) { data = null; }
  if (r.status === 401 && path !== 'auth/login') {
    logout(false);
    throw new Error((data && data.message) || 'Χρειάζεται σύνδεση');
  }
  if (!r.ok) throw new Error((data && data.message) || 'Σφάλμα ' + r.status);
  return data;
}

let toastTimer = null;
function toast(text, bad) {
  const t = $('#toast');
  t.textContent = text;
  t.className = 'on' + (bad ? ' bad' : '');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.className = ''; }, bad ? 6000 : 2500);
}
const fail = (e) => toast(e.message, true);

function logout(ask) {
  if (ask && session) api('auth/logout', {}).catch(() => {});
  session = null;
  try { sessionStorage.removeItem('ee.session'); } catch (e) { /* (private window) */ }
  route();
}

// -- the frame: the menu by role -----------------------------------------------------------------------------

const MENU = [
  ['#/book', 'Βιβλίο', 'VIEW'],
  ['#/reports', 'Αναφορές', 'VIEW'],
  ['#/periods', 'Μήνες', 'VIEW'],
  ['#/partners', 'Συναλλασσόμενοι', 'VIEW'],
  ['#/categories', 'Κατηγορίες', 'VIEW'],
  ['#/bank', 'Τράπεζα', 'VIEW'],
  ['#/links', 'Συνδέσεις', 'ADMIN'],
  ['#/users', 'Χρήστες', 'ADMIN'],
];

function frame(hash) {
  $('#top').hidden = !session;
  if (!session) return;
  $('#who').textContent = `${session.username} (${session.role})`;
  $('#nav').replaceChildren(...MENU.filter((m) => may(m[2]))
    .map(([h, t]) => el('a', { href: h, class: hash.startsWith(h) ? 'on' : null }, t)));
}

function table(cols, rows, foot) {
  return el('div', { class: 'table-wrap' }, el('table', {},
    el('thead', {}, el('tr', {}, cols.map(([t, c]) => el('th', { class: c || null }, t)))),
    el('tbody', {}, rows), foot ? el('tfoot', {}, foot) : null));
}
const num = (v, cls) => el('td', { class: 'num' + (cls ? ' ' + cls : '') }, money(v));
const signed = (v) => num(v, Number(v) < 0 ? 'neg' : null);

let lists = null;            // the VAT codes, documents, categories, partners: once per login (again after a change)
async function getLists(again) {
  if (!lists || again) lists = await api('lists');
  return lists;
}
function options(rows, value, label, blank) {
  return [blank !== undefined ? el('option', { value: '' }, blank) : null,
    ...rows.map((r) => el('option', { value: String(r[value]) }, label(r)))];
}

// -- the login -----------------------------------------------------------------------------------------------

function loginPage() {
  const name = el('input', { name: 'username', autocomplete: 'username', required: true, autofocus: true });
  const pw = el('input', { name: 'password', type: 'password', autocomplete: 'current-password', required: true });
  const msg = el('p', { class: 'neg', role: 'alert' });
  show(el('section', { class: 'panel login' }, el('h1', {}, 'Έσοδα–έξοδα'),
    el('p', { class: 'muted' }, 'Με τον χρήστη και τον κωδικό του bank.'),
    el('form', {
      onsubmit: async (ev) => {
        ev.preventDefault();
        msg.textContent = '';
        try {
          session = await api('auth/login', { username: name.value, password: pw.value });
          try { sessionStorage.setItem('ee.session', JSON.stringify(session)); } catch (e) { /* (private window) */ }
          lists = null;
          if (!location.hash || location.hash === '#/login') location.hash = '#/book';
          else route();
        } catch (e) { msg.textContent = e.message; pw.value = ''; pw.focus(); }
      },
    }, el('label', {}, 'Χρήστης', name), el('label', {}, 'Κωδικός', pw), msg,
    el('button', { class: 'primary', type: 'submit' }, 'Σύνδεση'))));
}

// -- the book: the entries, a new one, corrected, cancelled -------------------------------------------------

async function bookPage(params, live) {
  const L = await getLists();
  const from = el('input', { type: 'date', name: 'from', value: params.get('from') || `${thisYear()}-01-01` });
  const to = el('input', { type: 'date', name: 'to', value: params.get('to') || today() });
  const kind = el('select', { name: 'kind' }, el('option', { value: '' }, 'Όλα'),
    el('option', { value: 'I' }, 'Έσοδα'), el('option', { value: 'E' }, 'Έξοδα'));
  kind.value = params.get('kind') || '';
  const status = el('select', { name: 'status' }, el('option', { value: 'A' }, 'Ενεργές'),
    el('option', { value: 'X' }, 'Ακυρωμένες'), el('option', { value: 'ALL' }, 'Όλες'));
  status.value = params.get('status') || 'A';
  const q = el('input', { name: 'q', placeholder: 'περιγραφή, αριθμός, συναλλασσόμενος', class: 'w20', value: params.get('q') || '' });
  const go = (ev) => {
    if (ev) ev.preventDefault();
    const s = new URLSearchParams({ from: from.value, to: to.value, kind: kind.value, status: status.value, q: q.value });
    location.hash = '#/book?' + s;
  };
  const formBox = el('div', { id: 'entry-form' });
  const out = el('div', { id: 'book' });
  if (!live()) return;            // (another page asked for meanwhile: it draws, not this one)
  show(el('h1', {}, 'Βιβλίο εσόδων–εξόδων'),
    el('form', { class: 'panel row', onsubmit: go },
      el('label', {}, 'Από', from), el('label', {}, 'Έως', to), el('label', {}, 'Είδος', kind),
      el('label', {}, 'Κατάσταση', status), el('label', {}, 'Αναζήτηση', q),
      el('button', { type: 'submit' }, 'Εμφάνιση'),
      may('EDIT') ? el('button', { type: 'button', class: 'primary', onclick: () => entryForm(formBox, L, null, load) }, 'Νέα εγγραφή') : null),
    formBox, out);
  async function load() {
    let rows;
    try {
      rows = await api('entries?' + new URLSearchParams({ from: from.value, to: to.value, kind: kind.value, status: status.value, q: q.value }));
    } catch (e) { fail(e); return; }
    const sum = (k, f) => rows.filter((r) => r.kind === k && r.status === 'A').reduce((a, r) => a + Number(r[f]), 0);
    out.replaceChildren(rows.length ? table(
      [['Α/Α', 'num'], ['Ημ/νία'], ['Είδος'], ['Παραστατικό'], ['Συναλλασσόμενος', 'hide-phone'], ['Κατηγορία'],
        ['Περιγραφή', 'hide-phone'], ['Καθαρό', 'num'], ['ΦΠΑ', 'num'], ['Σύνολο', 'num'], ['']],
      rows.map((r) => el('tr', { class: r.status === 'X' ? 'x' : null, 'data-id': r.id, title: r.status === 'X' ? 'Ακυρώθηκε: ' + (r.cancel_reason || '') : null },
        el('td', { class: 'num' }, r.book_no || ''), el('td', {}, day(r.entry_date)),
        el('td', {}, el('span', { class: 'tag ' + r.kind }, KIND[r.kind])),
        el('td', {}, [r.doc_type, r.doc_no].filter(Boolean).join(' ')), el('td', { class: 'hide-phone' }, r.partner || ''),
        el('td', {}, r.category), el('td', { class: 'hide-phone' }, r.descr || ''),
        num(r.net), num(r.vat), num(r.gross),
        el('td', { class: 'num' }, may('EDIT') && r.status === 'A' && r.closed !== 'Y' ? [
          el('button', { type: 'button', onclick: () => entryForm(formBox, L, r, load) }, 'Διόρθωση'), ' ',
          el('button', { type: 'button', class: 'danger', onclick: () => cancel(r, load) }, 'Ακύρωση')]
          : r.closed === 'Y' ? el('span', { class: 'muted', title: 'Κλειστός μήνας' }, '🔒') : null))),
      [el('tr', { class: 'total' }, el('td', { colspan: 7 }, 'Έσοδα'), num(sum('I', 'net')), num(sum('I', 'vat')), num(sum('I', 'gross')), el('td')),
        el('tr', { class: 'total' }, el('td', { colspan: 7 }, 'Έξοδα'), num(sum('E', 'net')), num(sum('E', 'vat')), num(sum('E', 'gross')), el('td'))])
      : el('p', { class: 'muted' }, 'Καμία εγγραφή.'));
  }
  await load();
}

async function cancel(r, done) {
  const reason = prompt(`Ακύρωση της εγγραφής ${r.book_no || r.id} (${money(r.gross)} €). Ο λόγος:`);
  if (reason === null) return;
  try {
    await api(`entries/${r.id}/cancel`, { reason });
    toast('Ακυρώθηκε');
    await done();
  } catch (e) { fail(e); }
}

// a new entry (r null) or one corrected; its VAT shown as computed, the document's own if different
function entryForm(box, L, r, done) {
  const cats = L.categories.filter((c) => c.active === 'Y' || (r && c.id === r.category_id));
  const category = el('select', { name: 'category_id', required: true },
    el('optgroup', { label: 'Έσοδα' }, options(cats.filter((c) => c.kind === 'I'), 'id', (c) => c.name)),
    el('optgroup', { label: 'Έξοδα' }, options(cats.filter((c) => c.kind === 'E'), 'id', (c) => c.name)));
  const date = el('input', { type: 'date', name: 'entry_date', required: true, value: r ? r.entry_date : today() });
  const net = el('input', { type: 'number', step: '0.01', name: 'net', required: true, class: 'w9', value: r ? r.net : '' });
  const vatCode = el('select', { name: 'vat_code' }, options(L.vat, 'code', (v) => v.descr));
  const vat = el('input', { type: 'number', step: '0.01', name: 'vat', class: 'w9', placeholder: 'αυτόματα', value: r ? r.vat : '' });
  const gross = el('output', { class: 'num' });
  const docType = el('select', { name: 'doc_type' }, options(L.doc_types, 'code', (d) => `${d.code} – ${d.descr}`));
  const docNo = el('input', { name: 'doc_no', class: 'w9', value: r ? r.doc_no : '' });
  const partner = el('select', { name: 'partner_id' },
    options(L.partners.filter((p) => p.active === 'Y' || (r && p.id === r.partner_id)), 'id', (p) => p.name + (p.afm ? ` (${p.afm})` : ''), '—'));
  const descr = el('input', { name: 'descr', class: 'w20', value: r ? r.descr : '' });
  const paid = el('select', { name: 'paid_by' }, Object.entries(PAID).map(([k, t]) => el('option', { value: k }, t)));
  if (r) {
    category.value = String(r.category_id); vatCode.value = r.vat_code; docType.value = r.doc_type;
    partner.value = r.partner_id ? String(r.partner_id) : ''; paid.value = r.paid_by;
  } else {
    docType.value = 'ΛΟΙΠ';
  }
  const rate = () => Number((L.vat.find((v) => v.code === vatCode.value) || { rate: 0 }).rate);
  // a VAT as computed: left empty, computed again when the net changes; only a document's own VAT kept
  if (r && Math.abs(Number(r.vat) - Math.round(Number(r.net) * rate()) / 100) < 0.005) vat.value = '';
  const calc = () => {
    const n = Number(net.value || 0);
    const v = vat.value === '' ? Math.round(n * rate()) / 100 : Number(vat.value);
    gross.textContent = 'Σύνολο ' + money(n + v) + ' €' + (vat.value === '' ? ` (ΦΠΑ ${money(v)})` : '');
  };
  category.addEventListener('change', () => {
    const c = L.categories.find((x) => String(x.id) === category.value);
    if (c && c.vat_code && !r) { vatCode.value = c.vat_code; vat.value = ''; }
    calc();
  });
  if (!r) category.dispatchEvent(new Event('change'));
  for (const i of [net, vat, vatCode]) i.addEventListener('input', calc);
  calc();
  box.replaceChildren(el('form', {
    class: 'panel', id: 'entry',
    onsubmit: async (ev) => {
      ev.preventDefault();
      const body = {
        category_id: Number(category.value), entry_date: date.value, net: net.value, vat_code: vatCode.value,
        vat: vat.value === '' ? null : vat.value, doc_type: docType.value, doc_no: docNo.value || null,
        partner_id: partner.value ? Number(partner.value) : null, descr: descr.value || null, paid_by: paid.value,
      };
      try {
        const e = await api(r ? `entries/${r.id}` : 'entries', body);
        toast(r ? 'Διορθώθηκε' : `Καταχωρίστηκε (Α/Α ${e.book_no})`);
        box.replaceChildren();
        await done();
      } catch (e) { fail(e); }
    },
  }, el('h2', {}, r ? `Διόρθωση της εγγραφής ${r.book_no}` : 'Νέα εγγραφή'),
  el('div', { class: 'row' }, el('label', {}, 'Κατηγορία', category), el('label', {}, 'Ημερομηνία', date),
    el('label', {}, 'Καθαρό', net), el('label', {}, 'Συντελεστής', vatCode), el('label', {}, 'ΦΠΑ (του παραστατικού)', vat), gross),
  el('div', { class: 'row' }, el('label', {}, 'Παραστατικό', docType), el('label', {}, 'Αριθμός', docNo),
    el('label', {}, 'Συναλλασσόμενος', partner), el('label', {}, 'Πληρωμή', paid), el('label', {}, 'Περιγραφή', descr)),
  el('p', { class: 'row' }, el('button', { class: 'primary', type: 'submit' }, r ? 'Αποθήκευση' : 'Καταχώριση'),
    el('button', { type: 'button', onclick: () => box.replaceChildren() }, 'Άκυρο'))));
  category.focus();
}

// -- the reports of a year -----------------------------------------------------------------------------------

async function reportsPage(params, live) {
  const year = Number(params.get('year')) || thisYear();
  let r;
  try { r = await api('reports?year=' + year); } catch (e) { fail(e); return; }
  const pick = el('input', { type: 'number', name: 'year', class: 'w6', min: 2000, max: 2100, value: year });
  const res = r.result || { income: 0, expenses: 0, result: 0 };
  const due = r.vat.reduce((a, v) => a + Number(v.due), 0);
  const quarters = [1, 2, 3, 4].map((qn) => {
    const m = r.vat.filter((v) => v.quarter === qn);
    return m.length ? { q: qn, out: m.reduce((a, v) => a + Number(v.vat_out), 0), in: m.reduce((a, v) => a + Number(v.vat_in), 0) } : null;
  }).filter(Boolean);
  if (!live()) return;            // (another page asked for meanwhile: it draws, not this one)
  show(el('h1', {}, 'Αναφορές ' + year),
    el('form', { class: 'row panel', onsubmit: (ev) => { ev.preventDefault(); location.hash = '#/reports?year=' + pick.value; } },
      el('label', {}, 'Έτος', pick), el('button', { type: 'submit' }, 'Εμφάνιση')),
    el('div', { class: 'figs', id: 'figs' },
      el('div', { class: 'fig' }, 'Έσοδα', el('b', {}, money(res.income) + ' €')),
      el('div', { class: 'fig' }, 'Έξοδα', el('b', {}, money(res.expenses) + ' €')),
      el('div', { class: 'fig' }, 'Αποτέλεσμα', el('b', { class: Number(res.result) < 0 ? 'neg' : 'pos' }, money(res.result) + ' €')),
      el('div', { class: 'fig' }, 'ΦΠΑ προς απόδοση', el('b', {}, money(due) + ' €'))),
    el('section', { class: 'panel' }, el('h2', {}, 'Ανά μήνα'), r.months.length ? table(
      [['Μήνας'], ['Έσοδα', 'num'], ['ΦΠΑ εσόδων', 'num hide-phone'], ['Έξοδα', 'num'], ['ΦΠΑ εξόδων', 'num hide-phone'], ['Αποτέλεσμα', 'num'], ['Εγγραφές', 'num hide-phone']],
      r.months.map((m) => el('tr', {}, el('td', {}, MONTHS[m.month - 1]), num(m.income_net), num(m.income_vat, 'hide-phone'),
        num(m.expense_net), num(m.expense_vat, 'hide-phone'), signed(m.result), el('td', { class: 'num hide-phone' }, m.entries))))
      : el('p', { class: 'muted' }, 'Καμία εγγραφή.')),
    el('section', { class: 'panel', id: 'vat' }, el('h2', {}, 'ΦΠΑ'), r.vat.length ? [
      table([['Μήνας'], ['Εκροές (έσοδα)', 'num'], ['Εισροές (έξοδα)', 'num'], ['Προς απόδοση', 'num']],
        r.vat.map((v) => el('tr', {}, el('td', {}, MONTHS[v.month - 1]), num(v.vat_out), num(v.vat_in), signed(v.due))),
        quarters.map((x) => el('tr', { class: 'total' }, el('td', {}, `${x.q}ο τρίμηνο`), num(x.out), num(x.in), signed(x.out - x.in)))),
      el('p', { class: 'muted' }, 'Αρνητικό: πιστωτικό υπόλοιπο, μεταφέρεται στην επόμενη περίοδο.'),
      el('h2', {}, 'Ανά συντελεστή'),
      table([['Μήνας'], ['Είδος'], ['Συντελεστής', 'num'], ['Καθαρό', 'num'], ['ΦΠΑ', 'num']],
        r.vat_rates.map((v) => el('tr', {}, el('td', {}, MONTHS[v.month - 1]), el('td', {}, KIND[v.kind]),
          el('td', { class: 'num' }, v.rate + '%'), num(v.net), num(v.vat))))]
      : el('p', { class: 'muted' }, 'Καμία εγγραφή.')),
    el('section', { class: 'panel' }, el('h2', {}, 'Ανά κατηγορία (για τον λογιστή)'), r.categories.length ? table(
      [['Είδος'], ['Κατηγορία'], ['Κωδ. Ε3'], ['Καθαρό', 'num'], ['ΦΠΑ', 'num'], ['Σύνολο', 'num'], ['Εγγραφές', 'num hide-phone']],
      r.categories.map((c) => el('tr', {}, el('td', {}, el('span', { class: 'tag ' + c.kind }, KIND[c.kind])), el('td', {}, c.category),
        el('td', {}, c.e3_code || el('span', { class: 'muted' }, '—')), num(c.net), num(c.vat), num(c.gross),
        el('td', { class: 'num hide-phone' }, c.entries))))
      : el('p', { class: 'muted' }, 'Καμία εγγραφή.')));
}

// -- the months: closed or open ------------------------------------------------------------------------------

async function periodsPage(params, live) {
  const year = Number(params.get('year')) || thisYear();
  const pick = el('input', { type: 'number', name: 'year', class: 'w6', min: 2000, max: 2100, value: year });
  const out = el('div', { id: 'periods' });
  if (!live()) return;            // (another page asked for meanwhile: it draws, not this one)
  show(el('h1', {}, 'Μήνες ' + year),
    el('p', { class: 'muted' }, 'Σε κλειστό μήνα δεν γράφεται, δεν διορθώνεται και δεν ακυρώνεται τίποτα. Κλείνει όταν υποβληθεί ο ΦΠΑ της περιόδου.'),
    el('form', { class: 'row panel', onsubmit: (ev) => { ev.preventDefault(); location.hash = '#/periods?year=' + pick.value; } },
      el('label', {}, 'Έτος', pick), el('button', { type: 'submit' }, 'Εμφάνιση')), out);
  async function load() {
    let rows;
    try { rows = await api('periods?year=' + year); } catch (e) { fail(e); return; }
    out.replaceChildren(table([['Μήνας'], ['Εγγραφές', 'num'], ['ΦΠΑ προς απόδοση', 'num'], ['Κατάσταση'], ['']],
      rows.map((m) => el('tr', { 'data-month': m.month }, el('td', {}, MONTHS[m.month - 1]), el('td', { class: 'num' }, m.entries),
        signed(m.vat_due), el('td', {}, m.closed === 'Y' ? `🔒 Κλειστός (${day(m.closed_at)} ${m.closed_by || ''})` : 'Ανοιχτός'),
        el('td', { class: 'num' }, may('ADMIN') ? el('button', {
          type: 'button', class: m.closed === 'Y' ? 'danger' : null,
          onclick: async () => {
            const act = m.closed === 'Y' ? 'open' : 'close';
            if (act === 'open' && !confirm(`Άνοιγμα ξανά του ${MONTHS[m.month - 1]} ${year}; Μόνο για διόρθωση (π.χ. τροποποιητική).`)) return;
            try { await api(`periods/${year}/${m.month}/${act}`, {}); toast(act === 'close' ? 'Έκλεισε' : 'Άνοιξε'); await load(); } catch (e) { fail(e); }
          },
        }, m.closed === 'Y' ? 'Άνοιγμα' : 'Κλείσιμο') : null)))));
  }
  await load();
}

// -- partners, categories, users -----------------------------------------------------------------------------

async function partnersPage(params, live) {
  const out = el('div', { id: 'partners' });
  const name = el('input', { name: 'name', class: 'w20', required: true });
  const afm = el('input', { name: 'afm', class: 'w9', inputmode: 'numeric', maxlength: 9 });
  const iban = el('input', { name: 'iban', class: 'w20' });
  if (!live()) return;            // (another page asked for meanwhile: it draws, not this one)
  show(el('h1', {}, 'Συναλλασσόμενοι'),
    may('EDIT') ? el('form', {
      class: 'panel row',
      onsubmit: async (ev) => {
        ev.preventDefault();
        try { await api('partners', { name: name.value, afm: afm.value || null, iban: iban.value || null }); name.value = afm.value = iban.value = ''; toast('Προστέθηκε'); await getLists(true); await load(); } catch (e) { fail(e); }
      },
    }, el('label', {}, 'Όνομα', name), el('label', {}, 'ΑΦΜ', afm), el('label', {}, 'IBAN', iban), el('button', { class: 'primary', type: 'submit' }, 'Προσθήκη')) : null,
    out);
  async function load() {
    let rows;
    try { rows = await api('partners'); } catch (e) { fail(e); return; }
    out.replaceChildren(table([['Όνομα'], ['ΑΦΜ'], ['IBAN', 'hide-phone'], ['Εγγραφές', 'num'], ['Ενεργός'], ['']],
      rows.map((p) => el('tr', {}, el('td', {}, p.name), el('td', {}, p.afm || ''), el('td', { class: 'hide-phone' }, p.iban || ''),
        el('td', { class: 'num' }, p.entries), el('td', {}, p.active === 'Y' ? 'Ναι' : 'Όχι'),
        el('td', { class: 'num' }, may('EDIT') ? el('button', {
          type: 'button',
          onclick: async () => {
            try { await api('partners/' + p.id, { name: p.name, afm: p.afm, iban: p.iban, active: p.active === 'Y' ? 'N' : 'Y' }); await getLists(true); await load(); } catch (e) { fail(e); }
          },
        }, p.active === 'Y' ? 'Απενεργοποίηση' : 'Ενεργοποίηση') : null)))));
  }
  await load();
}

async function categoriesPage(params, live) {
  const L = await getLists();
  const out = el('div', { id: 'categories' });
  const kind = el('select', { name: 'kind' }, el('option', { value: 'E' }, 'Έξοδο'), el('option', { value: 'I' }, 'Έσοδο'));
  const name = el('input', { name: 'name', class: 'w20', required: true });
  const vat = el('select', { name: 'vat_code' }, options(L.vat, 'code', (v) => v.descr, '—'));
  const e3 = el('input', { name: 'e3_code', class: 'w6' });
  if (!live()) return;            // (another page asked for meanwhile: it draws, not this one)
  show(el('h1', {}, 'Κατηγορίες'),
    el('p', { class: 'muted' }, 'Ο κωδικός Ε3 είναι η γραμμή του εντύπου όπου πάνε τα σύνολα της κατηγορίας: τον ορίζει ο λογιστής.'),
    may('ADMIN') ? el('form', {
      class: 'panel row',
      onsubmit: async (ev) => {
        ev.preventDefault();
        try { await api('categories', { kind: kind.value, name: name.value, vat_code: vat.value || null, e3_code: e3.value || null }); name.value = e3.value = ''; toast('Προστέθηκε'); await getLists(true); await load(); } catch (e) { fail(e); }
      },
    }, el('label', {}, 'Είδος', kind), el('label', {}, 'Όνομα', name), el('label', {}, 'ΦΠΑ', vat), el('label', {}, 'Κωδ. Ε3', e3),
    el('button', { class: 'primary', type: 'submit' }, 'Προσθήκη')) : null, out);
  async function load() {
    let rows;
    try { rows = await api('categories'); } catch (e) { fail(e); return; }
    out.replaceChildren(table([['Είδος'], ['Όνομα'], ['ΦΠΑ'], ['Κωδ. Ε3'], ['Εγγραφές', 'num'], ['Ενεργή'], ['']],
      rows.map((c) => {
        const code = el('input', { class: 'w6', value: c.e3_code || '', 'aria-label': 'Ε3 ' + c.name, disabled: !may('ADMIN') });
        const save = (active) => api('categories/' + c.id, { name: c.name, vat_code: c.vat_code, e3_code: code.value || null, active })
          .then(() => getLists(true)).then(() => { toast('Αποθηκεύτηκε'); return load(); }).catch(fail);
        if (may('ADMIN')) code.addEventListener('change', () => save(c.active));
        return el('tr', {}, el('td', {}, el('span', { class: 'tag ' + c.kind }, KIND[c.kind])), el('td', {}, c.name),
          el('td', {}, c.vat_code ? c.vat_code + '%' : '—'), el('td', {}, code), el('td', { class: 'num' }, c.entries),
          el('td', {}, c.active === 'Y' ? 'Ναι' : 'Όχι'),
          el('td', { class: 'num' }, may('ADMIN') ? el('button', { type: 'button', onclick: () => save(c.active === 'Y' ? 'N' : 'Y') },
            c.active === 'Y' ? 'Απενεργοποίηση' : 'Ενεργοποίηση') : null));
      })));
  }
  await load();
}

async function usersPage(params, live) {
  const out = el('div', { id: 'users' });
  const name = el('input', { name: 'username', class: 'w9', required: true });
  const full = el('input', { name: 'full_name', class: 'w14' });
  const role = el('select', { name: 'role' }, ROLES.map((r) => el('option', { value: r }, r)));
  if (!live()) return;            // (another page asked for meanwhile: it draws, not this one)
  show(el('h1', {}, 'Χρήστες'),
    el('p', { class: 'muted' }, 'Οι χρήστες είναι του bank, με τον κωδικό του bank. Εδώ ορίζεται ποιοι μπαίνουν στα έσοδα-έξοδα και τι κάνει ο καθένας: VIEW βλέπει, EDIT γράφει εγγραφές και συναλλασσόμενους, ADMIN και κατηγορίες, μήνες, χρήστες.'),
    el('form', {
      class: 'panel row',
      onsubmit: async (ev) => {
        ev.preventDefault();
        try { await api('users', { username: name.value, full_name: full.value || null, role: role.value, active: 'Y' }); name.value = full.value = ''; toast('Αποθηκεύτηκε'); await load(); } catch (e) { fail(e); }
      },
    }, el('label', {}, 'Χρήστης του bank', name), el('label', {}, 'Όνομα', full), el('label', {}, 'Ρόλος', role),
    el('button', { class: 'primary', type: 'submit' }, 'Προσθήκη / αλλαγή')), out);
  async function load() {
    let rows;
    try { rows = await api('users'); } catch (e) { fail(e); return; }
    out.replaceChildren(table([['Χρήστης'], ['Όνομα'], ['Ρόλος'], ['Ενεργός'], ['Τελευταία σύνδεση', 'hide-phone'], ['']],
      rows.map((u) => el('tr', {}, el('td', {}, u.username), el('td', {}, u.full_name || ''), el('td', {}, u.role),
        el('td', {}, u.active === 'Y' ? 'Ναι' : 'Όχι'), el('td', { class: 'hide-phone' }, day(u.last_login)),
        el('td', { class: 'num' }, el('button', {
          type: 'button',
          onclick: async () => {
            try { await api('users', { username: u.username, full_name: u.full_name, role: u.role, active: u.active === 'Y' ? 'N' : 'Y' }); await load(); } catch (e) { fail(e); }
          },
        }, u.active === 'Y' ? 'Απενεργοποίηση' : 'Ενεργοποίηση'))))));
  }
  await load();
}

// -- the bank: its moves, matched ----------------------------------------------------------------------------

const MOVE = { N: 'Προς αντιστοίχιση', E: 'Εγγραφή', A: 'Αυτόματα', X: 'Όχι για το βιβλίο' };

async function bankPage(params, live) {
  const L = await getLists();
  const status = el('select', { name: 'status' }, [...Object.entries(MOVE), ['ALL', 'Όλες']].map(([k, t]) => el('option', { value: k }, t)));
  status.value = params.get('status') || 'N';
  const from = el('input', { type: 'date', name: 'from', value: params.get('from') || '' });
  const to = el('input', { type: 'date', name: 'to', value: params.get('to') || '' });
  const box = el('div', { id: 'move-form' });
  const out = el('div', { id: 'moves' });
  if (!live()) return;            // (another page asked for meanwhile: it draws, not this one)
  show(el('h1', {}, 'Κινήσεις τράπεζας'),
    el('p', { class: 'muted' }, 'Οι κινήσεις των λογαριασμών της επιχείρησης. Δεν γίνονται εγγραφές μόνες τους, γιατί τα Ζ και η μισθοδοσία μπαίνουν ήδη από τις συνδέσεις. Κάθε κίνηση: εγγραφή, σύνδεση με εγγραφή που υπάρχει, ή «όχι για το βιβλίο». Οι προμήθειες της τράπεζας γίνονται εγγραφές αυτόματα.'),
    el('form', {
      class: 'row panel',
      onsubmit: (ev) => { ev.preventDefault(); location.hash = '#/bank?' + new URLSearchParams({ status: status.value, from: from.value, to: to.value }); },
    }, el('label', {}, 'Κατάσταση', status), el('label', {}, 'Από', from), el('label', {}, 'Έως', to),
    el('button', { type: 'submit' }, 'Εμφάνιση')), box, out);
  async function load() {
    let rows;
    const q = { status: status.value };
    if (from.value) q.from = from.value;
    if (to.value) q.to = to.value;
    try { rows = await api('bank/moves?' + new URLSearchParams(q)); } catch (e) { fail(e); return; }
    out.replaceChildren(rows.length ? table(
      [['Ημ/νία'], ['Λογαριασμός', 'hide-phone'], ['Περιγραφή'], ['Ποσό', 'num'], ['Κατάσταση'], ['Εγγραφή / σημείωση', 'hide-phone'], ['']],
      rows.map((m) => el('tr', { 'data-id': m.id },
        el('td', {}, day(m.book_date)), el('td', { class: 'hide-phone' }, m.account),
        el('td', {}, m.descr || ''), num(m.amount, Number(m.amount) < 0 ? 'neg' : 'pos'),
        el('td', {}, el('span', { class: 'tag m' + m.status }, MOVE[m.status])),
        el('td', { class: 'hide-phone' }, m.entry_id ? [day(m.entry_date), m.doc_type, m.doc_no, m.category, m.entry_status === 'X' ? '(ακυρωμένη)' : null].filter(Boolean).join(' · ') : m.note || ''),
        el('td', { class: 'num' }, !may('EDIT') ? null : m.status === 'N' ? [
          el('button', { type: 'button', class: 'primary', onclick: () => moveEntry(box, L, m, load) }, 'Εγγραφή'), ' ',
          el('button', { type: 'button', onclick: () => moveLink(box, m, load) }, 'Σύνδεση'), ' ',
          el('button', { type: 'button', onclick: () => moveIgnore(m, load) }, 'Όχι για το βιβλίο')]
          : el('button', { type: 'button', onclick: () => moveAct(m, 'reopen', {}, 'Ξανά προς αντιστοίχιση', load) }, 'Επαναφορά')))))
      : el('p', { class: 'muted' }, 'Καμία κίνηση.'));
  }
  await load();
}

async function moveAct(m, what, body, said, done) {
  try { await api(`bank/moves/${m.id}/${what}`, body); toast(said); await done(); } catch (e) { fail(e); }
}

function moveIgnore(m, done) {
  const note = prompt(`Η κίνηση ${money(m.amount)} € (${m.descr || ''}) δεν είναι για το βιβλίο. Γιατί (π.χ. κατάθεση των μετρητών ενός Ζ);`);
  if (note !== null) moveAct(m, 'ignore', { note }, 'Σημειώθηκε', done);
}

// an entry made from a move: its amount the gross; money in an income, out an expense (or the credit of one)
function moveEntry(box, L, m, done) {
  const kind = Number(m.amount) > 0 ? 'I' : 'E';
  const cats = L.categories.filter((c) => c.active === 'Y');
  const category = el('select', { name: 'category_id', required: true },
    el('optgroup', { label: kind === 'I' ? 'Έσοδα' : 'Έξοδα' }, options(cats.filter((c) => c.kind === kind), 'id', (c) => c.name)),
    el('optgroup', { label: kind === 'I' ? 'Έξοδα (επιστροφή)' : 'Έσοδα (επιστροφή)' }, options(cats.filter((c) => c.kind !== kind), 'id', (c) => c.name)));
  const vatCode = el('select', { name: 'vat_code' }, options(L.vat, 'code', (v) => v.descr));
  const docType = el('select', { name: 'doc_type' }, options(L.doc_types, 'code', (d) => `${d.code} – ${d.descr}`));
  docType.value = 'ΤΡΑΠ';
  const docNo = el('input', { name: 'doc_no', class: 'w9' });
  const partner = el('select', { name: 'partner_id' }, options(L.partners.filter((p) => p.active === 'Y'), 'id', (p) => p.name, '—'));
  const descr = el('input', { name: 'descr', class: 'w20', value: m.descr || '' });
  const pick = () => {
    const c = L.categories.find((x) => String(x.id) === category.value);
    if (c && c.vat_code) vatCode.value = c.vat_code;
  };
  category.addEventListener('change', pick);
  pick();
  box.replaceChildren(el('form', {
    class: 'panel', id: 'move-entry',
    onsubmit: async (ev) => {
      ev.preventDefault();
      try {
        await api(`bank/moves/${m.id}/entry`, {
          category_id: Number(category.value), vat_code: vatCode.value, doc_type: docType.value, doc_no: docNo.value || null,
          partner_id: partner.value ? Number(partner.value) : null, descr: descr.value || null,
        });
        toast('Έγινε εγγραφή');
        box.replaceChildren();
        await done();
      } catch (e) { fail(e); }
    },
  }, el('h2', {}, `Εγγραφή από την κίνηση ${day(m.book_date)}: ${money(m.amount)} €`),
  el('p', { class: 'muted' }, 'Το ποσό της κίνησης είναι το σύνολο· το καθαρό και ο ΦΠΑ βγαίνουν από τον συντελεστή.'),
  el('div', { class: 'row' }, el('label', {}, 'Κατηγορία', category), el('label', {}, 'Συντελεστής', vatCode),
    el('label', {}, 'Παραστατικό', docType), el('label', {}, 'Αριθμός', docNo)),
  el('div', { class: 'row' }, el('label', {}, 'Συναλλασσόμενος', partner), el('label', {}, 'Περιγραφή', descr)),
  el('p', { class: 'row' }, el('button', { class: 'primary', type: 'submit' }, 'Εγγραφή'),
    el('button', { type: 'button', onclick: () => box.replaceChildren() }, 'Άκυρο'))));
}

// a move linked to an entry there is: those of its amount, two months around its day
async function moveLink(box, m, done) {
  const d = new Date(m.book_date + 'T12:00:00Z');
  const around = (k) => new Date(d.getTime() + k * 86400000).toISOString().slice(0, 10);
  let rows;
  try { rows = await api('entries?' + new URLSearchParams({ from: around(-62), to: around(62) })); } catch (e) { fail(e); return; }
  const amount = Math.abs(Number(m.amount));
  const fits = rows.filter((r) => Math.abs(Math.abs(Number(r.gross)) - amount) < 0.005);
  const pick = el('select', { name: 'entry_id', required: true }, (fits.length ? fits : rows).map((r) => el('option', { value: String(r.id) },
    `${day(r.entry_date)} · ${KIND[r.kind]} · ${[r.doc_type, r.doc_no].filter(Boolean).join(' ')} · ${r.category} · ${money(r.gross)} €`)));
  box.replaceChildren(el('form', {
    class: 'panel', id: 'move-link',
    onsubmit: async (ev) => {
      ev.preventDefault();
      try { await api(`bank/moves/${m.id}/link`, { entry_id: Number(pick.value) }); toast('Συνδέθηκε'); box.replaceChildren(); await done(); } catch (e) { fail(e); }
    },
  }, el('h2', {}, `Σύνδεση της κίνησης ${day(m.book_date)}: ${money(m.amount)} €`),
  el('p', { class: 'muted' }, fits.length ? 'Οι εγγραφές με το ίδιο σύνολο, δύο μήνες γύρω από την ημερομηνία της.' : 'Καμία εγγραφή με το ίδιο σύνολο· όλες των δύο μηνών γύρω της.'),
  rows.length ? el('label', {}, 'Εγγραφή', pick) : el('p', {}, 'Καμία εγγραφή.'),
  el('p', { class: 'row' }, rows.length ? el('button', { class: 'primary', type: 'submit' }, 'Σύνδεση') : null,
    el('button', { type: 'button', onclick: () => box.replaceChildren() }, 'Άκυρο'))));
}

// -- the links: what comes from the other systems --------------------------------------------------------------

const LINKS = { MM: 'Ζ του mini-market', PY: 'Μισθοδοσία', BK: 'Κινήσεις τράπεζας', RV: 'Εισπράξεις ραντεβού' };

async function linksPage(params, live) {
  const L = await getLists();
  let s;
  try { s = await api('link'); } catch (e) { fail(e); return; }
  if (!live()) return;            // (another page asked for meanwhile: it draws, not this one)
  const out = el('div', { id: 'links' });
  show(el('h1', {}, 'Συνδέσεις'), out);
  draw(s);
  function draw(st) {
    const set = st.settings;
    const fromD = el('input', { type: 'date', name: 'LINK_FROM', value: set.LINK_FROM || '' });
    const employer = el('input', { type: 'number', name: 'PY_EMPLOYER', class: 'w6', min: 1, value: set.PY_EMPLOYER || '' });
    const catSel = (name, kind) => {
      const x = el('select', { name }, options(L.categories.filter((c) => c.kind === kind && c.active === 'Y'), 'id', (c) => c.name));
      x.value = set[name] || '';
      return x;
    };
    const cz = catSel('LINK_CAT_Z', 'I');
    const cg = catSel('LINK_CAT_PY_GROSS', 'E');
    const ce = catSel('LINK_CAT_PY_EFKA', 'E');
    const cf = catSel('LINK_CAT_BANK_FEE', 'E');
    const cr = catSel('LINK_CAT_RV', 'I');
    const iban = el('input', { name: 'iban', class: 'w20', required: true, placeholder: 'GR..' });
    const aname = el('input', { name: 'name', class: 'w14', required: true });
    const run = async (code) => {
      try {
        const r = await api('link/run', code ? { code } : {});
        const said = r.ran.map((x) => `${LINKS[x.code]}: ` + (x.skipped ? (x.skipped === 'running' ? 'τρέχει ήδη' : 'δεν έχει ρυθμιστεί') : `${x.added} νέα` + (x.failed ? `, ${x.failed} λάθη` : '')));
        toast(said.join(' · '), r.ran.some((x) => x.failed || x.error));
        draw(r);
      } catch (e) { fail(e); }
    };
    const save = async (body, said) => { try { draw(await api('link/settings', body)); toast(said); } catch (e) { fail(e); } };
    out.replaceChildren(
      el('section', { class: 'panel' }, el('h2', {}, 'Από πού'),
        el('p', {}, 'Τράπεζα (μισθοδοσία, κινήσεις): ', st.where.bank ? el('b', {}, st.where.bank) : el('span', { class: 'neg' }, 'δεν έχει ρυθμιστεί')),
        el('p', {}, 'Mini-market (Ζ): ', st.where.mm ? el('b', {}, st.where.mm) : el('span', { class: 'neg' }, 'δεν έχει ρυθμιστεί')),
        el('p', {}, 'Ραντεβού (εισπράξεις): ', st.where.rv ? el('b', {}, st.where.rv) : el('span', { class: 'neg' }, 'δεν έχει ρυθμιστεί')),
        el('p', { class: 'muted' }, (st.where.minutes > 0 ? `Τρέχουν μόνες τους κάθε ${st.where.minutes} λεπτά. ` : 'Τρέχουν μόνο από εδώ. ')
          + `Φέρνουν από ${day(st.link_from)} και μετά (ή από μία εβδομάδα πριν από την τελευταία επιτυχία).`)),
      el('section', { class: 'panel' }, el('h2', {}, 'Τελευταίες εκτελέσεις'),
        table([['Σύνδεση'], ['Τελευταία', 'hide-phone'], ['Επιτυχία'], ['Νέα', 'num'], ['Λάθη', 'num'], ['Λάθος'], ['']],
          st.runs.map((r) => el('tr', { 'data-code': r.code }, el('td', {}, LINKS[r.code]), el('td', { class: 'hide-phone' }, day(r.last_run)),
            el('td', {}, day(r.last_ok)), el('td', { class: 'num' }, r.last_added ?? ''), el('td', { class: 'num' + (r.last_failed ? ' neg' : '') }, r.last_failed ?? ''),
            el('td', { class: 'neg' }, r.last_error || ''),
            el('td', { class: 'num' }, el('button', { type: 'button', onclick: () => run(r.code) }, r.running_since ? 'Τρέχει…' : 'Τώρα'))))),
        el('p', { class: 'row' }, el('button', { type: 'button', class: 'primary', onclick: () => run(null) }, 'Όλες τώρα'))),
      el('form', {
        class: 'panel', id: 'link-settings',
        onsubmit: (ev) => {
          ev.preventDefault();
          save({ LINK_FROM: fromD.value || null, PY_EMPLOYER: employer.value || null, LINK_CAT_Z: cz.value, LINK_CAT_PY_GROSS: cg.value,
            LINK_CAT_PY_EFKA: ce.value, LINK_CAT_BANK_FEE: cf.value, LINK_CAT_RV: cr.value }, 'Αποθηκεύτηκε');
        },
      }, el('h2', {}, 'Ρυθμίσεις'),
      el('div', { class: 'row' }, el('label', {}, 'Από', fromD), el('label', {}, 'Εργοδότης στη μισθοδοσία (αριθμός)', employer)),
      el('div', { class: 'row' }, el('label', {}, 'Ζ: κατηγορία', cz), el('label', {}, 'Μικτά μισθοδοσίας', cg),
        el('label', {}, 'Εισφορές εργοδότη', ce), el('label', {}, 'Προμήθειες τράπεζας', cf), el('label', {}, 'Εισπράξεις ραντεβού', cr)),
      el('p', { class: 'row' }, el('button', { class: 'primary', type: 'submit' }, 'Αποθήκευση'))),
      el('section', { class: 'panel' }, el('h2', {}, 'Λογαριασμοί της επιχείρησης'),
        st.accounts.length ? table([['IBAN'], ['Όνομα'], ['Στην τράπεζα', 'hide-phone'], ['Περιμένουν', 'num'], ['Ενεργός'], ['']],
          st.accounts.map((a) => el('tr', {}, el('td', {}, a.iban), el('td', {}, a.name),
            el('td', { class: 'hide-phone' }, a.bank_id ? '#' + a.bank_id : el('span', { class: 'muted' }, 'όχι ακόμα')),
            el('td', { class: 'num' }, a.waiting ? el('a', { href: '#/bank?status=N' }, String(a.waiting)) : '0'),
            el('td', {}, a.active === 'Y' ? 'Ναι' : 'Όχι'),
            el('td', { class: 'num' }, el('button', {
              type: 'button',
              onclick: async () => { try { draw(await api('link/accounts', { id: a.id, iban: a.iban, name: a.name, active: a.active === 'Y' ? 'N' : 'Y' })); } catch (e) { fail(e); } },
            }, a.active === 'Y' ? 'Απενεργοποίηση' : 'Ενεργοποίηση')))))
          : el('p', { class: 'muted' }, 'Κανένας ακόμα.'),
        el('form', {
          class: 'row', id: 'link-account',
          onsubmit: async (ev) => {
            ev.preventDefault();
            try { draw(await api('link/accounts', { iban: iban.value, name: aname.value })); toast('Προστέθηκε'); } catch (e) { fail(e); }
          },
        }, el('label', {}, 'IBAN', iban), el('label', {}, 'Όνομα', aname), el('button', { class: 'primary', type: 'submit' }, 'Προσθήκη'))));
  }
}

// -- the routes ----------------------------------------------------------------------------------------------

const PAGES = { book: bookPage, reports: reportsPage, periods: periodsPage, partners: partnersPage, categories: categoriesPage, bank: bankPage, links: linksPage, users: usersPage };

let routeGen = 0;
async function route() {
  const gen = ++routeGen;
  const hash = location.hash || '#/book';
  frame(hash);
  if (!session) { loginPage(); return; }
  const [path, qs] = hash.slice(2).split('?');
  const page = PAGES[path.split('/')[0]];
  if (!page) { location.hash = '#/book'; return; }
  try { await page(new URLSearchParams(qs || ''), () => gen === routeGen); } catch (e) { fail(e); }
}

$('#logout').addEventListener('click', () => logout(true));
window.addEventListener('hashchange', route);
route();
