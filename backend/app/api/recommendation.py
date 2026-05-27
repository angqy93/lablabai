"""GET /api/recommendation/{company} — actionable per-company verdict."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_session
from app.db.models import Recommendation, Scan
from app.db.repositories import find_company_by_name_or_alias

router = APIRouter(prefix="/api", tags=["recommendation"])


@router.get("/recommendation/{company}")
async def get_recommendation(
    company: str,
    scan_id: int | None = Query(default=None),
    primary: str | None = Query(
        default=None,
        description="Primary company name for resolving the right scan. "
        "Defaults to looking for the latest scan that mentions this company.",
    ),
    session: AsyncSession = Depends(get_session),
):
    co = await find_company_by_name_or_alias(session, company)
    if co is None:
        raise HTTPException(404, detail=f"Company not found: {company}")

    if scan_id is None and primary is not None:
        primary_co = await find_company_by_name_or_alias(session, primary)
        if primary_co is None:
            raise HTTPException(404, detail=f"Primary not found: {primary}")
        scan_stmt = (
            select(Scan)
            .where(
                Scan.primary_id == primary_co.id, Scan.status == "completed"
            )
            .order_by(desc(Scan.completed_at))
            .limit(1)
        )
        scan = (await session.execute(scan_stmt)).scalar_one_or_none()
        if scan is None:
            raise HTTPException(404, detail="No completed scan for primary")
        scan_id = scan.id

    rec_stmt = select(Recommendation).where(
        Recommendation.company_id == co.id
    )
    if scan_id is not None:
        rec_stmt = rec_stmt.where(Recommendation.scan_id == scan_id)
    rec_stmt = rec_stmt.order_by(desc(Recommendation.created_at)).limit(1)
    rec = (await session.execute(rec_stmt)).scalar_one_or_none()

    if rec is None:
        return {
            "company": {
                "name": co.name,
                "ticker": co.ticker,
                "sector": co.sector,
            },
            "has_recommendation": False,
        }

    return {
        "company": {
            "name": co.name,
            "ticker": co.ticker,
            "sector": co.sector,
        },
        "scan_id": rec.scan_id,
        "verdict": rec.verdict,
        "conviction": rec.conviction,
        "time_horizon": rec.time_horizon,
        "target_price": rec.target_price,
        "stop_price": rec.stop_price,
        "thesis": rec.thesis,
        "key_drivers": rec.key_drivers or [],
        "key_risks": rec.key_risks or [],
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
        "has_recommendation": True,
    }


async def fetch_verdicts_for_scan(
    session: AsyncSession, scan_id: int, company_ids: list[int]
) -> dict[int, dict]:
    """Return {company_id: {verdict, conviction}} for the given scan."""
    if not company_ids:
        return {}
    stmt = select(Recommendation).where(
        Recommendation.scan_id == scan_id,
        Recommendation.company_id.in_(company_ids),
    )
    rows = (await session.execute(stmt)).scalars().all()
    return {
        r.company_id: {
            "verdict": r.verdict,
            "conviction": r.conviction,
            "time_horizon": r.time_horizon,
        }
        for r in rows
    }
