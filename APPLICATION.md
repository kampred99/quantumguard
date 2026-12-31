# QMS Builder Program — application draft (Cohort 2)

Copy each block into the matching form field. Text is English.
Personal fields marked **_(fill in)_** are the only values not stored in the repo.

---

## Facts to reuse everywhere

| Field | Value |
|---|---|
| Project | QuantumGuard |
| Live contract (QMS Testnet 2, chain 19480) | `0x998CD3e6540bd9EdF2eaD2216B25203d1E15017f` — source verified on QMSScan |
| Live web app | `https://quantumguard-alpha.vercel.app/` (`/history/`, `/verify/`, `/wallet/`, `/security/`, `/docs/`) |
| Repo (MIT) | `https://github.com/kampred99/quantumguard` |
| On-chain activity | 19 transactions: 1 deploy + 18 authorised executes, 0 failed, 7,359,563 total gas |
| Current state | `nonce = 18`, `leafIndex = 2`, height-4 Merkle tree, unlocked |
| Deploy tx | `0xdfcd83a196482cea73427ce1994941861381d484f47e1c3bcaae38d1bf969b65` — block 189273, 1,070,983 gas |
| Latest demo execute | `0x4fcf9da1a9f661c44be7c0b627129434a21b3ef1cca7011819ce19bf51ec4bd7` — block 197094, 365,514 gas |
| Demo video | `https://github.com/kampred99/quantumguard/blob/main/demo/video/quantumguard-demo.mp4` |
| Explorer | `https://testnet.qmsscan.io/address/0x998CD3e6540bd9EdF2eaD2216B25203d1E15017f` |

---

## Step 1 — You & your team

| Field | Value |
|---|---|
| Name or nickname | _(fill in)_ |
| Email | _(fill in)_ |
| Discord handle | _(fill in)_ |
| X handle | _(fill in)_ |
| Founder 1 — name | _(fill in)_ |
| Founder 1 — role | Founder / Engineer |
| Founder 1 — link | `https://github.com/kampred99/quantumguard` |
| Are the founders publicly identifiable? | **Partially** |

**Relevant experience and past projects (max 400 chars):**

```
I build and operate EVM infrastructure end to end: deployment pipelines, source verification, and multi-wallet testnet operations (50+ verified contracts, 900+ transactions). I wrote the WOTS signer/verifier from scratch, shipped it on QMS Testnet 2, measured QMS v1 constraints (no KZG precompile) before choosing hash-based signatures, found and fixed two critical flaws in my own first design.
```

---

## Step 2 — Your project

**Project name:** QuantumGuard

**One-line description:**

```
A minimal, verifiable post-quantum account on QMS Testnet 2: transactions are authorised by hash-based one-time signatures (WOTS) instead of ECDSA.
```

**What are you building on QMS, and who will use it? (max 550 chars):**

```
QuantumGuard is a live post-quantum account reference on QMS Testnet 2. Each execute() uses a WOTS w=16 hash-based signature and Merkle proof, burns one one-time key, binds chainId, account, target, value, data hash, nonce, deadline and roots in the digest, then rotates the root. The source-verified draft adds deadline expiry, lock-only admin and 2-guardian timelocked recovery. It serves QMS core developers and EVM builders who need a concrete, measured example of post-quantum account migration.
```

**How will it sustain itself or make money? (max 300 chars):**

```
Open-source reference and tooling. Near term: grants and QMS ecosystem support. Later: paid security reviews, integration work and hosted monitoring/relayer services for teams adopting post-quantum accounts. No token or fundraising planned.
```

**Why QMS:**

```
QMS is building post-quantum infrastructure at protocol level, while on v1 the
KZG precompile is still inactive — so lattice schemes such as ML-DSA cannot be
verified on-chain today. I measured this instead of assuming it and chose the
only post-quantum family that works inside the EVM QMS already runs: hash-based.

QuantumGuard gives the core team a small, auditable reference and real measured
numbers: ~330k–400k gas per authorised call on the live w=16 height-4 account
(roughly 1% of a QMS block), a 3.48× reduction versus the first w=8 build. I
also found and fixed two critical design flaws in my own first build (signing
seed stored on-chain; next-key commitment outside the signed digest) and
published the PoC and patches — useful lessons for any hash-based account on QMS.
```

**Current status:** Live on testnet — deployed, source verified, 18 authorised
executions including a full Merkle root rotation, public history page, browser
wallet and verifier, monitoring, encrypted backups and CI.

