"""Google Sheets queue integration (spec section 7).

This module is the only place that talks to Google.  It implements the OAuth
2.0 installed-application flow and the Google Sheets v4 REST API directly over
HTTPS with ``httpx`` (no ``google-api-python-client`` dependency).

Security invariants
-------------------
* The user's Google password is **never** asked for or stored.
* Access/refresh tokens are encrypted with the existing AES-256-GCM
  ``user_integrations`` helpers (platform ``"google_sheets"``) and are never
  written to logs, HTTP responses, or the repository.
* OAuth ``state`` is HMAC-SHA256 signed with ``settings.SECRET_KEY`` and carries
  an expiry; tampered or expired state is rejected by :func:`verify_state`.
* ``status()`` only reports booleans/metadata; it never returns token values.

Idempotency
-----------
Writes target a stable row key (``Job_ID`` when present, else ``row:<n>``);
updates modify only the requested cells and never append a duplicate row.

Mock mode
---------
When ``JOBPILOT_SHEETS_MOCK_URL`` is set (e.g. ``http://127.0.0.1:8793``) every
Google endpoint is redirected to that origin, which lets the whole queue run and
be tested offline (see ``app/tests/mock_google_sheets.py``).

Transactions
------------
Like the other service modules in this repository, these functions ``flush``
but do not ``commit``; the caller (router/worker) owns the transaction.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import random
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, urlencode

import httpx
from sqlalchemy.orm import Session

from ... import models
from ...config import settings
from ...core.encryption import (
    EncryptionError,
    decrypt_oauth_secret,
    encrypt_oauth_secret,
    is_encrypted_secret,
)
from .. import system_services
from .contracts import SHEET_COLUMNS, SheetRow, SheetsStatus

__all__ = [
    "SHEET_COLUMNS",
    "PLATFORM",
    "SheetsError",
    "SheetsNotConfigured",
    "SheetsOAuthStateError",
    "is_configured",
    "status",
    "oauth_start_url",
    "oauth_exchange_code",
    "disconnect",
    "ensure_headers",
    "read_rows",
    "update_row",
    "append_row",
    "record_error",
    "build_state",
    "verify_state",
    "create_spreadsheet",
    "set_client_credentials",
]

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #
PLATFORM = "google_sheets"

OAUTH_SCOPES = (
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
)

MOCK_URL_ENV = "JOBPILOT_SHEETS_MOCK_URL"
CLIENT_ID_ENV = "GOOGLE_OAUTH_CLIENT_ID"
CLIENT_SECRET_ENV = "GOOGLE_OAUTH_CLIENT_SECRET"

_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_TOKEN_URL = "https://oauth2.googleapis.com/token"
_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
_SHEETS_BASE = "https://sheets.googleapis.com"

_MOCK_CLIENT_ID = "mock-client-id"
_MOCK_CLIENT_SECRET = "mock-client-secret"

_STATE_TTL_SECONDS = 600
_STATE_PURPOSE = "google_sheets_oauth"

_MAX_ATTEMPTS = 3
_RETRY_DELAYS = (0.5, 1.0, 2.0)  # exponential backoff for 429 / 5xx
_HTTP_TIMEOUT_SECONDS = 20.0

_ACCESS_EXPIRY_SKEW_SECONDS = 60
_COMPLETED_SHEET_STATUSES = frozenset(
    {"submitted", "unconfirmed", "failed", "skipped", "done", "complete"}
)

# Defence in depth: never let a caller-supplied error message persist an OAuth
# token (ours never include one, but diagnostics are attacker-influenced).
_TOKEN_PATTERNS = (
    re.compile(r"ya29\.[A-Za-z0-9._\-]+"),
    re.compile(r"mock-(?:access|refresh)-[0-9a-fA-F]+"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]+"),
)


def _mask_tokens(text: str) -> str:
    masked = text
    for pattern in _TOKEN_PATTERNS:
        masked = pattern.sub("[redacted-token]", masked)
    return masked

_SHEET_ID_CACHE: Dict[str, Dict[str, int]] = {}


# --------------------------------------------------------------------------- #
# Exceptions
# --------------------------------------------------------------------------- #
class SheetsError(RuntimeError):
    """A user-readable Google Sheets failure (never contains credentials)."""


class SheetsNotConfigured(SheetsError):
    """The spreadsheet/tokens/OAuth client are missing or unusable."""


class SheetsOAuthStateError(SheetsError):
    """The OAuth ``state`` value is missing, malformed, tampered with or expired."""


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _now_epoch() -> float:
    return time.time()


def _sleep(seconds: float) -> None:
    """Indirection so tests can avoid real backoff sleeps."""
    time.sleep(seconds)


def _retry_delay(attempt: int) -> float:
    """0.5s / 1s / 2s with +/-50% jitter; ``attempt`` is 1-based."""
    base = _RETRY_DELAYS[min(max(attempt, 1), len(_RETRY_DELAYS)) - 1]
    return base * (0.5 + random.random())


def _setting(name: str, default: str = "") -> str:
    """Read an operator setting from the environment, falling back to Settings."""
    raw = os.environ.get(name)
    if raw is not None:
        return str(raw).strip()
    return str(getattr(settings, name, default) or "").strip()


def _mock_url() -> Optional[str]:
    raw = _setting(MOCK_URL_ENV)
    raw = raw.rstrip("/")
    return raw or None


def _env_client_credentials() -> Tuple[str, str]:
    return _setting(CLIENT_ID_ENV), _setting(CLIENT_SECRET_ENV)


def _spreadsheet_url(spreadsheet_id: str) -> str:
    return f"{_sheets_base()}/v4/spreadsheets/{quote(spreadsheet_id, safe='')}"


def _sheets_base() -> str:
    return _mock_url() or _SHEETS_BASE


def _token_endpoint() -> str:
    mock = _mock_url()
    return f"{mock}/token" if mock else _TOKEN_URL


def _a1(tab: str, cells: str) -> str:
    """Build a quoted A1 range, escaping a quote in the tab name."""
    safe_tab = tab.replace("'", "''")
    return f"'{safe_tab}'!{cells}"


def _values_url(spreadsheet_id: str, range_spec: str) -> str:
    encoded_range = quote(range_spec, safe="'!:$")
    return f"{_spreadsheet_url(spreadsheet_id)}/values/{encoded_range}"


def _column_letter(index: int) -> str:
    """0-based column index -> spreadsheet letters (0 -> A, 26 -> AA)."""
    if index < 0:
        raise ValueError("column index must be >= 0")
    letters = ""
    n = index + 1
    while n:
        n, remainder = divmod(n - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


def _as_float(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _int_or_default(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _http_client() -> httpx.Client:
    return httpx.Client(
        timeout=httpx.Timeout(_HTTP_TIMEOUT_SECONDS, connect=10.0),
        follow_redirects=False,
        trust_env=_mock_url() is None,
    )


def _error_detail(response: httpx.Response) -> str:
    """A short, credential-free description of a Google error payload."""
    try:
        payload = response.json()
    except ValueError:
        return ""
    if not isinstance(payload, dict):
        return ""
    message = payload.get("error_description")
    if not message:
        error = payload.get("error")
        if isinstance(error, dict):
            message = error.get("message") or error.get("status")
        elif isinstance(error, str):
            message = error
    if not message:
        return ""
    text = " ".join(str(message).split())[:300]
    return f": {text}" if text else ""


def _describe_http_error(status: int, response: Optional[httpx.Response] = None) -> str:
    if status in (401,):
        return (
            "Google authorization expired or was revoked (HTTP 401). "
            "Reconnect Google Sheets from Settings."
        )
    if status == 403:
        return (
            "Google denied access to the spreadsheet (HTTP 403). "
            "Verify the spreadsheet is shared with the connected Google account "
            "and that the Sheets scope was granted."
        )
    if status == 404:
        return (
            "The Google Spreadsheet or tab was not found (HTTP 404). "
            "Check the spreadsheet ID and tab name in the agent settings."
        )
    if status == 429:
        return "Google Sheets rate limit reached (HTTP 429). Try again in a moment."
    if status >= 500:
        return (
            f"Google Sheets is temporarily unavailable (HTTP {status}). "
            "Try again later."
        )
    detail = _error_detail(response) if response is not None else ""
    return f"Google Sheets request failed (HTTP {status}){detail}."


# --------------------------------------------------------------------------- #
# OAuth state (HMAC-signed with settings.SECRET_KEY)
# --------------------------------------------------------------------------- #
def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(text: str) -> bytes:
    padded = text + ("=" * (-len(text) % 4))
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def _state_secret() -> bytes:
    secret = (getattr(settings, "SECRET_KEY", "") or "").encode("utf-8")
    if len(secret) < 16:
        raise SheetsError("SECRET_KEY is not configured; cannot sign OAuth state.")
    return secret


def build_state(user_id: int, *, ttl_seconds: int = _STATE_TTL_SECONDS) -> str:
    """Create a signed, expiring OAuth ``state`` carrying the user id + nonce."""
    now = int(_now_epoch())
    payload = {
        "uid": int(user_id),
        "nonce": secrets.token_urlsafe(24),
        "iat": now,
        "exp": now + int(ttl_seconds),
        "purpose": _STATE_PURPOSE,
    }
    body = _b64encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signature = hmac.new(_state_secret(), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64encode(signature)}"


def verify_state(state: str, *, user_id: Optional[int] = None) -> Dict[str, Any]:
    """Verify and decode a ``state`` value; raises :class:`SheetsOAuthStateError`."""
    if not isinstance(state, str) or not state.strip():
        raise SheetsOAuthStateError("OAuth state is missing.")
    parts = state.strip().split(".")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise SheetsOAuthStateError("OAuth state is malformed.")
    body, signature = parts
    expected = _b64encode(
        hmac.new(_state_secret(), body.encode("ascii"), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(expected, signature):
        raise SheetsOAuthStateError("OAuth state signature is invalid (tampered state).")
    try:
        payload = json.loads(_b64decode(body).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise SheetsOAuthStateError("OAuth state is malformed.") from exc
    if not isinstance(payload, dict):
        raise SheetsOAuthStateError("OAuth state is malformed.")
    if payload.get("purpose") != _STATE_PURPOSE:
        raise SheetsOAuthStateError("OAuth state has an unexpected purpose.")
    expires_at = _as_float(payload.get("exp"))
    if expires_at is None or _now_epoch() > expires_at:
        raise SheetsOAuthStateError("OAuth state has expired; start the connection again.")
    if not isinstance(payload.get("nonce"), str) or not payload["nonce"]:
        raise SheetsOAuthStateError("OAuth state is malformed.")
    try:
        state_user_id = int(payload.get("uid"))
    except (TypeError, ValueError) as exc:
        raise SheetsOAuthStateError("OAuth state is malformed.") from exc
    if user_id is not None and state_user_id != int(user_id):
        raise SheetsOAuthStateError("OAuth state does not belong to this user.")
    payload["uid"] = state_user_id
    return payload


# --------------------------------------------------------------------------- #
# Settings row / tokens
# --------------------------------------------------------------------------- #
def _get_settings_row(
    db: Session, user_id: int, *, create: bool = False
) -> Optional[models.AgentSettings]:
    row = (
        db.query(models.AgentSettings)
        .filter(models.AgentSettings.user_id == user_id)
        .first()
    )
    if row is None and create:
        row = models.AgentSettings(user_id=user_id)
        db.add(row)
        db.flush()
    return row


def _spreadsheet_id(db: Session, user_id: int) -> str:
    row = _get_settings_row(db, user_id)
    spreadsheet_id = (row.sheets_spreadsheet_id or "").strip() if row is not None else ""
    if not spreadsheet_id:
        raise SheetsNotConfigured(
            "No Google Spreadsheet is linked. Set the spreadsheet ID in the agent settings first."
        )
    return spreadsheet_id


def _tab_name(db: Session, user_id: int) -> str:
    row = _get_settings_row(db, user_id)
    tab = (row.sheets_tab or "").strip() if row is not None else ""
    return tab or "Sheet1"


@dataclass
class _Tokens:
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None
    expires_at: Optional[date] = None
    credentials: Dict[str, Any] = field(default_factory=dict)
    access_expires_at: Optional[float] = None
    refresh_expires_at: Optional[float] = None


def _decrypt_secret_field(row: Any, user_id: int, field_name: str) -> Optional[str]:
    value = getattr(row, field_name, None)
    if not value:
        return None
    if is_encrypted_secret(value):
        return decrypt_oauth_secret(value, user_id=user_id, platform=PLATFORM, field=field_name)
    # Legacy/dev plaintext value (deployed environments forbid this).
    return str(value)


def _decrypt_credentials(row: Any, user_id: int) -> Dict[str, Any]:
    raw = _decrypt_secret_field(row, user_id, "credentials_json")
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _load_tokens(db: Session, user_id: int) -> Optional[_Tokens]:
    """Load and decrypt the stored tokens; returns None when absent/unreadable."""
    row = system_services.integration_get_by_user_and_platform(db, user_id, PLATFORM)
    if row is None or not row.is_active:
        return None
    try:
        access = _decrypt_secret_field(row, user_id, "access_token")
        refresh = _decrypt_secret_field(row, user_id, "refresh_token")
        credentials = _decrypt_credentials(row, user_id)
    except EncryptionError:
        return None
    return _Tokens(
        access_token=access,
        refresh_token=refresh,
        expires_at=row.expires_at,
        credentials=credentials,
        access_expires_at=_as_float(credentials.get("access_expires_at_epoch")),
        refresh_expires_at=_as_float(credentials.get("refresh_expires_at_epoch")),
    )


def _encrypt_credentials(user_id: int, credentials: Dict[str, Any]) -> str:
    return encrypt_oauth_secret(
        json.dumps(credentials, separators=(",", ":"), sort_keys=True),
        user_id=user_id,
        platform=PLATFORM,
        field="credentials_json",
    ) or ""


def _save_tokens(
    db: Session,
    user_id: int,
    *,
    access_token: Optional[str],
    refresh_token: Optional[str],
    expires_at: Optional[date],
    credentials: Dict[str, Any],
) -> None:
    kw: Dict[str, Any] = {
        "is_active": True,
        "credentials_json": json.dumps(credentials, separators=(",", ":"), sort_keys=True),
    }
    if access_token is not None:
        kw["access_token"] = access_token
    if refresh_token is not None:
        kw["refresh_token"] = refresh_token
    if expires_at is not None:
        kw["expires_at"] = expires_at
    system_services.integration_upsert(db, user_id, PLATFORM, **kw)
    db.flush()


def _client_credentials(
    db: Session, user_id: int, *, required: bool = True
) -> Tuple[str, str, str]:
    """Return ``(source, client_id, client_secret)``; source is env/per_user/mock/none."""
    env_id, env_secret = _env_client_credentials()
    if env_id and env_secret:
        return "env", env_id, env_secret
    tokens = _load_tokens(db, user_id)
    if tokens is not None:
        client_id = str(tokens.credentials.get("client_id") or "").strip()
        client_secret = str(tokens.credentials.get("client_secret") or "").strip()
        if client_id and client_secret:
            return "per_user", client_id, client_secret
    if _mock_url():
        return "mock", _MOCK_CLIENT_ID, _MOCK_CLIENT_SECRET
    if required:
        raise SheetsNotConfigured(
            "Google OAuth client credentials are not configured. Set "
            "GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET on the server "
            "(or store per-user client credentials), then reconnect Google Sheets."
        )
    return "none", "", ""


def _access_expired(tokens: _Tokens) -> bool:
    if tokens.access_expires_at is not None:
        return _now_epoch() >= tokens.access_expires_at - _ACCESS_EXPIRY_SKEW_SECONDS
    if tokens.expires_at is not None:
        return tokens.expires_at < _now().date()
    return False


def _refresh_expired(tokens: _Tokens) -> bool:
    if tokens.refresh_expires_at is None:
        return False
    return _now_epoch() >= tokens.refresh_expires_at


def _token_usable(tokens: Optional[_Tokens]) -> bool:
    if tokens is None:
        return False
    if tokens.access_token and not _access_expired(tokens):
        return True
    if tokens.refresh_token and not _refresh_expired(tokens):
        return True
    return False


# --------------------------------------------------------------------------- #
# Token endpoint (code exchange / refresh) with retry/backoff
# --------------------------------------------------------------------------- #
def _post_token(form: Dict[str, str], *, on_client_error: str) -> Dict[str, Any]:
    attempt = 0
    while True:
        try:
            with httpx.Client(
                timeout=httpx.Timeout(_HTTP_TIMEOUT_SECONDS, connect=10.0),
                follow_redirects=False,
                trust_env=_mock_url() is None,
            ) as client:
                response = client.post(_token_endpoint(), data=form)
        except httpx.HTTPError as exc:
            raise SheetsError(
                "Could not reach Google's authorization service. Check the network connection."
            ) from exc
        status = response.status_code
        if status == 200:
            try:
                payload = response.json()
            except ValueError as exc:
                raise SheetsError(
                    "Google's authorization service returned an unreadable response."
                ) from exc
            if not isinstance(payload, dict):
                raise SheetsError("Google's authorization service returned an unexpected response.")
            return payload
        if status == 429 or 500 <= status < 600:
            attempt += 1
            if attempt >= _MAX_ATTEMPTS:
                raise SheetsError(_describe_http_error(status, response))
            _sleep(_retry_delay(attempt))
            continue
        detail = _error_detail(response)
        if on_client_error == "authorization":
            raise SheetsError(
                f"Google rejected the authorization code (HTTP {status}){detail}. "
                "Start the connection again."
            )
        raise SheetsNotConfigured(
            f"Google authorization expired or was revoked (HTTP {status}){detail}. "
            "Reconnect Google Sheets from Settings."
        )


def _refresh_access_token(db: Session, user_id: int, tokens: _Tokens) -> str:
    refresh_token = tokens.refresh_token
    if not refresh_token:
        raise SheetsNotConfigured(
            "Google Sheets authorization has expired and no refresh token is stored. "
            "Reconnect Google Sheets from Settings."
        )
    if _refresh_expired(tokens):
        raise SheetsNotConfigured(
            "The stored Google refresh token has expired. Reconnect Google Sheets from Settings."
        )
    _, client_id, client_secret = _client_credentials(db, user_id)
    payload = _post_token(
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        on_client_error="reconnect",
    )
    access_token = str(payload.get("access_token") or "").strip()
    if not access_token:
        raise SheetsNotConfigured(
            "Google did not return a refreshed access token. Reconnect Google Sheets from Settings."
        )
    expires_in = _int_or_default(payload.get("expires_in"), 3600)
    credentials = dict(tokens.credentials)
    credentials["access_expires_at_epoch"] = _now_epoch() + expires_in
    credentials["token_updated_at"] = _now().isoformat()
    renewed_refresh = str(payload.get("refresh_token") or "").strip() or None
    refreshed_in = _int_or_default(payload.get("refresh_token_expires_in"), 0)
    if refreshed_in:
        credentials["refresh_expires_at_epoch"] = _now_epoch() + refreshed_in
        if renewed_refresh:
            credentials["refresh_token_obtained_at_epoch"] = _now_epoch()
    _save_tokens(
        db,
        user_id,
        access_token=access_token,
        refresh_token=renewed_refresh,
        expires_at=(_now() + timedelta(seconds=expires_in)).date(),
        credentials=credentials,
    )
    return access_token


def _invalidate_access_token(db: Session, user_id: int) -> None:
    """Drop the cached access token so the next call refreshes it."""
    row = system_services.integration_get_by_user_and_platform(db, user_id, PLATFORM)
    if row is None:
        return
    tokens = _load_tokens(db, user_id)
    credentials = dict(tokens.credentials) if tokens is not None else {}
    credentials.pop("access_expires_at_epoch", None)
    row.access_token = None
    row.credentials_json = _encrypt_credentials(user_id, credentials)
    db.flush()


def _access_token(db: Session, user_id: int) -> str:
    tokens = _load_tokens(db, user_id)
    if tokens is None:
        raise SheetsNotConfigured(
            "Google Sheets is not connected. Connect Google Sheets from Settings first."
        )
    if tokens.access_token and not _access_expired(tokens):
        return tokens.access_token
    if tokens.refresh_token:
        return _refresh_access_token(db, user_id, tokens)
    raise SheetsNotConfigured(
        "Google Sheets is not connected (no usable token). Reconnect Google Sheets from Settings."
    )


# --------------------------------------------------------------------------- #
# Authenticated Sheets REST helper: retries on 429/5xx, refresh once on 401
# --------------------------------------------------------------------------- #
def _request(
    db: Session,
    user_id: int,
    method: str,
    url: str,
    *,
    params: Optional[Dict[str, Any]] = None,
    json_body: Optional[Dict[str, Any]] = None,
    expect: Tuple[int, ...] = (200,),
    auth: bool = True,
) -> httpx.Response:
    attempt = 0
    refreshed = False
    while True:
        headers: Dict[str, str] = {}
        if auth:
            headers["Authorization"] = f"Bearer {_access_token(db, user_id)}"
        try:
            with _http_client() as client:
                response = client.request(
                    method, url, params=params, json=json_body, headers=headers
                )
        except httpx.HTTPError as exc:
            raise SheetsError(
                "Could not reach Google Sheets. Check the network connection."
            ) from exc
        status = response.status_code
        if status == 401 and auth and not refreshed:
            # Access token was revoked/expired server-side: refresh once and retry.
            refreshed = True
            attempt = 0
            _invalidate_access_token(db, user_id)
            continue
        if status == 429 or 500 <= status < 600:
            attempt += 1
            if attempt >= _MAX_ATTEMPTS:
                raise SheetsError(_describe_http_error(status, response))
            _sleep(_retry_delay(attempt))
            continue
        if status not in expect:
            raise SheetsError(_describe_http_error(status, response))
        return response


def _json_response(response: httpx.Response) -> Dict[str, Any]:
    try:
        payload = response.json()
    except ValueError as exc:
        raise SheetsError("Google Sheets returned an unreadable response.") from exc
    if not isinstance(payload, dict):
        raise SheetsError("Google Sheets returned an unexpected response.")
    return payload


def _read_values(db: Session, user_id: int, range_spec: str) -> List[List[str]]:
    response = _request(
        db,
        user_id,
        "GET",
        _values_url(_spreadsheet_id(db, user_id), range_spec),
        params={"majorDimension": "ROWS"},
    )
    payload = _json_response(response)
    values = payload.get("values") or []
    if not isinstance(values, list):
        return []
    rows: List[List[str]] = []
    for row in values:
        if isinstance(row, list):
            rows.append(["" if cell is None else str(cell) for cell in row])
        else:
            rows.append([])
    return rows


def _write_values(
    db: Session, user_id: int, range_spec: str, values: List[List[str]]
) -> None:
    response = _request(
        db,
        user_id,
        "PUT",
        _values_url(_spreadsheet_id(db, user_id), range_spec),
        params={"valueInputOption": "USER_ENTERED"},
        json_body={"range": range_spec, "majorDimension": "ROWS", "values": values},
    )
    _json_response(response)


def _spreadsheet_batch_update(
    db: Session, user_id: int, requests: List[Dict[str, Any]]
) -> Dict[str, Any]:
    response = _request(
        db,
        user_id,
        "POST",
        f"{_spreadsheet_url(_spreadsheet_id(db, user_id))}:batchUpdate",
        json_body={"requests": requests},
    )
    return _json_response(response)


def _sheet_identity(db: Session, user_id: int, spreadsheet_id: str, tab: str) -> int:
    """Resolve the numeric sheetId for a tab (cached; Sheets never changes it)."""
    cached = _SHEET_ID_CACHE.setdefault(spreadsheet_id, {})
    if tab in cached:
        return cached[tab]
    response = _request(
        db,
        user_id,
        "GET",
        _spreadsheet_url(spreadsheet_id),
        params={"fields": "sheets.properties"},
    )
    payload = _json_response(response)
    sheets = payload.get("sheets") or []
    fallback: Optional[int] = None
    for item in sheets:
        properties = item.get("properties") if isinstance(item, dict) else None
        if not isinstance(properties, dict):
            continue
        try:
            sheet_id = int(properties.get("sheetId"))
        except (TypeError, ValueError):
            continue
        if fallback is None:
            fallback = sheet_id
        if str(properties.get("title") or "") == tab:
            cached[tab] = sheet_id
            return sheet_id
    if fallback is None:
        raise SheetsError(
            "The Google Spreadsheet has no accessible sheet/tab. Check the spreadsheet and its permissions."
        )
    cached[tab] = fallback
    return fallback


def _user_entered(value: Any) -> Dict[str, Any]:
    return {"userEnteredValue": {"stringValue": "" if value is None else str(value)}}


# --------------------------------------------------------------------------- #
# Public API: configuration / status
# --------------------------------------------------------------------------- #
def is_configured(db: Session, user_id: int) -> bool:
    """True when a spreadsheet id is set and usable OAuth tokens exist."""
    row = _get_settings_row(db, user_id)
    spreadsheet_id = (row.sheets_spreadsheet_id or "").strip() if row is not None else ""
    if not spreadsheet_id:
        return False
    tokens = _load_tokens(db, user_id)
    return bool(tokens is not None and (tokens.access_token or tokens.refresh_token))


class _SheetsStatus(SheetsStatus):
    """``SheetsStatus`` plus the (non-secret) source of the OAuth client creds.

    ``credentials_source`` is one of ``env`` / ``per_user`` / ``mock`` / ``none``;
    it says where the client id/secret come from without revealing them.
    """

    credentials_source: str = "none"

    def __init__(self, *, credentials_source: str = "none", **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.credentials_source = credentials_source

    def to_dict(self) -> Dict[str, Any]:
        data = super().to_dict()
        data["credentials_source"] = self.credentials_source
        return data


def _mock_reachable(mock_url: str) -> bool:
    try:
        with httpx.Client(timeout=1.5, trust_env=False) as client:
            response = client.get(f"{mock_url}/_health")
        return response.status_code == 200
    except Exception:  # noqa: BLE001 - connectivity probe must never raise
        return False


def status(db: Session, user_id: int) -> SheetsStatus:
    """Cheap, redacted connection status for the dashboard."""
    row = _get_settings_row(db, user_id)
    spreadsheet_id = (row.sheets_spreadsheet_id or "").strip() if row is not None else ""
    tab = ((row.sheets_tab or "").strip() if row is not None else "") or "Sheet1"

    tokens = _load_tokens(db, user_id)
    configured = bool(spreadsheet_id and tokens and (tokens.access_token or tokens.refresh_token))

    try:
        source, _, _ = _client_credentials(db, user_id, required=False)
    except SheetsError:
        source = "none"

    mock = _mock_url()
    if mock:
        mode = "mock"
    elif source in ("env", "per_user"):
        mode = "google"
    else:
        mode = "unconfigured"

    connected = _token_usable(tokens)
    if not connected and mock:
        connected = _mock_reachable(mock)

    return _SheetsStatus(
        configured=configured,
        connected=connected,
        spreadsheet_id=spreadsheet_id or None,
        tab=tab,
        last_sync_at=row.sheets_last_sync_at if row is not None else None,
        last_error=(row.sheets_last_error if row is not None else None) or None,
        mode=mode,
        credentials_source=source,
    )


# --------------------------------------------------------------------------- #
# Public API: OAuth connect / disconnect
# --------------------------------------------------------------------------- #
def oauth_start_url(db: Session, user_id: int, redirect_uri: str) -> str:
    """Build the Google consent URL (state carries the user id, signed)."""
    redirect = (redirect_uri or "").strip()
    if not redirect:
        raise SheetsError("A redirect URI is required to start Google authorization.")
    _, client_id, _ = _client_credentials(db, user_id)
    mock = _mock_url()
    base = f"{mock}/oauth/authorize" if mock else _AUTHORIZE_URL
    params = {
        "client_id": client_id,
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": " ".join(OAUTH_SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": build_state(user_id),
    }
    return f"{base}?{urlencode(params)}"


def oauth_exchange_code(
    db: Session, user_id: int, code: str, redirect_uri: str
) -> None:
    """Exchange the authorization code for tokens and store them encrypted."""
    authorization_code = (code or "").strip()
    redirect = (redirect_uri or "").strip()
    if not authorization_code:
        raise SheetsError("The Google authorization code is missing.")
    if not redirect:
        raise SheetsError("The redirect URI is required to exchange the authorization code.")
    _, client_id, client_secret = _client_credentials(db, user_id)
    payload = _post_token(
        {
            "code": authorization_code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect,
            "grant_type": "authorization_code",
        },
        on_client_error="authorization",
    )
    access_token = str(payload.get("access_token") or "").strip()
    if not access_token:
        raise SheetsError(
            "Google did not return an access token. Start the connection again."
        )
    refresh_token = str(payload.get("refresh_token") or "").strip() or None
    expires_in = _int_or_default(payload.get("expires_in"), 3600)
    existing = _load_tokens(db, user_id)
    credentials = dict(existing.credentials) if existing is not None else {}
    credentials["access_expires_at_epoch"] = _now_epoch() + expires_in
    credentials["token_updated_at"] = _now().isoformat()
    credentials["token_type"] = str(payload.get("token_type") or "Bearer")[:64]
    scope = payload.get("scope")
    if scope:
        credentials["scope"] = str(scope)[:1000]
    refresh_expires_in = _int_or_default(payload.get("refresh_token_expires_in"), 0)
    if refresh_expires_in:
        credentials["refresh_expires_at_epoch"] = _now_epoch() + refresh_expires_in
    if refresh_token:
        credentials["refresh_token_obtained_at_epoch"] = _now_epoch()
    _save_tokens(
        db,
        user_id,
        access_token=access_token,
        refresh_token=refresh_token,
        expires_at=(_now() + timedelta(seconds=expires_in)).date(),
        credentials=credentials,
    )


def _revoke_remote_token(token: Optional[str]) -> None:
    """Best-effort token revocation; never raises (disconnect must always work)."""
    if not token:
        return
    mock = _mock_url()
    url = f"{mock}/revoke" if mock else _REVOKE_URL
    try:
        with httpx.Client(timeout=10.0, trust_env=mock is None) as client:
            client.post(url, data={"token": token})
    except Exception:  # noqa: BLE001 - revocation is best effort
        return


def disconnect(db: Session, user_id: int) -> None:
    """Revoke the Google grant, clear stored tokens and leave an audit trail."""
    tokens = _load_tokens(db, user_id)
    preserved: Dict[str, str] = {}
    if tokens is not None:
        for key in ("client_id", "client_secret"):
            value = str(tokens.credentials.get(key) or "").strip()
            if value:
                preserved[key] = value
        _revoke_remote_token(tokens.refresh_token or tokens.access_token)

    row = system_services.integration_get_by_user_and_platform(db, user_id, PLATFORM)
    if row is not None:
        row.access_token = None
        row.refresh_token = None
        row.expires_at = None
        row.is_active = False
        row.credentials_json = (
            _encrypt_credentials(user_id, preserved) if preserved else None
        )
        db.flush()
        system_services.audit_create(
            db,
            user_id,
            "disconnect_integration",
            "user_integration",
            row.id,
            new_json=json.dumps({"status": "disconnected", "platform": PLATFORM}),
        )
        db.flush()


def set_client_credentials(
    db: Session, user_id: int, client_id: str, client_secret: str
) -> None:
    """Store operator-supplied per-user OAuth client credentials (encrypted).

    Environment credentials (``GOOGLE_OAUTH_CLIENT_ID`` /
    ``GOOGLE_OAUTH_CLIENT_SECRET``) take precedence when both are set.
    """
    client_id = (client_id or "").strip()
    client_secret = (client_secret or "").strip()
    if not client_id or not client_secret:
        raise SheetsError("Both the Google OAuth client id and client secret are required.")
    tokens = _load_tokens(db, user_id)
    credentials = dict(tokens.credentials) if tokens is not None else {}
    credentials["client_id"] = client_id
    credentials["client_secret"] = client_secret
    system_services.integration_upsert(
        db,
        user_id,
        PLATFORM,
        credentials_json=json.dumps(credentials, separators=(",", ":"), sort_keys=True),
    )
    db.flush()


# --------------------------------------------------------------------------- #
# Public API: spreadsheet setup
# --------------------------------------------------------------------------- #
def create_spreadsheet(
    db: Session, user_id: int, title: str = "JobPilot Queue"
) -> str:
    """Create a spreadsheet for this user (verifies live Sheets access) and link it."""
    try:
        clean_title = (title or "JobPilot Queue").strip()[:200] or "JobPilot Queue"
        response = _request(
            db,
            user_id,
            "POST",
            f"{_sheets_base()}/v4/spreadsheets",
            json_body={"properties": {"title": clean_title}},
        )
        payload = _json_response(response)
        spreadsheet_id = str(payload.get("spreadsheetId") or "").strip()
        if not spreadsheet_id:
            raise SheetsError("Google did not return a spreadsheet id.")
        row = _get_settings_row(db, user_id, create=True)
        if row is not None:
            row.sheets_spreadsheet_id = spreadsheet_id
            if not (row.sheets_tab or "").strip():
                row.sheets_tab = "Sheet1"
            db.flush()
        return spreadsheet_id
    except SheetsError as exc:
        record_error(db, user_id, str(exc))
        raise


# --------------------------------------------------------------------------- #
# Public API: headers + rows
# --------------------------------------------------------------------------- #
def _ensure_headers_impl(db: Session, user_id: int) -> bool:
    spreadsheet_id = _spreadsheet_id(db, user_id)
    tab = _tab_name(db, user_id)
    rows = _read_values(db, user_id, _a1(tab, "A1:ZZ1"))
    existing = [str(cell).strip() for cell in rows[0]] if rows else []
    last_index = -1
    for index, name in enumerate(existing):
        if name:
            last_index = index
    if last_index < 0:
        _write_values(db, user_id, _a1(tab, "A1"), [list(SHEET_COLUMNS)])
        return True
    present = {name.strip().lower() for name in existing if name.strip()}
    missing = [column for column in SHEET_COLUMNS if column.lower() not in present]
    if not missing:
        return False
    start = last_index + 1
    end = start + len(missing) - 1
    range_spec = _a1(tab, f"{_column_letter(start)}1:{_column_letter(end)}1")
    _write_values(db, user_id, range_spec, [missing])
    return True


def ensure_headers(db: Session, user_id: int) -> bool:
    """Create the header row when the sheet is empty/missing columns."""
    try:
        return _ensure_headers_impl(db, user_id)
    except SheetsError as exc:
        record_error(db, user_id, str(exc))
        raise


def _read_rows_impl(
    db: Session, user_id: int, *, only_pending: bool, limit: int
) -> List[SheetRow]:
    try:
        maximum = int(limit)
    except (TypeError, ValueError):
        maximum = 100
    if maximum <= 0:
        return []

    _spreadsheet_id(db, user_id)  # validate configuration before touching the API
    tab = _tab_name(db, user_id)
    rows = _read_values(db, user_id, _a1(tab, "A1:R1000"))
    if not rows:
        return []
    header = [str(cell).strip() for cell in rows[0]]
    header_map: Dict[str, str] = {}
    for name in header:
        if name:
            header_map.setdefault(name.lower(), name)
    if not header_map:
        return []
    status_column = header_map.get("application_status")
    job_id_column = header_map.get("job_id")

    out: List[SheetRow] = []
    for offset in range(1, len(rows)):
        cells = rows[offset]
        if not any(str(cell).strip() for cell in cells):
            continue
        values: Dict[str, str] = {}
        for column_index, name in enumerate(header):
            if not name:
                continue
            value = cells[column_index].strip() if column_index < len(cells) else ""
            values[name] = value
        if only_pending and status_column:
            status = values.get(status_column, "").strip().lower()
            if status in _COMPLETED_SHEET_STATUSES:
                continue
        job_id = values.get(job_id_column, "").strip() if job_id_column else ""
        row_number = offset + 1
        row_key = job_id or f"row:{row_number}"
        out.append(SheetRow(row_key=row_key, values=values, row_number=row_number))
        if len(out) >= maximum:
            break
    return out


def read_rows(
    db: Session, user_id: int, *, only_pending: bool = True, limit: int = 100
) -> List[SheetRow]:
    """Read queue rows. ``only_pending`` skips rows already submitted/failed."""
    try:
        return _read_rows_impl(db, user_id, only_pending=only_pending, limit=limit)
    except SheetsError as exc:
        record_error(db, user_id, str(exc))
        raise


def _table(db: Session, user_id: int, tab: str) -> List[List[str]]:
    return _read_values(db, user_id, _a1(tab, "A1:ZZ1000"))


def _header_index(rows: List[List[str]]) -> Dict[str, Tuple[int, str]]:
    """lower-case header name -> (0-based column index, original name)."""
    mapping: Dict[str, Tuple[int, str]] = {}
    if not rows:
        return mapping
    for index, raw_name in enumerate(rows[0]):
        name = str(raw_name).strip()
        if name:
            mapping.setdefault(name.lower(), (index, name))
    return mapping


def _resolve_row_index(
    rows: List[List[str]], header_index: Dict[str, Tuple[int, str]], row_key: str
) -> Optional[int]:
    job_id = header_index.get("job_id")
    if job_id is not None:
        column = job_id[0]
        for index in range(1, len(rows)):
            cells = rows[index]
            cell = cells[column].strip() if column < len(cells) else ""
            if cell and cell == row_key:
                return index
    match = re.fullmatch(r"row:(\d+)", row_key, re.IGNORECASE)
    if match:
        index = int(match.group(1)) - 1
        if 1 <= index < len(rows):
            return index
    return None


def _update_row_impl(
    db: Session, user_id: int, row_key: str, values: Dict[str, str]
) -> bool:
    key = (row_key or "").strip()
    if not key or not values:
        return False
    spreadsheet_id = _spreadsheet_id(db, user_id)
    tab = _tab_name(db, user_id)
    rows = _table(db, user_id, tab)
    if not rows:
        return False
    header_index = _header_index(rows)
    if not header_index:
        return False
    target_index = _resolve_row_index(rows, header_index, key)
    if target_index is None:
        return False

    cells: List[Tuple[int, str]] = []
    for column, value in values.items():
        if value is None:
            continue
        found = header_index.get(str(column).strip().lower())
        if found is None:
            continue
        cells.append((found[0], str(value)))
    if not cells:
        return False

    sheet_id = _sheet_identity(db, user_id, spreadsheet_id, tab)
    requests = [
        {
            "updateCells": {
                "start": {
                    "sheetId": sheet_id,
                    "rowIndex": target_index,
                    "columnIndex": column_index,
                },
                "rows": [{"values": [_user_entered(value)]}],
                "fields": "userEnteredValue",
            }
        }
        for column_index, value in cells
    ]
    _spreadsheet_batch_update(db, user_id, requests)
    return True


def update_row(db: Session, user_id: int, row_key: str, values: Dict[str, str]) -> bool:
    """Update named columns on the row identified by row_key; never append."""
    try:
        return _update_row_impl(db, user_id, row_key, values)
    except SheetsError as exc:
        record_error(db, user_id, str(exc))
        raise


def _append_row_impl(db: Session, user_id: int, values: Dict[str, str]) -> Optional[str]:
    spreadsheet_id = _spreadsheet_id(db, user_id)
    tab = _tab_name(db, user_id)
    rows = _read_values(db, user_id, _a1(tab, "A1:ZZ1"))
    header = [str(cell).strip() for cell in rows[0]] if rows else []
    if not any(header):
        if _ensure_headers_impl(db, user_id):
            rows = _read_values(db, user_id, _a1(tab, "A1:ZZ1"))
            header = [str(cell).strip() for cell in rows[0]] if rows else []
    header = [name for name in header if name]
    if not header:
        raise SheetsError(
            "The Google Sheet has no header row; run setup (ensure_headers) before appending rows."
        )
    lowered: Dict[str, str] = {}
    for column, value in (values or {}).items():
        if value is not None:
            lowered.setdefault(str(column).strip().lower(), str(value))
    row_values = [lowered.get(name.lower(), "") for name in header]
    sheet_id = _sheet_identity(db, user_id, spreadsheet_id, tab)
    _spreadsheet_batch_update(
        db,
        user_id,
        [
            {
                "appendCells": {
                    "sheetId": sheet_id,
                    "fields": "userEnteredValue",
                    "rows": [{"values": [_user_entered(value) for value in row_values]}],
                }
            }
        ],
    )
    job_id = lowered.get("job_id", "").strip()
    return job_id or None


def append_row(
    db: Session, user_id: int, values: Dict[str, str]
) -> Optional[str]:
    """Append values in header order (used only when explicitly requested)."""
    try:
        return _append_row_impl(db, user_id, values)
    except SheetsError as exc:
        record_error(db, user_id, str(exc))
        raise


# --------------------------------------------------------------------------- #
# Public API: error trail
# --------------------------------------------------------------------------- #
def record_error(db: Session, user_id: int, message: str) -> None:
    """Store a bounded error for the dashboard.  Never raises."""
    try:
        text = _mask_tokens(str(message or ""))[:1000]
        row = _get_settings_row(db, user_id, create=True)
        if row is not None:
            row.sheets_last_error = text
            db.flush()
    except Exception:  # noqa: BLE001 - diagnostics must never break the caller
        try:
            db.rollback()
        except Exception:  # noqa: BLE001
            pass
