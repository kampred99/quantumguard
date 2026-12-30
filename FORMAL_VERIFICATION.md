# Formal verification (Halmos)

Symbolic tests are in `test/WOTS16Formal.t.sol` and
`test/PQAccountFinalFormal.t.sol`, run in CI with:

```bash
halmos --contract WOTSDigitsFormal --loop 160
halmos --contract PQAccountFinalFormal
```

Properties use Solidity `assert` (Panic 0x01). Earlier versions used `require`;
Halmos treats a failed `require` as an ordinary revert/path filter, so those
checks were not actually failing the symbolic test. This has been corrected.

## WOTS digit and checksum properties (`WOTSDigitsFormal`)

Verified for symbolic `bytes32 digest`, all paths:
- w=16 digit extraction: every nibble matches the digest byte split, digits are
  `<= 15` (`check_w16_digits`).
- w=16 checksum: `csum = 64*15 - sum(d[0..63])`, packed into `d[64]`, `d[65]`,
  `d[66]` as base-16 with 3 digits, equals `csum` and is `<= 960`
  (`check_w16_checksum`).
- w=8 digit extraction: every digit equals `uint8(digest[i])`
  (`check_w8_digits`).
- w=8 checksum: `csum = 32*255 - sum(d[0..31])`, packed into `d[32]*256 + d[33]`,
  equals `csum` and is `<= 8160` (`check_w8_checksum`).

Checks are split so each SMT query stays tractable; all four run in CI.

## PQAccountFinal properties (`PQAccountFinalFormal`)

`PQAccountFinalFormal` inherits `PQAccountFinal` so the harness is the account
under test. Symbolic actors/roots/fields and concrete boundary timestamps yield:
- `lock()` succeeds only for the immutable admin; every other sender gets
  `NotAdmin` and state stays unlocked (`check_lock_only_admin`).
- After `lock()`, both `execute` and `executeRecovery` revert with
  `AccountLocked` even with quorum and delay satisfied
  (`check_locked_blocks_execute_and_recovery`).
- `proposeRecovery` accepts only a guardian with both roots non-zero, records
  exactly the proposer's approval flag and timestamp, and leaves roots/counters
  untouched (`check_propose_recovery_auth_and_validation`).
- `approveRecovery` rejects non-guardians, rejects calls before a proposal, and
  sets only the caller's flag (`check_approve_recovery`).
- `executeRecovery` at `proposedAt + recoveryDelay - 1` reverts `TooEarly` with
  state intact; at `proposedAt + recoveryDelay` it succeeds for any caller,
  rotates both roots, resets `leafIndex`, and clears all recovery fields
  (`check_execute_recovery_too_early`, `check_execute_recovery_at_delay`).
- A new guardian proposal clears stale approvals from the previous proposal;
  a non-guardian reproposal reverts `NotGuardian` and preserves the old proposal
  (`check_reproposal_clears_stale_approval`).
- `actionDigest` binds every field: changing target/value, nonce/deadline,
  leaf index/newNextRoot, currentRoot or calldata changes the digest (under the
  symbolic keccak collision-resistance model used by Halmos); equal inputs give
  equal digests (`check_action_digest_binds_*`).

## Scope and limits

`vm.warp` is called with concrete boundary timestamps because Halmos 0.3.3 does
not handle symbolic `warp` values reliably; symbolic callers and recovery roots
are covered. Full WOTS hash-chain verification loops and keccak preimage
arguments are not symbolically tractable and remain covered by Foundry
fuzz/invariant tests (`PQAccountFinalInvariant.t.sol`, `InvariantFuzz.t.sol`)
and should be included in the external audit.
