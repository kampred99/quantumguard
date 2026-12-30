import {
  keccak, concat, bytesToHex, hexToBytes, w16Keygen, w16Sign, w16Digits, EXPLORER,
} from './wots.js';
import {
  finalActionDigest, encodeExecuteFinal, merkleRoot, merkleProof, FINAL_SELECTOR,
} from './final.js';
import { encryptState, decryptState, saveLocal, loadLocal, clearLocal } from './keystore.js';
import { FINAL_BYTECODE } from './final-artifact.js';

const CHAIN_ID = 19480;
const CHAIN_HEX = '0x4c18';
const QMS_CHAIN = {
  chainId: CHAIN_HEX, chainName: 'QMS Testnet 2',
  nativeCurrency: { name: 'QMS', symbol: 'QMS', decimals: 18 },
  rpcUrls: ['https://rpc.testnet.qms.finance'],
  blockExplorerUrls: ['https://testnet.qmsscan.io'],
};
const STORE_KEY = 'quantumguard.final.wallet';
const $ = (s) => document.querySelector(s);
let provider = null;
let account = null;
let cachedState = null;
let passphrase = null;
let recovery = { account: null, proposedAt: 0n, delay: 0n };
let recoveryTimer = null;
let providerBound = false;

const te = new TextEncoder();
export function sel(sig) { return '0x' + bytesToHex(keccak(te.encode(sig)).slice(0, 4)); }
function word(n) {
  let v = BigInt(n); const out = new Uint8Array(32);
  for (let i = 31; i >= 0; i--) { out[i] = Number(v & 0xffn); v >>= 8n; }
  return out;
}
function addrWord(a) { const o = new Uint8Array(32); o.set(hexToBytes(a, 20), 12); return o; }
function leaf(pubHex) { return keccak(hexToBytes(pubHex)); }
function batchRoot(keys) { return merkleRoot(keys.map((k) => '0x' + bytesToHex(leaf(k.pub)))); }
function newBatch(height) {
  return Array.from({ length: 1 << height }, () => {
    const seed = new Uint8Array(32); crypto.getRandomValues(seed);
    const k = w16Keygen(seed);
    return { priv: k.priv.map((h) => bytesToHex(h)), pub: k.pubHex };
  });
}

async function rpc(method, params = []) {
  const res = await provider.request({ method, params });
  return res;
}
async function waitReceipt(hash) {
  for (let i = 0; i < 120; i++) {
    const r = await rpc('eth_getTransactionReceipt', [hash]);
    if (r && r.blockNumber) return r;
    await new Promise((res) => setTimeout(res, 500));
  }
  throw new Error('receipt timeout');
}

async function sendTx(tx, fallbackGas) {
  const out = { ...tx, gas: fallbackGas };
  try {
    const est = await rpc('eth_estimateGas', [tx]);
    if (est) out.gas = '0x' + ((BigInt(est) * 12n) / 10n).toString(16);
  } catch {
    // Browser mocks and some providers omit eth_estimateGas; keep the safe fallback.
  }
  return rpc('eth_sendTransaction', [out]);
}

export function encodeDeploy({ root, nextRoot, height, admin, guardian1, guardian2, delay }) {
  const head = concat(
    hexToBytes(root, 32), hexToBytes(nextRoot, 32), word(height), addrWord(admin),
    addrWord(guardian1), addrWord(guardian2), word(delay),
  );
  return FINAL_BYTECODE + bytesToHex(head);
}

function bindProviderEvents() {
  if (!provider || providerBound || typeof provider.on !== 'function') return;
  providerBound = true;
  provider.on('accountsChanged', (accounts) => {
    account = Array.isArray(accounts) && accounts.length ? accounts[0] : null;
    if (cachedState) updateInfo(cachedState);
  });
  provider.on('chainChanged', () => {
    if (cachedState) refreshAccountChain(cachedState);
  });
}

export function isUnknownChainError(e) {
  if (Number(e?.code) === 4902) return true;
  const msg = String(e?.message || '').toLowerCase();
  return msg.includes('unrecognized chain') || msg.includes('unknown chain')
    || msg.includes('chain not added') || msg.includes('chain not found');
}

