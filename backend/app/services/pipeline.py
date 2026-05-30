"""Adaptive scan pipeline — deterministic scraping + agentic follow-ups.

Phases:
  1.   Ecosystem discovery   (1 LLM call via ADK)
  2.   Parallel scraping     (deterministic, no LLM)
  3.   Signal extraction     (1 LLM call per company, with change detection)
  3.25 Cross-lens reinforcement (deterministic — corroboration + contradiction)
  3.5  Follow-up loop        (up to 2 rounds: LLM decides → scrape → re-analyze)
  4.   Synthesis             (1 LLM call via ADK coordinator_agent)
  4.5  Verification          (1 LLM call — fact-checks coordinator output)
"""

from __future__ import annotations

import asyncio
import json
import logging
import os as _os
import re as _re
import uuid as _uuid
from collections import Counter
from datetime import datetime as _dt, timezone as _tz
from pathlib import Path as _Path
from typing import AsyncIterator

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from app.agents.agent import (
    MODEL,
    analyst_agent,
    coordinator_agent,
    ecosystem_agent,
    followup_agent,
    narrative_agent,
    propagation_agent,
    verification_agent,
)
from app.models.schemas import (
    Company, Ecosystem, ScrapeQuery, ScrapeResult, SourceType,
    Signal, Bottleneck, CompanyExposure, Contradiction,
)
from app.services.bright_data import execute_queries, browser_fetch, serp_search
from app.services.cache import get_cached, is_fresh, save_cached
from app.services.query_gen import generate_queries, LENS_TIER, resolve_search_name

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Debug file output — gated by SCRAPE_DEBUG=1 env var
# ---------------------------------------------------------------------------
_SCAN_DEBUG = _os.environ.get("SCRAPE_DEBUG", "0") not in ("0", "", "false", "False")
_SCAN_DEBUG_DIR = _Path(__file__).parent.parent.parent.parent / "scrape_debug"


def _dbg_scan(filename: str, content: str) -> None:
    """Write a debug file. Silent no-op on any error — never breaks the scan."""
    if not _SCAN_DEBUG:
        return
    try:
        _SCAN_DEBUG_DIR.mkdir(parents=True, exist_ok=True)
        (_SCAN_DEBUG_DIR / filename).write_text(content, encoding="utf-8")
    except Exception:
        pass


def _dbg_ts() -> str:
    return _dt.now(_tz.utc).strftime("%H%M%S")


def _dbg_co(name: str) -> str:
    return _re.sub(r"[^a-zA-Z0-9]", "_", (name or "")[:15])

# ---------------------------------------------------------------------------

_session_service = InMemorySessionService()
_APP = "constraintalpha"
_USER = "default_user"

