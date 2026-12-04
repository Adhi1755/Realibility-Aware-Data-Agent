# RADA — Reliability-Aware Data Agent

Most "chat with your data" tools give you one number from one model and ask you to trust it. RADA does the opposite: it
answers in plain language, then shows **how much that answer can be trusted**.

Upload a CSV or Excel file, clean it with approved transformations, ask a question in plain English, and RADA will:

1. **Answer descriptive questions exactly** ("total revenue by region", "which month had the highest sales") with a
   deterministic engine, then re-compute the result with an independent method before showing it.
2. **Answer effect questions robustly** ("does advertising affect sales?"). The question is run across 20–30 defensible
   analyses (different covariates, outlier handling, standard errors), every run is audited, and the result is a
   **reliability score** that says how stable the conclusion is.
3. **Explain itself in human language** and keep a full provenance trail (which columns, which rows, which checks).

> The reliability score is a research prototype metric. It is not scientifically validated. See
> [docs/RADA_Research_Paper.md](docs/RADA_Research_Paper.md) and [docs/RELIABILITY_EVALUATION.md](docs/RELIABILITY_EVALUATION.md).

---

## How it works

```
                        ┌────────────────────────── Next.js chat UI ──────────────────────────┐
  upload CSV/XLSX  ───▶ │  sign in → upload → data readiness → ask → answer + evidence         │
                        └───────────────────────────────┬──────────────────────────────────────┘
                                                        │ REST (bearer token)
                        ┌───────────────────────────────▼──────────────────────────────────────┐
                        │ FastAPI                                                              │
                        │                                                                      │
   question ──▶ router ─┼─▶ descriptive ─▶ Verified query engine (app/engine)                  │
                        │                  plan → validate → execute → independent verify      │
                        │                  → narrate → consistency-check the prose             │
                        │                                                                      │
                        └─▶ inferential ─▶ Reliability workflow (app/services)                 │
                                           LLM planner → multiverse of specifications          │
                                           → deterministic + LLM audit → reliability score     │
                                           → sensitivity, specification curve, report          │
                        └───────────────────────────────┬──────────────────────────────────────┘
                                                        │ SQLAlchemy (async)
                                                 PostgreSQL  +  uploaded files on disk
```

The one rule behind the design: **the LLM only proposes, it never computes.** It returns structured data (a plan) that is
validated against the real dataset schema; every number is produced by fixed pandas/statsmodels code paths and
re-checked. Generated prose is checked against the computed results so it cannot contradict them.

### The two paths

| Question type | Example | Path | What you get |
|---|---|---|---|
| Descriptive | "Total sales by region", "Why was March the highest?" | Verified query engine | Exact answer, independent re-computation, consistency checks, row accounting, provenance graph |
| Inferential | "Does ad spend affect sales?" | Reliability workflow | Plain-language answer, primary result, reliability score, specification curve, sensitivity, audit, reproducibility record |

---

## Features

- **Data readiness** (`app/readiness`) — profiling, explicit type inference, an allowlist of reversible, previewable
  transformations (trim, parse numbers/dates/booleans, fill, drop, …), a readiness gate that blocks analyses that cannot
  run safely, and a research record of every change.
- **Verified query engine** (`app/engine`) — allowlisted operations only (no `eval`), independent verifier, narration
  checker, provenance graph, saved executions that can be re-run.
- **AI planner** (`app/services/analysis_planner.py`) — Gemini (default), Anthropic, or a deterministic mock. Output is
  validated before anything runs.
- **Multiverse engine** — generates and validates specifications (covariate sets × outlier handling × standard errors),
  runs them with bounded concurrency, and records each run.
- **Auditor** — deterministic checks plus an independent LLM methodological review and a reproducibility re-run of
  every specification.
- **Reliability score** — conclusion agreement, significance stability, effect stability, audit pass rate and data
  quality, weighted (weights configurable in `.env`), with every component explained.
- **Reports and provenance** — a single `FinalReport` per analysis, full lineage, reruns with comparison.
- **Plain-language answers** — every effect question is answered first in everyday words (what the data says, how big the
  effect is, what else moves the outcome, how sure RADA is, and a reminder that association is not cause), built
  deterministically from the computed results in `app/services/plain_answer.py`.
- **Accounts** — email + password or **Sign in with Google**, scrypt hashing, signed bearer tokens, login throttling,
  per-user data isolation.
- **Chat UI** — Next.js app with chat history, dataset preview, readiness workspace, live workflow progress and
  light/dark themes.

---

## Repository layout

```
app/
  api/            FastAPI routers (v1/…) and dependencies (auth, resource access)
  core/           settings, errors, logging, password hashing + tokens
  db/             async SQLAlchemy engine and base classes
  models/         ORM models: User, Dataset, DatasetProfile, Analysis, runs, audits, QueryExecution, Transformation
  schemas/        Pydantic request/response models (the API contract)
  engine/         verified query engine: intent → plan → validate → execute → verify → explain → record
  readiness/      data-readiness workspace, transformations, gate
  services/       planner, multiverse, auditor, reliability, report builder, workflow orchestrator, LLM providers
alembic/          database migrations (0001 … 0009)
frontend/         Next.js 16 · React 19 · Tailwind 4 · TanStack Query (see frontend/README.md)
tests/            pytest suite (SQLite in-memory, no PostgreSQL needed)
scripts/          evaluation scripts that regenerate the reports in docs/
sample-data/      a small marketing/sales dataset (CSV + XLSX) for trying the app
docs/             research paper, architecture, evaluation reports, API reference
```

