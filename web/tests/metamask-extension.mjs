// Opt-in real MetaMask extension test.
//
// Requires the unpacked MetaMask Chrome extension and a display (or xvfb):
//   QG_METAMASK_EXT=/path/to/unpacked-metamask node tests/metamask-extension.mjs
//
// It onboards a throwaway MetaMask profile with the public Hardhat test
// mnemonic, verifies the extension injects window.ethereum into the live site,
// and runs the live contract reads and transaction verifier in that browser.
// It never imports operator keys and never sends a transaction.
import { chromium } from 'playwright';
import { existsSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const ext = process.env.QG_METAMASK_EXT;
if (!ext || !existsSync(ext)) {
  console.log('[SKIP] set QG_METAMASK_EXT to an unpacked MetaMask extension directory');
  process.exit(0);
}

const BASE = new URL(process.env.QG_WEB_URL || 'https://quantumguard-alpha.vercel.app/');
const route = (path = '') => new URL(path, BASE).href;
const mnemonic = 'test test test test test test test test test test test junk'.split(' ');
const password = 'TestPass123!';
const profile = process.env.QG_METAMASK_PROFILE || mkdtempSync(join(tmpdir(), 'qg-mm-'));

let failed = 0;
const check = (name, ok, detail = '') => {
  console.log(`[${ok ? 'PASS' : 'FAIL'}] ${name}${detail ? ': ' + detail : ''}`);
  if (!ok) failed += 1;
};

const ctx = await chromium.launchPersistentContext(profile, {
  headless: process.env.QG_METAMASK_HEADLESS === '1',
  channel: 'chromium',
  viewport: null,
  args: [
    `--disable-extensions-except=${ext}`,
    `--load-extension=${ext}`,
    '--no-sandbox',
    '--window-size=1280,900',
  ],
});

let sw = ctx.serviceWorkers()[0] || await ctx.waitForEvent('serviceworker', { timeout: 20000 }).catch(() => null);
check('real MetaMask extension loaded', Boolean(sw), sw ? sw.url().split('/').slice(0, 3).join('/') : 'no service worker');
if (!sw) { await ctx.close(); process.exit(1); }
const id = new URL(sw.url()).host;

let extPage = ctx.pages()[0] || await ctx.newPage();
await extPage.goto(`chrome-extension://${id}/home.html`, { waitUntil: 'domcontentloaded' });
await extPage.waitForTimeout(3000);
await extPage.getByRole('button', { name: /I have an existing wallet/i }).waitFor({ timeout: 8000 }).catch(() => {});

// Create a throwaway profile if this is an empty MetaMask install.
if (await extPage.getByRole('button', { name: /I have an existing wallet/i }).count()) {
  await extPage.getByRole('button', { name: /I have an existing wallet/i }).click();
  await extPage.waitForTimeout(800);
  await extPage.getByRole('button', { name: /Import using Secret Recovery Phrase/i }).click();
  await extPage.waitForTimeout(1000);
  const ta = extPage.getByPlaceholder('Add a space between each word and make sure no one is watching.');
  await ta.click();
  for (let i = 0; i < mnemonic.length; i++) {
    const input = i === 0 ? ta : extPage.locator(`[data-testid="import-srp__srp-word-${i}"]`);
    await input.fill(mnemonic[i]);
    if (i < mnemonic.length - 1) await input.press('Space');
  }
  await extPage.locator('[data-testid="import-srp-confirm"]').click();
  await extPage.waitForTimeout(1200);
  const pws = extPage.locator('input[type="password"]');
  await pws.nth(0).fill(password);
  await pws.nth(1).fill(password);
  const cb = extPage.locator('input[type="checkbox"]');
  if (await cb.count()) await cb.first().check().catch(() => {});
  await extPage.getByRole('button', { name: /Create password/i }).click();
  await extPage.waitForTimeout(1500);
}

// Walk through onboarding / unlock until the wallet home is open.
for (let step = 0; step < 12; step++) {
  if (/home\.html#\/$/.test(extPage.url())) break;
  const pw = extPage.locator('input[type="password"]');
  if (await pw.count()) {
    await pw.first().fill(password);
    await pw.first().press('Enter');
    await extPage.waitForTimeout(1600);
    continue;
  }
  const candidates = [/Maybe later/i, /^Continue$/, /Open wallet/i, /Got it/i, /Done/i];
  let clicked = false;
  for (const name of candidates) {
    const btn = extPage.getByRole('button', { name });
    if (await btn.count() && await btn.first().isVisible().catch(() => false)) {
      await btn.first().click().catch(() => {});
      await extPage.waitForTimeout(1500);
      if (String(name).includes('Open wallet')) {
        const extPages = ctx.pages().filter((p) => p.url().includes(id));
        const home = extPages.find((p) => /home\.html#\/($|onboarding\/unlock)/.test(p.url()));
        if (home) extPage = home;
      }
      clicked = true;
      break;
    }
  }
  if (!clicked) await extPage.waitForTimeout(800);
}
check('MetaMask profile unlocked', /home\.html#\/$/.test(extPage.url()), extPage.url());

const page = await ctx.newPage();
const consoleErrors = [];
page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
page.on('pageerror', (e) => consoleErrors.push(String(e)));

await page.goto(route('wallet/'), { waitUntil: 'networkidle' });
check('live wallet route renders with MetaMask injected', (await page.title()).startsWith('Draft wallet'));
const provider = await page.evaluate(async () => ({
  isMetaMask: Boolean(window.ethereum && window.ethereum.isMetaMask),
  chainId: window.ethereum ? await window.ethereum.request({ method: 'eth_chainId' }) : null,
}));
check('window.ethereum is the real MetaMask provider', provider.isMetaMask === true, JSON.stringify(provider));
check('provider answers eth_chainId', /^0x[0-9a-f]+$/i.test(provider.chainId || ''));
check('wallet guide is present on live site', (await page.locator('#wallet-guide .guide-steps li').count()) >= 5);

await page.goto(route(), { waitUntil: 'networkidle' });
await page.waitForFunction(
  () => /Read from the chain|Could not read the chain/.test(document.querySelector('#live-status')?.textContent || ''),
  { timeout: 30000 },
);
check('live contract read in MetaMask browser', (await page.innerText('#live-status')).startsWith('Read from the chain'), await page.innerText('#live-status'));
check('live account address is 0x998…017f', (await page.innerText('#hero-address')).toLowerCase().startsWith('0x998cd3e6'));

await page.goto(route('verify/'), { waitUntil: 'networkidle' });
await page.click('#verify-btn');
await page.waitForFunction(() => !document.querySelector('#verify-results').hidden, { timeout: 30000 });
check('live execute transaction verifies in MetaMask browser', (await page.innerText('#v-valid')).startsWith('Valid'));
check('no console errors on live site', consoleErrors.length === 0, consoleErrors.slice(0, 2).join(' | '));

await ctx.close();
if (failed) {
  console.error(`${failed} MetaMask extension check(s) failed`);
  process.exit(1);
}
console.log('metamask extension: all checks passed');