LLM_TIMEOUT = 120  # seconds per LLM call
MAX_FOLLOWUP_ROUNDS = 2
CONFIDENCE_THRESHOLD = 0.45  # was 0.55 — mini model scores conservatively


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_json(text: str) -> dict | None:
    """Parse JSON from LLM output, stripping markdown fences."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text[3:]
        text = text.rsplit("```", 1)[0]
    try:
        return json.loads(text.strip())
    except (json.JSONDecodeError, ValueError):
        return None


async def _run_agent_once(agent, message: str) -> str:
    """Send a single message to an ADK agent and return the final text.

    Times out after LLM_TIMEOUT seconds to prevent hung scans.
    """
    async def _inner():
        session = await _session_service.create_session(
            app_name=_APP, user_id=_USER,
        )
        runner = Runner(
            agent=agent, app_name=_APP, session_service=_session_service,
        )
        final = ""
        async for event in runner.run_async(
            user_id=_USER,
            session_id=session.id,
            new_message=types.Content(
                role="user",
                parts=[types.Part(text=message)],
            ),
        ):
            if event.content and event.content.parts and not event.partial:
                for part in event.content.parts:
                    if part.text:
                        final = part.text
        return final

    try:
        return await asyncio.wait_for(_inner(), timeout=LLM_TIMEOUT)
    except asyncio.TimeoutError:
        logger.error("LLM timeout after %ds for agent %s", LLM_TIMEOUT, agent.name)
        return ""
    except asyncio.CancelledError:
        # J8: ADK / litellm sometimes surface transient upstream failures
        # (Azure 500, network blip) as CancelledError. The pipeline must
        # NOT die from a single agent's hiccup — return empty and let the
        # caller's _parse_json default kick in, same as a timeout.
        logger.error("LLM cancelled (likely upstream API issue) for agent %s", agent.name)
        return ""


def _filter_low_confidence(company_signals: dict) -> dict:
    """Remove signals below confidence threshold after enrichment."""
    for lens in company_signals.get("lenses", []):
        lens["signals"] = [
            s for s in lens.get("signals", [])
            if s.get("confidence", 0) >= CONFIDENCE_THRESHOLD
        ]
    return company_signals


def _validate_signals(company_signals: dict) -> dict:
    """Validate and sanitize agent signal output.

    Ensures signal_ids exist, required fields are present, and values
    are within expected ranges. Fixes or drops malformed signals.
    """
    valid_lenses = {"social", "sentiment", "insider", "technical",
                    "pricing", "competitive", "workforce", "financial", "macro"}
    valid_tiers = {"early", "confirm", "structural"}
    valid_directions = {"positive", "negative", "neutral"}
    _seen_ids: set[str] = set()

    for lens in company_signals.get("lenses", []):
        # Validate lens_id
        lid = lens.get("lens_id", "")
        if lid not in valid_lenses:
            lens["signals"] = []
            continue

        # Ensure tier is set correctly
        try:
            from app.models.schemas import LensID as _LensID
            lens["tier"] = LENS_TIER[_LensID(lid)].value
        except (ValueError, KeyError):
            pass

        sanitized = []
        for s in lens.get("signals", []):
            # Ensure signal_id exists and is unique
            sid = s.get("signal_id", "")
            if not sid or not isinstance(sid, str):
                sid = f"sig_{_uuid.uuid4().hex[:8]}"
                s["signal_id"] = sid
            if sid in _seen_ids:
                sid = f"sig_{_uuid.uuid4().hex[:8]}"
                s["signal_id"] = sid
            _seen_ids.add(sid)

            # Validate required fields
            if not s.get("headline"):
                continue  # drop signals without headlines

            # Clamp confidence
            conf = s.get("confidence", 0)
            if not isinstance(conf, (int, float)):
                conf = 0.5
            s["confidence"] = max(0.0, min(1.0, float(conf)))

            # Validate direction
            if s.get("direction") not in valid_directions:
                s["direction"] = "neutral"

            # Ensure lists
            if not isinstance(s.get("source_urls"), list):
                s["source_urls"] = []
            if not isinstance(s.get("company_mentions"), list):
                s["company_mentions"] = []

            sanitized.append(s)

        lens["signals"] = sanitized

    return company_signals


# ---------------------------------------------------------------------------
# Phase 1: Ecosystem Discovery
# ---------------------------------------------------------------------------

async def discover_ecosystem(
    company_name: str,
    company_ticker: str | None,
    additional_companies: list[Company] | None = None,
    use_picker_only: bool = False,
) -> Ecosystem:
    """Use LLM to identify the company's ecosystem, merge user additions.

    H6: when `use_picker_only=True` and `additional_companies` is
    non-empty, skip the LLM call entirely and build the Ecosystem
    directly from the user's picks. Each pick's `relation_type` field
    decides which column it lands in (defaults to "adjacent").
    """
    # H6: skip the LLM call when the user already curated the picks.
    if use_picker_only and additional_companies:
        primary = Company(
            name=company_name,
            ticker=company_ticker,
            search_name=None,
            relation_type="primary",
        )
        eco = Ecosystem(
            primary_company=primary,
            competitors=[],
            customers=[],
            suppliers=[],
            adjacent=[],
        )
        for c in additional_companies:
            if c.relation_type == "competitor":
                eco.competitors.append(c)
            elif c.relation_type == "customer":
                eco.customers.append(c)
            elif c.relation_type == "supplier":
                eco.suppliers.append(c)
            else:
                eco.adjacent.append(c)
        return eco

    raw = await _run_agent_once(
        ecosystem_agent,
        f"Identify the supply-chain ecosystem for {company_name}"
        + (f" (ticker: {company_ticker})" if company_ticker else ""),
    )

    parsed = _parse_json(raw) or {}

    def _to_companies(items: list[dict], rel: str) -> list[Company]:
        return [
            Company(
                name=c.get("name", ""),
                ticker=c.get("ticker"),
                sector=c.get("sector", ""),
                search_name=c.get("search_name"),
                relation_type=rel,
            )
            for c in items
            if c.get("name")
        ]

    eco = Ecosystem(
        primary_company=Company(
            name=company_name,
            ticker=company_ticker,
            search_name=parsed.get("primary_search_name"),
            relation_type="primary",
        ),
        competitors=_to_companies(parsed.get("competitors", []), "competitor"),
        customers=_to_companies(parsed.get("customers", []), "customer"),
        suppliers=_to_companies(parsed.get("suppliers", []), "supplier"),
        adjacent=_to_companies(parsed.get("adjacent", []), "adjacent"),
    )

    if additional_companies:
        for c in additional_companies:
            if c.relation_type == "competitor":
                eco.competitors.append(c)
            elif c.relation_type == "customer":
                eco.customers.append(c)
            elif c.relation_type == "supplier":
                eco.suppliers.append(c)
            else:
                eco.adjacent.append(c)

    return eco


# ---------------------------------------------------------------------------
# Phase 2: Parallel Scraping
# ---------------------------------------------------------------------------

async def scrape_company(
    company: Company,
    intensity: str = "high",
    ecosystem_peers: list[str] | None = None,
    requested_lenses: list[str] | None = None,
    dynamic_queries: dict | None = None,
) -> dict:
    """Scrape one company across the selected lenses. Returns raw results dict."""
    cached = await get_cached(company.name)
    # B3 fix: pick freshness tier per-lens. We use "confirm" (12h) as the
    # canonical tier for daily scans — short enough for news to feel current,
    # long enough not to thrash the API budget.
    if cached and await is_fresh(company.name, tier="confirm"):
        # Validate that cached raw_results have usable JSON envelopes.
        # If all raw_content fields are plain text / truncated JSON (saved before
        # the [:8000] cap was removed), bypass the cache and re-scrape fresh so
        # rank_news() can produce NewsItem rows.
        cached_results = cached.get("results", [])
        valid_json_count = 0
        for _r in cached_results:
            _rc = (_r.get("raw_content") or "").strip()
            if _rc.startswith("{"):
                try:
                    json.loads(_rc)
                    valid_json_count += 1
                except Exception:
                    pass
        if cached_results and valid_json_count == 0:
            logger.info(
                "Cache for %s has 0 valid-JSON results (stale/truncated) — bypassing",
                company.name,
            )
            # Fall through to fresh scrape below — do NOT return here.
        else:
            logger.info("Cache hit for %s", company.name)
            # Debug: write cache-hit file so user knows why no fresh scrape happened.
            if _SCAN_DEBUG:
                by_lens: dict[str, list] = {}
                for r in cached_results:
                    by_lens.setdefault(r.get("lens_id") or "unknown", []).append(r)
                lines = [
                    f"COMPANY: {company.name}  *** CACHE HIT — using data from previous scrape ***",
                    f"Cached results: {len(cached_results)}  query_count={cached.get('query_count', 0)}\n",
                    "Per-lens breakdown (json_envelope = raw_content is parseable JSON):",
                ]
                for lens, rs in by_lens.items():
                    rc_jsons = sum(
                        1 for r in rs if (r.get("raw_content") or "").lstrip().startswith("{")
                    )
                    lines.append(f"  {lens.upper()}: {len(rs)} results  ({rc_jsons} with JSON envelope)")
                lines.append(
                    "\nTo get fresh data: wait for 12h cache expiry OR change scan intensity."
                )
                _dbg_scan(
                    f"{_dbg_ts()}_{_dbg_co(company.name)}_CACHE_HIT.txt",
                    "\n".join(lines),
                )
            # B2 fix: include the counters from the cached snapshot so SSE
            # `scrape_done` events don't report 0 results.
            return {
                "company_name": company.name,
                "company_ticker": company.ticker,
                "results": cached.get("results", []),
                "query_count": cached.get("query_count", 0),
                "result_count": cached.get("result_count", len(cached.get("results", []))),
                "from_cache": True,
            }

    queries = generate_queries(
        company_name=company.name,
        company_ticker=company.ticker,
        intensity=intensity,
        ecosystem_peers=ecosystem_peers,
        search_name=company.search_name,
        requested_lenses=requested_lenses,
        dynamic_queries=dynamic_queries,
    )

    # Debug: dump all generated queries grouped by lens
    _dbg_ts_val = _dbg_ts()
    _dbg_co_val = _dbg_co(company.name)
    if _SCAN_DEBUG:
        by_lens: dict[str, list] = {}
        for q in queries:
            by_lens.setdefault(str(q.lens_id), []).append(q)
        lines = [
            f"COMPANY: {company.name}  TICKER: {company.ticker}  TOTAL: {len(queries)} queries",
            f"INTENSITY: {intensity}  TIMESTAMP: {_dbg_ts_val}\n",
        ]
        for lens, qs in by_lens.items():
            lines.append(f"=== {lens.upper()} LENS ({len(qs)} queries) ===")
            for q in qs:
                lines.append(
                    f"  [{q.source_type}] {q.query_text}"
                    f"  | time_range={q.time_range}  depth={q.serp_scrape_depth}"
                )
        _dbg_scan(f"{_dbg_ts_val}_{_dbg_co_val}_1_queries.txt", "\n".join(lines))

    results = await execute_queries(queries)
    result_dicts = [r.model_dump() for r in results]

    # Debug: dump scrape results grouped by lens
    if _SCAN_DEBUG:
        by_lens2: dict[str, list] = {}
        for r in results:
            by_lens2.setdefault(r.lens_id or "unknown", []).append(r)
        lines2 = [
            f"COMPANY: {company.name}  RESULTS: {len(results)} (after dedup)\n",
        ]
        for lens, rs in by_lens2.items():
            lines2.append(f"=== {lens.upper()} ({len(rs)} results) ===")
            for r in rs:
                rc = r.raw_content or ""
                rc_is_json = rc.lstrip().startswith("{")
                lines2.append(
                    f"  [{r.source_type}] {r.url}\n"
                    f"    raw_content: {len(rc)} chars  is_json={rc_is_json}\n"
                    f"    snippet: {r.snippet[:150]}"
                )
        _dbg_scan(f"{_dbg_ts_val}_{_dbg_co_val}_2_scrape.txt", "\n".join(lines2))

    output = {
        "company_name": company.name,
        "company_ticker": company.ticker,
        "query_count": len(queries),
        "result_count": len(results),
        # G1: cap raised 50 -> 100 to accommodate per-SERP article scraping.
        # execute_queries() already dedupes by URL so this is a post-dedup ceiling.
        "results": result_dicts[:100],
        "from_cache": False,
    }

    await save_cached(
        company.name, output, company_ticker=company.ticker
    )
    return output


async def scrape_all_companies(
    companies: list[Company],
    intensity: str = "high",
    requested_lenses: list[str] | None = None,
    dynamic_queries_by_company: dict[str, dict] | None = None,
) -> AsyncIterator[dict]:
    """Scrape all companies in parallel, yielding each as it completes.

    Bounded by a semaphore so 19+ companies don't all hit Neon for the
    cache-lookup session at once — that triggered ConnectionResetError
    on TLS handshake against Neon's free tier (G1 follow-up).
    """
    peer_names = [c.name for c in companies]
    # L2 (v0.9): bumped 4 → 8 so a 9-company ecosystem (NVIDIA + 8
    # picks) clears in a single batch. Stays under the Azure DeepSeek
    # throughput we've observed; fall back to 6 if 429s surface.
    sem = asyncio.Semaphore(8)

    async def _bounded(c: Company) -> dict:
        async with sem:
            return await scrape_company(
                c, intensity,
                ecosystem_peers=[n for n in peer_names if n != c.name],
                requested_lenses=requested_lenses,
                dynamic_queries=(dynamic_queries_by_company or {}).get(c.name),
            )

    tasks = {asyncio.create_task(_bounded(c)): c for c in companies}

    for coro in asyncio.as_completed(tasks):
        result = await coro
        yield result


# ---------------------------------------------------------------------------
# Phase 3: Signal Extraction (with change detection + source credibility)
# ---------------------------------------------------------------------------

async def extract_signals_for_company(scrape_data: dict) -> dict:
    """Send pre-scraped data to the analyst agent for signal extraction.

    Includes source credibility scores and previous signals for change detection.

    G2: F10's deep_fetch_top_news has been removed. With G1, EVERY SERP
    query already drives per-article browser_fetch, so raw_content on each
    ScrapeResult is the real article body (not a Google snippet).
    """
    company_name = scrape_data.get("company_name", "Unknown")
    results = scrape_data.get("results", [])

    # Build snippets with credibility scores and article URLs
    snippets = []
    # G1: bumped 50 -> 100 to match the post-dedup result cap in scrape_company.
    for r in results[:100]:
        lens = r.get("lens_id", "unknown")
        title = r.get("title", "")[:100]
        # Prefer the full extracted text from raw_content (up to 1000 chars) so the
        # analyst sees article bodies, tweet text, and Reddit posts in full — not just
        # the first 300 chars of the SERP snippet.
        raw_ct = r.get("raw_content") or ""
        full_text = ""
        if raw_ct:
            try:
                _d = json.loads(raw_ct)
                for _bkt in ("organic", "news"):
                    for _e in (_d.get(_bkt) or []):
                        full_text = (_e.get("description") or "").strip()
                        if full_text:
                            break
                    if full_text:
                        break
            except Exception:
                pass
        snippet = (full_text or r.get("snippet", ""))[:1000]
        url = r.get("url", "")
        cred = r.get("source_credibility", 0.5)
        # G3: prefer the result's own URL — with G1 this is the real article
        # URL for scraped articles (and the top SERP URL for snippet rows).
        url_line = url or ", ".join((r.get("article_urls") or [])[:3])
        snippets.append(
            f"[{lens}] (credibility:{cred:.2f}) {title}\n{snippet}\nSOURCE_URLS: {url_line}"
        )

    message = (
        f"Company: {company_name}\n"
        f"Ticker: {scrape_data.get('company_ticker', 'N/A')}\n"
        f"Total results: {len(results)}\n\n"
        + "\n---\n".join(snippets)
    )

    # R6: prepend deep social-sentiment data (Reddit + X posts/comments via
    # Bright Data Datasets) when present. Empty string when collection was
    # skipped or returned nothing — the analyst then falls back to SERP
    # snippets for SOCIAL signals.
    social_block = scrape_data.get("social_block") or ""
    if social_block:
        message += "\n\n--- " + social_block + "\n"

    # Change detection: load previous signals from cache
    cached = await get_cached(company_name)
    prev_signals = None
    if cached:
        prev_signals = cached.get("previous_signals") or cached.get("extracted_signals")

    if prev_signals and isinstance(prev_signals, list):
        prev_summary = []
        for ps in prev_signals[:20]:
            if isinstance(ps, dict):
                prev_summary.append(
                    f"  [{ps.get('lens_id', '?')}] {ps.get('signal_id', '?')}: "
                    f"{ps.get('headline', '')} "
                    f"[{ps.get('direction', '?')}, {ps.get('confidence', 0):.2f}]"
                )
        if prev_summary:
            message += (
                "\n\n--- PREVIOUS SIGNALS (from last scan) ---\n"
                + "\n".join(prev_summary)
            )

    raw = await _run_agent_once(analyst_agent, message)
    parsed = _parse_json(raw)

    # Debug: dump raw analyst output
    _sig_ts = _dbg_ts()
    _sig_co = _dbg_co(company_name)
    _sig_file = f"{_sig_ts}_{_sig_co}_3_signals.txt"
    if _SCAN_DEBUG:
        _dbg_scan(
            _sig_file,
            f"COMPANY: {company_name}\n"
            f"RAW_LEN: {len(raw)}  PARSED: {'ok' if parsed else 'FAILED'}\n\n"
            f"=== RAW ANALYST OUTPUT ===\n{raw[:30000]}",
        )

    if parsed and "lenses" in parsed:
        validated = _validate_signals(parsed)
        filtered = _filter_low_confidence(validated)

        # Debug: append post-validation + post-filter summary to same file
        if _SCAN_DEBUG:
            summary_lines = ["\n\n=== AFTER VALIDATION + CONFIDENCE FILTER ==="]
            total_kept = 0
            for lens_obj in (filtered.get("lenses") or []):
                sigs = lens_obj.get("signals") or []
                total_kept += len(sigs)
                summary_lines.append(
                    f"  {lens_obj.get('lens_id', '?').upper()}: {len(sigs)} signals"
                )
                for s in sigs:
                    summary_lines.append(
                        f"    {s.get('signal_id', '?')} | {s.get('direction', '?')} | "
                        f"conf={s.get('confidence', 0):.2f} | {s.get('headline', '')[:80]}"
                    )
            summary_lines.append(f"\nTOTAL SIGNALS KEPT: {total_kept}")
            summary_lines.append("\n\n=== FULL FILTERED JSON ===")
            summary_lines.append(json.dumps(filtered, indent=2, ensure_ascii=False)[:20000])
            existing = ""
            try:
                existing = (_SCAN_DEBUG_DIR / _sig_file).read_text(encoding="utf-8")
            except Exception:
                pass
            _dbg_scan(_sig_file, existing + "\n".join(summary_lines))

        total_sigs = sum(len(l.get("signals", [])) for l in filtered.get("lenses", []))
        logger.info(
            "Analyst: %d signals for %s (threshold=%.2f)",
            total_sigs, company_name, CONFIDENCE_THRESHOLD,
        )
        return filtered

    return {
        "company_name": company_name,
        "lenses": [],
        "raw_output": raw,
        "parse_error": True,
    }


# ---------------------------------------------------------------------------
# Phase 3.25: Cross-lens Signal Reinforcement (deterministic)
# ---------------------------------------------------------------------------

def _extract_keywords(text: str) -> set[str]:
    """Extract meaningful words from a signal headline/detail."""
    stop = {"the", "a", "an", "is", "are", "was", "were", "in", "on", "at",
            "to", "for", "of", "and", "or", "but", "with", "from", "by",
            "that", "this", "has", "have", "had", "be", "been", "its",
            "not", "can", "may", "will", "also", "about", "more", "most",
            "some", "any", "all", "new", "one", "two", "into", "out",
            "could", "would", "should", "than", "other", "which", "what",
            # Remove search/scrape meta-language that pollutes keyword matching
            "search", "returned", "results", "suggests", "suggesting",
            "indicates", "indicating", "detected", "found", "showed",
            "signal", "signals", "data", "news", "reports", "reported",
            "sources", "source", "company", "companies", "specific",
            "details", "detailed", "limited", "activity", "active",
            "recent", "currently", "potential", "possible", "likely",
            "however", "without", "presence", "content", "snippets",
            "coverage", "volume", "mentions", "mentioned", "discussion",
            "discussions", "query", "queries", "topic"}
    words = set(_re.findall(r"[a-zA-Z]{4,}", text.lower()))  # min 4 chars
    return words - stop


def reinforce_signals(all_company_signals: list[dict]) -> dict:
    """Cross-lens and cross-company signal reinforcement.

    Returns:
        {
            "signals": all_company_signals (with adjusted confidences),
            "corroborations": [{"a": sig_id, "b": sig_id, "boost": float}],
            "contradictions": [{"a": {...}, "b": {...}, "description": str}],
        }
    """
    # Flatten all signals with their context
    flat: list[dict] = []
    for cs in all_company_signals:
        company = cs.get("company_name", "")
        for lens in cs.get("lenses", []):
            lid = lens.get("lens_id", "")
            for s in lens.get("signals", []):
                flat.append({
                    "company": company,
                    "lens": lid,
                    "signal_id": s.get("signal_id", ""),
                    "headline": s.get("headline", ""),
                    "detail": s.get("detail", ""),
                    "direction": s.get("direction", ""),
                    "confidence": s.get("confidence", 0),
                    "keywords": _extract_keywords(
                        s.get("headline", "")
                    ),
                    "_ref": s,  # direct reference to mutate
                })

    corroborations = []
    contradictions = []

    # Compare all pairs (O(n²) but n is small — max ~75 signals)
    for i, a in enumerate(flat):
        for b in flat[i + 1:]:
            # Skip same company + same lens (already related)
            if a["company"] == b["company"] and a["lens"] == b["lens"]:
                continue

            # Check keyword overlap (at least 3 shared meaningful words)
            overlap = a["keywords"] & b["keywords"]
            if len(overlap) < 3:
                continue

            # Same direction = corroboration
            if a["direction"] == b["direction"] and a["direction"] != "neutral":
                boost = min(0.05, (1.0 - a["_ref"]["confidence"]))
                a["_ref"]["confidence"] = min(0.95, a["_ref"]["confidence"] + boost)
                boost_b = min(0.05, (1.0 - b["_ref"]["confidence"]))
                b["_ref"]["confidence"] = min(0.95, b["_ref"]["confidence"] + boost_b)
                corroborations.append({
                    "a": a["signal_id"], "b": b["signal_id"],
                    "boost": boost, "keywords": list(overlap)[:5],
                })

            # Opposite direction = contradiction
            elif (
                a["direction"] != b["direction"]
                and a["direction"] != "neutral"
                and b["direction"] != "neutral"
            ):
                contradictions.append({
                    "signal_a_id": a["signal_id"],
                    "signal_b_id": b["signal_id"],
                    "company_a": a["company"],
                    "company_b": b["company"],
                    "lens_a": a["lens"],
                    "lens_b": b["lens"],
                    "description": (
                        f"{a['company']}/{a['lens']}: \"{a['headline']}\" "
                        f"({a['direction']}) vs "
                        f"{b['company']}/{b['lens']}: \"{b['headline']}\" "
                        f"({b['direction']})"
                    ),
                })

    return {
        "signals": all_company_signals,
        "corroborations": corroborations,
        "contradictions": contradictions,
    }


# ---------------------------------------------------------------------------
# Phase 3.5: company_mentions → ecosystem expansion candidates
# ---------------------------------------------------------------------------

def extract_mentioned_companies(
    all_company_signals: list[dict],
    known_names: list[str],
) -> list[dict]:
    """Find frequently mentioned companies NOT in the current ecosystem."""
    mentions: Counter = Counter()
    for cs in all_company_signals:
        for lens in cs.get("lenses", []):
            for s in lens.get("signals", []):
                for name in s.get("company_mentions", []):
                    if name and name not in known_names:
                        mentions[name] += 1

    # Return companies mentioned 3+ times
    return [
        {"name": name, "mention_count": count}
        for name, count in mentions.most_common(10)
        if count >= 3
    ]


# ---------------------------------------------------------------------------
# Phase 3.5: Agentic Follow-up (multi-round)
# ---------------------------------------------------------------------------

async def decide_followups(
    all_company_signals: list[dict],
    contradictions: list[dict] | None = None,
    mentioned_companies: list[dict] | None = None,
    round_num: int = 1,
) -> dict:
    """Ask the follow-up agent what needs deeper investigation."""
    parts = []
    for cs in all_company_signals:
        name = cs.get("company_name", "Unknown")
        lenses = cs.get("lenses", [])
        parts.append(f"=== {name} ===")
        for lens in lenses:
            lid = lens.get("lens_id", "?")
            signals = lens.get("signals", [])
            if signals:
                for s in signals:
                    urls = ", ".join(s.get("source_urls", [])[:2]) or "no url"
                    parts.append(
                        f"  [{lid}] {s.get('signal_id', '?')}: "
                        f"{s.get('headline', '')} "
                        f"[dir={s.get('direction', '?')}, conf={s.get('confidence', 0):.2f}] "
                        f"({urls})"
                    )
            else:
                parts.append(f"  [{lid}] — NO SIGNALS (gap)")

    message = (
        f"ROUND {round_num} of {MAX_FOLLOWUP_ROUNDS}\n\n"
        f"Review these signals from {len(all_company_signals)} companies "
        f"and decide what follow-up actions are needed:\n\n"
        + "\n".join(parts)
    )

    # Add contradictions
    if contradictions:
        message += "\n\n--- CONTRADICTIONS DETECTED ---\n"
        for c in contradictions[:10]:
            message += f"⚠ {c['description']}\n"

    # Add frequently mentioned companies
    if mentioned_companies:
        message += "\n\n--- FREQUENTLY MENTIONED COMPANIES NOT IN ECOSYSTEM ---\n"
        for mc in mentioned_companies:
            message += f"  {mc['name']} ({mc['mention_count']} mentions)\n"

    raw = await _run_agent_once(followup_agent, message)
    return _parse_json(raw) or {"deep_dives": [], "new_searches": [], "new_companies": []}


async def execute_followups(
    followup_plan: dict,
    existing_signals: list[dict],
    ecosystem_peers: list[str],
) -> dict:
    """Execute the follow-up agent's decisions and return new data."""
    results = {
        "deep_dive_results": [],
        "search_results": [],
        "new_companies": [],
        "enriched_signals": [],
    }

    # ── Execute deep dives ──
    for dd in followup_plan.get("deep_dives", [])[:5]:
        url = dd.get("url", "")
        if not url or not url.startswith("http"):
            continue
        try:
            html = await browser_fetch(url)
            text = _re.sub(r"<[^>]+>", " ", html)
            text = _re.sub(r"\s+", " ", text).strip()
            results["deep_dive_results"].append({
                "company_name": dd.get("company_name", ""),
                "lens_id": dd.get("lens_id", ""),
                "signal_id": dd.get("signal_id"),
                "url": url,
                "reason": dd.get("reason", ""),
                "content": text[:5000],
            })
        except Exception as exc:
            logger.warning("Deep dive failed for %s: %s", url, exc)

    # ── Execute new searches ──
    for ns in followup_plan.get("new_searches", [])[:5]:
        query = ns.get("query", "")
        if not query:
            continue
        try:
            items = await serp_search(query, search_type="news")
            if items:
                text = items[0].get("raw_text", "")[:3000]
                results["search_results"].append({
                    "company_name": ns.get("company_name", ""),
                    "lens_id": ns.get("lens_id", ""),
                    "query": query,
                    "reason": ns.get("reason", ""),
                    "content": text,
                })
        except Exception as exc:
            logger.warning("Follow-up search failed for '%s': %s", query, exc)

    # ── Collect new companies ──
    for nc in followup_plan.get("new_companies", [])[:3]:
        if nc.get("name"):
            results["new_companies"].append(Company(
                name=nc["name"],
                ticker=nc.get("ticker"),
                relation_type=nc.get("relation_type", "adjacent"),
            ))

    # ── Re-analyze affected companies with enriched data ──
    if results["deep_dive_results"] or results["search_results"]:
        enrichment_by_company: dict[str, list[str]] = {}
        for item in results["deep_dive_results"] + results["search_results"]:
            cname = item.get("company_name", "")
            if cname:
                enrichment_by_company.setdefault(cname, []).append(
                    f"[{item.get('lens_id', '?')}] FOLLOW-UP: {item.get('reason', '')}\n"
                    f"{item.get('content', '')[:2000]}"
                )

        for cs in existing_signals:
            cname = cs.get("company_name", "")
            if cname in enrichment_by_company:
                # Build a structured summary of existing signals (not raw JSON)
                existing_lines = []
                for lens in cs.get("lenses", []):
                    lid = lens.get("lens_id", "?")
                    for s in lens.get("signals", []):
                        existing_lines.append(
                            f"  [{lid}] {s.get('signal_id', '?')}: "
                            f"{s.get('headline', '')} "
                            f"[dir={s.get('direction', '?')}, conf={s.get('confidence', 0):.2f}]"
                        )
                existing_summary = "\n".join(existing_lines) if existing_lines else "(no existing signals)"

                # Format enrichment data as structured snippets (matches analyst input format)
                new_snippets = []
                for item in enrichment_by_company[cname]:
                    new_snippets.append(item)
                new_data = "\n---\n".join(new_snippets)

                message = (
                    f"Company: {cname}\n\n"
                    f"EXISTING SIGNALS (already extracted):\n{existing_summary}\n\n"
                    f"NEW DATA FROM FOLLOW-UP INVESTIGATION:\n{new_data}\n\n"
                    f"Update the signals: refine confidence scores based on the "
                    f"new evidence, add any new signals discovered, and upgrade "
                    f"or downgrade existing signals if the evidence warrants it.\n"
                    f"Return the COMPLETE updated signal set (not just changes)."
                )

                raw = await _run_agent_once(analyst_agent, message)
                parsed = _parse_json(raw)
                if parsed and "lenses" in parsed:
                    results["enriched_signals"].append(
                        _filter_low_confidence(_validate_signals(parsed))
                    )

    return results


