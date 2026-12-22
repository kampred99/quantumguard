import { initWalletUI } from './wallet.js';
import {
  ACCOUNT,
  CHAIN_ID,
  RPC_LIST,
  keccak,
  concat,
  bytesToHex,
  hexToBytes,
  actionDigest,
  verifySignature,
  randomBytes,
} from './wots.js';

const $ = (selector, root = document) => root.querySelector(selector);
const enc = new TextEncoder();

function selector(signature) {
  return '0x' + bytesToHex(keccak(enc.encode(signature)).subarray(0, 4));
}

const SEL = {
  currentKeyHash: selector('currentKeyHash()'),
  nextKeyHash: selector('nextKeyHash()'),
  nonce: selector('nonce()'),
  locked: selector('locked()'),
  deployer: selector('deployer()'),
  actionDigest: selector('actionDigest(address,uint256,bytes,uint256,bytes32)'),
  execute: selector('execute(address,uint256,bytes,uint256,bytes,bytes,bytes32)'),
};

function shortHex(hex, head = 10, tail = 6) {
  const clean = String(hex).replace(/^0x/, '');
  if (clean.length <= head + tail + 2) return '0x' + clean;
  return '0x' + clean.slice(0, head) + '…' + clean.slice(-tail);
}

function formatInt(value) {
  return BigInt(value).toLocaleString('en-US');
}

/* ---------------------------------------------------------------- RPC */
let rpcId = 1;

async function rpcOnce(url, method, params, timeoutMs) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ jsonrpc: '2.0', id: rpcId++, method, params }),
      signal: controller.signal,
    });
    if (!res.ok) {
      const detail = await res.text().catch(() => '');
      throw new Error(`RPC returned HTTP ${res.status}${detail ? `: ${detail.slice(0, 140)}` : ''}`);
    }
    const body = await res.json();
    if (body.error) throw new Error(body.error.message || 'RPC error');
    return body.result;
  } catch (err) {
    if (err && err.name === 'AbortError') throw new Error('RPC request timed out');
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

async function rpc(method, params = [], timeoutMs = 15000) {
  let lastError = null;
  for (const url of RPC_LIST) {
    try {
      return await rpcOnce(url, method, params, timeoutMs);
    } catch (err) {
      lastError = err;
    }
  }
  throw lastError || new Error('no RPC endpoint configured');
}

async function ethCall(to, data) {
  const result = await rpc('eth_call', [{ to, data }, 'latest']);
  if (!result || result === '0x') throw new Error('contract returned no data');
  return result;
}

function bytes32FromCall(hex) {
  return '0x' + hex.slice(2, 66).toLowerCase();
}

function uintFromCall(hex) {
  return BigInt('0x' + hex.slice(2, 66)).toString();
}

/* ---------------------------------------------------------------- live state */
let nonceTouched = false;

async function loadLive() {
  const status = $('#live-status');
  const data = $('#live-data');
  const heroState = $('#hero-state');
  const heroDot = $('#hero-dot');
  const refresh = $('#refresh-live');

  refresh.disabled = true;
  status.classList.remove('is-error');
  status.textContent = 'Reading the chain from the public RPC…';
  heroState.textContent = 'Reading the chain';
  heroDot.className = 'state-dot';

  try {
    const [blockHex, curHex, nextHex, nonceHex, lockedHex, deployerHex] = await Promise.all([
      rpc('eth_blockNumber'),
      ethCall(ACCOUNT, SEL.currentKeyHash),
      ethCall(ACCOUNT, SEL.nextKeyHash),
      ethCall(ACCOUNT, SEL.nonce),
      ethCall(ACCOUNT, SEL.locked),
      ethCall(ACCOUNT, SEL.deployer),
    ]);

    const block = Number(BigInt(blockHex));
    const nonce = uintFromCall(nonceHex);
    const locked = uintFromCall(lockedHex) !== '0';
    const deployer = '0x' + deployerHex.slice(26, 66).toLowerCase();
    const current = bytes32FromCall(curHex);
    const next = bytes32FromCall(nextHex);

    $('#val-deployer').textContent = deployer;
    $('#val-nonce').textContent = nonce;
    $('#val-locked').textContent = locked ? 'Yes, the deployer froze the account' : 'No';
    $('#val-current').textContent = current;
    $('#val-next').textContent = next;
    $('#val-chain').textContent = `${CHAIN_ID} (0x${CHAIN_ID.toString(16)})`;
    $('#val-block').textContent = formatInt(block);
    data.hidden = false;

    $('#hero-nonce').textContent = nonce;
    $('#hero-key').textContent = shortHex(current, 14, 8);
    $('#hero-key').title = current;
    heroState.textContent = locked ? 'Live, account frozen' : 'Live on QMS Testnet 2';
    heroDot.className = 'state-dot is-live';
    status.classList.remove('is-error');
    status.textContent = `Read from the chain at block ${formatInt(block)}.`;

    if (!nonceTouched) $('#nonce').value = nonce;
  } catch (err) {
    status.classList.add('is-error');
    status.textContent = `Could not read the chain: ${err.message}. Check your connection and press Read the chain again.`;
    heroState.textContent = 'Chain read failed';
    heroDot.className = 'state-dot is-error';
  } finally {
    refresh.disabled = false;
  }
}

/* ---------------------------------------------------------------- signer worker */
const worker = new Worker(new URL('./wots-worker.js', import.meta.url), { type: 'module' });
let workerSeq = 1;
const pending = new Map();

worker.onmessage = (event) => {
  const msg = event.data;
  const entry = pending.get(msg.id);
  if (!entry) return;
  if (msg.type === 'progress') {
    if (entry.onProgress) entry.onProgress(msg);
    return;
  }
  pending.delete(msg.id);
  if (msg.type === 'result') entry.resolve(msg.result);
  else entry.reject(new Error(msg.message || 'worker failed'));
};

worker.onerror = (event) => {
  for (const entry of pending.values()) entry.reject(new Error(event.message || 'worker crashed'));
  pending.clear();
};

function callWorker(cmd, payload, onProgress) {
  const id = workerSeq++;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject, onProgress });
    worker.postMessage({ id, cmd, payload });
  });
}

