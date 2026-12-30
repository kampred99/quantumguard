// Provider-quirk coverage for the browser wallet: chain switching, unknown
// chains (EIP-3326/3085), user rejection and wallets without event emitters
// (e.g. Rabby-style injected providers). Runs against the built preview.
import { chromium } from 'playwright';
const BASE = new URL(process.env.QG_WEB_URL || 'http://127.0.0.1:4173/');
const URL_WALLET = new URL('wallet/', BASE).href;
const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
let fails = 0;
const check = (n, ok, d = '') => { console.log(`[${ok ? 'PASS' : 'FAIL'}] ${n}${d ? ': ' + d : ''}`); if (!ok) fails++; };

async function open(scenario, { events = false } = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await ctx.addInitScript(({ scenario, events }) => {
    window.__calls = [];
    const reject = () => Object.assign(new Error('User rejected the request.'), { code: 4001 });
    const provider = {
      isRabby: true,
      async request({ method, params }) {
        window.__calls.push({ method, params });
        if (method === 'eth_requestAccounts') return ['0x5c567443d6c63db7403ee023070312b0ff1a5561'];
        if (method === 'wallet_switchEthereumChain') {
          if (scenario === 'unknown' || scenario === 'reject-add') throw Object.assign(new Error('Unrecognized chain ID'), { code: 4902 });
          if (scenario === 'unknown-msg') throw Object.assign(new Error('Unrecognized chain ID "0x4c18". Try adding the chain first.'), { code: -32603 });
          if (scenario === 'reject-switch') throw reject();
          return null;
        }
        if (method === 'wallet_addEthereumChain') {
          if (scenario === 'reject-add') throw reject();
          return null;
        }
        if (method === 'eth_chainId') return '0x4c18';
        if (method === 'eth_call') return '0x' + '00'.repeat(32);
        if (method === 'eth_getBalance') return '0x0';
        throw new Error('unsupported ' + method);
      },
    };
    if (events) provider.on = () => {};
    window.ethereum = provider;
  }, { scenario, events });
  const page = await ctx.newPage();
  const errs = [];
  page.on('pageerror', (e) => errs.push(String(e)));
  await page.goto(URL_WALLET, { waitUntil: 'networkidle' });
  return { ctx, page, errs };
}

async function clickAndSettle(page, selector, pattern) {
  await page.click(selector);
  await page.waitForFunction((p) => new RegExp(p).test(document.querySelector('#wallet-status').textContent), pattern.source);
  return page.innerText('#wallet-status');
}

{
  const { ctx, page, errs } = await open('unknown');
  const msg = await clickAndSettle(page, '#wallet-connect', /^(Connected|Error:)/);
  const calls = await page.evaluate(() => window.__calls);
  check('unknown chain 4902 auto-adds network during connect', msg === 'Connected 0x5c567443d6c63db7403ee023070312b0ff1a5561', msg);
  check('connect adds QMS chain with correct params after 4902',
    calls.map((c) => c.method).join(',') === 'eth_requestAccounts,wallet_switchEthereumChain,wallet_addEthereumChain'
    && calls[2].params[0].chainId === '0x4c18'
    && calls[2].params[0].rpcUrls[0] === 'https://rpc.testnet.qms.finance', calls.map((c) => c.method).join(','));
  check('provider without event emitter causes no page errors', errs.length === 0, errs[0] || '');
  await ctx.close();
}

{
  const { ctx, page } = await open('unknown-msg');
  const msg = await clickAndSettle(page, '#wallet-connect', /^(Connected|Error:)/);
  const calls = await page.evaluate(() => window.__calls);
  check('unrecognized-chain message also triggers add', msg.startsWith('Connected') && calls.some((c) => c.method === 'wallet_addEthereumChain'), msg);
  await ctx.close();
}

{
  const { ctx, page } = await open('reject-switch', { events: true });
  const msg = await clickAndSettle(page, '#wallet-connect', /^(Connected|Error:)/);
  const calls = await page.evaluate(() => window.__calls);
  check('user rejection of chain switch is surfaced', msg === 'Error: User rejected the request.' && !calls.some((c) => c.method === 'wallet_addEthereumChain'), msg);
  await ctx.close();
}

{
  const { ctx, page } = await open('ok', { events: true });
  const msg = await clickAndSettle(page, '#wallet-add-network', /added|Error:/);
  const calls = await page.evaluate(() => window.__calls);
  check('add-network switches when chain already exists', msg === 'QMS Testnet 2 added and selected in your wallet'
    && calls.map((c) => c.method).join(',') === 'wallet_switchEthereumChain', calls.map((c) => c.method).join(','));
  await ctx.close();
}

{
  const { ctx, page } = await open('reject-add');
  const msg = await clickAndSettle(page, '#wallet-connect', /^(Connected|Error:)/);
  const calls = await page.evaluate(() => window.__calls);
  check('user rejection of add-network is surfaced', msg === 'Error: User rejected the request.'
    && calls.some((c) => c.method === 'wallet_addEthereumChain'), msg);
  await ctx.close();
}

await browser.close();
if (fails) { console.error(`${fails} provider check(s) failed`); process.exit(1); }
console.log('wallet provider e2e: all checks passed');