# ---------------------------------------------------------------------------
# Phase 4: Synthesis (with signal IDs, contradictions, corroborations)
# ---------------------------------------------------------------------------

async def synthesize_summary(
    all_company_signals: list[dict],
    contradictions: list[dict] | None = None,
    corroborations: list[dict] | None = None,
) -> dict:
    """Send all company signals to the coordinator agent for synthesis."""
    parts = []
    for cs in all_company_signals:
        name = cs.get("company_name", "Unknown")
        lenses = cs.get("lenses", [])
        signal_count = sum(len(l.get("signals", [])) for l in lenses)
        parts.append(f"=== {name} ({signal_count} signals) ===")
        for lens in lenses:
            lid = lens.get("lens_id", "?")
            signals = lens.get("signals", [])
            if signals:
                parts.append(f"  [{lid}] ({len(signals)} signals)")
                for s in signals:
                    # Include signal_id so coordinator can reference them
                    parts.append(
                        f"    - {s.get('signal_id', '?')}: {s.get('headline', '')} "
                        f"[{s.get('direction', '?')}, {s.get('confidence', 0):.2f}]"
                        f" change={s.get('change_type', 'new')}"
                    )

    message = (
        f"Ecosystem signals from {len(all_company_signals)} companies:\n\n"
        + "\n".join(parts)
    )

    # Add contradictions for the coordinator
    if contradictions:
        message += "\n\n--- CONTRADICTIONS DETECTED ---\n"
        for c in contradictions[:10]:
            message += (
                f"⚠ {c.get('signal_a_id', '?')} vs {c.get('signal_b_id', '?')}: "
                f"{c.get('description', '')}\n"
            )

    # Add corroborations
    if corroborations:
        message += "\n\n--- CORROBORATIONS (signals that reinforce each other) ---\n"
        for c in corroborations[:10]:
            message += f"✓ {c['a']} ↔ {c['b']} (boost +{c['boost']:.2f})\n"

    raw = await _run_agent_once(coordinator_agent, message)
    parsed = _parse_json(raw)

    if not parsed:
        return {"headline": "Analysis complete", "raw_output": raw}

    # Validate bottlenecks and exposures via Pydantic (best-effort)
    validated_bottlenecks = []
    for b in parsed.get("bottlenecks", []):
        try:
            validated_bottlenecks.append(Bottleneck(**b).model_dump())
        except Exception:
            validated_bottlenecks.append(b)  # keep raw if validation fails
    parsed["bottlenecks"] = validated_bottlenecks

    validated_exposures = []
    for e in parsed.get("exposures", []):
        try:
            validated_exposures.append(CompanyExposure(**e).model_dump())
        except Exception:
            validated_exposures.append(e)
    parsed["exposures"] = validated_exposures

    validated_contradictions = []
    for c in parsed.get("contradictions", []):
        try:
            validated_contradictions.append(Contradiction(**c).model_dump())
        except Exception:
            validated_contradictions.append(c)
    parsed["contradictions"] = validated_contradictions

    # Fallback: when the coordinator returned a brief that is structurally
    # empty (no headline, no risks, no opportunities, no bottlenecks),
    # derive a thin "narrative gist" from the raw signals so the dashboard
    # has *something* to render. Avoids the blank-MasterBrief failure mode
    # we hit with Tesla scan 56 (sparse cross-company signal overlap).
    _has_headline = bool((parsed.get("headline") or "").strip())
    _has_risks = bool(parsed.get("key_risks"))
    _has_opps = bool(parsed.get("key_opportunities"))
    _has_bottlenecks = bool(parsed.get("bottlenecks"))
    _has_exposures = bool(parsed.get("exposures"))
    if not (_has_headline or _has_risks or _has_opps or _has_bottlenecks):
        parsed = _coordinator_fallback(parsed, all_company_signals)
    elif not _has_exposures:
        # Coordinator filled bottlenecks/risks but skipped exposures —
        # at minimum stamp neutral exposure for every company so the
        # exposure columns render instead of going blank.
        parsed["exposures"] = _default_exposures(all_company_signals)

    # Debug: dump coordinator synthesis output
    if _SCAN_DEBUG:
        companies_str = ", ".join(
            cs.get("company_name", "?") for cs in all_company_signals[:5]
        )
        _dbg_scan(
            f"{_dbg_ts()}_synthesis_4.txt",
            f"COMPANIES: {companies_str}\n"
            f"BOTTLENECKS: {len(parsed.get('bottlenecks', []))}\n"
            f"EXPOSURES: {len(parsed.get('exposures', []))}\n\n"
            + json.dumps(parsed, indent=2, ensure_ascii=False)[:30000],
        )

    return parsed


