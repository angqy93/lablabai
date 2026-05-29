"""Bright Data scraper — SERP API + Scraping Browser.

Two products:
  1. SERP API  → POST https://api.brightdata.com/request  (zone-based REST)
  2. Scraping Browser → Playwright over CDP WebSocket  (handles CAPTCHAs, JS)

All page-level scraping goes through Scraping Browser, which auto-solves
CAPTCHAs and renders JavaScript.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from functools import partial
from urllib.parse import quote_plus

import httpx
from playwright.sync_api import sync_playwright

from app.core.config import settings
from app.models.schemas import ScrapeQuery, ScrapeResult, SourceType
from app.services.query_gen import SOURCE_WEIGHTS

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 90.0
BROWSER_TIMEOUT = 90_000  # ms for Playwright
# G1: bumped 5 -> 8 to absorb the extra browser_fetch load from per-SERP
# article scraping. Still exported for back-compat with callers that
# import MAX_CONCURRENT; M5 uses it only as the SERP cap.
MAX_CONCURRENT = 8
MAX_RETRIES = 2
RETRY_DELAY = 3.0

# --- M5 split semaphores ---------------------------------------------------
# SERP API calls are cheap (HTTPS POST → ~1-3s). Article browser_fetch
# is expensive (Playwright CDP → ~3-15s). Before M5 a single semaphore
# wrapped both, so a busy article phase blocked new SERP queries from
# starting. Now each tier has its own bound; release the SERP slot the
# moment serp_search() returns so the next query can fire.
_serp_sem: asyncio.Semaphore | None = None
_article_sem: asyncio.Semaphore | None = None


def _get_serp_sem() -> asyncio.Semaphore:
    global _serp_sem
    if _serp_sem is None:
        _serp_sem = asyncio.Semaphore(settings.bright_data_serp_concurrency)
    return _serp_sem


def _get_article_sem() -> asyncio.Semaphore:
    global _article_sem
    if _article_sem is None:
        _article_sem = asyncio.Semaphore(settings.bright_data_article_concurrency)
    return _article_sem
# ---------------------------------------------------------------------------

# SERP API endpoint
BRIGHT_DATA_API = "https://api.brightdata.com/request"


def _headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.bright_data_api_key}",
        "Content-Type": "application/json",
    }


def _domain(url: str) -> str:
    m = re.search(r"https?://(?:www\.)?([^/]+)", url)
    return m.group(1) if m else "unknown"


# ---------------------------------------------------------------------------
# SERP API — Google search via REST
# ---------------------------------------------------------------------------

async def serp_search(
    query: str,
    search_type: str = "news",
    num_results: int = 5,
    time_range: str | None = None,
) -> list[dict]:
    """Search Google via Bright Data SERP API zone.

    Args:
        time_range: Google tbs param — "d"=24h, "w"=week, "m"=month.
                    Defaults to "d" for news, None for web.

    R3: num_results default 10 → 5; `site:` queries return 5 highly
    relevant results, asking for 10 returns diminishing duplicates.
    R3: tbs time filter now also applied to SERP_WEB (was: news only),
    so SOCIAL queries with time_range="w" actually honour the week filter.
    M5: gated by _serp_sem so the SERP tier has its own concurrency
    bound independent of the slower article-fetch tier.
    """
    q_encoded = quote_plus(query)
    if search_type == "news":
        tbs = time_range or "d"  # default 24h for news
        google_url = f"https://www.google.com/search?q={q_encoded}&tbm=nws&hl=en&gl=us&num={num_results}&tbs=qdr:{tbs}"
    else:
        google_url = f"https://www.google.com/search?q={q_encoded}&hl=en&gl=us&num={num_results}"
        if time_range and time_range not in ("none", ""):
            google_url += f"&tbs=qdr:{time_range}"

    sem = _get_serp_sem() if settings.bright_data_split_sems else None
    async def _do_post():
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
            resp = await client.post(
                BRIGHT_DATA_API,
                headers=_headers(),
                json={
                    "zone": settings.bright_data_serp_zone,
                    "url": google_url,
                    "format": "raw",
                },
            )
            resp.raise_for_status()
            return resp

    if sem is not None:
        async with sem:
            resp = await _do_post()
    else:
        resp = await _do_post()

    # Bright Data SERP zone returns either parsed JSON (current default —
    # application/json with `organic[]` / `news[]` arrays) OR raw HTML
    # (older `format=raw` behaviour). Handle both so the upgrade does not
    # silently empty `article_urls`.
    body = resp.text
    ctype = (resp.headers.get("content-type") or "").lower()

    is_json = "application/json" in ctype or body.lstrip().startswith("{")
    parsed: dict | None = None
    if is_json:
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = None

    if parsed is not None:
        # ── JSON path ───────────────────────────────────────────────────
        # Web SERP carries organic[]; news SERP carries news[]. Some zones
        # return both. Merge in display order, keeping web first.
        entries: list[dict] = []
        for key in ("organic", "news", "top_stories"):
            arr = parsed.get(key)
            if isinstance(arr, list):
                entries.extend(arr)

        urls: list[str] = []
        text_lines: list[str] = []
        for e in entries:
            if not isinstance(e, dict):
                continue
            link = e.get("link") or e.get("url")
            if isinstance(link, str) and link.startswith("http"):
                # Skip Google's own UI URLs (shopping, maps, image search).
                if "google.com" in link or "googleapis.com" in link:
                    continue
                urls.append(link)
            title = (e.get("title") or "").strip()
            desc = (e.get("description") or e.get("snippet") or "").strip()
            src = (e.get("source") or "").strip()
            line = " — ".join([p for p in (src, title, desc) if p])
            if line:
                text_lines.append(line)

        # Deduplicate URLs while preserving order.
        seen: set[str] = set()
        unique_urls: list[str] = []
        for u in urls:
            if u not in seen:
                seen.add(u)
                unique_urls.append(u)

        text = "\n".join(text_lines).strip() or json.dumps(parsed)[:2000]
        # R7 fix: news_ranker._extract_from_raw_content expects a JSON
        # envelope keyed by "news"/"organic" with link/title/description.
        # Pass a compact rebuild so persistence can materialise NewsItem
        # rows from each scrape. Keep raw_text for the analyst prompt.
        envelope: dict = {}
        if isinstance(parsed.get("organic"), list):
            envelope["organic"] = parsed["organic"][:10]
        if isinstance(parsed.get("news"), list):
            envelope["news"] = parsed["news"][:10]
        if isinstance(parsed.get("top_stories"), list):
            envelope["top_stories"] = parsed["top_stories"][:10]
        return [{
            "raw_html": "",
            "raw_text": text,
            "article_urls": unique_urls[:5],
            "organic_results": entries[:10],
            "envelope_json": json.dumps(envelope) if envelope else "",
        }]

    # ── HTML fallback (legacy zone behaviour) ──────────────────────────
    html = body
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text).strip()

    urls: list[str] = []
    for m in re.finditer(r'/url\?q=(https?://[^&"]+)', html):
        url = m.group(1)
        if "google.com" not in url and "googleapis.com" not in url:
            urls.append(url)
    if not urls:
        for m in re.finditer(r'href="(https?://(?!www\.google\.|accounts\.google\.)[^"]+)"', html):
            urls.append(m.group(1))
    seen: set[str] = set()
    unique_urls: list[str] = []
    for u in urls:
        if u not in seen:
            seen.add(u)
            unique_urls.append(u)

    return [{"raw_html": html, "raw_text": text, "article_urls": unique_urls[:5]}]


# ---------------------------------------------------------------------------
# Scraping Browser — Playwright over CDP (sync API in thread)
# ---------------------------------------------------------------------------

def _browser_fetch_sync(url: str, wss: str) -> str:
    """Sync Playwright — runs in a thread to avoid Windows event loop issues."""
    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(wss)
        try:
            page = browser.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=BROWSER_TIMEOUT)
            try:
                page.wait_for_load_state("networkidle", timeout=15_000)
            except Exception:
                pass  # networkidle timeout is non-fatal
            content = page.content()
        finally:
            browser.close()
    return content


async def article_fetch(url: str) -> str:
    """Fetch a URL via Bright Data Web Unlocker (REST API).

    Phase 22.2: pure async httpx — no Playwright, no thread pool, no
    Windows event-loop hazards. Returns rendered page text (HTML
    stripped + whitespace collapsed). Raises on HTTP error so the
    execute_query retry wrapper can react.
    """
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
        resp = await client.post(
            BRIGHT_DATA_API,
            headers=_headers(),
            json={
                "zone": settings.bright_data_unlocker_zone,
                "url": url,
                "format": "raw",
            },
        )
        resp.raise_for_status()

    html = resp.text
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text).strip()
    return text


async def browser_fetch(url: str) -> str:
    """Fetch a URL — Web Unlocker REST preferred, Playwright CDP fallback.

    Phase 22.2: when bright_data_unlocker_zone is set, route through the
    REST API instead of Playwright CDP. The CDP path silently fails on
    Windows due to a thread-affinity bug (M6) — the REST path is fully
    async and safe everywhere.

    M6: when REST is unavailable, prefer the pre-warmed BrowserPool. On
    any pool error fall back to the v0.9 one-shot CDP path so a flaky
    pool slot can never break the scan mid-stream.
    """
    if settings.bright_data_unlocker_zone:
        return await article_fetch(url)

    # Local import to dodge any circular issue with module init order.
    from app.services.browser_pool import get_pool

    pool = get_pool()
    if pool is not None:
        try:
            return await pool.fetch(url, BROWSER_TIMEOUT)
        except Exception as exc:
            logger.warning(
                "M6 pool fetch failed for %s — falling back to one-shot CDP: %s",
                url, exc,
            )

    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        None, partial(_browser_fetch_sync, url, settings.bright_data_browser_wss)
    )


# R3: paywall blocklist — Web Unlocker returns the paywall/subscribe
# page for these domains, not the article body. Skip article scraping
# (the SERP snippet still carries the headline + 300 chars from Google).
#
# 2026-05-29: added finance.yahoo.com after every Web Unlocker call to that
# host returned 502 Bad Gateway across a full scan run. The SERP `news`
# response from Bright Data already carries each Yahoo article's title +
# description, so scraping the body adds nothing but latency and retries.
PAYWALL_DOMAINS: frozenset[str] = frozenset({
    "ft.com",
    "bloomberg.com",
    "digitimes.com",
    "wsj.com",
    "barrons.com",
    "theinformation.com",
    "seekingalpha.com",
    "nytimes.com",
    "finance.yahoo.com",
    "yahoo.com",
})


def _is_paywalled(url: str) -> bool:
    """Return True if the URL belongs to a known paywalled domain."""
    domain = _domain(url)
    if domain in PAYWALL_DOMAINS:
        return True
    parts = domain.split(".")
    if len(parts) > 2:
        parent = ".".join(parts[-2:])
        if parent in PAYWALL_DOMAINS:
            return True
    return False


def _source_credibility(url: str) -> float:
    """Look up source credibility weight by domain."""
    domain = _domain(url)
    # Check exact match, then parent domain
    if domain in SOURCE_WEIGHTS:
        return SOURCE_WEIGHTS[domain]
    # Try parent: jobs.linkedin.com → linkedin.com
    parts = domain.split(".")
    if len(parts) > 2:
        parent = ".".join(parts[-2:])
        if parent in SOURCE_WEIGHTS:
            return SOURCE_WEIGHTS[parent]
    return 0.5  # default


# ---------------------------------------------------------------------------
# Unified dispatcher
# ---------------------------------------------------------------------------

async def execute_query(query: ScrapeQuery) -> list[ScrapeResult]:
    """Route a single ScrapeQuery to the correct Bright Data product.

    Retries once on 5xx errors or timeouts.
    """
    for attempt in range(MAX_RETRIES + 1):
        try:
            return await _execute_query_inner(query)
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            # L5f: auth errors (401/403) mean the API key is bad — retrying
            # burns time and serp_zone quota for no gain. Raise immediately
            # so the scan aborts at the first query instead of after
            # MAX_RETRIES * delay per query.
            if code in (401, 403):
                logger.error(
                    "Bright Data auth error %s for %s — aborting (check BRIGHT_DATA_API_KEY)",
                    code, query.query_id,
                )
                raise
            if code in (429, 500, 502, 503, 504) and attempt < MAX_RETRIES:
                logger.warning("Retry %s (HTTP %s)", query.query_id, code)
                await asyncio.sleep(RETRY_DELAY)
                continue
            logger.error("HTTP %s for %s", code, query.query_id)
        except (httpx.TimeoutException, asyncio.TimeoutError) as exc:
            if attempt < MAX_RETRIES:
                logger.warning("Retry %s (timeout, attempt %d)", query.query_id, attempt + 1)
                await asyncio.sleep(RETRY_DELAY * (attempt + 1))
                continue
            logger.error("Timeout for %s after %d attempts", query.query_id, MAX_RETRIES + 1)
        except (httpx.ConnectError, httpx.RemoteProtocolError, ConnectionError) as exc:
            if attempt < MAX_RETRIES:
                logger.warning("Retry %s (connection error, attempt %d)", query.query_id, attempt + 1)
                await asyncio.sleep(RETRY_DELAY * (attempt + 1))
                continue
            logger.error("Connection failed for %s after %d attempts: %s", query.query_id, MAX_RETRIES + 1, exc)
        except Exception as exc:
            msg = str(exc)
            if "robots.txt" in msg or "brob" in msg:
                logger.warning("Blocked by robots.txt for %s — skipping", query.query_id)
            else:
                logger.exception("Error executing query %s", query.query_id)
            break  # don't retry non-transient errors
    return []


async def _execute_query_inner(query: ScrapeQuery) -> list[ScrapeResult]:
    """Inner dispatch — called by execute_query with retry wrapper."""
    # SERP queries → Google search via REST API + per-article browser_fetch (G1)
    if query.source_type in (SourceType.SERP_NEWS, SourceType.SERP_WEB):
        st = "news" if query.source_type == SourceType.SERP_NEWS else "web"
        items = await serp_search(
            query.query_text, search_type=st,
            time_range=query.time_range,
        )
        if not items:
            return []
        item = items[0]
        article_urls = item.get("article_urls", [])

        # G1: SERP snippet result #0 — cheap immediate context, kept so the
        # analyst always has something even if every browser_fetch fails.
        snippet_url = article_urls[0] if article_urls else query.query_text
        # R7 fix: news_ranker.rank_news → _extract_from_raw_content expects a
        # JSON envelope with news[] / organic[] entries. Prefer the JSON
        # envelope rebuilt by serp_search; fall back to clean text for older
        # callers / SERP rows that returned no parsed envelope.
        envelope_json = item.get("envelope_json") or ""
        raw_content_for_persist = envelope_json or item["raw_text"][:5000]
        results: list[ScrapeResult] = [
            ScrapeResult(
                query_id=query.query_id,
                company_name=query.company_name,
                lens_id=query.lens_id,
                tier=query.tier,
                source_type=query.source_type,
                url=snippet_url,
                title=f"SERP: {query.query_text[:100]}",
                snippet=item["raw_text"][:500],
                raw_content=raw_content_for_persist[:8000],
                source_name=_domain(snippet_url) if snippet_url.startswith("http") else "Google",
                source_credibility=0.5,
                article_urls=article_urls[:5],
            )
        ]

        # G1 + M5: scrape top-N articles. Depth comes from the ScrapeQuery
        # (low=1, medium=2, high=3). Article fetches run in parallel,
        # each gated by _article_sem so the system never exceeds the
        # configured browser concurrency cap.
        depth = max(0, int(query.serp_scrape_depth or 0))
        article_sem = (
            _get_article_sem() if settings.bright_data_split_sems else None
        )

        async def _fetch_one(url: str) -> str | None:
            try:
                if article_sem is not None:
                    async with article_sem:
                        return await browser_fetch(url)
                return await browser_fetch(url)
            except Exception as exc:
                logger.warning("M5 article fetch failed for %s: %s", url, exc)
                return None

        # R3: skip paywalled domains — the SERP snippet from those sites
        # already carries the headline + lead paragraph; scraping returns
        # a subscribe prompt that pollutes the analyst's context.
        target_urls: list[str] = []
        for u in article_urls:
            if len(target_urls) >= depth:
                break
            if _is_paywalled(u):
                logger.debug("Skipping paywalled URL: %s", u)
                continue
            target_urls.append(u)
        htmls = await asyncio.gather(*[_fetch_one(u) for u in target_urls])
        for url, html in zip(target_urls, htmls):
            if not html:
                continue
            text = re.sub(r"<[^>]+>", " ", html)
            text = re.sub(r"\s+", " ", text).strip()
            if not text:
                continue
            results.append(
                ScrapeResult(
                    query_id=f"{query.query_id}_art{len(results)}",
                    company_name=query.company_name,
                    lens_id=query.lens_id,
                    tier=query.tier,
                    source_type=query.source_type,
                    url=url,
                    title=text[:150],
                    snippet=text[:500],
                    raw_content=text[:5000],
                    source_name=_domain(url),
                    source_credibility=_source_credibility(url),
                    article_urls=[url],
                )
            )
        return results

    # All page scraping → Scraping Browser (handles CAPTCHAs + JS)
    elif query.source_type in (
        SourceType.WEB_SCRAPER,
        SourceType.BROWSER,
        SourceType.WEB_UNLOCKER,
    ):
        html = await browser_fetch(query.query_text)
        text = re.sub(r"<[^>]+>", " ", html)
        text = re.sub(r"\s+", " ", text).strip()
        return [
            ScrapeResult(
                query_id=query.query_id,
                company_name=query.company_name,
                lens_id=query.lens_id,
                tier=query.tier,
                source_type=query.source_type,
                url=query.query_text,
                title=text[:150],
                snippet=text[:500],
                raw_content=text[:5000],
                source_name=_domain(query.query_text),
                source_credibility=_source_credibility(query.query_text),
            )
        ]

    return []


async def execute_queries(
    queries: list[ScrapeQuery],
    concurrency: int = MAX_CONCURRENT,
) -> list[ScrapeResult]:
    """Execute many queries.

    G1: deduplicates ScrapeResults by URL so the same article surfacing
    from multiple SERP queries is only scraped + emitted once.

    M5: when bright_data_split_sems=True (default), per-query bounding
    is handled inside serp_search (_serp_sem) and the article-fetch
    loop (_article_sem) so the outer semaphore is dropped — letting the
    fast SERP tier overlap with the slow article tier instead of one
    blocking the other. When split_sems=False (rollback path) we keep
    the original single-semaphore behaviour with `concurrency` as cap.
    """
    seen_urls: set[str] = set()
    lock = asyncio.Lock()

    if settings.bright_data_split_sems:
        async def _bounded(q: ScrapeQuery) -> list[ScrapeResult]:
            results = await execute_query(q)
            unique: list[ScrapeResult] = []
            async with lock:
                for r in results:
                    if r.url in seen_urls:
                        continue
                    seen_urls.add(r.url)
                    unique.append(r)
            return unique
    else:
        sem = asyncio.Semaphore(concurrency)

        async def _bounded(q: ScrapeQuery) -> list[ScrapeResult]:
            async with sem:
                results = await execute_query(q)
            unique: list[ScrapeResult] = []
            async with lock:
                for r in results:
                    if r.url in seen_urls:
                        continue
                    seen_urls.add(r.url)
                    unique.append(r)
            return unique

    nested = await asyncio.gather(*[_bounded(q) for q in queries])
    return [r for batch in nested for r in batch]
