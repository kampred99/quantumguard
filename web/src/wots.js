import { keccak_256 } from '@noble/hashes/sha3.js';

export const N = 32;
export const LEN1 = 32;
export const LEN2 = 2;
export const LEN = 34;
export const MAX_DIGIT = 255;
export const CHAIN_ID = 19480;
export const RPC = 'https://rpc.testnet.qms.finance';
export const RPC_LIST = ((import.meta.env && import.meta.env.VITE_QMS_RPC) || RPC)
  .split(',')
  .map((s) => s.trim())
  .filter(Boolean);
export const EXPLORER = 'https://testnet.qmsscan.io';
export const ACCOUNT = '0x998CD3e6540bd9EdF2eaD2216B25203d1E15017f';

export const TXS = [
  { label: 'Deploy', hash: '0xdfcd83a196482cea73427ce1994941861381d484f47e1c3bcaae38d1bf969b65', block: 189273, gas: 1070983, note: 'Contract creation' },
  { label: 'Execute', hash: '0xc156d8e4fae7c9861812b7976371905841045d2a84da49389fa09912ee484e8a', block: 189274, gas: 383402, note: 'leaf 0 to 1, nonce 0 to 1' },
  { label: 'Execute', hash: '0x31021dcc9c49eff7ce8ea6840e111cd5695fe4df5f2bbb8dc32a3973146404c9', block: 189353, gas: 327701, note: 'leaf 1 to 2, nonce 1 to 2' },
  { label: 'Execute', hash: '0x3b692c0db6cdf869e6c37c6857fab68066260e906944b964b4e30debdb0af705', block: 189380, gas: 343325, note: 'leaf 15, root rotation, nonce 15 to 16' },
  { label: 'Execute', hash: '0xb8ede0cd600907030a404aa3f70970ba0f8fc4d28d2de299eb5225fa1c182589', block: 189690, gas: 393487, note: 'leaf 0 to 1 after root rotation' },
  { label: 'Execute', hash: '0x4fcf9da1a9f661c44be7c0b627129434a21b3ef1cca7011819ce19bf51ec4bd7', block: 197094, gas: 365514, note: 'leaf 1 to 2, latest' },
];
const DOMAIN = new TextEncoder().encode('QG-WOTS-v2');

export function keccak(data) {
  return keccak_256(data);
}

export function concat(...parts) {
  const total = parts.reduce((n, p) => n + p.length, 0);
  const out = new Uint8Array(total);
  let off = 0;
  for (const p of parts) {
    out.set(p, off);
    off += p.length;
  }
  return out;
}

export function bytesToHex(bytes) {
  let s = '';
  for (const b of bytes) s += b.toString(16).padStart(2, '0');
  return s;
}

export function hexToBytes(hex, expectedLength) {
  const clean = String(hex).trim().replace(/^0x/i, '');
  if (clean.length % 2 !== 0 || /[^0-9a-fA-F]/.test(clean)) {
    throw new Error('hex input has an odd length or a non-hex character');
  }
  const out = new Uint8Array(clean.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(clean.slice(i * 2, i * 2 + 2), 16);
  if (expectedLength !== undefined && out.length !== expectedLength) {
    throw new Error(`expected ${expectedLength} bytes, got ${out.length}`);
  }
  return out;
}

export function step(index, prev) {
  const buf = new Uint8Array(DOMAIN.length + 1 + 32);
  buf.set(DOMAIN, 0);
  buf[DOMAIN.length] = index;
  buf.set(prev, DOMAIN.length + 1);
  return keccak(buf);
}

export function chain(base, index, k) {
  let v = base;
  for (let s = 0; s < k; s++) v = step(index, v);
  return v;
}

export function digits(digest) {
  const d = new Array(LEN);
  let csum = 0;
  for (let i = 0; i < LEN1; i++) {
    d[i] = digest[i];
    csum += MAX_DIGIT - digest[i];
  }
  d[LEN1] = (csum >> 8) & 0xff;
  d[LEN1 + 1] = csum & 0xff;
  return d;
}

export function derivePrivate(seed) {
  const priv = [];
  for (let i = 0; i < LEN; i++) {
    const buf = new Uint8Array(33);
    buf.set(seed, 0);
    buf[32] = i;
    priv.push(keccak(buf));
  }
  return priv;
}

export function derivePublic(priv, onProgress) {
  const pub = [];
  for (let i = 0; i < LEN; i++) {
    pub.push(chain(priv[i], i, MAX_DIGIT));
    if (onProgress) onProgress(i + 1, LEN);
  }
  return pub;
}

export function signDigest(priv, digest, onProgress) {
  const d = digits(digest);
  const sig = [];
  for (let i = 0; i < LEN; i++) {
    sig.push(chain(priv[i], i, d[i]));
    if (onProgress) onProgress(i + 1, LEN);
  }
  return sig;
}

export function bytesEqual(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a[i] ^ b[i];
  return diff === 0;
}

export function verifySignature(pub, digest, sig, onProgress) {
  const d = digits(digest);
  for (let i = 0; i < LEN; i++) {
    const v = chain(sig[i], i, MAX_DIGIT - d[i]);
    if (!bytesEqual(v, pub[i])) return false;
    if (onProgress) onProgress(i + 1, LEN);
  }
  return true;
}

function word32(value) {
  let n = BigInt(value);
  if (n < 0n || n > (1n << 256n) - 1n) throw new Error('value does not fit uint256');
  const out = new Uint8Array(32);
  for (let i = 31; i >= 0; i--) {
    out[i] = Number(n & 0xffn);
    n >>= 8n;
  }
  return out;
}

function addressWord(addr) {
  const bytes = hexToBytes(addr, 20);
  const out = new Uint8Array(32);
  out.set(bytes, 12);
  return out;
}

export function actionDigest({ chainId, account, target, value, data, nonce, newNextHash }) {
  const hash = keccak(concat(
    word32(chainId),
    addressWord(account),
    addressWord(target),
    word32(value),
    keccak(data),
    word32(nonce),
    hexToBytes(newNextHash, 32),
  ));
  return { digest: hash, dataHash: keccak(data) };
}

export function randomBytes(n) {
  const out = new Uint8Array(n);
  crypto.getRandomValues(out);
  return out;
}

// ------------------------------------------------------------- w=16 reference
export const W16_LEN = 67;
export const W16_MAX = 15;

export function w16Digits(digest) {
  const d = [];
  let csum = 0;
  for (let i = 0; i < 32; i++) {
    const hi = digest[i] >> 4;
    const lo = digest[i] & 0x0f;
    d.push(hi, lo);
    csum += (15 - hi) + (15 - lo);
  }
  d.push((csum >> 8) & 0xff, (csum >> 4) & 0x0f, csum & 0x0f);
  return d;
}

export function w16Keygen(seed) {
  const priv = [];
  for (let i = 0; i < W16_LEN; i++) priv.push(keccak(concat(seed, new Uint8Array([i]))));
  const pub = priv.map((p, i) => chain(p, i, W16_MAX));
  const pubBytes = concat(...pub);
  return { priv, pub, pubHex: bytesToHex(pubBytes), pubHash: '0x' + bytesToHex(keccak(pubBytes)) };
}

export function w16Sign(priv, digest) {
  const d = w16Digits(digest);
  return priv.map((p, i) => chain(p, i, d[i]));
}

export function w16Verify(pub, digest, sig) {
  const d = w16Digits(digest);
  for (let i = 0; i < W16_LEN; i++) {
    if (!bytesEqual(chain(sig[i], i, W16_MAX - d[i]), pub[i])) return false;
  }
  return true;
}
