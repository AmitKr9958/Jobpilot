# 06 — PERSISTENT STORAGE VALIDATION

**Status: NOT EXECUTED — no hosted disk exists and no deployment was performed.**
This is a **mandatory staging requirement**: résumé files must survive a backend restart.

---

## 1. Discovery findings

| Item | Finding |
|---|---|
| Application artifact path | `ARTIFACTS_DIR` default `data/artifacts`; inside the image: `/app/data/artifacts` |
| Image creation of the directory | **not created** in `backend/Dockerfile`; no mount declared |
| `render.yaml` disk | **none** — the blueprint provisions no persistent disk |
| Render plan | `free`; persistent disks require a paid instance type |
| Encryption at rest | résumés are AES-256-GCM encrypted (`<uuid>.<ext>.enc`); keys come from env (staging keys) |

Without a disk, any uploaded résumé lives in the container's ephemeral filesystem and is lost on restart, redeploy or instance replacement. **Staging cannot be considered usable until this is fixed.**

## 2. Required configuration

| Item | Required value |
|---|---|
| Disk name | `jobpilot-artifacts-staging` |
| Mount path | `/app/data/artifacts` |
| Size | 1 GB |
| Ownership/writability | writable by the non-root `appuser` (verify after mount; add a startup `chown`/permission check if necessary) |
| Env var | `ARTIFACTS_DIR=/app/data/artifacts` |
| Cost | paid instance + disk (≈ $7 + $0.25/month) |

## 3. Verification procedure (once deployed)

1. Register user A on staging; upload a dummy `resume.txt`.
2. Confirm the API returns 201 and the stored path ends in `.enc` (no plaintext on disk).
3. **Restart the backend** (Render manual restart) and wait for readiness.
4. `GET /api/v1/resumes/{id}` as user A → 200; download → decrypted content matches the upload.
5. Register user B; `GET`/download user A's résumé → **404** (ownership enforced).
6. Delete user A's résumé; confirm the file is removed from the disk and retrieval returns 404.
7. Upload a file just under 10 MB and confirm success; over 10 MB → 413.
8. Confirm logs contain no résumé content.

## 4. Acceptance criteria

| Criterion | Status |
|---|---|
| Disk mounted at `/app/data/artifacts` | NOT EXECUTED |
| File upload writes encrypted blob | NOT EXECUTED |
| File survives backend restart | NOT EXECUTED |
| Retrieval/decryption works after restart | NOT EXECUTED |
| Cross-user access denied | NOT EXECUTED |
| Deletion removes the blob | NOT EXECUTED |
| No plaintext résumé on disk | NOT EXECUTED |

**No claim of production-ready file storage is made.** The local implementation already encrypts and ownership-checks files (verified locally), but hosted persistence is unproven.