Tech stack: FastAPI · SQLAlchemy 2 (async) · PostgreSQL (asyncpg) · Alembic · Pydantic v2 · pandas · statsmodels ·
SciPy · Next.js · TypeScript · Tailwind CSS.

---

## Getting started

Requirements: Python 3.10+, Node 20+, PostgreSQL 13+ (or Docker).

```bash
# 1. database
make db                                    # PostgreSQL 16 in Docker (rada/rada/rada), or use your own

# 2. backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                       # add GEMINI_API_KEY, or set LLM_PROVIDER=mock to try it without a key
alembic upgrade head                       # create the tables (migrations 0001-0009)
uvicorn app.main:app --reload              # http://localhost:8000/docs

# 3. frontend (new terminal)
cd frontend && cp .env.example .env.local && npm install && npm run dev    # http://localhost:3000
```

Create an account, upload `sample-data/marketing_sales.csv`, and ask: *"Does advertising spend affect sales?"*
A step-by-step walkthrough, including mock mode, is in [TESTING.md](TESTING.md).

### Choosing the AI provider

| `LLM_PROVIDER` | Needs | Notes |
|---|---|---|
| `gemini` (default) | `GEMINI_API_KEY` | One full analysis makes ~30 calls; use `LLM_REQUESTS_PER_MINUTE` on free-tier keys |
| `anthropic` | `ANTHROPIC_API_KEY` | |
| `mock` | nothing | Deterministic stand-in for demos; statistics are still real |

---

## Configuration

All settings are environment variables (see [.env.example](.env.example)). The most important ones:

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | built from `POSTGRES_*` | `postgresql://` is converted to `postgresql+asyncpg://` |
| `LLM_PROVIDER`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY` | `gemini` | AI provider |
| `AUTH_SECRET_KEY` | dev key in `storage/.auth_secret` | **Required** when `APP_ENV` is not `development` |
| `AUTH_TOKEN_TTL_MINUTES` | 720 | Session length |
| `GOOGLE_CLIENT_ID` | empty (disabled) | Enables "Continue with Google" (see [Authentication](#authentication)) |
| `CORS_ORIGINS` | `http://localhost:3000` | Allowed frontend origins |
| `MAX_UPLOAD_SIZE_MB` | 50 | Upload limit |
| `MULTIVERSE_MAX_RUNS` | 30 | Specifications per analysis |
| `RELIABILITY_WEIGHT_*` | 0.30 / 0.20 / 0.20 / 0.15 / 0.15 | Reliability score weights (must sum to 1) |

Frontend: `NEXT_PUBLIC_API_URL` in `frontend/.env.local`.

---

## Database

PostgreSQL is the system of record, accessed through async SQLAlchemy 2 and managed with Alembic. Tables: `users`,
`datasets`, `dataset_profiles`, `analyses`, multiverse runs, audit results, workflow jobs, `query_executions`,
`transformations`. Uploaded files live under `UPLOAD_DIR`, referenced by random names. The test suite uses SQLite so it
needs no running database. `GET /health` returns 503 when the database is unreachable.

## Authentication

Two ways in, one session type. Both return the same signed bearer token, and every data endpoint only returns the
signed-in user's own datasets and analyses.

| Method | Endpoint |
|---|---|
| Email + password | `POST /api/v1/auth/register`, `POST /api/v1/auth/login` (scrypt hashes, failed sign-ins throttled with 429) |
| Google | `POST /api/v1/auth/google` with the Google ID token; `GET /api/v1/auth/config` tells the UI whether Google is enabled |
| Current user | `GET /api/v1/auth/me` |

### Enabling Google sign-in

1. In [Google Cloud Console → APIs & Services → Credentials](https://console.cloud.google.com/apis/credentials) create an
   **OAuth client ID** of type **Web application**.
2. Add `http://localhost:3000` (and your production origin) under **Authorized JavaScript origins**. No redirect URI is needed.
3. Put the client id in the backend `.env`, then restart the API:
   ```
   GOOGLE_CLIENT_ID=1234567890-abc.apps.googleusercontent.com
   ```
4. Run `alembic upgrade head` once (migration `0009` adds `users.google_sub`).

The frontend reads the client id from `/auth/config`, so it needs no extra setting; with `GOOGLE_CLIENT_ID` empty the Google
button is hidden. The backend verifies every token with Google, and only accepts one that was issued to **your** client
id, by Google, for a **verified** email. Signing in with Google creates an account on first use; if a password account
with the same email already exists, the two are linked. Accounts created through Google have no usable password.

---

## Testing

```bash
make test            # backend (pytest) + frontend (tsc + vitest)
make eval            # regenerate the evaluation reports in docs/
```

CI runs the same checks (`.github/workflows/ci.yml`).

## Further reading

- [TESTING.md](TESTING.md) — try the whole app end to end
- [docs/API_REFERENCE.md](docs/API_REFERENCE.md) — endpoints and design notes per development phase
- [frontend/README.md](frontend/README.md) — frontend structure and API-contract workflow
- [docs/RADA_Research_Paper.md](docs/RADA_Research_Paper.md), [docs/EVALUATION.md](docs/EVALUATION.md) — research and evaluation
