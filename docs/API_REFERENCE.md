# RADA — API reference (phase by phase)

> Detailed endpoint and design notes per development phase. For the project overview, setup and architecture see the [main README](../README.md).

Upload CSV/XLSX files, fix data-quality problems with approved transformations, ask questions in plain language, and get answers
that are computed deterministically, independently re-checked, and — for effect questions — scored for how reliable the conclusion is
across many defensible analyses. Phases 1-8 below: datasets and profiling, AI planner, multiverse, auditor and reliability score,
workflow and report, verified query engine, data readiness, accounts.

> **Try it end to end:** see [TESTING.md](TESTING.md) (chat UI, sample Excel file, mock-LLM mode that needs no API key) and `frontend/README.md`.

**Stack:** FastAPI · SQLAlchemy 2 (async) · PostgreSQL (asyncpg) · Alembic · Pydantic v2 · Pandas/NumPy/openpyxl · pytest/httpx

## Setup

Requires Python 3.10+ (developed on 3.12) and PostgreSQL 13+.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt        # use requirements.txt for runtime only
cp .env.example .env                       # edit DB credentials if needed
createdb rada                              # or any DB matching your .env (user/password too)
alembic upgrade head                       # create tables
uvicorn app.main:app --reload
```

Docs: http://localhost:8000/docs · Health: http://localhost:8000/health

## Configuration (`.env`)

| Variable | Default | Notes |
|---|---|---|
| `DATABASE_URL` | – | Overrides the `POSTGRES_*` parts. `postgresql://` is auto-converted to `postgresql+asyncpg://` |
| `POSTGRES_USER/PASSWORD/HOST/PORT/DB` | rada/rada/localhost/5432/rada | |
| `UPLOAD_DIR` | `storage/uploads` | Uploaded files are stored here under random names |
| `MAX_UPLOAD_SIZE_MB` | 50 | Larger uploads get `413` |
| `LOG_LEVEL`, `LOG_JSON` | INFO, true | `LOG_JSON=false` for readable dev logs |

## Tests

```bash
pytest
```

Run `make test` for backend and frontend together. Tests use an isolated SQLite (aiosqlite) database and temp upload directory — no PostgreSQL needed.
Models use portable types (`Uuid`, `JSON` → `JSONB` on PostgreSQL), and the Alembic migration was
checked against real PostgreSQL (`alembic check` reports no drift).

## API

| Method | Path | Success | Errors |
|---|---|---|---|
| GET | `/health` | 200 (503 if DB down) | |
| POST | `/api/v1/datasets/upload` | 201 | 413 too large, 415 bad extension, 422 empty/invalid file |
| GET | `/api/v1/datasets?limit=50&offset=0` | 200 | 422 |
| GET | `/api/v1/datasets/{id}` | 200 | 404 |
| GET | `/api/v1/datasets/{id}/profile` | 200 | 404 |
| DELETE | `/api/v1/datasets/{id}` | 204 | 404 |

All errors use `{"error": {"code", "message", "details?"}, "request_id"}`. Every response carries `X-Request-ID`.

```bash
curl -F "file=@data.csv" http://localhost:8000/api/v1/datasets/upload
curl http://localhost:8000/api/v1/datasets
curl http://localhost:8000/api/v1/datasets/<id>
curl http://localhost:8000/api/v1/datasets/<id>/profile
curl -X DELETE http://localhost:8000/api/v1/datasets/<id>
```

## Phase 2: AI Analyst & Analysis Planner

```
question + dataset schema/profile → LLM planner (forced tool call) → AnalysisPlan (Pydantic)
  → deterministic plan validation (columns exist, types fit method) → statistical executor → AnalysisResult → PostgreSQL
```

**Rule: the LLM plans, Python executes.** The LLM only returns JSON for the `submit_analysis_plan` tool;
it never sees raw rows and nothing it returns is evaluated. Column names are used only as dict keys
(no formula strings), and `app/services/analysis_executor.py` (`execute_analysis(df, plan)`) is a pure,
deterministic function that Phase 3 can call repeatedly.

