# Cognee memory — plan and rationale

> This is a planning document. It is NOT yet in `SPEC.yaml` and does not change any code.
> When we agree on the parts to ship, we move the decisions into `SPEC.yaml`.

The goal of this file is to be honest about what memory actually buys us, what we store, how Cognee stores it, and what the user sees on screen.

---

## 1. What we are trying to do

Today, every scan starts from a blank slate.

- The analyst_agent extracts signals from this morning's Bright Data results.
- The coordinator_agent writes a summary.
- The recommendation_agent picks a verdict.
- Tomorrow, the same three agents run again, with no memory of what they said yesterday.

We compensate for this in a few small ways:

- `cache.previous_signals` is loaded so the analyst can mark a signal as `new` / `unchanged` / `direction_change`. This is a one-step lookback, not memory.
- `/api/diff/{company}` compares scan N to scan N-1. Also one-step lookback.
- `signal_history` keeps the t0 price of every emitted signal. Useful later, useless today.

What real memory should give us:

1. The agents start with **context**, not zero. "Last Tuesday we believed NVIDIA had a memory bottleneck (severity 0.62, three supporting signals). Today's snippets either confirm, refine, or flip that belief."
2. **Themes** that span multiple companies and multiple scans are tracked as first-class objects. "HBM shortage thesis" is one thing, even though it shows up in NVIDIA, SK Hynix, Micron, and Samsung signals over different days.
3. **Changes of mind are visible.** If we said REDUCE on Monday and BUY on Wednesday, the system can show what evidence caused the change.
4. **Tomorrow's scrape is shaped by today's open questions.** If the system noticed a contradiction yesterday and never resolved it, today's search queries try to resolve it. The Bright Data spend is targeted, not random.

If memory does not change tomorrow's behaviour or what the user sees, it is just a prettier database. We should not bother.

---

## 2. Vocabulary check — what "confidence" means at each level

I used the word "confidence" sloppily in earlier conversations. There is no single field called `company_confidence`. Let me list every confidence-like number in the current system so we know what we are talking about.

| Where | Field | Range | Set by | Meaning |
|---|---|---|---|---|
| `signals[i].confidence` | float | 0..1 | `analyst_agent` | The LLM's self-rated belief that this signal is real and material. 0.5 is a coin flip. |
| `signals[i].source_credibility` | float | 0..1 | deterministic domain table | How much we trust the source: Reuters 0.95, Reddit 0.50, etc. |
| `bottleneck.confidence` | float | 0..1 | `coordinator_agent` | How sure the coordinator is that the bottleneck is real. |
| `recommendation.conviction` | float | 0..1 | `recommendation_agent` | How decisively the signals point in one direction for the verdict. |
| `news_item.importance_score` | float | uncapped | deterministic ranker | `credibility * recency * signal_link_bonus * class_boost`. |
| `calibration.hit_rate_30d` | float | 0..1 | derived | Of past similar signals that matured, what share moved in the predicted direction. |
| `catalyst.confidence` | float | 0..1 | mostly hand-curated | How sure we are the event will happen on that date. |

**There is no single "company confidence" in the schema.** When I said "today's confidence on HBM shortage was 0.62", I meant: a derived number across the signals supporting that theme — for example the average `signal.confidence * source_credibility` of the signals tied to the theme. This is something we would COMPUTE when memory writes a belief snapshot. It is not an existing field; we would define it.

For the memory layer I'll write "**theme strength**" instead of "confidence" to keep this clean:

> **theme_strength** at scan N = aggregate of `signal.confidence * source_credibility` over all signals currently tied to that theme, weighted by recency. This is a number we compute deterministically and write into the belief snapshot. The LLM does not pick it.

So when the demo timeline shows a line going from 0.55 to 0.81, what's plotted is the theme_strength on each scan date, derived from the signals known at that time.

---

## 3. What a "data point" is in Cognee

This is the most important concept to nail down before designing anything.

