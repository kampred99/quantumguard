# QuantumGuard web: design direction

## Design Read

Technical instrument sheet for QMS builders and reviewers: warm paper, dark ink
specimen/footer bands, serif display, printed data tables. Dial
**ENERGY 2 / RHYTHM 3 / MOTION 1**.

## Identity

QuantumGuard is a small, auditable post-quantum account, not a consumer wallet.
The site reads like a lab notebook: calm, exact, checkable against the chain.
Numbers come from the live contract, explorer API or checked-in snapshot;
nothing is decorative or invented.

## Palette (2 core + 1 accent)

| Role | Hex | Reason |
|---|---|---|
| Paper | `#F6F1E6` | Warm paper ground; fixed light theme avoids dark-neon crypto defaults. |
| Surface | `#FBF8F1` | Panels sit slightly above paper without shadows everywhere. |
| Ink | `#181713` | Body, headings, specimen and footer; 15.92:1 on paper. |
| Muted ink | `#57503F` | Secondary labels; 7.10:1 on paper, 7.54:1 on surface. |
| Rule | `#D3CAB8` | Hairline dividers and quiet borders only, never text. |
| Field border | `#6F6553` | Inputs and controls need 3:1 non-text contrast on paper. |
| Accent | `#A3361C` | Oxide red only for primary actions, active state, focus and checksum cells; 6.01:1 on paper. |
| Accent on dark | `#E28A70` | Live marker/footer link hover on ink; 6.92:1 on ink. |
| On-dark muted | `#D9CFBC` | Labels inside ink surfaces; 11.62:1 on ink. |

## Typography

- **Fraunces** for headlines and wordmark: printed technical journal voice.
- **IBM Plex Sans** for body and controls.
- **IBM Plex Mono** for hashes, numbers, inputs and chain cells.
- Sentence-case labels, no wide-tracked uppercase, no monospace display headlines.

## Layout

- 1180px sheet, hairline section rules, sticky paper header with favicon mark.
- Asymmetric hero: headline left, live contract specimen as a dark ink card
  (the one focal surface with a hard offset edge).
- Section rhythm varies: live state table + ledger, route cards, prose + formula
  figure, split workbench, notes grid, dark footer band.
- Route pages share a consistent page head and continue the same paper system.
- No bento grid, glass, gradients, glowing orbs, background grids or pill badges.

## Identity motif

The chain cell: a small bordered square holding a chain index and digit,
repeated 34 times in the legacy practice signer (32 message + 2 checksum) and
used for checksum emphasis. The live w=16 account uses 67 chains; the docs page
explains both and labels the practice signer as legacy v2.

## Motion (MOTION 1)

Hover, focus and state transitions only; no scroll reveals, loops or parallax.
`prefers-reduced-motion` disables the only small hover lift.

## Components

- Buttons: 3px radius, 46px minimum height, accent fill for primary, quiet
  border actions for secondary; active press offset.
- Inputs: text and password share bordered surface styling and accent focus ring.
- Status: text plus shape (filled dot for live state, outlined for loading/error),
  never color alone; every data view has loading, ready, empty and error copy.
- Ledger rows lift on hover only; hashes are underlined links to QMSScan.
- Dark ink surfaces: specimen card and footer only.

## Copy rules

Plain sentences, no em dashes in product copy, no marketing adjectives, no
invented numbers. Practice key is labelled local/legacy and never broadcast.
Live transaction figures are quoted from the 19 recorded Testnet 2 transactions.
