# RADA — Final Review Readiness Plan

Written Wed 11 Nov 2026 for a review on Fri 13 Nov. About 2 working days. Everything below was checked against the code in `/Users/adithyan/RADAA`.

## 0. Current state (verified today)

| Check | Result |
|---|---|
| Backend tests | **470 passed** in 19.7 s |
| Frontend tests / `tsc --noEmit` | **44 passed**, typecheck clean |
| Feature depth | 7 phases: upload/profile, planner, multiverse, audit + reliability, workflow/report, verified query engine, data readiness |
| Measured evaluation | 2 reports (`EVALUATION.md`, `READINESS_EVALUATION.md`), all synthetic |
| Docs | README, TESTING, AUDIT, 2 evals, research draft, 4 PDFs |

The engineering is strong. The weaknesses are the things a reviewer will ask about first.

## 1. Gaps a reviewer will find (ranked by risk)

| # | Gap | Evidence in repo | Risk |
|---|---|---|---|
| G1 | **The headline metric (reliability score) is unvalidated.** Weights 0.30/0.20/0.20/0.15/0.15 and cap 2.0 are guesses; the code and docs say "not scientifically validated". | `app/services/reliability.py`, README | **Highest.** It is the project's name and core claim |
| G2 | **No authentication or per-user isolation on the backend.** The sign-in is a client-side `localStorage` demo. Anyone who can reach the API can read every dataset. | `frontend/src/lib/auth/auth.ts`, no `Depends(auth)` in `app/api` | High |
| G3 | **No comparison with a baseline** (a plain LLM data analyst) and **no real datasets**. Everything is author-made synthetic data. | `EVALUATION.md` limitations | High |
| G4 | **LLM path never measured.** Only the rule fallback was tested (27 author questions). | `EVALUATION.md` | High, since the product is LLM-driven |
| G5 | **Not a git repo, no CI, no Docker.** No history to show, no one-command run. A real API key sits in `.env`, and `storage/uploads` holds 23 uploaded files (21 MB). | `git` absent, no Dockerfile / `.github` | Medium-high (demo reliability, hygiene) |
| G6 | **Live-demo fragility.** One analysis makes ~31 LLM calls; free-tier Gemini keys rate-limit (15/min, sometimes 20/day). A stall during the review is the most likely failure. | `TESTING.md` | High on the day |
| G7 | **Doc inconsistencies.** README title still says "Phase 1"; `FORMULA` string says `100 x (...)` though components are already 0-100; test counts quoted from docs. | `README.md`, `reliability.py:35` | Low effort, looks careless if missed |
| G8 | Verifier and executor share date parsing and boolean tokens; in-process jobs; no rate limiting. | `EVALUATION.md`, README limitations | Medium (already disclosed) |

## 2. Plan

### P0 — must finish before Friday

**P0-1. Validate the reliability score (G1). ~4-5 h. Biggest payoff.**
Create `scripts/evaluate_reliability.py` (no LLM needed; call `execute_analysis`, the generator, and `compute_reliability` directly with synthetic data).
- Scenarios, ~30 seeded datasets each: (a) true effect large, clean; (b) true effect zero (null); (c) small effect with n small; (d) effect driven by 3 outliers; (e) effect appears only after adding one covariate (confounded/fragile); (f) heteroskedastic data where classical vs HC3 flips significance.
- Record per dataset: score, class, C/S/E/A/Q, conclusion flips.
- Report: mean±SD score per scenario; ROC/AUC of "score < threshold" for flagging fragile (d, e, f) vs robust (a, b with consistent null); Spearman correlation between score and a ground-truth fragility label.
- **Weight sensitivity:** sweep the five weights on a grid (or 200 random Dirichlet draws) and show how class assignment and AUC change. Also compare "equal weights" and "C only" as ablations (does each component add anything?). Report honestly if some component is redundant.
- Output `docs/RELIABILITY_EVALUATION.md` the same way the other two reports are generated. Add a short test that the script's synthetic generators are deterministic.
- Success criterion for the slide: "On N=… synthetic datasets with known fragility, score AUC = …; ablations show …". If the result is weak, report it as a finding and state what you would change; do not hide it.

**P0-2. Make the demo bulletproof (G6). ~2 h.**
- Run the full sample-data flow now with real Gemini and with `LLM_PROVIDER=mock`; time both.
- Pre-warm: run the 3-4 demo questions once and keep the stored reports so you can open them instantly via history.
- Set `LLM_REQUESTS_PER_MINUTE=12` and `AUDIT_LLM_MAX_REVIEWS=10` for the live run (documented in TESTING.md).
- Record a **screen-capture video** of the whole flow (upload, readiness fix, descriptive question, "why", inferential question, report, rerun) as a backup, plus screenshots for the paper (also closes research-draft TODO §7.5).
- Write a one-page demo script with exact questions and the expected numbers.

**P0-3. Backend authentication + per-user isolation (G2). ~4 h; if short on time, do the fallback.**
- Add `users` table (email, password hash via `argon2`/`bcrypt`), `POST /auth/register`, `POST /auth/login` returning a signed JWT, a `get_current_user` dependency, and `owner_id` on `datasets`. Filter every dataset-derived route (analyses, queries, readiness) through the owner. New Alembic migration `0008`.
- Replace frontend `auth.ts` with calls to these endpoints; send `Authorization: Bearer`.
- Add `slowapi` (or a small middleware) rate limit on upload and LLM routes.
- Tests: user A cannot read user B's dataset (404), unauthenticated gets 401.
- **Fallback if time runs out:** a single `API_KEY` env var checked by one dependency on all `/api/v1` routes, plus say clearly "multi-user isolation is future work". An honest limitation beats a half-working auth.

