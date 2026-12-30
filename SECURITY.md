# Security policy

## Supported deployment

| Item | Value |
|---|---|
| Network | QMS Testnet 2, chain 19480 |
| Contract | `0x998CD3e6540bd9EdF2eaD2216B25203d1E15017f` |
| Version | v3 draft `PQAccountFinal` (live on Testnet 2); v2 is historical |
| Source verification | QMSScan, solc 0.8.26, optimizer 200 |

The live `PQAccountFinal` draft adds w=16 WOTS, a height-4 Merkle tree with
root rotation, deadline-bound digests, explicit admin and 2-guardian timelocked
recovery. The first build had two critical flaws (seed stored on-chain,
next-key commitment outside the signed digest); both were fixed in v2 and the
regression tests remain in the suite. Details and proofs are in
`CRITICAL_FINDINGS.md`.

## Reporting a vulnerability

Please do not open a public issue for a live vulnerability.

1. Send a short report to the maintainer contact listed on the repository
   profile (or open a private GitHub security advisory on
   `kampred99/quantumguard`).
2. Include: affected file or contract, impact, reproduction steps or a local
   simulation, and a suggested fix if you have one.
3. Use a local fork or `eth_call` simulation against Testnet 2. Do not move
   funds from accounts you do not own and do not run denial-of-service tests.

Expected response within 3 business days. This is a self-funded testnet
project; no paid bounty is advertised at this time, and no payment is implied
by submitting a report.

## Scope

In scope:
- `contracts/PQAccountFinal.sol`, `contracts/WOTS16Verifier.sol` (live draft)
- historical `contracts/PQAccount.sol`, `contracts/WOTSVerifier.sol` (v2)
- `qg_final.py`, `qg.py`, `keystore.py`, `relayer.py`, `monitor_final.py`,
  `monitor.py`, `indexer.py`, `scripts/`
- `web/` signer, verifier, draft wallet and history

Out of scope:
- QMS protocol, RPC, explorer, and faucet
- Test accounts and keys that are not yours
- The known limitation that WOTS keys are one-time by design
- Issues requiring a compromised browser, OS, or physical access

## Safe harbour

We will not pursue legal action against good-faith research that stays within
the scope above, avoids privacy violations and service disruption, and gives
us reasonable time to fix the issue before disclosure.
