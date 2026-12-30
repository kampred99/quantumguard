import assert from 'node:assert/strict';
import { recoveryCountdown, formatCountdown, parseExplorerHistory } from '../src/wallet.js';

const pending = recoveryCountdown(1000, 172800, 3700);
assert.equal(pending.proposed, true);
assert.equal(pending.ready, false);
assert.equal(pending.remaining, 172800 - 2700);

const ready = recoveryCountdown(1000, 60, 2000);
assert.deepEqual(ready, { proposed: true, ready: true, remaining: 0 });

assert.deepEqual(recoveryCountdown(0, 60, 2000), { proposed: false, ready: false, remaining: 0 });
assert.equal(formatCountdown(172800), '2d 0h 0m');
assert.equal(formatCountdown(3661), '1h 1m 1s');
assert.equal(formatCountdown(125), '2m 5s');

const rows = parseExplorerHistory({
  result: [
    { hash: '0xaa', blockNumber: '10', from: '0xABC', to: '0xDEF', gasUsed: '345000', isError: '0', txreceipt_status: '1', timeStamp: '1' },
    { hash: '0xbb', blockNumber: '11', from: '0xABC', to: '', gasUsed: '1', isError: '1', timeStamp: '2' },
  ],
});
assert.equal(rows.length, 2);
assert.equal(rows[0].from, '0xabc');
assert.equal(rows[0].gasUsed, 345000);
assert.equal(rows[0].failed, false);
assert.equal(rows[1].failed, true);
assert.equal(parseExplorerHistory({ message: 'No transactions found', result: 'No transactions found' }).length, 0);

console.log('[PASS] recovery countdown and explorer history helpers');