let keyReady = false;
let signerBusy = false;

function setSignerStatus(text, isError = false) {
  const el = $('#signer-status');
  el.textContent = text;
  el.classList.toggle('is-error', isError);
}

function progressText(msg) {
  if (msg.phase === 'derive') return 'Splitting the secret seed into 34 chain starting points…';
  if (msg.phase === 'public') return `Hashing the 34 public chains: ${msg.done} of ${msg.total}.`;
  return `Walking the chains with the digest digits: ${msg.done} of ${msg.total}.`;
}

function renderDigits(digits) {
  const grid = $('#chain-grid');
  grid.textContent = '';
  digits.forEach((digit, index) => {
    const cell = document.createElement('div');
    cell.className = 'cell' + (index >= 32 ? ' is-checksum' : '');
    cell.setAttribute('role', 'listitem');
    cell.setAttribute('aria-label', `Chain ${index}, digit ${digit}`);
    const i = document.createElement('span');
    i.className = 'cell-i';
    i.textContent = String(index).padStart(2, '0');
    const d = document.createElement('span');
    d.className = 'cell-d';
    d.textContent = String(digit);
    cell.append(i, d);
    grid.append(cell);
  });
  $('#chain-caption').textContent =
    '34 digits from the signed digest. Cells 00 to 31 are message digits; 32 and 33 are the checksum.';
}

async function generateKey() {
  if (signerBusy) return;
  signerBusy = true;
  $('#gen-key').disabled = true;
  $('#sign-btn').disabled = true;
  keyReady = false;
  setSignerStatus('Generating a practice key in the Web Worker…');
  try {
    const result = await callWorker('keygen', {}, (msg) => setSignerStatus(progressText(msg)));
    keyReady = true;
    $('#out-pubhash').textContent = result.pubHash;
    $('#out-digest').textContent = 'Not computed yet';
    $('#out-siglen').textContent = '0 bytes';
    $('#out-verify').textContent = 'Not run';
    $('#chain-grid').textContent = '';
    $('#chain-caption').textContent =
      'Chain digits appear here after signing. Digits 0 to 31 come from the digest; 32 and 33 are the checksum.';
    setSignerStatus('Practice key ready. It exists only in this tab. Press Sign the digest to run the WOTS signer.');
  } catch (err) {
    setSignerStatus(`Error: ${err.message}`, true);
  } finally {
    signerBusy = false;
    $('#gen-key').disabled = false;
    $('#sign-btn').disabled = !keyReady;
  }
}

