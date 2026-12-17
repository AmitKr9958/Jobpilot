"""A tiny, fully local mock of Google's OAuth 2.0 + Sheets v4 REST APIs.

The JobPilot 4.0 Google-Sheets queue is implemented against the public REST
APIs with plain ``httpx``.  Unit tests must never touch Google (no network, no
real account, no credentials), so this module provides an in-memory HTTP server
that speaks just enough of the protocol:

    POST /token                                  OAuth code exchange + refresh
    POST /revoke                                 token revocation
    GET  /oauth/authorize                        consent URL target (no-op)
    POST /v4/spreadsheets                        create spreadsheet
    GET  /v4/spreadsheets/{id}                   spreadsheet metadata
    GET  /v4/spreadsheets/{id}/values/{range}    values.get
    PUT  /v4/spreadsheets/{id}/values/{range}    values.update (USER_ENTERED)
    POST /v4/spreadsheets/{id}:batchUpdate       appendCells / updateCells
    POST /v4/spreadsheets/{id}/values:batchUpdate  values.batchUpdate
    POST /v4/spreadsheets/{id}/values/{range}:append  values.append

Test control endpoints (never called by production code):

    GET  /_health        liveness probe used by ``sheets.status`` in mock mode
    GET  /_state         JSON snapshot: spreadsheet rows, token counts, requests
    POST /_reset         wipe all state
    POST /_control       inject an auth code, seed a sheet, queue failures, revoke
                         access tokens, ...

Failure injection is how the retry/backoff behaviour is tested offline:
``{"inject": [{"status": 429, "match": "/values/", "method": "GET"}]}`` makes the
next matching request fail with HTTP 429.

Everything is in memory and process-local: nothing is persisted and nothing is
logged.  Meant for ``pytest`` only.
"""

from __future__ import annotations

import json
import re
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

import httpx

# OAuth client used when the operator did not configure a real one.  The mock
# accepts any client id/secret, so tests do not need Google credentials.
DEFAULT_CLIENT_ID = "mock-client-id"
DEFAULT_CLIENT_SECRET = "mock-client-secret"

_TOKEN_SCOPE = (
    "https://www.googleapis.com/auth/spreadsheets "
    "https://www.googleapis.com/auth/drive.file"
)

_COLUMN_RE = re.compile(r"^([A-Za-z]*)(\d*)$")


# --------------------------------------------------------------------------- #
# A1 notation helpers
# --------------------------------------------------------------------------- #
def column_letter(index: int) -> str:
    """0-based column index -> spreadsheet letter (0 -> A, 26 -> AA)."""
    if index < 0:
        raise ValueError("column index must be >= 0")
    letters = ""
    n = index + 1
    while n:
        n, rem = divmod(n - 1, 26)
        letters = chr(ord("A") + rem) + letters
    return letters


def column_index(letters: str) -> int:
    """Spreadsheet letters -> 0-based column index (A -> 0, AA -> 26)."""
    index = 0
    for char in letters.upper():
        if not ("A" <= char <= "Z"):
            raise ValueError(f"invalid column letters: {letters!r}")
        index = index * 26 + (ord(char) - ord("A") + 1)
    return index - 1


def _parse_cell(cell: str) -> Tuple[int, int]:
    match = _COLUMN_RE.match(cell.strip().replace("$", ""))
    if not match:
        raise ValueError(f"invalid A1 cell: {cell!r}")
    letters, row = match.groups()
    return (int(row) - 1 if row else 0), (column_index(letters) if letters else 0)


