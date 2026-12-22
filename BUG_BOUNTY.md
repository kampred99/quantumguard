# Internal bug bounty review (drafts)

Scope: all contracts in `contracts/`, especially v3/final drafts, plus relayer and web signer.

## Finding 1 (Medium, fixed): stale guardian approval carried over to a new recovery proposal

In `PQAccountV3.proposeRecovery` and `PQAccountFinal.proposeRecovery`, replacing an
existing proposal did not reset the other guardian's approval flag. Sequence:
guardian1 proposes, guardian2 approves, guardian1 calls `proposeRecovery` again
with different roots. The old `recoveryGuardian2 = true` remained, so guardian1
alone could execute recovery after the delay.

Fix: `proposeRecovery` now sets both flags strictly from the caller
(`recoveryGuardian1 = msg.sender == guardian1; recoveryGuardian2 = ...`).
Regression tests added in `test/PQAccountV3.t.sol` and
`test/PQAccountFinal.t.sol` (`testStaleApprovalDoesNotCarryOver`).

## Finding 2 (High, fixed): ERC-4337 adapter callData layout was incompatible with a real EntryPoint

`PQAccount4337.validateUserOp` decoded `op.callData` as raw arguments
(target, value, data, deadline, idx, signature, ...), but EntryPoint executes
`op.callData` as a function call on the account. The mock EntryPoint called
`execute4337` directly, hiding the mismatch. It also passed `userOpHash` as an
argument to `execute4337`, which is circular because `userOpHash` commits to
`callData`.

Fix: `op.callData` is now `abi.encodeCall(execute4337, (target, value, data))`;
WOTS payload (deadline, idx, newNextRoot, signature, publicKey, proof) lives in
`op.signature`; `validateUserOp` verifies the selector and binds `userOpHash`,
checks and stores approved target/value/data hash, and `execute4337(target,
value,data)` only accepts the exact stored call from the EntryPoint and consumes
the approval. Mock EntryPoint now executes `op.callData` via low-level call.
Tests updated (`test/PQAccount4337.t.sol`).

## Checked and clean

- v2 `PQAccount`/`WOTSVerifier`: 23 tests incl. invariant fuzz and replay/tamper cases; Slither clean.
- `PQAccountFinal`: deadline, leaf index, Merkle proof, root rotation, replay, recovery cancellation.
- `PQAccountTree`: proof/index/next-root rules.
- `qg_final.py`: leaf = keccak256(raw publicKey) matches Solidity; state lock + pending_tx before broadcast.
- `web/src/final.js`: selector/digest/encode/decode/proof/w16 vectors match Python.

Total Foundry suite after fixes: 59 tests passing.
