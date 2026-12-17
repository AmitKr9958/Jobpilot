# JobPilot Pro 4.0 — Google Sheets Setup

The spreadsheet is your **queue and report**. The local database remains the
authoritative record of what the agent did. You only connect your own Google
account; JobPilot never sees your password.

---

## 1. One-time Google Cloud setup (free)

1. Open <https://console.cloud.google.com/> and create (or select) a project.
2. **APIs & Services → Library** → enable **Google Sheets API**.
3. **APIs & Services → OAuth consent screen**
   - User type: **External**
   - Publishing status: **Testing**
   - Add your own Google address as a **test user**
   - Scopes: `.../auth/spreadsheets` and `.../auth/drive.file`
     (the app requests `https://www.googleapis.com/auth/spreadsheets` and
     `https://www.googleapis.com/auth/drive.file`)
4. **APIs & Services → Credentials → Create credentials → OAuth client ID**
   - Application type: **Desktop app** (recommended), or **Web application** with
     the redirect URI you will paste into the app
     (default: `http://127.0.0.1:8000/api/v1/agent/sheets/oauth-callback`)
5. Put the client id/secret in `backend/.env` (never in git):

```dotenv
GOOGLE_OAUTH_CLIENT_ID=xxxxxxxx.apps.googleusercontent.com
GOOGLE_OAUTH_CLIENT_SECRET=xxxxxxxxxxxxxxxxxxxx
```

Optional redirect override (defaults to the loopback URL above):

```dotenv
GOOGLE_OAUTH_REDIRECT_URI=http://127.0.0.1:8000/api/v1/agent/sheets/oauth-callback
```

Restart the backend after changing `.env`.

---

## 2. Create the spreadsheet

Create a Google Sheet and copy its id from the URL:

```
https://docs.google.com/spreadsheets/d/  1AbCdEfGhIjKlMnOpQrStUvWxYz  /edit
                                         └───────── spreadsheet_id ─────────┘
```

Recommended tab name: `Sheet1` (configurable in the dashboard).

**Columns** (the app can create the header row for you):

| Column | Meaning |
|---|---|
| `Job_ID` | stable id for the row (recommended: your own short id) |
| `Company` | employer name |
| `Job_Title` | role title |
| `Job_URL` | direct application URL (required) |
| `Location` | city / "Remote" |
| `Job_Description` | optional; improves match scoring and answers |
| `Employment_Type` | Full Time / Contract … |
| `Salary_Range` | optional |
| `Match_Score` | **written by the agent** |
| `Application_Priority` | 1–9 or High/Medium/Low (1 = first) |
| `Application_Status` | **written by the agent** (`submitted`, `awaiting_input`, `skipped`, `failed` …) |
| `Resume_Version` | **written by the agent** |
| `Screening_Answers` | **written by the agent** (JSON excerpt) |
| `Missing_Information` | **written by the agent** |
| `Application_Reference` | **written by the agent** |
| `Submission_Date` | **written by the agent** |
| `Last_Processed` | **written by the agent** |
| `Error_Details` | **written by the agent** |

Rows with an empty/`pending` status are queued. Rows marked `submitted`,
`unconfirmed`, `failed` or `skipped` are ignored on the next sync, so it is always
safe to re-run a sync — the agent never appends duplicate rows.

---

## 3. Connect from the dashboard

1. Open **Application Agent** (`/agent`) → **Google Sheets** card.
2. Paste the spreadsheet id → **Save**.
3. Click **Connect with Google** → sign in → approve the scopes.
4. Copy the `code=...` value from the redirect URL and paste it into
   **Authorization code** → **Finish connection**.
5. Click **Sync now**. The header row is created if the sheet is empty, and pending
   rows appear in the local queue.
6. Ensure the spreadsheet is shared with the Google account you authorized
   (it will be, since it is your own Drive file).

If the OAuth client is not configured, the card explains exactly what is missing;
the rest of the agent still works with manually added jobs.

---

## 4. Mock mode (no Google account needed)

For development/testing, point the integration at a local mock server:

```powershell
$env:JOBPILOT_SHEETS_MOCK_URL = "http://127.0.0.1:8793"
```

Then `python -m app.tests.mock_google_sheets` (or the test harness) serves the
token + Sheets REST endpoints. In mock mode the dashboard shows
`mode: "mock"` — it never pretends to be connected to Google.

---

## 5. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| "Google Sheets is not configured" | spreadsheet id missing or OAuth not completed |
| `redirect_uri_mismatch` | the redirect URI in Google Cloud must exactly match the one used by the app |
| `invalid_grant` on connect | authorization code reused/expired — start the connect flow again |
| 403 on read/write | the sheet is not shared with the authorized account, or scopes were not granted |
| 429 | Google rate limit — the client retries with backoff; wait and sync again |
| Sync finds 0 rows | all rows already have a terminal `Application_Status`, or `Job_URL` is empty |
| Duplicate rows appear | do not re-create rows manually; sync updates by `Job_ID`/row index and never appends |

---

## 6. Security notes

- Tokens are stored encrypted (AES-256-GCM) in `user_integrations` under platform
  `google_sheets`; they are never returned by the API or written to logs.
- JobPilot never asks for your Google password and never stores one.
- Revoke access any time at <https://myaccount.google.com/permissions>, then
  **Disconnect** in the agent card.
- The OAuth consent screen should stay in **Testing** mode; you do not need to
  publish the app or pay for verification.
