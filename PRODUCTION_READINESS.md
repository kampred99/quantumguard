# Production readiness

Status as of 30 December 2026. This file separates what is shipping in the
repository from what still blocks mainnet use.

## Done in the repository

| Area | Item | Evidence |
|---|---|---|
| Live contract | `PQAccountFinal` on QMS Testnet 2 (`0x998…017f`, chain 19480), source verified: w=16 WOTS, height-4 Merkle tree with root rotation, deadline, explicit admin, 2-guardian timelocked recovery; 19 successful transactions (1 deploy + 18 executes), 0 failed | `contracts/PQAccountFinal.sol`, `verification.json`, `https://quantumguard-alpha.vercel.app/history/` |
| Contract tests | 65 Foundry tests: v2 rotation/replay/attack regression, v3 deadline/admin/recovery, Merkle tree, gas study, fuzz, stateful PQAccount invariant and stateful PQAccountFinal execute/recovery-cancel/unauthorized-lock invariant fuzz | `test/`, `forge test` |
| Static analysis | Slither 0.11.6 clean under documented exclusions; findings dispositioned | `slither.config.json`, `AUDIT.md` |
| Formal verification | Halmos symbolic proofs (using `assert`/Panic 0x01) for w=8/w=16 digit extraction/checksum packing, PQAccountFinal lock authorization/freeze, guardian propose/approve/recovery timing/stale-approval clearing and actionDigest field binding; stateful invariant fuzz covers execute/rotation/cancel | `test/WOTS16Formal.t.sol`, `test/PQAccountFinalFormal.t.sol`, `FORMAL_VERIFICATION.md` |
| Audit package | Scope, invariants, bytecode match proof, reviewer questions | `AUDIT.md` |
| CI | Contracts (test + Slither + Halmos), Python (selftest + 55 unit tests), web (`npm audit`, build, differential vectors, Playwright e2e including wallet provider quirks, axe WCAG, Lighthouse CI), Anvil e2e (CLI, relayer through a full root rotation, and browser wallet deploy/execute/recovery/lock) on every push | `.github/workflows/ci.yml`, `.github/workflows/deploy-web.yml` |
| Key storage | Encrypted state envelope (scrypt N=32768 + AES-256-GCM), atomic 0600 writes, encrypted backup/export, restore drill, exclusive file lock; live operator state encrypted with passphrase file outside repo; daily encrypted backup + rotation cron (keep 14) | `keystore.py`, `scripts/backup_offline.py`, `scripts/restore_drill.py`, `tests_py/` |
| Signer safety | Pre-signing chain checks, `eth_call` simulation before broadcast, pending tx persisted before broadcast and reconciled after, reverted-broadcast lockout, duplicate-sign refusal | `qg.py`, `qg_final.py`, `verify_account.py`, `CRYPTO_TRAINING_REVIEW.md` |
| Attack regression | Critical flaws from v1 have code-level regression tests; internal bug bounty findings fixed | `test/PQAccount.t.sol`, `BUG_BOUNTY.md`, `CRITICAL_FINDINGS.md` |
| Monitoring | `monitor_final.py` checks roots/leaf/nonce/lock/pending/recovery+delay/admin balance, supports webhook alerts and optional relayer `/health` checks (unreachable, failed jobs, queue depth); cron every 15 min on the live state | `monitor_final.py`, `RUNBOOK.md` |
| Relayer | HTTP relay with validation, eth_call simulation, rate limit, API key, private-RPC option, persistent SQLite queue, exponential-backoff retries, gas top-up, `/health` job stats; load/fault-injection test and real Anvil integration test | `relayer.py`, `scripts/relayer_loadtest.py`, `tests_e2e/relayer_anvil_e2e.py` |
| Deployment/ops scripts | One-command deploy + QMSScan verification, irreversible lock helper, gas top-up defaulting to final admin, offline backup/rotation, restore drill | `scripts/deploy_verify.py`, `scripts/lock.py`, `scripts/fund_gas.py`, `scripts/backup_offline.py`, `scripts/restore_drill.py` |
| Contract drafts | `PQAccountV3.sol`, `PQAccountTree.sol`, `PQAccount4337.sol` with Foundry tests (not deployed) | `contracts/`, `test/`, `V3_PLAN.md` |
| Indexing | Normalized transaction ledger from QMSScan explorer API, defaulting to `final_state.json`; public `/history/` page with live explorer fetch and `history.json` fallback | `indexer.py`, `web/history/`, `web/src/history.js` |
| Web | Static multi-page Vite site on Vercel: `/`, `/history/`, `/verify/`, `/wallet/`, `/security/`, `/docs/`; CSP/HSTS headers, live chain read, browser verifier, encrypted draft wallet with balance/history/recovery countdown, gas estimation with safe fallbacks, account-switch/chain-switch event handling, EIP-3326/3085 chain add only on unknown-chain errors, user-rejection surfacing, real MetaMask extension check, Anvil browser wallet e2e, Playwright e2e, axe and Lighthouse in CI | `web/`, `web/tests/`, `web/DESIGN.md` |
| Incident drill | Non-destructive drill exercises backup/restore, wrong passphrase, state lock, tampered-root monitor alert, webhook delivery and signer preflight refusal; last result 6/6 | `scripts/incident_drill.py`, `INCIDENT_DRILL.md` |
| Docs | README, application draft, migration path, threat model, disclosure policy, runbook, legal templates, critical findings, gas study, formal notes | `*.md` |

