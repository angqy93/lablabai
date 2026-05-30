---
inclusion: always
---

# ConstraintAlpha — Project Overview

ConstraintAlpha (display name: **MarketLens AI**) is a supply-chain
intelligence dashboard. Pick a primary company, the system maps its
ecosystem (competitors / customers / suppliers / adjacent), then runs a
multi-agent pipeline that produces a per-company brief with ranked news,
opportunity / risk narratives, bottlenecks, and read-across exposures.

## Source of truth

- **`spec/SPEC.yaml`** — single source of truth for product scope, db
  schema, agent prompts, shipped versions. **Read this before starting
  any task.**
- **`spec/SPEC_DEPLOYMENT.yaml`** — single source of truth for
  deployment infra (Azure Container Apps + Vercel + Neon). Read before
  any deploy work.
- **`spec/GUARDRAIL.md`** — the project's house rules (do / don't).
- **`spec/HANDOFF.md`** — cross-session memory; what shipped, what's
  pending.
- **`spec/DEPLOYMENT_LIVE.md`** — live URLs + ops commands.
- **`spec/README.md`** — index of every doc under `spec/` with the
  intended read order.

If reality drifts from these files, **update the file in the same commit**
that changed reality.

## Live URLs

| Layer | URL |
|---|---|
| Frontend | https://frontend-weld-mu-39.vercel.app |
| Backend API | https://constraintalpha-backend.wonderfulmushroom-83dcc5bd.southeastasia.azurecontainerapps.io |
| Backend `/health` | https://constraintalpha-backend.wonderfulmushroom-83dcc5bd.southeastasia.azurecontainerapps.io/health |

## Stack at a glance

| Layer | Tech | Location |
|---|---|---|
| Frontend | Next.js 15 App Router + TypeScript strict + Tailwind v4 | `./frontend/` |
| Backend | FastAPI + SQLAlchemy async + Google ADK agents + LiteLlm | `./backend/` |
| Package manager | `uv` (Python), `npm` (Node) | |
| DB | Neon Postgres (pooled connection, asyncpg) | external |
| Scraping | Bright Data SERP API + Web Unlocker REST | external |
| LLM | gpt-5.4-mini via Azure AI Foundry OpenAI-compatible v1 endpoint | external |
| Hosting | Backend → Azure Container Apps (southeastasia); Frontend → Vercel Hobby | |
| CI/CD | `.github/workflows/deploy-{backend,frontend}.yml` triggers on path-scoped push to master | |

## Pipeline (7 agents, 5 active per cron scan)

1. `ecosystem_agent` — map peers (skipped when `use_picker_only=True`)
2. `analyst_agent` — extract structured signals across 5 lenses
3. `followup_agent` — adaptive deep-dives (skipped when `use_picker_only=True`)
4. `coordinator_agent` — cross-company synthesis
5. `verification_agent` — fact-check coordinator output
6. `propagation_agent` — peer + discover modes (read-across)
7. `narrative_agent` — per-company opportunity / risk / news cards

`recommendation_agent` exists in code but is **not in the cron pipeline**
— only fires via the admin endpoint.

## 5-lens taxonomy (since v0.10.2)

`social`, `news`, `industry`, `fundamentals`, `context`. Legacy 9-lens
values are normalised at read time via `LEGACY_LENS_MAP`.

## Production scope (2-week demo period)

- Cron-only — `RATE_LIMIT_SCANS_PER_MINUTE=0` disables public `POST /api/scan`
- 6 watchlist companies × 4 competitors each
- `min_replicas=1, max_replicas=1` keeps in-process cron worker alive 24/7
- ~$11-13/mo total Azure spend, $0 out of pocket (covered by $150/mo VS
  Enterprise credit)
