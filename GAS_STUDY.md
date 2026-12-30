# Gas study: WOTS w=8 vs w=16 (measured 22 Dec 2026)

Benchmark: `test/GasStudy.t.sol`, Foundry local EVM, `forge test --match-contract GasStudyTest -vv`.
Both verifiers use the same `"QG-WOTS-v2"` domain step and a real signature over
one digest; the w=8 number is the production `WOTSVerifier.sol`, the w=16 number
is a test-only reference library (`WOTS16Ref`).

| Parameter | w=8 (legacy v2) | w=16 (live PQAccountFinal draft) |
|---|---|---|
| Chains (len) | 34 | 67 (64 message nibbles + 3 checksum) |
| Max steps per chain | 255 | 15 |
| Signature size | 1,088 bytes | 2,144 bytes |
| Public key size | 1,088 bytes | 2,144 bytes |
| Measured verify gas | 1,822,251 | 524,272 |
| Verify cost vs w=8 | 100% | 28.8% (3.48x cheaper) |

Extra calldata cost for the larger signature/public key is roughly
`(2144-1088)*2*16 = ~34k` gas at 16 gas per non-zero calldata byte, so net
saving per execute is about **1.26M gas (about 70%)**.

Recommendation for v3: move to w=16 (or benchmark w=32 next) before freezing
the contract. The Merkle tree adds only 2 keccak256 per proof level (height 4
= 8 hashes, negligible versus the WOTS verification).

Caveat: this bench measures verification only, not full `execute` calldata
cost or prover keygen cost. A full w=16 `PQAccount` draft and external audit
are still required before deployment.


## Full execute (consolidated w=16 + tree height 2)

`test/PQAccountFinal.t.sol::testExecuteGasUnderBudget` measures a complete
`execute` (deadline, nonce, leaf index, 2-level Merkle proof, w=16 verify,
root/leaf storage updates) at **484,557 gas**, versus about 1.7-1.8M for the
earlier w=8 v2 account. Signature/public key calldata cost is not included in the
Foundry EVM measurement budget (calldata gas depends on tx encoding).