## Still required before mainnet

| Priority | Item | Why it blocks production |
|---|---|---|
| P0 | Independent security audit of `PQAccountFinal`, Python tooling and browser wallet | Self-review is not sufficient for a contract holding funds |
| P0 | Formal verification of the full execute path (WOTS hash-chain/Merkle proof composition, rotation and recovery cancellation) | Checksum/digit, lock, recovery-transition and digest-field binding proofs exist (with symbolic-keccak assumption and concrete boundary timestamps); full WOTS verification loops, Merkle proof composition and execute-cancel composition still rest on fuzz/invariant tests and audit |
| P0 | Multisig or burned admin key | Current admin is a single EOA with permanent freeze power |
| P0 | Verified offline copy of the encrypted backup on a second machine/offline media | Local + encrypted mirror on `G:\Airdrop\quantumguard-backups` both pass restore drill; still move a copy to a fully offline medium |
| P0 | Recovery plan for lost local state | Wallet UI now explicitly warns that losing both keystore/password loses the account and locking is permanent; guardian recovery only rotates on-chain roots. Operator backup/restore runbook exists, but no way exists to recover a lost local keystore |
| P0 | Mainnet deployment only after QMS mainnet is live and stable | Testnet state can be reset |
| P1 | Real MetaMask/Rabby transaction run on a funded testnet account (connect, deploy, execute, recovery) | Opt-in real MetaMask extension test covers injection, live read and tx verification; mock-provider e2e covers unknown chain 4902/message, user rejection and Rabby-style providers; Anvil browser-wallet e2e covers deploy/execute/recovery/lock. Full extension approval automation was attempted but MetaMask v13 side-panel confirmations hit an extension port error under Playwright and MV2/MV3-old builds no longer load or scuttle Playwright; the funded approval flow remains a manual run |
| P1 | ERC-4337 bundler and constrained paymaster | Adapter hardened (sender/nonce binding, stale-approval clearing, missingAccountFunds forwarding, custom TargetReverted) with 9 Foundry tests incl. full 4-leaf rotation; no bundler/paymaster deployed |
| P1 | Independent block verification and second RPC provider | RPC failover list is implemented and tested; QMS documents only one public endpoint, so a second provider needs a dRPC key or self-hosted QMS node |
| P1 | Public bug bounty and incident drills | Operational readiness with external researchers |
| P2 | Legal review of terms, privacy, and jurisdiction | Regulatory exposure with real funds |

## Definition of production ready

1. Audited contract on QMS mainnet, source verified, admin key in multisig or burned.
2. User keys stored encrypted client-side or on hardware, with tested backup and recovery.
3. Relayer/paymaster path with monitoring, alerting, and documented incident response.
4. Public security disclosure process, terms, and privacy policy reviewed by counsel.
5. At least one external user completes create, fund, execute, and recover flows without operator help.
