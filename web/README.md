# QuantumGuard web

Static site for QuantumGuard on QMS Testnet 2. It reads the live contract
directly from `https://rpc.testnet.qms.finance` (the RPC sends
`access-control-allow-origin: *`), runs the WOTS signer in a Web Worker, and
verifies recorded `execute` transactions in the browser.

No backend and no functions. Optional build-time variable `VITE_QMS_RPC` takes a comma-separated RPC list (default `https://rpc.testnet.qms.finance`); if you change it, add the hosts to `connect-src` in `public/_headers`.

## Local

```bash
npm install
npm run dev        # http://localhost:5173
npm run build      # outputs dist/
npm run preview    # serve dist/
```

## Cloudflare Pages

Dashboard: Workers & Pages -> Create -> Pages -> Connect to Git, or use direct
upload.

| Setting | Value |
|---|---|
| Framework preset | None (Vite) |
| Build command | `npm run build` |
| Build output directory | `dist` |
| Node version | 20 or newer |

Direct upload with Wrangler:

```bash
npx wrangler pages project create quantumguard --production-branch main
npx wrangler pages deploy dist --project-name quantumguard
```

`public/_headers` is copied into `dist/` and sets a Content-Security-Policy
that allows only self-hosted assets, Google Fonts, and the QMS RPC endpoint.

## What the page reads

- `eth_call` on `0x998CD3e6540bd9EdF2eaD2216B25203d1E15017f` for
  `currentKeyHash()`, `nextKeyHash()`, `nonce()`, `locked()`, `deployer()`
- `eth_blockNumber`
- `eth_getTransactionByHash` for the verification panel, plus `eth_call` to
  `actionDigest(...)` to cross-check the rebuilt digest

The signer is practice-only: the key lives in the tab's Web Worker, nothing is
broadcast, and it does not control the live account.

## Vercel

The `web/` folder is also ready for Vercel. Static site only, no functions.

Dashboard: Add New -> Project -> import `geimonline`/`kampred99` repo:
- Root Directory: `web`
- Framework Preset: Vite
- Build Command: `npm run build`
- Output Directory: `dist`

CLI from `web/`:

```bash
npm install
npx vercel           # preview
npx vercel --prod    # production
```

`vercel.json` pins build settings and mirrors the CSP/security headers from
`public/_headers`. Optional `VITE_QMS_RPC` works the same as on Cloudflare
(update `connect-src` in `vercel.json` if you change the RPC host).
