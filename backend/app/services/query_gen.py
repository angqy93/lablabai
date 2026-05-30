"""Dynamic query generation across the 5 consolidated lenses (R3).

History:
- v0.5 shipped 9 lenses × 62 hardcoded templates.
- v0.10.2 R3 collapses to 5 lenses (SOCIAL, NEWS, INDUSTRY, FUNDAMENTALS,
  CONTEXT) with ~12 static templates plus optional LLM-generated dynamic
  queries per lens (n based on intensity).
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import date, datetime, timezone
from typing import Literal
from urllib.parse import quote_plus

logger = logging.getLogger(__name__)


def _today() -> date:
    return datetime.now(timezone.utc).date()


from app.models.schemas import LENS_TIER, LensID, ScrapeQuery, SourceType

# ---------------------------------------------------------------------------
# Search name resolution
# ---------------------------------------------------------------------------
_LEGAL_SUFFIXES = [
    ", Inc.", " Inc.", " Inc", ", Ltd.", " Ltd.", " Ltd",
    " Corporation", " Corp.", " Corp", " Incorporated",
    " N.V.", " S.A.", " plc", " PLC", " Co.", " AG",
    ", L.P.", " L.P.", " Holdings", " Holding",
    " Technologies", " Technology", " Group",
]


def resolve_search_name(
    company_name: str,
    explicit_search_name: str | None = None,
) -> str:
    """Return a search-friendly name for a company."""
    if explicit_search_name:
        return explicit_search_name
    name = company_name
    for suffix in _LEGAL_SUFFIXES:
        if name.endswith(suffix):
            name = name[: -len(suffix)].strip()
            break
    return name


# ---------------------------------------------------------------------------
# Source credibility weights
# ---------------------------------------------------------------------------
# R3: dropped sites — youtube, stocktwits, ycombinator, teamblind, jobstreet.
# R3: reddit.com & x.com bumped 0.50/0.45 → 0.75 to reflect Phase 20 deep
# data (full post bodies + comments + engagement) replacing 160-char snippets.
SOURCE_WEIGHTS: dict[str, float] = {
    "reuters.com": 0.95, "apnews.com": 0.95, "bloomberg.com": 0.95,
    "seekingalpha.com": 0.90, "finance.yahoo.com": 0.90, "wsj.com": 0.90,
    "semianalysis.com": 0.85, "trendforce.com": 0.85, "cnbc.com": 0.85,
    "tipranks.com": 0.80, "marketwatch.com": 0.80, "barrons.com": 0.80,
    "businesswire.com": 0.80, "prnewswire.com": 0.80,
    "linkedin.com": 0.75, "glassdoor.com": 0.70,
    "reddit.com": 0.75, "x.com": 0.75, "twitter.com": 0.75,
}


# ---------------------------------------------------------------------------
# Static query templates — 5 lenses × ~2-3 per lens (~12 total)
# ---------------------------------------------------------------------------
# time_range: "d"=24h, "w"=week, "m"=month, "y"=year, None=no filter.
QUERY_TEMPLATES: dict[LensID, list[dict]] = {
    # ── SOCIAL: URL discovery only — Phase 20 Dataset APIs do the analysis.
    LensID.SOCIAL: [
        {"q": 'site:reddit.com "{company}"', "src": SourceType.SERP_WEB, "time_range": "w"},
        {"q": 'site:x.com "{company}"', "src": SourceType.SERP_WEB, "time_range": "w"},
    ],
    # ── NEWS: analyst ratings, institutional moves, news coverage.
    LensID.NEWS: [
        {"q": 'site:reuters.com "{company}"', "src": SourceType.SERP_NEWS, "time_range": "d"},
        {"q": 'site:cnbc.com "{company}"', "src": SourceType.SERP_NEWS, "time_range": "d"},
    ],
    # ── INDUSTRY: production, pricing, market share, competition.
    # SeekingAlpha publishes on analyst cadence (~weekly), not wire cadence —
    # it belongs here under a 14-day window, not in news's 1-day window.
    LensID.INDUSTRY: [
        {"q": 'site:semianalysis.com "{company}"', "src": SourceType.SERP_WEB},
        {"q": 'site:trendforce.com "{company}"', "src": SourceType.SERP_WEB},
        {"q": 'site:seekingalpha.com "{ticker}"', "src": SourceType.SERP_NEWS, "time_range": "w"},
    ],
    # ── FUNDAMENTALS: earnings, guidance, filings, stock data.
    LensID.FUNDAMENTALS: [
        {"q": 'site:finance.yahoo.com "{ticker}"', "src": SourceType.SERP_WEB, "time_range": "d"},
        {"q": 'site:businesswire.com "{company}"', "src": SourceType.SERP_NEWS, "time_range": "m"},
    ],
    # ── CONTEXT: macro policy, trade, workforce, executive moves.
    LensID.CONTEXT: [
        {"q": 'site:prnewswire.com "{company}"', "src": SourceType.SERP_NEWS, "time_range": "m"},
        {"q": 'site:linkedin.com/jobs "{company}"', "src": SourceType.SERP_WEB, "time_range": "d"},
    ],
}


# Dynamic query count per non-SOCIAL lens — capped by intensity.
DYNAMIC_QUERIES_PER_LENS = {"low": 1, "medium": 2, "high": 3}


def _quarter(d: date | None = None) -> int:
    d = d or _today()
    return (d.month - 1) // 3 + 1


def _normalise_requested_lenses(
    requested: list[str] | None,
) -> set[LensID] | None:
    """Return a set of LensIDs to run, or None for 'all 5'.

    Accepts both new ids (social/news/industry/fundamentals/context) and
    legacy ids (sentiment/insider/...) via LEGACY_LENS_MAP. Empty list
    / None → all lenses.
    """
    if not requested:
        return None
    from app.models.schemas import LEGACY_LENS_MAP

    out: set[LensID] = set()
    valid_ids = {l.value for l in LensID}
    for raw in requested:
        if not raw:
            continue
        canonical = LEGACY_LENS_MAP.get(raw.lower(), raw.lower())
        if canonical in valid_ids:
            out.add(LensID(canonical))
    return out or None


# ---------------------------------------------------------------------------
# Dynamic LLM-generated queries
# ---------------------------------------------------------------------------

_LENS_DESCRIPTIONS: dict[LensID, str] = {
    LensID.NEWS: (
        "Professional analyst opinions, rating changes, price targets, "
        "institutional moves (Form 4, 13F, unusual options), hedge fund flows."
    ),
    LensID.INDUSTRY: (
        "Production capacity, yield, technology roadmap, pricing/ASP, "
        "contracts, design wins, market-share shifts vs named competitors."
    ),
    LensID.FUNDAMENTALS: (
        "Quarterly earnings, revenue guidance, SEC filings (10-K, 10-Q), "
        "capex, free cash flow, buybacks, dividends."
    ),
    LensID.CONTEXT: (
        "Macro policy, export controls, sanctions, tariffs, trade tensions, "
        "supply-chain disruption, executive hires/exits, workforce changes."
    ),
}


def _dynamic_prompt(
    company: str,
    ticker: str | None,
    lens: LensID,
    ecosystem_peers: list[str],
    recent_signals_summary: str,
    n: int,
) -> str:
    return (
        "You are a financial research query generator.\n\n"
        f"Company: {company} ({ticker or 'NO_TICKER'})\n"
        f"Lens: {lens.value}\n"
        f"Lens purpose: {_LENS_DESCRIPTIONS.get(lens, '')}\n"
        f"Ecosystem peers: {', '.join(ecosystem_peers[:5]) or 'none'}\n"
        f"Recent context: {recent_signals_summary or 'no prior signals'}\n\n"
        f"Generate exactly {n} Google search queries for the \"{lens.value}\" lens.\n"
        "Each query should be specific to this company's current situation.\n"
        "Use the company name or ticker in queries. Add date/quarter context "
        "when it sharpens the search.\n\n"
        "Rules:\n"
        "- One query per line\n"
        "- No numbering or bullets\n"
        "- Use double quotes around company/ticker names\n"
        "- Include relevant time context (quarter, year, month)\n"
        "- Focus on what's most relevant RIGHT NOW for this company\n\n"
        "Output ONLY the search queries, one per line, nothing else."
    )


async def _llm_complete_for_queries(prompt: str) -> str:
    """Single-shot LLM call returning raw text. Lazily imports config + litellm
    to keep query_gen importable in unit-only contexts that stub the LLM.

    Routes through AI/ML API when AIML_API_KEY is set, falls back to Azure
    otherwise. Uses the cheap default model — dynamic query generation is
    a lightweight fill-in-the-blank task.
    """
    try:
        from app.core.config import settings
        import litellm

        # Prefer AI/ML API when configured.
        if (settings.aiml_api_key or "").strip():
            params: dict = {
                "model": f"openai/{settings.aiml_model_default}",
                "api_key": settings.aiml_api_key,
                "api_base": settings.aiml_api_base,
            }
        else:
            api_base = settings.azure_api_base or ""
            if "/openai/v1" in api_base:
                params = {
                    "model": f"openai/{settings.azure_deployment_name}",
                    "api_key": settings.azure_api_key,
                    "api_base": api_base,
                }
            else:
                params = {
                    "model": f"azure/{settings.azure_deployment_name}",
                    "api_key": settings.azure_api_key,
                    "api_base": api_base,
                    "api_version": settings.azure_api_version,
                }
            if not settings.azure_deployment_name or not settings.azure_api_key:
                return ""
        resp = await litellm.acompletion(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.4,
            max_tokens=300,
            timeout=20,
            **params,
        )
        return (resp.choices[0].message.content or "").strip()
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("dynamic query LLM call failed: %s", exc)
        return ""


def _parse_query_lines(text: str, n: int) -> list[str]:
    """Best-effort parser: one query per non-empty line, strip numbering."""
    out: list[str] = []
    for raw in text.splitlines():
        s = raw.strip()
        if not s:
            continue
        # strip leading bullets / numbering "1.", "1)", "-", "*"
        s = re.sub(r"^[\-\*\d\.\)]+\s*", "", s).strip()
        if not s:
            continue
        out.append(s)
        if len(out) >= n:
            break
    return out


async def generate_dynamic_queries(
    company_name: str,
    company_ticker: str | None,
    intensity: Literal["low", "medium", "high"],
    ecosystem_peers: list[str] | None = None,
    recent_signals_summary: str = "",
    lenses: set[LensID] | None = None,
) -> dict[LensID, list[str]]:
    """Single LLM call returns all 4 non-SOCIAL lenses as JSON.

    Was: 4 sequential LLM calls (one per lens) ≈ 3-4s per company.
    Now: 1 combined JSON call ≈ 0.8s per company + parallelised across companies.
    Returns empty dict if disabled or call fails.
    """
    import json as _json
    import re as _re

    n = DYNAMIC_QUERIES_PER_LENS.get(intensity, 1)
    target_lenses = lenses or set(LensID)
    target_lenses = {l for l in target_lenses if l != LensID.SOCIAL}
    if not target_lenses:
        return {}

    sname = resolve_search_name(company_name)
    peers_str = ", ".join(resolve_search_name(p) for p in (ecosystem_peers or [])[:5]) or "none"
    ticker_str = company_ticker or "no ticker"

    prompt = (
        "You are a financial research query generator.\n\n"
        f"Company: {sname} ({ticker_str})\n"
        f"Ecosystem peers: {peers_str}\n"
        f"{f'Recent signals: {recent_signals_summary[:300]}' if recent_signals_summary else ''}\n\n"
        f"Generate exactly {n} Google search queries per lens. "
        "Use company name/ticker in queries. Add quarter/year context when helpful.\n"
        "Rules: specific to this company's current situation, use quotes around names, "
        "no numbering or bullets in the query strings.\n\n"
        "Return ONLY a valid JSON object:\n"
        '{"news": ["q1", ...], "industry": ["q1", ...], '
        '"fundamentals": ["q1", ...], "context": ["q1", ...]}\n\n'
        "news = analyst ratings, earnings, wire service coverage\n"
        "industry = supply chain, market share, competitive dynamics\n"
        "fundamentals = guidance, filings, financial results\n"
        "context = macro policy, workforce, executive moves"
    )

    text = await _llm_complete_for_queries(prompt)
    if not text:
        return {}

    # Parse JSON; fallback to regex extraction if fenced in markdown.
    parsed: dict = {}
    try:
        parsed = _json.loads(text.strip())
    except (_json.JSONDecodeError, ValueError):
        m = _re.search(r"\{[\s\S]*\}", text)
        if m:
            try:
                parsed = _json.loads(m.group())
            except Exception:
                pass

    _LENS_KEY = {
        LensID.NEWS: "news",
        LensID.INDUSTRY: "industry",
        LensID.FUNDAMENTALS: "fundamentals",
        LensID.CONTEXT: "context",
    }
    out: dict[LensID, list[str]] = {}
    for lens in target_lenses:
        key = _LENS_KEY.get(lens, lens.value)
        raw_list = parsed.get(key, [])
        queries = _parse_query_lines("\n".join(raw_list), n) if isinstance(raw_list, list) else []
        if queries:
            out[lens] = queries
            logger.info("dynamic queries (%s): %d generated", lens.value, len(queries))
    return out


# ---------------------------------------------------------------------------
# Main query builder
# ---------------------------------------------------------------------------


def generate_queries(
    company_name: str,
    company_ticker: str | None,
    intensity: Literal["low", "medium", "high"] = "high",
    custom_keywords: list[str] | None = None,
    ecosystem_peers: list[str] | None = None,
    search_name: str | None = None,
    requested_lenses: list[str] | None = None,
    dynamic_queries: dict[LensID, list[str]] | None = None,
) -> list[ScrapeQuery]:
    """Build all scrape queries for one company across the 5 consolidated lenses.

    Args:
        ecosystem_peers: Names of competitor companies — used by dynamic
            query generation; not interpolated into static templates.
        search_name: Optional short/common name (e.g. "Google" not
            "Alphabet Inc.").
        requested_lenses: User-selected lens ids. None / empty = all 5.
        dynamic_queries: Output of generate_dynamic_queries() — extra
            contextual queries to append per lens. Optional.
    """
    today = _today()
    year = today.year
    quarter = _quarter(today)
    ticker = company_ticker
    has_ticker = bool(ticker)
    dateb = today.strftime("%Y-%m-%d")
    # R3: scrape depth reduced from {low:3, med:3, high:4} to {low:1, med:2, high:2}.
    serp_depth = {"low": 1, "medium": 2, "high": 2}.get(intensity, 1)
    sname = resolve_search_name(company_name, search_name)
    peer_snames = [resolve_search_name(p) for p in (ecosystem_peers or [])[:3]]
    eco_ctx = " ".join(peer_snames) or "competitors"

    enabled = _normalise_requested_lenses(requested_lenses)

    queries: list[ScrapeQuery] = []

    for lens_id, templates in QUERY_TEMPLATES.items():
        if enabled is not None and lens_id not in enabled:
            continue
        for tmpl in templates:
            q_template = tmpl["q"] or ""
            url_template = tmpl.get("url", "")
            requires_ticker = "{ticker}" in q_template or "{ticker}" in url_template
            if requires_ticker and not has_ticker:
                continue

            company_for_q = sname
            raw_q = q_template.format(
                company=company_for_q,
                ticker=ticker or "",
                quarter=quarter,
                year=year,
                ecosystem_ctx=eco_ctx,
            ) if q_template else ""
            q_enc = quote_plus(raw_q) if raw_q else ""

            if url_template:
                text = url_template.format(
                    q_enc=q_enc,
                    ticker=ticker or "",
                    company=company_for_q,
                    dateb=dateb,
                )
            else:
                text = raw_q

            queries.append(ScrapeQuery(
                query_id=f"q_{uuid.uuid4().hex[:12]}",
                company_name=company_name,
                company_ticker=company_ticker,
                lens_id=lens_id,
                tier=LENS_TIER[lens_id],
                source_type=tmpl["src"],
                query_text=text,
                time_range=tmpl.get("time_range"),
                serp_scrape_depth=serp_depth,
            ))

    # Dynamic LLM queries (optional). Fire as SERP_NEWS on the open web with
    # week-ish time range — analyst-style contextual searches.
    if dynamic_queries:
        for lens_id, qstrings in dynamic_queries.items():
            if enabled is not None and lens_id not in enabled:
                continue
            for raw in qstrings:
                text = raw.strip()
                if not text:
                    continue
                queries.append(ScrapeQuery(
                    query_id=f"q_{uuid.uuid4().hex[:12]}",
                    company_name=company_name,
                    company_ticker=company_ticker,
                    lens_id=lens_id,
                    tier=LENS_TIER[lens_id],
                    source_type=SourceType.SERP_NEWS,
                    query_text=text,
                    time_range="w",
                    serp_scrape_depth=serp_depth,
                ))

    # Custom keywords land on NEWS as that's the most analyst-facing lens.
    for kw in custom_keywords or []:
        queries.append(ScrapeQuery(
            query_id=f"q_{uuid.uuid4().hex[:12]}",
            company_name=company_name,
            company_ticker=company_ticker,
            lens_id=LensID.NEWS,
            tier=LENS_TIER[LensID.NEWS],
            source_type=SourceType.SERP_NEWS,
            query_text=f'"{sname}" {kw}',
            serp_scrape_depth=serp_depth,
        ))

    return queries
