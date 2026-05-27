# GUARDRAIL.md

**READ THIS FILE BEFORE ANY TASK ON THIS PROJECT. NO EXCEPTIONS.**

This file lists the rules. `SPEC.yaml` lists the decisions. Together they govern every change.

---

## The Two-File Contract

1. **`GUARDRAIL.md`** — rules of engagement (this file). Rarely changes.
2. **`SPEC.yaml`** — single source of truth for product decisions, endpoints, screen behaviour, design tokens, file structure. Updated whenever a decision is made or changed.

Before starting any task:

1. Read `GUARDRAIL.md` (this file).
2. Read `SPEC.yaml`.
3. If the task requires a decision not yet in `SPEC.yaml` → **ask the user**, then update `SPEC.yaml` with the resolution, then proceed.
4. If the task contradicts `SPEC.yaml` → confirm with the user. If they agree to deviate, update `SPEC.yaml` *in the same change*. The spec must never lie.

---

## Rapid-Development Rules

- **Speed beats completeness.** Ship a working slice end-to-end, then iterate.
- **No automated unit tests, no integration tests, no test scaffolding in v0.** Validation is manual click-through via Playwright (see below).
- **No premature abstractions.** Three duplicated lines are fine. Wait for the fourth before extracting.
- **No design-doc files, no planning docs.** Write code. The spec is the doc.
- **No comments that restate the code.** Only comment a non-obvious *why*.
- **Match the mockup style closely** (`SPEC.yaml > design`). When in doubt, copy the mockup, don't redesign.

---

## Backend Change Policy

- The backend is real, in use, and partially live. **Do not modify backend code or files under `backend/` without explicit user confirmation in the current session.**
- Exceptions that DO NOT need confirmation:
  - Adding files inside `backend/data/` (e.g. `ecosystem.json`).
  - Pure additions of new files under `backend/app/api/` / `backend/app/services/` that don't touch existing modules.
- Confirmation IS required for:
  - Edits to `backend/main.py`, existing routers, `app/agents/`, `app/services/pipeline.py`, `app/models/schemas.py`, `pyproject.toml`, `.env`.
  - Anything that changes an existing endpoint's request or response shape.
- Whenever the backend changes, update `SPEC.yaml > backend_changes` in the **same change** so the spec reflects reality.

---

## Frontend Conventions

- All frontend code lives under `frontend/`.
- TypeScript strict mode. No `any` unless commented with a justification.
- Tailwind utility classes only. No inline styles. No CSS modules unless absolutely necessary.
- Colours come from `SPEC.yaml > design > palette` via CSS custom properties defined in `globals.css`. Never hardcode hex values in components.
- Components live in `frontend/components/`, types in `frontend/lib/types.ts`, API calls in `frontend/lib/api.ts`. No god-files.
- Server actions / API routes in Next.js are not used in v0 — frontend calls the FastAPI backend directly. `NEXT_PUBLIC_API_BASE` env var.

---

## Manual Testing via Playwright

The assistant validates each change by driving a real Chromium instance with Playwright, then reading the result. No assertions are codified — the assistant simply clicks through the smoke checklist (`SPEC.yaml > testing > smoke_checklist_per_change`) and reports findings.

**Setup** (one-time, performed by the assistant when first asked to validate):
```powershell
cd D:\dev\brightdata\qy\lablabai\frontend
npm install -D playwright
npx playwright install chromium
```

**How the assistant runs the click-through**:
1. Start backend in the background: `cd backend && uv run uvicorn main:app --reload`.
2. Start frontend in the background: `cd frontend && npm run dev`.
3. Write a temporary Node script `frontend/scripts/smoke.mjs` that uses Playwright to:
   - open `http://localhost:3000`
   - run through the smoke checklist
   - capture screenshots at each step into `frontend/scripts/_screenshots/`
4. Run the script via `node frontend/scripts/smoke.mjs`.
5. Read the screenshots and the script's console output. Report findings.
6. Leave the smoke script in place for re-runs; never commit screenshots.

**Never claim a feature works without doing this click-through.** "It compiles" is not a passing check.

---

## Verification Before Completion

Before saying "done" / "fixed" / "working":

- Did the dev server start without errors? (Check the streamed output, not just exit code.)
- Did the relevant page render? (Open it via Playwright or ask the user to confirm.)
- Was the new endpoint reachable? (`curl http://127.0.0.1:8000/api/...` or via Playwright.)
- If the change affected the dashboard, did at least NVIDIA (the canary company) render its summary cards + news table without console errors?

If any of the above is no, say so plainly. Do not declare success.

---

## What NOT to Do

- Do not add a database, ORM, or auth in v0.
- Do not change backend response shapes without updating `SPEC.yaml`.
- Do not write Markdown documentation files unless the user asks.
- Do not run `git commit` or `git push` unless the user explicitly asks.
- Do not install heavyweight UI libraries (MUI, Chakra, Ant). Tailwind + a few headless primitives only.
- Do not use emojis in code, UI copy, or commit messages unless the user explicitly asks.
- Do not bypass `SPEC.yaml`. If it's wrong, fix the spec.

---

## Decision Log Discipline

When a decision is made mid-session:

1. Make the change.
2. Update `SPEC.yaml` (and bump `meta.last_updated`).
3. Mention in the response: "Updated SPEC.yaml: <one-line summary>."

This way the spec is always live.
