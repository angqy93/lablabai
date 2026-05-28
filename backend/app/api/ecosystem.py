"""GET /api/ecosystem/{company} — return primary + competitor/customer/supplier/adjacent."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.readacross import fetch_readacross_directions
from app.api.recommendation import fetch_verdicts_for_scan
from app.db.engine import get_session
from app.db.models import Scan
from app.db.repositories import (
    find_company_by_name_or_alias,
    get_ecosystem,
    get_latest_company_scans_summary,
)

router = APIRouter(prefix="/api", tags=["ecosystem"])


def _company_dict(c) -> dict:
    return {
        "name": c.name,
        "ticker": c.ticker,
        "sector": c.sector,
        "search_name": c.search_name,
    }


@router.get("/ecosystem/{company}")
async def get_ecosystem_for(
    company: str, session: AsyncSession = Depends(get_session)
):
    primary = await find_company_by_name_or_alias(session, company)
    if primary is None:
        raise HTTPException(status_code=404, detail=f"Company not found: {company}")

    groups = await get_ecosystem(session, primary.id)
    all_peer_ids = [c.id for arr in groups.values() for c in arr]
    all_ids = all_peer_ids + [primary.id]

    # F1: lean projection — selects only id/scan_id/cached_at/signal_count
    # instead of the full ORM row (which would pull ~1MB JSONB per row).
    scans_by_id = await get_latest_company_scans_summary(session, all_ids)
    direction_by_id = await fetch_readacross_directions(
        session, primary.id, all_peer_ids
    )

    latest_scan = (
        await session.execute(
            select(Scan)
            .where(Scan.primary_id == primary.id, Scan.status == "completed")
            .order_by(desc(Scan.completed_at))
            .limit(1)
        )
    ).scalar_one_or_none()
    verdicts_by_id: dict[int, dict] = {}
    if latest_scan is not None:
        verdicts_by_id = await fetch_verdicts_for_scan(
            session, latest_scan.id, all_ids
        )

    primary_out = {
        **_company_dict(primary),
        "has_data": primary.id in scans_by_id,
        "verdict": verdicts_by_id.get(primary.id, {}).get("verdict"),
        "verdict_conviction": verdicts_by_id.get(primary.id, {}).get("conviction"),
    }

    def _project(items):
        out = []
        for c in items:
            v = verdicts_by_id.get(c.id, {})
            out.append({
                **_company_dict(c),
                "has_data": c.id in scans_by_id,
                "readacross_direction": direction_by_id.get(c.id),
                "verdict": v.get("verdict"),
                "verdict_conviction": v.get("conviction"),
            })
        return out

    return {
        "primary": primary_out,
        "competitors": _project(groups.get("competitor", [])),
        "customers":   _project(groups.get("customer", [])),
        "suppliers":   _project(groups.get("supplier", [])),
        "adjacent":    _project(groups.get("adjacent", [])),
    }
