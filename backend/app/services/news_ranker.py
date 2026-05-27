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
    m = _AGE_RE.search(s)
    if not m:
        return None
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


def _recency_weight(published_at: datetime | None) -> float:
    if not published_at:
        return 0.5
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
) -> list[dict[str, Any]]:
    """Walk raw_results, extract individual articles, rank them."""
    signal_keywords = [
        {
            "id": s.get("signal_id"),
            "direction": s.get("direction") or "neutral",
            "kw": _keywords(s.get("headline", "")),
        }
        for s in extracted_signals
        if s.get("headline")
    ]

    all_items: list[dict[str, Any]] = []
    for r in raw_results:
        items = _extract_from_raw_content(
            r.get("raw_content"),
            parent_lens=r.get("lens_id", "unknown"),
            parent_source_credibility=float(r.get("source_credibility") or 0.5),
        )
        all_items.extend(items)

    # Score + dedupe
    seen: set[str] = set()
    scored: list[dict[str, Any]] = []
    for it in all_items:
        url = it["url"]
        host_path = _host(url) + urlparse(url).path
        if host_path in seen:
            continue
        seen.add(host_path)

        cred = it["source_credibility"]
        recency = _recency_weight(it["published_at"])
        bonus, matched_sig, matched_dir = _signal_link(it["title"], signal_keywords)
        score = cred * recency * bonus

        direction = matched_dir if matched_sig else "neutral"
        if direction_filter and direction != direction_filter:
            continue
        if lens_filter and it["lens_id"] != lens_filter:
            continue

        scored.append(
            {
                "id": _id(url, it["title"]),
                "source": _fix_mojibake(_source_label(it["source_raw"], url)),
                "source_credibility": round(cred, 3),
                "url": url,
                "headline": _fix_mojibake(it["title"]),
                "snippet": _fix_mojibake(it["description"][:500]),
                "published_at": it["published_at"].isoformat() if it["published_at"] else None,
                "age_label": _age_label(it["published_at"], it.get("date_raw")),
                "direction": direction,
                "lens_id": it["lens_id"],
                "importance_score": round(score, 4),
            }
        )

    scored.sort(key=lambda x: x["importance_score"], reverse=True)
    return scored[:limit]