async function ensureQmsChain() {
  try {
    await rpc('wallet_switchEthereumChain', [{ chainId: CHAIN_HEX }]);
  } catch (e) {
    if (!isUnknownChainError(e)) throw e;
    await rpc('wallet_addEthereumChain', [QMS_CHAIN]);
  }
}

export async function connect() {
  if (!window.ethereum) throw new Error('no injected wallet found');
  provider = window.ethereum;
  bindProviderEvents();
  const accounts = await rpc('eth_requestAccounts');
  account = accounts[0];
  await ensureQmsChain();
  return account;
}

export async function addQmsNetwork() {
  if (!window.ethereum) throw new Error('no injected wallet found');
  provider = window.ethereum;
  bindProviderEvents();
  await ensureQmsChain();
  return true;
}

export function recoveryCountdown(proposedAt, delay, now = Math.floor(Date.now() / 1000)) {
  const proposed = Number(proposedAt);
  const wait = Number(delay);
  if (!proposed) return { proposed: false, ready: false, remaining: 0 };
  const elapsed = Math.max(0, now - proposed);
  const remaining = Math.max(0, wait - elapsed);
  return { proposed: true, ready: remaining === 0, remaining };
}

export function formatCountdown(seconds) {
  const s = Math.max(0, Math.ceil(seconds));
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  if (d > 0) return `${d}d ${h}h ${m}m`;
  if (h > 0) return `${h}h ${m}m ${sec}s`;
  return `${m}m ${sec}s`;
}

function renderRecovery() {
  const el = document.getElementById('wallet-recovery');
  if (!el) return;
  if (!cachedState) { el.textContent = 'Recovery status: unlock or deploy a local wallet first.'; return; }
  if ((recovery.account || '').toLowerCase() !== cachedState.account.toLowerCase()) { el.textContent = 'Recovery status: reading the chain…'; return; }
  const c = recoveryCountdown(recovery.proposedAt, recovery.delay);
  if (!c.proposed) { el.textContent = 'Recovery status: no recovery proposal on-chain.'; return; }
  if (c.ready) { el.textContent = 'Recovery status: ready to execute (delay elapsed).'; return; }
  el.textContent = `Recovery status: proposal pending, executable in ${formatCountdown(c.remaining)}.`;
}

async function refreshRecovery(addr) {
  if (!addr || !provider) return;
  try {
    const [pHex, dHex] = await Promise.all([
      rpc('eth_call', [{ to: addr, data: sel('recoveryProposedAt()') }, 'latest']),
      rpc('eth_call', [{ to: addr, data: sel('recoveryDelay()') }, 'latest']),
    ]);
    recovery = { account: addr, proposedAt: BigInt(pHex || '0x0'), delay: BigInt(dHex || '0x0') };
  } catch {
    recovery = { account: addr, proposedAt: 0n, delay: 0n };
  }
  renderRecovery();
}

function startRecoveryTicker() {
  if (recoveryTimer) return;
  recoveryTimer = setInterval(renderRecovery, 1000);
}

export function parseExplorerHistory(payload) {
  const rows = Array.isArray(payload?.result) ? payload.result : [];
  return rows.map((tx) => ({
    hash: tx.hash,
    block: Number(tx.blockNumber),
    from: (tx.from || '').toLowerCase(),
    to: (tx.to || '').toLowerCase(),
    gasUsed: Number(tx.gasUsed || 0),
    failed: tx.isError === '1' || String(tx.txreceipt_status) === '0',
    timestamp: Number(tx.timeStamp || 0),
  }));
}

export async function fetchHistory(address, limit = 8) {
  const url = `${EXPLORER}/api?module=account&action=txlist&address=${address}&sort=desc&page=1&offset=${limit}`;
  const res = await fetch(url);
  if (!res.ok) throw new Error(`explorer HTTP ${res.status}`);
  return parseExplorerHistory(await res.json());
}

function shortHash(hash, head = 10, tail = 6) {
  if (!hash) return '';
  return hash.length <= head + tail + 2 ? hash : `${hash.slice(0, head)}…${hash.slice(-tail)}`;
}

