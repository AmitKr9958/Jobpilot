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

The server never calls the submit endpoint. CAPTCHA/DataDome/login walls are reported, not bypassed.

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

## Deliberate gaps

- No auto-submit through MCP. Submission stays behind the existing validated endpoint.
- No job-text scoring on import: a bare URL has no description to score. Scoring happens when the
  browser service reads the page (`preview_item`), or via the existing matching endpoints.
- `queue_links` accepts URL lists only; the extension's existing paste parser (`Title | Company | URL`)
  remains the richer path for title/company metadata.
