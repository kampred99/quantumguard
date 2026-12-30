# Migration path

The live contract is immutable. There is no in-place upgrade or admin sweep
function; `lock()` only freezes the account permanently. Migration therefore
means moving value and activity to a new account and retiring the old one.

## From legacy v2 (`PQAccount`, w=8) to `PQAccountFinal`

1. **Deploy the new account first.** Create a fresh `PQAccountFinal` with a
   height suited to expected activity (height 4 = 16 actions per root rotation;
   height 8 = 256) and record the admin and two guardians. Verify `root`,
   `nextRoot`, `height`, `admin`, `guardian1`, `guardian2` and `recoveryDelay`.
2. **Back up both states.** Export encrypted backups (`scripts/backup_offline.py`)
   and run `scripts/restore_drill.py` before signing anything.
3. **Move assets with signed calls.** For each asset or permission held by the
   old account, authorise a transfer call from the old account to the new
   account (v2: `qg.py execute --to <new> --data ...`; final:
   `qg_final.py execute --to <new> --data ...`). Every call burns one one-time
   key; confirm chain `nonce` and root/leaf advancement after each broadcast.
4. **Re-point off-chain dependencies.** Update relayer config, monitoring state
   (`QG_FINAL_STATE`), explorer links and any integrators to the new address.
5. **Retire the old account.** Stop signing with the old key; optionally call
   `lock()` if the old contract has an admin/owner freeze path and no further
   calls are needed. Never reuse a WOTS key or copy old plaintext state to a
   new machine.

## From `PQAccountFinal` to a future scheme (XMSS / SPHINCS+ / native PQ)

The same drain-then-retire pattern applies. The only protocol-level change is
the verifier used by the new account; the migration steps stay:

- keep both accounts funded for gas during the transition;
- move high-value assets first, then permissions and small balances;
- keep an encrypted backup and monitor the new account before abandoning the old;
- keep `history.json` / explorer logs as the audit trail of both accounts.

## Key-loss and recovery edges

- A lost local state cannot be recovered from the chain because WOTS secrets are
  never stored on-chain. Guardian recovery can rotate the root to a
  pre-committed recovery root, but the guardian flow still needs the recovery
  root material prepared in advance; it is not a seed-recovery mechanism.
- v2 accounts have no guardian recovery path; if local state is lost the account
  is unusable and funds are stuck. Deploy and fund a new account instead of
  reusing any key.
- If recovery is proposed, any valid owner execute cancels it. Execute recovery
  only after the delay has elapsed and both guardians have approved.

## Reference commands

```bash
python scripts/backup_offline.py --state final_state.json --keep 14
python scripts/restore_drill.py --backup ~/quantumguard-backups/final_state-<ts>.json --state final_state.json
python qg_final.py verify
python qg_final.py execute --to 0xNewAccount --data 0x...
python indexer.py --out history.json
```
