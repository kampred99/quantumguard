# Incident drill report

Generated: 2026-12-30 04:02:33 UTC
Non-destructive: temporary state copies and read-only RPC calls only.

| Check | Result | Detail |
|---|---|---|
| backup roundtrip and restore drill | PASS | account=0x998CD3e6540bd9EdF2eaD2216B25203d1E15017f nonce=18 |
| wrong passphrase rejected | PASS |  |
| exclusive state lock blocks second signer | PASS |  |
| monitor alerts on tampered root | PASS | exit=1 alerts=['currentRoot mismatch'] |
| webhook alert delivery | PASS | local listener received JSON |
| signer refuses mismatched local root | PASS | local root != chain currentRoot |

Summary: 6/6 checks passed.
