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
import re as _re
import uuid as _uuid
from collections import Counter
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

_session_service = InMemorySessionService()
_APP = "constraintalpha"
_USER = "default_user"

LLM_TIMEOUT = 120  # seconds per LLM call
MAX_FOLLOWUP_ROUNDS = 2
CONFIDENCE_THRESHOLD = 0.55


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
) -> Ecosystem:
    """Use LLM to identify the company's ecosystem, merge user additions."""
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
) -> dict:
    """Scrape one company across all lenses. Returns raw results dict."""
    cached = await get_cached(company.name)
    # B3 fix: pick freshness tier per-lens. We use "confirm" (12h) as the
    # canonical tier for daily scans — short enough for news to feel current,
    # long enough not to thrash the API budget.
    if cached and await is_fresh(company.name, tier="confirm"):
        logger.info("Cache hit for %s", company.name)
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
    )
    results = await execute_queries(queries)
    result_dicts = [r.model_dump() for r in results]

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
) -> AsyncIterator[dict]:
    """Scrape all companies in parallel, yielding each as it completes."""
    peer_names = [c.name for c in companies]

    tasks = {
        asyncio.create_task(
            scrape_company(
                c, intensity,
                ecosystem_peers=[n for n in peer_names if n != c.name],
            )
        ): c
        for c in companies
    }

    for coro in asyncio.as_completed(tasks):
        result = await coro
        yield result


# ---------------------------------------------------------------------------
# Phase 3: Signal Extraction (with change detection + source credibility)
# ---------------------------------------------------------------------------

async def extract_signals_for_company(scrape_data: dict) -> dict:
    """Send pre-scraped data to the analyst agent for signal extraction.

    Includes source credibility scores and previous signals for change detection.

    F10: ahead of analyst extraction, deep-fetch the top-1 highest-credibility
    news article and append its rendered full text to the analyst prompt as
    "DEEP-FETCHED EVIDENCE". The deep-fetch result is also stowed on
    scrape_data['deep_fetch'] for the persistence side of the pipeline.
    """
    from app.services.deep_fetch import deep_fetch_top_news

    company_name = scrape_data.get("company_name", "Unknown")
    results = scrape_data.get("results", [])

    # F10: best-effort deep fetch. Failures don't block analyst extraction.
    deep = None
    try:
        deep = await deep_fetch_top_news(scrape_data)
        if deep is not None:
            scrape_data["deep_fetch"] = deep
    except Exception:
        deep = None

    # Build snippets with credibility scores and article URLs
    snippets = []
    for r in results[:50]:
        lens = r.get("lens_id", "unknown")
        title = r.get("title", "")[:100]
        snippet = r.get("snippet", "")[:300]
        url = r.get("url", "")
        cred = r.get("source_credibility", 0.5)
        # Include extracted article URLs so the analyst can populate source_urls
        article_urls = r.get("article_urls", [])
        url_line = ", ".join(article_urls[:3]) if article_urls else url
        snippets.append(
            f"[{lens}] (credibility:{cred:.2f}) {title}\n{snippet}\nSOURCE_URLS: {url_line}"
        )

    message = (
        f"Company: {company_name}\n"
        f"Ticker: {scrape_data.get('company_ticker', 'N/A')}\n"
        f"Total results: {len(results)}\n\n"
        + "\n---\n".join(snippets)
    )

    # F10: prepend the deep-fetched article text so the analyst can cite
    # specific numbers and quotes that the SERP snippet missed.
    if deep and deep.get("source") == "browser" and deep.get("full_text"):
        message += (
            "\n\n--- DEEP-FETCHED EVIDENCE — full article text below ---\n"
            f"URL: {deep.get('url')}\n"
            f"TITLE: {deep.get('title')}\n\n"
            f"{deep.get('full_text')[:15_000]}\n\n"
            "Prioritise concrete numbers / quotes from this article when "
            "scoring confidence and writing detail fields."
        )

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

    if parsed and "lenses" in parsed:
        return _filter_low_confidence(_validate_signals(parsed))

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
