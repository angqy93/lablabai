---
inclusion: fileMatch
fileMatchPattern: 'frontend/**/*.{ts,tsx}'
---

# Frontend (Next.js 15 + TypeScript strict) conventions

## Language baseline

- TypeScript strict mode (`tsconfig.json` enforces it).
- React 19 + Next.js 15 App Router.
- Tailwind v4 — utility classes only; do not introduce a new CSS
  framework or styled-components.
- `lucide-react` for icons. Avoid emojis as icons.

## File layout

- Routes: `app/<segment>/page.tsx`
- Shared components: `components/<Name>.tsx`
- Types + API helpers: `lib/types.ts`, `lib/api.ts`, `lib/sse.ts`
- No barrel `index.ts` files unless they already exist.

## API access

- All backend calls go through `lib/api.ts` — never `fetch()` directly
  inside a component.
- Base URL is `process.env.NEXT_PUBLIC_API_BASE` with a
  `http://127.0.0.1:8000` localhost fallback. Both must remain
  honored.
- For SSE streams, use `startScanStream()` from `lib/api.ts`; do not
  hand-roll EventSource — the backend uses `text/event-stream` with
  custom event names that need the project's parser.

## State management

- React state + `localStorage` only. No Redux, Zustand, Jotai, etc.
- The `Sidebar` and `dashboard` page already manage the cross-component
  state via a small set of hooks — extend that pattern, don't introduce
  a new store.

## Server vs client components

- Default to server components (no `"use client"`).
- Add `"use client"` only when the file uses hooks, event handlers,
  browser APIs, or `localStorage`.
- Data fetching in server components should use the typed helpers in
  `lib/api.ts` and `await` directly — no `useEffect` for initial load.

## Types

- All shapes from the backend are mirrored in `lib/types.ts`. When the
  backend changes a response shape, update `types.ts` in the **same
  commit** as the backend change.
- Use `type` aliases for response objects, `interface` only when extending.
- Avoid `any`. Use `unknown` + narrow with a type guard.

## Styling

- Tailwind utilities first. Custom CSS only in `app/globals.css` and
  only when utilities can't express the rule.
- Dark theme is the default. Light theme is not supported yet — don't
  add `dark:` variants speculatively.
- Use the existing colour tokens in components (`bg-zinc-900`,
  `text-zinc-300`, etc.) — don't introduce a new palette.

## Performance

- Use `next/dynamic` for components that are heavy but rarely seen
  (e.g. `MasterBriefSkeleton`'s sibling chart components).
- Prefetch on hover: the dashboard already prefetches peer data via
  `api.dashboard()` — follow that pattern for sub-page navigation.
- Don't introduce client-side data caches; the backend's
  `dashboard_snapshots` row is the canonical materialized view.

## Common gotchas

- Vercel blocks `next < 15.5.x` (CVE-2025-66478) — keep the dependency
  at `15.5.18` or higher.
- `next build` runs `eslint` + `tsc --noEmit`. Don't disable those
  checks.
- The `MasterBrief` component is gated by `has_brief` in
  `app/dashboard/page.tsx`. Empty-state handling inside the component
  is already graceful; the gate should be permissive (any non-empty
  field renders the brief) — see prior discussion in `spec/HANDOFF.md`.

## Build & deploy

- Vercel auto-deploys on push to master via
  `.github/workflows/deploy-frontend.yml`.
- Don't add `vercel.json` unless explicitly needed; defaults work.
- Environment variables are managed in Vercel dashboard +
  `frontend/.vercel/project.json` link. Local dev uses
  `frontend/.env.local` (gitignored).
