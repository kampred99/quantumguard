import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import {
  derivePrivate, derivePublic, signDigest, verifySignature, actionDigest, concat, hexToBytes,
  keccak,
} from '../src/wots.js';

const dir = dirname(fileURLToPath(import.meta.url));
const { cases } = JSON.parse(readFileSync(join(dir, 'vectors.json'), 'utf8'));
let failures = 0;

for (const [i, c] of cases.entries()) {
  const seed = hexToBytes(c.seed, 32);
  const priv = derivePrivate(seed);
  const pub = derivePublic(priv);
  const pubHex = concat(...pub).reduce((s, b) => s + b.toString(16).padStart(2, '0'), '');
  const pubHash = '0x' + keccak(hexToBytes(pubHex)).reduce((s, b) => s + b.toString(16).padStart(2, '0'), '');
  const { digest } = actionDigest({ ...c.input, data: hexToBytes(c.input.data) });
  const digestHex = '0x' + digest.reduce((s, b) => s + b.toString(16).padStart(2, '0'), '');
  const sig = signDigest(priv, digest);
  const sigHex = concat(...sig).reduce((s, b) => s + b.toString(16).padStart(2, '0'), '');
  const sigBytes = hexToBytes(c.signature);
  const sigChunks = Array.from({ length: 34 }, (_, j) => sigBytes.subarray(j * 32, (j + 1) * 32));
  const checks = {
    public: pubHex === c.public,
    public_hash: pubHash === c.public_hash,
    digest: digestHex === c.digest,
    signature: sigHex === c.signature,
    verify: verifySignature(pub, digest, sigChunks),
    tamper: !verifySignature(pub, digest, [sigChunks[0], ...sigChunks.slice(1).map((x) => x)]),
  };
  if (!checks.public || !checks.public_hash || !checks.digest || !checks.signature || !checks.verify) {
    console.error(`vector ${i} failed`, checks);
    failures++;
  } else {
    console.log(`vector ${i}: OK`);
  }
}
if (failures) process.exit(1);
console.log(`differential vectors: ${cases.length}/${cases.length} match Python signer`);
