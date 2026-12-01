# RADA Frontend

Next.js (App Router) · TypeScript · Tailwind CSS 4 · TanStack Query · GSAP · Zod. It consumes the existing RADA FastAPI
backend and **computes nothing itself**: reliability, stability, sensitivity, audit results, effect ranges and the
specification curve all come from the backend (`GET /analyses/{id}/report` is the primary contract).

## Run

```bash
cd frontend
cp .env.example .env.local        # NEXT_PUBLIC_API_URL=http://localhost:8000
npm install
npm run dev                       # http://localhost:3000  (the backend's CORS_ORIGINS must include it)
```

| Script | What it does |
|---|---|
| `npm run dev` / `build` / `start` | Next.js |
| `npm run typecheck` | `tsc --noEmit` |
| `npm test` | Vitest (formatting, CSV preview, form schema, API contract guards on **real captured responses**) |
| `npm run gen:api` | Regenerate `src/types/api.generated.ts` from `openapi.json` |
| `npm run gen:api:live` | Same, straight from a running backend's `/openapi.json` |

Refresh the contract after backend changes:
`cd .. && .venv/bin/python -c "import json;from app.main import create_app;json.dump(create_app().openapi(),open('frontend/openapi.json','w'),indent=1)"` then `npm run gen:api`.
(TypeScript is pinned to 5.9: `openapi-typescript` does not support TS 7 yet.)

## Structure

```
src/app/                 routes: (site)/ landing · (auth)/signin · chat, chat/[cid] (the app)  |  analysis/[id]/ overview · report ·
                         sensitivity · specification-curve · audit · provenance · jobs (deep dives, reached from the chat)
src/components/          ui/ layout/ landing/ auth/ chat/ upload/ analysis/ report/ specification/ sensitivity/ provenance/
src/lib/auth, lib/chat   backend auth (token in localStorage) and per-user chat history (references only; results always come from the backend)
src/lib/api/             fetch client + one module per backend area (ApiError normalises every failure)
src/lib/schemas/         Zod: question form, API-boundary contract guards, rerun-comparison / reproducibility narrowing
src/lib/mutations/       start-analysis (create analysis with deferred planning, then POST /run)
src/hooks/               use-analysis*, use-analysis-status (polling), use-gsap (reduced-motion aware)
src/types/api.generated.ts  GENERATED from the backend OpenAPI schema; api.ts holds named aliases only
```

Pages → feature components → hooks → API layer → backend. Components never call `fetch`.

## Behaviour notes

* **Polling**: `useAnalysisStatus` polls every 1.5 s only while the workflow is active (React Query stops it on unmount or a
  terminal state) and invalidates report/jobs/runs when it finishes. The workflow screen renders the backend's `steps` and
  `overall_progress` as-is; after watching a run finish it hands over to the report.
* **Deep links**: the open specification lives in `?run=<id>` on the curve and audit pages.
* **Motion**: GSAP is used for hero/section reveals, score count-up, bars, progress easing, point reveal and the drawer. All of it
  is gated by `prefers-reduced-motion` (CSS keeps content visible; GSAP is skipped). Scores count up once and then stay static.
* **Accessibility**: skip link, semantic headings, keyboard-operable curve points (Tab/Enter), native `<dialog>` drawer (focus trap, Esc),
  `aria-*` on meters/progress, a table alternative for the curve, and no colour-only meaning (shape + text labels).

## Contract observations (backend vs. brief)

* No endpoint returns raw dataset rows, so the upload **preview** shows the first rows parsed in the browser (CSV only) plus the
  backend's column profile (all file types).
* `AnalysisSummary` (history) has no run count, so history rows show score, level, state and date but not "30 specifications".
* The history `status` filter on the backend is the Phase 2 analysis status; the UI filters by `workflow_state` client-side over the loaded pages.
* Request types are deep-partial views of the generated types (the backend schema marks defaulted fields as required).
* Untyped objects in the schema (`reproducibility`, `comparison`, `multiverse.config`) are narrowed with Zod before use.
* Sensitivity `*_impact` values are shown as relative "share explained" values with an explicit note that they are not practical importance.

## Known limitations

* The specification-curve chart is a hand-written SVG (precise alignment with the choice matrix); it scrolls horizontally on phones.
* No authentication; the API URL is a build-time `NEXT_PUBLIC_*` variable.
* Cancellation is available from the workflow screen; there is no per-run cancel (the backend has none).

## Chat app

Landing → `/signin` → `/chat`. The chat has the conversation in the centre and **history on the right** (a drawer below 1024px).
A conversation is one dataset: upload (CSV/XLSX) → profiled in the chat with a preview → each question creates an analysis
(`plan_now:false`) and starts the full workflow; its live steps, the report, the specification curve, sensitivity, audit and provenance render inline.
Chats are stored per user in localStorage as *references* (dataset id, analysis ids); everything shown is re-fetched from the backend.

**Auth** uses the backend (`/api/v1/auth/register|login|me`): passwords are salted scrypt hashes on the server, sign-in returns a signed bearer token that `apiFetch` sends on every request, and an expired token (401) signs the user out. Chat history is still kept per user in this browser.

## Visual design

A warm "paper" look rather than a dark dashboard: cream background (`#faf9f5`), white surfaces, hairline warm borders, a terracotta accent
(`#c6613f`), serif headings and assistant prose (Source Serif 4) with an Inter UI, sentence-case labels, soft shadows and a large rounded message
box. A warm charcoal dark theme (`#262624`) is available from the toggle in the history panel; the choice is stored in `localStorage` and applied before first paint.
All colours are CSS variables in `src/styles/globals.css` (mapped to Tailwind tokens), so components never hard-code a palette. The asterisk mark is RADA's own;
the fonts are open-source stand-ins, since the typefaces of other products are proprietary.
