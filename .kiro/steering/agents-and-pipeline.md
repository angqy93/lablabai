---
inclusion: fileMatch
fileMatchPattern: 'backend/app/{agents,services}/**/*.py'
---

# Agents & pipeline conventions

## Live agent inventory (verify before assuming)

| # | Agent | Role | Fires in cron scan? |
|---|---|---|---|
| 1 | `ecosystem_agent` | Map competitors / customers / suppliers / adjacent | Only when `use_picker_only=False` (first scan of a brand-new primary) |
| 2 | `analyst_agent` | Extract signals across 5 lenses | Always |
| 3 | `followup_agent` | Decide deep-dives + new searches + new companies | Skipped when `use_picker_only=True` |
| 4 | `coordinator_agent` | Cross-company synthesis | Always |
| 5 | `verification_agent` | Fact-check coordinator output | Always (when summary exists) |
| 6 | `propagation_agent` | Peer + discover modes (read-across) | Always (×2 modes) |
| 7 | `narrative_agent` | Per-company opportunity / risk / news cards | Always |
| — | `recommendation_agent` | Per-company BUY/HOLD/AVOID verdict | **Not in cron** — only admin endpoint |

If you add an agent: update this table, update `spec/SPEC.yaml`, update the
pipeline call site, and add a changelog entry.

## Lens taxonomy (5 lenses since v0.10.2)

```
social        — Reddit, X, public chatter
news          — Reuters, CNBC, AP (24h window)
industry      — SeekingAlpha, SemiAnalysis, TrendForce (slow cadence)
fundamentals  — earnings PRs, financial filings (quarterly cadence)
context       — policy, macro, regulatory (monthly cadence)
```

Legacy 9-lens values normalise via `LEGACY_LENS_MAP` in `app/models/schemas.py`.
Reader code (brief, news, dashboard) must call `normalise_lens_id()` when
querying by lens.

## Hybrid query generation

Two layers feed the scrape phase:

1. **Static templates** in `app/services/query_gen.py:QUERY_TEMPLATES`.
   Each template carries `time_range` (`d` / `w` / `m` / `none`) per the
   Phase 21 design matrix. Templates are deterministic — same scan
   always pulls the same baseline lens coverage. **Do not collapse
   `time_range="none"` cases to a fixed value** — slow-cadence sources
   (SemiAnalysis, TrendForce) need open windows to return anything.
2. **Dynamic LLM queries** via `generate_dynamic_queries()` — one LLM
   call per non-SOCIAL lens, produces contextual queries that fill gaps
   the static templates miss.

Both layers feed `bright_data.execute_queries()`.

## Bright Data social datasets

- Reddit + X content is fetched via Bright Data **Datasets v3** in
  `app/services/social_dataset.py` (NOT via Web Unlocker).
- Dataset response includes structured fields (upvotes, likes,
  replies, `date_posted`, etc.) — preserve them when building the
  `SOCIAL_SENTIMENT` block.
- `bright_data_reddit_dataset_id` and `bright_data_x_dataset_id` are
  configured via env. Empty values disable the dataset path and the
  pipeline falls back to SERP snippets.

## News date handling (Phase 22.1)

- Each `NewsItem` carries `published_at`. SERP responses sometimes
  return a relative date string; `_parse_relative_age()` converts it.
- Items with `published_at = NULL` currently bypass the
  `MAX_NEWS_AGE_DAYS` filter — this is a known issue. See
  `news_ranker.py:368`.
- Per-lens age cutoffs are under discussion; see open follow-ups in
  `spec/SPEC.yaml`.

## Persistence contract

Every scan writes:
- `Scan` row (status, summary, narratives, derived_plays JSONB)
- `Signal` + `SignalHistory` rows
- `CompanyExposure` + `Bottleneck` rows from coordinator output
- `NewsItem` rows from news_ranker
- `Narrative` (one per company)
- `DerivedExposure` rows from propagation discover mode
- `DashboardSnapshot` (materialized JSONB blob for sub-100ms reads)

If you add a new agent output that needs to render on the dashboard,
add a field to `DashboardSnapshot.payload` — do NOT bypass it with a
runtime join.

## SSE streaming

`POST /api/scan` emits a stream of named events:
`phase`, `ecosystem`, `scrape_done`, `followup_plan`, `followup_result`,
`signal`, `summary`, `verification`, `narrative`, `derived_plays`,
`peer_exposures`, `progress`, `complete`, `error`.

When adding a new event type: emit via `_sse(name, payload)`, update
the frontend `lib/sse.ts` parser, and document the event in
`spec/SPEC.yaml`'s scan-event taxonomy.