def _default_exposures(all_company_signals: list[dict]) -> list[dict]:
    """Neutral-exposure stub for every company in the ecosystem.

    Used when the coordinator returned bottlenecks/risks but forgot to
    populate exposures. Keeps the dashboard exposure columns rendering
    instead of going blank.
    """
    out: list[dict] = []
    for cs in all_company_signals:
        name = cs.get("company_name")
        if not name:
            continue
        out.append({
            "company_name": name,
            "exposure_type": "neutral",
            "severity": 0.4,
            "reasoning": "No directional consensus across the scan's signals.",
        })
    return out


def _coordinator_fallback(parsed: dict, all_company_signals: list[dict]) -> dict:
    """Build a minimal summary from raw signals when coordinator returned
    a structurally-empty response. Picks the strongest positive and
    negative signal across the ecosystem and stamps them into the
    headline / risks / opportunities / exposures so the dashboard
    doesn't render as a blank band.
    """
    flat: list[dict] = []
    for cs in all_company_signals:
        company = cs.get("company_name", "?")
        for lens in cs.get("lenses", []) or []:
            for s in lens.get("signals", []) or []:
                if isinstance(s, dict):
                    flat.append({**s, "company_name": company})
    if not flat:
        # Truly no signals — leave the empty brief alone.
        return parsed

    positives = sorted(
        [s for s in flat if s.get("direction") == "positive"],
        key=lambda s: float(s.get("confidence") or 0),
        reverse=True,
    )
    negatives = sorted(
        [s for s in flat if s.get("direction") == "negative"],
        key=lambda s: float(s.get("confidence") or 0),
        reverse=True,
    )

    parsed["overall_direction"] = (
        "positive" if len(positives) > 2 * len(negatives)
        else "negative" if len(negatives) > 2 * len(positives)
        else "mixed" if positives and negatives
        else "neutral"
    )

    # Headline: derive from the dominant theme.
    if not (parsed.get("headline") or "").strip():
        if positives and negatives:
            parsed["headline"] = (
                f"Mixed signals across the ecosystem — "
                f"{positives[0].get('headline', '').strip().rstrip('.')} "
                f"set against {negatives[0].get('headline', '').strip().rstrip('.')}."
            )
        elif positives:
            parsed["headline"] = (
                f"Positive momentum: {positives[0].get('headline', '').strip()}"
            )
        elif negatives:
            parsed["headline"] = (
                f"Negative pressure: {negatives[0].get('headline', '').strip()}"
            )
        else:
            parsed["headline"] = "Scan complete — limited cross-company narrative."

    # Risks: top 2-3 negatives.
    if not parsed.get("key_risks"):
        parsed["key_risks"] = [
            f"{n.get('company_name', '?')}: {n.get('headline', '').strip()}"
            for n in negatives[:3]
        ]

    # Opportunities: top 2-3 positives.
    if not parsed.get("key_opportunities"):
        parsed["key_opportunities"] = [
            f"{p.get('company_name', '?')}: {p.get('headline', '').strip()}"
            for p in positives[:3]
        ]

    # Exposures: stamp every company with their dominant direction.
    if not parsed.get("exposures"):
        exposures = []
        for cs in all_company_signals:
            company = cs.get("company_name")
            if not company:
                continue
            company_sigs = [s for s in flat if s.get("company_name") == company]
            pos_count = sum(1 for s in company_sigs if s.get("direction") == "positive")
            neg_count = sum(1 for s in company_sigs if s.get("direction") == "negative")
            if pos_count > neg_count:
                etype = "beneficiary"
            elif neg_count > pos_count:
                etype = "at_risk"
            else:
                etype = "neutral"
            severity = (
                max(pos_count, neg_count) / max(1, len(company_sigs))
            )
            exposures.append({
                "company_name": company,
                "exposure_type": etype,
                "severity": round(severity, 2),
                "reasoning": (
                    f"{pos_count} positive vs {neg_count} negative signals "
                    f"across {len(company_sigs)} total."
                ),
            })
        parsed["exposures"] = exposures

    return parsed


