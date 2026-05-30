# .kiro/ — Kiro configuration

This directory configures **Kiro** (an AI coding assistant) for this repo.
It is read by Kiro at session start and applied across all interactions
in this workspace.

Claude Code and other assistants do not read this directory directly, but
the steering content here mirrors what they read from `spec/SPEC.yaml`,
`spec/GUARDRAIL.md`, and `spec/HANDOFF.md`. Keep them in sync.

## Layout

```
.kiro/
├── steering/                       Instructions Kiro follows
│   ├── project-overview.md         always — what ConstraintAlpha is
│   ├── conventions.md              always — code style, git, do/don't
│   ├── backend-python.md           fileMatch backend/**/*.py
│   ├── frontend-nextjs.md          fileMatch frontend/**/*.{ts,tsx}
│   ├── agents-and-pipeline.md      fileMatch backend/app/{agents,services}/**
│   └── deployment.md               manual (reference with #[[file:...]])
├── hooks/                          Event-driven automation
│   ├── typecheck-frontend-on-save.json    — runs `npm run typecheck` on TS/TSX edit
│   ├── review-spec-edits.json             — asks for confirmation before spec/SPEC.yaml writes
│   └── guard-secrets-and-env.json         — blocks committing live secrets
└── settings/
    └── mcp.json                    Project-level MCP servers (currently none)
```

## Inclusion modes recap

- `inclusion: always` — Kiro loads on every interaction
- `inclusion: fileMatch` + `fileMatchPattern` — loads when matching
  files are in context
- `inclusion: manual` — loads only when explicitly referenced via
  `#[[file:.kiro/steering/<name>.md]]`

## Adding more steering

Keep one topic per file. Use `fileMatch` for language- or framework-
specific rules so Kiro doesn't load them when irrelevant.

If a rule applies regardless of language and shouldn't bloat every
interaction, prefer `manual` inclusion and reference it explicitly
when needed.

## Updating

If a new convention emerges from a session, add it to the relevant
steering file in the same commit that establishes the convention.
Don't let steering drift behind reality — Kiro will follow the file,
not your memory of the conversation.
