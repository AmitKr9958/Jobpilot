"""Offline tests for the JobPilot 4.0 Google Sheets queue integration.

Everything runs against the in-process mock in ``mock_google_sheets.py``: no
network access, no Google project, no credentials.  The tests cover the OAuth
state/token path, encrypted token storage, header management, row mapping,
idempotent updates, retry/backoff and refresh-token recovery.
"""

from __future__ import annotations

import json
import uuid
from urllib.parse import parse_qs, urlparse

import pytest

from backend.app import models
from backend.app.services import system_services
from backend.app.services.agent import sheets
from backend.app.services.agent.contracts import SHEET_COLUMNS, SheetsStatus
from backend.app.tests.mock_google_sheets import MockGoogleSheets

REDIRECT_URI = "http://127.0.0.1:8000/api/v1/agent/sheets/oauth/callback"
PLATFORM = "google_sheets"


# --------------------------------------------------------------------------- #
# Fixtures / helpers
# --------------------------------------------------------------------------- #
@pytest.fixture
def mock_sheets(monkeypatch):
    """Start the local Google mock and point the integration at it."""
    with MockGoogleSheets() as mock:
        monkeypatch.setenv(sheets.MOCK_URL_ENV, mock.url)
        monkeypatch.delenv(sheets.CLIENT_ID_ENV, raising=False)
        monkeypatch.delenv(sheets.CLIENT_SECRET_ENV, raising=False)
        # Keep retry tests fast and deterministic; individual tests capture sleeps.
        monkeypatch.setattr(sheets, "_sleep", lambda seconds: None)
        sheets._SHEET_ID_CACHE.clear()
        yield mock
        sheets._SHEET_ID_CACHE.clear()


