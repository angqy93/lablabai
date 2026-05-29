"""R4 / R5 / R6 (v0.10.2): Bright Data Dataset v3 — deep social sentiment.

Pipeline:
  Phase 1 SERP discovers Reddit post / X status URLs via the SOCIAL lens.
  Phase 1b (this module) triggers Dataset v3 collectors with those URLs,
    handling both 200 sync and 202 async responses transparently.
  Phase 3 analyst LLM receives a SOCIAL_SENTIMENT input section built by
    `aggregate_social_data()` instead of raw 160-char SERP snippets.

Failure modes degrade gracefully — if any step fails, the caller falls
back to the existing SERP snippets and the scan completes normally.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

DATASET_API = "https://api.brightdata.com/datasets/v3/scrape"
SNAPSHOT_API = "https://api.brightdata.com/datasets/v3/snapshot"

REQUEST_TIMEOUT = 30.0
POLL_INTERVAL = 5.0          # seconds between snapshot polls
POLL_MAX_ATTEMPTS = 12       # 12 * 5s = 60s total async wait
MAX_URLS_PER_PLATFORM = 10   # cap input per platform per company
TOP_COMMENTS_KEPT = 5        # for Reddit posts

_REDDIT_POST_RE = re.compile(r"reddit\.com/r/[^/]+/comments/[A-Za-z0-9]+", re.IGNORECASE)
_X_STATUS_RE = re.compile(r"(?:twitter|x)\.com/[^/]+/status/\d+", re.IGNORECASE)


def _headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.bright_data_api_key}",
        "Content-Type": "application/json",
    }


# ---------------------------------------------------------------------------
# URL extraction from SERP scrape results
# ---------------------------------------------------------------------------

def _dedup_preserve_order(urls: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for u in urls:
        if u in seen:
            continue
        seen.add(u)
        out.append(u)
    return out


def extract_reddit_urls(scrape_results: list[dict]) -> list[str]:
    """Pull reddit.com/r/<sub>/comments/<id>/... URLs from SERP outputs."""
    out: list[str] = []
    for r in scrape_results:
        # ScrapeResult.article_urls — list[str] of harvested article URLs.
        for url in (r.get("article_urls") or []):
            if _REDDIT_POST_RE.search(url):
                out.append(url)
        # Also catch the result's own URL when SOCIAL queries land directly.
        u = r.get("url")
        if u and _REDDIT_POST_RE.search(u):
            out.append(u)
    return _dedup_preserve_order(out)[:MAX_URLS_PER_PLATFORM]


def extract_x_urls(scrape_results: list[dict]) -> list[str]:
    """Pull x.com or twitter.com /<user>/status/<id> URLs from SERP outputs."""
    out: list[str] = []
    for r in scrape_results:
        for url in (r.get("article_urls") or []):
            if _X_STATUS_RE.search(url):
                out.append(url)
        u = r.get("url")
        if u and _X_STATUS_RE.search(u):
            out.append(u)
    return _dedup_preserve_order(out)[:MAX_URLS_PER_PLATFORM]


# ---------------------------------------------------------------------------
# Trigger + poll
# ---------------------------------------------------------------------------

async def _poll_snapshot(client: httpx.AsyncClient, snapshot_id: str) -> list[dict]:
    """Poll a snapshot ID until ready or POLL_MAX_ATTEMPTS exceeded."""
    for attempt in range(POLL_MAX_ATTEMPTS):
        await asyncio.sleep(POLL_INTERVAL)
        try:
            resp = await client.get(
                f"{SNAPSHOT_API}/{snapshot_id}", headers=_headers()
            )
        except Exception as exc:
            logger.warning("snapshot poll error (attempt %d): %s", attempt + 1, exc)
            continue
        if resp.status_code == 200:
            try:
                data = resp.json()
            except Exception:
                logger.warning("snapshot %s returned non-JSON body", snapshot_id)
                return []
            if isinstance(data, list):
                return data
            # Some endpoints wrap under a "data" key when paged.
            if isinstance(data, dict) and isinstance(data.get("data"), list):
                return data["data"]
            return []
        # 202 still pending, or 5xx transient — keep polling.
        if resp.status_code not in (202, 500, 502, 503, 504):
            logger.warning(
                "snapshot %s unexpected status %d — aborting poll",
                snapshot_id, resp.status_code,
            )
            return []
    logger.warning("snapshot %s polling timed out (%ds)",
                   snapshot_id, POLL_MAX_ATTEMPTS * POLL_INTERVAL)
    return []


async def trigger_and_collect(
    dataset_id: str,
    urls: list[str],
) -> list[dict]:
    """POST URLs to a Dataset v3 collector. Handles 200 sync and 202 async.

    Returns [] on any failure so callers can fall back to SERP snippets.
    """
    if not dataset_id or not urls:
        return []
    if not settings.bright_data_api_key:
        logger.warning("BRIGHT_DATA_API_KEY missing — skipping social dataset")
        return []

    payload = {"input": [{"url": u} for u in urls]}
    qs = "notify=false&include_errors=true"
    url = f"{DATASET_API}?dataset_id={dataset_id}&{qs}"

    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
            try:
                resp = await client.post(url, json=payload, headers=_headers())
            except Exception as exc:
                logger.warning("dataset POST error: %s", exc)
                return []

            if resp.status_code == 200:
                try:
                    data = resp.json()
                except Exception:
                    return []
                if isinstance(data, list):
                    return data
                if isinstance(data, dict) and isinstance(data.get("data"), list):
                    return data["data"]
                return []

            if resp.status_code == 202:
                try:
                    body = resp.json()
                except Exception:
                    return []
                snap_id = body.get("snapshot_id") if isinstance(body, dict) else None
                if not snap_id:
                    return []
                return await _poll_snapshot(client, snap_id)

            if resp.status_code in (401, 403):
                logger.error(
                    "dataset auth error %d — check BRIGHT_DATA_API_KEY",
                    resp.status_code,
                )
                return []
            if resp.status_code == 429:
                logger.warning("dataset rate-limited (429) — backing off")
                await asyncio.sleep(10)
                # one retry
                try:
                    resp2 = await client.post(url, json=payload, headers=_headers())
                    if resp2.status_code == 200:
                        body2 = resp2.json()
                        if isinstance(body2, list):
                            return body2
                except Exception:
                    pass
                return []

            logger.warning(
                "dataset trigger %d body=%s", resp.status_code, resp.text[:200]
            )
            return []
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("dataset collect unexpected error: %s", exc)
        return []


# ---------------------------------------------------------------------------
# Post-processing & analyst-prompt aggregation
# ---------------------------------------------------------------------------

def _trim_reddit_comments(post: dict) -> dict:
    """Keep only the top 5 comments by upvotes for analyst-prompt brevity."""
    comments = post.get("comments")
    if isinstance(comments, list):
        cleaned = [c for c in comments if isinstance(c, dict) and c.get("comment")]
        cleaned.sort(key=lambda c: c.get("num_upvotes", 0) or 0, reverse=True)
        post["comments"] = cleaned[:TOP_COMMENTS_KEPT]
    return post


async def collect_reddit_posts(urls: list[str]) -> list[dict]:
    if not urls or not settings.bright_data_reddit_dataset_id:
        return []
    raw = await trigger_and_collect(settings.bright_data_reddit_dataset_id, urls)
    return [_trim_reddit_comments(p) for p in raw if isinstance(p, dict)]


async def collect_x_posts(urls: list[str]) -> list[dict]:
    if not urls or not settings.bright_data_x_dataset_id:
        return []
    raw = await trigger_and_collect(settings.bright_data_x_dataset_id, urls)
    return [p for p in raw if isinstance(p, dict)]


def aggregate_social_data(
    reddit_posts: list[dict],
    x_posts: list[dict],
) -> dict[str, Any]:
    """Build the SOCIAL_SENTIMENT payload that the analyst LLM consumes."""
    reddit_avg = 0.0
    if reddit_posts:
        scores = [p.get("num_upvotes", 0) or 0 for p in reddit_posts]
        reddit_avg = round(sum(scores) / len(scores), 1)
    x_avg = 0.0
    if x_posts:
        likes = [p.get("likes", 0) or 0 for p in x_posts]
        x_avg = round(sum(likes) / len(likes), 1)
    return {
        "reddit": {
            "posts": reddit_posts,
            "volume": len(reddit_posts),
            "avg_score": reddit_avg,
        },
        "x": {
            "posts": x_posts,
            "volume": len(x_posts),
            "avg_likes": x_avg,
        },
    }


def format_social_for_prompt(social: dict[str, Any]) -> str:
    """Render aggregated social data as a compact text block for the LLM."""
    if not social:
        return ""
    reddit = social.get("reddit", {})
    xx = social.get("x", {})
    if not reddit.get("volume") and not xx.get("volume"):
        return ""
    lines: list[str] = ["SOCIAL_SENTIMENT:"]
    if reddit.get("volume"):
        lines.append(
            f"  reddit volume={reddit['volume']} avg_upvotes={reddit.get('avg_score', 0)}"
        )
        for i, p in enumerate(reddit.get("posts", [])[:5], 1):
            title = (p.get("title") or "")[:160]
            body = (p.get("description") or "")[:400]
            sub = p.get("community_name") or "?"
            ups = p.get("num_upvotes", 0)
            lines.append(f"  R{i}. r/{sub} ({ups}↑) — {title}")
            if body:
                lines.append(f"      {body}")
            for j, c in enumerate(p.get("comments") or [], 1):
                ctxt = (c.get("comment") or "")[:200]
                cup = c.get("num_upvotes", 0)
                lines.append(f"      ↳ comment{j} ({cup}↑): {ctxt}")
    if xx.get("volume"):
        lines.append(
            f"  x volume={xx['volume']} avg_likes={xx.get('avg_likes', 0)}"
        )
        for i, p in enumerate(xx.get("posts", [])[:5], 1):
            body = (p.get("description") or "")[:280]
            user = p.get("user_posted") or "?"
            likes = p.get("likes", 0)
            replies = p.get("replies", 0)
            reposts = p.get("reposts", 0)
            verified = "✓" if p.get("is_verified") else ""
            lines.append(
                f"  X{i}. @{user}{verified} (♥{likes} 💬{replies} ↻{reposts}) — {body}"
            )
    return "\n".join(lines)
