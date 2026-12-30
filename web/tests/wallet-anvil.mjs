// Browser wallet integration test against a real local Anvil chain.
// The mock EIP-1193 provider forwards transactions and calls to Anvil, so the
// wallet UI deploys, executes, recovers and locks a real PQAccountFinal.
import { chromium } from 'playwright';
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { homedir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { keccak, bytesToHex } from '../src/wots.js';

const WEB_ROOT = dirname(dirname(fileURLToPath(import.meta.url)));
const ANVIL = process.env.ANVIL || join(homedir(), '.foundry/bin/anvil');
if (!existsSync(ANVIL)) { console.log('[SKIP] anvil not found'); process.exit(0); }

const ANVIL_PORT = Number(process.env.QG_ANVIL_PORT || 8548);
const WEB_PORT = Number(process.env.QG_ANVIL_WEB_PORT || 4174);
const RPC = `http://127.0.0.1:${ANVIL_PORT}`;
const WEB = `http://127.0.0.1:${WEB_PORT}/wallet/`;
const ACCOUNTS = [
  '0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266',
  '0x70997970c51812dc3a010c7d01b50e0d17dc79c8',
  '0x3c44cdddb6a900fa2b585dd299e03d12fa4293bc',
];

let fails = 0;
const check = (name, ok, detail = '') => {
  console.log(`[${ok ? 'PASS' : 'FAIL'}] ${name}${detail ? ': ' + detail : ''}`);
  if (!ok) fails += 1;
};

async function rpc(method, params = []) {
  const res = await fetch(RPC, {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params }),
  });
  const body = await res.json();
  if (body.error) throw new Error(body.error.message || 'rpc error');
  return body.result;
}

const selector = (sig) => '0x' + bytesToHex(keccak(new TextEncoder().encode(sig)).slice(0, 4));
const SEL = {
  nonce: selector('nonce()'), leaf: selector('leafIndex()'),
  currentRoot: selector('currentRoot()'), locked: selector('locked()'),
};
const call = (to, data) => rpc('eth_call', [{ to, data }, 'latest']);
const word = (hex) => BigInt(hex);
const bytes32 = (hex) => '0x' + hex.slice(2, 66).toLowerCase();

const anvil = spawn(ANVIL, ['--port', String(ANVIL_PORT), '--chain-id', '19480', '--silent'],
  { stdio: 'ignore' });
const preview = spawn('npm', ['run', 'preview', '--', '--host', '127.0.0.1', '--port', String(WEB_PORT)],
  { cwd: WEB_ROOT, stdio: 'ignore' });