Set `GEMINI_API_KEY` in `.env` (without a key for the chosen provider `POST /api/v1/analyses` returns 503), then `alembic upgrade head`.

| Method | Path | Success | Errors |
|---|---|---|---|
| POST | `/api/v1/analyses` `{dataset_id, question}` | 201 | 404 dataset, 422 invalid plan / data cannot support analysis, 502 LLM failure, 503 no API key |
| GET | `/api/v1/analyses/{id}` | 200 | 404 |
| GET | `/api/v1/datasets/{id}/analyses?limit&offset` | 200 | 404 |

Supported methods: `pearson_correlation`, `spearman_correlation` (one numeric predictor),
`simple_linear_regression`, `multiple_linear_regression` (OLS via statsmodels; numeric/boolean predictors,
numeric/boolean/categorical covariates ≤10 levels, dummy-coded). Missing rows are dropped listwise and reported.
The effect reported is for the first predictor (`primary_predictor`); all coefficients are in `coefficients`.
Correlation CIs use Fisher z (Spearman: Bonett–Wright SE).

If the plan is invalid the planner gets one repair attempt (`PLANNER_MAX_ATTEMPTS`) with the problems fed back.
Failed analyses are still stored (`status=failed`, `error_code`, `error_message`) and the error response
contains `error.analysis_id`.

```bash
curl -X POST localhost:8000/api/v1/analyses -H 'Content-Type: application/json' \
  -d '{"dataset_id": "<dataset-id>", "question": "Does advertising expenditure significantly affect sales?"}'
curl localhost:8000/api/v1/analyses/<analysis-id>
curl localhost:8000/api/v1/datasets/<dataset-id>/analyses
```

## Phase 3: Multiverse Analysis Engine

```
AnalysisPlan (LLM, validated) → SpecificationGenerator → SpecificationValidator
  → AnalysisRun rows (queued) → MultiverseRunner (bounded concurrency) → execute_analysis (Phase 2) → AnalysisRun results
```

The LLM never invents specifications. The backend defines the allowed variations
(`app/services/specification_generator.py`), validates every specification (columns, types, method
compatibility, only allowed covariates), de-duplicates by canonical hash and caps the count.
All statistics go through the single Phase 2 `execute_analysis`, which gained `ExecutionOptions`
(outlier strategy, standard-error type) – there is no second implementation.

| Variation | Values |
|---|---|
| covariate sets | every subset (size ≤ `max_covariate_set_size`, default 3) of the plan's covariates + `candidate_covariates`; the plan's own set is always kept |
| outlier handling | `none`, `iqr_filter`, `winsorize` (default); `zscore_filter` opt-in. Binary/categorical columns are never trimmed |
| standard errors | `classical`, `HC3` (default); `HC0`-`HC2` opt-in. Regression only |
| correlation plans | Pearson and Spearman × outlier strategies |

Limits: `max_runs` default 30 (`MULTIVERSE_MAX_RUNS`, hard cap 200), `min_runs` default 4 (a request that
cannot reach it gets 422). If more candidates exist than `max_runs`, specifications are ordered by distance
from the plan's own choices (baseline = run 0) and the closest are kept – deterministic, reported in `generation`.

| Method | Path | Notes |
|---|---|---|
| POST | `/api/v1/analyses/{id}/multiverse` | body optional. 202 (runs in background) or 200 with `"wait": true`. 409 if running / already has runs (`"replace": true` regenerates) / primary analysis not completed |
| POST | `/api/v1/analyses/{id}/multiverse/cancel` | queued runs become `failed` with `error_code=cancelled`; in-flight runs finish |
| GET | `/api/v1/analyses/{id}/runs?status&limit&offset` | |
| GET | `/api/v1/analyses/{id}/status` | per-status counts, progress |
| GET | `/api/v1/runs/{run_id}` | |

