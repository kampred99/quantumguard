# Security policy

## Supported deployment

| Item | Value |
|---|---|
| Network | QMS Testnet 2, chain 19480 |
| Contract | `0x8a42e69FA0ED8D5f83E9AFA09da490C717630888` |
| Version | v2 (18 December 2026) |
| Source verification | QMSScan, solc 0.8.26, optimizer 200 |

The first build had two critical flaws (seed stored on-chain, next-key
commitment outside the signed digest). Both are fixed in v2. Details and proofs
are in `CRITICAL_FINDINGS.md`.

## Reporting a vulnerability

Please do not open a public issue for a live vulnerability.

1. Send a short report to the maintainer contact listed on the repository
   profile (or open a private GitHub security advisory on
   `geimonline/quantumguard`).
2. Include: affected file or contract, impact, reproduction steps or a local
   simulation, and a suggested fix if you have one.
3. Use a local fork or `eth_call` simulation against Testnet 2. Do not move
   funds from accounts you do not own and do not run denial-of-service tests.

Expected response within 3 business days. This is a self-funded testnet
project; no paid bounty is advertised at this time, and no payment is implied
by submitting a report.

## Scope

In scope:
- `contracts/PQAccount.sol`, `contracts/WOTSVerifier.sol`
- `qg.py`, `keystore.py`, `verify_account.py`, `monitor.py`
- `web/` signer and verifier

Out of scope:
- QMS protocol, RPC, explorer, and faucet
- Test accounts and keys that are not yours
- The known limitation that WOTS keys are one-time by design
- Issues requiring a compromised browser, OS, or physical access

## Safe harbour

We will not pursue legal action against good-faith research that stays within
the scope above, avoids privacy violations and service disruption, and gives
us reasonable time to fix the issue before disclosure.