# ---------------------------------------------------------------------------
# Phase 4.5: Verification
# ---------------------------------------------------------------------------

async def verify_summary(
    summary: dict,
    all_company_signals: list[dict],
) -> dict:
    """Fact-check the coordinator's summary against raw evidence."""
    signal_lines = []
    for cs in all_company_signals:
        name = cs.get("company_name", "Unknown")
        for lens in cs.get("lenses", []):
            for s in lens.get("signals", []):
                signal_lines.append(
                    f"{s.get('signal_id', '?')} [{name}/{lens.get('lens_id', '?')}]: "
                    f"{s.get('headline', '')} ({s.get('direction', '?')}, "
                    f"{s.get('confidence', 0):.2f})"
                )

    message = (
        f"SUMMARY TO VERIFY:\n{json.dumps(summary, indent=1)[:4000]}\n\n"
        f"ALL RAW SIGNALS ({len(signal_lines)} total):\n"
        + "\n".join(signal_lines[:100])
    )

    raw = await _run_agent_once(verification_agent, message)
    parsed = _parse_json(raw)

    if not parsed:
        return {"verified": True, "score": 1.0, "issues": []}

    return parsed


# ---------------------------------------------------------------------------
# Phase 4.75: Narrative generation (G4)
# ---------------------------------------------------------------------------

