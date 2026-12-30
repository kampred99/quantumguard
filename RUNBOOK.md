# Operator runbook

## Environment

- Network: QMS Testnet 2, chain 19480, RPC `https://rpc.testnet.qms.finance`
- State file: `account_state.json` (plaintext or encrypted envelope)
- Deployer/gas wallet: key in `deployer.key`, address recorded in state and on-chain
- Passphrase source for encrypted state: `QG_PASSPHRASE`, `QG_PASSPHRASE_FILE`, or interactive prompt
- Operator passphrase file: `~/.secrets/quantumguard_state_passphrase` (0600, outside repo)

## RPC endpoints

`QMS_RPC` accepts a comma or newline separated list. `qg.py`, `verify_account.py`,
`monitor.py`, and the web build (`VITE_QMS_RPC`) try each endpoint in order and
keep the first one that answers on chain 19480. The only public endpoint
currently documented by QMS is `https://rpc.testnet.qms.finance`; a second
endpoint requires a dRPC API key or a self-hosted QMS node.

```bash
QMS_RPC='https://rpc.testnet.qms.finance,https://your-drpc-endpoint' python monitor.py
```

## Daily health check

```bash
python monitor.py            # exit 0 OK, 1 alert, 2 error
python monitor.py --json --min-balance 0.5
QMS_ALERT_WEBHOOK=https://hooks.example/... python monitor.py
```

Transaction history for dashboards or audits:

```bash
python indexer.py --out history.json                 # defaults to final_state.json
python indexer.py --state account_state.json --out history.json
```

Exit 1 means at least one alert was raised: account locked, wrong key hash,
unresolved `pending_tx`, low gas wallet, missing code, or missing finality.
Keep at least 0.5 QMS in the gas wallet. `scripts/fund_gas.py` plans and sends a top-up (run it from cron with a separate `QG_FUND_KEY`/`treasury.key`); monitor_final alerts when the balance falls below the floor.

Suggested cron on a host that holds the state:

```cron
*/15 * * * * cd /opt/quantumguard && /usr/bin/flock -n /tmp/qg.lock python3 monitor_final.py >> monitor.log 2>&1
45 3 * * * cd /opt/quantumguard && QG_PASSPHRASE_FILE=~/.secrets/quantumguard_state_passphrase /usr/bin/python3 scripts/backup_offline.py --keep 14 >> backup_offline.log 2>&1
```

`monitor_final.py` also compares on-chain admin, guardians, height and recovery delay with the local state. It accepts `--webhook` / `QMS_ALERT_WEBHOOK` and posts the
JSON report when it exits 1 or 2. With `--relayer-url` / `QG_RELAYER_URL` and
`--max-queued` (default 100) it also checks the relayer `/health` endpoint and
alerts on unreachable health, failed jobs, account mismatch or queue depth.
The daily backup job writes a timestamped encrypted copy under
`~/quantumguard-backups`, verifies it by decrypting it, and rotates old copies
(default keep 14). Run a restore drill after rotating a backup:

```bash
python scripts/backup_offline.py --keep 14
python scripts/restore_drill.py --backup ~/quantumguard-backups/final_state-<ts>.json --state final_state.json
```

## PQAccountFinal monitoring

```bash
QG_FINAL_STATE=final_state.json python monitor_final.py
python monitor_final.py --json
```

Encrypted backup/restore works for `final_state.json` too:
`python -c` via `keystore.export_backup/import_backup` or `qg.py backup`
adapted to `QG_FINAL_STATE`. Restore drill passed 23 Dec 2026.

## Gas wallet top-up

```bash
python scripts/fund_gas.py --min 0.5 --amount 1.0 --dry-run
QG_FUND_KEY=... python scripts/fund_gas.py --min 0.5 --amount 1.0
```

The funding key is separate from the deployer/relayer key. The script sends
only when the target balance is below the floor. Default target is the admin
from `final_state.json` (or `--state` / `QG_FUND_STATE`), falling back to the
v2 `deployer`; `--to` or `QG_RELAYER_ADDRESS` overrides it.

## Deploying and verifying

```bash
python scripts/deploy_verify.py            # deploy with deployer.key and verify on QMSScan
python scripts/deploy_verify.py --verify-only
```

State commands (`deploy`, `execute`, `encrypt-state`, `backup`, `restore`,
`scripts/lock.py`) take an exclusive lock on `account_state.json.lock`. A
second concurrent signer exits with `state lock busy` instead of reusing a key.

## Relayer service

