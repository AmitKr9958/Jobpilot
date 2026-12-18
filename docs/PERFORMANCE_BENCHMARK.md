# Performance Benchmark — JobPilot Pro 5.0

**Measured:** 2026-12-18 · **Machine:** Windows 11, ~12 GB RAM, Intel HD 5500 (no usable GPU), Chrome 159, Python 3.14.9, Node 26, Ollama `qwen2.5:3b`
**Method:** each service started on a disposable SQLite database (or the built frontend), timed until the first healthy HTTP response; RSS read from the OS process table. Timings are single-run wall clock, not a statistical sample.

---

## 1. Results

| Component | Metric | Value |
|---|---|---|
| Backend | cold start (schema create, 54 tables) | **13.8 s** (earlier run: 19.5 s — 14–20 s range) |
| Backend | warm start (existing DB) | **5.3 s** |
| Backend | RSS (application process) | **134.8 MB** |
| Frontend (production `server.js`) | start to first 200 | **5.3 s** |
| Frontend | RSS | **88.2 MB** |
| Browser service | start to `/health` | **4.3 s** |
| Browser service | RSS (Node) | **98.8 MB** |
| Chromium (automation context) | memory | **not isolable** — the user's own Chrome (35 processes, ~3.5 GB) was running; measurement would be contaminated |
| Ollama `qwen2.5:3b` | cold call, 2 output tokens | **147.6 s** |
| ATS page open + analyse | per page (real Ashby) | **~2.2 s** before hydration settle; ~3 s after |
| ATS accuracy harness | 3 platforms, 2 loads each | ~40 s wall clock |
| Queue open | per application (browser service + navigation) | ~2–3 s |

## 2. Interpretation for a 12 GB machine

- Core stack RSS: backend 135 MB + frontend 88 MB + browser service 99 MB ≈ **322 MB**, plus Chromium
  and the model. This fits comfortably alongside Chrome; the model is the dominant consumer.
- **CPU inference is the bottleneck**: a cold 2-token completion took 2.5 minutes. Any user-facing AI
  action must be asynchronous with a deterministic fallback; the screening pipeline already runs that
  way (deterministic answers first, model only for phrasing).
- Cold start is dominated by schema creation on a fresh database; warm start is ~5 s. Startup scripts
  should reuse the existing database (the default) rather than recreate it.

## 3. Baseline comparison

| Metric | Baseline (earlier 5.0 audit) | Now |
|---|---|---|
| Backend cold start | ~19.5 s | 13.8 s (same order; SQLite schema variance) |
| Backend RSS | 134.4 MB | 134.8 MB |
| Browser service start | ~4.3 s | 4.3 s |
| Page analyse | ~2.2 s | ~3 s (settle wait added for correctness) |

The only intentional regression is ~0.8 s per page, traded for correctly detecting client-rendered
forms (Ashby went from 0 → 10 fields). That trade is kept.

## 4. Not measured (and not claimed)

- Chrome memory isolated from the user session.
- Queue throughput under sustained load (single-user local product; no load test was run).
- Multi-user concurrency (the product is local/single-user by design).
- Long-running stability beyond the resilience drill (browser kill/restart, backend survival).

## 5. Reproduce

```powershell
# backend cold / warm
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# frontend (after npm run build)
cd ..\frontend
node server.js
# ATS timing
node ..\scripts\ats_accuracy.mjs
# AI latency
ollama run qwen2.5:3b "Reply with the single word: ready"
```
