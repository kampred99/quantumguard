# Formal verification (Halmos)

Symbolic tests: `test/WOTS16Formal.t.sol`, run with:

```bash
halmos --contract WOTSDigitsFormal --loop 160
```

Verified properties (symbolic `bytes32 digest`, all paths):
- w=16: every message nibble matches the digest byte split, all digits `<= 15`, and checksum digits `d[64]*256 + d[65]*16 + d[66]` equal `sum(15 - d[i])`.
- w=8: every digit equals `uint8(digest[i])`, and `d[32]*256 + d[33]` equals `sum(255 - d[i])`.

Result (22 Dec 2026): 2 passed, 0 failed (219 and 101 paths, ~3.7s).
CI runs this in the `contracts` job.

Not yet symbolically verified: full WOTS signature verification loops (keccak
preimage properties are not symbolically tractable), Merkle proof helper and
recovery state machine; these are covered by Foundry fuzz/invariant tests and
should be included in the external audit.
