import { chromium } from 'playwright';

const BASE = new URL(process.env.QG_WEB_URL || 'http://127.0.0.1:4173/');
const route = (path = '') => new URL(path, BASE).href;
const results = [];
const check = (name, ok, detail = '') => {
  results.push({ name, ok, detail });
  console.log(`[${ok ? 'PASS' : 'FAIL'}] ${name}${detail ? ': ' + detail : ''}`);
};

const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
const errors = [];
const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
const page = await ctx.newPage();
page.on('console', (m) => { if (m.type() === 'error') errors.push(`${page.url()} ${m.text()}`); });
page.on('pageerror', (e) => errors.push(`${page.url()} ${String(e)}`));
// Keep the history-route check deterministic: the public explorer API is
// rate-limited from shared CI runners, so force the checked-in snapshot path.
await page.route('https://testnet.qmsscan.io/api**', (route) => route.fulfill({
  status: 200,
  contentType: 'application/json',
  headers: { 'access-control-allow-origin': '*' },
  body: JSON.stringify({ message: 'No transactions found', result: [] }),
}));

await page.goto(route(), { waitUntil: 'networkidle' });
await page.waitForFunction(
  () => /Read from the chain|Could not read the chain/.test(document.querySelector('#live-status').textContent),
  { timeout: 25000 },
);
const liveStatus = await page.innerText('#live-status');
check('live chain read', liveStatus.startsWith('Read from the chain'), liveStatus);
check('home links to all routes', await page.locator('header a[href="/history/"], header a[href="/verify/"], header a[href="/wallet/"], header a[href="/security/"], header a[href="/docs/"]').count() === 5);

await page.goto(route('history/'), { waitUntil: 'networkidle' });
await page.waitForFunction(() => document.querySelectorAll('#history-list li').length >= 19, { timeout: 30000 });
const historyCount = await page.locator('#history-list li').count();
const historySummary = await page.innerText('#history-summary');
check('public history loads full ledger', historyCount >= 19, `${historyCount} rows`);
check('history summary shows account and gas', historySummary.toLowerCase().includes('0x998cd3e6540bd9edf2ead2216b25203d1e15017f') && /[0-9],[0-9]{3},[0-9]{3}/.test(historySummary), historySummary.replace(/\s+/g, ' ').slice(0, 160));
check('history shows deploy kind', (await page.locator('#history-list .ledger-kind').allTextContents()).includes('Deploy'));

await page.goto(route('verify/'), { waitUntil: 'networkidle' });
await page.click('#verify-btn');
await page.waitForFunction(() => !document.querySelector('#verify-results').hidden, { timeout: 30000 });
check('verify recorded execute tx', (await page.innerText('#v-valid')).startsWith('Valid'));
check('digest matches contract actionDigest', (await page.innerText('#v-match')).startsWith('Yes'));

await page.fill('#verify-hash', '0xdeadbeef');
await page.click('#verify-btn');
await page.waitForTimeout(200);
check('invalid tx hash shows an error state', (await page.innerText('#verify-status')).startsWith('Error:'));

await page.goto(route('docs/'), { waitUntil: 'networkidle' });
await page.click('#gen-key');
await page.waitForFunction(() => document.querySelector('#out-pubhash').textContent.startsWith('0x'), { timeout: 60000 });
await page.click('#sign-btn');
await page.waitForFunction(() => document.querySelector('#out-digest').textContent.startsWith('0x'), { timeout: 60000 });
check('browser WOTS signer verifies locally', (await page.innerText('#out-verify')).startsWith('Verified locally'));
check('34 chain cells rendered', (await page.locator('#chain-grid .cell').count()) === 34);
check('2 checksum cells marked', (await page.locator('#chain-grid .cell.is-checksum').count()) === 2);

for (const path of ['security/', 'wallet/', 'history/']) {
  await page.goto(route(path), { waitUntil: 'networkidle' });
  check(`${path} renders main content`, (await page.locator('main h1').count()) === 1);
}

await page.goto(route(), { waitUntil: 'networkidle' });
await page.keyboard.press('Tab');
check('first tab stop is skip link', (await page.evaluate(() => document.activeElement.textContent)).trim() === 'Skip to content');

check('no browser console errors', errors.length === 0, errors.slice(0, 2).join(' | '));

const mctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
const mp = await mctx.newPage();
for (const path of ['', 'history/', 'verify/', 'wallet/', 'security/', 'docs/']) {
  await mp.goto(route(path), { waitUntil: 'networkidle' });
  await mp.waitForTimeout(800);
  const dims = await mp.evaluate(() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth }));
  check(`no horizontal overflow at 390px (${path || 'home'})`, dims.sw <= dims.cw, JSON.stringify(dims));
  const overflowing = await mp.evaluate(() => {
    const w = document.documentElement.clientWidth;
    return [...document.querySelectorAll('*')]
      .filter((e) => e.getBoundingClientRect().right > w + 1 || e.getBoundingClientRect().left < -1)
      .map((e) => e.tagName + '.' + e.className).slice(0, 5);
  });
  check(`no element escapes viewport (${path || 'home'})`, overflowing.length === 0, overflowing.join(','));
}

await browser.close();
const failed = results.filter((r) => !r.ok);
if (failed.length) {
  console.error(`${failed.length} e2e check(s) failed`);
  process.exit(1);
}
console.log(`e2e: ${results.length}/${results.length} checks passed`);