```bash
RELAYER_API_KEY=... python relayer.py --host 127.0.0.1 --port 8787 --rate 10
curl -s http://127.0.0.1:8787/health
```

Jobs persist in SQLite (`--queue`, default `relayer_queue.sqlite`); `POST /relay`
returns `202 {job}` and a worker thread simulates with `eth_call` before
gas is spent. Track with `GET /job/<id>`. `--mode final` switches the relayer to the `PQAccountFinal` ABI/payload
(deadline, idx, proof, newNextRoot); default is `v2`.
`--private-rpc URL` submits raw
transactions through a private endpoint instead of the public RPC.
`--topup-keyfile` + `--topup-min`/`--topup-amount` top up the gas wallet
before work. Transient top-up/RPC failures are requeued with exponential
backoff (`--max-attempts`, default 3; `--retry-delay`, default 2s), while
validation/simulation rejections fail immediately. `GET /health` includes job
counts by status. Run it behind TLS and forward `X-API-Key`.

Load and fault-injection test (local fake relayer, no keys or chain access):

```bash
python scripts/relayer_loadtest.py --jobs 200 --workers 20 --fault-topup 1 --fault-relay 1
```

## Freezing an account

```bash
python scripts/lock.py          # asks for confirmation unless --yes
```

Only the recorded deployer key can call `lock()`. Freezing is permanent.

## Deploying a new account

```bash
python -m unittest discover -s tests_py
python qg.py selftest
QG_PASSPHRASE='strong passphrase' python qg.py deploy   # writes encrypted state
python verify_account.py
python monitor.py
```

The previous `account_state.json` is copied to `account_state.backup-<ts>.json`
before a new deployment. Backups contain keys; keep them 0600 and delete old
ones after a rotation is confirmed.

## Encrypting existing state and backups

```bash
python qg.py encrypt-state                 # prompts twice, converts in place
python qg.py backup --out /secure/qg-backup.json
python qg.py restore --in /secure/qg-backup.json --force
```

`restore` refuses to overwrite a live state file unless `--force` is given.
After restoring, run `verify_account.py` before signing anything.

## Executing an action

```bash
python verify_account.py    # local current AND next must match chain
python qg.py execute --to 0x... --data 0x...
```

`qg.py` simulates the call with `eth_call` before signing and saves
`pending_tx` before broadcasting. A timeout or an external copy of the tx
leaves `pending_tx` in place and blocks further signing until the chain shows
the expected rotation. A broadcast that reverts also keeps `pending_tx`
because the signature is public and the key is treated as burned.

Resolve a pending tx with:

1. Check the saved tx hash on the explorer.
2. If confirmed, run `python qg.py execute ...` again; reconciliation updates
   local state before building the next transaction.
3. If dropped, remove `pending_tx` only after confirming `nonce()` and both key
   hashes on-chain; never reuse the signing key for a different digest.

## Incident drill

Run the non-destructive drill after changing keys, backups or monitoring. It
uses temporary state copies and read-only RPC calls; it never signs or
broadcasts a live transaction.

```bash
QG_PASSPHRASE_FILE=~/.secrets/quantumguard_state_passphrase \
  python scripts/incident_drill.py --report INCIDENT_DRILL.md
```

It checks backup/restore, wrong-passphrase rejection, state lock exclusion,
monitor mismatch alert, webhook delivery and signer preflight refusal.

## Incident response

| Symptom | Check | Action |
|---|---|---|
| `verify_account.py` says current mismatch | Chain vs local `currentKeyHash` | Do not sign. Restore encrypted backup if it matches, else deploy a new account |
| next mismatch | Chain vs local `nextKeyHash` | Do not sign; reconcile pending tx or restore backup |
| Account locked | `locked()` true | Irreversible; migrate funds only if a valid signed call existed before lock; otherwise new account |
| Key reuse suspected | Two signatures with same `currentKeyHash` | Treat account compromised; move funds with next key if still valid, then rotate or deploy a new account |
| Gas low | `monitor.py` gas balance | Top up deployer wallet from faucet or treasury before next execute |
| RPC error | `monitor.py` exit 2 | Try alternate RPC endpoint; do not sign until state is re-read from a trusted node |
| Web deploy broken | Cloudflare Pages build | Build locally with `cd web && npm run build`; verify CSP headers and RPC CORS |

## Key hygiene

- Never commit `account_state*.json`, `github.txt`, `deployer.key`, or backups.
- Run `python qg.py encrypt-state` before holding anything of value.
- Use one machine as the signer; do not copy plaintext state between devices.
- Rotate the deployer to multisig before mainnet, or burn the role if freeze is
  not needed.
