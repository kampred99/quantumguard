# QMS v1 (Testnet 2) — what changed for builders

Measured against `https://rpc.testnet.qms.finance` on 3 December 2026, chain 19480.
Testnet 2 launched 2 December 2026 with a fresh state.

## Precompile matrix

| Precompile | v0.1 (Oct 2026) | v1 (Testnet 2) |
|---|---|---|
| `0x01` ecrecover | works | works |
| `0x02` sha256 | works | works |
| `0x03` ripemd160 | works | works |
| `0x04` identity | works | works |
| `0x05` modexp | works | works |
| `0x06` bn128 add | works | works |
| `0x07` bn128 mul | works | works |
| `0x08` blake2f | inactive | **still inactive** (`PrecompileError`) |
| `0x0a` KZG point evaluation | inactive | **still inactive** (`PrecompileError`) |

**Consequence:** lattice schemes that need KZG (ML-DSA in the EVM) still cannot
be verified in a smart contract on QMS v1. Hash-based signatures remain the only
post-quantum family expressible on-chain here. The QuantumGuard premise holds.

Note: `0x100` (P256VERIFY) also returns without error, consistent with a Reth
execution layer.

## Finality

| Tag | v0.1 | v1 |
|---|---|---|
| `finalized` | returned genesis | **returns the last finalized block** |
| `safe` | returned genesis | **returns the last finalized block** |

Finality is produced by a permissioned finalizer set using hybrid
ML-DSA-44 + Ed25519 signatures (FIPS 204, following RFC 10073). Target ~20 s.
This removes the biggest integration hazard found in v0.1: SDKs that wait for a
finalized block no longer hang.

## Fees

Base fee is tiny and stable (7 wei at observation time) because the chain is
mostly idle. `eth_gasPrice` returned ~0.43 gwei, well above the base fee — tools
that derive fees from `eth_gasPrice` alone will still overpay, not underpay.

## Difficulty

Automatic per block via WTEMA, 10 s target. Previously fixed.

## Node access

Anyone can run a non-mining node with Docker Compose (images for linux/amd64).
Nodes sync from genesis, which is short (~23k blocks at launch).

## RPC

The public endpoint is now operated by dRPC with archival nodes in Asia, Europe
and the US. Still free and rate limited; higher limits handled by dRPC directly.

## What broke

- **All balances and contracts were wiped.** Addresses, keys, chain ID, RPC and
  explorer URLs are unchanged, but nothing from v0.1 survives.
- Returning wallets must reset locally cached nonce data before transacting.

## What this means for QuantumGuard

The reason for choosing hash-based signatures is unchanged and now freshly
verified. What changed is every deployment artefact: the contract had to be
deployed anew and re-verified, and the demo video now documents a state that no
longer exists on chain.
