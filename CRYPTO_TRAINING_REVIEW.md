# Security review using crypto.training resources (22 Dec 2026)

Resources used from https://crypto.training/:

- **Storage Viewer** run live against QMS Testnet 2 RPC and the deployed contract
- **Signature review checklist** from "Signatures in Solidity: EIP-712, Replay
  Attacks, and Permit Front-Run DoS" (2026-01-20)
- **Smart Accounts in Practice** (2026-02-18) for account threat patterns
- **Hacks library** categories: signature replay, access control, missing state
  update
- Not applicable to this contract: Signature Lab (EIP-712/permit only, WOTS is
  not ECDSA), Proxy Inspector and Diamond Inspector (PQAccount has no proxy or
  diamond), CTF Generator.

## 1. Storage Viewer (crypto.training/tools/storage-viewer)

Inputs: RPC `https://rpc.testnet.qms.finance`, address
`0x8a42e69FA0ED8D5f83E9AFA09da490C717630888`, start slot 0, count 6.

| Slot | Raw value | Meaning | Match with ABI |
|---|---|---|---|
| 0 | `0x0000000000000000000000005c567443d6c63db7403ee023070312b0ff1a5561` | `deployer` | yes, deployer EOA |
| 1 | `0xad4846513206744b80195e6880c2ae80bb9fb0b690032704f84f38064c7885ac` | `currentKeyHash` | yes, matches local state and `verify_account.py` |
| 2 | `0x2a1742b430796295978bd1c880c68c8ac5ec0f2c76eeff590c29a389b2bb17bb` | `nextKeyHash` | yes, matches local state |
| 3 | `0x0000000000000000000000000000000000000000000000000000000000000003` | `nonce` = 3 | yes; the viewer's heuristic labels low integers as `addr(0x…0003)`, the raw value is the nonce |
| 4 | 0 (hidden by viewer) | `locked` = false | yes |
| 5 | 0 | unused | no extra storage |

Result: **no secret seed, private chain value, or unknown storage slot exists.**
All five declared variables occupy slots 0 to 4 and match the expected values.

## 2. Signature checklist applied to `execute`

| Question from crypto.training | QuantumGuard result |
|---|---|
| What does the signed message say, and does the digest contain every part (who, what, how much, to whom, which contract and chain, until when)? | Digest is `keccak256(abi.encode(chainid, address(this), target, value, keccak256(data), nonce, newNextHash))`. Everything except an expiry is bound. **No deadline field (see finding 1).** |
| Is the digest built on-chain from arguments with domain derived from `block.chainid` and `address(this)`? | Yes, `actionDigest` reads both on-chain; no cached domain separator. |
| What marks the signature used, and is it written before any external call? | `nonce` increments and keys rotate before `target.call`. |
| What happens if a stranger submits the signature first? | They can copy the exact transaction; it consumes the nonce and rotates the key, but cannot change any field. Interaction with local key storage was **finding 2**. |
| If signer can be a contract, is ERC-1271 supported and account-bound? | Not applicable: no ECDSA or ERC-1271 path; the digest binds `address(this)`. |
| Permit integration pitfalls | Not applicable: no token permits. |

Also checked against the site's recurring replay bug classes (missing nonce,
missing chain id, missing verifying contract, missing caller/amount, missing
deadline): the first four are present in the digest; deadline is absent by
design (finding 1).

## 3. Findings from this review

### Finding 1 (Low, accepted risk): signatures have no deadline

A signed `execute` stays valid as long as the account is at that nonce and
current key. There is no `deadline`. A signature leaked from a stuck or
cancelled transaction remains usable until the owner consumes the nonce. The
one-time key design means any *different* action requires a new key, so the
leaked signature can only execute the exact already-signed action. Mitigations:
do not sign actions you would not accept later; broadcast through a private
channel; use short-lived nonces. A v3 contract should add `deadline` to
`actionDigest` and revert `Expired()`.

### Finding 2 (Medium, fixed): mempool copy or revert could strand the committed next key

The crypto.training question "what happens if a stranger submits the signature
first" exposed an interaction with local state handling:

- Before the fix, `qg.py` and `demo/record.py` generated `new_next`, signed the
  transaction, and only saved `new_next` to `pending_tx` after a receipt
  timeout.
- If a mempool watcher copied the exact transaction and it landed first, the
  owner's copy reverted. The contract state moved to `nextKeyHash = hash(new_next)`,
  but the owner had already discarded `new_next`, so the next honest action
  would promote an unrecoverable key. Result: permanent lockout (griefing, no
  theft).
- The same exposure existed if a broadcast transaction reverted on-chain: the
  signature and public key appear in reverted calldata, which burns that WOTS
  key even though state rolled back.

Fixes applied:

1. `qg.py` and `demo/record.py` now persist `pending_tx` (hash, digest, `next`,
   `new_next`) **before** `send_raw_transaction`, using the transaction hash
   computed from the signed raw transaction. A mempool copy that lands first
   can be reconciled on the next run, recovering `new_next`.
2. `qg.py` now performs an `eth_call` preflight simulation of the exact
   `execute` calldata before signing/saving state/broadcasting. A reverting
   action is caught locally, so the one-time signature never becomes public.
3. A reverted broadcast keeps `pending_tx` in state and blocks further signing
   until reviewed (the key is treated as burned).
4. `verify_account.py` and preflight still refuse to sign when either key hash
   is out of sync.

Residual risk: a copier who lands the exact transaction first still consumes
the nonce and causes the owner's transaction to revert (state rotation is
recoverable via `pending_tx`). Use a private submission channel for production.

## 4. Storage and account themes from Smart Accounts in Practice

- Initialization takeover: not applicable, constructor sets all state in one
  transaction and there is no initializer.
- Upgrade surface: none (no proxy).
- Module / session-key authority: none.
- Replay scope: chain id, account, nonce, target, value, data and next-key
  commitment bound; one-time key makes reuse impossible by construction.
- Signature-type confusion: one signature format, strict 1088-byte length.
- Missed item: no EIP-1271 / ERC-4337 integration yet; listed as future work.
