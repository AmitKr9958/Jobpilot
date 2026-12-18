# Bulk job links + MCP server

**Added:** 2026-12-17 · branch `feature/links-and-mcp` · additive only

This turns "here are 40 job links, apply to them" into a workflow an agent can drive, while keeping
the existing rule that **a human submits**.

## What is new

| Piece | Path | Purpose |
|---|---|---|
| Link parser | `backend/app/services/links.py` | pure: URL extraction, tracking-param stripping, portal classification, company hint, dedupe |
| REST API | `backend/app/api/links_router.py` | `POST /api/v1/links/parse` (dry run), `POST /api/v1/links/queue` (idempotent import) |
| MCP server | `mcp/jobpilot_mcp.py` | stdio JSON-RPC, six tools, **zero new dependencies** |
| Tests | `backend/app/tests/test_links.py`, `test_mcp_server.py` | 24 tests: pure parsing, API auth/idempotency, real subprocess protocol |

Nothing was removed, no migration was needed, and the new router is auth-scoped like every other one.

## Why the MCP server has no dependencies

MCP over stdio is newline-delimited JSON-RPC 2.0. The official SDK would have pulled new packages
into a venv whose pinned set is protecting 442 passing tests. This server implements the protocol
subset it needs — `initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call` —
with the standard library only, and is tested by launching it as a real subprocess.

## Tools

| Tool | Writes? | Needs server/token? | Purpose |
|---|---|---|---|
| `parse_links` | no | no | dry run: URLs → rows, portal counts, company hints |
| `queue_links` | yes | yes | import links into the human-assisted queue (idempotent) |
| `list_queue` | no | yes | queue items by status |
| `queue_counts` | no | yes | counts per status |
| `open_next` | opens a tab | yes | opens the next ready item in Chrome via the browser service, returns page state |
| `preview_item` | no | yes | builds prepared answers for human review |
| `search_jobs` | no | yes | backend advanced search (keywords, location, remote, salary, employment type) |
| `recommended_jobs` | no | yes | explained profile-matched feed |
| `match_score` | no | yes | one job vs the profile, with matched/missing skills |
| `save_job` | yes | yes | save to the tracker (idempotent) |
| `get_profile` | no | yes | the verified profile the matcher/autofill use |
| `dashboard` | no | yes | application funnel + conversion metrics |
| `parse_resume_file` | yes | yes | upload a local PDF/DOCX by path; scanned PDFs stay empty, never invented |
| `tailor_resume` | yes | yes | per-job resume version from a stored resume + stored job, via the local model |
| `get_job_details` | no | yes | full job record by id |
| `get_saved_jobs` | no | yes | saved jobs (pagination unwrapped) |
| `get_application_status` | no | yes | one application record |
| `get_application_history` | no | yes | append-only status events |
| `get_skills_gap` | no | yes | matched vs missing skills (top recommendation if no id) |
| `generate_screening_answer` | no | yes | evidence-grounded screening drafts; missing facts become questions |
| `generate_cover_letter` | no | yes | company-specific letter via the configured model |
| `create_profile_from_resume` | yes | yes | parse → skills → optional profile (never invents a name) |
| `get_system_health` | no | yes | backend health + readiness |

The server never calls the submit endpoint. CAPTCHA/DataDome/login walls are reported, not bypassed.

## Free-of-cost mapping (what was taken from the master scaffold, and what replaced it)

The master file assumes a paid stack. Every paid or hosted piece has a $0 local equivalent that the
project already ships, so nothing in the tool surface requires an account or a card.

| Master scaffold | Cost | Replacement here |
|---|---|---|
| OpenAI `gpt-4o-mini` for matching, parsing, letters | paid per call | Ollama `qwen2.5:3b` locally, or any opted-in provider; deterministic fallback |
| JSearch (RapidAPI) discovery | paid key | Arbeitnow, Remotive, Adzuna (free key), Greenhouse/Lever/Ashby public board APIs |
| Prisma + Postgres + pgvector in Docker | RAM + disk | SQLAlchemy + SQLite (already the local default) |
| Stripe checkout/webhook | fees | not needed — there is no paid tier |
| Vercel + Railway for web/MCP | hosting | `uvicorn` on 127.0.0.1 + MCP over stdio on the same machine |
| Public `/mcp` endpoint with API keys | hosting + key store | local stdio server; no public URL, no API keys to leak |
| Plasmo extension + LinkedIn scraping | ToS risk | existing MV3 extension; discovery only from permitted public APIs |
| `demo-user-id` hard-coded everywhere | security | real JWT auth on every route the tools call |

## Where this is genuinely stronger than Jobright/Simplify

| Capability | Them | Here |
|---|---|---|
| Inference location | cloud only | local Ollama; cloud is opt-in |
| Cost per application | credits / $19.99+ | $0 |
| Match explanation | score + paragraph | score + why + missing skills, from stored evidence |
| Answer provenance | unknown | every screening answer traces to an approved fact |
| Submission | may auto-submit | human-confirmed only, with a validated, append-only registry |
| Agent access | chat UI | MCP tools: an agent can drive the queue and the tracker directly |
| Data residency | their servers | your disk (SQLite + encrypted resume artifacts) |

The honest gaps remain scale (job index breadth), live ATS compatibility proof, and recruiter/company
intelligence — none of which are solved by copying a scaffold.

## Wiring it into an MCP client

```json
{
  "mcpServers": {
    "jobpilot": {
      "command": "C:\\Users\\amitk\\jobpilot-pro\\backend\\.venv\\Scripts\\python.exe",
      "args": ["C:\\Users\\amitk\\jobpilot-pro\\mcp\\jobpilot_mcp.py"],
      "env": {
        "JOBPILOT_API": "http://127.0.0.1:8000",
        "JOBPILOT_TOKEN": "<JWT from the web app>"
      }
    }
  }
}
```