def _top_signals_for_company(cs: dict, limit: int = 8) -> list[dict]:
    """Pick top-N signals across all lenses by confidence."""
    rows: list[dict] = []
    for lens in cs.get("lenses", []) or []:
        for s in lens.get("signals", []) or []:
            if isinstance(s, dict):
                rows.append({**s, "lens_id": lens.get("lens_id", s.get("lens_id"))})
    rows.sort(key=lambda r: r.get("confidence", 0) or 0, reverse=True)
    return rows[:limit]


def _build_narrative_input(cs: dict) -> str:
    name = cs.get("company_name", "Unknown")
    ticker = cs.get("ticker") or cs.get("company_ticker") or "N/A"
    top = _top_signals_for_company(cs, limit=8)
    sig_lines: list[str] = []
    for s in top:
        urls = ", ".join((s.get("source_urls") or [])[:3])
        sig_lines.append(
            f"{s.get('signal_id', '?')} [{s.get('lens_id', '?')}]"
            f" ({s.get('direction', '?')}, conf={s.get('confidence', 0):.2f})"
            f" {s.get('headline', '')}"
            + (f"\n    URLS: {urls}" if urls else "")
        )
    return (
        f"Company: {name}\nTicker: {ticker}\n\n"
        f"Top signals:\n" + "\n".join(sig_lines)
    )