Execution: runs execute in a bounded thread pool (`MULTIVERSE_MAX_CONCURRENCY`) with a per-run timeout
(`MULTIVERSE_RUN_TIMEOUT_SECONDS`; a timed-out worker thread cannot be killed, its result is discarded).
A failing run is stored as `failed` with `error_code/error_message/error_details` and never stops the others.
Job state lives only in PostgreSQL, so `RunDispatcher` (`app/services/dispatcher.py`) is the single seam to
swap the in-process asyncio dispatcher for a task queue later. On startup, multiverses left `running` by a
previous process are marked failed (`interrupted`).

```bash
curl -X POST localhost:8000/api/v1/analyses/<analysis-id>/multiverse -H 'Content-Type: application/json' -d '{}'
curl localhost:8000/api/v1/analyses/<analysis-id>/status
curl "localhost:8000/api/v1/analyses/<analysis-id>/runs?status=completed"
```

## Phase 4: Auditor, Reliability Engine, Sensitivity

```
runs → deterministic checks → reproducibility re-run → (if still passing) LLM methodological review
     → AuditResult (PASS / PASS_WITH_WARNING / FAIL) → AUDITED / REJECTED
     → reliability report · sensitivity analysis · specification curve   (all pure functions over valid runs)
```

**Auditor.** Deterministic checks (dataset exists, variables exist, types compatible, execution succeeded, result
present, p-value in [0,1], finite effect, valid sample size, valid confidence interval, internally consistent
flags) and a reproducibility re-run decide hard failures. The LLM review (appropriateness, variable usage,
statistical reasoning, warnings; forced structured output) can only make a verdict *stricter*:
`final = worst(deterministic, llm)`. Runs that fail deterministically never reach the LLM. If the LLM is
unavailable the run keeps its deterministic verdict and is flagged (`llm_status=unavailable`).
Execution failures stay `failed`; executed-but-failed-audit runs become `rejected`; the rest `audited`.
Use `AUDITOR_LLM_MODEL` to audit with a different model than the planner.

**Reliability score** (prototype metric, *not scientifically validated*; tested on synthetic data with known truth in [docs/RELIABILITY_EVALUATION.md](docs/RELIABILITY_EVALUATION.md), `python scripts/evaluate_reliability.py`):

```
score = 0.30·C + 0.20·S + 0.20·E + 0.15·A + 0.15·Q      (each component 0-100, weights configurable, sum to 1)
C = share of VALID runs with the dominant conclusion (positive / negative / insignificant; ties -> insignificant)
S = share of VALID runs on the majority side of "significant at alpha"
E = 100·max(0, 1 − D/2),  D = std(effect estimates) / max(|median estimate|, median standard error implied by the CIs)
A = (PASS + PASS_WITH_WARNING) / ALL runs · 100
Q = dataset data-quality score
```
VALID = executed + result + audit PASS/PASS_WITH_WARNING. With no valid runs the score is 0.
Classes (on the 2-decimal score): ≥90 VERY_HIGH, ≥75 HIGH, ≥60 MODERATE, ≥40 LOW, else VERY_LOW.
Weights come from `RELIABILITY_WEIGHT_*` or per-request `w_*` query parameters.

| Method | Path |
|---|---|
| POST | `/api/v1/analyses/{id}/audit` (body optional: `llm_review`, `reproducibility`; re-auditing replaces) |
| GET | `/api/v1/analyses/{id}/audits?verdict=` · `/api/v1/runs/{run_id}/audit` |
| GET | `/api/v1/analyses/{id}/reliability` · `/sensitivity` · `/specification-curve` |

Typical flow: upload → `POST /analyses` → `POST /analyses/{id}/multiverse` (`wait: true`) → `POST /analyses/{id}/audit`
→ `GET /analyses/{id}/reliability`. The audit call runs synchronously (one LLM call per run, `AUDIT_LLM_CONCURRENCY`).

## Phase 5: complete workflow & production API layer

```
POST /analyses {plan_now:false} → POST /analyses/{id}/run → (background job)
  planning → primary_analysis → generating_specifications → running_multiverse → auditing → calculating_reliability → completed
  (failed / cancelled possible at any step)   GET /analyses/{id}/status → GET /analyses/{id}/report
```

