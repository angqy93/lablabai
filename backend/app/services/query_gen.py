"""Dynamic query generation across all 9 lenses for a company."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Literal
from urllib.parse import quote_plus

# ── Retrieval date — uses today's date at runtime ──
def _today() -> date:
    return datetime.now(timezone.utc).date()

from app.models.schemas import LENS_TIER, LensID, ScrapeQuery, SourceType

# ---------------------------------------------------------------------------
# Search name resolution — prefers AI-provided search_name from the ecosystem
# agent; falls back to stripping legal suffixes as a safety net.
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
    """Return a search-friendly name for a company.

    Priority: explicit search_name (from AI) > auto-strip legal suffixes.
    """
    if explicit_search_name:
        return explicit_search_name
    # Fallback: strip common legal suffixes
    name = company_name
    for suffix in _LEGAL_SUFFIXES:
        if name.endswith(suffix):
            name = name[: -len(suffix)].strip()
            break
    return name

# Source credibility weights — higher = more trustworthy
SOURCE_WEIGHTS: dict[str, float] = {
    "reuters.com": 0.95, "apnews.com": 0.95, "bloomberg.com": 0.95,
    "seekingalpha.com": 0.90, "finance.yahoo.com": 0.90, "wsj.com": 0.90,
    "semianalysis.com": 0.85, "trendforce.com": 0.85, "cnbc.com": 0.85,
    "tipranks.com": 0.80, "marketwatch.com": 0.80, "barrons.com": 0.80,
    "linkedin.com": 0.75, "glassdoor.com": 0.70, "youtube.com": 0.60,
    "reddit.com": 0.50, "news.ycombinator.com": 0.55,
    "stocktwits.com": 0.45, "x.com": 0.45, "twitter.com": 0.45,
    "teamblind.com": 0.40, "jobstreet.com": 0.50,
}

# Templates: {company}, {ticker}, {quarter}, {year} are interpolated at runtime.
# "url" means the query_text becomes that URL (for Browser/Scraper/Unlocker).
# Without "url", query_text is the search string itself (for SERP).

# time_range overrides the default 24h ("d") filter for SERP news.
# "d"=24h, "w"=week, "m"=month, "y"=year, None=no time filter
QUERY_TEMPLATES: dict[LensID, list[dict]] = {
    # ── Tier 1: Early Warning ──
    # SOCIAL: Raw crowd chatter — Reddit, X/Twitter, LinkedIn posts, YouTube,
    #         HackerNews, StockTwits. What the public is saying RIGHT NOW.
    LensID.SOCIAL: [
        {"q": 'site:reddit.com "{company}"', "src": SourceType.SERP_WEB},
        {"q": 'site:x.com "{company}"', "src": SourceType.SERP_WEB},
        {"q": '"{company}" trending viral discussion', "src": SourceType.SERP_NEWS},
        {"q": 'site:youtube.com "{company}" analysis', "src": SourceType.SERP_WEB},
        {"q": 'site:stocktwits.com "{ticker}"', "src": SourceType.SERP_WEB},
        {"q": 'site:news.ycombinator.com "{company}"', "src": SourceType.SERP_WEB},
        # Cross-competitor social buzz
        {"q": '"{company}" vs {ecosystem_ctx}', "src": SourceType.SERP_NEWS},
        # Browser: live X search for real-time posts
        {"q": "{company}", "src": SourceType.BROWSER,
         "url": "https://x.com/search?q={q_enc}&src=typed_query&f=live"},
        # Browser: live Reddit search
        {"q": "{company}", "src": SourceType.BROWSER,
         "url": "https://www.reddit.com/search/?q={q_enc}&sort=new"},
        # Browser: LinkedIn posts (Bright Data Scraping Browser handles auth walls)
        {"q": "{company}", "src": SourceType.BROWSER,
         "url": "https://www.linkedin.com/search/results/content/?keywords={q_enc}&datePosted=past24h&sortBy=date_posted"},
    ],
    # SENTIMENT: Professional analyst & institutional opinion — ratings, targets, calls.
    # F6 + H13: news_class diversity — explicit news-domain anchors so the
    # SERP doesn't collapse onto Seeking Alpha for every analyst query.
    LensID.SENTIMENT: [
        # H13: Reuters / Bloomberg / CNBC anchored — better news_class diversity.
        {"q": 'site:reuters.com "{company}"', "src": SourceType.SERP_NEWS},
        {"q": 'site:cnbc.com "{ticker}"', "src": SourceType.SERP_NEWS},
        {"q": '"{ticker}" analyst upgrade downgrade rating -site:seekingalpha.com', "src": SourceType.SERP_NEWS},
        {"q": '"{ticker}" price target raised lowered -site:seekingalpha.com', "src": SourceType.SERP_NEWS},
        {"q": '"{company}" Wall Street outlook forecast', "src": SourceType.SERP_NEWS},
        {"q": '"{ticker}" institutional investor fund buy sell', "src": SourceType.SERP_NEWS},
        # Comparative sentiment across ecosystem
        {"q": '"{company}" {ecosystem_ctx} analyst comparison', "src": SourceType.SERP_NEWS},
        # F6: open-web news additions
        {"q": '"{company}" stock news today', "src": SourceType.SERP_NEWS},
        {"q": '"{ticker}" hedge fund position change', "src": SourceType.SERP_NEWS},
    ],
    # INSIDER: Corporate insiders & smart money — Form 4, 13F, unusual options flow.
    LensID.INSIDER: [
        {"q": '"{ticker}" insider buying selling shares', "src": SourceType.SERP_NEWS},
        {"q": '"{ticker}" Form 4 SEC filing insider', "src": SourceType.SERP_NEWS},
        {"q": '"{ticker}" unusual options activity volume', "src": SourceType.SERP_NEWS},
        {"q": '"{ticker}" 13F institutional holdings change', "src": SourceType.SERP_NEWS},
    ],
    # ── Tier 2: Confirmation ──
    # F6: each lens gains one open-web SERP_NEWS template.
    LensID.TECHNICAL: [
        {"q": '"{company}" production capacity expansion', "src": SourceType.SERP_NEWS},
        {"q": '"{company}" yield rate issues', "src": SourceType.SERP_NEWS},
        {"q": '"{company}" fab factory construction', "src": SourceType.SERP_NEWS},
        {"q": '"{company}" technology roadmap', "src": SourceType.SERP_WEB},
        {"q": '"{company}" site:semianalysis.com', "src": SourceType.SERP_WEB},
        # F6: open-web news
        {"q": '"{company}" manufacturing milestone news', "src": SourceType.SERP_NEWS},
    ],
    LensID.PRICING: [
        {"q": '"{company}" price ASP trend', "src": SourceType.SERP_NEWS},
        {"q": '"{company}" shortage lead time', "src": SourceType.SERP_NEWS},
        {"q": '"{company}" contract deal agreement', "src": SourceType.SERP_NEWS},
        {"q": '"{company}" site:trendforce.com', "src": SourceType.SERP_WEB},
        {"q": '"{company}" memory chip pricing', "src": SourceType.SERP_NEWS},
        # F6: open-web news
        {"q": '"{company}" wholesale pricing announcement', "src": SourceType.SERP_NEWS},
    ],
    # COMPETITIVE: This company's position vs rivals — wins, losses, share shifts.
    # {ecosystem_ctx} is injected at generation time with known competitor names.
    LensID.COMPETITIVE: [
        {"q": '"{company}" market share gained lost', "src": SourceType.SERP_NEWS},
        {"q": '"{company}" design win customer contract', "src": SourceType.SERP_NEWS},
        {"q": '"{company}" partnership collaboration deal', "src": SourceType.SERP_NEWS},
        {"q": '"{company}" vs {ecosystem_ctx}', "src": SourceType.SERP_WEB},
        # F6: open-web news
        {"q": '"{company}" competitive landscape report', "src": SourceType.SERP_NEWS},
    ],
    # WORKFORCE: Hiring signals, exec moves, job postings, employer reputation.
    # Glassdoor/Blind/JobStreet = slow-moving baselines, scraped with no time filter.
    LensID.WORKFORCE: [
        {"q": '"{company}" hiring layoffs workforce', "src": SourceType.SERP_NEWS},
        {"q": '"{company}" CEO CFO CTO executive departure appointed', "src": SourceType.SERP_NEWS},
        {"q": 'site:linkedin.com/jobs "{company}"', "src": SourceType.SERP_WEB},
        # Browser: Glassdoor company reviews — structural baseline (cached 7 days)
        {"q": "{company}", "src": SourceType.BROWSER,
         "url": "https://www.glassdoor.com/Search/results.htm?keyword={q_enc}",
         "time_range": "baseline"},
        # Browser: LinkedIn job listings — live hiring signal
        {"q": "{company}", "src": SourceType.BROWSER,
         "url": "https://www.linkedin.com/jobs/search/?keywords={q_enc}&f_TPR=r86400"},
        # Blind (anonymous employee discussions) via SERP
        {"q": 'site:teamblind.com "{company}"', "src": SourceType.SERP_WEB},
        # JobStreet (APAC job market) via SERP
        {"q": 'site:jobstreet.com "{company}"', "src": SourceType.SERP_WEB},
        # F6: open-web news
        {"q": '"{company}" executive announcement press release', "src": SourceType.SERP_NEWS},
    ],
    # ── Tier 3: Structural ──
    # FINANCIAL: Quarterly earnings, guidance, filings — uses WEEK window (not 24h).
    #            Yahoo Finance for live market data (price, volume, key stats).
    LensID.FINANCIAL: [
        {"q": '"{company}" earnings Q{quarter} {year}', "src": SourceType.SERP_NEWS, "time_range": "w"},
        {"q": '"{company}" revenue guidance outlook', "src": SourceType.SERP_NEWS, "time_range": "w"},
        # H13: dropped SA-explicit query; use generic Wall Street earnings news.
        {"q": '"{company}" quarterly earnings call transcript', "src": SourceType.SERP_NEWS},
        {"q": '"{company}" capex capital expenditure', "src": SourceType.SERP_NEWS, "time_range": "w"},
        {"q": '"{ticker}" 10-K 10-Q annual report filing', "src": SourceType.SERP_NEWS, "time_range": "m"},
        {"q": 'site:finance.yahoo.com "{ticker}"', "src": SourceType.SERP_WEB},
        # Browser: Yahoo Finance quote page — live price, volume, key stats
        {"q": "{ticker}", "src": SourceType.BROWSER,
         "url": "https://finance.yahoo.com/quote/{ticker}/"},
        # F6: press-release wires
        {"q": 'site:businesswire.com "{company}"', "src": SourceType.SERP_NEWS, "time_range": "m"},
    ],
    # MACRO: Regulation, geopolitics, trade — uses WEEK window.
    LensID.MACRO: [
        {"q": '"{company}" sanctions export control', "src": SourceType.SERP_NEWS, "time_range": "w"},
        {"q": '"{company}" CHIPS Act subsidy grant', "src": SourceType.SERP_NEWS, "time_range": "w"},
        {"q": '"{company}" tariff import duty trade', "src": SourceType.SERP_NEWS, "time_range": "w"},
        {"q": '"{company}" supply chain disruption logistics', "src": SourceType.SERP_NEWS, "time_range": "w"},
        {"q": '"{company}" geopolitical regulation policy', "src": SourceType.SERP_NEWS, "time_range": "w"},
        # F6: press-release wires
        {"q": 'site:prnewswire.com "{company}"', "src": SourceType.SERP_NEWS, "time_range": "m"},
    ],
}

INTENSITY_LIMITS = {"low": 5, "medium": 7, "high": 9}


def _quarter(d: date | None = None) -> int:
    d = d or _today()
    return (d.month - 1) // 3 + 1


def generate_queries(
    company_name: str,
    company_ticker: str | None,
    intensity: Literal["low", "medium", "high"] = "high",
    custom_keywords: list[str] | None = None,
    ecosystem_peers: list[str] | None = None,
    search_name: str | None = None,
) -> list[ScrapeQuery]:
    """Build all scrape queries for one company across all 9 lenses.

    Args:
        ecosystem_peers: Names of competitor companies — injected into
            the Competitive lens queries so "NVIDIA vs AMD" becomes concrete.
        search_name: Optional short/common name to use in queries instead
            of the full legal name (e.g. "Google" instead of "Alphabet Inc.").
    """
    today = _today()
    year = today.year
    quarter = _quarter(today)
    # B4 fix: NO fallback ticker derived from the company name. If ticker is
    # missing we skip templates that require it, instead of emitting garbage
    # tickers like "SK" for "SK Hynix" or "TAIWAN" for "Taiwan Semiconductor".
    ticker = company_ticker
    has_ticker = bool(ticker)
    dateb = today.strftime("%Y-%m-%d")
    limit = INTENSITY_LIMITS[intensity]
    # G1: how many article URLs to scrape per SERP query.
    # Bumped low: 1 -> 3 so the news/analyst tabs aren't dominated by social.
    serp_depth = {"low": 3, "medium": 3, "high": 4}.get(intensity, 3)
    # Resolve search-friendly name
    sname = resolve_search_name(company_name, search_name)
    # Build a short competitor context string for the competitive lens
    # Also resolve peer names to their search-friendly versions
    peer_snames = [resolve_search_name(p) for p in (ecosystem_peers or [])[:3]]
    eco_ctx = " ".join(peer_snames) or "competitors"
    queries: list[ScrapeQuery] = []

    for lens_id, templates in QUERY_TEMPLATES.items():
        for tmpl in templates[:limit]:
            q_template = tmpl["q"] or ""
            url_template = tmpl.get("url", "")
            requires_ticker = "{ticker}" in q_template or "{ticker}" in url_template
            if requires_ticker and not has_ticker:
                continue

            # Use search_name for SERP queries, full name for browser URLs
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

    for kw in custom_keywords or []:
        queries.append(ScrapeQuery(
            query_id=f"q_{uuid.uuid4().hex[:12]}",
            company_name=company_name,
            company_ticker=company_ticker,
            lens_id=LensID.SENTIMENT,
            tier=LENS_TIER[LensID.SENTIMENT],
            source_type=SourceType.SERP_NEWS,
            query_text=f'"{sname}" {kw}',
            serp_scrape_depth=serp_depth,
        ))

    return queries
