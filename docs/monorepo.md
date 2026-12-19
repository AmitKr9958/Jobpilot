# AI JobPilot Pro — Monorepo Structure

```
jobpilot-pro/
├── apps/                                    # Independent deployable apps
│   └── extension/                           # Chrome MV3 extension (5.0+)
│       ├── src/
│       │   ├── background/                  # service worker
│       │   ├── content/                   # content scripts
│       │   ├── popup/                       # popup UI
│       │   ├── side_panel/                  # side panel UI
│       │   ├── dashboard/                   # dashboard UI (5.0)
│       │   ├── ai-settings/                 # AI configuration UI (5.0)
│       │   ├── components/                  # shared UI
│       │   ├── lib/                         # messaging, ai-client, prefs, workflows
│       │   └── manifest.json
│       ├── package.json
│       └── vite.config.ts
│
├── frontend/                                # Next.js dashboard (web)
│   ├── src/
│   │   ├── app/                         # Next.js App Router pages
│   │   ├── components/                  # shadcn/ui + feature components
│   │   ├── lib/                         # API client, DB client, helpers
│   │   ├── hooks/                       # React hooks
│   │   └── styles/                      # Tailwind + globals
│   ├── public/
│   ├── package.json
│   └── next.config.js
│
├── backend/                               # FastAPI backend (dev + prod API)
│   ├── app/
│   │   ├── main.py                      # app entry, lifespan
│   │   ├── config.py                    # pydantic-settings
│   │   ├── core/                        # security, deps, exceptions, logging
│   │   ├── db/                          # session, base, engine, seed
│   │   ├── api/                         # routers (auth, users, jobs, apps, resumes, ai, ...)
│   │   ├── services/                    # domain logic (job-discovery, resume-engine,
│   │   │                                  #   matching-engine, autofill-engine,
│   │   │                                  #   automation-engine, notification-engine,
│   │   │                                  #   analytics-engine)
│   │   ├── schemas/                     # Pydantic schemas
│   │   ├── models/                      # SQLAlchemy models
│   │   └── migrations/                  # Alembic migrations
│   ├── tests/
│   ├── requirements.txt
│   ├── pyproject.toml
│   └── .env.example
│
├── infrastructure/                          # Docker, compose, infra-as-code
│   ├── docker/
│   │   ├── backend.Dockerfile
│   │   ├── web.Dockerfile
│   │   └── extension.Dockerfile
│   ├── database/                            # Postgres init scripts, seeds
│   ├── migrations/                          # DB migrations (shared)
│   ├── deployment/                          # k8s / cloud manifests
│   ├── docker-compose.yml
│   └── .env.example
│
├── docs/                                    # Architecture, schema, API, guides
├── scripts/                                 # Seed, migrate, update, utility scripts
├── tests/                                   # Shared test helpers / fixtures
├── extension/                               # Legacy extension (v0.1.0, deprecated)
├── .env.example
├── .gitignore
├── README.md
└── package.json                             # Root workspace (npm workspaces)
```

## Key Module Boundaries

| Module | Boundary rule |
|---|---|
| `frontend` | Never imports backend internals; API client + shared types via HTTP |
| `apps/extension` | Same boundary; sends messages to `backend.api`; never stores secrets |
| `backend` | Import domain logic from `services/`; no direct extension/frontend coupling |

## Repo Hygiene

- No secrets committed (`.env*`, `*.key`, tokens) — verified by CI.
- Migrations are versioned and runnable by `alembic`.
- Tests run per app (`cd backend && python -m pytest`, `cd frontend && npx next test`).
```