* `WorkflowOrchestrator` (`app/services/orchestrator.py`) only sequences the existing services (AnalysisService,
  MultiverseService, AuditService, ReliabilityService) and records state in `analysis_jobs`; route handlers just call
  `WorkflowService`. Steps whose output already exists (plan, primary result) are `skipped`.
* `InProcessWorkflowDispatcher` runs jobs as asyncio tasks. `WorkflowDispatcher` is the seam for a task queue; job state,
  cancellation and progress live in PostgreSQL.
* `GET /status` = Phase 3 multiverse counts plus `workflow_state`, `steps[]`, `overall_progress` (0-1), error and `report_available`.
* `GET /report` returns the **stored, unified** `FinalReport` (headline, reliability, supporting runs, audit overview,
  sensitivity, specification curve, reproducibility metadata). The frontend computes nothing.
* `GET /provenance`: dataset (+SHA-256), profile, question, plan, primary result, specifications, runs, audits, reliability
  calculation, jobs, environment, links.
* `POST /rerun` re-executes with the stored plan, configuration and seed and stores a `comparison`
  (`reproduced`, max effect difference, score delta). `reuse_plan:false` asks the LLM planner again.
* Each job stores versions (Python + libraries), non-secret settings, dataset hash, plan hash, specification-set hash, seed, request id.
  The pipeline is deterministic; the seed is recorded for future stochastic methods. LLM calls are the only non-deterministic parts.
* Platform: `X-Request-ID`/`X-Correlation-ID` (also stored on jobs and in background logs), CORS (`CORS_ORIGINS`), uniform error
  shape, pagination (`items,total,limit,offset`), `/health`, `/health/live`, `/health/ready`, OpenAPI at `/docs` and `/openapi.json`
  with stable operation ids (`workflow_run_workflow`, `reports_get_report`, ...).

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` / `POSTGRES_*` | rada@localhost:5432/rada | PostgreSQL (asyncpg) |
| `LLM_PROVIDER` | gemini | `gemini` · `anthropic` · `mock` (deterministic stand-in for demos, no key) |
| `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_THINKING_LEVEL` | -, gemini-3.5-flash-lite, low | Gemini provider (Interactions API, structured JSON output, `store=False`) |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | -, claude-sonnet-5-5 | Only when `LLM_PROVIDER=anthropic` |
| `LLM_REQUESTS_PER_MINUTE`, `LLM_MAX_RETRIES` | unset, 6 | Throttle for rate-limited keys; retries on 429/5xx |
| `LLM_MODEL`, `AUDITOR_LLM_MODEL` | provider default, = planner | Optional overrides of the planner / auditor model |
| `MULTIVERSE_MAX_RUNS`, `MULTIVERSE_MIN_RUNS` | 30, 4 | Run limits |
| `MULTIVERSE_MAX_CONCURRENCY`, `MULTIVERSE_RUN_TIMEOUT_SECONDS` | 4, 30 | Execution limits |
| `AUDIT_LLM_CONCURRENCY`, `AUDIT_LLM_MAX_REVIEWS` | 5, unset | Parallel audit LLM calls; optional cap on LLM reviews per audit |
| `RELIABILITY_WEIGHT_*`, `RELIABILITY_EFFECT_DISPERSION_CAP` | .30/.20/.20/.15/.15, 2 | Score formula |
| `WORKFLOW_DEFAULT_SEED`, `WORKFLOW_POLL_INTERVAL_SECONDS` | 42, 0.25 | Workflow |
| `CORS_ORIGINS` | http://localhost:3000 | Comma-separated allowed origins |
| `UPLOAD_DIR`, `MAX_UPLOAD_SIZE_MB` | storage/uploads, 50 | Uploads |
| `LOG_LEVEL`, `LOG_JSON` | INFO, true | Logging |

### Known limitations

* Background jobs are in-process: a restart marks active jobs `failed (interrupted)`; running several API workers needs a
  task-queue dispatcher (one process owns a job). Only sign-in is rate limited.
* Statistical scope: Pearson/Spearman, simple/multiple OLS only; covariates are chosen by the plan (+ explicit candidates).
* A timed-out run's thread cannot be killed. The audit is one synchronous step (progress jumps at its end).
* LLM-dependent steps (planning, methodological review) are not reproducible bit-for-bit; deterministic parts are.
* The reliability score is a prototype metric and is not scientifically validated.
* Uploaded datasets are immutable; there is no dataset versioning. Deleting a dataset also deletes its analyses and reports, and is refused (409) while a workflow is still running on it.

## Phase 6: Verified Query Engine (evidence-backed answers)

Descriptive questions ("Which channel had the highest revenue?", "total revenue excluding Email", "revenue by month",
"how many missing values?", "is revenue correlated with orders?") no longer go through the regression pipeline. They go through an
engine where **the AI interprets, Python computes, a second implementation verifies, the UI explains**:

```
question → interpreter (LLM, or built-in rules as a recorded fallback) → QueryPlan (closed Pydantic schema)
  → validator (columns, types, operators, unexpected parameters) → pandas executor
  → independent verifier (pure-Python recomputation + invariants) → deterministic narration
  → consistency check (prose figures/names/directions must exist in the result) → ExecutionRecord (stored)
