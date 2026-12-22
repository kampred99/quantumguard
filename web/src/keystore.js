// Browser-side encrypted keystore for PQAccountFinal state (WebCrypto).
// PBKDF2-SHA256 (210k iters) -> AES-256-GCM. Format mirrors the Python envelope
// loosely but is intentionally versioned separately for the browser.

const FORMAT = 'quantumguard-web-state';
const VERSION = 1;
const ITERATIONS = 210000;

const enc = new TextEncoder();
const dec = new TextDecoder();

function b64(bytes) {
  let s = '';
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s);
}
function unb64(text) {
  const bin = atob(text);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}
function random(n) { const b = new Uint8Array(n); crypto.getRandomValues(b); return b; }

async function deriveKey(password, salt, iterations = ITERATIONS) {
  const base = await crypto.subtle.importKey('raw', enc.encode(password), 'PBKDF2', false, ['deriveKey']);
  return crypto.subtle.deriveKey(
    { name: 'PBKDF2', salt, iterations, hash: 'SHA-256' },
    base,
    { name: 'AES-GCM', length: 256 },
    false,
    ['encrypt', 'decrypt'],
  );
}

export async function encryptState(state, password) {
  if (!password) throw new Error('passphrase required');
  const salt = random(16);
  const nonce = random(12);
  const key = await deriveKey(password, salt);
  const plaintext = enc.encode(JSON.stringify(state));
  const aad = enc.encode(`${FORMAT}:${VERSION}`);
  const ciphertext = new Uint8Array(await crypto.subtle.encrypt(
    { name: 'AES-GCM', iv: nonce, additionalData: aad }, key, plaintext,
  ));
  return {
    format: FORMAT, version: VERSION, kdf: 'pbkdf2-sha256', iterations: ITERATIONS,
    salt: b64(salt), nonce: b64(nonce), ciphertext: b64(ciphertext),
  };
}

export async function decryptState(envelope, password) {
  if (!envelope || envelope.format !== FORMAT || envelope.version !== VERSION) {
    throw new Error('unsupported keystore format');
  }
  const salt = unb64(envelope.salt);
  const nonce = unb64(envelope.nonce);
  const key = await deriveKey(password, salt, envelope.iterations || ITERATIONS);
  const aad = enc.encode(`${FORMAT}:${VERSION}`);
  try {
    const plaintext = await crypto.subtle.decrypt(
      { name: 'AES-GCM', iv: nonce, additionalData: aad }, key, unb64(envelope.ciphertext),
    );
    return JSON.parse(dec.decode(plaintext));
  } catch {
    throw new Error('wrong passphrase or corrupted keystore');
  }
}

export function saveLocal(envelope, key = 'quantumguard.state') {
  localStorage.setItem(key, JSON.stringify(envelope));
}
export function loadLocal(key = 'quantumguard.state') {
  const raw = localStorage.getItem(key);
  return raw ? JSON.parse(raw) : null;
}
export function clearLocal(key = 'quantumguard.state') {
  localStorage.removeItem(key);
}
