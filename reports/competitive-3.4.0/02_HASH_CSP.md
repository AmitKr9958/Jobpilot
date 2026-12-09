# 02 — HASH-BASED CSP (P0)

## Problem

Per-request nonce CSP broke in 3.3.0 because Next.js pages are statically prerendered. Removed the nonce approach and replaced it with build-time hashes.

## Implementation

- `frontend/scripts/generate-csp-hashes.mjs` (postbuild): scans `.next/server/app/**/*.html`, SHA-256 hashes every inline `<script>` (no `src`), writes `.next/csp-script-hashes.json`.
- `frontend/server.js`: production server sets the CSP per response with `script-src 'self' <sha256…>` — **no `unsafe-inline`**, no `unsafe-eval`, no nonce. `style-src` keeps `'unsafe-inline'` (framework inline styles; documented distinction).
- `next.config.js`: static CSP header removed (it would conflict); other security headers remain.
- `npm start` now runs the custom server; `postbuild` generates hashes automatically.

## Verified

| Check | Result |
|---|---|
| Inline scripts hashed | **57 scripts across 19 HTML files** |
| `script-src` contains `unsafe-inline` | **False** |
| `script-src` contains `unsafe-eval` | False |
| `connect-src` includes API origin | True |
| Production build | exit 0 |
| Browser hydration + full web E2E (with hash CSP) | see `10`/`12` |

## Classification

**Implemented:** hash CSP + server. **Tested:** header/build/E2E. **Passed:** see regression reports. **Limitation:** new inline scripts require a rebuild (hash file is build-scoped); `style-src` remains `unsafe-inline`.