```

* Operations (allowlist): `dataset_info`, `aggregate`, `group_aggregate` (+ share of total), `time_aggregate`, `missing_values`, `duplicates`,
  `distribution`, `correlation` (Pearson/Spearman), and `compare_group` (the “why”: how one group differs from all others on every other column — Welch t / Cohen's d for numbers, two-proportion z / Cohen's h for category shares, Holm-adjusted across all factors tested, identifiers skipped; associations, never causes). `group_aggregate` accepts `min_group_size` so a group of one cannot win a ranking of averages. Filters: eq/ne/gt/gte/lt/lte/in/not_in/is_null/not_null/contains.
  No code, formulas or SQL from a model is ever evaluated. Code: `app/engine/`.
* Declared policies (shown to the user): missing = null/blank; non-numeric text in a numeric column is excluded and counted as invalid; comparison
  filters never match missing values; text filters are case-insensitive, grouping is case-sensitive; correlation uses pairwise deletion.
* Statuses (never a made-up confidence score): `verified`, `verified_with_limitations` (rows excluded as missing/invalid), `statistical_evidence`,
  `insufficient_evidence`, `unsupported`, `verification_failed` (numbers withheld). “Verified” means every check passed, not merely that code ran.
* “Where is X highest and why?”: the ranking is answered first (places ranked by the average for rating/level-type columns, groups under 5 rows excluded), then `followups` carries a verified `compare_group` of the winner against the rest. Misspelt column names (“price rage”) are matched. Other “why” questions and effect/significance questions return `route: "inferential"` and still use the reliability workflow (the chat does this automatically).
* The record stores: question, interpreter (+ fallback reason), dataset id + SHA-256 fingerprint, plan, columns+types, ordered steps with row counts,
  accounting (`total = used + excluded`, by reason), method + formula + assumptions + policies, result, every check, explanation, engine/library versions.
* Reproducibility: `POST /queries/{id}/rerun` → `reproduction` (same fingerprint; compares result digests), `rerun_on_different_data`
  (different fingerprint or `against_dataset_id`; explicitly *not* a reproduction) or `not_reproducible` (source file gone; the record stays readable).

| Method | Path | Notes |
|---|---|---|
| POST | `/api/v1/datasets/{id}/ask` `{question}` | `route`: `query` · `inferential` · `clarify`; 504 if `QUERY_TIMEOUT_SECONDS` is exceeded |
| POST | `/api/v1/datasets/{id}/queries` `{plan, question?}` | run an explicit plan; invalid plans are recorded as `unsupported` with exact issues |
| GET | `/api/v1/datasets/{id}/queries` · `/api/v1/queries/{id}` · `/api/v1/queries/{id}/graph` | list / record / provenance graph (nodes+edges built from the record) |
| POST | `/api/v1/queries/{id}/rerun` `{against_dataset_id?}` | see modes above |

Run `alembic upgrade head` (migration `0006` adds `datasets.content_sha256` and `query_executions`). Datasets uploaded earlier get their fingerprint on first use.
Data sent to the configured LLM provider for interpretation: the question, column names/types and small category lists (≤40 values, 60 chars) — never rows.
Evaluation with measured numbers and limitations: [docs/EVALUATION.md](docs/EVALUATION.md) (`python scripts/evaluate_engine.py`). Audit and roadmap: [docs/AUDIT_AND_PLAN.md](docs/AUDIT_AND_PLAN.md).

Known limitations: the engine reads the dataset file per query (no cache); `dd/mm` vs `mm/dd` dates are read month-first and flagged; the LLM interpreter's accuracy is
unmeasured; verification parses common date formats and boolean tokens independently but falls back to the executor's pandas parser for rarer formats; no rate limiting beyond sign-in (see the audit).

## Phase 7: Data readiness (profile → recommend → approve → transform → validate → analyse)

A user-controlled pipeline that runs before analysis. The original upload is never modified; the **working dataset** is the original file
with the user's approved transformations replayed in order (`datasets.working_specs`, history in `dataset_transformations`).
Every analysis path (statistical workflow, multiverse, audit, verified query engine, previews) now loads the working dataset through
`app/readiness/working.py`; with no transformations it is byte-for-byte the previous behaviour.

* **Cells** are classified as null / empty / whitespace-only / *marker-like* (`NA`, `N/A`, `null`, `unknown`, `-` ...) / value. Markers are reported, never silently assumed missing.
* **Type inference** (`app/readiness/infer.py`) keeps storage type, value-based type, semantic type and the user's choice separate. Confidence rules are explicit:
  numeric text — HIGH only if every value parses in plain format, no markers, no precision risk, not an identifier/ordinal; MEDIUM for thousands/currency/percent formats, markers, ≥95 % parse, possible ordinal ratings, integers > 2⁵³; LOW for 50–95 % parse.
  Dates — HIGH if exactly one supported format parses everything; ambiguous `dd/mm` vs `mm/dd` is MEDIUM and **requires the user to choose**. Booleans — HIGH for true/false, MEDIUM for yes/no, y/n, t/f, on/off, and 1/0 only with a flag-like column name.
  Identifiers (name tokens such as `id`, `code`, `zip`, `phone`, or leading zeros) are never converted to numbers; lost leading zeros are restored from the raw text (lossless, HIGH).
* **Allowlisted transformations** (no code from a model is ever run): convert to number / date / yes-no / text, treat marker strings as missing, merge category labels, drop duplicates / rows with missing / columns, impute (mean, median, mode, constant), treat outliers (IQR or z-score; clip or drop).
  Failed conversions are **blocked** unless the user chooses “set failed values to missing” *and* approves it; destructive operations need `approved: true`. This is enforced on the backend.
* **Readiness** (`passed` / `needs_review` / `blocked`) is separate from the existing quality score and depends on the intended analysis (EDA, correlation, regression, classification, time series). Missing values and outliers alone never block. The workflow gate (`DataNotReadyError`, 422 `data_not_ready`) stops an analysis whose target is missing or not numeric, with too few complete rows, etc., and says exactly what to fix.
* Analyses record the working-dataset version (`working_dataset.fingerprint` and the specs) in their reproducibility metadata so results stay comparable.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/datasets/{id}/readiness?task_type&target&predictors&time_column` | overview, per-column profile + recommendations, issues, readiness, history |
| POST | `.../readiness/rerun` | re-profile and refresh the stored profile / quality score |
| GET | `.../readiness/rows?view=working\|original&page&page_size` | paged rows with null/empty/whitespace/marker flags |
| GET | `.../readiness/inspect?kind=duplicates\|outliers&column&method` | inspect flagged rows |
| POST | `.../readiness/transformations/preview` | dry run: counts, blocking reasons, before/after sample |
| POST | `.../readiness/transformations` | apply one approved transformation (201; 422 `transformation_blocked`) |
| POST | `.../readiness/transformations/apply-safe` | apply every high-confidence, lossless conversion |
| POST | `.../readiness/transformations/undo` · `.../readiness/reset` | undo the last step / return to the original upload |
| POST | `.../readiness/decisions` | ignore a recommendation, keep the original type, or clear |
| GET | `.../readiness/history` · `.../readiness/research-record` | audit trail · detected issues, user decisions, conversion success rates, before/after quality |

