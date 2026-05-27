"""DB-backed cache for company scan snapshots.

Replaces the prior file-based cache under data/cache/*.json.
Functions remain async; callers must await.

Freshness:
    is_fresh(company_name, tier="early"|"confirm"|"structural"|"baseline")
    Uses per-tier TTL in hours.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from app.db.engine import session_scope
from app.db.repositories import (
    find_company_by_name_or_alias,
    get_latest_company_scan,
    list_companies_with_latest_scan,
    previous_extracted_signals,
    save_company_scan,
    update_extracted_signals,
    upsert_company,
)

logger = logging.getLogger(__name__)

FRESHNESS_HOURS = {
    "early": 6,
    "confirm": 12,
    "structural": 120,
    "baseline": 168,
}
DEFAULT_FRESH_HOURS = 12


async def get_cached(company_name: str) -> dict[str, Any] | None:
    """Return latest snapshot for the company, mirroring the old JSON shape."""
    async with session_scope() as session:
        company = await find_company_by_name_or_alias(session, company_name)
        if not company:
            return None
        latest = await get_latest_company_scan(session, company.id)
        if not latest:
            return None
        prev = await previous_extracted_signals(
            session, company.id, exclude_scan_id=latest.id
        )
        return {
            "company_name": company.name,
            "company_ticker": company.ticker,
            "results": latest.raw_results,
            "extracted_signals": latest.extracted_signals,
            "previous_signals": prev,
            "query_count": latest.query_count,
            "result_count": latest.result_count,
            "cached_at": latest.cached_at.isoformat(),
        }


async def is_fresh(company_name: str, tier: str = "confirm") -> bool:
    async with session_scope() as session:
        company = await find_company_by_name_or_alias(session, company_name)
        if not company:
            return False
        latest = await get_latest_company_scan(session, company.id)
        if not latest:
            return False
        max_age = timedelta(hours=FRESHNESS_HOURS.get(tier, DEFAULT_FRESH_HOURS))
        return datetime.now(timezone.utc) - latest.cached_at < max_age


async def save_cached(
    company_name: str,
    result: dict[str, Any],
    *,
    scan_id: int | None = None,
    company_ticker: str | None = None,
) -> int:
    """Persist a new CompanyScan row for the given company. Returns its id.

    Previous signals are NOT copied — they're available via the DB join in
    previous_extracted_signals().
    """
    raw_results = result.get("results", [])
    query_count = result.get("query_count", 0) or 0
    result_count = result.get("result_count", len(raw_results)) or 0
    async with session_scope() as session:
        company = await upsert_company(
            session, name=company_name, ticker=company_ticker
        )
        row = await save_company_scan(
            session,
            company_id=company.id,
            scan_id=scan_id,
            raw_results=raw_results,
            query_count=query_count,
            result_count=result_count,
        )
        return row.id


async def save_extracted_signals(
    company_name: str, signals: dict[str, Any]
) -> None:
    """Save extracted signals onto the latest CompanyScan for this company."""
    flat: list[dict[str, Any]] = []
    for lens in signals.get("lenses", []):
        lid = lens.get("lens_id", "")
        for s in lens.get("signals", []):
            flat.append({**s, "lens_id": lid})

    async with session_scope() as session:
        company = await find_company_by_name_or_alias(session, company_name)
        if not company:
            return
        latest = await get_latest_company_scan(session, company.id)
        if not latest:
            return
        await update_extracted_signals(session, latest.id, flat)


async def list_cached() -> list[dict[str, Any]]:
    async with session_scope() as session:
        rows = await list_companies_with_latest_scan(session)
    return [
        {
            "company_name": r["name"],
            "ticker": r["ticker"],
            "cached_at": r["last_scan_at"],
            "is_fresh": False,
            "file": None,
        }
        for r in rows
        if r["has_data"]
    ]
