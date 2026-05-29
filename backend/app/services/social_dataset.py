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
import json
import logging
import re
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

DATASET_API = "https://api.brightdata.com/datasets/v3/scrape"
SNAPSHOT_API = "https://api.brightdata.com/datasets/v3/snapshot"
PROGRESS_API = "https://api.brightdata.com/datasets/v3/progress"

# Observed: even the initial POST to the dataset endpoint can take 60s+
# (Postman repro: 1m 0.48s) and then return 202. Polling has to cover the
# subsequent fetch + delivery window without falling back too eagerly. Total
# budget here = POLL_INTERVAL * POLL_MAX_ATTEMPTS = 8s * 30 = 240s (4 min).
# Tune via env if needed without redeploying.
REQUEST_TIMEOUT = 90.0
POLL_INTERVAL = 8.0          # seconds between snapshot polls
POLL_MAX_ATTEMPTS = 30       # 30 * 8s = 240s (4min) total async wait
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

def _parse_response_body(resp: httpx.Response) -> list[dict]:
    """Parse a Bright Data Dataset v3 response body into a row list.

    Bright Data may return:
      * `application/json` with a JSON array (Reddit Posts dataset)
      * `application/json` with a single object (X Posts when 1 URL)
      * `application/jsonl` / NDJSON (X Posts when 2+ URLs — one
        record per line, no top-level array)
      * `application/json` with `{"snapshot_id": ..., "message": ...}`
        (collection still in progress — handled by caller, returns [])

    The httpx `.json()` shortcut fails on JSONL (only sees the first
    object), so we sniff by content-type AND by raw body shape.
    """
    text = resp.text
    if not text or not text.strip():
        return []
    ctype = (resp.headers.get("content-type") or "").lower()

    # JSONL — one JSON object per non-empty line.
    if "jsonl" in ctype or "ndjson" in ctype:
        return _parse_jsonl(text)

    # Try regular JSON first.
    try:
        data = json.loads(text)
        return _unwrap_dataset_payload(data)
    except json.JSONDecodeError:
        # Server lied about content-type, fall back to JSONL parsing.
        rows = _parse_jsonl(text)
        if rows:
            return rows
        return []


def _parse_jsonl(text: str) -> list[dict]:
    out: list[dict] = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            out.append(obj)
        elif isinstance(obj, list):
            out.extend(x for x in obj if isinstance(x, dict))
    return out


def _unwrap_dataset_payload(data) -> list[dict]:
    """Normalise the various shapes a *parsed JSON* body can take.

    Note: JSONL bodies are handled upstream in _parse_response_body.
    """
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        # Pagination wrappers first.
        for key in ("data", "results"):
            inner = data.get(key)
            if isinstance(inner, list):
                return [x for x in inner if isinstance(x, dict)]
        # Status-only or pending markers — caller should keep polling.
        if "snapshot_id" in data and not data.get("url") and not data.get("id"):
            return []
        if data.get("status") and not data.get("url") and not data.get("id"):
            return []
        # Bare single record. Heuristic: must look like a row, not a
        # metadata envelope — needs at least one row-shaped field.
        if any(k in data for k in ("url", "id", "description", "title")):
            return [data]
    return []


async def _check_progress(
    client: httpx.AsyncClient, snapshot_id: str
) -> str | None:
    """Return the status string from /progress/{id} ('ready', 'running',
    'failed', 'collecting', ...) or None if unreachable."""
    try:
        resp = await client.get(
            f"{PROGRESS_API}/{snapshot_id}", headers=_headers()
        )
    except Exception:
        return None
    if resp.status_code != 200:
        return None
    try:
        body = resp.json()
    except Exception:
        return None
    if isinstance(body, dict):
        # Bright Data uses "status" — sometimes nested under "snapshot".
        st = body.get("status") or (
            body.get("snapshot", {}).get("status")
            if isinstance(body.get("snapshot"), dict)
            else None
        )
        if isinstance(st, str):
            return st.lower()
    return None


async def _download_snapshot(
    client: httpx.AsyncClient, snapshot_id: str
) -> list[dict] | None:
    """Try to download a ready snapshot. Returns the row list or None when
    the snapshot is not actually downloadable yet (caller should keep polling).
    """
    try:
        resp = await client.get(
            f"{SNAPSHOT_API}/{snapshot_id}?format=json", headers=_headers()
        )
    except Exception as exc:
        logger.warning("snapshot download error %s: %s", snapshot_id, exc)
        return None
    if resp.status_code == 202:
        return None  # still pending
    if resp.status_code != 200:
        logger.warning(
            "snapshot %s download status=%d body=%s",
            snapshot_id, resp.status_code, resp.text[:200],
        )
        return None
    rows = _parse_response_body(resp)
    if rows:
        return rows
    # Check whether the body indicated still-pending so caller keeps polling.
    try:
        body = resp.json()
        if isinstance(body, dict) and body.get("status") in (
            "running", "collecting", "pending"
        ):
            return None
    except Exception:
        pass
    return []


async def _poll_snapshot(client: httpx.AsyncClient, snapshot_id: str) -> list[dict]:
    """Poll /progress until ready, then download. Falls back to direct
    /snapshot polling when /progress is unreachable.
    """
    terminal_failure = {"failed", "canceled", "error"}
    for attempt in range(POLL_MAX_ATTEMPTS):
        await asyncio.sleep(POLL_INTERVAL)
        status = await _check_progress(client, snapshot_id)
        if status:
            if status == "ready":
                rows = await _download_snapshot(client, snapshot_id)
                if rows is not None:
                    logger.info(
                        "snapshot %s ready after %ds — %d rows",
                        snapshot_id,
                        int((attempt + 1) * POLL_INTERVAL),
                        len(rows),
                    )
                    return rows
                # 'ready' but download came back as still-pending; keep polling.
                continue
            if status in terminal_failure:
                logger.warning(
                    "snapshot %s reported status=%s — aborting poll",
                    snapshot_id, status,
                )
                return []
            # 'running' / 'collecting' / etc — just keep waiting.
            continue
        # /progress unreachable — try a direct download in case the snapshot
        # is already deliverable.
        rows = await _download_snapshot(client, snapshot_id)
        if rows:
            logger.info(
                "snapshot %s downloaded (no progress endpoint) — %d rows",
                snapshot_id, len(rows),
            )
            return rows
    logger.warning(
        "snapshot %s polling timed out (%ds)",
        snapshot_id, POLL_MAX_ATTEMPTS * POLL_INTERVAL,
    )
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
                # The body may be JSON, JSONL, or a status envelope —
                # _parse_response_body handles all three.
                # Detect the snapshot-pending envelope first so we don't
                # treat it as data.
                try:
                    envelope = resp.json()
                except Exception:
                    envelope = None
                if (
                    isinstance(envelope, dict)
                    and envelope.get("snapshot_id")
                    and not envelope.get("url")
                    and not envelope.get("id")
                ):
                    snap_id = envelope["snapshot_id"]
                    logger.info(
                        "dataset trigger 200/snapshot — polling %s", snap_id
                    )
                    return await _poll_snapshot(client, snap_id)
                rows = _parse_response_body(resp)
                logger.info("dataset trigger 200/sync — %d rows", len(rows))
                return rows

            if resp.status_code == 202:
                try:
                    body = resp.json()
                except Exception:
                    return []
                snap_id = body.get("snapshot_id") if isinstance(body, dict) else None
                if not snap_id:
                    return []
                logger.info("dataset trigger 202/async — polling %s", snap_id)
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
                        return _parse_response_body(resp2)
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
