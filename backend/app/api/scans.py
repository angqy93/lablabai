"""GET /api/scans?company=X — list scan history for a primary."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_session
from app.db.models import (
    Bottleneck,
    CompanyExposure,
    Recommendation,
    Scan,
)
from app.db.repositories import find_company_by_name_or_alias

router = APIRouter(prefix="/api", tags=["scans"])


@router.get("/scans")
async def list_scans(
    company: str = Query(..., description="Primary company name"),
    limit: int = Query(default=20, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
):
    primary = await find_company_by_name_or_alias(session, company)
    if primary is None:
        raise HTTPException(404, detail=f"Company not found: {company}")

    stmt = (
        select(Scan)
        .where(Scan.primary_id == primary.id)
        .order_by(desc(Scan.started_at))
        .limit(limit)
    )
    scans = list((await session.execute(stmt)).scalars().all())

    # Per-scan aggregates so the list UI can paint a sparkline / counts.
    scan_ids = [s.id for s in scans]
    bn_counts: dict[int, int] = {}
    exp_counts: dict[int, dict[str, int]] = {}
    rec_counts: dict[int, dict[str, int]] = {}

    if scan_ids:
        for sid, count in (
            await session.execute(
                select(Bottleneck.scan_id, func.count(Bottleneck.id))
                .where(Bottleneck.scan_id.in_(scan_ids))
                .group_by(Bottleneck.scan_id)
            )
        ).all():
            bn_counts[sid] = count

        for sid, etype, count in (
            await session.execute(
                select(
                    CompanyExposure.scan_id,
                    CompanyExposure.exposure_type,
                    func.count(CompanyExposure.id),
                )
                .where(CompanyExposure.scan_id.in_(scan_ids))
                .group_by(CompanyExposure.scan_id, CompanyExposure.exposure_type)
            )
        ).all():
            exp_counts.setdefault(sid, {})[etype or "neutral"] = count

        for sid, verdict, count in (
            await session.execute(
                select(
                    Recommendation.scan_id,
                    Recommendation.verdict,
                    func.count(Recommendation.id),
                )
                .where(Recommendation.scan_id.in_(scan_ids))
                .group_by(Recommendation.scan_id, Recommendation.verdict)
            )
        ).all():
            rec_counts.setdefault(sid, {})[verdict] = count

    return {
        "company_name": primary.name,
        "ticker": primary.ticker,
        "scans": [
            {
                "scan_id": s.id,
                "intensity": s.intensity,
                "status": s.status,
                "started_at": s.started_at.isoformat() if s.started_at else None,
                "completed_at": s.completed_at.isoformat() if s.completed_at else None,
                "headline": (s.summary or {}).get("headline", "")[:280] if s.summary else "",
                "overall_direction": (s.summary or {}).get("overall_direction") if s.summary else None,
                "bottleneck_count": bn_counts.get(s.id, 0),
                "exposure_counts": exp_counts.get(s.id, {}),
                "verdict_counts": rec_counts.get(s.id, {}),
            }
            for s in scans
        ],
    }
