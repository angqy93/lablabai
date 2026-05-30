---
inclusion: always
---

# Coding & Workflow Conventions

These rules apply to every contribution, regardless of language.

## Code style

- **No emojis in code, commits, or markdown** unless the user explicitly
  asks for them. The repo is emoji-free by deliberate choice.
- **Default to no comments.** Only add a comment when the *why* is
  non-obvious (a hidden constraint, a workaround for a known bug,
  surprising behavior). Well-named identifiers explain *what*.
- **Don't explain what the code does** — names should do that. Don't
  reference the current task, fix number, or caller in comments — those
  belong in the PR description.
- **Trust internal callers.** Only validate at system boundaries (user
  input, external APIs). Don't add defensive null checks for scenarios
  that can't happen.
- Prefer **editing existing files** over creating new ones.
- **Never create documentation files** (`*.md` / `README.md`) unless
  explicitly requested.

## Commit messages

- Title format follows what's already in `git log`: `feat(...)`, `fix(...)`,
  `docs(...)`, `chore(...)`, `perf(...)`, `deploy(...)`. Lowercase
  scope, lowercase summary.
- Body explains the **why**, not the what. Reference the file paths +
  function names that changed when useful.

## Git workflow

- Default branch: `master`.
- Push to master is fine for small, low-risk changes.
- For larger work, use a feature branch + PR.
- **Never force-push to master** unless explicitly authorised by the
  repo owner (TingJuin).
- **Never skip hooks** (`--no-verify`) or signing.
- **Never commit `.env`** or anything containing live secrets. The
  `.gitignore` already covers `.env`, `.deploy_secrets`, and similar.

## Spec-driven work

Before making non-trivial changes:

1. Read the relevant section of `spec/SPEC.yaml` / `spec/SPEC_DEPLOYMENT.yaml`.
2. If the change shifts shipped behavior, update the spec block in the
   **same commit** that ships the code change.
3. Add a changelog entry at the top of the spec's `changelog:` block.

## Don't over-build

- A bug fix doesn't need surrounding cleanup.
- A one-shot operation doesn't need a helper function.
- Three similar lines is better than a premature abstraction.
- No feature flags or backwards-compatibility shims unless multi-user
  rollout demands them.
- No half-finished implementations.

## Risky actions require confirmation

These need explicit user approval before running:

- `git push --force`, `git reset --hard`, `git branch -D`
- Database `DROP`, `TRUNCATE`, destructive migrations
- `az containerapp delete`, `az group delete`, secret rotation
- Vercel project deletion, environment variable removal
- Anything that affects shared state (pushes, deploys, broadcasts)

## Testing

- Backend smoke: `uv run python -m pytest` (when tests exist; the demo
  has minimal test coverage)
- Frontend type check: `cd frontend && npm run typecheck`
- Manual smoke: hit `/health`, then run a scan, then check the dashboard
  renders the latest snapshot.

## Local dev quick reference

```bash
# Backend
cd backend
uv run uvicorn main:app --reload --port 8000

# Frontend
cd frontend
npm run dev

# Run a scan from cli (requires ADMIN_TOKEN in env)
curl -X POST https://<backend>/api/admin/scan/NVIDIA \
  -H "X-Admin-Token: $ADMIN_TOKEN"
```
