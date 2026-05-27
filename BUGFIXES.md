# BUGFIXES.md

Reverse-chronological log of backend bugs fixed during the migration to v0.2.0.
Each entry: **Problem** / **Root Cause** / **Solution** / **Files**.

---

## B1 — Duplicate cache for the same company under different names

### Problem
Two cache JSON files existed for the same companies:
- `amd.json` (4 signals) AND `advanced_micro_devices.json` (6 signals)
- `tsmc.json` (9 signals) AND `taiwan_semiconductor_manufacturing_company.json` (4 signals)

These appeared as separate entries in the picker and sidebar, splitting signals and
confusing the user.

### Root Cause
`backend/app/services/cache.py::_company_key()` normalised spacing and case but had
no concept of aliases. The ecosystem agent emits the short `search_name` ("AMD",
"TSMC") on one scan and the legal name ("Advanced Micro Devices", "Taiwan
Semiconductor Manufacturing Company") on another. Each form hashed to a different
filename.

### Solution
Replaced the file-based key with a DB-backed `companies` table that has an
`aliases text[]` column. `find_company_by_name_or_alias()` resolves any known form
(name / search_name / ticker / alias) to a single canonical row. The ecosystem
seed in `app/data/ecosystem_seed.py` ships the canonical name + every alias the
LLM has been observed to produce.

### Files
- `backend/app/db/models.py` (Company.aliases)
- `backend/app/db/repositories.py` (find_company_by_name_or_alias, upsert_company)
- `backend/app/data/ecosystem_seed.py` (canonical list with aliases)
- `backend/app/services/cache.py` (rewritten to use repositories)

---

## B2 — Cache-hit branch dropped `query_count` and `result_count`

### Problem
On a cache hit, the SSE `scrape_done` event reported `result_count=0`, even when
the cached snapshot had dozens of results.

### Root Cause
`pipeline.scrape_company` returned `{"company_name", "company_ticker", "results",
"from_cache"}` without `query_count` / `result_count`. The downstream emitter
read those fields via `.get(..., 0)`, defaulting to zero.

### Solution
Return the counters from the cached snapshot when serving a cache hit. After the
DB migration, the snapshot is a `CompanyScan` row and the counters are columns,
so the path is now direct.

### Files
- `backend/app/services/pipeline.py` (scrape_company cache-hit branch)

---

## B3 — `is_fresh` was always called with `tier="early"` (6h)

### Problem
The cache was invalidated every 6 hours even for structural data (financial,
macro) that the system itself documents as fresh for 5–7 days. Wasted Bright
Data + LLM budget on re-scraping data that hadn't materially changed.

### Root Cause
`pipeline.scrape_company` passed `tier="early"` unconditionally, claiming "use
the most aggressive tier since all tiers cache together." That defeated the
per-tier freshness table in `cache.FRESHNESS_HOURS`.

### Solution
Switched the call site to `tier="confirm"` (12h), which is the natural cadence
for a daily-scan product. Per-tier freshness is preserved in `cache.is_fresh()`
for any future caller that wants finer control.

### Files
- `backend/app/services/pipeline.py` (scrape_company call site)
- `backend/app/services/cache.py` (FRESHNESS_HOURS retained)

---

## B4 — Ticker fallback corrupted international queries

### Problem
For international companies without a US ticker, queries that used the
`{ticker}` placeholder produced garbage:
- `"SK Hynix Inc."` → ticker `"SK"`
- `"Taiwan Semiconductor..."` → ticker `"TAIWAN"`
- `"Samsung Electronics Co., Ltd."` → ticker `"SAMSUNG"`

These polluted sentiment / insider / financial lens searches, returning low-quality
or empty results.

### Root Cause
`query_gen.generate_queries`:
```python
ticker = company_ticker or company_name.split()[0].upper()
```
The fallback wasn't a ticker — it was the first word of the company name. The
INSIDER and FINANCIAL lenses always interpolated `{ticker}` into their templates.

### Solution
Removed the fallback entirely. If `company_ticker` is `None`, the generator now
skips any template whose `q` or `url` contains `{ticker}`. The company gets fewer
queries instead of polluted ones.

### Files
- `backend/app/services/query_gen.py` (generate_queries)

---

## B5 — `source_urls` empty on ~83% of extracted signals (RECORDED, NOT FIXED)

### Problem
Only 1 of 6 NVIDIA signals had a populated `source_urls` array despite the
prompt explicitly instructing the LLM to copy URLs from the input snippets.

### Root Cause
The analyst agent's LLM doesn't reliably comply with the URL-copying instruction.
Out of scope for v0.

### Solution (workaround)
The news ranker (`app/services/news_ranker.py`) does NOT depend on
`signal.source_urls`. It extracts news items directly from `raw_content`
(SERP JSON) and links signals to news by **headline keyword overlap** instead.
This sidesteps the LLM's failure mode entirely.

### Files
- `backend/app/services/news_ranker.py` (link by keyword, not URL)
- LLM prompt left unchanged; will revisit if v0.3 needs URL-anchored signals.
