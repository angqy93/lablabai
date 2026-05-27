"""Simple file-based result cache for scan data.

Stores per-company results as JSON files under data/cache/.
Supports freshness checks so daily scans skip companies with recent data.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

CACHE_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# How long data is considered "fresh" before re-scraping.
# Rule: freshness ≈ scrape_window - overlap, so daily scans don't
# return the same structural stories for a week straight.
FRESHNESS_HOURS = {
    "early": 6,         # Social/Sentiment/Insider — 24h scrape window, 6h cache
    "confirm": 12,      # Technical/Pricing/Competitive/Workforce — 24h window, 12h cache
    "structural": 120,  # Financial/Macro — 1w scrape window → 5-day cache (120h)
    "baseline": 168,    # Glassdoor/Blind etc. — slow-moving, 7-day cache (168h)
}

DEFAULT_FRESH_HOURS = 12


def _company_key(company_name: str) -> str:
    """Normalize company name to a safe filename."""
    return company_name.lower().replace(" ", "_").replace("/", "_")


def _cache_path(company_name: str) -> Path:
    return CACHE_DIR / f"{_company_key(company_name)}.json"


def get_cached(company_name: str) -> dict | None:
    """Load cached company result if it exists."""
    path = _cache_path(company_name)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        logger.warning("Corrupt cache for %s, ignoring", company_name)
        return None


def is_fresh(company_name: str, tier: str = "confirm") -> bool:
    """Check if cached data is still fresh for the given tier."""
    cached = get_cached(company_name)
    if not cached:
        return False
    cached_at = cached.get("cached_at")
    if not cached_at:
        return False
    try:
        ts = datetime.fromisoformat(cached_at)
        max_age = timedelta(hours=FRESHNESS_HOURS.get(tier, DEFAULT_FRESH_HOURS))
        return datetime.now(timezone.utc) - ts < max_age
    except (ValueError, TypeError):
        return False


def save_cached(company_name: str, result: dict) -> None:
    """Save a company result to cache with timestamp.

    Preserves previous signals for change detection.
    """
    # Load existing cache to preserve previous signals
    existing = get_cached(company_name)
    if existing:
        # If existing cache has extracted signals, save them as previous
        if "extracted_signals" in existing:
            result["previous_signals"] = existing["extracted_signals"]
        # Chain: if we already had previous_signals, keep them if no new extraction yet
        elif "previous_signals" in existing and "extracted_signals" not in result:
            result["previous_signals"] = existing["previous_signals"]

    result["cached_at"] = datetime.now(timezone.utc).isoformat()
    path = _cache_path(company_name)
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    logger.info("Cached result for %s → %s", company_name, path.name)


def save_extracted_signals(company_name: str, signals: dict) -> None:
    """Save extracted signals to the company's cache for change detection.

    Flattens the lenses→signals structure into a list that can be loaded
    as previous_signals on the next scan.
    """
    cached = get_cached(company_name)
    if not cached:
        return

    # Flatten lenses → flat signal list with lens_id context
    flat = []
    for lens in signals.get("lenses", []):
        lid = lens.get("lens_id", "")
        for s in lens.get("signals", []):
            flat.append({**s, "lens_id": lid})

    cached["extracted_signals"] = flat
    cached["cached_at"] = datetime.now(timezone.utc).isoformat()
    path = _cache_path(company_name)
    path.write_text(json.dumps(cached, indent=2), encoding="utf-8")


def list_cached() -> list[dict]:
    """List all cached companies with their freshness status."""
    results = []
    for path in CACHE_DIR.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            cached_at = data.get("cached_at", "")
            results.append({
                "company_name": data.get("company_name", path.stem),
                "cached_at": cached_at,
                "is_fresh": is_fresh(data.get("company_name", ""), "confirm"),
                "file": path.name,
            })
        except (json.JSONDecodeError, OSError):
            continue
    return results


def clear_cache(company_name: str | None = None) -> int:
    """Clear cache for one company or all. Returns number of files removed."""
    count = 0
    if company_name:
        path = _cache_path(company_name)
        if path.exists():
            path.unlink()
            count = 1
    else:
        for path in CACHE_DIR.glob("*.json"):
            path.unlink()
            count += 1
    return count
