"""F10: deep-fetch the top-credibility news article per company per scan.

Picks the single highest-credibility article classified as news from a
scrape_data payload, calls browser_fetch() (Bright Data Scraping Browser) to
render the full page text, and returns the rendered text. The caller
(pipeline.py) is responsible for:

  - Passing the rendered text into the analyst prompt as
    "DEEP-FETCHED EVIDENCE — full article text below"
  - Persisting full_text / full_text_fetched_at / full_text_source onto the
    matching news_items row.

Failure modes (Cloudflare, paywall, timeout) are caught and reflected via
full_text_source='snippet_only'.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from app.services.bright_data import browser_fetch
from app.services.news_ranker import _classify_source, _credibility

logger = logging.getLogger(__name__)


def _pick_top_news_url(results: list[dict[str, Any]]) -> tuple[str, str] | None:
    """Return (url, title) for the top-credibility news-class result, or None."""
    best: tuple[float, str, str] | None = None
    for r in results or []:
        url = r.get("url") or ""
        title = r.get("title") or ""
        if not url or not title:
            continue
        if _classify_source(url) != "news":
            continue
        cred = _credibility(url, fallback=0.5)
        if best is None or cred > best[0]:
            best = (cred, url, title)
    return (best[1], best[2]) if best else None


async def deep_fetch_top_news(scrape_data: dict) -> dict | None:
    """Pick the top news article, fetch its full text, return a side-channel dict.

    The return shape:
        {"url": str, "title": str, "full_text": str,
         "fetched_at": iso, "source": "browser" | "snippet_only"}

    Returns None when no news-class result exists in scrape_data['results'].
    """
    results = scrape_data.get("results") or []
    pick = _pick_top_news_url(results)
    if not pick:
        return None
    url, title = pick
    now = datetime.now(timezone.utc).isoformat()
    try:
        html_or_text = await browser_fetch(url)
        text = _strip_to_text(html_or_text)
        if not text:
            return {
                "url": url,
                "title": title,
                "full_text": "",
                "fetched_at": now,
                "source": "snippet_only",
            }
        return {
            "url": url,
            "title": title,
            "full_text": text[:30_000],  # safety cap
            "fetched_at": now,
            "source": "browser",
        }
    except Exception as exc:
        logger.warning("F10 deep_fetch failed for %s: %s", url, exc)
        return {
            "url": url,
            "title": title,
            "full_text": "",
            "fetched_at": now,
            "source": "snippet_only",
        }


def _strip_to_text(html_or_text: str) -> str:
    if not html_or_text:
        return ""
    # If it already looks like text (no tags), return as-is.
    if "<" not in html_or_text:
        return html_or_text.strip()
    # Cheap HTML strip — pipeline already uses Bright Data which often returns
    # rendered text; for the cases where HTML leaks through, strip naively.
    import re

    text = re.sub(r"<script[\s\S]*?</script>", " ", html_or_text, flags=re.IGNORECASE)
    text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text
