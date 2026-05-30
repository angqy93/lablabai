# HANDOFF.md — ConstraintAlpha session handover

**Purpose:** Hand the project state from one Claude session to the next. Read this first.

**Project root:** `c:\Users\User\Desktop\Tech\Hackathon\lablabai`
**Branch:** `master`
**Last commit at handoff:** see `git log --oneline -1`
**Live URLs:**
- Backend: `https://constraintalpha-backend.wonderfulmushroom-83dcc5bd.southeastasia.azurecontainerapps.io`
- Frontend: `https://frontend-weld-mu-39.vercel.app`

---

## Current state — last updated 2026-05-30

- **Shipped version:** v0.11.0 (see `spec/SPEC.yaml` `v011_shipped:`).
- **LLM provider:** AI/ML API as primary. Per-agent model mix codified
  in `backend/app/core/config.py`. Azure stays wired as fallback when
  `AIML_API_KEY` is empty.
- **Live Container App revision:** `constraintalpha-backend--0000019`.
- **Watchlist cap:** 6 companies (`MAX_WATCHLIST_SIZE`, demo guardrail).
  Removals disabled (`ALLOW_WATCHLIST_REMOVE=false`).
- **What was nearly added but deferred:**
  - Cognee chatbot (spec drafted in `spec/COGNEE_MEMORY.md`; chatbot
    scope ~4 hrs, intentionally not built today)
  - TriggerWare webhook on direction_change (concrete plan exists, not
    implemented)
  - Featherless inference for one agent (not implemented)
  - Wiring recommendation_agent into the cron pipeline (defined but
    only fires via admin script)

---

## Read these in order before touching anything

1. **`spec/GUARDRAIL.md`** — rules of engagement. Rapid dev. No extensive tests. Playwright for manual click-through. Backend changes need confirmation. **Always read first.**
2. **`spec/SPEC.yaml`** — single source of truth. Stack, DB schema, endpoints, screen flow, design tokens, what's out of scope. **Update this whenever a decision is made.**
3. **`spec/SPEC_DEPLOYMENT.yaml`** — deployment infra source of truth (Azure Container Apps + Vercel + Neon + AI/ML API).
4. **`spec/BUGFIXES.md`** — every bug fixed so far, with Problem / Root Cause / Solution / Files. Currently logs B0–B7.
5. This file — for current state and next-step priority.

---

## What this product is

**MarketLens AI / ConstraintAlpha** — enterprise supply-chain intelligence dashboard. The user picks a primary company (e.g. NVIDIA), curates its ecosystem (competitors, customers, suppliers, adjacent), then sees a per-company dashboard with three summary cards (News Summary, Investment Opportunity, Identified Risk) and a Top-10 ranked news table. Sidebar lets them switch between the primary and any ecosystem peer.

Mockup target: `c:\Users\cch\Desktop\UI.png` (warm off-white, deep teal accents, soft rounded cards, Bullish/Bearish chips). The implementation matches this closely.

---

## Stack

- **Backend:** Python 3.12, FastAPI, uv, SQLAlchemy 2.0 async + SQLModel + asyncpg, Alembic, Google ADK + litellm wrapping Azure OpenAI (DeepSeek-V4-Pro), Bright Data (SERP API + Scraping Browser).
- **Frontend:** Next.js 15 (App Router) + TypeScript strict + Tailwind v4 (no JS config — `@theme` block in `app/globals.css`) + lucide-react.
- **DB:** Neon Postgres (serverless). Connection string lives in `backend/.env`.
- **No auth, no dark mode, no mobile responsive** — explicitly out of scope per user.

---

## Repo layout