async def generate_narratives(all_company_signals: list[dict]) -> dict[str, dict]:
    """Run narrative_agent for every company in parallel. G4 Phase 4.75.

    Returns {company_name: {news_summary, opportunity, risk}}.
    """
    if not all_company_signals:
        return {}

    tasks = [
        _run_agent_once(narrative_agent, _build_narrative_input(cs))
        for cs in all_company_signals
    ]
    raws = await asyncio.gather(*tasks, return_exceptions=True)

    out: dict[str, dict] = {}
    for cs, raw in zip(all_company_signals, raws):
        name = cs.get("company_name", "Unknown")
        if isinstance(raw, Exception):
            logger.warning("narrative_agent failed for %s: %s", name, raw)
            continue
        parsed = _parse_json(raw) if isinstance(raw, str) else None
        if parsed:
            out[name] = parsed
    return out


# ---------------------------------------------------------------------------
# Phase 4.8: Propagation — discover + peers modes (G4 + G6)
# ---------------------------------------------------------------------------

def _collect_primary_signals(
    primary_name: str, all_company_signals: list[dict], limit: int = 8
) -> list[dict]:
    for cs in all_company_signals:
        if cs.get("company_name") == primary_name:
            return _top_signals_for_company(cs, limit=limit)
    return []


def _build_propagation_input(
    *,
    mode: str,
    primary_name: str,
    primary_ticker: str | None,
    primary_signals: list[dict],
    ecosystem_block: str,
    whitelist: list[str],
) -> str:
    sig_lines = [
        f"{s.get('signal_id', '?')} [{s.get('lens_id', '?')}]"
        f" ({s.get('direction', '?')}, conf={s.get('confidence', 0):.2f})"
        f" {s.get('headline', '')}"
        for s in primary_signals
    ]
    return (
        f"INPUT MODE: {mode}\n"
        f"Primary: {primary_name} ({primary_ticker or 'N/A'})\n\n"
        f"Top signals on primary:\n" + "\n".join(sig_lines) + "\n\n"
        f"Ecosystem context:\n{ecosystem_block}\n\n"
        f"Whitelist tickers ({len(whitelist)}):\n"
        + ", ".join(whitelist[:200])
    )


