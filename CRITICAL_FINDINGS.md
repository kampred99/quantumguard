# QuantumGuard — critical review (2026-12-18)

Scope: `contracts/WOTSVerifier.sol`, `contracts/PQAccount.sol`, `qg.py`, against QMS
Testnet 2 (chain 19480, RPC `https://rpc.testnet.qms.finance`, block 157,425).

## Status on QMS today

| Check | Result |
|---|---|
| Chain / RPC | live, chain 19480, block 157,425, finalized 157,424 |
| `0x01`–`0x07` precompiles | OK |
| `0x08` blake2f | **still `PrecompileError`** |
| `0x0a` KZG | **still `PrecompileError`** |
| `qg.py selftest` | 20/20 local verify + tamper rejected |
| README contract `0xdF59…4778` | **no code** (0 bytes, 0 QMS) — Testnet 2 wipe, README/demo stale |

The QMS premise is unchanged (KZG still off → hash-based is the only PQ
family expressible on-chain). But the code has two critical defects below.

## CRIT-1 — the WOTS secret seed is public storage; anyone can forge

`PQAccount` stores `seed` and `nextSeed` as **public** state variables, emits
`nextSeed` in `KeyRotated`, and `qg.py` derives every private chain value from
that same seed:

```
sign:  priv[i] = keccak256(seed || i)
       sig[i]  = step^d[i](priv[i])
```

Verification needs `seed` to recompute the chain, so the verifier key and the
signing key are the same 32 bytes. Read `seed()` (or `nextSeed()`) via
`eth_call`, derive `keccak(seed || i)` for `i = 0..33`, sign any digest, and
`execute` accepts it.

Proof (real compiled bytecode, `eth_call` + state override, no tx sent):

- account state with a fresh victim keypair at `0x1111…1111`
- attacker derives `priv` solely from `seed` (`keygen(seed)["private"] == victim["private"]`)
- attacker signs `actionDigest(target, 0, "", 0)` and calls `execute(...)`
- `eth_call` returns **success** (forged signature accepted → full takeover)

Impact: anyone can drain the account or execute arbitrary calls. Because
`nextSeed` is stored/emitted before it becomes active, rotating to a new key
does not help — the next key is already exposed.

## CRIT-2 — `newNextHash` / `newNextSeed` are not covered by the signature

`execute` verifies `WOTSVerifier.verify(actionDigest(target, value, data, n), …)`
and only then writes the caller-supplied `newNextHash` / `newNextSeed`:

```
actionDigest = keccak256(abi.encode(chainid, address(this), target, value, keccak256(data), n))
```

The commitment to the next key is outside the digest. A relayer/miner sees the
owner's `execute` in the mempool, resubmits the same signature/publicKey with
its own `newNextHash` / `newNextSeed`, and the call succeeds. The pre-committed
`nextKeyHash` is promoted to current as expected, but the *following* key is now
attacker-owned; the owner's next action promotes the attacker's key to current.

Fix: include `keccak256(abi.encode(newNextHash, newNextSeed))` (or both
verbatim) in `actionDigest`. Also bind `address(this)` and chain id (already
present) and consider binding the account's `seed`/`currentKeyHash`.

## Lower severity

- **Non-standard checksum.** `digits()` multiplies the checksum by 8
  (`c = csum << 3`) before splitting into two bytes. It remains injective and
  order-preserving for `csum <= 8160` (8×8160 = 65,280 < 2^16), so it is not
  exploitable, but any external WOTS implementation will reject signatures. Use
  plain base-256 checksum digits.
- **Zero next key bricks the account.** The constructor accepts `nextHash = 0`;
  after one `execute`, `currentKeyHash = 0` can never match any `publicKey`.
  Add a non-zero check in the constructor and in `execute` for `newNextSeed`.
- **Secret in event.** `KeyRotated` emits `newNextSeed`, so logs leak the future
  secret even if the storage variable were made private.

## Minimal repair sketch

1. Rebuild the hash chain with **public** domain separation, e.g.
   `step(i, prev) = keccak256(abi.encodePacked(uint8(i), prev))`; the secret is
   the 34 chain base values (or a secret seed never stored on-chain).
2. Store only `seed` as a *public verifier seed* if it is not secret (e.g. a
   public randomiser), never the signing key material. Keep `nextSeed` out of
   storage/events; store only `nextKeyHash` and the next public verifier seed.
3. Put `newNextHash`, `newNextSeed` into `actionDigest`.
4. Remove `nextSeed` from the event; non-zero checks in constructor; add tests
   with a third-party "attacker" key to `selftest` (sign with `keygen(seed)`).
5. Deploy a new instance and verify on Testnet 2, then update README/demo/application
   addresses (current README address has no code).


## Resolution (v2, latest deployment 22 Dec 2026)

Both critical issues are fixed in the contracts and shipped in the latest deployment:

- Public hash chain `step(i, v) = keccak256("QG-WOTS-v2" ‖ uint8(i) ‖ v)`; the
  secret seed lives only in the local state file. `seed` / `nextSeed` storage
  and event fields are gone.
- `actionDigest` now includes `newNextHash`; `execute` no longer takes a seed
  and rejects zero `newNextHash`; constructor rejects zero keys.
- Standard base-256 checksum.
- Simulated attacks re-run against the compiled bytecode: foreign-key forgery
  and swapping `newNextHash` both revert with `BadSignature`; the honest
  signature succeeds.
- Live on QMS Testnet 2 (chain 19480):
  `0x8a42e69FA0ED8D5f83E9AFA09da490C717630888` (deployer `0x5c567443D6C63Db7403Ee023070312b0ff1A5561`) - source verified on QMSScan.
  - deploy `84c22076b6c5f89abd0baa7bd56b2e8d038851ec6642c975ad728728aea6e743`
    (block 187624, 609,418 gas)
  - demo execute
    `bb1a7596dde5bcb78f688a10749786b112e480aa0462ae0e480050dc41365415`
    (block 187633, 1,907,890 gas, nonce 0 -> 1)
  - execute `2ea58476e71e5274688f57bf186b66b67e615318efc77efc2d3ebe9b163ab050`
    (block 187636, 1,788,247 gas, nonce 1 -> 2)
  - `verify_account.py` reports OK after both rotations.

Also fixed in `demo/record.py`: after a successful execute it promoted the fresh
key to `current` instead of promoting the pre-committed `next` key and moving
the fresh key to `next`, which desynced `account_state.json` and bricked the
account. The script now rotates keys in the same order as `qg.py cmd_execute`.