let browser;
try {
  for (let i = 0; i < 60; i++) {
    try { if (await rpc('eth_chainId') === '0x4c18') break; } catch {}
    await new Promise((r) => setTimeout(r, 250));
  }
  for (let i = 0; i < 60; i++) {
    try { const r = await fetch(WEB); if (r.ok) break; } catch {}
    await new Promise((r) => setTimeout(r, 250));
  }

  browser = await chromium.launch({ headless: true, args: ['--no-sandbox', '--disable-web-security'] });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await ctx.addInitScript(({ rpcUrl, initialAccount }) => {
    let account = initialAccount;
    let id = 1;
    const listeners = {};
    window.__setAccount = (next) => {
      account = next;
      for (const fn of listeners.accountsChanged || []) fn([next]);
    };
    async function anvilCall(method, params) {
      const res = await fetch(rpcUrl, {
        method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ jsonrpc: '2.0', id: id++, method, params }),
      });
      const body = await res.json();
      if (body.error) throw new Error(body.error.message || 'anvil error');
      return body.result;
    }
    window.ethereum = {
      isMetaMask: true,
      on: (event, fn) => { (listeners[event] ||= []).push(fn); },
      removeListener: (event, fn) => { listeners[event] = (listeners[event] || []).filter((x) => x !== fn); },
      request: async ({ method, params = [] }) => {
        if (method === 'eth_requestAccounts' || method === 'eth_accounts') return [account];
        if (method === 'eth_chainId') return '0x4c18';
        if (method === 'wallet_switchEthereumChain' || method === 'wallet_addEthereumChain') return null;
        if (method === 'eth_sendTransaction') return anvilCall('eth_sendTransaction', params);
        return anvilCall(method, params);
      },
    };
  }, { rpcUrl: RPC, initialAccount: ACCOUNTS[0] });

  const page = await ctx.newPage();
  page.on('dialog', (d) => d.accept());
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  await page.route('https://testnet.qmsscan.io/api**', (route) => route.fulfill({
    status: 200, contentType: 'application/json',
    headers: { 'access-control-allow-origin': '*' },
    body: JSON.stringify({ message: 'No transactions found', result: [] }),
  }));

  await page.goto(WEB, { waitUntil: 'networkidle' });
  await page.fill('#wallet-pass', 'anvil-test-pass');
  await page.fill('#wallet-g1', ACCOUNTS[0]);
  await page.fill('#wallet-g2', ACCOUNTS[2]);
  await page.click('#wallet-connect');
  await page.waitForFunction(() => document.querySelector('#wallet-status').textContent.startsWith('Connected'));

  await page.click('#wallet-deploy');
  await page.waitForFunction(() => /Deployed 0x|Error:/.test(document.querySelector('#wallet-status').textContent), { timeout: 90000 });
  const deployMsg = await page.innerText('#wallet-status');
  check('wallet deploys on real Anvil chain', deployMsg.startsWith('Deployed 0x'), deployMsg);
  const account = deployMsg.match(/0x[0-9a-fA-F]{40}/)?.[0];
  if (!account) throw new Error('no deployed address: ' + deployMsg);
  const code = await rpc('eth_getCode', [account, 'latest']);
  check('deployed account has contract code', code.length > 2, `${(code.length - 2) / 2} bytes`);
  check('deployed state starts nonce 0 leaf 0', word(await call(account, SEL.nonce)) === 0n && word(await call(account, SEL.leaf)) === 0n);

  await page.click('#wallet-execute');
  await page.waitForFunction(() => /Executed 0x|Error:/.test(document.querySelector('#wallet-status').textContent), { timeout: 90000 });
  const execMsg = await page.innerText('#wallet-status');
  check('wallet execute succeeds on real chain', execMsg.startsWith('Executed') && execMsg.includes('nonce 1') && execMsg.includes('leaf 1'), execMsg);
  check('chain nonce and leaf advanced to 1', word(await call(account, SEL.nonce)) === 1n && word(await call(account, SEL.leaf)) === 1n);

  const recCur = '0x' + 'ab'.repeat(32);
  const recNext = '0x' + 'cd'.repeat(32);
  await page.fill('#wallet-rec-cur', recCur);
  await page.fill('#wallet-rec-next', recNext);
  await page.click('#wallet-rec-propose');
  await page.waitForFunction(() => /Recovery proposed|Error:/.test(document.querySelector('#wallet-status').textContent), { timeout: 60000 });
  check('guardian 1 proposes recovery on chain', (await page.innerText('#wallet-status')).startsWith('Recovery proposed'));

  await page.evaluate((a) => window.__setAccount(a), ACCOUNTS[2]);
  await page.click('#wallet-rec-approve');
  await page.waitForFunction(() => /Recovery approved|Error:/.test(document.querySelector('#wallet-status').textContent), { timeout: 60000 });
  check('guardian 2 approves recovery on chain', (await page.innerText('#wallet-status')).startsWith('Recovery approved'));
  await rpc('evm_increaseTime', [172801]);
  await rpc('evm_mine');
  await page.click('#wallet-rec-execute');
  await page.waitForFunction(() => /Recovered 0x|Error:/.test(document.querySelector('#wallet-status').textContent), { timeout: 60000 });
  const recoveryMsg = await page.innerText('#wallet-status');
  check('recovery executes after delay', recoveryMsg.startsWith('Recovered') && recoveryMsg.includes('leaf 0'), recoveryMsg);
  check('chain root rotated by recovery and leaf reset',
    bytes32(await call(account, SEL.currentRoot)) === recCur &&
    word(await call(account, SEL.leaf)) === 0n);

  await page.evaluate((a) => window.__setAccount(a), ACCOUNTS[0]);
  await page.click('#wallet-lock');
  await page.waitForFunction(() => /Locked|Error:/.test(document.querySelector('#wallet-status').textContent), { timeout: 60000 });
  check('admin locks account on chain', (await page.innerText('#wallet-status')).startsWith('Locked') &&
    word(await call(account, SEL.locked)) === 1n);
  check('no browser page errors', errors.length === 0, errors.slice(0, 2).join(' | '));
  await ctx.close();
} finally {
  if (browser) await browser.close();
  preview.kill('SIGTERM');
  anvil.kill('SIGTERM');
}

if (fails) {
  console.error(`${fails} wallet-anvil check(s) failed`);
  process.exit(1);
}
console.log('wallet anvil e2e: all checks passed');
