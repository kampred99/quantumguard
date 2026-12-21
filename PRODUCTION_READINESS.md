# Production readiness

Status as of 22 December 2026. This file separates what is shipping in the
repository from what still blocks mainnet use.

## Done in the repository

| Area | Item | Evidence |
|---|---|---|
| Contract tests | 20 Foundry tests: rotation, replay, wrong nonce/key, tampered signature, swapped `newNextHash`, zero keys, reverting target rollback, reentrancy, lock, digest binding fuzz, checksum fuzz | `test/PQAccount.t.sol`, `forge test` |
| CI | Contracts, Python (compile, selftest, 13 unit tests), and web build on every push | `.github/workflows/ci.yml` |
| Key storage | Encrypted state envelope (scrypt N=32768 + AES-256-GCM), atomic 0600 writes, encrypted backup/export, restore | `keystore.py`, `qg.py encrypt-state/backup/restore`, `tests_py/test_keystore.py` |
| Signer safety | Pre-signing chain checks (`currentKeyHash`, `nextKeyHash`, `locked`), nonce-based rebuild, pending tx persistence and reconciliation, duplicate-sign refusal | `qg.py`, `demo/record.py`, `verify_account.py` |
| Attack regression | Critical flaws from v1 have code-level regression tests | `test/PQAccount.t.sol` (`testSwappedNextHashReverts`, `testBadSignatureReverts`) |
| Monitoring | Health check with JSON output, exit codes, webhook alerts, gas floor, state/chain comparison | `monitor.py` |
| Web | Static Cloudflare Pages build, CSP headers, live chain read, browser signer, live tx verifier | `web/`, `web/DESIGN.md`, `web/README.md` |
| Docs | Threat model, disclosure policy, runbook, legal templates, critical findings report | `THREAT_MODEL.md`, `SECURITY.md`, `RUNBOOK.md`, `LEGAL_TEMPLATES.md`, `CRITICAL_FINDINGS.md` |

## Still required before mainnet

| Priority | Item | Why it blocks production |
|---|---|---|
| P0 | Independent security audit of v2 bytecode | Self-review is not sufficient for a contract holding funds |
| P0 | Formal verification or property-based audit of WOTS checksum and digest | Removes trust in the implementation |
| P0 | Multisig or burned deployer key | Current deployer is a single EOA with permanent freeze power |
| P0 | Encrypted state in active use plus offline backup test | Plaintext state on an operator laptop is not acceptable for real funds |
| P0 | Recovery plan (guardian or timelock) or explicit irreversible-account notice | Lost state locks funds forever |
| P0 | Mainnet deployment only after QMS mainnet is live and stable | Testnet state can be reset |
| P1 | Multi-key tree (XMSS-style) or batched keys | One key rotation per transaction is heavy for daily use |
| P1 | Relayer service with private submission, queue, retries, and gas top-up | Exposes signatures to mempool and requires operator uptime |
| P1 | ERC-4337 account, bundler, constrained paymaster | Needed for users without QMS for gas |
| P1 | Browser keystore with passphrase/WebAuthn and deploy/execute flow | Current web page is a practice key and verifier demo, not a wallet |
| P1 | RPC failover list and independent block verification | Single public RPC is a single point of failure |
| P1 | Indexer for events and status page | No transaction history beyond the three recorded txs |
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
