# 01 — BASELINE AND GIT AUDIT (3.3.0)

## Verified starting state (before changes)

| Item | Value |
|---|---|
| Branch | `competitive/3.2.0` |
| HEAD | `2cb356e6b8b09be31e04f18bc82f827ba9c070fd` |
| Original release tag | `v3.1.1` -> `5460cc08200a9a14c306d8454f238c5f48ec3d6b` |
| Working tree | clean |
| Source 3.1.1 artifact | `2adbd581a5621a8854ef76ed018d46988878738dd43abfcf81c30b2eb60c90fe` |
| Extension 3.1.0 artifact | `a0930f78bd9d483a14870a7c1d9a0ef7ca869c5adbd64760c60ed914ef1da66f` |
| Source 3.2.0 candidate | `d82bf8008c74a1283ffd17067a7af775c7a257f7132ea6e3b269f8bdfd2da3c7` |
| Extension 3.2.0 candidate | `b1c9926bcb1df9e72026f346a7edd11b761c3f4c6991a9cc4d4698903441315b` |
| Backend health | `3.1.1`, schema ok, readiness ready |
| Services | PostgreSQL 5432, backend 8000, frontend 3000 listening |

## Actions

- Created branch **`competitive/3.3.0`** from the verified `competitive/3.2.0` state.
- No reset, clean, force-push, tag move or history rewrite was performed.
- Old artifacts and reports were not overwritten.

## Preserved evidence

68 prior reports remain under `reports/` (9 + 10 + 9 + 11 + 14 + 15). This phase adds `reports/competitive-3.3.0/`.

## Classification

**Implemented:** new branch. **Tested:** git state, hashes, services. **Passed:** all baseline checks. **Not executed:** push/deploy (prohibited).
