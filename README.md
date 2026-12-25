# JobPilot Pro

A local-first job-search desk: live public job discovery, explainable matching,
resume parsing and AI tailoring, application tracking, and a Chrome MV3
extension. **Nothing is submitted automatically.**

> **Current release status (2026-12-25): NOT READY.** This README's capability
> list below is a historical acceptance snapshot, not a current release verdict.
> See the authoritative
> [PRODUCTION_READINESS_MASTER_REPORT.md](docs/PRODUCTION_READINESS_MASTER_REPORT.md)
> for the verified gates, blockers and commands.

## Verified capabilities

The following were exercised in Chrome against a running backend and a real
local Ollama model (`qwen2.5:3b`) during the 2026-12-05 acceptance run:

- Registration, login, logout, session expiry handling and per-user isolation.
- Profile, skills and work-experience editing.
- TXT/PDF/DOCX validation, persistent upload, parsing and download.
- Live job discovery from Arbeitnow and Remotive (50 real records in the run).
- Deterministic, explainable job matching per `(user, job)`.
- AI cover-letter generation backed by real local inference; the resume-tailoring
  endpoint is covered by contract tests and returns a real provider or an
  explicitly labelled template fallback.
- Application tracking with duplicate prevention, status changes and an
  explicit human-confirmation gate before a submission is recorded.
- Dashboard metrics calculated only from the authenticated user's database
  records.
- Chrome MV3 extension build and a 14-test functional Chrome suite covering
  field detection, autofill, dynamic fields, workflow confirmation, settings
  persistence and safe cancellation.

See [docs/TESTING.md](docs/TESTING.md) and
[docs/PRODUCTION_READINESS_REPORT.md](docs/PRODUCTION_READINESS_REPORT.md) for
evidence and remaining gaps.

## Architecture

```
Chrome / Next.js dashboard
        │ HTTPS + JWT
        ▼
FastAPI backend (Render)
        │ SQLAlchemy / Alembic
        ▼
Neon PostgreSQL
        │
        └── OpenAI-compatible provider (local Ollama by default)
```

- `backend/` — FastAPI, SQLAlchemy, Alembic, 100+ tests.
- `frontend/` — Next.js 16 App Router dashboard (login, overview, jobs,
  resume studio, applications, AI settings).
- `apps/extension/` — Chrome Manifest V3 extension (TypeScript + Vite).
- `docs/` — architecture, security, testing, deployment and rollback notes.

## Quick start

### 1. Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
copy .env.example .env
# Edit .env: set DATABASE_URL, a 32+ character SECRET_KEY, and ENVIRONMENT
.\.venv\Scripts\python.exe -m alembic -c alembic.ini upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Health: <http://127.0.0.1:8000/api/v1/health>

### 2. Frontend

```powershell
cd frontend
npm ci
$env:NEXT_PUBLIC_API_URL="http://127.0.0.1:8000"
npm run dev
```

Open <http://localhost:3000>, create an account, then upload a resume or add
profile details.

### 3. Chrome extension

```powershell
cd apps/extension
npm ci
npm run build
```

Open `chrome://extensions`, enable Developer mode, choose **Load unpacked**, and
select `apps/extension/dist`. Configure the backend URL in the extension
settings. The extension pauses before final submission and never bypasses
CAPTCHA or authentication.

### 4. Local AI

```powershell
ollama pull qwen2.5:3b
ollama serve
```

The backend defaults to `http://127.0.0.1:11434/v1` and `qwen2.5:3b`. A cold
model can take several minutes to load on a 2-core CPU; warm requests are much
faster. See [docs/LOCAL_OLLAMA_SETUP.md](docs/LOCAL_OLLAMA_SETUP.md).

## Security and privacy

- JWT access tokens (HS256, 32+ character secret), bcrypt password hashes,
  login throttling, explicit CORS origins and security headers.
- User-scoped reads and writes; cross-account application access returns 404.
- Resume files are stored under a per-user artifacts directory and validated by
  extension and magic bytes; the 10 MB limit is enforced.
- AI prompts stay local with Ollama by default. Hosted providers are opt-in,
  server-side only, and never selected automatically.
- AI usage logs do not store prompt/response content unless
  `AI_LOG_CONTENT=true` is explicitly configured.
- No secrets, `.env` files or personal documents are committed.

## Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest app/tests -q

cd ..\frontend
npm run build

cd ..\apps\extension
npm run build
```

PostgreSQL integration tests are opt-in:

```powershell
$env:RUN_POSTGRES_TESTS="1"
.\.venv\Scripts\python.exe -m pytest app/tests/test_postgres_integration.py -q
```

Real Ollama tests are opt-in:

```powershell
$env:RUN_AI_LIVE="1"
.\.venv\Scripts\python.exe -m pytest app/tests/test_ai_live.py -q -s
```

## Deployment status

- Backend staging: <https://jobpilot-pro-api-staging.onrender.com/api/v1/health>
  (verified reachable; deployment revision is checked after each push).
- Frontend: a Vercel project for **this** repository is not yet verified. The
  existing `jobpilot-pro.vercel.app` site is a different application and must
  not be presented as this build.
- Production promotion requires explicit owner approval and a database backup.

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Execution plan](docs/ANTIGRAVITY_EXECUTION_PLAN.md)
- [Installation](docs/INSTALLATION.md)
- [Local Ollama](docs/LOCAL_OLLAMA_SETUP.md)
- [AI configuration](docs/AI_CONFIGURATION.md)
- [AI provider configuration](docs/AI_PROVIDER_CONFIGURATION.md)
- [Free AI model benchmark](docs/FREE_AI_MODEL_BENCHMARK.md)
- [API reference](docs/API_REFERENCE.md)
- [Security](docs/SECURITY.md)
- [Testing](docs/TESTING.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Rollback](docs/ROLLBACK.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [MCP integrations](docs/MCP_INTEGRATIONS.md)
- [Production readiness baseline](docs/PRODUCTION_READINESS_BASELINE.md)
- [Production readiness report](docs/PRODUCTION_READINESS_REPORT.md)