Run `alembic upgrade head` (migration `0007`). `READINESS_MAX_ROWS` (default 1,000,000) makes oversized datasets fail with a clear 413 instead of being truncated.
UI: chat header **Data readiness** button (and the card under the dataset message) opens the workspace: Overview · Columns · Data · Issues · History, with a previewed, approved
change dialog. Evaluation on synthetic data with injected issues: [docs/READINESS_EVALUATION.md](docs/READINESS_EVALUATION.md) (`python scripts/evaluate_readiness.py`).
Known limitations: rule-based confidence is not a calibrated probability; no domain-rule constraints editor (negative values etc. are not judged invalid without explicit rules); time-zone-aware timestamps are not converted;
each request replays the transformations from the file (no cache); classification / time-series readiness checks exist but there is no such analysis in RADA yet.

## Phase 8: Accounts and per-user isolation

Local accounts with bearer tokens. Every data route requires `Authorization: Bearer <token>`; a dataset, and everything derived from it
(analyses, runs, audits, reports, queries, readiness), is visible only to the account that uploaded it. Someone else's id answers `404`
(the same as a missing one), so ids cannot be probed. Health probes and `/auth/*` are public.

| Method | Path | Notes |
|---|---|---|
| POST | `/api/v1/auth/register` `{email, password≥8, name?}` | 201 + token; 409 if the email exists. The first account adopts datasets uploaded before accounts existed |
| POST | `/api/v1/auth/login` `{email, password}` | 200 + token; wrong email and wrong password give the same 401; repeated failures (per client + email) → 429 |
| GET | `/api/v1/auth/me` | the signed-in account |

