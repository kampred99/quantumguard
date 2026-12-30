import { chromium } from 'playwright';
const URL = process.env.QG_WEB_URL || 'http://127.0.0.1:4173/';
const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
await ctx.addInitScript(() => {
  let id = 0;
  window.__sent = [];
  window.ethereum = {
    request: async ({ method, params }) => {
      if (method === 'eth_requestAccounts') return ['0x5c567443d6c63db7403ee023070312b0ff1a5561'];
      if (method === 'eth_chainId') return '0x4c18';
      if (method === 'wallet_switchEthereumChain' || method === 'wallet_addEthereumChain') return null;
      if (method === 'eth_sendTransaction') {
        window.__sent.push(params[0]);
        id += 1;
        return '0x' + String(id).padStart(64, '0');
      }
      if (method === 'eth_getTransactionReceipt') {
        const n = window.__sent.length;
        return { status: '0x1', blockNumber: '0x10', contractAddress: '0x00000000000000000000000000000000000000aa', transactionHash: '0x' + String(n).padStart(64, '0') };
      }
      throw new Error('unsupported ' + method);
    },
  };
});
const page = await ctx.newPage();
page.on('dialog', (d) => d.accept());
const errs = [];
page.on('pageerror', (e) => errs.push(String(e)));
let fails = 0;
const check = (n, ok, d = '') => { console.log(`[${ok ? 'PASS' : 'FAIL'}] ${n}${d ? ': ' + d : ''}`); if (!ok) fails++; };

await page.goto(URL, { waitUntil: 'networkidle' });
await page.fill('#wallet-pass', 'test-pass-123');
await page.fill('#wallet-g1', '0x1111111111111111111111111111111111111111');
await page.fill('#wallet-g2', '0x2222222222222222222222222222222222222222');
await page.click('#wallet-connect');
await page.waitForFunction(() => document.querySelector('#wallet-status').textContent.startsWith('Connected'));
check('connect injected wallet', (await page.innerText('#wallet-status')).includes('0x5c56'));

await page.click('#wallet-deploy');
await page.waitForFunction(() => /Deployed|Error:/.test(document.querySelector('#wallet-status').textContent), { timeout: 60000 });
const depMsg = await page.innerText('#wallet-status');
check('deploy creates draft account', depMsg.startsWith('Deployed 0x00000000000000000000000000000000000000aa'), depMsg);
const stored = await page.evaluate(() => localStorage.getItem('quantumguard.final.wallet'));
check('state stored as encrypted envelope', stored && JSON.parse(stored).format === 'quantumguard-web-state' && !stored.includes('priv'));

await page.click('#wallet-execute');
await page.waitForFunction(() => /Executed|Error:/.test(document.querySelector('#wallet-status').textContent), { timeout: 60000 });
const exMsg = await page.innerText('#wallet-status');
check('execute advances nonce and leaf', exMsg.startsWith('Executed') && exMsg.includes('nonce 1') && exMsg.includes('leaf 1'), exMsg);
const sent = await page.evaluate(() => window.__sent);
check('two transactions sent', sent.length === 2);
check('execute calldata uses PQAccountFinal selector', sent[1].data.startsWith('0xb5d3a492'), sent[1].data.slice(0, 10));
check('deploy calldata carries bytecode + constructor args', sent[0].data.length > 4406 * 2 + 200 && !sent[0].data.startsWith('0x0x'), String(sent[0].data.length));

await page.fill('#wallet-rec-cur', '0x' + 'ab'.repeat(32));
await page.fill('#wallet-rec-next', '0x' + 'cd'.repeat(32));
await page.click('#wallet-rec-propose');
await page.waitForFunction(() => document.querySelector('#wallet-status').textContent.startsWith('Recovery proposed') || document.querySelector('#wallet-status').textContent.startsWith('Error:'));
check('propose recovery sends transaction', (await page.innerText('#wallet-status')).startsWith('Recovery proposed'));
await page.click('#wallet-rec-approve');
await page.waitForFunction(() => document.querySelector('#wallet-status').textContent.startsWith('Recovery approved'));
check('approve recovery sends transaction', (await page.innerText('#wallet-status')).startsWith('Recovery approved'));
await page.click('#wallet-rec-execute');
await page.waitForFunction(() => document.querySelector('#wallet-status').textContent.startsWith('Recovered'));
check('execute recovery updates leaf and roots', (await page.innerText('#wallet-status')).includes('leaf 0'));
await page.click('#wallet-lock');
await page.waitForFunction(() => document.querySelector('#wallet-status').textContent.startsWith('Locked'));
check('lock account sends transaction', (await page.innerText('#wallet-status')).startsWith('Locked'));
const sentAfter = await page.evaluate(() => window.__sent);
check('recovery selectors captured', sentAfter.slice(2, 6).map((t) => t.data.slice(0, 10)).join(',').length > 0 && sentAfter.length === 6);

await page.reload({ waitUntil: 'networkidle' });
await page.fill('#wallet-pass', 'wrong-pass');
await page.click('#wallet-unlock');
await page.waitForFunction(() => document.querySelector('#wallet-status').textContent.startsWith('Error:'));
check('wrong password rejected on reload', (await page.innerText('#wallet-status')).includes('wrong passphrase'));
check('no page errors', errs.length === 0, errs.slice(0, 2).join(' | '));

await browser.close();
if (fails) { console.error(fails + ' wallet check(s) failed'); process.exit(1); }
console.log('wallet e2e: all checks passed');
