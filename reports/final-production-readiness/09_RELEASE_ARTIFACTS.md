# 09 — FINAL RELEASE ARTIFACTS

Built from commit `48be7fa` (branch `final/production-readiness`).

| Artifact | SHA-256 | Size |
|---|---|---|
| `releases/jobpilot-pro-3.4.0-final-source.zip` | `2bb2d28122beaeacaa54adaa9a3dfb12c1a76d515e7ed2b3175fb1d8d64e8177` | 2,848,381 B |
| `releases/ai-jobpilot-pro-v3.4.0-final-extension.zip` | `578b69e03024812199784e4580434b7eb2e1709820d33244b80ca7ba083ac2f1` | 370,616 B |

The source archive is rebuilt once after this report; the adjacent `.sha256` is authoritative.

## Scans

| Check | Result |
|---|---|
| Source entries | 794 |
| `.env` files | 2 -> only `.env.example` placeholders |
| Databases/SQLite | 0 |
| `tmp/`, `node_modules/` | 0 |
| Private keys / AWS / `sk-` keys | **0** |
| Extension entries | 15 |
| Export manifest version | **3.4.0** |

## Preserved older releases (re-verified)

3.1.1 source `2adbd581…`, 3.1.0 extension `a0930f78…`, 3.2.0 `d82bf800…`/`b1c9926b…`, 3.3.0 `9868d78c…`/`135ded51…`, 3.4.0 candidates `5d0a533b…`/`578b69e0…`; tag `v3.1.1` -> `5460cc0…`.

## Rollback

- Final branch based on verified `937b761`; revert to `competitive/3.4.0` or checkout `937b761` restores the prior state.
- 3.3.0 rollback verified earlier in a detached worktree.
- No tag moved; nothing pushed or deployed.
