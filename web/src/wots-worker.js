import {
  derivePrivate,
  derivePublic,
  signDigest,
  verifySignature,
  digits,
  bytesToHex,
  hexToBytes,
  concat,
  keccak,
  randomBytes,
  LEN,
} from './wots.js';

let priv = null;
let pub = null;

self.onmessage = (event) => {
  const { id, cmd, payload } = event.data;
  const progress = (phase, done, total = LEN) => {
    self.postMessage({ id, type: 'progress', phase, done, total });
  };
  try {
    if (cmd === 'keygen') {
      const seed = payload && payload.seed ? hexToBytes(payload.seed, 32) : randomBytes(32);
      progress('derive', 0);
      priv = derivePrivate(seed);
      pub = derivePublic(priv, (done, total) => progress('public', done, total));
      const pubBytes = concat(...pub);
      const result = {
        pubHex: bytesToHex(pubBytes),
        pubHash: '0x' + bytesToHex(keccak(pubBytes)),
      };
      self.postMessage({ id, type: 'result', result });
      return;
    }
    if (cmd === 'sign') {
      if (!priv || !pub) throw new Error('generate a practice key first');
      const digest = hexToBytes(payload.digest, 32);
      const sig = signDigest(priv, digest, (done, total) => progress('sign', done, total));
      const sigHex = bytesToHex(concat(...sig));
      const verified = verifySignature(pub, digest, sig);
      self.postMessage({
        id,
        type: 'result',
        result: { sigHex, digits: digits(digest), verified },
      });
      return;
    }
    throw new Error('unknown worker command');
  } catch (err) {
    self.postMessage({ id, type: 'error', message: err.message || String(err) });
  }
};