**Links:**
- Repo: `https://github.com/kampred99/quantumguard`
- Web app: `https://quantumguard-alpha.vercel.app/`
- Contract: `https://testnet.qmsscan.io/address/0x998CD3e6540bd9EdF2eaD2216B25203d1E15017f`
- Demo video (legacy v2 recording): `https://github.com/kampred99/quantumguard/blob/main/demo/video/quantumguard-demo.mp4`
Live v3 evidence: `https://quantumguard-alpha.vercel.app/history/`

**Category:** Infrastructure / developer tooling / account security

---

## Step 3 — Traction & funding

**What we have shipped:**

```
On QMS Testnet 2: source-verified PQAccountFinal contract (0x998CD3e6…017f) with
19 successful transactions (1 deploy + 18 executes, 0 failed, 7.36M gas total),
verified w=16 WOTS + height-4 Merkle tree root rotation, deadline, admin and
2-guardian recovery. Live static web app with public transaction history,
transaction verifier, draft wallet (encrypted browser keystore, recovery
countdown, explorer history) and docs. Tooling includes encrypted state and
backups with restore drill, monitoring, gas top-up check, persistent relayer
queue with retry/backoff, incident drill, and Anvil integration tests
(deploy/execute/recovery/lock + relayer root rotation). Tests: 65 Foundry,
55 Python, browser e2e/a11y/Lighthouse, plus Slither and Halmos in CI. Draft
ERC-4337 adapter contract is included.
```

**Active users in the last 30 days:** `0` — pre-launch infrastructure tested only
with my own testnet wallets and browser wallets; no external users yet.

**How is that measured?:** `https://quantumguard-alpha.vercel.app/history/`

**Community channel 1 URL:** `https://github.com/kampred99/quantumguard`
**Followers / members:** `0`

**Users:** 0 external users yet — pre-launch infrastructure, tested with my own
testnet wallets and browser wallets.
**Funding:** none.
**Team size:** 1.

**Honest framing:** I would rather show verifiable transactions and honest gas
numbers than projected user counts. The metric I intend to report in 90 days is
*accounts upgraded* and PQ-signed actions executed through the demo, not
followers.

---

## Step 4 — Support & submit

**What support we are asking for:**

1. **Technical review** — is a hash-based account the right reference for the v1
   PQ migration, or should we align with a specific scheme the core team plans
   to support?
2. **Access to PQ feature specs** — anything that lets the demo match the real
   v1 account model instead of an approximation.
3. **Showcase** — if the demo is useful, we would like it listed alongside the
   docs as a community example.

**Anything else we should know:**

```
Scope note: QMS v1 has no native PQ accounts or finality layer; QuantumGuard
runs entirely in user contracts. The value is the migration pattern, the
measured constraints, and the security lessons (two critical flaws found and
fixed before anyone relied on the design), all of which the core team can reuse
immediately. The contract is a self-reviewed testnet draft, not audited yet.
```

---

## 90-day plan

**Weeks 1–4 — done before applying**
- WOTS w=8 → w=16 verifier and PQAccount rotation on QMS Testnet 2
- v2 security fixes, threat model, gas study, encrypted keystore and monitoring
- PQAccountFinal draft: w=16 + Merkle tree + deadline + admin + guardian recovery
- Foundry, Python, browser and Anvil/relayer e2e suites; Slither and Halmos in CI
- Public web app with history, verifier, draft wallet and security docs

**Weeks 5–8 — make it usable**
- Real MetaMask/Rabby transaction flow on a funded testnet account; publish
  guide and record results
- External review/audit of PQAccountFinal and wallet; apply findings
- More public status/alerting, webhook alerts, top-up automation with custody
  separation
- Small user testing round with QMS builders

**Weeks 9–12 — make it real**
- Multisig or burned admin, verified offline backup copy, documented recovery
- Target: 100 testnet accounts upgraded, each performing at least one PQ-signed
  action
- Publish gas and failure numbers openly
- Submit as a QMS docs example and "Built on QMS" showcase entry

**Success looks like:** a developer can use the demo to see what upgrading an
account costs, how recovery works, and why QMS's post-quantum direction matters.

---

## Pre-submit checklist

- [ ] Personal fields filled in: name, email, Discord, X handle
- [ ] GitHub repo public, README renders, LICENSE present
- [x] Contract verified on QMSScan and public web app live
- [x] 60–90s demo video recorded
- [ ] X post announcing the demo, linking repo + contract + web app
- [ ] Final review of links and personal handles