`JOBPILOT_TOKEN` is only needed for the queue tools; `parse_links` works offline.

## The loop

1. Start the backend (`uvicorn app.main:app --port 8000`) and the browser service.
2. Give the agent a list of links.
3. `parse_links` → check the counts and company hints.
4. `queue_links` → items enter the assisted queue; duplicates report `created: 0`.
5. `open_next` → Chrome opens the first ready application; the tool returns what the page shows.
6. `preview_item` → answers are prepared from approved facts and returned for review.
7. **You** review and submit in the browser. The agent cannot press Submit.

## Verification

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest app/tests/test_links.py app/tests/test_mcp_server.py -q
```

Expected: `24 passed`.

The MCP tests are protocol-level: they spawn `mcp/jobpilot_mcp.py`, perform the handshake, list
tools, execute `parse_links` with a duplicated URL list, assert dedupe (`total == 2`,
`{"greenhouse": 1, "workday": 1}`), assert an unknown tool returns JSON-RPC `-32602`, and assert a
network failure is reported as `isError` rather than crashing the server.

### End-to-end run (performed 2026-12-17)

A throwaway instance of the real backend was started on SQLite (`app.main:app`, port 8011,
`CREATE_ALL_ON_START=true`), a user registered over HTTP, and the MCP server launched as a separate
process with `JOBPILOT_API`/`JOBPILOT_TOKEN`. Result:

```
initialize: {'name': 'jobpilot-pro', 'version': '1.0.0'}
queue_links: {"parsed": 3, "by_portal": {"greenhouse": 1, "lever": 1, "workday": 1},
              "created": 3, "updated": 0, "skipped": 0, "errors": []}
list_queue total: 3
  - greenhouse        paused_human  https://boards.greenhouse.io/acme/jobs/1?utm_source=x
  - enterprise_login  paused_human  https://acme.wd1.myworkdayjobs.com/en-US/job/R7
  - direct            ready         https://jobs.lever.co/globex/abc
counts: {"total": 3, "by_status": {"paused_human": 2, "ready": 1}, ...}
```

Two URL forms of the same Greenhouse posting produced **one** item; the portal, not the caller,
decided the initial state (Greenhouse and Workday start paused for human verification, a direct
career link starts ready).

Note on vocabulary: `by_portal` in the queue response is the *source* classification
(greenhouse/lever/workday). The stored `portal_type` uses the execution vocabulary the agent
already relies on (`direct`, `enterprise_login`, `greenhouse`, …), which is why the queue listing
shows different names.

### Expanded tool surface — same harness, second run

Against a fresh SQLite backend on port 8012, the MCP client listed **14 tools** and executed the
read-only ones end to end:

```
server: {'name': 'jobpilot-pro', 'version': '1.0.0'} | tools: 14
search_jobs:          {"count": 0, "jobs": []}
recommended_jobs:     {"count": 0, "jobs": []}
dashboard:            {"user_id": 1, "total_jobs": 0, "saved_jobs": 0, "applications": {"total": 0, ...}}
parse_resume_file:    ERROR: RuntimeError: file not found: C:\nope\x.pdf   ← reported, not crashed
```

Empty registries are expected on a fresh database; the point is that every call reached the real
authenticated backend. Request shapes are pinned separately by unit tests (only supplied filters are
sent, `save_job` posts `{job_id, notes}`, `tailor_resume` composes sections + job description before
the optimize call).

### Connected to DeepSeek Harness (2026-12-17)

Installed as a config-only bundle (`C:\JobPilotPro\dsh-mcp-jobpilot`, patch inserting
`@deepseek-ai/dsh-mcp-client` with `transport: stdio`). The running session then listed it:

```
MCP resource servers: ["jobpilot", "simplify"]
```

The token is read per request from `JOBPILOT_TOKEN_FILE` (`jobpilot-pro\tmp\mcp-token.txt`), so a
short-lived JWT never has to live in harness config and can be refreshed by rewriting one file.
`JOBPILOT_TOKEN` in the environment still wins when set.

The web app also ships an **/mcp** page (nav → More → MCP Server) listing the 24 tools, the exact
client configuration with a copy button, the safety guarantees, and the paste-links → open → review →
submit loop. It is a static page, so it renders with no backend running.

The **/queue** page (nav → More → Bulk apply queue) is the same workflow with a UI: paste links, preview
the parse (portal counts, company hints, duplicate collapse), queue them, then open an item and read what
the browser saw. It calls `POST /links/parse`, `POST /links/queue`, `GET /agent/assisted/queue` and
`POST /agent/assisted/items/{id}/open` — exactly the endpoints the MCP server exposes.

### A real application page opened (Chrome leg)

Started the backend on SQLite and the Node browser service on 8791, queued one public Ashby posting,
and called the same `open` path `open_next` uses:

```
queue:  {'parsed': 1, 'by_portal': {'ashby': 1}, 'created': 1}
item:   1 direct awaiting_input
opened: {'status': 'ready', 'title': 'Data Architect @ Techtorch',
         'captcha': False, 'login': False, 'fields': 0}
```

Headless Chromium reached the real page, read its title, and found no CAPTCHA or login wall. `fields:
0` is expected on this posting: Ashby renders the form after an Apply step, so the first analysis sees
the posting shell. Nothing was filled or submitted.

## Deliberate gaps

- No auto-submit through MCP. Submission stays behind the existing validated endpoint.
- No job-text scoring on import: a bare URL has no description to score. Scoring happens when the
  browser service reads the page (`preview_item`), or via the existing matching endpoints.
- `queue_links` accepts URL lists only; the extension's existing paste parser (`Title | Company | URL`)
  remains the richer path for title/company metadata.
