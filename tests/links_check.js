// links_check.js -- the pages of the links and of the moves of the bank in a real browser (from test_link_api.py):
// an ADMIN runs the links from the page, sees a new move of the bank waiting, makes an entry of it, sets another
// aside; nothing of "null" in the pages, no errors.
const { chromium } = require('playwright');

const { BASE, PW_ADM, SHOTS } = process.env;
let failed = 0;
function ok(cond, what) {
  console.log((cond ? 'ok   ' : 'FAIL ') + what);
  if (!cond) failed += 1;
}
async function noStray(page, what) {
  const bad = await page.evaluate(() => {
    const w = document.createTreeWalker(document.querySelector('main'), NodeFilter.SHOW_TEXT);
    const out = [];
    for (let n = w.nextNode(); n; n = w.nextNode()) {
      if (['null', 'undefined', 'false', 'NaN'].includes(n.textContent.trim())) out.push(n.parentElement.tagName + ': ' + n.textContent);
    }
    return out;
  });
  ok(bad.length === 0, what + ': no stray null/undefined' + (bad.length ? ' ' + bad.join(', ') : ''));
}

let page = null;
(async () => {
  const browser = await chromium.launch();
  const errors = [];
  page = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error' && !/status of 40[0-9]/.test(m.text())) errors.push(m.text()); });
  page.on('dialog', (d) => d.accept('Μεταφορά από τον δικό μας λογαριασμό'));

  await page.goto(BASE + '/web/index.html#/links');
  await page.fill('input[name=username]', 'tst_adm');
  await page.fill('input[name=password]', PW_ADM);
  await page.click('button[type=submit]');
  await page.waitForSelector('#links tr[data-code=BK]');
  ok(await page.isVisible('#nav a:has-text("Συνδέσεις")'), 'ADMIN: the links in the menu');
  await noStray(page, 'the links');
  await page.click('button:has-text("Όλες τώρα")');
  await page.waitForSelector('#toast.on');
  ok((await page.textContent('#toast')).includes('Κινήσεις τράπεζας: 2 νέα'), 'run from the page: ' + (await page.textContent('#toast')));
  if (SHOTS) await page.screenshot({ path: SHOTS + '/links.png', fullPage: true });

  await page.goto(BASE + '/web/index.html#/bank?status=N');
  await page.waitForSelector('#moves tr:has-text("Λογαριασμός ρεύματος")');
  await noStray(page, 'the moves');
  if (SHOTS) await page.screenshot({ path: SHOTS + '/bank.png', fullPage: true });
  await page.click('#moves tr:has-text("Λογαριασμός ρεύματος") button:has-text("Εγγραφή")');
  await page.waitForSelector('#move-entry');
  await page.selectOption('#move-entry select[name=category_id]', { label: 'Ρεύμα, νερό, τηλέφωνο' });
  await page.selectOption('#move-entry select[name=vat_code]', '6');
  await page.click('#move-entry button[type=submit]');
  await page.waitForSelector('#toast.on:has-text("Έγινε εγγραφή")');
  await page.waitForFunction(() => !document.querySelector('#moves').textContent.includes('Λογαριασμός ρεύματος'));
  ok(true, 'an entry made of a move: out of those waiting');
  await page.click('#moves tr:has-text("Μεταφορά") button:has-text("Όχι για το βιβλίο")');
  await page.waitForSelector('#toast.on:has-text("Σημειώθηκε")');
  await page.goto(BASE + '/web/index.html#/bank?status=X');
  await page.waitForSelector('#moves tr:has-text("Μεταφορά από τον δικό μας λογαριασμό")');
  ok(true, 'set aside, with its note');

  ok(errors.length === 0, 'no errors in the pages' + (errors.length ? ': ' + errors.join(' | ') : ''));
  await browser.close();
  console.log(failed ? `${failed} FAILED` : 'ALL OK');
  process.exit(failed ? 1 : 0);
})().catch(async (e) => {
  console.log('FAIL ' + e);
  if (page && SHOTS) await page.screenshot({ path: SHOTS + '/links_failed.png', fullPage: true }).catch(() => {});
  if (page) console.log((await page.textContent('main').catch(() => '')).slice(0, 1500));
  process.exit(1);
});
