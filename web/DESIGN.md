# QuantumGuard web: design direction

## Design Read

Reading this as: technical reference page for QMS builders and reviewers, in an
editorial lab-notebook style (warm paper, ink, serif display, printed data
tables), dial **ENERGY 2 / RHYTHM 3 / MOTION 1**.

## Identity

QuantumGuard is a tiny, auditable post-quantum account, not a consumer wallet.
The site should read like a printed instrument sheet from a lab: calm, exact,
and easy to check against the chain. Every number on the page comes from the
live contract or a recorded transaction.

## Palette (2 core + 1 accent)

| Role | Hex | Reason |
|---|---|---|
| Paper | `#F4EFE3` | Warm paper ground; fixed light theme because this is a reference sheet meant to be read and screenshotted, and it avoids the dark-neon "crypto" default. |
| Ink | `#1B1A16` | Body and headings; 15.18:1 on paper. |
| Muted ink | `#5E5747` | Secondary labels; 6.25:1 on paper. |
| Rule | `#CFC6B4` | Hairline dividers only, never text. |
| Field border | `#7D735F` | Inputs and controls need 3:1 non-text contrast on paper. |
| Accent | `#A83318` | Oxide red used only for the primary action, the live-state marker, focus rings and checksum cells; 5.81:1 on paper. |

## Typography

- **Fraunces** (serif) for headlines and the wordmark: gives the page the voice
  of a printed technical journal instead of a SaaS template.
- **IBM Plex Sans** for body copy: open, sturdy at small sizes.
- **IBM Plex Mono** for hashes, numbers and chain cells: data must align and be
  copyable; monospace is used for data only, never for display headlines.
- No uppercase wide-tracked labels. Small labels stay in sentence case.

## Layout

- 12 column max-width sheet with hairline top rules between sections.
- Asymmetric hero: headline and explanation on the left, a live contract
  "specimen" strip on the right.
- Sections deliberately vary in composition (RHTHM 3): live data table plus
  transaction ledger, prose plus chain figure, split workbench (controls left,
  results right), then a plain two-column notes section.
- No cards with shadows, no bento grids, no glass, no gradients, no glowing
  orbs, no background grid, no pill badges.

## Identity motif

The **chain cell**: a small bordered square holding a chain index and its
integer digit, repeated 34 times in the signer and verify output (32 message
digits + 2 checksum digits). It is the actual WOTS parameter set, not
decoration, and it carries the accent on checksum cells.

## Motion (MOTION 1)

Hover, focus and state transitions only. No scroll reveals, no looping pulses,
no parallax. Progress text updates while the worker derives the 34 chains.

## Components

- Buttons are rectangles with 2px radius; the primary one is filled accent.
  Secondary actions are underlined text links with a 44px tap area.
- Inputs are underlined fields or 1px bordered boxes on paper; labels above.
- Status is always text plus a shape (filled dot marks real live state; outlined
  dot marks loading), never color alone.
- Every data view has loading, ready, empty and error states with the cause and
  the next action.

## Copy rules

Plain sentences, no em dashes, no marketing adjectives, no invented numbers.
The demo key is labelled as a local practice key: it does not control the live
account and nothing is broadcast. Gas and transaction figures are quoted from
the three recorded Testnet 2 transactions.
