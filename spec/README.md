# Specs — index

Single home for every long-form document about the project. Code lives
under `backend/` and `frontend/`; deployment configuration lives under
`.github/workflows/` and `.kiro/`; everything else describing what we
built, how we deploy it, and why lives here.

## Read order for a new contributor

1. **`GUARDRAIL.md`** — house rules (do / don't). Read first.
2. **`SPEC.yaml`** — versioned source of truth for the product. Every
   iteration's plan + shipped record + dropped items, append-only.
3. **`SPEC_DEPLOYMENT.yaml`** — same shape, scoped to deployment infra
   (Azure Container Apps, Vercel, Neon, ACR, CI/CD).
4. **`DEPLOYMENT_LIVE.md`** — live URLs and operational commands you'd
   need in a hurry.
5. **`HANDOFF.md`** — cross-session memory; what's shipped today, what's
   in flight, what's deferred.

## Reference docs

- **`BUGFIXES.md`** — significant bugs and how they were fixed. Useful
  when investigating regressions of similar shape.
- **`IMPLEMENTATION_GUIDE.md`** — implementation notes that didn't fit
  in SPEC.yaml (longer prose, design rationale, etc).
- **`COGNEE_MEMORY.md`** — planning doc for the proposed v0.2 memory
  layer (not implemented; reserved for future work).

## Rule

If reality drifts from any of these files, update the file in the same
commit that changed reality.
