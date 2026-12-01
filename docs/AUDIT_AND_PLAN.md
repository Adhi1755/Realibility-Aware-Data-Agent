# RADA — repository audit and implementation status

Audit date: 2026-10-09. Method: read every backend module, the chat frontend, migrations, tests and docs; ran the test suites.
Baseline before any change: **284 backend tests passed**, frontend 22 tests passed, `tsc --noEmit` clean.

## 1. Architecture and stack

FastAPI + async SQLAlchemy (PostgreSQL in production, SQLite in tests) + Alembic · pandas/numpy/scipy/statsmodels · Gemini / Anthropic / mock LLM behind
one `LLMClient` protocol · Next.js 16 + React 19 + TanStack Query + Tailwind 4 frontend (chat UI, conversations kept in `localStorage`).
Uploaded files live on disk (`storage/uploads`, random names); the DB stores metadata, profiles, analyses, runs, audits, reports.

## 2. Existing, working features (kept untouched)

* CSV/XLSX upload with size/extension/magic-byte checks, deterministic profiling, a documented quality score (weights in `profiling.QUALITY_WEIGHTS`).
* “Reliability workflow”: LLM plan → deterministic validation → statsmodels execution → 20–30 specification “multiverse” → audit (deterministic + optional LLM) → reliability score → report, provenance, reruns.
* Chat UI with progress, cancellation, report sections, history.

## 3. Gaps found (relative to the product plan)

| Area | Finding |
|---|---|
| Question coverage | Every question was forced into a correlation/regression plan. “Which channel had the highest revenue?”, counts, totals, trends, missing values, duplicates were **unanswerable**. |
| Provenance | Provenance existed only for the multiverse workflow. No dataset content hash, no per-answer lineage of columns/filters/row counts. |
| Verification | Checks audited *statistical* runs; nothing independently recomputed a number or compared prose with results. |
| Dataset versions | None: datasets are immutable single uploads; no drift/schema comparison. |
| Scenarios, hypotheses, cleaning | Not present. |
| Conversation context | Chat history is a UI list; no analytical context (filters, referents) is carried between questions. |
| Auth / isolation | Demo auth in `localStorage`; **backend has no authentication or per-user dataset isolation**. No rate limiting. |
| Profiling robustness | One junk cell turned a date column into text (all-cells regex gate). **Fixed in this change.** |

## 4. Security / reliability risks (status)

* No backend auth, no dataset isolation, no rate limiting — **open** (academic prototype; required before multi-user deployment).
* `.env` holds a real `GEMINI_API_KEY`; it is git-ignored, never sent to the frontend. The project folder is not a git repository — do not share/zip it with `.env`.
* LLM output is never executed: plans are Pydantic-validated data (existing planner and the new query interpreter). Cell text reaching an LLM prompt is truncated to one line/60 chars and only for low-cardinality categorical columns; no raw rows are sent.
* In-process background jobs and timed-out threads that cannot be killed (existing limitation; the query path adds `QUERY_TIMEOUT_SECONDS`).
* Data sent to the configured LLM provider: question + column names/types + small category lists. Not yet disclosed in the UI (open).

## 5. Implementation status by plan phase

| Phase | Status |
|---|---|
| 0 Audit | Done (this document). |
| 1 Reliability foundation | Partly: dataset content fingerprint (SHA-256) added; date-column inference hardened; ambiguous `dd/mm` dates flagged. Quality-score formula was already documented in code; not yet shown in the UI. |
| 2 Data Truth engine | **Done for the query engine**: versioned execution records persisted per answer, provenance graph generated from the record, reproducibility with three explicit modes. Not yet extended to multiverse analyses. |
| 3 Self-checking analyst | **Done for the query engine**: allowlisted plans, independent recomputation, invariants, prose-vs-result consistency check, honest statuses. |
| 4 What-If Decision Lab | Not started. |
| 5 Dataset Evolution / Drift Radar | Not started (fingerprints and `DatasetVersion`-ready execution records are the groundwork). |
| 6 Hypothesis & Evidence Lab | Not started. |
| 7 Reversible cleaning & quality contracts | Not started. |
| 8 Conversation context + workspace UI | Partial: answers render in the existing chat with evidence, verification, interactive provenance graph, rerun. Context carry-over (“compare it with Region B”) and the full multi-panel workspace/redesign are not built. |
| 9 Hardening & evaluation | Started: `scripts/evaluate_engine.py` → `docs/EVALUATION.md`. |

## 6. Recommended next steps (in order)

1. **Dataset versions + drift (Phase 5)** — add `dataset_collections`/`version_number`, schema diff, distribution comparison; reuse `content_sha256` and the rerun “different data” mode.
2. **Conversation context (Phase 8a)** — persist a context object (dataset version, active filters, last result entities) server-side; resolve “it/that region”, “now exclude X” by editing the previous *plan* (the plan schema already supports this).
3. **What-if (Phase 4)** — new allowlisted operation family with explicit classification (direct / assumption-based) and formulas in the record.
4. **Quality contracts + reversible cleaning (Phase 7)** — working copies as new files with a transformation log; the execution record already carries the fingerprint to prove which copy was used.
5. **Hypothesis lab (Phase 6)** — build on `correlation` + new tests with multiple-comparison correction.
6. Auth and per-user isolation before any shared deployment.
