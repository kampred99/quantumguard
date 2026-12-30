import assert from 'node:assert/strict';
import { parseExplorerRows, parseLedger, summarize, kindFor, formatTime } from '../src/history.js';

const fromExplorer = parseExplorerRows({
  result: [
    { hash: '0xaa', blockNumber: '20', from: '0xABC', to: '0x998CD3e6540bd9EdF2eaD2216B25203d1E15017f', gasUsed: '345000', isError: '0', txreceipt_status: '1', timeStamp: '1798594700' },
    { hash: '0xbb', blockNumber: '10', from: '0xABC', to: '', gasUsed: '1070983', isError: '1', timeStamp: '1797911254' },
  ],
});
assert.equal(fromExplorer.length, 2);
assert.equal(fromExplorer[0].from, '0xabc');
assert.equal(fromExplorer[1].failed, true);
assert.equal(kindFor(fromExplorer[0]), 'Execute');
assert.equal(kindFor(fromExplorer[1]), 'Deploy');

const fromLedger = parseLedger({
  transactions: [
    { hash: '0xcc', block: 20, from: '0xABC', to: '', gas_used: 100, status: 1, timestamp: 1798594700 },
    { hash: '0xdd', block: 21, from: '0xDEF', to: '0x998cd3e6540bd9edf2ead2216b25203d1e15017f', gas_used: 200, status: 0, timestamp: 1798594800 },
  ],
});
assert.equal(fromLedger[0].gasUsed, 100);
assert.equal(fromLedger[1].failed, true);
assert.deepEqual(summarize([...fromExplorer, ...fromLedger]), {
  count: 4, failed: 2, totalGas: 345000 + 1070983 + 100 + 200, latestBlock: 21, firstBlock: 10,
});
assert.match(formatTime(1798594700), /^\d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC$/);
console.log('[PASS] public history parsing and summary helpers');
