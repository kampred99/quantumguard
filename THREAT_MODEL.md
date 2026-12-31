# QuantumGuard threat model

Scope: the `PQAccount` / `WOTSVerifier` contracts, the Python signer (`qg.py`,
`keystore.py`, `monitor.py`), and the static web demo in `web/`.

## Assets

| Asset | Where it lives | Impact if lost |
|---|---|---|
| WOTS secret seed and 34 private chain bases | `account_state.json` (plaintext or scrypt + AES-256-GCM envelope), browser Worker memory for practice keys | Anyone holding it can authorise calls for the current key window |
| Contract funds | `PQAccount` balance on QMS Testnet 2 | Transferred by a valid signed call |
| Rotation state (current/next public hashes) | Contract storage; local file mirrors it | State mismatch can burn a one-time key or brick the account |
| Deployer key | `deployer.key` (operator machine) | Can freeze the account with `lock()`, cannot move funds |
| RPC endpoint | `https://rpc.testnet.qms.finance` | Censorship or false data if compromised |

## Actors and trust boundaries

1. **Owner / signer**: holds the secret seed, runs `qg.py` locally.
2. **Relayer or any submitter**: `execute()` is permissionless; the caller pays
   gas and supplies the signature, public key and `newNextHash`.
3. **Deployer**: can call `lock()` once to freeze forever. No key rotation or
   withdrawal power.
4. **Observer / mempool**: sees calldata (signature, public key, digest inputs)
   before inclusion.
5. **RPC provider**: sees IP, timing, and can withhold or reorder transactions.
6. **Web visitor**: runs practice-only keys in a Web Worker; cannot control the
   live account from the page.
7. **Quantum adversary (future)**: breaks ECDSA via Shor; cannot invert keccak
   preimages.

## Threats and mitigations

| Threat | Mitigation | Residual risk |
|---|---|---|
| Forge a signature from public state | v2 hash chain uses public domain separation (`"QG-WOTS-v2"` + index); no secret is stored or emitted on-chain | None known; depends on keccak256 preimage resistance (~128 bit, ~85 bit against Grover) |
| Replay an old signature | `nonce` in signed digest; `n != nonce` reverts; key rotates every call | None |
| Replay on another chain or account | `block.chainid` and `address(this)` in digest | None |
| Relayer swaps next-key commitment | `newNextHash` is inside `actionDigest`; swapped value reverts `BadSignature` | None |
| Reentrancy during target call | Keys and nonce rotate before `target.call`; failed target reverts whole tx | None |
| Zero-key bricking | Constructor and `execute` reject zero hashes | None |
| Operator signs with a stale/used key | `qg.py` preflight compares local `current`/`next` to chain and refuses; `pending_tx` persisted on timeout; `verify_account.py` checks both hashes | Manual file rollback or running two signers with copied state can still reuse a key |
| Mempool copy of a signed call | Copying the exact tx cannot change target or next key; `pending_tx` is persisted before broadcast so the committed `new_next` survives a copy; `eth_call` simulation prevents reverting broadcasts from publishing signatures | Griefing: owner tx reverts if a copy lands first; use a private submission channel for production |
| Signed tx reverts on-chain | Preflight `eth_call` simulation runs before signing/broadcast; a reverted broadcast keeps `pending_tx` and blocks further signing because the signature is public | No theft, but the one-time key is treated as burned |
| Leaked signature stays valid indefinitely | Digest has no deadline; a leaked signature can only replay the exact action while nonce/key are current | Add deadline in v3; implemented in `PQAccountFinal.sol`, see `AUDIT.md` |
| Theft of local state | `qg.py encrypt-state` wraps state in scrypt (N=32768, r=8, p=1) + AES-256-GCM; atomic writes, 0600 permissions; encrypted backups via `qg.py backup` | Passphrase strength; plaintext backups must be deleted; in-memory exposure on a compromised host |
| Loss of local state | Encrypted backup/export; deployer can only freeze, no recovery path | No social recovery yet; production needs guardian or timelock recovery |
| Practice key reuse in browser | Worker discards previous key on new keygen; key marked practice-only; no broadcast | Browser memory/XSS on the demo site |
| RPC outage or false data | `monitor.py` checks RPC, code, both key hashes, lock, pending tx, gas balance; web surfaces error state with retry | Single public RPC; production needs failover list and independent verification |
| Deployer key compromise | Can only `lock()` (denial of service) | Freeze is irreversible; move deployer to multisig or burn before mainnet |
| Side channels in signer | Pure Python arithmetic; no constant-time guarantees | Run on a dedicated offline machine; hardware/passkey signing is future work |
| Contract upgrades | No proxy or upgrade path; bytecode verified against source | Migration requires a new account and explicit asset transfer |

## Out of scope today

- Third-party audit (self-review only), formal verification, and side-channel
  analysis of the Python signer or browser Worker.
- Post-quantum verification native to QMS (ML-DSA/SPHINCS+ precompiles are not
  available on v1/v2 testnet).
- Relayer/paymaster services and ERC-4337 account abstraction: not built.
- Legal, tax, and custody obligations for real funds.