def parse_a1_range(spec: str, default_tab: str = "Sheet1") -> Tuple[str, int, int, int, int]:
    """Parse ``'Tab'!A1:R10`` (or ``A1``/``A1:R10``) into 0-based bounds."""
    raw = unquote((spec or "").strip())
    tab = default_tab
    cells = raw
    if "!" in raw:
        tab_part, cells = raw.rsplit("!", 1)
        tab = tab_part.strip()
        if len(tab) >= 2 and tab[0] == "'" and tab[-1] == "'":
            tab = tab[1:-1].replace("''", "'")
    cells = cells.strip()
    if not cells:
        return tab, 0, 0, 10_000, 18278
    if ":" in cells:
        start, end = cells.split(":", 1)
    else:
        start, end = cells, ""
    r1, c1 = _parse_cell(start)
    if end.strip():
        r2, c2 = _parse_cell(end)
    else:
        r2, c2 = r1, c1
    if r2 < r1:
        r2 = r1
    if c2 < c1:
        c2 = c1
    return tab, r1, c1, r2, c2


def _cell_value(value: Any) -> str:
    """Extract a user-entered cell value from an ExtendedValue dict."""
    if isinstance(value, dict):
        if "userEnteredValue" in value:
            value = value.get("userEnteredValue")
            if isinstance(value, dict):
                for key in ("stringValue", "numberValue", "boolValue", "formulaValue"):
                    if key in value:
                        return "" if value[key] is None else str(value[key])
                return ""
            return "" if value is None else str(value)
        return str(value)
    return "" if value is None else str(value)


