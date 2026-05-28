"""GET /api/derived/{primary}?scan_id=... — second-order plays."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_session
from app.db.models import DerivedExposure, Scan
from app.db.repositories import find_company_by_name_or_alias

router = APIRouter(prefix="/api", tags=["derived"])


@router.get("/derived/{primary}")
async def get_derived(
    primary: str,
    scan_id: int | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
):
    primary_co = await find_company_by_name_or_alias(session, primary)
    if primary_co is None:
        raise HTTPException(404, detail=f"Primary not found: {primary}")

    if scan_id is None:
        scan = (
            await session.execute(
                select(Scan)
                .where(Scan.primary_id == primary_co.id, Scan.status == "completed")
                .order_by(desc(Scan.completed_at))
                .limit(1)
            )
        ).scalar_one_or_none()
        if scan is None:
            return {
                "primary": {"name": primary_co.name, "ticker": primary_co.ticker},
                "scan_id": None,
                "derived": [],
                "has_data": False,
            }
        scan_id = scan.id

    rows = (
        await session.execute(
            select(DerivedExposure)
            .where(DerivedExposure.scan_id == scan_id)
            .order_by(desc(DerivedExposure.severity))
        )
    ).scalars().all()

    return {
        "primary": {"name": primary_co.name, "ticker": primary_co.ticker},
        "scan_id": scan_id,
        "derived": [
            {
                "id": r.id,
                "target_ticker": r.target_ticker,
                "target_name": r.target_name,
                "exposure_type": r.exposure_type,
                "hops": r.hops,
                "severity": r.severity,
                "confidence": r.confidence,
                "reasoning": r.reasoning,
                "source_signal_id": r.source_signal_id,
                "target_company_id": r.target_company_id,
            }
            for r in rows
        ],
        "has_data": len(rows) > 0,
    }
