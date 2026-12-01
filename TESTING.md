# Testing RADA end to end (chat UI)

Flow: **Landing → Sign in / Create account → Chat → upload dataset → preview → ask questions → full RADA analysis inside the chat.**

## 0. One-time setup

```bash
# backend (Python 3.10+; PostgreSQL 13+ running)
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
createdb rada                      # user/password from .env (defaults: rada / rada)
cp .env.example .env
alembic upgrade head

# frontend (Node 20+)
cd frontend && cp .env.example .env.local && npm install && cd ..
```

## 1. Choose how the AI parts run

| Provider | When | Set in `.env` |
|---|---|---|
| **Gemini** (default) | Real planning + methodological audit | `LLM_PROVIDER=gemini`, `GEMINI_API_KEY=...` (key from https://aistudio.google.com/apikey), optional `GEMINI_MODEL` (default `gemini-3.5-flash-lite`) |
| Anthropic | If you prefer Claude | `LLM_PROVIDER=anthropic`, `ANTHROPIC_API_KEY=sk-ant-...` |
| **Mock (no key)** | Trying the UI offline | `LLM_PROVIDER=mock` |

Notes for Gemini: the variable must be named exactly `GEMINI_API_KEY` (no spaces or quotes around the name). Requests use `store=False`, so Google does not retain
your prompts. One analysis makes about 31 Gemini calls (1 plan + one methodological review per specification), so on a rate-limited free-tier key set
`LLM_REQUESTS_PER_MINUTE` (e.g. `12`; the free tier of `gemini-3.5-flash-lite` allowed 15/min and `gemini-3.8-flash` only 20/**day** when tested) - the app also retries 429/5xx responses with backoff and honours `Retry-After`. To use fewer calls set `AUDIT_LLM_MAX_REVIEWS` (e.g. `10`; every run still gets the deterministic checks and reproducibility re-run), or audit with `llm_review:false`.
Mock mode picks variables by matching **column names mentioned in your question** and always passes the LLM audit step (analyses show a "Mock LLM · demo mode" badge).
All statistics, the 20–30 specifications, deterministic audit checks, reproducibility re-runs and the reliability score are real in every mode.

## 2. Start everything (3 terminals)

```bash
# terminal 1 - backend
source .venv/bin/activate && uvicorn app.main:app --reload          # http://localhost:8000/docs

# terminal 2 - frontend
cd frontend && npm run dev                                          # http://localhost:3000
```

Check `http://localhost:8000/health/ready` → `"status":"ready"`, `"llm_configured": true` and `"llm_provider": "gemini"`.

## 3. The dummy dataset

`sample-data/marketing_sales.xlsx` (also `marketing_sales.csv`): 240 weekly store records, 8 columns
`week, region, advertising_spend, price, store_size, foot_traffic, promo_running, sales` with:

* a planted effect: each extra unit of `advertising_spend` raises `sales` by ~3.1, `price` lowers it by ~4
* 3 extreme `sales` outliers (so outlier handling visibly matters), ~4% missing `foot_traffic`
* a categorical (`region`), a yes/no column (`promo_running`) and a date column (`week`)

Regenerate it any time: `python sample-data/make_sample.py`.

## 4. Manual test script

1. **Landing** – open http://localhost:3000. Click **Start an analysis** (or *Sign in*).
2. **Auth gate** – open http://localhost:3000/chat while signed out → you are sent to `/signin`.
3. **Create account** – *Create an account* → name, email, password (8+ chars) → you land in the chat.
   (Accounts are stored by the backend (scrypt-hashed passwords, signed bearer token). Try a wrong password after signing out → "Incorrect email or password."; five-plus wrong attempts in a row → "Too many failed sign-in attempts". A second account cannot see the first account's datasets.)
4. **Chat shell** – a centred greeting ("Good evening, <name>") with a large rounded message box; **right: chat history** (empty). The box is disabled until a file is attached. Use the moon/sun button at the bottom of the history panel to switch between the warm light theme (default) and the dark theme.
5. **Upload** – click **+** in the message box, or drag `sample-data/marketing_sales.xlsx` anywhere onto the page (a "Drop your dataset to start" overlay appears).
   Expect: a file chip "Uploading…" → "Profiling…" → an assistant message with the file summary, **data-quality score**, dataset preview /
   column profile, and suggested questions. A new entry appears in the history panel.
6. **Ask** – click a suggestion or type: `Does advertising spend significantly affect sales?` and press **Enter**.
   Expect inside the chat: your bubble → a live progress card (spinning spark, a spinner on the running step, "N of M specifications run / audited" with its own bar, overall % with a shimmering bar, an elapsed timer, and the % in the browser tab title; after ~25 s without movement a "Still working…" note explains rate-limit waits) with live steps (planning → primary analysis → generating specifications → running multiverse → auditing →
   calculating reliability) with a progress % and a **Cancel** button → the **report**:
   reliability score (count-up) + level, "N / N specifications support the same conclusion", primary result (effect, CI, p-value),
   and expandable sections: *Why RADA trusts this result*, *Stability*, *Specification curve* (click a point → detail, "Full detail" opens the
   audit drawer), *Sensitivity*, *Independent audit*, *Provenance & reproducibility*.
6b. **Verified answers** – try `Which region had the highest sales?`, `total sales excluding North`, `sales trend by month`, `how many missing values?`, `is price correlated with sales?`. Each answer shows a status badge, the figures, a chart, *How this was computed*, *How this was verified* (N/N checks, “independent” marks recomputed ones), an interactive *Data truth graph* and *Re-run to reproduce*. Questions about effects/significance (below) still use the full reliability analysis.
6c. **Data readiness** – click *Review data readiness* under the dataset message (or the header button): Overview, Columns (recommendations with confidence; *Preview* / *Edit & apply* / *Ignore* / *Keep original*), Data (working vs original text, null / empty / marker cells highlighted), Issues (duplicates, outliers, missing values), History (undo, reset). Try a column with `"unknown"` among numbers: the conversion is blocked until you approve turning it into a missing value. Pick *Linear regression* in the Overview to see task-specific checks. `python scripts/evaluate_readiness.py` regenerates `docs/READINESS_EVALUATION.md`.
7. **More questions** (same chat, same file):
   * `Is sales affected by price?` – reversed phrasing
   * `Is advertising spend correlated with sales?` – correlation instead of regression
   * `What drives sales?`
8. **Options** – click the sliders icon left of the message box: change *Maximum specifications* (e.g. 12), untick an outlier option, tick a
   *candidate covariate*; ask again and compare the number of specifications.
9. **Re-run** – *Re-run analysis* under a report → after it finishes a **Reproduction check** card shows original vs reproduced reliability (difference 0.00, N / N matched).
10. **Persistence** – reload the page: the conversation, its reports and the history entry are still there (reports are re-fetched from the backend).
    Click *New chat*, upload the CSV version, then switch between chats in the history panel; delete one with the trash icon.
11. **Deep dives** – *Open full report* opens `/analysis/<id>/report` (sensitivity, curve, audit, provenance, runs & reruns in the sidebar; *Back to chat* returns).
12. **Failure state** – upload a CSV with only two unrelated text columns and ask anything → a friendly *ANALYSIS FAILED* card with *Retry*.
13. **Mobile** – narrow the window (<1024px): the history panel becomes a drawer behind the clock icon in the header.

## 5. Automated tests

```bash
source .venv/bin/activate && pytest                       # 384+ backend tests (tests/engine = verified query engine)
cd frontend && npm test && npm run typecheck && npm run build
```

Quick API-only smoke test (no UI):

```bash
curl -F "file=@sample-data/marketing_sales.xlsx" localhost:8000/api/v1/datasets/upload          # → dataset id
curl -X POST localhost:8000/api/v1/analyses -H 'Content-Type: application/json' \
  -d '{"dataset_id":"<id>","question":"Does advertising spend significantly affect sales?","plan_now":false}'   # → analysis id
curl -X POST localhost:8000/api/v1/analyses/<analysis-id>/run -H 'Content-Type: application/json' -d '{"wait":true}'
curl localhost:8000/api/v1/analyses/<analysis-id>/report
```

To preview the progress UI without an API key, run the backend with `LLM_PROVIDER=mock MOCK_LLM_DELAY_SECONDS=3` (each simulated LLM call then takes 3 s, so the audit lasts ~30 s).

## Troubleshooting

* *"Cannot reach the RADA backend"* – backend not running, or `NEXT_PUBLIC_API_URL` wrong, or the frontend origin missing from `CORS_ORIGINS`.
* *Analysis fails with "language-model service isn't configured"* – set `GEMINI_API_KEY` (exact name) or `LLM_PROVIDER=mock`, then restart the backend.
* *"Gemini rejected the API key"* – wrong/expired key. *"rate limit reached"* – the message includes Google's quota detail (per-minute vs per-day); set `LLM_REQUESTS_PER_MINUTE`, switch `GEMINI_MODEL`, or enable billing. *"model ... was not found"* – set `GEMINI_MODEL` to a model your key can use (see https://ai.google.dev/gemini-api/docs/models).
* *Port 8000 busy* – an old backend is still running: `lsof -i :8000`, then `kill $(lsof -ti :8000 -sTCP:LISTEN)`. (A stale backend using another database makes new analyses say "not found".)
