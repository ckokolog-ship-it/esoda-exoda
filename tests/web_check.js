// web_check.js -- the pages of ee-api in a real browser (Chromium, Playwright), from tests/test_web.py: the jar
// of test_api.py, its little bank and its users tst_ed (EDIT), tst_vw (VIEW), tst_adm (ADMIN).
const { chromium } = require('playwright');

const { BASE, YEAR, XSS, SHOTS } = process.env;
const PW = JSON.parse(process.env.PWS);
let failed = 0;
function ok(cond, what) {
  console.log((cond ? 'ok   ' : 'FAIL ') + what);
  if (!cond) failed += 1;
}

// nothing of "null", "undefined" or "false" left in the page as text
async function noStray(page, what) {
  const bad = await page.evaluate(() => {
    const w = document.createTreeWalker(document.querySelector('main'), NodeFilter.SHOW_TEXT);
    const out = [];
    for (let n = w.nextNode(); n; n = w.nextNode()) {
      if (['null', 'undefined', 'false'].includes(n.textContent.trim())) out.push(n.parentElement.tagName + ': ' + n.textContent);
    }
    return out;
  });
  ok(bad.length === 0, what + ': no stray null/undefined' + (bad.length ? ' ' + bad.join(', ') : ''));
}

async function login(page, user, pw) {
  await page.goto(BASE + '/web/index.html#/login');
  await page.waitForSelector('input[name=username]');
  await page.fill('input[name=username]', user);
  await page.fill('input[name=password]', pw);
  await page.click('button[type=submit]');
}

let page = null;
(async () => {
  const browser = await chromium.launch();
  const errors = [];
  async function newPage(phone) {
    const ctx = await browser.newContext(phone ? { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }
      : { viewport: { width: 1280, height: 900 } });
    const page = await ctx.newPage();
    page.on('pageerror', (e) => errors.push(String(e)));
    page.on('console', (m) => { if (m.type() === 'error' && !/status of 40[0-9]/.test(m.text())) errors.push(m.text()); });
    page.on('dialog', (d) => d.accept('Λάθος από τη σελίδα'));
    return page;
  }

  // a wrong password: the words of the bank, no session
  page = await newPage(false);
  await login(page, 'tst_ed', 'wrong');
  await page.waitForSelector('main [role=alert]:not(:empty)');
  ok(!(await page.isVisible('#top')), 'a wrong password: no menu');

  // EDIT: in, the book; a new entry with its VAT computed in the form
  await login(page, 'tst_ed', PW.tst_ed);
  await page.waitForSelector('#nav a');
  const menu = await page.$$eval('#nav a', (a) => a.map((x) => x.textContent));
  ok(menu.includes('Βιβλίο') && !menu.includes('Χρήστες'), 'EDIT: the menu without the users');
  await page.goto(`${BASE}/web/index.html#/book?from=${YEAR}-01-01&to=${YEAR}-12-31`);
  await page.click('button:has-text("Νέα εγγραφή")');
  await page.waitForSelector('#entry');
  await page.selectOption('#entry select[name=category_id]', { label: 'Πωλήσεις εμπορευμάτων' });
  await page.fill('#entry input[name=entry_date]', `${YEAR}-04-15`);
  await page.fill('#entry input[name=net]', '200');
  ok((await page.textContent('#entry')).includes('Σύνολο 248,00 €'), 'the form: 24% computed, 248,00');
  await page.fill('#entry input[name=doc_no]', 'W-1');
  await page.fill('#entry input[name=descr]', XSS);
  await page.click('#entry button[type=submit]');
  await page.waitForSelector('#toast.on');
  ok((await page.textContent('#toast')).startsWith('Καταχωρίστηκε'), 'saved: ' + (await page.textContent('#toast')));
  await page.waitForSelector('tr:has-text("W-1")');
  ok(await page.evaluate(() => window.__xss === undefined), 'the description shown as text, not run');
  await noStray(page, 'the book');
  if (SHOTS) await page.screenshot({ path: SHOTS + '/book.png', fullPage: true });

  // corrected: 300 net; then cancelled with its reason (the prompt)
  await page.click('tr:has-text("W-1") button:has-text("Διόρθωση")');
  await page.waitForSelector('#entry h2:has-text("Διόρθωση")');
  await page.fill('#entry input[name=net]', '300');
  await page.click('#entry button[type=submit]');
  await page.waitForSelector('tr:has-text("W-1"):has-text("372,00")');
  ok(true, 'corrected: 372,00');
  // the reports of the year: the figures
  await page.goto(`${BASE}/web/index.html#/reports?year=${YEAR}`);
  await page.waitForSelector('#figs');
  ok((await page.textContent('#figs')).includes('Έσοδα'), 'the reports: the figures');
  await noStray(page, 'the reports');
  await page.goto(`${BASE}/web/index.html#/book?from=${YEAR}-01-01&to=${YEAR}-12-31`);
  await page.click('tr:has-text("W-1") button:has-text("Ακύρωση")');
  await page.waitForSelector('#toast.on:has-text("Ακυρώθηκε")');
  await page.waitForFunction(() => !document.querySelector('main').textContent.includes('W-1'));
  ok(true, 'cancelled: out of the active ones');

  // VIEW, on a phone: no new entry, no buttons of change; the page not wider than the phone
  page = await newPage(true);
  await login(page, 'tst_vw', PW.tst_vw);
  await page.waitForSelector('#nav a');
  await page.goto(`${BASE}/web/index.html#/book?from=${YEAR}-01-01&to=${YEAR}-12-31&status=ALL`);
  await page.waitForSelector('main h1');
  await page.waitForTimeout(300);
  ok(!(await page.$('button:has-text("Νέα εγγραφή")')) && !(await page.$('button:has-text("Διόρθωση")')), 'VIEW: nothing to change');
  ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), 'the phone: no sideways scroll');
  if (SHOTS) await page.screenshot({ path: SHOTS + '/phone.png' });

  // ADMIN: the users and the months
  page = await newPage(false);
  await login(page, 'tst_adm', PW.tst_adm);
  await page.waitForSelector('#nav a:has-text("Χρήστες")');
  await page.goto(BASE + '/web/index.html#/users');
  await page.waitForSelector('main tr:has-text("tst_vw")');
  ok(true, 'ADMIN: the users');
  await noStray(page, 'the users');
  await page.goto(`${BASE}/web/index.html#/periods?year=${YEAR}`);
  await page.waitForSelector('main h1:has-text("Μήνες")');
  await noStray(page, 'the months');
  await page.click('#logout');
  await page.waitForSelector('input[name=username]');
  ok(true, 'logged out');

  ok(errors.length === 0, 'no errors in the pages' + (errors.length ? ': ' + errors.join(' | ') : ''));
  await browser.close();
  console.log(failed ? `${failed} FAILED` : 'ALL OK');
  process.exit(failed ? 1 : 0);
})().catch(async (e) => {
  console.log('FAIL ' + e);
  if (page && SHOTS) await page.screenshot({ path: SHOTS + '/failed.png', fullPage: true }).catch(() => {});
  if (page) console.log((await page.textContent('main').catch(() => '')).slice(0, 1500));
  process.exit(1);
});