export function renderHistory(rows, state) {
  const list = document.getElementById('wallet-history');
  const status = document.getElementById('wallet-history-status');
  if (!list) return;
  list.textContent = '';
  if (status) status.textContent = rows.length ? `${rows.length} recent transactions.` : 'No transactions returned by the explorer for this account.';
  for (const tx of rows) {
    const li = document.createElement('li');
    const top = document.createElement('div');
    top.className = 'ledger-top';
    const kind = document.createElement('span');
    kind.className = 'ledger-kind';
    const isDeploy = tx.to === '';
    kind.textContent = isDeploy ? 'Deploy' : (state && tx.to === state.account.toLowerCase() ? 'Account call' : 'Transaction');
    const gas = document.createElement('span');
    gas.className = 'ledger-gas';
    gas.textContent = `${tx.gasUsed.toLocaleString('en-US')} gas${tx.failed ? ' · failed' : ''}`;
    top.append(kind, gas);
    const a = document.createElement('a');
    a.className = 'mono-wrap ledger-hash';
    a.href = `https://testnet.qmsscan.io/tx/${tx.hash}`;
    a.rel = 'noopener';
    a.target = '_blank';
    a.textContent = shortHash(tx.hash);
    const note = document.createElement('p');
    note.className = 'ledger-note';
    note.textContent = `Block ${tx.block.toLocaleString('en-US')} · from ${shortHash(tx.from, 8, 4)}`;
    if (isDeploy) note.textContent += ' · contract creation';
    li.append(top, a, note);
    list.append(li);
  }
}

export async function refreshHistory(state = cachedState) {
  const status = document.getElementById('wallet-history-status');
  if (!state || !state.account) return;
  if (status) status.textContent = 'Reading transaction history from the explorer…';
  try {
    const rows = await fetchHistory(state.account);
    renderHistory(rows, state);
  } catch (e) {
    if (status) status.textContent = `Could not load history: ${e.message}`;
  }
}

async function refreshAccountChain(state) {
  if (!state || !state.account) return;
  refreshRecovery(state.account);
  refreshHistory(state);
}

export async function unlock(password) {
  const env = loadLocal(STORE_KEY);
  if (!env) { cachedState = null; passphrase = null; updateInfo(null); return null; }
  try {
    cachedState = await decryptState(env, password);
  } catch (e) {
    cachedState = null; passphrase = null; updateInfo(null);
    throw e;
  }
  passphrase = password;
  updateInfo(cachedState);
  return cachedState;
}

async function persist(state) {
  if (!passphrase) throw new Error('unlock or create a password first');
  const env = await encryptState(state, passphrase);
  saveLocal(env, STORE_KEY);
  cachedState = state;
}

function updateInfo(state) {
  const el = document.getElementById('wallet-info');
  if (!el) return;
  if (!state) { el.textContent = 'No local wallet unlocked.'; return; }
  const leaves = 1 << state.height;
  const base = `Account ${state.account} · leaf ${state.leaf_index}/${leaves} · nonce ${state.nonce}`
    + (state.locked ? ' · locked' : '')
    + (state.recovery_proposed ? ' · recovery pending (2-day delay on-chain)' : '');
  el.textContent = base;
  renderRecovery();
  refreshAccountChain(state);
  if (provider && account) {
    rpc('eth_getBalance', [state.account, 'latest']).then((hex) => {
      const qms = Number(BigInt(hex)) / 1e18;
      if (el.textContent === base) el.textContent = base + ` · balance ${qms.toFixed(4)} QMS`;
    }).catch(() => {});
  }
}

export function currentState() { return cachedState; }
export function lockWallet() { cachedState = null; passphrase = null; }
export function wipeWallet() { clearLocal(STORE_KEY); cachedState = null; passphrase = null; }

export async function deploy({ height = 2, guardian1, guardian2, delay = 172800, password }) {
  if (!provider) throw new Error('connect wallet first');
  passphrase = password;
  const cur = newBatch(height);
  const nxt = newBatch(height);
  const root = batchRoot(cur);
  const nextRoot = batchRoot(nxt);
  const data = encodeDeploy({
    root, nextRoot, height, admin: account, guardian1, guardian2, delay,
  });
  const tx = await sendTx({ from: account, data }, '0x3d0900');
  const rcpt = await waitReceipt(tx);
  if (Number(rcpt.status) !== 1 || !rcpt.contractAddress) throw new Error('deploy transaction failed');
  const state = {
    account: rcpt.contractAddress, chain_id: CHAIN_ID, height,
    admin: account, guardian1, guardian2, recovery_delay: delay,
    root, next_root: nextRoot, leaf_index: 0, nonce: 0,
    current_keys: cur, next_keys: nxt, deploy_hash: tx,
  };
  await persist(state);
  updateInfo(state);
  return state;
}