* Passwords: scrypt (N=2^14, r=8, p=1), random 16-byte salt, constant-time comparison. Tokens: compact HS256 JWT (`sub`, `iat`, `exp`), 12 h by default.
* `AUTH_SECRET_KEY` signs tokens and **must be set when `APP_ENV` is not `development`** (startup fails otherwise). In development a random key is
  created once in `storage/.auth_secret` (git-ignored, mode 0600). `AUTH_TOKEN_TTL_MINUTES`, `AUTH_LOGIN_MAX_ATTEMPTS` (8), `AUTH_LOGIN_WINDOW_SECONDS` (300) tune it.
* Run `alembic upgrade head` (migration `0008` adds `users` and `datasets.owner_id`).
* Limits: no email verification or password reset, tokens cannot be revoked before they expire (log-out is client-side), and the login throttle is in-process (one API worker).

## Layout

```
app/
  main.py                      app factory: CORS, request/correlation ids, OpenAPI, lifespan recovery
  api/        deps.py health.py v1/{router,datasets,analyses,workflow,runs}.py     (thin handlers)
  core/       config.py logging.py exceptions.py
  db/         base.py session.py
  models/     dataset, dataset_profile, analysis (Analysis, AnalysisRun, AuditResult, AnalysisJob, ReliabilityReportRecord)
  schemas/    dataset profile analysis specification multiverse audit reliability workflow report common
  services/   Phase 1  file_storage dataset_loader profiling dataset_service
              Phase 2  llm analysis_planner analysis_validator analysis_executor analysis_service
              Phase 3  specification_generator specification_validator run_execution multiverse_runner dispatcher multiverse_service
              Phase 4  audit_checks auditor audit_service run_records reliability sensitivity specification_curve reliability_service
              Phase 5  orchestrator workflow_service workflow_progress report_builder reproducibility provenance_service
              Phase 6  query_service  +  app/engine/ (plan validator executor verifier explain provenance intent pipeline)
alembic/versions/              0001 datasets · 0002 analyses · 0003 runs · 0004 audits · 0005 jobs + reports · 0006 query executions · 0007 data readiness · 0008 users
tests/        unit/ (pure engines) · api/ (integration, platform, end-to-end)
```
