# QuantumGuard

A post-quantum account for the QMS testnet: transactions authorised by a
hash-based one-time signature instead of an ECDSA private key.

**Live on QMS Testnet (chain 19480):** [`0x998CD3e6540bd9EdF2eaD2216B25203d1E15017f`](https://testnet.qmsscan.io/address/0x998CD3e6540bd9EdF2eaD2216B25203d1E15017f) — source verified.

## Why

Every wallet we use today is owned by a key that can be recovered from public
data if a sufficiently large quantum computer runs Shor's algorithm. QMS
already plans for this (accounts upgradeable to PQ signatures, PQ finality in
v1). QuantumGuard is a working preview of that migration, built entirely inside
the EVM that QMS v1 runs today.

## Why hash-based

QMS v1 rejects blob transactions, so the KZG point-evaluation precompile is
inactive and lattice schemes (ML-DSA / Dilithium) cannot be verified on-chain.
Hash-based signatures need only `keccak256`, and hash preimage resistance is not
broken by Shor's algorithm.

| Scheme | On-chain on QMS v1 | Sig size | Verify gas |
|---|---|---|---|
| ECDSA (today) | yes | 65 B | ~3k |
| ML-DSA (lattice) | **no** — needs KZG | 2.4 KB | n/a |
| WOTS w=8 (this repo) | **yes** | 1088 B | ~1.8M |
| SPHINCS+ | yes | 8–17 KB | much higher |

See [`DESIGN.md`](DESIGN.md) for the parameter set, hash chain definition and
the limitations we state openly (one-time keys, gas, key management).

## What is in the box

```
contracts/
  WOTSVerifier.sol   # WOTS (w=8) verification, keccak-only
  PQAccount.sol      # account that executes calls after WOTS authorisation
qg.py                # key generation, signing, deploy, execute (web3.py)
build_compile.py     # reproducible compile + standard-JSON for verification
verification.json    # compiler settings used by QMSScan
```

## Live transactions

| Step | Tx | Gas |
|---|---|---|
| Deploy (verified, 189273) | `dfcd83a196482cea…` | 1,070,983 |
| Execute leaf 0 (189274) | `c156d8e4fae7c986…` | 383,402 |
| Execute leaf 1 (189353) | `31021dcc9c49eff7…` | 327,701 |
| Execute leaf 1→2, demo video (197094) | `0x4fcf9da1a9f661c4…` | 365,514 |
| Execute leaf 15 / root rotation (189380) | `3b692c0db6cdf869…` | 343,325 |

Account `nonce()` advances and `currentKeyHash()` changes after every execute:
the one-time key is burned and a pre-committed next key takes over.

## Security (v2, 18 Dec 2026)

The first deployment stored the WOTS signing seed on-chain and left the
next-key commitment outside the signed digest. Both are fixed in v2:

- the hash chain uses only public domain separation (`"QG-WOTS-v2"` + index);
  verification needs the public key endpoints, and no secret is stored or
  emitted on-chain
- `actionDigest` includes `newNextHash`, so a relayer cannot swap in a
  different next key
- checksum is the standard base-256 checksum, and zero keys are rejected

Details in `CRITICAL_FINDINGS.md`.

## Demo video

`demo/video/quantumguard-demo.webm` — recorded from a real run: the
transaction was broadcast to QMS Testnet and included on-chain during
recording. Re-record with `python demo/record.py --execute`.

## Run it…

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python build_compile.py          # compile to build/
python qg.py selftest            # sign/verify 20 random digests + tamper check
python qg.py deploy              # deploy a new PQAccount
python verify_account.py         # confirm local current+next keys == chain
python qg.py execute --to 0x...  # authorise a call with a WOTS signature
```

Contracts are covered by a Foundry suite (`forge test`, 59 tests, including a
stateful action-sequence fuzz test, a gas budget test, 11 tests for the v3
draft account and 6 tests for the Merkle multi-key draft) and the Python
tooling by 42 unit tests
(`python -m unittest discover -s tests_py`). CI runs both, Slither static
analysis, `npm audit`, the web build, differential WOTS vectors, Playwright e2e
checks, axe-core accessibility checks and Lighthouse CI on every push.

Set `QG_KEY` (private key of a funded testnet account) or put it in
`deployer.key`. Get testnet QMS from `https://faucet.testnet.qms.finance`.

## Key storage and monitoring

State holds WOTS secrets. Encrypt it with scrypt + AES-256-GCM and keep an
encrypted backup:

```bash
export QG_PASSPHRASE_FILE=~/.secrets/quantumguard_state_passphrase   # or QG_PASSPHRASE
python qg.py encrypt-state                 # prompts for a passphrase if no file/env
python qg.py backup --out qg-backup.json   # encrypted copy
python qg.py restore --in qg-backup.json --force
python qg.py execute --to 0x...
```

State-mutating commands hold an exclusive file lock on `account_state.json`
so two signers cannot use the same one-time key. The operator state is
encrypted at rest; the passphrase file lives outside the repo at mode 0600.

Automation:

```bash
python scripts/deploy_verify.py            # deploy + QMSScan source verification
python scripts/deploy_verify.py --verify-only
python scripts/lock.py                     # freeze with deployer key (irreversible)
python relayer.py --port 8787              # HTTP relay API, simulation before send
python scripts/fund_gas.py --min 0.5 --amount 1.0 --dry-run   # gas wallet top-up (final admin default)
python scripts/backup_offline.py --keep 14 # verified encrypted backup + rotation
python scripts/restore_drill.py --backup ~/quantumguard-backups/final_state-<ts>.json --state final_state.json
python scripts/relayer_loadtest.py --jobs 200 --workers 20 --fault-topup 1 --fault-relay 1
```

`relayer.py` exposes `POST /relay` for pre-signed `execute` requests. It pays
gas from the relayer key, simulates with `eth_call`, validates payload lengths,
targets only the configured account, applies a rate limit and optional API key.
It never sees the owner's WOTS secret.

`python monitor_final.py` checks the live `PQAccountFinal` `final_state.json`
(roots, leaf index, nonce, lock, pending deploy/tx, recovery proposal/delay,
admin gas balance; exits 0/1/2) and can POST alerts to `QMS_ALERT_WEBHOOK`. `python monitor.py` checks RPC, contract code, both key hashes, lock state,
pending transactions, and gas wallet balance. It exits 0 when healthy, 1 on
alert, 2 on error, and can POST alerts to `QMS_ALERT_WEBHOOK`.

`python indexer.py --out history.json` builds a normalized transaction ledger
from the QMSScan explorer API; it defaults to `final_state.json`
(`QG_FINAL_STATE` / `--state` override) and falls back to `account_state.json`.

Set `QMS_RPC` to a comma-separated list (for example
`https://primary,https://backup`) and the Python tooling, web build, and monitor
try each endpoint in order.

## Production status and docs

- `PRODUCTION_READINESS.md`: what is done and what still blocks mainnet
- `AUDIT.md`: scope, invariants, coverage, Slither dispositions, reviewer questions
- `THREAT_MODEL.md`: assets, actors, mitigations, residual risks
- `SECURITY.md`: disclosure process and scope
- `RUNBOOK.md`: operator procedures and incident response
- `LEGAL_TEMPLATES.md`: terms and privacy starting points (not legal advice)
- `CRITICAL_FINDINGS.md`: the two v1 flaws with proofs and fixes
- `BUG_BOUNTY.md`: internal bounty findings and fixes
- `CRYPTO_TRAINING_REVIEW.md`: storage viewer run and signature checklist review
- `GAS_STUDY.md`: measured w=8 vs w=16 verification gas
- `FORMAL_VERIFICATION.md`: Halmos symbolic proofs for w=8/w=16 digit checksums
- `web/src/final.js`: browser ABI + Merkle + w16 verification for `PQAccountFinal`
- `V3_PLAN.md`: deadline, multi-key tree, admin model, recovery backlog (`contracts/PQAccountV3.sol` is a tested draft, not deployed)

## Web demo

`web/` is a static multi-page Vite site for QMS Testnet 2: `/` for the live
contract overview, `/verify/` for the transaction verifier, `/wallet/` for the
draft wallet with transaction history and recovery countdown, `/security/` for
reports and limitations, and `/docs/` for the WOTS explanation, practice signer
and CLI commands. It reads the live contract from the public RPC, reads wallet
history from the QMSScan explorer API, runs the WOTS signer in a Web Worker,
and verifies recorded `execute` transactions in the browser.

```bash
cd web && npm install && npm run build   # output dist/
```

Cloudflare Pages settings and headers are in `web/README.md`.

## Limitations

- **One-time keys.** WOTS signs one digest per key. `PQAccount` rotates keys
  after every use; reuse would allow forgery. Production systems need an XMSS
  tree or a stateless scheme (SPHINCS+).
- **Gas.** ~1.8M per authorisation, about 5% of a QMS block. Fine for a
  preview, too heavy for routine high-frequency use.
- **Not a protocol feature.** QMS v1 has no native PQ accounts or finality
  layer. This runs entirely in user contracts.
- **Not audited.** Testnet demonstration only.

## Roadmap

1. Done: contracts, verification library, Foundry + Python tests, verified
   Testnet 2 deployment, web demo, encrypted state, monitoring, threat model.
2. Next: independent audit, multisig or burned deployer, multi-key tree,
   relayer with private submission, browser deploy/execute flow, ERC-4337.
3. Later: mainnet after QMS mainnet, bug bounty, legal review, load testing.

See `PRODUCTION_READINESS.md` for the full checklist.

## Licence

MIT.

The demo video is recorded from a live `PQAccountFinal` execute transaction on QMS Testnet 2.
