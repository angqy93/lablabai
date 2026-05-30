"""Extract + rank individual news items from cached raw_results.

raw_content for SERP queries is a JSON-encoded payload of the form:
    {"organic":[{"link","title","description","source","date","global_rank"}, ...],
     "news":    [...same shape with "date"=e.g. "21 hours ago"...]}

We parse all of those out, score by source_credibility * recency * signal_link
bonus, dedupe by URL, and return the top N.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


# Per-lens age cutoffs. Each lens has a different publication rhythm:
#   news        → wire-service cadence, only care about past 24h
#   social      → Dataset API returns week-old posts anyway
#   industry    → analyst pieces publish weekly (SeekingAlpha, SemiAnalysis)
#   fundamentals→ earnings PRs are quarterly
#   context     → macro/policy PRs publish monthly
# Items with NULL published_at are DROPPED (Fix N6) — trafilatura now extracts
# dates from HTML so legitimate articles have dates; undated items are quote
# pages, landing pages, or other non-article content.
MAX_AGE_DAYS_BY_LENS: dict[str, int] = {
    "social":       7,
    "news":         1,
    "industry":     14,
    "fundamentals": 90,
    "context":      30,
}
DEFAULT_MAX_AGE_DAYS = 7
# Keep for backward compat with any external callers.
MAX_NEWS_AGE_DAYS = DEFAULT_MAX_AGE_DAYS


# R3: legacy → canonical 5-lens mapping. Inline to avoid a circular import
# with app.models.schemas at module load time.
_LEGACY_LENS_TO_NEW: dict[str, str] = {
    "social": "social",
    "sentiment": "news",
    "insider": "news",
    "news": "news",
    "technical": "industry",
    "pricing": "industry",
    "competitive": "industry",
    "industry": "industry",
    "financial": "fundamentals",
    "fundamentals": "fundamentals",
    "macro": "context",
    "workforce": "context",
    "context": "context",
}


def _normalise_lens_id_safe(value: Any) -> str:
    if not value:
        return ""
    return _LEGACY_LENS_TO_NEW.get(str(value).lower(), str(value).lower())


# Stop-word set for headline-keyword overlap (same idea as pipeline._extract_keywords).
_STOP = {
    "the", "a", "an", "is", "are", "was", "were", "in", "on", "at", "to", "for",
    "of", "and", "or", "but", "with", "from", "by", "that", "this", "has", "have",
    "had", "be", "been", "its", "not", "can", "may", "will", "also", "about",
    "more", "most", "some", "any", "all", "new", "one", "two", "into", "out",
    "company", "stock", "shares", "share",
}


def _keywords(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-zA-Z]{4,}", (text or "").lower())} - _STOP


_AGE_RE = re.compile(
    r"(\d+)\s*(minute|hour|day|week|month|year)s?\s*ago", re.IGNORECASE
)


def _parse_relative_age(s: str | None) -> datetime | None:
    if not s:
        return None
    # Relative strings: "3 hours ago", "2 days ago", etc.
    m = _AGE_RE.search(s)
    if m:
        n = int(m.group(1))
        unit = m.group(2).lower()
        delta = {
            "minute": timedelta(minutes=n),
            "hour":   timedelta(hours=n),
            "day":    timedelta(days=n),
            "week":   timedelta(weeks=n),
            "month":  timedelta(days=30 * n),
            "year":   timedelta(days=365 * n),
        }[unit]
        return datetime.now(timezone.utc) - delta
    # ISO 8601 timestamps from Dataset APIs (e.g. "2026-05-26T14:37:54.545Z")
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        pass
    return None


def _recency_weight(published_at: datetime | None) -> float:
    if not published_at:
        return 0.5
    # DB rows come back as timezone-naive; treat as UTC.
    if published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=timezone.utc)
    age = datetime.now(timezone.utc) - published_at
    if age <= timedelta(days=1):
        return 1.0
    if age <= timedelta(days=7):
        return 0.7
    if age <= timedelta(days=30):
        return 0.4
    return 0.2


def _fix_mojibake(s: str) -> str:
    """Repair Bright Data payloads that were UTF-8 mis-decoded as Latin-1."""
    if not s or all(ord(c) < 128 for c in s):
        return s
    try:
        repaired = s.encode("latin1").decode("utf-8")
        # Only accept the repair if it removed obvious mojibake (Â, â followed by control bytes).
        if any(seq in s for seq in ("Â", "â", "™", "€", "Ã")):
            return repaired
    except (UnicodeDecodeError, UnicodeEncodeError):
        pass
    return s


def _age_label(published_at: datetime | None, raw: str | None = None) -> str:
    if not published_at:
        cleaned = "".join(ch for ch in (raw or "") if ch.isascii() and ch.isprintable()).strip()
        return cleaned or "—"
    if published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=timezone.utc)
    age = datetime.now(timezone.utc) - published_at
    minutes = int(age.total_seconds() // 60)
    if minutes < 60:
        return f"{max(minutes, 1)}m ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h ago"
    days = hours // 24
    if days < 7:
        return f"{days}d ago"
    weeks = days // 7
    if weeks < 5:
        return f"{weeks}w ago"
    months = days // 30
    if months < 12:
        return f"{months}mo ago"
    return f"{days // 365}y ago"


def _host(url: str) -> str:
    try:
        return urlparse(url).netloc.lower().lstrip("www.")
    except Exception:
        return ""


def _source_label(raw_source: str | None, url: str) -> str:
    if raw_source:
        return raw_source
    h = _host(url)
    if not h:
        return "Unknown"
    name = h.split(".")[0]
    return name.capitalize()


def _id(url: str, headline: str) -> str:
    h = hashlib.sha1(f"{url}|{headline}".encode("utf-8", "ignore")).hexdigest()
    return h[:12]


_SOURCE_WEIGHTS = {
    "reuters.com": 0.95, "apnews.com": 0.95, "bloomberg.com": 0.95,
    "seekingalpha.com": 0.90, "finance.yahoo.com": 0.90, "wsj.com": 0.90,
    "semianalysis.com": 0.85, "trendforce.com": 0.85, "cnbc.com": 0.85,
    "tipranks.com": 0.80, "marketwatch.com": 0.80, "barrons.com": 0.80,
    "linkedin.com": 0.75, "glassdoor.com": 0.70, "youtube.com": 0.60,
    "reddit.com": 0.50, "news.ycombinator.com": 0.55,
    "stocktwits.com": 0.45, "x.com": 0.45, "twitter.com": 0.45,
    "teamblind.com": 0.40, "jobstreet.com": 0.50,
}


# Domain → source_class mapping. Order matters: longer host-suffix wins.
# F6: expanded to capture SERP results that previously fell through to "other"
# (MSN, Globe&Mail, EconomicTimes, AnalyticsInsight, ZeroHedge, etc.). Yahoo
# Finance moved from analyst→news (it's journalism more than sell-side analyst).
_NEWS_HOSTS = {
    "reuters.com", "apnews.com", "bloomberg.com", "wsj.com", "ft.com",
    "cnbc.com", "marketwatch.com", "barrons.com", "investing.com",
    "theglobeandmail.com", "economictimes.com", "msn.com",
    "businessinsider.com", "forbes.com", "nytimes.com", "fortune.com",
    "axios.com", "techcrunch.com", "theinformation.com",
    # F6 additions
    "analyticsinsight.net", "zerohedge.com", "streetinsider.com",
    "benzinga.com", "foxbusiness.com", "businesswire.com",
    "prnewswire.com", "globenewswire.com", "finance.yahoo.com",
}
_ANALYST_HOSTS = {
    "seekingalpha.com", "tipranks.com", "semianalysis.com", "trendforce.com",
}
_FILING_HOSTS = {"sec.gov"}
_SOCIAL_HOSTS = {
    "reddit.com", "x.com", "twitter.com", "stocktwits.com", "teamblind.com",
    "youtube.com", "news.ycombinator.com",
}
_JOBS_HOSTS = {
    "glassdoor.com", "linkedin.com", "jobstreet.com", "indeed.com",
}


def _classify_source(url: str) -> str:
    """Return the source_class for a URL: news | analyst | filing | social | jobs | other."""
    host = _host(url)
    if not host:
        return "other"
    # LinkedIn /jobs vs LinkedIn posts — be specific.
    if "linkedin.com/jobs" in url.lower():
        return "jobs"
    if host in _NEWS_HOSTS:
        return "news"
    if host in _ANALYST_HOSTS:
        return "analyst"
    if host in _FILING_HOSTS or "/sec.gov/" in url.lower():
        return "filing"
    if host in _SOCIAL_HOSTS:
        return "social"
    if host in _JOBS_HOSTS:
        return "jobs"
    # Parent-domain fallback.
    parts = host.split(".")
    if len(parts) > 2:
        parent = ".".join(parts[-2:])
        if parent in _NEWS_HOSTS:
            return "news"
        if parent in _ANALYST_HOSTS:
            return "analyst"
        if parent in _FILING_HOSTS:
            return "filing"
        if parent in _SOCIAL_HOSTS:
            return "social"
        if parent in _JOBS_HOSTS:
            return "jobs"
    return "other"


# Default source-class mix for the dashboard "facts" view.
FACT_CLASSES = ("news", "analyst", "filing")
SOCIAL_CLASSES = ("social",)


def _credibility(url: str, fallback: float = 0.5) -> float:
    host = _host(url)
    if host in _SOURCE_WEIGHTS:
        return _SOURCE_WEIGHTS[host]
    parts = host.split(".")
    if len(parts) > 2:
        parent = ".".join(parts[-2:])
        if parent in _SOURCE_WEIGHTS:
            return _SOURCE_WEIGHTS[parent]
    return fallback


def _signal_link(headline: str, signal_keywords: list[set[str]]) -> tuple[float, str | None, str]:
    """Return (bonus, matched_signal_id, matched_direction)."""
    if not signal_keywords:
        return 1.0, None, "neutral"
    hk = _keywords(headline)
    best_overlap = 0
    best_sig_id: str | None = None
    best_direction = "neutral"
    for sig in signal_keywords:
        kws = sig["kw"]
        overlap = len(hk & kws)
        if overlap > best_overlap:
            best_overlap = overlap
            best_sig_id = sig.get("id")
            best_direction = sig.get("direction") or "neutral"
    if best_overlap >= 2:
        return 1.15, best_sig_id, best_direction
    if best_overlap == 1:
        return 1.05, best_sig_id, best_direction
    return 1.0, None, "neutral"


def _extract_from_raw_content(
    raw_content: str | None,
    parent_lens: str,
    parent_source_credibility: float,
) -> list[dict[str, Any]]:
    """Parse the SERP JSON envelope and return individual article dicts."""
    if not raw_content:
        return []
    try:
        data = json.loads(raw_content)
    except (ValueError, TypeError):
        return []
    items: list[dict[str, Any]] = []
    for bucket in ("news", "organic"):
        for entry in data.get(bucket, []) or []:
            url = entry.get("link") or ""
            title = entry.get("title") or ""
            if not url or not title:
                continue
            description = entry.get("description") or ""
            date_raw = entry.get("date")
            published_at = _parse_relative_age(date_raw)
            items.append(
                {
                    "url": url,
                    "title": title,
                    "description": description,
                    "date_raw": date_raw,
                    "published_at": published_at,
                    "source_raw": entry.get("source"),
                    "lens_id": parent_lens,
                    "source_credibility": _credibility(
                        url, fallback=parent_source_credibility
                    ),
                    "source_class": _classify_source(url),
                }
            )
    return items


def rank_news(
    *,
    raw_results: list[dict[str, Any]],
    extracted_signals: list[dict[str, Any]],
    limit: int = 10,
    direction_filter: str | None = None,
    lens_filter: str | None = None,
    class_filter: tuple[str, ...] | None = None,
    suppress_low_value: bool = True,
    company_name: str | None = None,
) -> list[dict[str, Any]]:
    """Walk raw_results, extract individual articles, rank them.

    Args:
        class_filter: only keep items whose source_class is in this set.
            Defaults to ("news","analyst","filing","social","jobs","other")
            i.e. no filter. Pass FACT_CLASSES for fact-only views, or
            SOCIAL_CLASSES for the Sentiment Pulse.
        suppress_low_value: drop subreddit landing pages and profile pages
            whose title is just "r/foo" or matches the company name verbatim.
            These dilute the news table.
    """
    signal_keywords = [
        {
            "id": s.get("signal_id"),
            "direction": s.get("direction") or "neutral",
            "kw": _keywords(s.get("headline", "")),
        }
        for s in extracted_signals
        if s.get("headline")
    ]

    # URL → direction map built from analyst source_urls. When the AI cites
    # a specific Reddit/X URL in a signal, that URL's NewsItem inherits the
    # signal's direction directly — no keyword heuristics needed.
    _url_signal_dir: dict[str, str] = {}
    for s in extracted_signals:
        sig_dir = s.get("direction") or "neutral"
        for src_url in (s.get("source_urls") or []):
            if src_url and src_url not in _url_signal_dir:
                _url_signal_dir[src_url] = sig_dir

    all_items: list[dict[str, Any]] = []
    for r in raw_results:
        items = _extract_from_raw_content(
            r.get("raw_content"),
            parent_lens=r.get("lens_id", "unknown"),
            parent_source_credibility=float(r.get("source_credibility") or 0.5),
        )
        all_items.extend(items)

    # Per-lens age cutoff + NULL-date gate.
    # Items with no published_at are dropped (Fix N6) — trafilatura now
    # extracts dates from article HTML so undated items are non-article
    # pages (quote pages, homepages) that shouldn't be in Intelligence.
    now = datetime.now(timezone.utc)

    def _within_window(it: dict) -> bool:
        pub = it.get("published_at")
        if pub is None:
            return False  # drop NULL-dated items
        # Normalize to timezone-aware UTC. DB rows come back as naive datetimes;
        # _parse_relative_age() returns aware ones. Treat naive as UTC.
        if isinstance(pub, str):
            try:
                pub = datetime.fromisoformat(pub.replace("Z", "+00:00"))
            except (ValueError, AttributeError):
                return False
        if isinstance(pub, datetime):
            if pub.tzinfo is None:
                pub = pub.replace(tzinfo=timezone.utc)
        else:
            return False
        lens = _normalise_lens_id_safe(it.get("lens_id") or "")
        max_days = MAX_AGE_DAYS_BY_LENS.get(lens, DEFAULT_MAX_AGE_DAYS)
        return pub >= now - timedelta(days=max_days)

    all_items = [it for it in all_items if _within_window(it)]

    # Score + dedupe
    seen: set[str] = set()
    scored: list[dict[str, Any]] = []
    for it in all_items:
        url = it["url"]
        host_path = _host(url) + urlparse(url).path
        if host_path in seen:
            continue
        seen.add(host_path)

        # Source-class filter
        source_class = it.get("source_class", "other")
        if class_filter is not None and source_class not in class_filter:
            continue

        # Suppress low-value items (subreddit landing pages etc.)
        title = it["title"].strip()
        if suppress_low_value:
            if title.lower().startswith("r/") and len(title) <= 30:
                continue
            if title.lower().startswith("subreddit"):
                continue

        cred = it["source_credibility"]
        recency = _recency_weight(it["published_at"])
        bonus, matched_sig, matched_dir = _signal_link(it["title"], signal_keywords)
        # Bump fact-class items relative to social.
        class_boost = {"news": 1.15, "analyst": 1.10, "filing": 1.20}.get(source_class, 1.0)
        score = cred * recency * bonus * class_boost

        # Company-name relevance gate: heavily penalise articles that don't mention
        # the company anywhere — prevents "Oil drops 20%" from outranking a
        # WDC-specific article just because reuters.com has higher credibility.
        if company_name:
            co_kw = {w.lower() for w in re.findall(r"[a-zA-Z]{3,}", company_name)}
            hl_kw = {w.lower() for w in re.findall(r"[a-zA-Z]{3,}", title)}
            desc_kw = {w.lower() for w in re.findall(r"[a-zA-Z]{3,}", it.get("description", ""))}
            if co_kw & hl_kw:
                score *= 1.5   # company name in headline → boost
            elif co_kw & desc_kw:
                score *= 1.1   # company name in description → mild boost
            else:
                score *= 0.4   # no company mention → demote strongly

        direction = matched_dir if matched_sig else "neutral"
        # Social items get tighter signal-link gate (overlap=1 is too noisy).
        if source_class == "social" and matched_sig and bonus < 1.15:
            direction = "neutral"
        # URL-based signal propagation: if this item's URL was cited in an
        # analyst signal's source_urls, use that signal's direction directly
        # instead of keyword heuristics. This lets the AI agent's nuanced
        # judgment (engagement + content) propagate to the NewsItem row.
        if url in _url_signal_dir:
            direction = _url_signal_dir[url]
        # For news/analyst items with no signal match, apply lexicon classification
        # to the headline. News headlines are factual and classifiable without
        # engagement data ("Jim Cramer says Nvidia is a clear winner" → positive).
        elif direction == "neutral" and source_class in ("news", "analyst"):
            direction = _classify_social_tone(title)

        if direction_filter and direction != direction_filter:
            continue
        if lens_filter and it["lens_id"] != lens_filter:
            continue

        scored.append(
            {
                "id": _id(url, it["title"]),
                "source": _fix_mojibake(_source_label(it["source_raw"], url)),
                "source_credibility": round(cred, 3),
                "source_class": source_class,
                "url": url,
                "headline": _fix_mojibake(it["title"]),
                "snippet": _fix_mojibake(it["description"][:500]),
                "published_at": it["published_at"].isoformat() if it["published_at"] else None,
                "age_label": _age_label(it["published_at"], it.get("date_raw")),
                "direction": direction,
                # R3: collapse legacy 9-lens ids to canonical 5-lens ids.
                "lens_id": _normalise_lens_id_safe(it["lens_id"]),
                "importance_score": round(score, 4),
            }
        )

    scored.sort(key=lambda x: x["importance_score"], reverse=True)
    return scored[:limit]


_BULLISH_WORDS = {
    "surge", "surges", "surging", "soar", "soars", "soaring",
    "rally", "rallies", "rallying", "bullish", "buy", "upgrade",
    "upgraded", "all-time high", "ath", "beat", "beats", "outperform",
    "outperforms", "$1t", "trillion", "record high", "moon", "moonshot",
    "breakout", "strong", "stronger", "boom", "winning", "win", "wins",
    "skyrocket", "soared", "jump", "jumps", "surged", "rally",
    # Analyst language that signals bullish view
    "raised", "raises", "raise", "price target", "top pick",
    "overweight", "accumulate", "positive catalyst", "upside",
    "opportunity", "growth", "recovery", "rebound", "bottomed",
}
_BEARISH_WORDS = {
    "plunge", "plunges", "plunging", "crash", "crashes", "tank", "tanks",
    "bearish", "sell", "downgrade", "downgraded", "miss", "misses",
    "lawsuit", "probe", "investigation", "tariff", "ban", "banned",
    "weak", "weaker", "worst", "decline", "declines", "drop", "drops",
    "dropped", "fell", "abandoned", "retires", "loss", "losses",
    "slump", "slumps", "tumbles", "fears", "concerns", "warning",
    "warns", "cut", "cuts",
}


def _classify_social_tone(headline: str) -> str:
    """F3: deterministic lexicon classifier for the Sentiment Pulse.

    Returns "positive" | "negative" | "neutral" based on which lexicon
    has more hits in the lowercased headline. Ties resolve to neutral.
    """
    if not headline:
        return "neutral"
    h = headline.lower()
    pos = sum(1 for w in _BULLISH_WORDS if w in h)
    neg = sum(1 for w in _BEARISH_WORDS if w in h)
    if pos > neg:
        return "positive"
    if neg > pos:
        return "negative"
    return "neutral"


def aggregate_sentiment(
    *,
    raw_results: list[dict[str, Any]],
    extracted_signals: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute the Sentiment Pulse: volume + tone + viral threads from social items.

    F3: tone uses _classify_social_tone (lexicon) instead of the
    signal-link-derived direction which was suppressing nearly every
    item to neutral.
    F4: volume falls back to scraped_at when published_at is null, so
    the 30-day strip isn't empty for items the SERP parser couldn't
    date-stamp.
    """
    from collections import Counter
    from datetime import date as date_cls, timedelta

    items = rank_news(
        raw_results=raw_results,
        extracted_signals=extracted_signals,
        limit=200,
        class_filter=SOCIAL_CLASSES,
        suppress_low_value=False,
    )

    # F4: build a {url -> scraped_at} fallback map from the parent ScrapeResults.
    scraped_at_by_host_path: dict[str, str] = {}
    for r in raw_results or []:
        sa = r.get("scraped_at")
        if not sa:
            continue
        # ScrapeResult.url often isn't an article URL; we apply the
        # scrape timestamp to every news item parsed from it. Simpler:
        # the rank_news output doesn't carry parent linkage, so we
        # tag by global "fallback for any social item without date".
        # Use the most-recent scraped_at as the global fallback.
        if "_global_latest_scrape" not in scraped_at_by_host_path or sa > scraped_at_by_host_path["_global_latest_scrape"]:
            scraped_at_by_host_path["_global_latest_scrape"] = sa
    fallback_date_iso = scraped_at_by_host_path.get("_global_latest_scrape")

    # 30-day volume bucketed by day, with F4 fallback.
    today = datetime.now(timezone.utc).date()
    counts: Counter[date_cls] = Counter()
    for it in items:
        date_iso = it.get("published_at") or fallback_date_iso
        if not date_iso:
            continue
        try:
            d = datetime.fromisoformat(date_iso.replace("Z", "+00:00")).date()
            if (today - d).days <= 30:
                counts[d] += 1
        except (ValueError, TypeError):
            pass
    volume_30d = [
        {"date": (today - timedelta(days=i)).isoformat(), "count": counts.get(today - timedelta(days=i), 0)}
        for i in range(29, -1, -1)
    ]

    # F3: tone via lexicon classifier on the social headlines.
    tone = {"bullish": 0, "bearish": 0, "neutral": 0}
    for it in items:
        cls = _classify_social_tone(it.get("headline", ""))
        if cls == "positive":
            tone["bullish"] += 1
        elif cls == "negative":
            tone["bearish"] += 1
        else:
            tone["neutral"] += 1

    viral = sorted(items, key=lambda x: x["importance_score"], reverse=True)[:8]
    viral_payload = [
        {
            "source": v["source"],
            "url": v["url"],
            "title": v["headline"],
            "score": v["importance_score"],
            "age_label": v["age_label"],
        }
        for v in viral
    ]

    return {
        "volume_30d": volume_30d,
        "tone": tone,
        "viral_threads": viral_payload,
        "total_social_items": len(items),
    }
