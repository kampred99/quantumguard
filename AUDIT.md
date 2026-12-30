# Audit readiness package

Prepared 22 December 2026 for an independent review of QuantumGuard v2.

> Status update 30 Dec 2026: the live Testnet 2 deployment is now the
> `PQAccountFinal` draft (w=16 WOTS, height-4 Merkle tree, deadline, admin,
> 2-guardian recovery). This package documents the earlier v2 bytecode; the
> final draft, `WOTS16Verifier.sol`, `qg_final.py`, `relayer.py` and `wallet.js`
> must be added to scope before booking the external audit.

## Scope

| Item | Value |
|---|---|
| Repository | `https://github.com/kampred99/quantumguard` |
| Branch | `main` |
| Deployed contract | `0x998CD3e6540bd9EdF2eaD2216B25203d1E15017f` |
| Network | QMS Testnet 2, chain 19480 |
| Solidity | 0.8.26, optimizer enabled (runs 200), evmVersion cancun |
| In scope | `contracts/PQAccount.sol`, `contracts/WOTSVerifier.sol` (v2; `PQAccountV3.sol` and `PQAccountTree.sol` are drafts, not deployed), `qg.py`, `keystore.py`, `monitor.py`, `indexer.py`, `web/src/wots.js`, `web/src/main.js` |
| Out of scope | QMS node/RPC/explorer, faucet, demo recording scripts |

## Build reproducibility

`python build_compile.py` writes `build/standard-input.json` (solc standard
JSON, exact input used for source verification) and `build/out.json`.

Checked on 22 December 2026:

- compiled runtime size: 2,250 bytes
- on-chain `eth_getCode` size: 2,250 bytes
- byte-for-byte match between compiled `deployedBytecode` and on-chain code: **true**
- QMSScan verification status: **Pass - Verified**
- Constructor arguments: `keccak256(pk_current)`, `keccak256(pk_next)` from the
  deployment transaction

To re-check:

```bash
python build_compile.py
python - <<'PY'
import json
from web3 import Web3
out = json.load(open("build/out.json"))
ff = out["contracts"]["PQAccount.sol"]["PQAccount"]["evm"]["deployedBytecode"]["object"]
w3 = Web3(Web3.HTTPProvider("https://rpc.testnet.qms.finance"))
code = w3.eth.get_code(Web3.to_checksum_address("0x998CD3e6540bd9EdF2eaD2216B25203d1E15017f")).hex().removeprefix("0x")
print("runtime match:", ff.lower() == code.lower())
PY
```

## Security invariants

| ID | Invariant |
|---|---|
| I-1 | `currentKeyHash`, `nextKeyHash`, and `nonce` change only when a valid WOTS signature verifies over `actionDigest(target, value, data, nonce, newNextHash)` |
| I-2 | After a successful call, `currentKeyHash` equals the previous `nextKeyHash`, `nextKeyHash` equals the signed `newNextHash`, and `nonce` increments by one |
| I-3 | A digest, signature, or `newNextHash` from a previous call cannot be accepted again (nonce and key rotation) |
| I-4 | No secret seed or private chain value is stored in contract storage, emitted in events, or required by verification |
| I-5 | If the target call reverts, the whole transaction reverts and the key rotation rolls back |
| I-6 | Key rotation happens before the external call, so a reentrant target cannot reuse the same signature |
| I-7 | Only the deployer can set `locked`; `locked` can never be cleared and blocks `execute` |
| I-8 | Zero `currentKeyHash`, `nextKeyHash`, or `newNextHash` is rejected |
| I-9 | `receive()` accepts QMS without changing authorization state |
| I-10 | `actionDigest` binds chain ID, account address, target, value, `keccak256(data)`, nonce, and `newNextHash` |

## Test evidence

- Foundry suite: 65 tests, all passing (`forge test`), including a stateful sequence fuzz test of mixed valid, junk, replay and lock attempts and a 2M gas budget test.
- Coverage (`forge coverage --report summary`):
  - `PQAccount.sol`: 100% lines, 100% statements, 100% branches, 100% functions
  - `WOTSVerifier.sol`: 92.31% lines, 94.74% statements, 100% branches; the only uncovered helper is `packedLength()` (not used on-chain)
  - Total: 96.67% lines, 97.37% statements, 100% branches