async function signCurrentDigest(event) {
  event.preventDefault();
  if (signerBusy) return;
  if (!keyReady) {
    setSignerStatus('Error: generate a practice key first.', true);
    return;
  }
  signerBusy = true;
  $('#gen-key').disabled = true;
  $('#sign-btn').disabled = true;
  setSignerStatus('Reading the form fields…');
  try {
    const target = $('#target').value.trim();
    if (!/^0x[0-9a-fA-F]{40}$/.test(target)) throw new Error('target address must be 0x followed by 40 hex digits');
    const valueText = $('#value').value.trim();
    const nonceText = $('#nonce').value.trim();
    if (!/^\d+$/.test(valueText)) throw new Error('value must be a non-negative integer');
    if (!/^\d+$/.test(nonceText)) throw new Error('nonce must be a non-negative integer');
    const newNext = $('#new-next').value.trim();
    if (!/^(0x)?[0-9a-fA-F]{64}$/.test(newNext)) throw new Error('new next-key hash must be 32 bytes of hex');
    const data = hexToBytes($('#call-data').value.trim() || '0x');

    const { digest } = actionDigest({
      chainId: CHAIN_ID,
      account: ACCOUNT,
      target,
      value: BigInt(valueText),
      data,
      nonce: BigInt(nonceText),
      newNextHash: newNext,
    });
    const digestHex = '0x' + bytesToHex(digest);

    const result = await callWorker('sign', { digest: digestHex }, (msg) => setSignerStatus(progressText(msg)));
    $('#out-digest').textContent = digestHex;
    $('#out-siglen').textContent = `${result.sigHex.length / 2} bytes`;
    $('#out-verify').textContent = result.verified
      ? 'Verified locally: the signature walks back to the public key'
      : 'Failed: the signature does not match the public key';
    $('#out-verify').className = result.verified ? 'is-good' : 'is-bad';
    renderDigits(result.digits);
    setSignerStatus('Signed one digest. The public key was checked against the signature locally.');
  } catch (err) {
    setSignerStatus(`Error: ${err.message}`, true);
  } finally {
    signerBusy = false;
    $('#gen-key').disabled = false;
    $('#sign-btn').disabled = !keyReady;
  }
}

/* ---------------------------------------------------------------- verify tx */
function readWord(bytes, index) {
  return bytes.subarray(index * 32, (index + 1) * 32);
}

function wordToInt(word) {
  return BigInt('0x' + bytesToHex(word));
}

function decodeExecute(inputHex) {
  const bytes = hexToBytes(inputHex);
  const hex = bytesToHex(bytes);
  if (hex.slice(0, 8) !== SEL.execute.slice(2)) {
    throw new Error('this transaction is not an execute(...) call');
  }
  const args = bytes.subarray(4);
  if (args.length < 7 * 32) throw new Error('calldata is too short for execute(...)');

  const readBytes = (offset) => {
    if (offset + 32 > args.length) throw new Error('calldata offset points past the end');
    const length = Number(wordToInt(args.subarray(offset, offset + 32)));
    const start = offset + 32;
    if (length < 0 || start + length > args.length) throw new Error('calldata bytes length is out of range');
    return args.subarray(start, start + length);
  };

  const targetWord = readWord(args, 0);
  const target = '0x' + bytesToHex(targetWord.subarray(12));
  const value = wordToInt(readWord(args, 1));
  const dataOffset = Number(wordToInt(readWord(args, 2)));
  const nonce = wordToInt(readWord(args, 3));
  const sigOffset = Number(wordToInt(readWord(args, 4)));
  const pkOffset = Number(wordToInt(readWord(args, 5)));
  const newNextHash = '0x' + bytesToHex(readWord(args, 6));

  const data = readBytes(dataOffset);
  const signature = readBytes(sigOffset);
  const publicKey = readBytes(pkOffset);

  if (signature.length !== 1088) throw new Error(`signature is ${signature.length} bytes, expected 1088`);
  if (publicKey.length !== 1088) throw new Error(`public key is ${publicKey.length} bytes, expected 1088`);

  return { target, value, data, nonce, newNextHash, signature, publicKey };
}

