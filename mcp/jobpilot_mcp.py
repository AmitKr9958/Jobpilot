#!/usr/bin/env python3
"""JobPilot Pro MCP server (stdio, dependency-free).

Exposes the application queue to any MCP client (DeepSeek Harness, Claude Code,
Cursor, …) so an agent can take a pasted list of job links and drive the existing
human-assisted workflow:

    parse_links → queue_links → list_queue → open_next → preview_item
                                                     └─ human review ─► submit

Design notes
------------
* **No new dependencies.** MCP over stdio is newline-delimited JSON-RPC 2.0, so
  this file uses only the standard library. That keeps the backend's pinned
  dependency set (and its 442 tests) untouched.
* **No bypass.** Every mutating call hits the existing authenticated REST API;
  the server never clicks Submit. `open_next` opens a page in the user's Chrome
  and returns whatever the page shows, including CAPTCHA/login walls.
* **Offline-safe.** `parse_links` is computed locally from the same pure module
  the backend uses, so it works with no server, no token and no network.

Configuration
-------------
    JOBPILOT_API    default http://127.0.0.1:8000
    JOBPILOT_TOKEN  JWT from the web app (required for queue tools)

Run:  python mcp/jobpilot_mcp.py
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parents[1]
API = os.environ.get("JOBPILOT_API", "http://127.0.0.1:8000").rstrip("/")


def _resolve_token() -> str:
    """JWT from the environment, else from a file the user can refresh in place.

    Keeping the token in a file (not in a client config) means a short-lived JWT
    never gets copied into harness config or conversation text.
    """
    token = os.environ.get("JOBPILOT_TOKEN", "").strip()
    if token:
        return token
    path = os.environ.get("JOBPILOT_TOKEN_FILE", "").strip()
    if path:
        try:
            return Path(path).read_text(encoding="utf-8").strip()
        except OSError:
            return ""
    return ""


TOKEN = _resolve_token()
PROTOCOL_VERSION = "2025-06-18"

LINKS_PATH = ROOT / "backend" / "app" / "services" / "links.py"


def _load_links() -> Any:
    spec = importlib.util.spec_from_file_location("jpp_links", LINKS_PATH)
    if spec is None or spec.loader is None:  # pragma: no cover - packaging guard
        raise RuntimeError(f"cannot load {LINKS_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


LINKS = _load_links()


def http_json(method: str, path: str, payload: Optional[Dict[str, Any]] = None) -> Any:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(f"{API}{path}", data=data, method=method)
    request.add_header("Content-Type", "application/json")
    token = _resolve_token()
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            return json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:400]
        raise RuntimeError(f"HTTP {exc.code} from {path}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"cannot reach {API}: {exc.reason}") from exc


# --------------------------------------------------------------------------- tools

def _tool_parse(arguments: Dict[str, Any]) -> Any:
    rows = LINKS.build_rows(str(arguments.get("text") or ""), arguments.get("urls"))
    return {"total": len(rows), "by_portal": LINKS.summarize(rows), "items": rows}


def _tool_queue(arguments: Dict[str, Any]) -> Any:
    return http_json(
        "POST",
        "/api/v1/links/queue",
        {"text": str(arguments.get("text") or ""), "urls": arguments.get("urls")},
    )


def _tool_list(arguments: Dict[str, Any]) -> Any:
    status = arguments.get("status")
    limit = int(arguments.get("limit") or 50)
    query = f"?limit={max(1, min(limit, 500))}"
    if status:
        query += f"&status={urllib.parse.quote(str(status))}"
    return http_json("GET", f"/api/v1/agent/assisted/queue{query}")


def _tool_counts(_: Dict[str, Any]) -> Any:
    return http_json("GET", "/api/v1/agent/assisted/counts")


def _tool_open_next(arguments: Dict[str, Any]) -> Any:
    queue = _tool_list({"status": arguments.get("status") or "ready", "limit": 1})
    items = queue.get("items") or []
    if not items:
        return {"opened": None, "reason": "queue is empty for that status"}
    item = items[0]
    result = http_json("POST", f"/api/v1/agent/assisted/items/{item['id']}/open")
    return {"opened": item, "result": result}


def _tool_preview(arguments: Dict[str, Any]) -> Any:
    item_id = int(arguments["item_id"])
    return http_json("POST", f"/api/v1/agent/assisted/items/{item_id}/preview")


def _tool_search_jobs(arguments: Dict[str, Any]) -> Any:
    payload: Dict[str, Any] = {
        "keywords": arguments.get("query") or arguments.get("keywords"),
        "location": arguments.get("location"),
        "remote": arguments.get("remote"),
        "min_salary": arguments.get("min_salary"),
        "employment_type": arguments.get("employment_type"),
    }
    payload = {k: v for k, v in payload.items() if v not in (None, "")}
    jobs = http_json("POST", "/api/v1/jobs/search", payload)
    limit = int(arguments.get("limit") or 10)
    return {"count": len(jobs), "jobs": jobs[: max(1, min(limit, 50))]}


def _tool_recommended(arguments: Dict[str, Any]) -> Any:
    limit = int(arguments.get("limit") or 10)
    jobs = http_json("GET", "/api/v1/jobs/recommended")
    return {"count": len(jobs), "jobs": jobs[: max(1, min(limit, 50))]}


def _tool_match_score(arguments: Dict[str, Any]) -> Any:
    job_id = int(arguments["job_id"])
    return http_json("GET", f"/api/v1/jobs/{job_id}/match")


def _tool_save_job(arguments: Dict[str, Any]) -> Any:
    return http_json(
        "POST",
        "/api/v1/saved-jobs",
        {"job_id": int(arguments["job_id"]), "notes": arguments.get("notes")},
    )


def _tool_profile(_: Dict[str, Any]) -> Any:
    return http_json("GET", "/api/v1/users/me/profile")


def _tool_dashboard(_: Dict[str, Any]) -> Any:
    return http_json("GET", "/api/v1/analytics/dashboard")


def _multipart(field: str, filename: str, content: bytes, content_type: str) -> tuple[bytes, str]:
    boundary = "----jobpilot" + str(abs(hash(filename)) % 10**12)
    body = b"".join(
        [
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'.encode(),
            f"Content-Type: {content_type}\r\n\r\n".encode(),
            content,
            b"\r\n",
            f"--{boundary}--\r\n".encode(),
        ]
    )
    return body, f"multipart/form-data; boundary={boundary}"


def _upload_resume(filename: str, content: bytes, content_type: str) -> Any:
    if len(content) > 10 * 1024 * 1024:
        raise RuntimeError("resume is larger than 10 MB")
    body, content_type_header = _multipart("file", filename, content, content_type)
    request = urllib.request.Request(f"{API}/api/v1/resumes/upload", data=body, method="POST")
    request.add_header("Content-Type", content_type_header)
    token = _resolve_token()
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} from /resumes/upload: {exc.read().decode('utf-8', 'replace')[:400]}") from exc


def _tool_parse_resume(arguments: Dict[str, Any]) -> Any:
    path = Path(str(arguments["path"])).expanduser()
    if not path.is_file():
        raise RuntimeError(f"file not found: {path}")
    suffix = path.suffix.lower()
    mime = {
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".txt": "text/plain",
    }.get(suffix, "application/octet-stream")
    if suffix not in {".pdf", ".docx", ".txt"}:
        raise RuntimeError(f"unsupported resume type: {suffix or '(none)'}")
    return _upload_resume(path.name, path.read_bytes(), mime)


def _tool_parse_resume_text(arguments: Dict[str, Any]) -> Any:
    """Same parser as a file upload, but the resume arrives as pasted text."""
    import tempfile

    text = str(arguments.get("text") or "").strip()
    if len(text) < 50:
        raise RuntimeError("resume text is too short to parse")
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as handle:
        handle.write(text[:200_000])
        temp_path = Path(handle.name)
    try:
        return _upload_resume("pasted-resume.txt", temp_path.read_bytes(), "text/plain")
    finally:
        try:
            temp_path.unlink()
        except OSError:
            pass


def _tool_tailor(arguments: Dict[str, Any]) -> Any:
    resume_id = int(arguments["resume_id"])
    job_id = int(arguments["job_id"])
    sections = http_json("GET", f"/api/v1/resumes/{resume_id}/sections")
    job = http_json("GET", f"/api/v1/jobs/{job_id}")
    payload = {
        "master_sections": sections.get("sections") or sections,
        "job_id": job_id,
        "job_title": job.get("title") or "",
        "job_description": job.get("description") or "",
        "profile": {},
    }
    return http_json("POST", f"/api/v1/resumes/{resume_id}/optimize", payload)


TOOLS: list[dict[str, Any]] = [
    {
        "name": "parse_links",
        "description": "Dry run: turn pasted job URLs into queue rows (portal, company hint, dedupe). No network, no writes.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Free text containing job URLs"},
                "urls": {"type": "array", "items": {"type": "string"}},
            },
        },
    },
    {
        "name": "queue_links",
        "description": "Parse and import links into the human-assisted application queue (idempotent). Requires JOBPILOT_TOKEN.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "urls": {"type": "array", "items": {"type": "string"}},
            },
        },
    },
    {
        "name": "list_queue",
        "description": "List queued applications, optionally filtered by status (ready, paused_human, blocked, prepared, …).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500},
            },
        },
    },
    {
        "name": "queue_counts",
        "description": "Counts by queue status for the signed-in user.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "open_next",
        "description": "Open the next ready application in the user's Chrome via the local browser service and return the page state. Never submits.",
        "inputSchema": {
            "type": "object",
            "properties": {"status": {"type": "string"}},
        },
    },
    {
        "name": "preview_item",
        "description": "Build the prepared answers for one queue item and return them for human review. Never submits.",
        "inputSchema": {
            "type": "object",
            "properties": {"item_id": {"type": "integer"}},
            "required": ["item_id"],
        },
    },
    {
        "name": "search_jobs",
        "description": "Search the local job registry with the backend's advanced filters (keywords, location, remote, salary, employment type).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Free-text keywords"},
                "location": {"type": "string"},
                "remote": {"type": "boolean"},
                "min_salary": {"type": "integer"},
                "employment_type": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
        },
    },
    {
        "name": "recommended_jobs",
        "description": "Top profile-matched jobs from the backend's explained recommendation engine.",
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 50}},
        },
    },
    {
        "name": "match_score",
        "description": "Explainable match between the signed-in profile and one job, including matched/missing skills.",
        "inputSchema": {
            "type": "object",
            "properties": {"job_id": {"type": "integer"}},
            "required": ["job_id"],
        },
    },
    {
        "name": "save_job",
        "description": "Save a job to the tracker (idempotent).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "job_id": {"type": "integer"},
                "notes": {"type": "string"},
            },
            "required": ["job_id"],
        },
    },
    {
        "name": "get_profile",
        "description": "Read the verified profile the matcher and autofill use.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "dashboard",
        "description": "Application funnel and conversion metrics for the signed-in user.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "parse_resume_file",
        "description": "Upload a local PDF/DOCX/TXT resume by path and store its parsed sections. Never invents text for scanned PDFs.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Absolute path to the resume file"}},
            "required": ["path"],
        },
    },
    {
        "name": "parse_resume_text",
        "description": "Parse resume text pasted into the chat (same parser as an upload) and store the sections.",
        "inputSchema": {
            "type": "object",
            "properties": {"text": {"type": "string", "description": "Resume content as plain text"}},
            "required": ["text"],
        },
    },
    {
        "name": "tailor_resume",
        "description": "Generate a job-specific resume version from a stored resume and a stored job (uses the configured local model).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "resume_id": {"type": "integer"},
                "job_id": {"type": "integer"},
            },
            "required": ["resume_id", "job_id"],
        },
    },
]

HANDLERS = {
    "parse_links": _tool_parse,
    "queue_links": _tool_queue,
    "list_queue": _tool_list,
    "queue_counts": _tool_counts,
    "open_next": _tool_open_next,
    "preview_item": _tool_preview,
    "search_jobs": _tool_search_jobs,
    "recommended_jobs": _tool_recommended,
    "match_score": _tool_match_score,
    "save_job": _tool_save_job,
    "get_profile": _tool_profile,
    "dashboard": _tool_dashboard,
    "parse_resume_file": _tool_parse_resume,
    "parse_resume_text": _tool_parse_resume_text,
    "tailor_resume": _tool_tailor,
}


# --------------------------------------------------------------------------- protocol

def _error(msg_id: Any, code: int, message: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def handle(message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    method = message.get("method")
    msg_id = message.get("id")

    if msg_id is None:  # notification — never answered
        return None
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "jobpilot-pro", "version": "1.0.0"},
                "instructions": (
                    "JobPilot Pro queue tools. Parse or queue job links, then open/preview "
                    "one at a time. Submitting is always a human action."
                ),
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
    if method in {"resources/list", "prompts/list"}:
        key = "resources" if method.startswith("resources") else "prompts"
        return {"jsonrpc": "2.0", "id": msg_id, "result": {key: []}}
    if method == "tools/call":
        params = message.get("params") or {}
        name = params.get("name")
        arguments = params.get("arguments") or {}
        handler = HANDLERS.get(str(name))
        if handler is None:
            return _error(msg_id, -32602, f"unknown tool: {name}")
        try:
            payload = handler(arguments)
            text = json.dumps(payload, ensure_ascii=False)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"content": [{"type": "text", "text": text}]},
            }
        except Exception as exc:  # noqa: BLE001 - reported to the client, never swallowed
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "isError": True,
                    "content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}],
                },
            }
    return _error(msg_id, -32601, f"method not found: {method}")


def main() -> int:
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            message = json.loads(raw)
        except json.JSONDecodeError as exc:
            print(json.dumps(_error(None, -32700, f"parse error: {exc}")), flush=True)
            continue
        response = handle(message)
        if response is not None:
            print(json.dumps(response, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
