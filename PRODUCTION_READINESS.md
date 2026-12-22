# Production readiness

Status as of 22 December 2026. This file separates what is shipping in the
repository from what still blocks mainnet use.

## Done in the repository

| Area | Item | Evidence |
|---|---|---|
| Contract tests | 59 Foundry tests (23 v2, 11 v3 deadline/admin/recovery draft, 6 multi-key tree draft), 96.67% line coverage for v2 (PQAccount 100%): rotation, replay, wrong nonce/key, tampered signature, swapped `newNextHash`, zero keys, reverting target rollback, reentrancy, lock, receive, digest binding fuzz, checksum fuzz, stateful action-sequence fuzz, 2M gas budget test | `test/PQAccount.t.sol`, `forge test`, `forge coverage` |
| Static analysis | Slither 0.11.6 clean under documented exclusions; 7 original findings dispositioned | `slither.config.json`, `AUDIT.md` |
| Audit package | Scope, invariants, bytecode match proof, reviewer questions | `AUDIT.md` |
| CI | Contracts (test + Slither), Python (selftest + 35 unit tests), web build, differential WOTS vectors, Playwright e2e on every push; manual web deploy workflow | `.github/workflows/ci.yml`, `.github/workflows/deploy-web.yml` |
| Key storage | Encrypted state envelope (scrypt N=32768 + AES-256-GCM), atomic 0600 writes, encrypted backup/export, restore drill, exclusive file lock against concurrent signers; operator state encrypted live with passphrase file at `~/.secrets/quantumguard_state_passphrase` | `keystore.py`, `qg.py`, `tests_py/test_keystore.py` |
| Signer safety | Pre-signing chain checks (`currentKeyHash`, `nextKeyHash`, `locked`), `eth_call` simulation before broadcast, pending tx persisted before broadcast and reconciled after, reverted-broadcast lockout, duplicate-sign refusal | `qg.py`, `demo/record.py`, `verify_account.py`, `CRYPTO_TRAINING_REVIEW.md` |
| Attack regression | Critical flaws from v1 have code-level regression tests | `test/PQAccount.t.sol` (`testSwappedNextHashReverts`, `testBadSignatureReverts`) |
| Monitoring | v2 `monitor.py`; v3 `monitor_final.py` checks roots/leaf/nonce/lock/pending/recovery/admin balance on live `0x998…017f`; encrypted `final_state.json` backup/restore drill passed | `monitor.py`, `monitor_final.py`, `keystore.py` |
| Relayer | HTTP relay with payload validation, eth_call simulation, rate limit, API key, gas wallet | `relayer.py`, `tests_py/test_relayer.py` |
| Deployment scripts | One-command deploy + QMSScan verification, irreversible lock helper, gas wallet top-up | `scripts/deploy_verify.py`, `scripts/lock.py`, `scripts/fund_gas.py` |
| v3 draft | `PQAccountV3.sol` (deadline + explicit admin + guardian recovery, 11 tests) and `PQAccountTree.sol` (Merkle multi-key with root rotation, 6 tests); not deployed or wired into CLI/web | `contracts/PQAccountV3.sol`, `contracts/PQAccountTree.sol`, `test/`, `V3_PLAN.md` |
| Indexing | Normalized tx history ledger from explorer API | `indexer.py` |
| Web | Static Cloudflare Pages build, CSP headers, live chain read, browser signer, live tx verifier, Playwright e2e and Python/JS differential vectors in CI | `web/`, `web/tests/`, `web/DESIGN.md` |
| Docs | Threat model, disclosure policy, runbook, legal templates, critical findings report, external checklist review | `THREAT_MODEL.md`, `SECURITY.md`, `RUNBOOK.md`, `LEGAL_TEMPLATES.md`, `CRITICAL_FINDINGS.md`, `CRYPTO_TRAINING_REVIEW.md` |

## Still required before mainnet

| Priority | Item | Why it blocks production |
|---|---|---|
| P0 | Independent security audit of v2 bytecode | Self-review is not sufficient for a contract holding funds |
| P0 | Formal verification or property-based audit of WOTS checksum and digest | Removes trust in the implementation |
| P0 | Multisig or burned deployer key | Current deployer is a single EOA with permanent freeze power |
| P0 | Verified offline copy of the encrypted backup | State is encrypted at rest; the restore drill passed, but no offline copy has been tested yet |
| P0 | Recovery plan (guardian or timelock) or explicit irreversible-account notice | Lost state locks funds forever |
| P0 | Mainnet deployment only after QMS mainnet is live and stable | Testnet state can be reset |
| P1 | Multi-key tree (XMSS-style) or batched keys | One key rotation per transaction is heavy for daily use |
| P1 | Relayer private submission endpoint, persistent queue, gas top-up | `relayer.py` exists but uses public RPC; signatures remain visible in public mempool |
| P1 | ERC-4337 account, bundler, constrained paymaster | Needed for users without QMS for gas |
| P1 | Browser keystore with passphrase/WebAuthn and deploy/execute flow | Current web page is a practice key and verifier demo, not a wallet |
| P1 | Independent block verification and second RPC provider | RPC failover list is implemented, but only one public QMS endpoint is known today |
| P2 | Gas optimisation and parameter study (w, hash, tree height) | Current execute is 1.4M to 1.8M gas |
| P2 | Load testing, bug bounty, incident drills | Operational readiness |
| P2 | Legal review of terms, privacy, and jurisdiction | Regulatory exposure with real funds |
| P2 | Migration path from v2 accounts to future scheme | Contract is immutable |

## Definition of production ready

1. Audited contract on QMS mainnet, source verified, deployer key in multisig or burned.
2. User keys stored encrypted client-side or on hardware, with tested backup and recovery.
3. Relayer/paymaster path with monitoring, alerting, and documented incident response.
4. Public security disclosure process, terms, and privacy policy reviewed by counsel.
5. At least one external user completes create, fund, execute, and recover flows without operator help.