# --------------------------------------------------------------------------- #
# State
# --------------------------------------------------------------------------- #
class MockGoogleSheetsState:
    """Everything the mock knows, guarded by a re-entrant lock."""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.spreadsheets: Dict[str, Dict[str, Any]] = {}
        self.auth_codes: Dict[str, Dict[str, Any]] = {}
        self.access_tokens: Dict[str, Dict[str, Any]] = {}
        self.refresh_tokens: Dict[str, Dict[str, Any]] = {}
        self.revoked_tokens: set[str] = set()
        self.failures: List[Dict[str, Any]] = []
        self.requests: List[Dict[str, Any]] = []
        self._next_sheet_id = 0

    # -- reset / control ---------------------------------------------------- #
    def reset(self) -> None:
        with self.lock:
            self.spreadsheets.clear()
            self.auth_codes.clear()
            self.access_tokens.clear()
            self.refresh_tokens.clear()
            self.revoked_tokens.clear()
            self.failures.clear()
            self.requests.clear()
            self._next_sheet_id = 0

    def queue_failures(self, entries: List[Dict[str, Any]]) -> None:
        with self.lock:
            self.failures.extend(entries)

    def issue_auth_code(self, code: str, payload: Optional[Dict[str, Any]] = None) -> str:
        with self.lock:
            self.auth_codes[code] = dict(payload or {})
            return code

    def revoke_access_tokens(self) -> None:
        with self.lock:
            for token in list(self.access_tokens):
                self.revoked_tokens.add(token)
            self.access_tokens.clear()

    def seed_spreadsheet(
        self,
        rows: List[List[Any]],
        *,
        spreadsheet_id: Optional[str] = None,
        tab: str = "Sheet1",
        title: str = "JobPilot Queue",
    ) -> str:
        with self.lock:
            spreadsheet_id = spreadsheet_id or f"mock-sheet-{uuid.uuid4().hex[:16]}"
            doc = {
                "id": spreadsheet_id,
                "title": title,
                "sheets": {
                    tab: {
                        "sheetId": self._next_sheet_id,
                        "title": tab,
                        "rows": self._normalise_rows(rows),
                    }
                },
            }
            self._next_sheet_id += 1
            self.spreadsheets[spreadsheet_id] = doc
            return spreadsheet_id

    # -- snapshots ---------------------------------------------------------- #
    def snapshot(self) -> Dict[str, Any]:
        with self.lock:
            return {
                "spreadsheets": {
                    sheet_id: {
                        "title": doc["title"],
                        "sheets": {
                            tab: {
                                "sheetId": sheet["sheetId"],
                                "rows": [list(row) for row in sheet["rows"]],
                            }
                            for tab, sheet in doc["sheets"].items()
                        },
                    }
                    for sheet_id, doc in self.spreadsheets.items()
                },
                "auth_codes": len(self.auth_codes),
                "access_tokens": len(self.access_tokens),
                "refresh_tokens": len(self.refresh_tokens),
                "revoked_tokens": len(self.revoked_tokens),
                "pending_failures": len(self.failures),
                "requests": [dict(item) for item in self.requests],
            }

    def sheet_rows(self, spreadsheet_id: str, tab: str = "Sheet1") -> List[List[str]]:
        with self.lock:
            doc = self.spreadsheets.get(spreadsheet_id) or {}
            sheet = (doc.get("sheets") or {}).get(tab) or {}
            return [list(row) for row in sheet.get("rows") or []]

    # -- internal helpers --------------------------------------------------- #
    @staticmethod
    def _normalise_rows(rows: List[List[Any]]) -> List[List[str]]:
        normalised: List[List[str]] = []
        for row in rows or []:
            normalised.append(["" if cell is None else str(cell) for cell in row])
        while normalised and not any(str(cell).strip() for cell in normalised[-1]):
            normalised.pop()
        return normalised

    def get_values(
        self, spreadsheet_id: str, tab: str, r1: int, c1: int, r2: int, c2: int
    ) -> List[List[str]]:
        with self.lock:
            doc = self.spreadsheets[spreadsheet_id]
            sheet = doc["sheets"].get(tab)
            if sheet is None:
                raise KeyError(tab)
            rows = sheet["rows"]
            if not rows:
                return []
            last_data_row = -1
            for index in range(r1, min(r2, len(rows) - 1) + 1):
                row = rows[index]
                if any(
                    str(row[col]).strip()
                    for col in range(c1, min(c2, len(row) - 1) + 1)
                    if str(row[col]).strip()
                ):
                    last_data_row = index
            if last_data_row < r1:
                return []
            out: List[List[str]] = []
            for index in range(r1, last_data_row + 1):
                row = rows[index] if index < len(rows) else []
                values = [
                    str(row[col]) if col < len(row) else ""
                    for col in range(c1, c2 + 1)
                ]
                while values and values[-1] == "":
                    values.pop()
                out.append(values)
            return out

    def set_values(
        self, spreadsheet_id: str, tab: str, r1: int, c1: int, values: List[List[Any]]
    ) -> int:
        """Write a rectangular block; returns the number of cells written."""
        with self.lock:
            doc = self.spreadsheets[spreadsheet_id]
            sheet = doc["sheets"].get(tab)
            if sheet is None:
                raise KeyError(tab)
            rows = sheet["rows"]
            written = 0
            for offset, row_values in enumerate(values or []):
                index = r1 + offset
                while len(rows) <= index:
                    rows.append([])
                row = rows[index]
                for column_offset, raw_value in enumerate(row_values or []):
                    column = c1 + column_offset
                    while len(row) <= column:
                        row.append("")
                    row[column] = _cell_value(raw_value)
                    written += 1
            while rows and not any(str(cell).strip() for cell in rows[-1]):
                rows.pop()
            return written

    def last_data_row(self, spreadsheet_id: str, tab: str) -> int:
        """Index of the last row containing any value (-1 for an empty sheet)."""
        with self.lock:
            rows = self.spreadsheets[spreadsheet_id]["sheets"][tab]["rows"]
            last = -1
            for index, row in enumerate(rows):
                if any(str(cell).strip() for cell in row):
                    last = index
            return last

    def find_sheet(self, spreadsheet_id: str, tab: str) -> Dict[str, Any]:
        with self.lock:
            doc = self.spreadsheets[spreadsheet_id]
            sheet = doc["sheets"].get(tab)
            if sheet is None:
                raise KeyError(tab)
            return sheet

    def sheet_by_id(self, spreadsheet_id: str, sheet_id: int) -> Dict[str, Any]:
        with self.lock:
            doc = self.spreadsheets[spreadsheet_id]
            for sheet in doc["sheets"].values():
                if sheet["sheetId"] == sheet_id:
                    return sheet
            raise KeyError(sheet_id)

    def metadata(self, spreadsheet_id: str) -> Dict[str, Any]:
        with self.lock:
            doc = self.spreadsheets[spreadsheet_id]
            return {
                "spreadsheetId": spreadsheet_id,
                "properties": {"title": doc["title"]},
                "sheets": [
                    {
                        "properties": {
                            "sheetId": sheet["sheetId"],
                            "title": sheet["title"],
                            "index": index,
                        }
                    }
                    for index, sheet in enumerate(doc["sheets"].values())
                ],
            }