@pytest.fixture
def db(test_db):
    session = test_db()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def _create_user(db, email: str | None = None) -> models.User:
    user = models.User(
        email=email or f"agent-{uuid.uuid4().hex[:10]}@example.com",
        password_hash="test-only-password-hash",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _settings_row(db, user: models.User) -> models.AgentSettings:
    row = (
        db.query(models.AgentSettings)
        .filter(models.AgentSettings.user_id == user.id)
        .first()
    )
    if row is None:
        row = models.AgentSettings(user_id=user.id)
        db.add(row)
        db.commit()
    return row


def _link_sheet(
    db, mock: MockGoogleSheets, user: models.User, rows, *, tab: str = "Sheet1"
) -> str:
    spreadsheet_id = mock.seed_spreadsheet(rows, tab=tab)
    row = _settings_row(db, user)
    row.sheets_enabled = True
    row.sheets_spreadsheet_id = spreadsheet_id
    row.sheets_tab = tab
    db.commit()
    return spreadsheet_id


def _connect(db, mock: MockGoogleSheets, user: models.User) -> None:
    code = f"test-code-{uuid.uuid4().hex}"
    mock.issue_auth_code(code)
    sheets.oauth_exchange_code(db, user.id, code, REDIRECT_URI)
    db.commit()


def _sheet_row(**values: str) -> list[str]:
    return [str(values.get(column, "")) for column in SHEET_COLUMNS]


@pytest.fixture
def user_sheet(db, mock_sheets):
    """A user with a linked, connected spreadsheet that already has headers."""
    user = _create_user(db)
    spreadsheet_id = _link_sheet(db, mock_sheets, user, [list(SHEET_COLUMNS)])
    _connect(db, mock_sheets, user)
    return user, spreadsheet_id


# --------------------------------------------------------------------------- #
# OAuth state
# --------------------------------------------------------------------------- #
def test_oauth_state_roundtrip_rejects_tampering_and_expiry():
    state = sheets.build_state(42)
    payload = sheets.verify_state(state)
    assert payload["uid"] == 42
    assert payload["nonce"]
    assert payload["purpose"] == "google_sheets_oauth"
    assert sheets.verify_state(state, user_id=42)["uid"] == 42

    with pytest.raises(sheets.SheetsOAuthStateError):
        sheets.verify_state(state, user_id=7)

    tampered = state[:-2] + ("AA" if not state.endswith("AA") else "BB")
    with pytest.raises(sheets.SheetsOAuthStateError):
        sheets.verify_state(tampered)

    with pytest.raises(sheets.SheetsOAuthStateError):
        sheets.verify_state("")
    with pytest.raises(sheets.SheetsOAuthStateError):
        sheets.verify_state("not-a-signed-state")

    expired = sheets.build_state(42, ttl_seconds=-5)
    with pytest.raises(sheets.SheetsOAuthStateError):
        sheets.verify_state(expired)


def test_oauth_start_url_has_scopes_offline_consent_and_signed_state(db, mock_sheets):
    user = _create_user(db)
    url = sheets.oauth_start_url(db, user.id, REDIRECT_URI)
    parsed = urlparse(url)
    params = {key: values[0] for key, values in parse_qs(parsed.query).items()}

    assert f"{parsed.scheme}://{parsed.netloc}" == mock_sheets.url
    assert parsed.path == "/oauth/authorize"
    assert params["client_id"] == sheets._MOCK_CLIENT_ID
    assert params["redirect_uri"] == REDIRECT_URI
    assert params["response_type"] == "code"
    assert params["access_type"] == "offline"
    assert params["prompt"] == "consent"
    assert params["include_granted_scopes"] == "true"
    scopes = params["scope"].split()
    assert "https://www.googleapis.com/auth/spreadsheets" in scopes
    assert "https://www.googleapis.com/auth/drive.file" in scopes
    assert sheets.verify_state(params["state"], user_id=user.id)["uid"] == user.id


# --------------------------------------------------------------------------- #
# OAuth exchange / encrypted token storage / status
# --------------------------------------------------------------------------- #
def test_oauth_exchange_stores_encrypted_tokens(db, mock_sheets):
    user = _create_user(db)
    _link_sheet(db, mock_sheets, user, [list(SHEET_COLUMNS)])
    _connect(db, mock_sheets, user)

    row = system_services.integration_get_by_user_and_platform(db, user.id, PLATFORM)
    assert row is not None
    assert row.is_active is True
    assert (row.access_token or "").startswith("enc:v1:")
    assert (row.refresh_token or "").startswith("enc:v1:")
    assert (row.credentials_json or "").startswith("enc:v1:")

    decrypted = system_services.integration_get_decrypted(db, user.id, PLATFORM)
    assert decrypted is not None
    access = decrypted["access_token"]
    refresh = decrypted["refresh_token"]
    assert access and access.startswith("mock-access-")
    assert refresh and refresh.startswith("mock-refresh-")

    # The stored column must not contain the plaintext token.
    assert access not in (row.access_token or "")
    assert refresh not in (row.refresh_token or "")

    # Neither must any status/reporting surface.
    status_payload = json.dumps(sheets.status(db, user.id).to_dict())
    assert access not in status_payload
    assert refresh not in status_payload
    assert "mock-client-secret" not in status_payload


def test_credentials_json_keeps_refresh_expiry_metadata(db, mock_sheets):
    user = _create_user(db)
    _link_sheet(db, mock_sheets, user, [list(SHEET_COLUMNS)])
    _connect(db, mock_sheets, user)

    tokens = sheets._load_tokens(db, user.id)
    assert tokens is not None
    assert tokens.access_expires_at is not None
    assert tokens.refresh_expires_at is not None
    assert tokens.refresh_expires_at > sheets._now_epoch()
    assert tokens.credentials.get("scope")


def test_is_configured_and_status_in_mock_mode(db, user_sheet):
    user, spreadsheet_id = user_sheet
    assert sheets.is_configured(db, user.id) is True
    current = sheets.status(db, user.id)
    assert isinstance(current, SheetsStatus)
    assert current.configured is True
    assert current.connected is True
    assert current.mode == "mock"
    assert current.credentials_source == "mock"
    assert current.spreadsheet_id == spreadsheet_id
    assert current.tab == "Sheet1"
    assert current.last_error is None
    payload = current.to_dict()
    assert payload["credentials_source"] == "mock"
    assert "mock-access-" not in json.dumps(payload)


def test_unconfigured_status_and_read_raises_not_configured(db, mock_sheets):
    user = _create_user(db)
    assert sheets.is_configured(db, user.id) is False
    current = sheets.status(db, user.id)
    assert current.configured is False
    assert current.mode == "mock"  # mock URL is set for the whole test
    assert current.spreadsheet_id is None

    with pytest.raises(sheets.SheetsNotConfigured):
        sheets.read_rows(db, user.id)


def test_status_google_mode_with_env_credentials_without_leaking_them(db, mock_sheets, monkeypatch):
    monkeypatch.delenv(sheets.MOCK_URL_ENV, raising=False)
    monkeypatch.setenv(sheets.CLIENT_ID_ENV, "client-abc.apps.googleusercontent.com")
    monkeypatch.setenv(sheets.CLIENT_SECRET_ENV, "super-secret-client-value")
    user = _create_user(db)

    current = sheets.status(db, user.id)
    assert current.mode == "google"
    assert current.credentials_source == "env"
    assert current.configured is False  # nothing linked / connected yet
    payload = json.dumps(current.to_dict())
    assert "super-secret-client-value" not in payload
    assert "client-abc.apps.googleusercontent.com" not in payload

    url = sheets.oauth_start_url(db, user.id, REDIRECT_URI)
    parsed = urlparse(url)
    assert parsed.hostname == "accounts.google.com"
    assert parsed.path == "/o/oauth2/v2/auth"


# --------------------------------------------------------------------------- #
# Disconnect / reconnect
# --------------------------------------------------------------------------- #
def test_disconnect_clears_tokens_and_audits(db, mock_sheets):
    user = _create_user(db)
    _link_sheet(db, mock_sheets, user, [list(SHEET_COLUMNS)])
    _connect(db, mock_sheets, user)
    row = system_services.integration_get_by_user_and_platform(db, user.id, PLATFORM)

    sheets.disconnect(db, user.id)
    db.commit()

    assert sheets.is_configured(db, user.id) is False
    refreshed = system_services.integration_get_by_user_and_platform(db, user.id, PLATFORM)
    assert refreshed is not None
    assert refreshed.access_token is None
    assert refreshed.refresh_token is None
    assert refreshed.is_active is False
    assert refreshed.id == row.id  # row preserved, not deleted

    audit = (
        db.query(models.AuditLog)
        .filter(
            models.AuditLog.user_id == user.id,
            models.AuditLog.action == "disconnect_integration",
        )
        .one()
    )
    assert "disconnected" in (audit.new_json or "")
    assert mock_sheets.snapshot()["revoked_tokens"] >= 1

    # Reconnecting reuses the same integration row and works again.
    _connect(db, mock_sheets, user)
    assert sheets.is_configured(db, user.id) is True


# --------------------------------------------------------------------------- #
# Headers
# --------------------------------------------------------------------------- #
def test_ensure_headers_creates_full_sheet_header(db, mock_sheets):
    user = _create_user(db)
    spreadsheet_id = _link_sheet(db, mock_sheets, user, [])
    _connect(db, mock_sheets, user)

    assert sheets.ensure_headers(db, user.id) is True
    db.commit()
    rows = mock_sheets.rows(spreadsheet_id)
    assert rows and rows[0] == SHEET_COLUMNS

    # A second call must be a no-op.
    assert sheets.ensure_headers(db, user.id) is False
    assert len(mock_sheets.rows(spreadsheet_id)) == 1


def test_ensure_headers_preserves_existing_and_appends_missing(db, mock_sheets):
    user = _create_user(db)
    spreadsheet_id = _link_sheet(
        db,
        mock_sheets,
        user,
        [["Job_ID", "Company", "Custom_Note", "Job_URL"]],
    )
    _connect(db, mock_sheets, user)

    assert sheets.ensure_headers(db, user.id) is True
    db.commit()
    header = mock_sheets.rows(spreadsheet_id)[0]
    assert header[:4] == ["Job_ID", "Company", "Custom_Note", "Job_URL"]
    for column in SHEET_COLUMNS:
        assert column in header
    assert len(header) == len(set(header))  # no duplicates
    # Missing columns start immediately after the last existing column.
    assert header.index("Job_Title") == 4
    assert header.index("Error_Details") == len(header) - 1
    # Existing order never changes.
    assert header.index("Job_URL") == 3
    assert sheets.ensure_headers(db, user.id) is False


# --------------------------------------------------------------------------- #
# Reading rows
# --------------------------------------------------------------------------- #
def test_read_rows_maps_columns_filters_non_pending_and_honours_limit(db, mock_sheets):
    user = _create_user(db)
    rows = [
        list(SHEET_COLUMNS),
        _sheet_row(
            Job_ID="J1",
            Job_URL="https://example.com/1",
            Company="Acme",
            Application_Status="pending",
        ),
        _sheet_row(Job_ID="J2", Job_URL="https://example.com/2"),  # empty status
        _sheet_row(
            Job_ID="J3", Job_URL="https://example.com/3", Application_Status="submitted"
        ),
        _sheet_row(
            Job_ID="J4", Job_URL="https://example.com/4", Application_Status="Failed"
        ),
        _sheet_row(Job_URL="https://example.com/5", Application_Status="queued"),
        [],  # fully empty row is ignored
        _sheet_row(
            Job_ID="J5",
            Job_URL="https://example.com/6",
            Application_Status="ready_to_submit",
        ),
    ]
    _link_sheet(db, mock_sheets, user, rows)
    _connect(db, mock_sheets, user)

    pending = sheets.read_rows(db, user.id, only_pending=True, limit=100)
    assert [row.row_key for row in pending] == ["J1", "J2", "row:6", "J5"]
    assert [row.row_number for row in pending] == [2, 3, 6, 8]
    assert pending[0].get("Company") == "Acme"
    assert pending[0].values["Job_URL"] == "https://example.com/1"
    assert pending[1].get("Application_Status") == ""

    limited = sheets.read_rows(db, user.id, only_pending=True, limit=2)
    assert [row.row_key for row in limited] == ["J1", "J2"]

    everything = sheets.read_rows(db, user.id, only_pending=False, limit=100)
    assert [row.row_key for row in everything] == [
        "J1",
        "J2",
        "J3",
        "J4",
        "row:6",
        "J5",
    ]
    assert sheets.read_rows(db, user.id, limit=0) == []


# --------------------------------------------------------------------------- #
# Updating rows
# --------------------------------------------------------------------------- #
def test_update_row_updates_only_given_cells_and_never_appends(db, mock_sheets):
    user = _create_user(db)
    spreadsheet_id = _link_sheet(
        db,
        mock_sheets,
        user,
        [
            list(SHEET_COLUMNS),
            _sheet_row(Job_ID="J1", Job_URL="https://example.com/1", Company="Alpha"),
            _sheet_row(
                Job_ID="J2",
                Job_URL="https://example.com/2",
                Company="Beta",
                Application_Status="pending",
            ),
        ],
    )
    _connect(db, mock_sheets, user)
    before = mock_sheets.rows(spreadsheet_id)
    assert len(before) == 3

    assert (
        sheets.update_row(
            db,
            user.id,
            "J2",
            {
                "Application_Status": "submitted",
                "Last_Processed": "2026-01-01T00:00:00+00:00",
            },
        )
        is True
    )
    db.commit()
    after = mock_sheets.rows(spreadsheet_id)
    assert len(after) == 3  # no append, no duplicate

    header = after[0]
    status_col = header.index("Application_Status")
    company_col = header.index("Company")
    processed_col = header.index("Last_Processed")
    j1_status_col = status_col
    assert after[2][status_col] == "submitted"
    assert after[2][processed_col] == "2026-01-01T00:00:00+00:00"
    assert after[2][company_col] == "Beta"  # untouched cells preserved
    assert after[1][j1_status_col] == ""  # other row untouched

    # Resolve by "row:<n>", case-insensitive column names, and unknown keys.
    assert sheets.update_row(db, user.id, "row:2", {"error_details": "boom"}) is True
    db.commit()
    assert mock_sheets.rows(spreadsheet_id)[1][header.index("Error_Details")] == "boom"

    assert sheets.update_row(db, user.id, "J-unknown", {"Company": "Nope"}) is False
    assert sheets.update_row(db, user.id, "J1", {"Not_A_Column": "x"}) is False
    assert len(mock_sheets.rows(spreadsheet_id)) == 3


# --------------------------------------------------------------------------- #
# Idempotent append / re-sync
# --------------------------------------------------------------------------- #
def test_idempotent_resync_produces_no_duplicate_rows(db, mock_sheets):
    user = _create_user(db)
    spreadsheet_id = _link_sheet(db, mock_sheets, user, [list(SHEET_COLUMNS)])
    _connect(db, mock_sheets, user)

    jobs = [
        {"Job_ID": "J1", "Job_URL": "https://example.com/1", "Company": "Alpha"},
        {"Job_ID": "J2", "Job_URL": "https://example.com/2", "Company": "Beta"},
    ]

    def sync(incoming):
        sheets.ensure_headers(db, user.id)
        existing = {
            row.get("Job_ID"): row
            for row in sheets.read_rows(db, user.id, only_pending=False, limit=100)
        }
        for job in incoming:
            if job["Job_ID"] in existing:
                sheets.update_row(db, user.id, job["Job_ID"], job)
            else:
                assert sheets.append_row(db, user.id, job) == job["Job_ID"]
        db.commit()

    sync(jobs)
    assert len(mock_sheets.rows(spreadsheet_id)) == 3  # header + 2 jobs

    # Re-sync with status changes: update in place, never duplicate.
    sync([{**job, "Application_Status": "submitted"} for job in jobs])
    rows = mock_sheets.rows(spreadsheet_id)
    assert len(rows) == 3
    header = rows[0]
    job_ids = [row[header.index("Job_ID")] for row in rows[1:]]
    assert job_ids == ["J1", "J2"]
    assert all(row[header.index("Application_Status")] == "submitted" for row in rows[1:])


def test_append_row_writes_in_header_order(db, mock_sheets):
    user = _create_user(db)
    spreadsheet_id = _link_sheet(db, mock_sheets, user, [list(SHEET_COLUMNS)])
    _connect(db, mock_sheets, user)

    job_id = sheets.append_row(
        db,
        user.id,
        {"Job_ID": "J42", "Company": "Acme", "Job_Title": "Engineer"},
    )
    db.commit()
    assert job_id == "J42"
    header = mock_sheets.rows(spreadsheet_id)[0]
    data_row = mock_sheets.rows(spreadsheet_id)[1]
    assert data_row[header.index("Job_ID")] == "J42"
    assert data_row[header.index("Company")] == "Acme"
    assert data_row[header.index("Job_Title")] == "Engineer"
    assert data_row[header.index("Location")] == ""


def test_create_spreadsheet_links_the_new_sheet(db, mock_sheets):
    user = _create_user(db)
    _link_sheet(db, mock_sheets, user, [])
    _connect(db, mock_sheets, user)

    spreadsheet_id = sheets.create_spreadsheet(db, user.id, "Queue Test")
    db.commit()
    assert spreadsheet_id in mock_sheets.snapshot()["spreadsheets"]
    settings_row = _settings_row(db, user)
    assert settings_row.sheets_spreadsheet_id == spreadsheet_id
    assert sheets.ensure_headers(db, user.id) is True
    assert mock_sheets.rows(spreadsheet_id)[0] == SHEET_COLUMNS


# --------------------------------------------------------------------------- #
# Retries / refresh
# --------------------------------------------------------------------------- #
def test_429_retries_then_succeeds(db, mock_sheets, monkeypatch):
    user = _create_user(db)
    _link_sheet(db, mock_sheets, user, [list(SHEET_COLUMNS)])
    _connect(db, mock_sheets, user)

    sleeps: list[float] = []
    monkeypatch.setattr(sheets, "_sleep", sleeps.append)
    mock_sheets.control(
        {"inject": [{"status": 429, "match": "/values/", "method": "GET"}]}
    )

    rows = sheets.read_rows(db, user.id)
    assert rows == []  # sheet has only the header row
    assert len(sleeps) == 1
    assert 0.25 <= sleeps[0] <= 0.75  # 0.5s base with +/-50% jitter
    assert mock_sheets.snapshot()["pending_failures"] == 0


def test_500_exhaustion_raises_sheets_error_and_records_it(db, mock_sheets, monkeypatch):
    user = _create_user(db)
    _link_sheet(db, mock_sheets, user, [list(SHEET_COLUMNS)])
    _connect(db, mock_sheets, user)

    sleeps: list[float] = []
    monkeypatch.setattr(sheets, "_sleep", sleeps.append)
    mock_sheets.control(
        {"inject": [{"status": 500, "match": "/values/", "method": "GET"}] * 3}
    )

    with pytest.raises(sheets.SheetsError) as excinfo:
        sheets.read_rows(db, user.id)
    message = str(excinfo.value)
    assert "temporarily unavailable" in message.lower()
    assert "500" in message
    assert len(sleeps) == 2  # three attempts => two backoff sleeps
    assert "mock-access-" not in message

    db.commit()
    settings_row = _settings_row(db, user)
    assert settings_row.sheets_last_error
    assert len(settings_row.sheets_last_error) <= 1000
    assert "500" in settings_row.sheets_last_error
    assert sheets.status(db, user.id).last_error == settings_row.sheets_last_error


def test_401_triggers_single_refresh_then_retry(db, mock_sheets):
    user = _create_user(db)
    _link_sheet(
        db,
        mock_sheets,
        user,
        [list(SHEET_COLUMNS), _sheet_row(Job_ID="J1", Job_URL="https://example.com/1")],
    )
    _connect(db, mock_sheets, user)

    before = mock_sheets.snapshot()
    assert before["access_tokens"] == 1
    with mock_sheets.state.lock:
        old_access = next(iter(mock_sheets.state.access_tokens))

    # Invalidate the stored access token server-side; the client must refresh once.
    mock_sheets.control({"revoke_access_tokens": True})

    rows = sheets.read_rows(db, user.id)
    assert [row.row_key for row in rows] == ["J1"]

    after = mock_sheets.snapshot()
    assert after["access_tokens"] == 1
    assert after["refresh_tokens"] == 1
    assert any(
        request["method"] == "POST" and request["path"] == "/token"
        for request in after["requests"]
    )
    with mock_sheets.state.lock:
        new_access = next(iter(mock_sheets.state.access_tokens))
    assert new_access != old_access
    # The encrypted column was rotated to the new access token.
    decrypted = system_services.integration_get_decrypted(db, user.id, PLATFORM)
    assert decrypted["access_token"] == new_access


# --------------------------------------------------------------------------- #
# record_error
# --------------------------------------------------------------------------- #
def test_record_error_stores_bounded_text_and_never_raises(db):
    user = _create_user(db)
    long_message = "x" * 5000
    sheets.record_error(db, user.id, long_message)
    db.commit()
    settings_row = _settings_row(db, user)
    assert len(settings_row.sheets_last_error) == 1000
    assert settings_row.sheets_last_error == long_message[:1000]

    sheets.record_error(db, user.id, "short boom")
    db.commit()
    assert _settings_row(db, user).sheets_last_error == "short boom"

    # Token-shaped values are masked before the message is persisted.
    sheets.record_error(
        db,
        user.id,
        "request failed with Bearer ya29.abc123 and mock-access-deadbeef",
    )
    db.commit()
    stored = _settings_row(db, user).sheets_last_error
    assert "ya29.abc123" not in stored
    assert "mock-access-deadbeef" not in stored
    assert "[redacted-token]" in stored

    # Even with a broken session the helper must not raise.
    sheets.record_error(None, user.id, "no database")  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# Per-user isolation
# --------------------------------------------------------------------------- #
def test_per_user_isolation(db, mock_sheets):
    user_a = _create_user(db)
    user_b = _create_user(db)
    sheet_a = _link_sheet(
        db,
        mock_sheets,
        user_a,
        [list(SHEET_COLUMNS), _sheet_row(Job_ID="A1", Job_URL="https://a.example/1")],
    )
    sheet_b = _link_sheet(
        db,
        mock_sheets,
        user_b,
        [list(SHEET_COLUMNS), _sheet_row(Job_ID="B1", Job_URL="https://b.example/1")],
    )
    _connect(db, mock_sheets, user_a)
    _connect(db, mock_sheets, user_b)

    assert sheet_a != sheet_b
    rows_a = sheets.read_rows(db, user_a.id, only_pending=False)
    rows_b = sheets.read_rows(db, user_b.id, only_pending=False)
    assert [row.row_key for row in rows_a] == ["A1"]
    assert [row.row_key for row in rows_b] == ["B1"]

    status_a = sheets.status(db, user_a.id)
    status_b = sheets.status(db, user_b.id)
    assert status_a.spreadsheet_id == sheet_a
    assert status_b.spreadsheet_id == sheet_b
    assert status_a.to_dict()["spreadsheet_id"] != status_b.to_dict()["spreadsheet_id"]

    # User A writing through their own configuration can never touch B's sheet.
    sheets.update_row(db, user_a.id, "A1", {"Application_Status": "submitted"})
    db.commit()
    assert mock_sheets.rows(sheet_b)[1][
        mock_sheets.rows(sheet_b)[0].index("Application_Status")
    ] == ""