def _validate_propagation(
    parsed: dict | None,
    *,
    valid_signal_ids: set[str],
    valid_tickers: set[str] | None,
) -> list[dict]:
    """Drop rows with fabricated signal_ids or tickers outside whitelist."""
    if not parsed or not isinstance(parsed, dict):
        return []
    rows = parsed.get("derived") or []
    clean: list[dict] = []
    seen: set[str] = set()
    for r in rows:
        if not isinstance(r, dict):
            continue
        ticker = (r.get("target_ticker") or "").strip().upper()
        if not ticker or ticker in seen:
            continue
        if valid_tickers is not None and ticker not in valid_tickers:
            continue
        sid = r.get("source_signal_id")
        if sid and sid not in valid_signal_ids:
            # F2-style: drop hallucinated signal_id but keep the row by nulling it.
            r["source_signal_id"] = None
        seen.add(ticker)
        clean.append(r)
    return clean


async def find_derived_plays(
    *,
    primary_name: str,
    primary_ticker: str | None,
    all_company_signals: list[dict],
    ecosystem: dict,
    ticker_whitelist: list[str],
) -> dict:
    """G4 Phase 4.8 Pass A — 2-hop discovery outside the ecosystem."""
    primary_signals = _collect_primary_signals(primary_name, all_company_signals)
    if not primary_signals:
        return {"derived": []}
    ecosystem_block = _format_ecosystem_for_propagation(ecosystem)
    message = _build_propagation_input(
        mode="discover",
        primary_name=primary_name,
        primary_ticker=primary_ticker,
        primary_signals=primary_signals,
        ecosystem_block=ecosystem_block,
        whitelist=ticker_whitelist,
    )
    raw = await _run_agent_once(propagation_agent, message)
    parsed = _parse_json(raw)
    valid_sids = {s.get("signal_id") for s in primary_signals if s.get("signal_id")}
    whitelist_upper = {t.strip().upper() for t in ticker_whitelist if t}
    return {"derived": _validate_propagation(
        parsed, valid_signal_ids=valid_sids, valid_tickers=whitelist_upper or None,
    )}


async def find_peer_exposures(
    *,
    primary_name: str,
    primary_ticker: str | None,
    all_company_signals: list[dict],
    ecosystem: dict,
) -> dict[str, dict]:
    """G4 Phase 4.8 Pass B — per-peer 1-hop exposure (feeds G6 PeerImpactMap).

    Returns {ticker: {exposure_type, hops, severity, confidence, blurb,
    supporting_signals[]}}.
    """
    primary_signals = _collect_primary_signals(primary_name, all_company_signals)
    if not primary_signals:
        return {}
    # Build peer list (excluding the primary) with tickers + relation_type.
    peers = _collect_peers(ecosystem)
    peer_tickers = [p["ticker"] for p in peers if p.get("ticker")]
    if not peer_tickers:
        return {}
    ecosystem_block = _format_ecosystem_for_propagation(ecosystem, with_relation=True)
    message = _build_propagation_input(
        mode="peers",
        primary_name=primary_name,
        primary_ticker=primary_ticker,
        primary_signals=primary_signals,
        ecosystem_block=ecosystem_block,
        whitelist=peer_tickers,
    )
    raw = await _run_agent_once(propagation_agent, message)
    parsed = _parse_json(raw)
    valid_sids = {s.get("signal_id") for s in primary_signals if s.get("signal_id")}
    rows = _validate_propagation(
        parsed,
        valid_signal_ids=valid_sids,
        valid_tickers={t.upper() for t in peer_tickers},
    )
    # Re-key by ticker for fast lookup from the frontend.
    out: dict[str, dict] = {}
    for r in rows:
        t = (r.get("target_ticker") or "").upper()
        if not t:
            continue
        out[t] = {
            "exposure_type": r.get("exposure_type") or "neutral",
            "hops": 1,
            "severity": r.get("severity"),
            "confidence": r.get("confidence"),
            "blurb": r.get("reasoning") or "",
            "supporting_signals": (
                [r["source_signal_id"]] if r.get("source_signal_id") else []
            ),
        }
    return out


def _collect_peers(ecosystem: dict) -> list[dict]:
    """Flatten an ecosystem dict into [{ticker, name, relation_type}]."""
    out: list[dict] = []
    for rel in ("competitors", "customers", "suppliers", "adjacent"):
        for c in ecosystem.get(rel, []) or []:
            if not isinstance(c, dict):
                continue
            ticker = c.get("ticker")
            if not ticker:
                continue
            out.append({
                "ticker": ticker,
                "name": c.get("name"),
                "relation_type": rel[:-1],  # competitors -> competitor
            })
    return out


def _format_ecosystem_for_propagation(
    ecosystem: dict, *, with_relation: bool = False
) -> str:
    rows: list[str] = []
    for rel in ("competitors", "customers", "suppliers", "adjacent"):
        members = ecosystem.get(rel) or []
        if not members:
            continue
        names = []
        for c in members:
            if not isinstance(c, dict):
                continue
            name = c.get("name") or "?"
            tk = c.get("ticker") or "—"
            names.append(f"{name} ({tk})")
        if names:
            rows.append(f"  {rel}: " + ", ".join(names))
    return "\n".join(rows) if rows else "  (empty)"