# --------------------------------------------------------------------------- #
# HTTP handler
# --------------------------------------------------------------------------- #
class _Handler(BaseHTTPRequestHandler):
    server_version = "MockGoogleSheets/1.0"

    # Silence the default stderr access log: tests should stay quiet.
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    # -- plumbing ----------------------------------------------------------- #
    @property
    def state(self) -> MockGoogleSheetsState:
        return self.server.state  # type: ignore[attr-defined]

    def _read_body(self) -> bytes:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        return self.rfile.read(length) if length > 0 else b""

    def _json_body(self) -> Dict[str, Any]:
        raw = self._read_body()
        if not raw:
            return {}
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {}
        return parsed if isinstance(parsed, dict) else {}

    def _form_body(self) -> Dict[str, str]:
        raw = self._read_body()
        if not raw:
            return {}
        try:
            parsed = parse_qs(raw.decode("utf-8"), keep_blank_values=True)
        except UnicodeDecodeError:
            return {}
        return {key: values[0] for key, values in parsed.items() if values}

    def _send(self, status: int, payload: Optional[Dict[str, Any]] = None) -> None:
        body = json.dumps(payload if payload is not None else {}).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):  # client went away
            pass

    def _route(self) -> Tuple[str, Dict[str, List[str]]]:
        parsed = urlparse(self.path)
        return unquote(parsed.path), parse_qs(parsed.query)

    def _authorized(self) -> bool:
        header = self.headers.get("Authorization") or ""
        if not header.lower().startswith("bearer "):
            return False
        token = header[7:].strip()
        with self.state.lock:
            return token in self.state.access_tokens and token not in self.state.revoked_tokens

    def _maybe_fail(self, method: str, path: str) -> bool:
        with self.state.lock:
            for index, entry in enumerate(self.state.failures):
                if entry.get("method") and str(entry["method"]).upper() != method:
                    continue
                match = entry.get("match")
                if match and str(match) not in path:
                    continue
                failure = self.state.failures.pop(index)
                break
            else:
                return False
        status = int(failure.get("status") or 500)
        body = failure.get("body")
        if not isinstance(body, dict):
            body = {
                "error": {
                    "code": status,
                    "message": "Injected failure",
                    "status": "INJECTED",
                }
            }
        self._send(status, body)
        return True

    def _record(self, method: str, path: str, query: Dict[str, List[str]]) -> None:
        with self.state.lock:
            if len(self.state.requests) < 500:
                self.state.requests.append(
                    {
                        "method": method,
                        "path": path,
                        "query": {key: list(values) for key, values in query.items()},
                    }
                )

    def _error(self, status: int, message: str, status_name: str = "ERROR") -> None:
        self._send(status, {"error": {"code": status, "message": message, "status": status_name}})

    # -- HTTP verbs --------------------------------------------------------- #
    def do_GET(self) -> None:  # noqa: N802
        self._dispatch("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch("POST")

    def do_PUT(self) -> None:  # noqa: N802
        self._dispatch("PUT")

    def do_DELETE(self) -> None:  # noqa: N802
        self._dispatch("DELETE")

    def _dispatch(self, method: str) -> None:
        path, query = self._route()
        if path.startswith("/_"):
            self._control_route(method, path)
            return
        self._record(method, path, query)
        if self._maybe_fail(method, path):
            return
        try:
            if path in ("/token", "/oauth2/v4/token"):
                self._token_endpoint()
            elif path == "/revoke":
                self._revoke_endpoint()
            elif path == "/oauth/authorize":
                self._send(200, {"authorize": True, "state": (query.get("state") or [""])[0]})
            elif path.startswith("/v4/spreadsheets"):
                self._sheets_route(method, path, query)
            else:
                self._error(404, f"Unknown endpoint: {path}", "NOT_FOUND")
        except KeyError as exc:
            self._error(404, f"Requested entity was not found: {exc}", "NOT_FOUND")
        except ValueError as exc:
            self._error(400, f"Invalid request: {exc}", "INVALID_ARGUMENT")

    # -- test-control endpoints -------------------------------------------- #
    def _control_route(self, method: str, path: str) -> None:
        if path == "/_health":
            self._send(200, {"ok": True})
            return
        if path == "/_state" and method == "GET":
            self._send(200, self.state.snapshot())
            return
        if method != "POST":
            self._error(405, "Method not allowed")
            return
        body = self._json_body()
        if path == "/_reset":
            self.state.reset()
            self._send(200, {"ok": True})
            return
        if path == "/_control":
            self._apply_control(body)
            self._send(200, {"ok": True})
            return
        self._error(404, f"Unknown control endpoint: {path}", "NOT_FOUND")

    def _apply_control(self, body: Dict[str, Any]) -> None:
        if body.get("reset"):
            self.state.reset()
        if isinstance(body.get("auth_code"), str):
            self.state.issue_auth_code(
                body["auth_code"],
                {"client_id": body.get("client_id"), "scope": _TOKEN_SCOPE},
            )
        if isinstance(body.get("auth_codes"), list):
            for code in body["auth_codes"]:
                if isinstance(code, str):
                    self.state.issue_auth_code(code, {"scope": _TOKEN_SCOPE})
        if isinstance(body.get("inject"), list):
            self.state.queue_failures([entry for entry in body["inject"] if isinstance(entry, dict)])
        if body.get("revoke_access_tokens"):
            self.state.revoke_access_tokens()
        seed = body.get("seed_spreadsheet")
        if isinstance(seed, dict):
            self.state.seed_spreadsheet(
                seed.get("rows") or [],
                spreadsheet_id=seed.get("spreadsheet_id"),
                tab=seed.get("tab") or "Sheet1",
                title=seed.get("title") or "JobPilot Queue",
            )

    # -- OAuth endpoints ---------------------------------------------------- #
    def _token_endpoint(self) -> None:
        form = self._form_body()
        grant_type = form.get("grant_type") or ""
        if grant_type == "authorization_code":
            code = form.get("code") or ""
            with self.state.lock:
                record = self.state.auth_codes.pop(code, None)
            if record is None:
                self._send(
                    400,
                    {
                        "error": "invalid_grant",
                        "error_description": "Bad Request: authorization code is invalid or already used",
                    },
                )
                return
            access = f"mock-access-{uuid.uuid4().hex}"
            refresh = f"mock-refresh-{uuid.uuid4().hex}"
            with self.state.lock:
                self.state.access_tokens[access] = {
                    "refresh_token": refresh,
                    "expires_in": 3600,
                    "grant_type": grant_type,
                }
                self.state.refresh_tokens[refresh] = {
                    "client_id": form.get("client_id"),
                    "scope": _TOKEN_SCOPE,
                }
            self._send(
                200,
                {
                    "access_token": access,
                    "refresh_token": refresh,
                    "expires_in": 3600,
                    "refresh_token_expires_in": 90 * 24 * 3600,
                    "scope": _TOKEN_SCOPE,
                    "token_type": "Bearer",
                },
            )
            return
        if grant_type == "refresh_token":
            refresh = form.get("refresh_token") or ""
            with self.state.lock:
                known = refresh in self.state.refresh_tokens and refresh not in self.state.revoked_tokens
            if not known:
                self._send(
                    400,
                    {
                        "error": "invalid_grant",
                        "error_description": "Token has been expired or revoked.",
                    },
                )
                return
            access = f"mock-access-{uuid.uuid4().hex}"
            with self.state.lock:
                self.state.access_tokens[access] = {
                    "refresh_token": refresh,
                    "expires_in": 3600,
                    "grant_type": grant_type,
                }
            self._send(
                200,
                {
                    "access_token": access,
                    "expires_in": 3600,
                    "scope": _TOKEN_SCOPE,
                    "token_type": "Bearer",
                },
            )
            return
        self._send(
            400,
            {"error": "unsupported_grant_type", "error_description": grant_type or "missing grant_type"},
        )

    def _revoke_endpoint(self) -> None:
        form = self._form_body()
        token = form.get("token") or ""
        with self.state.lock:
            self.state.revoked_tokens.add(token)
            self.state.access_tokens.pop(token, None)
            self.state.refresh_tokens.pop(token, None)
        self._send(200, {})

    # -- Sheets endpoints --------------------------------------------------- #
    def _sheets_route(self, method: str, path: str, query: Dict[str, List[str]]) -> None:
        if not self._authorized():
            self._error(
                401,
                "Request had invalid authentication credentials.",
                "UNAUTHENTICATED",
            )
            return
        rest = path[len("/v4/spreadsheets") :]
        if rest == "" and method == "POST":
            self._create_spreadsheet()
            return
        batch_match = re.match(r"^/([^/]+):batchUpdate$", rest)
        if batch_match and method == "POST":
            self._spreadsheet_batch_update(batch_match.group(1))
            return
        values_batch_match = re.match(r"^/([^/]+)/values:batchUpdate$", rest)
        if values_batch_match and method == "POST":
            self._values_batch_update(values_batch_match.group(1))
            return
        append_match = re.match(r"^/([^/]+)/values/(.+):append$", rest)
        if append_match and method == "POST":
            self._values_append(append_match.group(1), append_match.group(2))
            return
        metadata_match = re.match(r"^/([^/]+)$", rest)
        if metadata_match and method == "GET":
            self._send(200, self.state.metadata(metadata_match.group(1)))
            return
        values_match = re.match(r"^/([^/]+)/values/(.+)$", rest)
        if values_match:
            spreadsheet_id, range_spec = values_match.group(1), values_match.group(2)
            if method == "GET":
                self._values_get(spreadsheet_id, range_spec)
                return
            if method == "PUT":
                self._values_update(spreadsheet_id, range_spec, query)
                return
        self._error(404, f"Unknown Sheets endpoint: {method} {path}", "NOT_FOUND")

    def _create_spreadsheet(self) -> None:
        body = self._json_body()
        properties = body.get("properties") if isinstance(body.get("properties"), dict) else {}
        requested_sheets = body.get("sheets") if isinstance(body.get("sheets"), list) else []
        tabs: List[str] = []
        for item in requested_sheets:
            props = item.get("properties") if isinstance(item, dict) else None
            if isinstance(props, dict) and isinstance(props.get("title"), str):
                tabs.append(props["title"])
        if not tabs:
            tabs = ["Sheet1"]
        title = properties.get("title") or "JobPilot Queue"
        spreadsheet_id = f"mock-sheet-{uuid.uuid4().hex[:16]}"
        with self.state.lock:
            self.state.spreadsheets[spreadsheet_id] = {
                "id": spreadsheet_id,
                "title": title,
                "sheets": {
                    tab: {
                        "sheetId": self.state._next_sheet_id + index,
                        "title": tab,
                        "rows": [],
                    }
                    for index, tab in enumerate(tabs)
                },
            }
            self.state._next_sheet_id += len(tabs)
        self._send(200, self.state.metadata(spreadsheet_id))

    def _values_get(self, spreadsheet_id: str, range_spec: str) -> None:
        tab, r1, c1, r2, c2 = parse_a1_range(range_spec)
        values = self.state.get_values(spreadsheet_id, tab, r1, c1, r2, c2)
        payload: Dict[str, Any] = {
            "range": range_spec,
            "majorDimension": "ROWS",
        }
        if values:
            payload["values"] = values
        self._send(200, payload)

    def _values_update(
        self, spreadsheet_id: str, range_spec: str, query: Dict[str, List[str]]
    ) -> None:
        body = self._json_body()
        tab, r1, c1, _r2, _c2 = parse_a1_range(range_spec)
        values = body.get("values") or []
        if not isinstance(values, list):
            raise ValueError("values must be a list of rows")
        written = self.state.set_values(spreadsheet_id, tab, r1, c1, values)
        self._send(
            200,
            {
                "spreadsheetId": spreadsheet_id,
                "updatedRange": range_spec,
                "updatedRows": len(values),
                "updatedColumns": len(values[0]) if values else 0,
                "updatedCells": written,
            },
        )

    def _values_batch_update(self, spreadsheet_id: str) -> None:
        body = self._json_body()
        data = body.get("data") or []
        total = 0
        for item in data:
            if not isinstance(item, dict):
                continue
            range_spec = item.get("range") or ""
            tab, r1, c1, _r2, _c2 = parse_a1_range(range_spec)
            total += self.state.set_values(spreadsheet_id, tab, r1, c1, item.get("values") or [])
        self._send(200, {"spreadsheetId": spreadsheet_id, "totalUpdatedCells": total})

    def _values_append(self, spreadsheet_id: str, range_spec: str) -> None:
        body = self._json_body()
        tab, _r1, _c1, _r2, _c2 = parse_a1_range(range_spec)
        rows = body.get("values") or []
        start = self.state.last_data_row(spreadsheet_id, tab) + 1
        written = self.state.set_values(spreadsheet_id, tab, start, 0, rows)
        self._send(
            200,
            {
                "spreadsheetId": spreadsheet_id,
                "tableRange": range_spec,
                "updates": {"updatedCells": written},
            },
        )

    def _spreadsheet_batch_update(self, spreadsheet_id: str) -> None:
        body = self._json_body()
        requests = body.get("requests") or []
        replies: List[Dict[str, Any]] = []
        for request in requests:
            if not isinstance(request, dict):
                continue
            if isinstance(request.get("appendCells"), dict):
                replies.append(self._apply_append_cells(spreadsheet_id, request["appendCells"]))
            elif isinstance(request.get("updateCells"), dict):
                replies.append(self._apply_update_cells(spreadsheet_id, request["updateCells"]))
            elif isinstance(request.get("updateData"), dict):
                # Accepted as a synonym for updateCells (older mocks/tools).
                replies.append(self._apply_update_cells(spreadsheet_id, request["updateData"]))
            else:
                replies.append({})
        self._send(200, {"spreadsheetId": spreadsheet_id, "replies": replies})

    def _apply_append_cells(
        self, spreadsheet_id: str, request: Dict[str, Any]
    ) -> Dict[str, Any]:
        sheet = self.state.sheet_by_id(spreadsheet_id, int(request.get("sheetId") or 0))
        tab = sheet["title"]
        start = self.state.last_data_row(spreadsheet_id, tab) + 1
        rows = request.get("rows") or []
        values: List[List[str]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            values.append([_cell_value(cell) for cell in (row.get("values") or [])])
        written = self.state.set_values(spreadsheet_id, tab, start, 0, values)
        return {"appendCells": {"updatedCells": written}}

    def _apply_update_cells(
        self, spreadsheet_id: str, request: Dict[str, Any]
    ) -> Dict[str, Any]:
        start = request.get("start") or {}
        row_index = int(start.get("rowIndex") or 0)
        column_index = int(start.get("columnIndex") or 0)
        sheet_id = int(start.get("sheetId") or 0)
        sheet = self.state.sheet_by_id(spreadsheet_id, sheet_id)
        rows = request.get("rows") or []
        values = [
            [_cell_value(cell) for cell in (row.get("values") or [])]
            for row in rows
            if isinstance(row, dict)
        ]
        written = self.state.set_values(
            spreadsheet_id, sheet["title"], row_index, column_index, values
        )
        return {"updateCells": {"updatedCells": written}}


# --------------------------------------------------------------------------- #
# Public helper object
# --------------------------------------------------------------------------- #
class MockGoogleSheets:
    """Start/stop helper for the mock server.

    Usage in pytest::

        with MockGoogleSheets() as mock:
            monkeypatch.setenv("JOBPILOT_SHEETS_MOCK_URL", mock.url)
            ...
    """

    def __init__(self) -> None:
        self.state = MockGoogleSheetsState()
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    # -- lifecycle ---------------------------------------------------------- #
    def start(self) -> "MockGoogleSheets":
        if self._server is not None:
            return self
        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        server.daemon_threads = True
        server.state = self.state  # type: ignore[attr-defined]
        thread = threading.Thread(
            target=server.serve_forever, name="mock-google-sheets", daemon=True
        )
        self._server = server
        self._thread = thread
        thread.start()
        return self

    def stop(self) -> None:
        server, thread = self._server, self._thread
        self._server = None
        self._thread = None
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None:
            thread.join(timeout=2)

    def __enter__(self) -> "MockGoogleSheets":
        return self.start()

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.stop()

    @property
    def url(self) -> str:
        if self._server is None:
            raise RuntimeError("mock server is not running")
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    # -- test helpers ------------------------------------------------------- #
    def _client(self) -> httpx.Client:
        return httpx.Client(base_url=self.url, timeout=5.0, trust_env=False)

    def snapshot(self) -> Dict[str, Any]:
        with self._client() as client:
            response = client.get("/_state")
            response.raise_for_status()
            return response.json()

    def control(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        with self._client() as client:
            response = client.post("/_control", json=payload)
            response.raise_for_status()
            return response.json()

    def reset(self) -> None:
        with self._client() as client:
            client.post("/_reset").raise_for_status()

    def issue_auth_code(self, code: str) -> str:
        self.control({"auth_code": code})
        return code

    def seed_spreadsheet(
        self,
        rows: List[List[Any]],
        *,
        spreadsheet_id: Optional[str] = None,
        tab: str = "Sheet1",
        title: str = "JobPilot Queue",
    ) -> str:
        """Create a spreadsheet inside the mock and return its id."""
        if spreadsheet_id is None:
            spreadsheet_id = f"mock-sheet-{uuid.uuid4().hex[:16]}"
        self.control(
            {
                "seed_spreadsheet": {
                    "spreadsheet_id": spreadsheet_id,
                    "tab": tab,
                    "title": title,
                    "rows": rows,
                }
            }
        )
        return spreadsheet_id

    def rows(self, spreadsheet_id: str, tab: str = "Sheet1") -> List[List[str]]:
        return self.state.sheet_rows(spreadsheet_id, tab)

    def create_spreadsheet(self, title: str = "JobPilot Queue") -> str:
        """Create via the real create endpoint (requires an access token)."""
        token = self._any_access_token()
        with self._client() as client:
            response = client.post(
                "/v4/spreadsheets",
                json={"properties": {"title": title}},
                headers={"Authorization": f"Bearer {token}"},
            )
            response.raise_for_status()
            return response.json()["spreadsheetId"]

    def _any_access_token(self) -> str:
        with self.state.lock:
            if self.state.access_tokens:
                return next(iter(self.state.access_tokens))
        raise RuntimeError("the mock has no access token; connect OAuth first")
