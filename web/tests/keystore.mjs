import { encryptState, decryptState } from '../src/keystore.js';

const state = {
  account: '0x8a42e69FA0ED8D5f83E9AFA09da490C717630888',
  height: 2,
  current_keys: [{ seed: 'aa'.repeat(32), public: 'bb'.repeat(32) }],
  leaf_index: 0,
};
let fails = 0;
const check = (n, ok, d = '') => { console.log(`[${ok ? 'PASS' : 'FAIL'}] ${n}${d ? ': ' + d : ''}`); if (!ok) fails++; };

const env = await encryptState(state, 'correct horse battery staple');
check('envelope format', env.format === 'quantumguard-web-state' && env.kdf === 'pbkdf2-sha256');
check('plaintext secret absent', !JSON.stringify(env).includes('aa'.repeat(32)) && !JSON.stringify(env).includes('bb'.repeat(32)));
const out = await decryptState(env, 'correct horse battery staple');
check('roundtrip decrypt matches', JSON.stringify(out) === JSON.stringify(state));

let wrong = false;
try { await decryptState(env, 'wrong passphrase'); } catch { wrong = true; }
check('wrong passphrase rejected', wrong);

const tampered = { ...env, ciphertext: env.ciphertext.slice(0, -4) + 'AAAA' };
let bad = false;
try { await decryptState(tampered, 'correct horse battery staple'); } catch { bad = true; }
check('tampered ciphertext rejected', bad);

const env2 = await encryptState(state, 'correct horse battery staple');
check('fresh salt and nonce per encryption', env.salt !== env2.salt && env.nonce !== env2.nonce && env.ciphertext !== env2.ciphertext);

if (fails) process.exit(1);
console.log('web keystore: all checks passed');
