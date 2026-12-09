# 18 — RELEASE ARTIFACT VERIFICATION (3.3.0)

## New candidate artifacts (built from commit `23b728d`, branch `competitive/3.3.0`)

| Artifact | SHA-256 | Size |
|---|---|---|
| `releases/jobpilot-pro-3.3.0-source-candidate.zip` | `6b06ef2b6a069e673747df98bebea934e1c26e1009457d8936f4371cf71862e9` | 2,791,741 B |
| `releases/ai-jobpilot-pro-v3.3.0-extension-candidate.zip` | `135ded51bc92b19cad622a5859449ba392b7370a6575e62e49cab2034f1b3a70` | 370,611 B |

The source ZIP was rebuilt once more after this report was added; the authoritative
checksum for the final archive is the adjacent `.sha256` file.

## Contents verified

| Check | Result |
|---|---|
| Source entries | 750 |
| Reports in source | 19 (20th, this report, added after the archive snapshot) |
| `.env` files in source | **0** |
| SQLite/DB files in source | **0** |
| `tmp/`, `node_modules/`, `.venv/` | excluded (git archive of tracked files) |
| Extension entries | 15 |
| Extension `manifest.json` version | **3.3.0** |
| Extension tested in Chrome 158 | yes (23/23 twice, dist build identical) |

## Original artifacts preserved (re-verified)

| Artifact | SHA-256 |
|---|---|
| `jobpilot-pro-3.1.1-source.zip` | `2adbd581a5621a8854ef76ed018d46988878738dd43abfcf81c30b2eb60c90fe` |
| `ai-jobpilot-pro-v3.1.0-extension.zip` | `a0930f78bd9d483a14870a7c1d9a0ef7ca869c5adbd64760c60ed914ef1da66f` |
| `jobpilot-pro-3.1.1-competitive-source-candidate.zip` | `d82bf8008c74a1283ffd17067a7af775c7a257f7132ea6e3b269f8bdfd2da3c7` |
| `ai-jobpilot-pro-v3.2.0-extension-candidate.zip` | `b1c9926bcb1df9e72026f346a7edd11b761c3f4c6991a9cc4d4698903441315b` |
| `v3.1.1` tag | `5460cc08200a9a14c306d8454f238c5f48ec3d6b` |

No tag was created or moved; nothing was pushed or deployed.

## Classification

**Verified:** archives, versions, exclusions, old artifacts. **Not executed:** code-signing, hosted upload.