export async function execute({ target, data = '0x', value = 0, password }) {
  if (!provider) throw new Error('connect wallet first');
  if (!cachedState) await unlock(password);
  if (!cachedState) throw new Error('no account yet');
  const state = cachedState;
  if (state.locked) throw new Error('account is locked');
  const height = state.height;
  const leaves = 1 << height;
  const idx = state.leaf_index;
  const n = state.nonce;
  const last = idx === leaves - 1;
  const nextAfter = last ? newBatch(height) : null;
  const newNextRoot = last ? batchRoot(nextAfter) : '0x' + '00'.repeat(32);
  const deadline = Math.floor(Date.now() / 1000) + 3600;
  const dataBytes = hexToBytes(data);
  const digest = finalActionDigest({
    chainId: CHAIN_ID, account: state.account, target, value, data: dataBytes,
    nonce: n, deadline, idx, currentRoot: state.root, newNextRoot,
  });
  const sig = w16Sign(state.current_keys[idx].priv.map((h) => hexToBytes(h, 32)), digest);
  const pub = hexToBytes(state.current_keys[idx].pub);
  const proof = merkleProof(state.current_keys.map((k) => '0x' + bytesToHex(leaf(k.pub))), idx);
  const call = encodeExecuteFinal({
    target, value, data: dataBytes, nonce: n, deadline, idx, signature: concat(...sig),
    publicKey: pub, proof, newNextRoot,
  });
  const tx = await sendTx({ from: account, to: state.account, data: call }, '0x124f80');
  const rcpt = await waitReceipt(tx);
  if (Number(rcpt.status) !== 1) throw new Error('execute transaction failed');
  if (last) {
    state.current_keys = state.next_keys;
    state.next_keys = nextAfter;
    state.root = state.next_root;
    state.next_root = newNextRoot;
    state.leaf_index = 0;
  } else {
    state.leaf_index = idx + 1;
  }
  state.nonce = n + 1;
  await persist(state);
  updateInfo(state);
  return { hash: tx, state };
}



function root32(v) {
  const clean = String(v || '').trim().replace(/^0x/i, '').toLowerCase();
  if (!/^[0-9a-f]{64}$/.test(clean)) throw new Error('root must be 32 bytes of hex');
  return clean;
}

async function sendAccountTx(data, gas = '0x7a120') {
  if (!provider) throw new Error('connect wallet first');
  if (!cachedState) throw new Error('unlock or deploy first');
  const tx = await sendTx({ from: account, to: cachedState.account, data }, gas);
  const rcpt = await waitReceipt(tx);
  if (Number(rcpt.status) !== 1) throw new Error('transaction failed');
  return tx;
}

export async function proposeRecovery(currentRoot, nextRoot, password) {
  if (!cachedState) await unlock(password);
  if (!cachedState) throw new Error('no account yet');
  const cur = root32(currentRoot);
  const nxt = root32(nextRoot);
  const data = sel('proposeRecovery(bytes32,bytes32)') + cur + nxt;
  const hash = await sendAccountTx(data, '0x7a120');
  cachedState.recovery_proposed = { current: '0x' + cur, next: '0x' + nxt };
  await persist(cachedState);
  updateInfo(cachedState);
  return { hash };
}

export async function approveRecovery(password) {
  if (!cachedState) await unlock(password);
  if (!cachedState) throw new Error('no account yet');
  const hash = await sendAccountTx(sel('approveRecovery()'), '0x3d090');
  return { hash };
}

export async function executeRecovery(password) {
  if (!cachedState) await unlock(password);
  if (!cachedState) throw new Error('no account yet');
  if (cachedState.locked) throw new Error('account is locked');
  const hash = await sendAccountTx(sel('executeRecovery()'), '0x493e0');
  if (cachedState.recovery_proposed) {
    cachedState.root = cachedState.recovery_proposed.current;
    cachedState.next_root = cachedState.recovery_proposed.next;
    cachedState.leaf_index = 0;
    delete cachedState.recovery_proposed;
    await persist(cachedState);
    updateInfo(cachedState);
  }
  return { hash, state: cachedState };
}