```
D:\dev\brightdata\qy\lablabai\
├── SPEC.yaml                       # contract
├── GUARDRAIL.md                    # rules
├── BUGFIXES.md                     # bug log
├── HANDOFF.md                      # this file
├── IMPLEMENTATION_GUIDE.md         # legacy (pre-session), can ignore
├── .gitignore                      # root — covers .env, allows .env.example & .env.local.example
├── backend/
│   ├── main.py                     # FastAPI app, CORS, lifespan, mounts 4 routers
│   ├── .env                        # GITIGNORED — secrets (Neon, Azure, Bright Data)
│   ├── .env.example                # documents all 9 required keys
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── migrations/                 # alembic — single initial revision
│   ├── data/
│   │   ├── cache/                  # GITIGNORED — empty (kept for legacy callers)
│   │   └── cache_archive/          # GITIGNORED — the 21 original JSON snapshots, safety only
│   ├── scripts/
│   │   ├── seed_ecosystem.py       # populate companies + ecosystem_edges from seed data
│   │   ├── kickoff_scan.py         # POST /api/scan and stream SSE
│   │   ├── extract_signals.py      # idempotent; runs analyst LLM on rows missing signals
│   │   └── dedupe_companies.py     # one-off merge utility (used for SK hynix Inc. → SK Hynix)
│   └── app/
│       ├── core/config.py          # pydantic-settings (DATABASE_URL normaliser for Neon)
│       ├── data/ecosystem_seed.py  # 19 canonical companies + relationship map
│       ├── db/
│       │   ├── engine.py           # async engine + session_scope
│       │   ├── models.py           # SQLModel tables
│       │   └── repositories.py     # CRUD/query helpers
│       ├── api/
│       │   ├── scan.py             # POST /api/scan (SSE) — the live pipeline
│       │   ├── companies.py        # GET /api/companies
│       │   ├── ecosystem.py        # GET /api/ecosystem/{company}
│       │   └── dashboard.py        # GET /api/summary/{c} + /api/news/{c}
│       ├── services/
│       │   ├── pipeline.py         # the 7-phase scan pipeline
│       │   ├── cache.py            # DB-backed cache wrappers (async)
│       │   ├── news_ranker.py      # parses raw SERP, ranks, fixes mojibake
│       │   ├── summary_builder.py  # derives News Summary / Opportunity / Risk
│       │   ├── query_gen.py        # builds the per-lens scrape queries
│       │   └── bright_data.py      # SERP + Scraping Browser clients
│       ├── agents/                 # google-adk + litellm agents
│       └── models/schemas.py       # Pydantic shapes
└── frontend/
    ├── package.json                # Next 15.1.6 / React 19 / TS strict / Tailwind v4
    ├── .env.local                  # GITIGNORED — NEXT_PUBLIC_API_BASE
    ├── .env.local.example
    ├── postcss.config.mjs          # @tailwindcss/postcss
    ├── app/
    │   ├── layout.tsx
    │   ├── globals.css             # @theme block with the palette
    │   ├── page.tsx                # SCREEN 1 — company picker
    │   ├── ecosystem/page.tsx      # SCREEN 2 — multi-select ecosystem curation
    │   └── dashboard/page.tsx      # SCREEN 3 — sidebar + summary cards + news table
    ├── components/
    │   ├── Brand.tsx
    │   ├── Sidebar.tsx
    │   ├── CompanyCard.tsx
    │   ├── SummaryCards.tsx
    │   ├── NewsTable.tsx
    │   ├── DirectionChip.tsx
    │   └── EmptyState.tsx
    ├── lib/
    │   ├── api.ts                  # typed fetch wrappers
    │   ├── types.ts                # mirrors backend response shapes
    │   ├── storage.ts              # localStorage for selected_ecosystem + last_active_company
    │   └── format.ts
    └── scripts/
        ├── smoke.mjs               # Playwright click-through, screenshots into _screenshots/
        └── _screenshots/           # GITIGNORED
```

---

## What is DONE

### Backend
- ✅ Migrated from JSON-file cache to **Neon Postgres** via SQLAlchemy 2.0 async + SQLModel + Alembic.
- ✅ Six tables in DB: `companies`, `ecosystem_edges`, `scans`, `company_scans`, `bottlenecks`, `company_exposures`. Initial migration `1bf701966f91_initial_schema.py` is applied to Neon.
- ✅ **Ecosystem seeded** — 19 canonical companies + 204 directional relationships (NVIDIA, AMD, Intel, TSMC, ASML, Samsung, SK Hynix, Micron, Broadcom, Qualcomm, Marvell, Supermicro, Palantir, Microsoft, Alphabet, Meta, Amazon, Tesla, Arista Networks). Aliases dedupe "AMD" vs "Advanced Micro Devices", "TSMC" vs "Taiwan Semiconductor…", etc.
- ✅ **Four new endpoints live and tested:**
  - `GET /api/companies` — canonical list with `last_scan_at`, `signal_count`, `has_data`.
  - `GET /api/ecosystem/{company}` — primary + competitors/customers/suppliers/adjacent, alias-aware lookup, 404 on miss.
  - `GET /api/summary/{company}` — deterministic top-3 + opportunity + risk derived from extracted signals.
  - `GET /api/news/{company}` — parses raw SERP JSON, scores by source_credibility × recency × signal-link bonus, dedupes by host+path.