**P0-4. Repository hygiene (G5, G7). ~1.5 h.**
- `git init`, confirm `.env` and `storage/uploads/*` are ignored, first commit, then a few meaningful commits (so history exists). **Rotate the Gemini key**, because it has sat in a plain file in a folder that was not under version control and is likely in zips/backups.
- Delete the 23 stray files in `storage/uploads/` (check none are needed for the demo) and the 426 MB `.venv` / `node_modules` from any zip you submit.
- Fix README title/phase text, fix the `FORMULA` string (use `Σ wᵢ·componentᵢ`, components on 0-100), refresh test counts after a fresh run.
- Add `docker-compose.yml` (postgres + backend + frontend) and a `Makefile` with `make setup`, `make test`, `make eval`, `make run`. A reviewer running one command is a strong signal.
- Add a GitHub Actions workflow: backend `pytest`, frontend `tsc` + `vitest`. Even a green badge helps.

**P0-5. Measure the LLM interpreter and add a baseline (G3, G4). ~4 h.** Do after P0-1.
- Build `tests/benchmarks/questions.json`: 60-100 questions over 3 schemas (use the sample marketing data plus 2 public tabular datasets, e.g. Titanic and a housing dataset), each with a hand-written gold answer computed independently in pandas.
- Script `scripts/evaluate_llm.py` runs three systems on the same questions: **(A) RADA** (LLM interpreter + engine), **(B) rule-only**, **(C) naive baseline**: the same Gemini model asked to answer from the data summary/ write pandas code with no verifier (a ~30-line wrapper; execute the pandas in a restricted subprocess only inside the benchmark).
- Metrics: correct answer rate, **silent wrong answer rate** (wrong but confidently presented; for RADA, wrong but `verified`), refusal/clarification rate, `verification_failed` catch rate on faulty answers.
- Cap at what the rate limit allows (use `LLM_REQUESTS_PER_MINUTE`); run in the background overnight Wed→Thu. Report n and CIs. Do not claim superiority without this table.

**P0-6. Real-data readiness run. ~1.5 h.**
Run the readiness profiler on 3 public CSVs (Titanic, Adult/Census, a messy Kaggle file). Report how many columns got recommendations, how many the author agrees with (manual labels on a sample), and any false alarms. This answers "does it work outside your synthetic data".

### P1 — if time remains

- **Independent date parsing in the verifier** (G8): write a small pure-Python parser for the supported formats so the verifier no longer shares executor code; add the fault-injection test.
- **Dataset deletion guard** (README limitation): refuse to delete datasets with analyses, or cascade with confirmation.
- **Coverage report:** `pytest --cov=app` and put the number in the paper; target explaining untested modules.
- **Frontend lint/ARIA pass:** run Lighthouse on the chat page; fix obvious accessibility items.
- **Load check:** one run with 100k rows through the reliability workflow to report end-to-end latency (only query engine and profiling are timed so far).
- **Error-path demo:** show a blocked `data_not_ready` analysis and a `verification_failed` answer on purpose; reviewers like seeing the system refuse.

### P2 — mention as future work, do not start

Dataset versioning/drift radar, What-If lab, hypothesis lab with multiplicity control, conversation context carry-over, a real task queue (Celery/RQ) to replace in-process jobs, classification/time-series analyses.

## 3. Schedule

| When | Work |
|---|---|
| **Wed evening (≈3 h)** | P0-4 hygiene + rotate key + git; start P0-1 script (scenario generators) ; kick off P0-5 benchmark question file |
| **Wed night** | Run P0-5 benchmark in background (rate-limited) |
| **Thu morning (≈4 h)** | Finish P0-1, generate `RELIABILITY_EVALUATION.md`; P0-3 auth (or fallback) |
| **Thu afternoon (≈4 h)** | P0-6 real-data run; collect P0-5 results; P0-2 record demo video + screenshots; docker-compose |
| **Thu evening** | Update research paper draft with new tables; slides; rehearse once end to end with a timer |
| **Fri morning** | Fresh clone + `docker compose up` test, run `pytest`/`vitest`, mock-mode fallback check, final rehearsal. **No new features after Thursday night.** |

If you can only do three things: **P0-1 (validate the score), P0-2 (bulletproof demo), P0-4 (repo hygiene + key rotation)**.

## 4. What to present (suggested 10-12 minute structure)

1. Problem: three failure modes of LLM analysts (one slide, concrete example: "0123" becomes 123, silent wrong answer).
2. Trust contract: LLM interprets / Python computes / verifier checks / UI explains (architecture figure `docs/RADA_Backend_Architecture.png`).
3. Live demo (6 min): upload → readiness fix → verified answer with Verification tab → "why" → effect question → reliability report + specification curve → rerun reproduces.
4. Evidence: Tables 1-5 plus the new reliability and baseline tables; show the 50.9% → 100% verifier-coverage story (the most persuasive honest result).
5. Limitations and future work (shows maturity; use the lists in README).

## 5. Likely reviewer questions — have answers ready

| Question | Answer / where |
|---|---|
| How do you know the reliability score means anything? | P0-1 results; admit it is a heuristic and show ablations |
| Why those weights? | Design choice; sensitivity sweep shows … |
| What if the LLM picks a wrong plan? | Validator rejects invalid plans (14/14); a *valid but wrong* plan is the residual risk; measured in P0-5 |
| What does the verifier miss? | Shared date/boolean parsing; consistently wrong definitions (disclosed); P1 fix |
| Is this better than ChatGPT? | Only claim what P0-5 measured |
| Security? | No code execution from model output, no rows sent to provider, upload checks; auth per P0-3 |
| Does it scale? | Timings in Tables 2 and 5; in-process jobs are a stated limitation |
| Why not just use SQL/pandas by the LLM? | Silent wrong aggregates; allowlist + independent recomputation removes that class |
