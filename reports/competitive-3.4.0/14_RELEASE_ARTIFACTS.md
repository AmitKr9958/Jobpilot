# 14 — RELEASE ARTIFACTS (3.4.0)

## Built from commit `dbc4fc1` (branch `competitive/3.4.0`)

| Artifact | SHA-256 | Size |
|---|---|---|
| `releases/jobpilot-pro-3.4.0-source-candidate.zip` | `b0690b9fc494685eef2e2d86ee0bbfbad8c4b19dbbea6fb6833824cfe14f0b6c` | 2,819,459 B |
| `releases/ai-jobpilot-pro-v3.4.0-extension-candidate.zip` | `578b69e03024812199784e4580434b7eb2e1709820d33244b80ca7ba083ac2f1` | 370,616 B |

The source archive is rebuilt once more after this report; the authoritative hash is the adjacent `.sha256` file.

## Content scan

| Check | Result |
|---|---|
| Total entries | 777 |
| Reports in source | 15 (this report added after the snapshot) |
| `.env` files | 2 — **only `.env.example` templates with placeholders** |
| Database / SQLite files | 0 |
| `tmp/` or `node_modules/` | 0 |
| Private keys / AWS keys / `sk-` API keys | **0 hits** |
| Extension entries | 15 |
| Extension manifest version | **3.4.0** |

## Rollback verification

Detached worktree at 3.3.0 commit `3c384c4`: backend `VERSION=3.3.0`, extension manifest `3.3.0`, frontend `3.3.0`, hash-CSP server absent — rollback tree intact. Worktree removed afterwards; branch remains `competitive/3.4.0`.

## Previous releases re-verified unchanged

3.1.1 source `2adbd581…`, 3.1.0 extension `a0930f78…`, 3.2.0 candidates `d82bf800…`/`b1c9926b…`, 3.3.0 candidates `9868d78c…`/`135ded51…`; tag `v3.1.1` -> `5460cc0…`.

No tag was created/moved; nothing pushed or deployed.
