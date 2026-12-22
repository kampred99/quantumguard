import {
  keccak, concat, bytesToHex, hexToBytes, w16Keygen, w16Sign, w16Verify, W16_LEN,
} from './wots.js';

export const FINAL_SELECTOR = '0x' + bytesToHex(
  keccak(new TextEncoder().encode(
    'execute(address,uint256,bytes,uint256,uint256,uint256,bytes,bytes,bytes32[],bytes32)',
  )).slice(0, 4),
);
export const ACTION_DIGEST_SELECTOR = '0x' + bytesToHex(
  keccak(new TextEncoder().encode(
    'actionDigest(address,uint256,bytes,uint256,uint256,uint256,bytes32)',
  )).slice(0, 4),
);

function word32(value) {
  let v = BigInt(value);
  if (v < 0n) throw new Error('negative uint256');
  const out = new Uint8Array(32);
  for (let i = 31; i >= 0; i--) { out[i] = Number(v & 0xffn); v >>= 8n; }
  if (v !== 0n) throw new Error('uint256 overflow');
  return out;
}

function addressWord(addr) {
  const bytes = hexToBytes(addr, 20);
  const out = new Uint8Array(32);
  out.set(bytes, 12);
  return out;
}

function pad32(bytes) {
  const rem = bytes.length % 32;
  return rem === 0 ? bytes : concat(bytes, new Uint8Array(32 - rem));
}

function bytesTail(bytes) {
  return concat(word32(bytes.length), pad32(bytes));
}

export function finalActionDigest({
  chainId, account, target, value, data, nonce, deadline, idx, currentRoot, newNextRoot,
}) {
  return keccak(concat(
    word32(chainId),
    addressWord(account),
    addressWord(target),
    word32(value),
    keccak(data),
    word32(nonce),
    word32(deadline),
    word32(idx),
    hexToBytes(currentRoot, 32),
    hexToBytes(newNextRoot, 32),
  ));
}

export function encodeActionDigestCall({
  target, value, data, nonce, deadline, idx, newNextRoot,
}) {
  return '0x' + bytesToHex(concat(
    hexToBytes(ACTION_DIGEST_SELECTOR),
    addressWord(target),
    word32(value),
    word32(160),
    word32(nonce),
    word32(deadline),
    word32(idx),
    hexToBytes(newNextRoot, 32),
    word32(data.length),
    pad32(data),
  ));
}

export function encodeExecuteFinal({
  target, value, data, nonce, deadline, idx, signature, publicKey, proof, newNextRoot,
}) {
  const heads = 10;
  let offset = heads * 32;
  const dataOff = offset; offset += 32 + pad32(data).length;
  const sigOff = offset; offset += 32 + pad32(signature).length;
  const pubOff = offset; offset += 32 + pad32(publicKey).length;
  const proofOff = offset;

  return '0x' + bytesToHex(concat(
    hexToBytes(FINAL_SELECTOR),
    addressWord(target),
    word32(value),
    word32(dataOff),
    word32(nonce),
    word32(deadline),
    word32(idx),
    word32(sigOff),
    word32(pubOff),
    word32(proofOff),
    hexToBytes(newNextRoot, 32),
    bytesTail(data),
    bytesTail(signature),
    bytesTail(publicKey),
    word32(proof.length),
    concat(...proof.map((p) => hexToBytes(p, 32))),
  ));
}

function readWord(bytes, i) { return bytes.subarray(i * 32, (i + 1) * 32); }
function wordInt(word) { return BigInt('0x' + bytesToHex(word)); }
function readTail(args, off) {
  const len = Number(wordInt(args.subarray(off, off + 32)));
  return args.subarray(off + 32, off + 32 + len);
}
function splitProof(bytes) {
  const proof = [];
  for (let i = 0; i < bytes.length; i += 32) proof.push(bytes.subarray(i, i + 32));
  return proof;
}

export function decodeExecuteFinal(inputHex) {
  const bytes = hexToBytes(inputHex);
  if ('0x' + bytesToHex(bytes.slice(0, 4)) !== FINAL_SELECTOR) throw new Error('not a PQAccountFinal execute call');
  const args = bytes.subarray(4);
  const target = '0x' + bytesToHex(readWord(args, 0).subarray(12));
  const value = wordInt(readWord(args, 1));
  const data = readTail(args, Number(wordInt(readWord(args, 2))));
  const nonce = wordInt(readWord(args, 3));
  const deadline = wordInt(readWord(args, 4));
  const idx = wordInt(readWord(args, 5));
  const signature = readTail(args, Number(wordInt(readWord(args, 6))));
  const publicKey = readTail(args, Number(wordInt(readWord(args, 7))));
  const proofOff = Number(wordInt(readWord(args, 8)));
  const proofLen = Number(wordInt(args.subarray(proofOff, proofOff + 32)));
  const proofBytes = args.subarray(proofOff + 32, proofOff + 32 + proofLen * 32);
  const newNextRoot = '0x' + bytesToHex(readWord(args, 9));
  return {
    target, value, data, nonce, deadline, idx, signature, publicKey,
    proof: splitProof(proofBytes), newNextRoot,
  };
}

export function merkleRoot(leaves) {
  let level = leaves.map((l) => hexToBytes(l, 32));
  while (level.length > 1) {
    const next = [];
    for (let i = 0; i < level.length; i += 2) next.push(keccak(concat(level[i], level[i + 1])));
    level = next;
  }
  return '0x' + bytesToHex(level[0]);
}

export function merkleProof(leaves, idx) {
  let level = leaves.map((l) => hexToBytes(l, 32));
  let i = idx;
  const proof = [];
  while (level.length > 1) {
    proof.push('0x' + bytesToHex(level[i ^ 1]));
    const next = [];
    for (let j = 0; j < level.length; j += 2) next.push(keccak(concat(level[j], level[j + 1])));
    level = next;
    i >>= 1;
  }
  return proof;
}

export function verifyMerkleProof(leafHex, proofHex, idx, rootHex) {
  let node = hexToBytes(leafHex, 32);
  let i = idx;
  for (const sibling of proofHex) {
    const s = typeof sibling === 'string' ? hexToBytes(sibling, 32) : sibling;
    node = i % 2 === 0 ? keccak(concat(node, s)) : keccak(concat(s, node));
    i >>= 1;
  }
  return '0x' + bytesToHex(node) === rootHex.toLowerCase();
}

export function splitW16(bytes) {
  const out = [];
  for (let i = 0; i < W16_LEN; i++) out.push(bytes.subarray(i * 32, (i + 1) * 32));
  return out;
}

export function verifyFinalExecute(params, currentRoot, chainId, account) {
  const digest = finalActionDigest({
    chainId, account, target: params.target, value: params.value, data: params.data,
    nonce: params.nonce, deadline: params.deadline, idx: Number(params.idx),
    currentRoot, newNextRoot: params.newNextRoot,
  });
  const leafHex = '0x' + bytesToHex(keccak(params.publicKey));
  const proofOk = verifyMerkleProof(leafHex, params.proof, Number(params.idx), currentRoot);
  const sigOk = w16Verify(splitW16(params.publicKey), digest, splitW16(params.signature));
  return { digest: '0x' + bytesToHex(digest), leaf: leafHex, proofOk, sigOk };
}

export { w16Keygen, w16Sign, w16Verify };