function chunk34(bytes) {
  const out = [];
  for (let i = 0; i < 34; i++) out.push(bytes.subarray(i * 32, (i + 1) * 32));
  return out;
}

function pad32(bytes) {
  const rem = bytes.length % 32;
  if (rem === 0) return bytes;
  return concat(bytes, new Uint8Array(32 - rem));
}

function encodeActionDigestCall({ target, value, data, nonce, newNextHash }) {
  const word = (n) => {
    let v = BigInt(n);
    const out = new Uint8Array(32);
    for (let i = 31; i >= 0; i--) {
      out[i] = Number(v & 0xffn);
      v >>= 8n;
    }
    return out;
  };
  const targetBytes = concat(new Uint8Array(12), hexToBytes(target));
  return '0x' + bytesToHex(concat(
    hexToBytes(SEL.actionDigest),
    targetBytes,
    word(value),
    word(160),
    word(nonce),
    hexToBytes(newNextHash),
    word(data.length),
    pad32(data),
  ));
}

async function verifyTransaction(event) {
  event.preventDefault();
  const button = $('#verify-btn');
  const status = $('#verify-status');
  const results = $('#verify-results');
  const hash = $('#verify-hash').value.trim();
  status.classList.remove('is-error');
  if (!/^0x[0-9a-fA-F]{64}$/.test(hash)) {
    status.classList.add('is-error');
    status.textContent = 'Error: a transaction hash is 0x followed by 64 hex digits.';
    return;
  }
  button.disabled = true;
  status.textContent = 'Fetching the transaction from the chain…';
  try {
    const tx = await rpc('eth_getTransactionByHash', [hash]);
    if (!tx) throw new Error('no transaction with that hash exists on chain 19480');
    if (!tx.to) throw new Error('this is a contract creation transaction, not an execute(...) call');
    const decoded = decodeExecute(tx.input);
    status.textContent = 'Rebuilding the digest and checking the 34 chains locally…';
    await new Promise((resolve) => setTimeout(resolve, 20));

    const { digest } = actionDigest({
      chainId: CHAIN_ID,
      account: tx.to,
      target: decoded.target,
      value: decoded.value,
      data: decoded.data,
      nonce: decoded.nonce,
      newNextHash: decoded.newNextHash,
    });
    const digestHex = '0x' + bytesToHex(digest);
    const valid = verifySignature(chunk34(decoded.publicKey), digest, chunk34(decoded.signature));

    const onchain = await ethCall(tx.to, encodeActionDigestCall(decoded));
    const matches = onchain.toLowerCase() === digestHex;

    $('#v-block').textContent = formatInt(BigInt(tx.blockNumber));
    $('#v-from').textContent = tx.from;
    $('#v-target').textContent = decoded.target;
    $('#v-nonce').textContent = decoded.nonce.toString();
    $('#v-siglen').textContent = `${decoded.signature.length} bytes`;
    $('#v-pubhash').textContent = '0x' + bytesToHex(keccak(decoded.publicKey));
    $('#v-digest').textContent = digestHex;
    const matchEl = $('#v-match');
    matchEl.textContent = matches ? 'Yes, actionDigest() returns the same bytes32' : 'No, the digests differ';
    matchEl.className = matches ? 'is-good' : 'is-bad';
    const validEl = $('#v-valid');
    validEl.textContent = valid ? 'Valid, all 34 chains reach the public key endpoints' : 'Invalid, at least one chain does not match';
    validEl.className = valid ? 'is-good' : 'is-bad';
    results.hidden = false;
    status.textContent = `Checked ${shortHex(hash, 12, 8)} at block ${formatInt(BigInt(tx.blockNumber))}.`;
  } catch (err) {
    status.classList.add('is-error');
    status.textContent = `Could not verify this transaction: ${err.message}.`;
  } finally {
    button.disabled = false;
  }
}

/* ---------------------------------------------------------------- init */
function init() {
  $('#new-next').value = '0x' + bytesToHex(randomBytes(32));
  $('#refresh-live').addEventListener('click', loadLive);
  $('#nonce').addEventListener('input', () => {
    nonceTouched = true;
  });
  $('#gen-key').addEventListener('click', generateKey);
  $('#signer-form').addEventListener('submit', signCurrentDigest);
  $('#verify-form').addEventListener('submit', verifyTransaction);
  loadLive();
  initWalletUI();
}

init();
