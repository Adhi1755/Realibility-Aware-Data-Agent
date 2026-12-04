<div align="center">

# RADA

### Reliability-Aware Data Agent

**Ask questions about your data in plain English, and see how far you can trust the answer.**

[Overview](#1-overview) ·
[Product tour](#3-product-tour) ·
[Architecture](#4-system-architecture) ·
[Getting started](#9-getting-started) ·
[Authentication](#11-authentication)

<br />

<img src="docs/images/landing.png" alt="RADA landing page" width="860" />

</div>

---

## Agenda

| # | Section | What you will find |
|---|---|---|
| 1 | [Overview](#1-overview) | The problem RADA solves and what it does |
| 2 | [Key ideas](#2-key-ideas) | The principles behind the design |
| 3 | [Product tour](#3-product-tour) | Screenshots of the app, step by step |
| 4 | [System architecture](#4-system-architecture) | Components and how they connect |
| 5 | [How a question is answered](#5-how-a-question-is-answered) | The routing flowchart |
| 6 | [The reliability workflow](#6-the-reliability-workflow) | Pipeline, score and sequence of calls |
| 7 | [Data model](#7-data-model) | Database tables and relations |
| 8 | [Repository layout](#8-repository-layout) | Where everything lives |
| 9 | [Getting started](#9-getting-started) | Install and run locally |
| 10 | [Configuration](#10-configuration) | Environment variables |
| 11 | [Authentication](#11-authentication) | Email and password, Google sign-in |
| 12 | [API overview](#12-api-overview) | The main endpoints |
| 13 | [Testing and CI](#13-testing-and-ci) | How to run the checks |
| 14 | [Further reading](#14-further-reading) | Research paper, evaluations, guides |

---

## 1. Overview

Most "chat with your data" tools return one number from one model and ask you to trust it. RADA does the opposite. It
answers in plain language, then shows **how much that answer can be trusted**.

You upload a CSV or Excel file, clean it with approved transformations, and ask a question. RADA then does one of two things:

| | Descriptive questions | Effect questions |
|---|---|---|
| **Example** | "Average sales by region?" | "Does advertising spend affect sales?" |
| **Handled by** | Verified query engine | Reliability workflow |
| **How** | Plan, validate, compute, then **re-compute independently** | Run **20 to 30 defensible analyses**, audit each one |
| **You get** | An exact answer, a chart and a full evidence trail | A plain-language answer and a **reliability score** |

> **Note.** The reliability score is a research prototype metric and is not scientifically validated. See the
> [research paper](docs/RADA_Research_Paper.md) and the [reliability evaluation](docs/RELIABILITY_EVALUATION.md).

## 2. Key ideas

1. **The AI proposes, it never computes.** A language model returns a structured plan. The plan is validated against the
   real dataset, and every number is produced by fixed pandas and statsmodels code.
2. **Every answer is checked twice.** Descriptive answers are recomputed with an independent method. Generated prose is
   checked against the results so it cannot contradict them.
3. **One analysis is never enough.** Effect questions are repeated across many reasonable choices (covariates, outlier
   handling, standard errors), and RADA reports how stable the conclusion is.
4. **Answers are explained in human language.** Each effect answer says what the data shows, how big the effect is, what
   else moves the outcome, how sure RADA is, and that association is not proof of cause.
5. **Everything is traceable.** Columns used, rows kept, checks run and the exact specifications are stored and can be replayed.

---

## 3. Product tour

### 3.1 Sign in

Create an account with email and password, or continue with Google (see [Authentication](#11-authentication)).

<p align="center"><img src="docs/images/signin.png" alt="Sign-in page" width="820" /></p>

### 3.2 Start a chat and upload a dataset

Drag a CSV or XLSX file into the chat. RADA profiles it straight away and shows a data-quality score.

<p align="center"><img src="docs/images/chat-empty.png" alt="Empty chat, ready for a file" width="820" /></p>

<p align="center"><img src="docs/images/dataset-upload.png" alt="Dataset profiled, with a preview panel and suggested questions" width="820" /></p>

### 3.3 Check data readiness

Before any analysis, the readiness workspace flags type mismatches, missing values and duplicates. Fixes are
previewable, reversible, and only applied with your approval.

<p align="center"><img src="docs/images/data-readiness.png" alt="Data readiness workspace" width="820" /></p>

### 3.4 Ask a descriptive question

The answer is exact. It comes with a chart, the data table, the method, the independent verification result and the lineage.

<p align="center"><img src="docs/images/answer-descriptive.png" alt="A verified descriptive answer with chart and table" width="820" /></p>

### 3.5 Ask an effect question

RADA answers in plain words first, then shows the reliability score.

<p align="center"><img src="docs/images/answer-reliability.png" alt="Plain-language answer with the reliability score" width="820" /></p>

The technical result sits right below it: the effect size, its confidence interval and the p-value.

<p align="center"><img src="docs/images/report-details.png" alt="Primary analysis details" width="820" /></p>

### 3.6 See how stable the answer is

The specification curve plots every analysis RADA ran. Each point is one defensible set of choices. A flat curve means a
robust conclusion.

<p align="center"><img src="docs/images/specification-curve.png" alt="Specification curve across 30 analyses" width="820" /></p>

> The screenshots above were captured with the mock LLM (`LLM_PROVIDER=mock`) on `sample-data/marketing_sales.csv`.
> The statistics are real. Only the planning and review steps are simulated.

---

## 4. System architecture

```mermaid
flowchart TB
    user(["User"])

    subgraph client["1. Client: Next.js 16 and React 19"]
        direction LR
        ui["Chat UI<br/>upload, ask, evidence"]
        ready["Data readiness<br/>workspace"]
        rpt["Report views<br/>curve, audit, provenance"]
    end

    subgraph api["2. API: FastAPI"]
        direction LR
        auth["Auth<br/>password and Google"] --> router["Question router"]
    end

    subgraph engines["3. Engines"]
        direction LR
        qe["Verified query engine<br/>app/engine"]
        wf["Reliability workflow<br/>app/services"]
        rd["Readiness engine<br/>app/readiness"]
    end

    subgraph infra["4. Storage and external services"]
        direction LR
        pg[("PostgreSQL")]
        files[("Uploaded files")]
        llm["LLM provider<br/>Gemini, Anthropic, mock"]
        goog["Google Identity"]
    end

    user --> client
    client -->|"REST and bearer token"| api
    router -->|"descriptive"| qe
    router -->|"effect"| wf
    router -->|"data cleaning"| rd
    engines --> pg
    engines --> files
    wf -.->|"plan and review"| llm
    qe -.->|"plan only"| llm
    auth -.->|"verify ID token"| goog

    classDef box fill:#f5f3ff,stroke:#7c3aed,color:#1c1917;
    classDef data fill:#fef3c7,stroke:#b45309,color:#1c1917;
    classDef outside fill:#f1f5f9,stroke:#64748b,color:#1c1917;
    class ui,ready,rpt,auth,router,qe,wf,rd box;
    class pg,files data;
    class llm,goog outside;
    style client fill:#faf5ff,stroke:#c4b5fd,color:#1c1917
    style api fill:#faf5ff,stroke:#c4b5fd,color:#1c1917
    style engines fill:#faf5ff,stroke:#c4b5fd,color:#1c1917
    style infra fill:#f8fafc,stroke:#cbd5e1,color:#1c1917
```

| Layer | Responsibility |
|---|---|
| **Client** | Chat, dataset preview, readiness workspace and report views. It computes nothing: every number comes from the API. |
| **API** | Authentication, per-user data isolation, question routing, background jobs and the REST contract. |
| **Engines** | The verified query engine, the reliability workflow and the readiness engine (see below). |
| **Storage** | PostgreSQL through async SQLAlchemy and Alembic, and uploaded files on disk. |
| **External** | An LLM for planning and review, and Google for token verification. Both are optional. |

---

## 5. How a question is answered

```mermaid
flowchart TD
    start(["User asks a question"]) --> route{"Is it an effect<br/>or significance question?"}

    route -- "No: descriptive" --> plan["Interpret the question<br/>and build a structured plan"]
    plan --> validate{"Plan inside the<br/>allowlist and schema?"}
    validate -- "No" --> reject["Say what could not be understood"]
    validate -- "Yes" --> exec["Execute with fixed pandas code"]
    exec --> verify{"Independent recomputation<br/>agrees?"}
    verify -- "No" --> hold["Withhold the figures<br/>and explain why"]
    verify -- "Yes" --> narrate["Write the explanation"]
    narrate --> consistent{"Prose consistent<br/>with the numbers?"}
    consistent -- "No" --> fallback["Fall back to a safe template"]
    consistent -- "Yes" --> ans1(["Exact answer, chart,<br/>evidence and lineage"])
    fallback --> ans1

    route -- "Yes: inferential" --> gate{"Data readiness<br/>gate passed?"}
    gate -- "No" --> block["Block and open<br/>Data readiness"]
    gate -- "Yes" --> wf["Run the reliability workflow"]
    wf --> ans2(["Plain-language answer<br/>and reliability score"])

    classDef good fill:#ecfdf5,stroke:#059669,color:#1c1917;
    classDef bad fill:#fef2f2,stroke:#dc2626,color:#1c1917;
    classDef step fill:#f5f3ff,stroke:#7c3aed,color:#1c1917;
    class ans1,ans2 good;
    class reject,hold,block bad;
    class plan,exec,narrate,fallback,wf step;
```

## 6. The reliability workflow

### 6.1 Pipeline

```mermaid
flowchart LR
    q["Question<br/>and dataset"] --> p["1. Plan<br/>LLM proposes variables<br/>and method"]
    p --> v["2. Validate<br/>against the real schema"]
    v --> m["3. Multiverse<br/>20 to 30 specifications"]
    m --> r["4. Run<br/>bounded concurrency"]
    r --> a["5. Audit<br/>checks, LLM review,<br/>re-run"]
    a --> s["6. Score<br/>reliability and<br/>sensitivity"]
    s --> o["7. Report<br/>plain answer, curve,<br/>provenance"]

    classDef stage fill:#f5f3ff,stroke:#7c3aed,color:#1c1917;
    class p,v,m,r,a,s,o stage;
```

| Stage | What happens |
|---|---|
| **Plan** | The LLM proposes the target, predictors, covariates and method. The output is data only. |
| **Validate** | Columns, types and method compatibility are checked against the real dataset. |
| **Multiverse** | The backend generates specifications: covariate sets, outlier handling (none, IQR filter, winsorize) and standard errors (classical, HC3). |
| **Run** | Each specification runs through one shared statistical executor, with timeouts and error capture. |
| **Audit** | Deterministic checks, an independent LLM methodological review and a reproducibility re-run. |
| **Score** | A weighted reliability score and a sensitivity analysis of which choices move the answer. |
| **Report** | The plain-language answer, specification curve, audit summary and a replayable provenance record. |

### 6.2 The reliability score

The score is a weighted sum of five components, each from 0 to 100. The weights are configurable in `.env` and must add up to 1.

```mermaid
%%{init: {'theme': 'base', 'themeVariables': {'pie1': '#5b21b6', 'pie2': '#7c3aed', 'pie3': '#a78bfa', 'pie4': '#c4b5fd', 'pie5': '#ddd6fe', 'pieTitleTextSize': '18px', 'pieOuterStrokeWidth': '0px', 'pieStrokeColor': '#ffffff', 'pieSectionTextColor': '#1c1917'}}}%%
pie showData title Default weights of the reliability score
    "Conclusion agreement" : 30
    "Significance stability" : 20
    "Effect stability" : 20
    "Audit pass rate" : 15
    "Data quality" : 15
```

| Component | Question it answers |
|---|---|
| Conclusion agreement | Do all analyses reach the same conclusion (positive, negative, none)? |
| Significance stability | Do they agree on whether the effect is statistically significant? |
| Effect stability | How much does the estimated effect size spread across analyses? |
| Audit pass rate | How many runs passed the independent audit? |
| Data quality | How clean is the underlying data? |

Levels: **very high**, **high**, **moderate**, **low**, **very low**.

### 6.3 Sequence of calls

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant W as Web app
    participant A as API
    participant J as Workflow job
    participant L as LLM
    participant D as PostgreSQL

    U->>W: Ask "Does ad spend affect sales?"
    W->>A: POST /datasets/{id}/ask
    A-->>W: route = inferential
    W->>A: POST /analyses, then POST /analyses/{id}/run
    A->>J: Start background job
    A-->>W: 202 Accepted
    loop Until the job finishes
        W->>A: GET /analyses/{id}/status
        A-->>W: step and progress
    end
    J->>L: Plan the analysis
    L-->>J: Structured plan
    J->>J: Validate, generate and run specifications
    J->>L: Review each run
    L-->>J: Verdicts
    J->>D: Save runs, audits and report
    W->>A: GET /analyses/{id}/report
    A-->>W: Plain answer, score, curve, provenance
    W-->>U: Answer first, then the evidence
```

---

## 7. Data model

```mermaid
erDiagram
    USERS ||--o{ DATASETS : owns
    DATASETS ||--|| DATASET_PROFILES : has
    DATASETS ||--o{ DATASET_TRANSFORMATIONS : "cleaned by"
    DATASETS ||--o{ QUERY_EXECUTIONS : answers
    DATASETS ||--o{ ANALYSES : asks
    ANALYSES ||--o{ ANALYSIS_RUNS : "runs as"
    ANALYSES ||--o{ AUDIT_RESULTS : audited
    ANALYSIS_RUNS ||--o| AUDIT_RESULTS : "reviewed in"
    ANALYSES ||--o{ ANALYSIS_JOBS : tracks
    ANALYSES ||--o| RELIABILITY_REPORTS : summarised
    QUERY_EXECUTIONS ||--o{ QUERY_EXECUTIONS : "re-run of"

    USERS {
        uuid id PK
        string email UK
        string name
        string password_hash
        string google_sub UK
    }
    DATASETS {
        uuid id PK
        uuid owner_id FK
        string original_filename
        int row_count
        int column_count
    }
    ANALYSES {
        uuid id PK
        uuid dataset_id FK
        string question
        json plan
        json result
    }
    ANALYSIS_RUNS {
        uuid id PK
        uuid analysis_id FK
        json specification
        string status
    }
```

Every data table hangs off a dataset, and every dataset belongs to a user. All data endpoints check that chain, so a
user can never read another user's data.

---

## 8. Repository layout

```text
.
├── app/                    FastAPI backend
│   ├── api/                Routers (v1/...) and dependencies (auth, access checks)
│   ├── core/               Settings, errors, logging, password hashing and tokens
│   ├── db/                 Async SQLAlchemy engine and base classes
│   ├── models/             ORM models
│   ├── schemas/            Pydantic request and response models (the API contract)
│   ├── engine/             Verified query engine: intent, plan, validate, execute, verify, explain
│   ├── readiness/          Data readiness: profiling, transformations, gate
│   └── services/           Planner, multiverse, auditor, reliability, report builder, plain answers, LLM clients
├── alembic/                Database migrations (0001 to 0009)
├── frontend/               Next.js app (see frontend/README.md)
├── tests/                  Backend test suite (SQLite, no PostgreSQL needed)
├── scripts/                Evaluation scripts that regenerate the reports in docs/
├── sample-data/            A small marketing and sales dataset (CSV and XLSX)
└── docs/                   Research paper, evaluations, API reference, screenshots
```

**Tech stack:** FastAPI · SQLAlchemy 2 (async) · PostgreSQL · Alembic · Pydantic v2 · pandas · statsmodels · SciPy ·
Next.js · TypeScript · Tailwind CSS · TanStack Query.

---

## 9. Getting started

**Requirements:** Python 3.10 or newer, Node 20 or newer, and PostgreSQL 13 or newer (or Docker).

```bash
# 1. Database (PostgreSQL 16 in Docker, user/password/db all "rada"), or use your own
make db

# 2. Backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # add GEMINI_API_KEY, or set LLM_PROVIDER=mock to try without a key
alembic upgrade head            # create the tables (migrations 0001 to 0009)
uvicorn app.main:app --reload   # http://localhost:8000/docs

# 3. Frontend (in a second terminal)
cd frontend
cp .env.example .env.local
npm install
npm run dev                     # http://localhost:3000
```

Then create an account, upload `sample-data/marketing_sales.csv` and ask *"Does advertising spend significantly affect sales?"*
A longer walkthrough, including mock mode, is in [TESTING.md](TESTING.md).

### Choosing the AI provider

| `LLM_PROVIDER` | Needs | Notes |
|---|---|---|
| `gemini` (default) | `GEMINI_API_KEY` | One full analysis makes about 30 calls. Use `LLM_REQUESTS_PER_MINUTE` on free-tier keys. |
| `anthropic` | `ANTHROPIC_API_KEY` | |
| `mock` | nothing | A deterministic stand-in for demos. The statistics are still real. |

---

## 10. Configuration

All settings are environment variables. See [.env.example](.env.example) for the full list. The most important ones:

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | built from `POSTGRES_*` | `postgresql://` is converted to `postgresql+asyncpg://` |
| `LLM_PROVIDER`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY` | `gemini` | AI provider and keys |
| `AUTH_SECRET_KEY` | dev key in `storage/.auth_secret` | **Required** when `APP_ENV` is not `development` |
| `AUTH_TOKEN_TTL_MINUTES` | `720` | Session length |
| `GOOGLE_CLIENT_ID` | empty (disabled) | Enables "Continue with Google" |
| `CORS_ORIGINS` | `http://localhost:3000` | Allowed frontend origins |
| `MAX_UPLOAD_SIZE_MB` | `50` | Upload size limit |
| `MULTIVERSE_MAX_RUNS` | `30` | Specifications per analysis |
| `RELIABILITY_WEIGHT_*` | `0.30 / 0.20 / 0.20 / 0.15 / 0.15` | Score weights (must sum to 1) |

The frontend reads one variable, `NEXT_PUBLIC_API_URL`, from `frontend/.env.local`.

---

## 11. Authentication

Two ways in, one kind of session. Both return the same signed bearer token, and every data endpoint only returns the
signed-in user's own datasets and analyses.

```mermaid
flowchart LR
    subgraph web["Browser"]
        form["Email and password form"]
        gbtn["Continue with Google"]
    end

    form -- "POST /auth/login or /register" --> svc["Auth service"]
    gbtn -- "Google ID token" --> gid["Google Identity Services"]
    gid -- "ID token" --> gbtn
    gbtn -- "POST /auth/google" --> svc
    svc -- "verify token" --> goog["Google tokeninfo"]
    svc --> tok(["Signed bearer token"])
    tok --> data["Protected data endpoints"]

    classDef step fill:#f5f3ff,stroke:#7c3aed,color:#1c1917;
    class svc,tok step;
```

| Method | Endpoint | Notes |
|---|---|---|
| Email and password | `POST /api/v1/auth/register`, `POST /api/v1/auth/login` | scrypt hashes, failed sign-ins throttled with `429` |
| Google | `POST /api/v1/auth/google` | Needs `GOOGLE_CLIENT_ID`. `GET /api/v1/auth/config` tells the UI whether to show the button. |
| Current user | `GET /api/v1/auth/me` | |

### Enabling Google sign-in

1. In [Google Cloud Console, Credentials](https://console.cloud.google.com/apis/credentials), create an **OAuth client ID** of type **Web application**.
2. Add `http://localhost:3000` (and your production origin) under **Authorized JavaScript origins**. No redirect URI is needed.
3. Put the client id in the backend `.env` and restart the API:
   ```bash
   GOOGLE_CLIENT_ID=1234567890-abc.apps.googleusercontent.com
   ```
4. Run `alembic upgrade head` once. Migration `0009` adds `users.google_sub`.

The frontend reads the client id from `/auth/config`, so it needs no extra setting. With `GOOGLE_CLIENT_ID` empty the Google
button is hidden. The backend verifies every token with Google and only accepts one that was issued to **your** client id,
by Google, for a **verified** email. A first Google sign-in creates an account. If a password account with the same
email already exists, the two are linked. Accounts created through Google have no usable password.

---

## 12. API overview

Interactive docs are at `http://localhost:8000/docs`. Every response carries an `X-Request-ID`, and errors share one
shape: `{"error": {"code", "message"}, "request_id"}`.

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/register`, `/auth/login`, `/auth/google`, `GET /auth/me`, `/auth/config` |
| Datasets | `POST /datasets/upload`, `GET /datasets`, `GET /datasets/{id}`, `/profile`, `/preview`, `DELETE` |
| Readiness | `GET /datasets/{id}/readiness`, `POST .../transformations`, `.../undo`, `.../reset` |
| Questions | `POST /datasets/{id}/ask`, `POST /datasets/{id}/queries`, `GET /queries/{id}` |
| Reliability | `POST /analyses`, `POST /analyses/{id}/run`, `GET .../status`, `.../report`, `.../specification-curve` |
| Health | `GET /health` (503 when the database is down) |

The full per-phase notes and request examples are in [docs/API_REFERENCE.md](docs/API_REFERENCE.md).

---

## 13. Testing and CI

```bash
make test            # backend (pytest) and frontend (tsc and vitest)
make eval            # regenerate the evaluation reports in docs/
```

The backend suite runs on in-memory SQLite, so it needs no database. GitHub Actions runs the same checks on every push
and pull request ([.github/workflows/ci.yml](.github/workflows/ci.yml)).

## 14. Further reading

| Document | Topic |
|---|---|
| [TESTING.md](TESTING.md) | Try the whole app end to end |
| [docs/API_REFERENCE.md](docs/API_REFERENCE.md) | Endpoints and design notes per phase |
| [frontend/README.md](frontend/README.md) | Frontend structure and API-contract workflow |
| [docs/RADA_Research_Paper.md](docs/RADA_Research_Paper.md) | The research behind the reliability score |
| [docs/EVALUATION.md](docs/EVALUATION.md) | Evaluation of the engines |