- Property/fuzz tests: digest field binding (128 runs), checksum digits (128 runs).
- Python tests: 35 unit tests across keystore, locks, WOTS, RPC failover, indexer, relayer validation, gas top-up planning.
- Differential vectors: Python-generated signatures checked by the JS signer (`web/tests/vectors.mjs`).
- E2E: Playwright checks live chain read, tx verification, browser signer, error state, keyboard, and mobile overflow.
- Live regression: web verifier checks tx `0xfac656a0…` against `actionDigest()` on-chain; `verify_account.py` and `monitor.py` both pass at nonce 3.

## Static analysis (Slither 0.11.6)

Run: `slither . --config-file slither.config.json` (91 detectors, 0 results after
documented exclusions). Full output before exclusions had 7 findings:

| Detector | Location | Disposition |
|---|---|---|
| arbitrary-send-eth | `PQAccount.execute` target.call | By design: the signed action chooses target and value; signature verification precedes the call |
| missing-zero-check | `execute` target | Sending to address(0) burns value only if the owner signs it; no privilege impact, left as is to keep bytecode unchanged |
| reentrancy-events | `ActionExecuted` after call | State rotation occurs before the call; only event ordering differs. No reentrancy risk |
| uninitialized-local | `WOTSVerifier.digits` `csum` | False positive: Solidity initializes uint256 locals to 0 |
| assembly | `WOTSVerifier.verify` calldata loads | Intentional for gas; reads fixed 32-byte chunks within bounds-checks on length |
| low-level-calls | `target.call` | Required for arbitrary account execution |
| immutable-states | `deployer` | Intentionally stored in storage so deployed bytecode is identical across deployments (documented in contract) |
| timestamp | `PQAccountV3.execute` deadline | Draft v3 only: deadline comparison is intended; miners can shift it by seconds, acceptable for a one-time signature expiry |
| incorrect-equality | `PQAccountV3` recovery | Draft v3 uses timestamp 0 as the no-proposal sentinel; strict equality is intentional |
| unindexed-event-address | recovery events | Non-critical informational event parameter; no on-chain logic reads logs |
| cyclomatic-complexity | `PQAccountTree.execute` | Draft multi-key contract: one function carries validation, Merkle proof, WOTS verify and root rotation; kept together to avoid extra external calls |

Exclusions are listed in `slither.config.json`. Any new detector result fails
review; the CI job runs Slither on every push.

## Accepted risks for the auditor to challenge

1. **One-time key management is off-chain.** Losing or cloning state can cause
   key reuse. Mitigations: preflight chain checks, pending tx persistence,
   encrypted keystore, encrypted backup. No social recovery.
2. **Deployer is a single EOA** with irreversible freeze power via `lock()`.
   Move to multisig or burn the role for mainnet.
3. **No upgrade path.** Migration requires a new account.
4. **Gas cost** is 1.79M to 1.91M per execute (measured), around 5% of a 36M block.
5. **WOTS parameter set** w=8, keccak256, 34 chains: 128-bit preimage security
  (85-bit under Grover). Not a signature scheme with reusable keys.
6. **Testnet only**, self-reviewed, not audited by a third party yet.

## Questions for the reviewer

- Is the public-domain-separated hash chain (`"QG-WOTS-v2" || i || prev`) sound
  for WOTS w=8 without per-key randomization? Check multi-target and related-key
  considerations for the fixed 34-chain layout.
- Is the two-byte base-256 checksum sufficient for the 1088-byte signature size?
- Can `execute` calldata aliasing or ABI decoding edge cases break the
  `keccak256(publicKey) == currentKeyHash` binding?
- Is the rotation-before-call ordering sufficient without a reentrancy guard?
- Does binding `newNextHash` remove all relayer substitution attacks, including
  the pre-committed next key path?
