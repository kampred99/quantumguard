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
export const ACCOUNT = '0x8a42e69FA0ED8D5f83E9AFA09da490C717630888';

export const TXS = [
  {
    label: 'Deploy',
    hash: '0x84c22076b6c5f89abd0baa7bd56b2e8d038851ec6642c975ad728728aea6e743',
    block: 187624,
    gas: 609418,
    note: 'Contract creation',
  },
  {
    label: 'Execute',
    hash: '0xbb1a7596dde5bcb78f688a10749786b112e480aa0462ae0e480050dc41365415',
    block: 187633,
    gas: 1907890,
    note: 'nonce 0 to 1, empty call',
  },
  {
    label: 'Execute',
    hash: '0x2ea58476e71e5274688f57bf186b66b67e615318efc77efc2d3ebe9b163ab050',
    block: 187636,
    gas: 1788247,
    note: 'nonce 1 to 2, empty call',
  },
  {
    label: 'Execute',
    hash: '0xfac656a0f0c66c14ffc05bb41d538e8d585b2eb4e3b8580b624c6b45c24ea949',
    block: 187774,
    gas: 1788283,
    note: 'nonce 2 to 3, recorded for the demo video',
  },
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
