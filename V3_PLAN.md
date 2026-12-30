# v3 design backlog (before the next contract)

Status 22 Dec 2026: consolidated draft `contracts/PQAccountFinal.sol` combines
w=16 WOTS + Merkle tree + deadline + explicit admin + guardian recovery
(7 tests; full execute gas measured at 484,557 for w=16 + tree height 2).
Individual draft contracts also remain. `qg_final.py` wires the consolidated
draft to a CLI (deploy, verify, execute, recover-propose/approve/execute, lock)
with w=16 signing and Merkle proof generation in `final_state.json`.
`web/src/wallet.js` + `#wallet` UI provide a draft injected-wallet flow
(connect, deploy height 2, execute with w=16 + Merkle proof, encrypted state
via `web/src/keystore.js`), covered by `web/tests/wallet-e2e.mjs` with a mock
EIP-1193 provider. Wallet UI includes recovery propose/approve/execute and lock;
`qg_final.py deploy` persists `pending_deploy` before broadcast and reconciles on rerun.
`tests_e2e/anvil_e2e.py` (CI job `anvil-e2e`) deploys, executes all 4 leaves,
rotates root, and runs guardian recovery on local Anvil chain 19480.
Halmos formal tests in `test/WOTS16Formal.t.sol` prove w=8/w=16 digit and
checksum properties symbolically, and `test/PQAccountFinalFormal.t.sol` proves
lock authorization/freeze, guardian recovery flow/timing and action-digest field
binding (`FORMAL_VERIFICATION.md`), all wired into CI. `web/src/final.js` adds browser ABI encode/decode, actionDigest, Merkle root/proof
and signature verification checks, covered by `web/tests/final.mjs` in CI.
`web/src/keystore.js` implements browser-encrypted state (PBKDF2-SHA256 210k + AES-256-GCM, localStorage helpers) with 5 node tests in CI.
`qg_final.py execute` holds the state lock and persists `pending_tx` before
broadcast, matching the live v2 signer safety. Leaf definition is `keccak256(raw publicKey bytes)` in both Python and JS
(matching the Solidity contract).
`contracts/PQAccountV3.sol` adds deadline + explicit admin (7 tests).
`contracts/PQAccountTree.sol` adds a configurable-height Merkle tree of WOTS
keys with leaf index tracking, pre-committed next root rotation and next-root
commitment (6 tests). `PQAccountV3.sol` also carries the 2-guardian timelocked recovery from item 4.
None is deployed or wired into the CLI/web. Item 5 gas study is in
`GAS_STUDY.md`: w=16 verify measured 524,272 gas vs 1,822,251 for w=8 (3.48x
cheaper, about 1.26M net saving per execute at ~34k extra calldata).

v2 (`0x998CD3e6540bd9EdF2eaD2216B25203d1E15017f`) is frozen and source verified.
Any change below requires a new contract, new tests, new verification, and a new
external audit. Decide which items enter v3 before booking the audit.

## Contract changes

1. **Deadline in `actionDigest` (implemented in draft `PQAccountV3.sol`).** Add `uint256 deadline` and
   `error Expired()`. The digest becomes
   `keccak256(abi.encode(chainid, address(this), target, value, keccak256(data), nonce, newNextHash, deadline))`.
   Reject `block.timestamp > deadline`. Closes the "leaked signature stays valid
   forever" low finding from `CRYPTO_TRAINING_REVIEW.md`.
2. **Multi-key tree (XMSS-style) (implemented draft in `PQAccountTree.sol`, test height 2 = 4 leaves; height 1..8 configurable).** Commit a Merkle root of one-time keys
   (for example 16 or 256 leaves) plus a pre-committed next root. Each execute
   reveals the used leaf index, its WOTS signature and the Merkle auth path,
   then increments an on-chain leaf counter. Reseed commits a new root. This
   replaces key material every 16 or 256 actions instead of every action and
   cuts the number of rotation transactions.
3. **Admin model (implemented in draft `PQAccountV3.sol`: immutable admin argument, zero allowed).** Constructor takes an explicit `admin`; allow `admin = 0`
   (no freeze) or a multisig/timelock address. Current v2 deployer is a single
   EOA with irreversible `lock()`.
4. **Recovery (implemented draft in `PQAccountV3.sol`: two guardians, delay, owner execute cancels).** Guardian quorum or timelock can rotate to a new
   root after a delay. Must be bounded (no guardian can move funds directly)
   and abortable by the current key.
5. **Gas study before freezing parameters.** Benchmark w=8 vs w=16/w=2 and
   tree heights 4/8; pick the best verification gas and signature size for QMS
   block limits. Consider `executeBatch` only if it can stay bound to one
   digest and one counter increment.

## Off-chain follow-ups that do not need a new contract

- Relayer service (`relayer.py`) uses public RPC today; add a private
  submission endpoint or private mempool when one is available.
- Browser wallet: connect MetaMask/Rabby, create/encrypt a keystore in the
  browser (WebCrypto), deploy and execute without the CLI.
- ERC-4337 adapter: draft `contracts/PQAccount4337.sol` adds `validateUserOp`
  bound to `userOpHash`, leaf proof and w=16 signature, plus `execute4337`
  gated by EntryPoint + one-time approved hash; 9 Foundry tests with a mock
  EntryPoint. Bundler/paymaster and real EntryPoint deployment remain.
- Indexer feeding a public status/history page.
- Formal verification with Halmos/Lean for the digest/rotation invariants.
- Top-up automation for the gas wallet and relayer monitoring.