export async function lockAccount(password) {
  if (!cachedState) await unlock(password);
  if (!cachedState) throw new Error('no account yet');
  if (cachedState.locked) throw new Error('account is already locked');
  if (!window.confirm('Freeze this account permanently? This cannot be undone.')) throw new Error('cancelled');
  const hash = await sendAccountTx(sel('lock()'), '0x186a0');
  cachedState.locked = true;
  await persist(cachedState);
  updateInfo(cachedState);
  return { hash };
}

export function initWalletUI() {
  const msg = $('#wallet-status');
  const set = (t, err = false) => { msg.textContent = t; msg.classList.toggle('is-error', err); };
  const run = async (fn) => { try { await fn(); } catch (e) { set(`Error: ${e.message}`, true); } };
  $('#wallet-connect')?.addEventListener('click', () => run(async () => {
    const a = await connect();
    set(`Connected ${a}`);
    refreshAccountChain(cachedState);
  }));
  $('#wallet-add-network')?.addEventListener('click', () => run(async () => {
    await addQmsNetwork();
    set('QMS Testnet 2 added and selected in your wallet');
  }));
  $('#wallet-history-refresh')?.addEventListener('click', () => run(async () => {
    await refreshHistory();
    set('Transaction history refreshed');
  }));
  $('#wallet-deploy')?.addEventListener('click', () => run(async () => {
    set('Generating keys and deploying…');
    const s = await deploy({
      guardian1: $('#wallet-g1').value.trim(), guardian2: $('#wallet-g2').value.trim(),
      password: $('#wallet-pass').value,
    });
    set(`Deployed ${s.account} (leaf 0, nonce 0)`);
  }));
  $('#wallet-execute')?.addEventListener('click', () => run(async () => {
    set('Signing w=16 + Merkle proof…');
    const r = await execute({
      target: $('#wallet-target').value.trim(), data: $('#wallet-data').value.trim() || '0x',
      password: $('#wallet-pass').value,
    });
    set(`Executed ${r.hash}: nonce ${r.state.nonce}, leaf ${r.state.leaf_index}`);
  }));
  $('#wallet-unlock')?.addEventListener('click', () => run(async () => {
    const s = await unlock($('#wallet-pass').value);
    set(s ? `Unlocked ${s.account} (nonce ${s.nonce})` : 'No stored account yet');
  }));
  $('#wallet-rec-propose')?.addEventListener('click', () => run(async () => {
    set('Proposing recovery…');
    await proposeRecovery($('#wallet-rec-cur').value, $('#wallet-rec-next').value, $('#wallet-pass').value);
    set('Recovery proposed by guardian');
  }));
  $('#wallet-rec-approve')?.addEventListener('click', () => run(async () => {
    set('Approving recovery…');
    await approveRecovery($('#wallet-pass').value);
    set('Recovery approved by second guardian');
  }));
  $('#wallet-rec-execute')?.addEventListener('click', () => run(async () => {
    set('Executing recovery…');
    const r = await executeRecovery($('#wallet-pass').value);
    set(`Recovered ${r.hash}: leaf ${r.state.leaf_index}`);
  }));
  $('#wallet-lock')?.addEventListener('click', () => run(async () => {
    set('Locking account…');
    await lockAccount($('#wallet-pass').value);
    set('Locked account permanently');
  }));
  $('#wallet-export')?.addEventListener('click', () => {
    const raw = localStorage.getItem(STORE_KEY);
    if (!raw) { set('No local keystore to export', true); return; }
    const blob = new Blob([raw], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'quantumguard-final-wallet.json';
    a.click();
    URL.revokeObjectURL(a.href);
    set('Encrypted keystore exported');
  });
  $('#wallet-import')?.addEventListener('change', async (ev) => {
    const file = ev.target.files && ev.target.files[0];
    if (!file) return;
    try {
      const parsed = JSON.parse(await file.text());
      if (parsed.format !== 'quantumguard-web-state') throw new Error('not a QuantumGuard web keystore');
      saveLocal(parsed, STORE_KEY);
      set('Encrypted keystore imported; enter password and unlock');
    } catch (e) { set(`Error: ${e.message}`, true); }
  });
  $('#wallet-reset')?.addEventListener('click', () => { wipeWallet(); updateInfo(null); set('Local keystore removed'); });
  startRecoveryTicker();
  updateInfo(cachedState);
}
