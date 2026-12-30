import { chromium } from 'playwright';
const BASE = new URL(process.env.QG_WEB_URL || 'http://127.0.0.1:4173/');
const URL_WALLET = new URL('wallet/', BASE).href;
const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
await ctx.addInitScript(() => {
  let id = 0;
  window.__sent = [];
  const word = (n) => '0x' + BigInt(n).toString(16).padStart(64, '0');
  window.ethereum = {
    request: async ({ method, params }) => {
      if (method === 'eth_requestAccounts') return ['0x5c567443d6c63db7403ee023070312b0ff1a5561'];
      if (method === 'eth_chainId') return '0x4c18';
      if (method === 'wallet_switchEthereumChain' || method === 'wallet_addEthereumChain') return null;
      if (method === 'eth_getBalance') return '0xde0b6b3a7640000';
      if (method === 'eth_call') {
        const sel = params[0].data.slice(0, 10);
        if (sel === '0xd6192208') return word(window.__sent.length >= 3 ? Math.floor(Date.now() / 1000) - 60 : 0);
        if (sel === '0x3758ca7a') return word(3600);
        return word(0);
      }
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

await page.route('https://testnet.qmsscan.io/api**', (route) => route.fulfill({
  status: 200,
  contentType: 'application/json',
  headers: { 'access-control-allow-origin': '*' },
  body: JSON.stringify({
    message: 'OK',
    result: [
      { hash: '0x' + 'ab'.repeat(32), blockNumber: '16', from: '0x5c567443d6c63db7403ee023070312b0ff1a5561', to: '0x00000000000000000000000000000000000000aa', gasUsed: '345000', isError: '0', txreceipt_status: '1', timeStamp: '1798590000' },
      { hash: '0x' + 'cd'.repeat(32), blockNumber: '15', from: '0x5c567443d6c63db7403ee023070312b0ff1a5561', to: '', gasUsed: '493000', isError: '0', txreceipt_status: '1', timeStamp: '1798580000' },
    ],
  }),
}));

await page.goto(URL_WALLET, { waitUntil: 'networkidle' });
check('wallet page renders MetaMask guide', (await page.locator('#wallet-guide .guide-steps li').count()) >= 5);
check('wallet shows backup and irreversible-lock warning', (await page.innerText('#wallet-warning')).includes('cannot restore a lost keystore'));
await page.fill('#wallet-pass', 'test-pass-123');
await page.fill('#wallet-g1', '0x1111111111111111111111111111111111111111');
await page.fill('#wallet-g2', '0x2222222222222222222222222222222222222222');
await page.click('#wallet-connect');
await page.waitForFunction(() => document.querySelector('#wallet-status').textContent.startsWith('Connected'));
check('connect injected wallet', (await page.innerText('#wallet-status')).includes('0x5c56'));
await page.click('#wallet-add-network');
await page.waitForFunction(() => document.querySelector('#wallet-status').textContent.startsWith('QMS Testnet 2 added'));
check('add QMS network button calls provider', (await page.innerText('#wallet-status')).includes('added and selected'));

await page.click('#wallet-deploy');
await page.waitForFunction(() => /Deployed|Error:/.test(document.querySelector('#wallet-status').textContent), { timeout: 60000 });
const depMsg = await page.innerText('#wallet-status');
check('deploy creates draft account', depMsg.startsWith('Deployed 0x00000000000000000000000000000000000000aa'), depMsg);
const stored = await page.evaluate(() => localStorage.getItem('quantumguard.final.wallet'));
check('state stored as encrypted envelope', stored && JSON.parse(stored).format === 'quantumguard-web-state' && !stored.includes('priv'));
await page.waitForFunction(() => document.querySelector('#wallet-history .ledger-hash'), { timeout: 10000 });
check('wallet history loads from explorer', (await page.locator('#wallet-history li').count()) === 2);
check('history shows block and gas', (await page.innerText('#wallet-history')).includes('345,000 gas'));

await page.click('#wallet-execute');
await page.waitForFunction(() => /Executed|Error:/.test(document.querySelector('#wallet-status').textContent), { timeout: 60000 });
const exMsg = await page.innerText('#wallet-status');
check('execute advances nonce and leaf', exMsg.startsWith('Executed') && exMsg.includes('nonce 1') && exMsg.includes('leaf 1'), exMsg);
const sent = await page.evaluate(() => window.__sent);
check('two transactions sent', sent.length === 2);
check('execute calldata uses PQAccountFinal selector', sent[1].data.startsWith('0xb5d3a492'), sent[1].data.slice(0, 10));
check('execute sends realistic gas fallback', BigInt(sent[1].gas) >= 300000n, sent[1].gas);
check('deploy calldata carries bytecode + constructor args', sent[0].data.length > 4406 * 2 + 200 && !sent[0].data.startsWith('0x0x'), String(sent[0].data.length));
check('wallet balance is displayed', (await page.innerText('#wallet-info')).includes('balance 1.0000 QMS'));

await page.fill('#wallet-rec-cur', '0x' + 'ab'.repeat(32));
await page.fill('#wallet-rec-next', '0x' + 'cd'.repeat(32));
await page.click('#wallet-rec-propose');
await page.waitForFunction(() => document.querySelector('#wallet-status').textContent.startsWith('Recovery proposed') || document.querySelector('#wallet-status').textContent.startsWith('Error:'));
check('propose recovery sends transaction', (await page.innerText('#wallet-status')).startsWith('Recovery proposed'));
check('recovery countdown reads on-chain proposal and delay', (await page.innerText('#wallet-recovery')).startsWith('Recovery status: proposal pending, executable in'), await page.innerText('#wallet-recovery'));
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
check('recovery and lock selectors captured', sentAfter.length === 6 && sentAfter.slice(2, 6).every((t) => /^0x[0-9a-f]{8}$/.test(t.data.slice(0, 10))));

await page.reload({ waitUntil: 'networkidle' });
await page.fill('#wallet-pass', 'wrong-pass');
await page.click('#wallet-unlock');
await page.waitForFunction(() => document.querySelector('#wallet-status').textContent.startsWith('Error:'));
check('wrong password rejected on reload', (await page.innerText('#wallet-status')).includes('wrong passphrase'));
check('failed unlock leaves no wallet in memory', (await page.innerText('#wallet-info')) === 'No local wallet unlocked.', await page.innerText('#wallet-info'));

// A locked account must not prompt the wallet for a doomed execute transaction.
await page.fill('#wallet-pass', 'test-pass-123');
await page.click('#wallet-unlock');
await page.waitForFunction(() => document.querySelector('#wallet-info').textContent.includes('locked'));
await page.click('#wallet-connect');
await page.waitForFunction(() => document.querySelector('#wallet-status').textContent.startsWith('Connected'));
const sentBefore = (await page.evaluate(() => window.__sent)).length;
await page.click('#wallet-execute');
await page.waitForFunction(() => document.querySelector('#wallet-status').textContent.startsWith('Error:'));
check('locked account refuses execute before provider call', (await page.innerText('#wallet-status')) === 'Error: account is locked'
  && (await page.evaluate(() => window.__sent)).length === sentBefore, await page.innerText('#wallet-status'));
check('no page errors', errs.length === 0, errs.slice(0, 2).join(' | '));

if (fails) {
  console.error(`${fails} wallet e2e check(s) failed`);
  process.exit(1);
}
console.log('wallet e2e: all checks passed');
await browser.close();
