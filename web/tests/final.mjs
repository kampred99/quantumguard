import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import {
  finalActionDigest, merkleRoot, merkleProof, verifyMerkleProof, encodeExecuteFinal,
  decodeExecuteFinal, verifyFinalExecute, FINAL_SELECTOR,
} from '../src/final.js';
import { hexToBytes, w16Keygen, w16Sign, w16Verify, concat, bytesToHex } from '../src/wots.js';

const dir = dirname(fileURLToPath(import.meta.url));
const v = JSON.parse(readFileSync(join(dir, 'final_vectors.json'), 'utf8'));
const hex = (b) => '0x' + bytesToHex(b);
let fails = 0;
const check = (name, ok, detail = '') => { console.log(`[${ok ? 'PASS' : 'FAIL'}] ${name}${detail ? ': ' + detail : ''}`); if (!ok) fails++; };

check('selector matches Solidity ABI', FINAL_SELECTOR === v.selector, FINAL_SELECTOR);

const digest = finalActionDigest({
  chainId: v.chainId, account: v.account, target: v.target, value: v.value,
  data: hexToBytes(v.data), nonce: v.nonce, deadline: v.deadline, idx: v.idx,
  currentRoot: v.currentRoot, newNextRoot: v.newNextRoot,
});
check('actionDigest matches Python vector', hex(digest) === v.digest, hex(digest).slice(0, 18));

const params = {
  target: v.target, value: v.value, data: hexToBytes(v.data), nonce: v.nonce,
  deadline: v.deadline, idx: v.idx, signature: hexToBytes(v.signature),
  publicKey: hexToBytes(v.publicKey), proof: v.proof, newNextRoot: v.newNextRoot,
};
const encoded = encodeExecuteFinal(params);
const decoded = decodeExecuteFinal(encoded);
check('encode/decode execute roundtrip',
  decoded.target.toLowerCase() === v.target.toLowerCase() &&
  decoded.value === BigInt(v.value) && decoded.idx === BigInt(v.idx) &&
  decoded.deadline === BigInt(v.deadline) && decoded.nonce === BigInt(v.nonce) &&
  bytesToHex(decoded.signature) === v.signature && bytesToHex(decoded.publicKey) === v.publicKey &&
  decoded.proof.length === v.proof.length && hex(decoded.data) === v.data &&
  decoded.newNextRoot === v.newNextRoot);

const verified = verifyFinalExecute(decoded, v.currentRoot, v.chainId, v.account);
check('w16 signature + Merkle proof verify', verified.sigOk && verified.proofOk, verified.digest.slice(0, 18));
check('digest from decode matches vector', verified.digest === v.digest);

const leaves = [v.leaf, '0x' + 'aa'.repeat(31) + '01', '0x' + 'aa'.repeat(31) + '02', '0x' + 'aa'.repeat(31) + '03'.slice(-2)];
check('proof verification helper', verifyMerkleProof(v.leaf, v.proof, v.idx, v.currentRoot));
check('root helper consistent', merkleRoot(leaves) === merkleRoot(leaves));

const key = w16Keygen(hexToBytes('44'.repeat(32), 32));
const sig = w16Sign(key.priv, digest);
check('w16 signer verifies', w16Verify(key.pub, digest, sig));

if (fails) process.exit(1);
console.log('final vectors: all checks passed');