In Cognee, a **DataPoint** is a Pydantic class. You define your own data shapes by subclassing `cognee.DataPoint` (or whatever Cognee's current base is — see verification list at the end). The Pydantic fields become properties on a node in the knowledge graph. Fields that point to other DataPoint instances become edges.

Conceptually:

- A `Signal` DataPoint becomes a graph node labelled `Signal`.
- If `Signal` has a field `company: Company`, then Cognee creates a node for the `Company` (if it does not already exist) and an edge between them.
- If `Signal` has a field `supporting_articles: list[NewsItem]`, then Cognee creates one edge per article.

When you call `cognee.add(my_signal)` and then `cognee.cognify()`, the library:

1. Persists the structured graph (nodes + edges) into the configured graph store.
2. Embeds string fields (or content you mark for embedding) into the configured vector store.
3. Tracks data lineage in its own relational store.

So a "data point in Cognee" is **a typed thing you've decided is worth remembering**. Not raw text. Not every news article. A typed object with a clear schema.

This is the lever:

- If we add raw news bodies as DataPoints, the graph fills with noise.
- If we add typed `Signal`, `Theme`, `BeliefSnapshot`, `Contradiction`, `UserNote` DataPoints, the graph stays meaningful and queries return the right things.

We design the schemas. The LLM does not invent them.

---

## 4. What goes where — three stores, separate jobs

### 4.1 Postgres (Neon) — what we already have

This stays the source of truth for facts:

- `signals` (rows inside `company_scans.extracted_signals`)
- `scans`, `news_items`, `recommendations`, `bottlenecks`, `company_exposures`
- `catalysts`, `signal_history`, `quotes_cache`
- `derived_exposures`

If a number can be wrong, this is where the right answer lives. Cognee references these by ID, never duplicates them.

### 4.2 Cognee's graph store — relationships and concepts that EVOLVE

This is the part Cognee uniquely adds.

We define these DataPoint subclasses (Pydantic classes that Cognee turns into graph nodes):

- **Company** — `name`, `ticker`, `sector`. Already in Postgres; in the graph it is the connecting hub.
- **Signal** — one node per `signal_id` from the analyst output. Fields: `headline`, `detail`, `lens`, `direction`, `confidence`, `source_credibility`, `first_seen_at`, `scan_id`. Edges: `about_company`, `cites_article` (one per news source).
- **Theme** — emergent cluster. Fields: `name`, `description`, `created_at_scan_id`, `tags`. Edges: `member_signal` (many), `affects_company` (many).
- **BeliefSnapshot** — one node per (theme, company, scan_id). Fields: `theme_strength`, `severity`, `direction`, `verdict`, `summary_text`, `as_of_scan_id`, `as_of_date`. Edges: `prev_snapshot` to the (theme, company) snapshot from the previous scan, `about_theme`, `about_company`.
- **OpenQuestion** — created when a contradiction is detected and not yet resolved. Fields: `question_text`, `opened_at_scan_id`, `status` (`open` / `resolved` / `expired`), `resolution_text`. Edges: `between_signal_a`, `between_signal_b`, `resolved_by_signal`.
- **UserNote** — explicit user-facing memory. Fields: `text`, `created_at`, `pinned_tickers`, `flagged_themes`. (See section 8 on whether to bother without auth.)

The edges between these are where the value lives:

- `Signal --restates_of--> Signal` (today's signal is a re-state of yesterday's; the LLM emits this when it sees a near-duplicate).
- `Signal --contradicts--> Signal` (corresponding to existing `Contradiction` records).
- `BeliefSnapshot --prev--> BeliefSnapshot` (the literal timeline of a thesis).
- `Theme --propagates_to--> Company` (NVIDIA's HBM shortage propagates to Vertiv via cooling demand — the graph keeps that chain).

### 4.3 Cognee's vector store — semantic retrieval

What gets embedded:

- The text fields of `Signal` (headline + detail).
- The text fields of `Theme` (name + description).
- The `summary_text` field of `BeliefSnapshot` — a 2-3 sentence LLM-written narrative.
- The body of each `NewsItem` that at least one signal cites — not every scraped article.
- `UserNote.text`.

What does NOT get embedded:

- Raw Bright Data SERP HTML or JSON payloads. Stays in `company_scans.raw_results`.
- Reddit/X profile-page social items that never made it into a signal. Stays in `news_items` for one-click access.
- Per-quote OHLC arrays. Stays in `quotes_cache`.

The vector store's job is to answer "what was similar?" or "what did we say about X?" — not to mirror the database.

---

## 5. Day-by-day flow — concretely

This is what happens on Wednesday after a Tuesday scan already produced beliefs.

### Step A — pre-scrape (before any Bright Data call)

The pipeline asks Cognee: "Give me the open questions and weak-but-rising themes for NVIDIA as of Tuesday."

This is a graph query: find `OpenQuestion` nodes connected to NVIDIA with `status='open'`, and `BeliefSnapshot` nodes from the last scan where `theme_strength` is rising and at least one supporting signal had `direction_change`.

The result is a small list of natural-language strings. These get inserted into `query_gen.generate_queries` as **extra search templates** for today's scrape:

> Yesterday's open question: "Is Samsung's HBM expansion announcement credible?"
> Today's added query: `"Samsung HBM expansion" credibility analyst response`

This is the most important behaviour change. Without memory, the scrape is the same every day. With memory, the scrape is **targeted at uncertainty**.

### Step B — during analyst extraction

When the analyst_agent processes today's snippets for NVIDIA, the prompt context now includes:

> "As of Tuesday, the active themes for NVIDIA were:
> - HBM_shortage_2026 (theme_strength 0.62, supporting signals: sig_a, sig_b, sig_c)
> - blackwell_ramp (theme_strength 0.78, supporting signals: sig_d, sig_e)
> Open questions: 'Is Samsung HBM expansion credible?'
> Today's snippets:
> ..."

For each new signal it extracts, the analyst's structured output now includes an extra field:

```
relates_to_theme: "HBM_shortage_2026" | "blackwell_ramp" | "<new theme name + description>" | null
restates_of: "sig_a" | null
```

These two LLM decisions are the only ones that need narrative judgement. Everything else is deterministic.

### Step C — after coordinator + recommendation

The coordinator runs as today. After it finishes, a small deterministic post-step writes:

- For each `Theme`: gather all the signals that link to it via `relates_to_theme`. Compute `theme_strength` = recency-weighted sum of `signal.confidence * source_credibility`. Write a `BeliefSnapshot(theme, primary_company, scan_id)`.
- For each previous `BeliefSnapshot` for the same (theme, company), connect a `prev_snapshot` edge to the new one.
- If the new `theme_strength` is at least 0.15 higher than the previous snapshot, mark `change_type='escalating'`. If at least 0.15 lower, `change_type='cooling'`. Direction flips set `change_type='flipped'`.

Then a one-shot LLM call: "Write a 2-3 sentence summary of how this theme has evolved across the last 3 snapshots." This becomes `BeliefSnapshot.summary_text` and gets embedded.

### Step D — at verdict time

The `recommendation_agent` input is extended with the latest BeliefSnapshots for the primary. The prompt becomes:

> "Recent belief trajectory for NVIDIA:
> - HBM_shortage_2026: strength 0.62 → 0.78 → 0.81 over the last 3 scans, escalating
> - blackwell_ramp: stable at 0.78
> ..."

A verdict produced with this context reads very differently from one produced cold. Same JSON shape, better grounding.

---

## 6. What is automatic, what the LLM decides

Strict separation. The LLM should not be deciding the schema or what to persist.

| Action | Decided by |
|---|---|
| Create a `Signal` DataPoint for each new `signal_id` | Deterministic |
| Embed Signal.headline + detail | Deterministic |
| Compute `theme_strength` for a BeliefSnapshot | Deterministic formula |
| Decide if a new signal **restates** an old one | LLM, output is a `signal_id` or null |
| Decide which **theme** a new signal belongs to | LLM, output is a theme name or "new" |
| If LLM says "new theme", propose theme name + description | LLM, but only when the new-theme flag is set |
| Open an `OpenQuestion` when a contradiction is detected | Deterministic — done by the existing `reinforce_signals` pass |
| Close an `OpenQuestion` (mark resolved) | LLM, but only when a signal explicitly references the open question's keywords |
| Write the BeliefSnapshot `summary_text` paragraph | LLM, single sentence-budget-bounded call |

Two things the LLM is good at: linking (restates_of) and clustering (theme assignment). Two things it is bad at: numbers and schema. We keep it on the linking and clustering side.

---

## 7. The actual Cognee functions we will call

This is what the integration code will literally use. Keep this honest. Where I am unsure, I have flagged it explicitly in section 12.

### Initial setup

```python
import cognee
import os

# Cognee reads config from env vars. The basics:
# - LLM_API_KEY            (the model Cognee uses to extract entities + write summaries)
# - LLM_PROVIDER           (azure, openai, anthropic, etc.)
# - LLM_MODEL              (the model name)
# - EMBEDDING_PROVIDER, EMBEDDING_MODEL
# - VECTOR_DB_PROVIDER     (lancedb default, qdrant, etc.)
# - GRAPH_DATABASE_PROVIDER (networkx default, neo4j, kuzu, etc.)
# - DB_PROVIDER, DB_HOST, DB_NAME, DB_USERNAME, DB_PASSWORD (Cognee's own
#   relational store for lineage — separate from our Neon Postgres)
```

For v0.4 we use the defaults (LanceDB + NetworkX + local SQLite for lineage) so we do not introduce new infra during the build. That is fine — Cognee runs in-process. We point its `LLM_*` env vars at the same Azure deployment we use for our agents.

### Defining a custom DataPoint

```python
from cognee import DataPoint
from typing import Optional

class Company(DataPoint):
    name: str
    ticker: Optional[str] = None
    sector: Optional[str] = None
    metadata: dict = {"index_fields": ["name"]}  # which fields to embed

class Signal(DataPoint):
    signal_id: str
    headline: str
    detail: str
    lens: str
    direction: str
    confidence: float
    source_credibility: float
    first_seen_at: str
    scan_id: int
    about_company: Company  # becomes an edge
    metadata: dict = {"index_fields": ["headline", "detail"]}

class Theme(DataPoint):
    name: str
    description: str
    created_at_scan_id: int
    member_signals: list[Signal] = []
    metadata: dict = {"index_fields": ["name", "description"]}

class BeliefSnapshot(DataPoint):
    as_of_scan_id: int
    as_of_date: str
    theme_strength: float
    severity: float
    direction: str
    verdict: Optional[str] = None
    summary_text: str
    about_theme: Theme
    about_company: Company
    prev_snapshot: Optional["BeliefSnapshot"] = None
    metadata: dict = {"index_fields": ["summary_text"]}
```

The `metadata: {"index_fields": [...]}` line is how Cognee knows which text fields to embed. Plain numeric fields like `confidence` are stored as node properties only, not embedded.

### Adding data

```python
# After a scan finishes:
await cognee.add(
    [signal_obj_1, signal_obj_2, ...],          # any list of DataPoint instances
    dataset_name="constraintalpha_signals",
)
await cognee.add([theme_obj, ...], dataset_name="constraintalpha_themes")
await cognee.add([snapshot_obj, ...], dataset_name="constraintalpha_beliefs")
```

The `dataset_name` is Cognee's namespace. We use a fixed name per type so we can prune or rebuild a category in isolation.

### Building the graph

```python
await cognee.cognify(datasets=["constraintalpha_signals",
                               "constraintalpha_themes",
                               "constraintalpha_beliefs"])
```

This is the step that:
- Persists the typed nodes + their explicit edges (from Pydantic relationships).
- Optionally runs Cognee's built-in entity extractor over the indexed text fields, which can discover additional implicit edges. For us, the explicit edges are enough — we may turn the implicit extraction off if it adds noise. (See verification list.)
- Embeds the indexed fields.

### Querying

Cognee exposes a few search types. The two we care about:

```python
from cognee.modules.search.types import SearchType

# Graph reasoning question: "How has the HBM shortage thesis evolved?"
hits = await cognee.search(
    query_type=SearchType.GRAPH_COMPLETION,
    query_text="How has the HBM shortage thesis for NVIDIA evolved over the last 3 scans?",
)

# Semantic recall: "What did we say about TSMC capacity recently?"
hits = await cognee.search(
    query_type=SearchType.RAG_COMPLETION,
    query_text="What was our most recent view on TSMC capacity constraints?",
)

# Structured insights / graph traversal
hits = await cognee.search(
    query_type=SearchType.INSIGHTS,
    query_text="Find themes that affect both NVIDIA and SK Hynix.",
)
```

The exact return shape varies by search type. `GRAPH_COMPLETION` and `RAG_COMPLETION` return a natural-language answer plus the retrieved nodes that grounded it. `INSIGHTS` returns structured triples (subject, predicate, object).

### Pruning

For dev/demo resets:

```python
# Drop everything Cognee added.
await cognee.prune.prune_data()
await cognee.prune.prune_system(metadata=True)
```

Useful when iterating on schemas during the build.

---

## 8. What we do NOT store

This is as important as what we do store.

- **Every news article body.** Only the cited ones go to the vector store. The rest stay in our `news_items` table, retrievable by company.
- **Every signal across every scan as a fresh node.** If the LLM says "this signal restates_of `sig_abc`", we add a `restates_of` edge instead of creating a duplicate node. The graph stays clean.
- **Every Bright Data raw payload.** Stays in `company_scans.raw_results` JSONB, never enters Cognee.
- **Per-day OHLC arrays.** Stays in `quotes_cache`.
- **`UserNote` without auth.** With no user accounts in v0.3, a "personal memory" demo is a fake story — one device's localStorage is not a memory layer. Defer to v0.5 when auth lands.

The rule of thumb:

> If it does not change tomorrow's agent reasoning OR show up in a user-facing query, it does not belong in Cognee.

---

## 9. The user-visible call to action

Memory that the user cannot see is a wasted feature. The demo needs one clear page.

### Primary CTA — "Thesis Tracker"

A new route `/thesis/[id]` showing one specific theme over time. For the demo: pick HBM shortage.

Top of page:
- Theme name: "HBM shortage thesis"
- Status pill: "Escalating" / "Cooling" / "Resolved" / "Open" (driven by the latest `BeliefSnapshot.change_type`)
- One-paragraph narrative written by the LLM at the latest scan, summarising the journey.

Then a timeline:
- X-axis: scan dates (we have one today, the demo would benefit from running a second scan a day later to populate at least two points).
- One line per company involved in the theme. Y-axis is `theme_strength` per (theme, company).
- Markers on dates where the LLM marked `change_type='escalating'` or `'flipped'` or `'resolved'`.

Below the timeline, an evidence drawer:
- Every `Signal` that links to this theme, grouped by company and date.
- Click expands to the full signal detail with source URLs.

A "Why did the verdict change?" callout:
- The verdict on the primary company at scan 1 was X, at scan 2 is Y. Beside it, the BeliefSnapshot trajectory. The user sees that the verdict changed BECAUSE the theme moved, not because the LLM rolled the dice.

### Secondary CTA — "What changed in memory today?"

A small panel on the main dashboard, fed by a query like:
> "Show me belief snapshots whose `change_type` was set today, for the active primary."

Five-row max list. Each row is the theme name + delta arrow + new strength + one-line LLM narration ("HBM shortage strength rose from 0.62 to 0.78 after Micron's analyst signal corroborated the existing NVIDIA capacity constraint").

### Tertiary CTA — "Memory Inspector" (debug-friendly)

A simple `/memory` page that lists the most recent additions to the graph: new themes detected, contradictions opened, contradictions resolved, restates_of edges added. Acts as a live ticker during the demo. Very cheap to build because every Cognee write can append a row to a `memory_events` Postgres table.

If we ship one CTA, ship the Thesis Tracker. If we ship two, add the secondary panel — it makes the dashboard feel alive every time the user refreshes.

---

## 10. Minimum slice to ship — ordered

If we ship one slice of this, it goes in this order. Each step works without the next.

1. **Wire Cognee into the pipeline.** Add the package, set env vars, define `Company`, `Signal`, `Theme`, `BeliefSnapshot` as DataPoints. After every existing `synthesize_scan` run, push the typed objects into Cognee and call `cognify`. Verify with `cognee.search` from a script. **No UI yet.** [~4 hours]

2. **Theme detection at scan time.** Add the one extra LLM call after the analyst that maps each new signal to either an existing theme name or "create new". Persist Theme nodes. Compute `theme_strength` deterministically and write `BeliefSnapshot`. [~3 hours]

3. **Run a second scan against the same NVIDIA primary.** Even an immediate re-run will produce two timestamps in the graph, which is what the demo needs. [~30 minutes]

4. **Thesis Tracker page.** Backend endpoint `GET /api/thesis/{theme_id}` returns the timeline + signals + LLM narrative. Frontend page renders the chart, the narrative, the evidence drawer. [~6 hours]

5. **"What changed today" panel on the dashboard.** [~2 hours]

6. **Memory Inspector** if there is time. [~2 hours]

Total: roughly two days of focused work for a complete, demoable slice. Steps 1–4 are the floor.

---

## 11. What "company confidence" means in this design — final restatement

We don't store one number called company confidence. We store:

- `signal.confidence` — per signal, from the analyst. (Already exists.)
- `signal.source_credibility` — per signal, deterministic. (Already exists.)
- `theme_strength` per (theme, company, scan) — **new**, computed deterministically from the signals tied to the theme.
- `recommendation.conviction` per (company, scan) — already exists.

When the Thesis Tracker shows a line going up, it is plotting `theme_strength` over time for that (theme, company) pair. The LLM does not pick the number. The line going up means: more signals are supporting the theme, the new signals are more confident, and they come from higher-credibility sources.

Whenever we say "memory got more confident" we mean `theme_strength` rose. Whenever we say "the verdict followed", we mean `recommendation.conviction` rose alongside, and the dates line up. That alignment is what the demo proves.

---

## 12. Things to verify before writing code (do not skip)

I am confident about the shape of Cognee, less confident about exact API surface for the latest version. Before we start the integration, do these in order:

1. Install Cognee in a throwaway venv and run their quickstart from the GitHub README:
   - `pip install cognee`
   - The exact import paths (`cognee.DataPoint` vs `cognee.modules.data.processing.document_types.DataPoint` etc.) have shifted between versions. Confirm the import we'll use.
   - Confirm whether `metadata: {"index_fields": [...]}` is the current way to choose which fields embed, or whether it has moved (e.g. `Field(..., embed=True)` style).
2. Confirm `cognee.search(query_type=SearchType.GRAPH_COMPLETION, query_text=...)` returns natural-language plus grounding. The names of `SearchType` members can change. Print the enum.
3. Confirm that the default LLM provider config is read from `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_ENDPOINT`. Some Cognee versions use `OPENAI_API_KEY` directly and need explicit config for Azure.
4. Test one full round trip: `cognee.add` → `cognee.cognify` → `cognee.search` on a five-line toy DataPoint. If that round trip works, the integration is real.
5. Decide whether we want Cognee's built-in entity extraction enabled. It looks for additional entities in indexed text. For our use case, the explicit Pydantic edges are probably enough and the extracted edges may add noise. If it adds noise, turn it off via the pipeline configuration.

If any of the above does not work the way I described, fix this document before writing code — do not blindly proceed.

---

## 13. What this doc is not promising

A few things I am explicitly NOT claiming:

- That Cognee's graph store will scale to a million signals. For v0.4 we have ~150 signals; that's well within hobby scale.
- That belief snapshots will magically beat a hand-coded SQL query. The win is the **graph traversal** ("show me themes that affect both NVIDIA and TSMC") and the **semantic recall** ("what did we say about X"), not raw speed.
- That the LLM's theme clustering will be perfectly stable across days. It will sometimes propose a near-duplicate theme name. We need a deduplication pass — likely: if the new proposed theme name has cosine similarity > 0.85 to an existing theme's embedding, merge into existing.
- That this lets us skip authentication. Cross-session memory of a single workspace works without auth. Per-user memory does not.

If the user wants to push back on any of the above, that conversation should happen before we touch code.