- ✅ **Legacy `/api/cache*` endpoints removed.** `POST /api/scan` (the live SSE pipeline) is kept and working.
- ✅ CORS middleware reads `CORS_ORIGINS` from env. Lifespan disposes the engine on shutdown.
- ✅ **Bugs fixed (logged in BUGFIXES.md):** B0 alias-by-ticker dedupe, B1 cache aliases, B2 cache-hit counters, B3 freshness tier, B4 ticker fallback, B6 empty age_label, B7 UTF-8/Latin-1 mojibake repair. B5 is recorded but worked-around (LLM doesn't reliably emit `source_urls`; the news ranker links by headline keyword overlap instead).

### Frontend
- ✅ Next.js 15 + TS strict + Tailwind v4 bootstrapped manually (no `create-next-app`).
- ✅ `app/globals.css` defines the palette via `@theme` block (warm off-white `#F5F4EF` bg, teal `#0F4D43` primary, bullish/bearish bg+fg pairs). Utility classes for `card`, `chip`, `btn-primary`, `nav-item`.
- ✅ **Screen 1** (`/`) — debounced search, 3-column card grid, custom-company affordance.
- ✅ **Screen 2** (`/ecosystem?company=…`) — 4-column multi-select (Competitors / Customers / Suppliers / Adjacent), all entries pre-checked, sticky Continue button, custom-relation form persists to localStorage.
- ✅ **Screen 3** (`/dashboard?company=…&active=…`) — sidebar with grouped ecosystem, header with decorative Daily AI Scrape toggle + bell + settings + avatar, three top-row summary cards, Top-10 ranked news table with direction-filter dropdown.
- ✅ URL is the source of truth for active company. Browser back/forward works.
- ✅ Empty states are clean (no crashes on 404). Decorative buttons (Export PDF, Daily Scrape, bell) are wired as disabled placeholders.
- ✅ `frontend/scripts/smoke.mjs` is a Playwright harness that drives the full click-through, captures `01_picker.png` through `05_dashboard_unknown.png`.

### Data populated in Neon
- ✅ **All 19 ecosystem companies have raw scrape data** (~27 SERP/Browser results each), from the `/api/scan` that ran during this session.
- ✅ **19 of 20 companies have LLM-extracted signals.** Counts: NVIDIA=13, SK Hynix=11, Microsoft=10, Qualcomm=10, Micron=9, Dell Technologies=8, Meta=8, TSMC=8, Intel=7, AMD=6, Arista=6, Broadcom=6, ASML=5, Amazon=5, Palantir=5, Marvell=4, Tesla=4, Alphabet=3, Samsung=2. **130 signals total.**
- ⚠ **Supermicro** has no scrape data (the ecosystem agent didn't include it in the LLM-discovered ecosystem this run) — sidebar still shows it because it's in the seeded ecosystem map; its dashboard shows the clean empty state.
- ⚠ **Dell Technologies Inc.** is in the DB because the ecosystem agent invented it during the partial scan. It has scrape data + signals but is NOT in `ecosystem_seed.py`'s relationship map, so it appears in the picker but not in NVIDIA's sidebar groups.

### Git
- 11 logical commits since session start, all on `master`, pushed nowhere yet unless the new session pushes. `git log --oneline -15` to inspect.

---

## What is NOT DONE

### Out of scope per user direction (do not work on unless asked)
- Dark mode
- Mobile responsive (<1024px)
- User accounts / auth
- PDF export (button is decorative)
- Daily AI Scrape scheduler (toggle is decorative)
- Notification bell (decorative)
- Backfilling missing `source_urls` on signals (B5 — worked around)

### Things the user is likely to ask for next, in priority order

1. **Wire `POST /api/scan` to a "Run scan" button in the dashboard empty state.** Right now the only way to populate a company is by running `backend/scripts/kickoff_scan.py` or `extract_signals.py` from the terminal. A user landing on an empty dashboard has no in-UI path forward. The SSE event stream is fully implemented backend-side; the frontend just needs an EventSource-like consumer (use `fetch` with a streaming reader since the endpoint is POST). The phase events (`phase`, `ecosystem`, `scrape_done`, `company_result`, `summary`, `verification`, `complete`, `error`) can drive a progress UI.
2. **Production polish for the dashboard now that real data flows.** Current cosmetic issues that real data exposed:
   - Reddit / X organic results often have no real headline (just "r/AMD", "r/radeon") — these dilute the news table. The ranker should suppress entries whose title equals the subreddit name.
   - The signal-link bonus over-fires: every Reddit page about NVIDIA gets matched to one positive signal and shown as Bullish. Tighten the keyword overlap threshold (currently 1 keyword = 1.05× boost, 2 = 1.15× — bump the minimum).
   - News Summary bullets are signal headlines, not news headlines. They read well for NVIDIA but for thinner companies (Samsung=2 signals, Alphabet=3) they only fill 2-3 bullets out of 3. Consider falling back to ranked news for the remaining slot.
3. **Push to remote.** Branch `master` is ahead of `origin/master` by ~14 commits. User hasn't pushed yet.
4. **Sidebar cleanup.** "Supermicro" shows under NVIDIA's customers but has no data because the scan skipped it. Either run a targeted scrape for it, or remove it from the seed.
5. **Re-author the ecosystem agent prompt** so it stops inventing brand-new companies like "Dell Technologies Inc." that aren't in the seed. Or accept this and add Dell to the seed.
6. **DB cleanup of orphans.** The dedupe ran for `SK hynix Inc.` but the ecosystem agent could emit other variants on subsequent scans. The `find_company_by_name_or_alias` lookup now folds in ticker (B0 fix) which catches most cases, but a periodic dedupe job would be safer.

### Known issues to be aware of
- The ecosystem agent is stochastic. On rerun, it may emit different company name variants. Aliases catch most; the B0 ticker-based lookup is the safety net.
- Next.js 15 dev mode has slow first-compile per route. The smoke test warms `/`, `/ecosystem`, `/dashboard` before clicking; without warming, the first navigation can race a 15s timeout.
- The frontend runs on **port 3001** because something on the user's machine (PID 25072, looked like a stray python.exe earlier) holds 3000. CORS in `backend/.env` allows both 3000 and 3001.

---

## How to bring everything up

Two terminals.

**Terminal A — backend:**
```powershell
cd D:\dev\brightdata\qy\lablabai\backend
uv run uvicorn main:app --port 8000
```
Sanity check: `Invoke-RestMethod -Uri "http://127.0.0.1:8000/health"` returns `{ status: 'ok' }`.

**Terminal B — frontend:**
```powershell
cd D:\dev\brightdata\qy\lablabai\frontend
npm run dev
```
Open **http://localhost:3001/** (or :3000 if free).

**Direct deep link to a populated dashboard:** http://localhost:3001/dashboard?company=NVIDIA

**Run the Playwright smoke test (verifies end-to-end):**
```powershell
cd D:\dev\brightdata\qy\lablabai\frontend
node scripts/smoke.mjs
```
Screenshots land in `frontend/scripts/_screenshots/`.

---

## How to populate more data

If a new company needs to be scanned:
```powershell
cd D:\dev\brightdata\qy\lablabai\backend
uv run python -m scripts.kickoff_scan "Company Name" TICKER low
```
`low` keeps the query count down (~27 queries per company). `medium` and `high` exist but cost more.

If scraping completed but signal extraction failed mid-flight:
```powershell
uv run python -m scripts.extract_signals             # all missing
uv run python -m scripts.extract_signals NVIDIA      # one company
```

---

## Environment / secrets

`backend/.env` is gitignored. The 9 required keys are documented in `backend/.env.example`:
```
BRIGHT_DATA_API_KEY
BRIGHT_DATA_SERP_ZONE          # default serp_api1
BRIGHT_DATA_BROWSER_WSS
AZURE_API_KEY
AZURE_API_BASE
AZURE_API_VERSION              # default 2024-12-01-preview
AZURE_DEPLOYMENT_NAME          # DeepSeek-V4-Pro
DATABASE_URL                   # Neon postgres://… (the asyncpg normaliser in config.py handles sslmode → ssl + strips channel_binding)
CORS_ORIGINS                   # http://localhost:3000,http://localhost:3001,...
```
If the new session starts on a fresh machine, the user must copy `.env.example` to `.env` and fill in real values.

---

## Conventions the new session must follow

From `GUARDRAIL.md`:
- Speed beats completeness. No automated test suites. Manual click-through via Playwright is the only validation.
- No design docs, no planning .md files, no premature abstraction.
- Match the mockup style closely (palette in `SPEC.yaml > design`).
- Never modify backend files under `backend/app/` without explicit user confirmation, **except** new additions inside `backend/data/` or new files under `backend/app/api/` / `backend/app/services/` that don't touch existing modules. (The user explicitly authorised all backend work during the `/goal` directives, but that authorisation is per-session.)
- Whenever a decision is made or changed, **update `SPEC.yaml` in the same change**. The spec must never lie.
- Whenever a bug is fixed, log it in `BUGFIXES.md` with Problem / Root Cause / Solution / Files.
- Commits are user-triggered only. Don't `git push` unless asked.
