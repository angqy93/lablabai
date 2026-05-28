"""GET /api/catalysts/{company}?window_days=90 — upcoming catalyst calendar."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import asc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_session
from app.db.models import Catalyst
from app.db.repositories import find_company_by_name_or_alias

router = APIRouter(prefix="/api", tags=["catalysts"])


@router.get("/catalysts/{company}")
async def get_catalysts(
    company: str,
    window_days: int = Query(default=90, ge=1, le=365),
    session: AsyncSession = Depends(get_session),
):
    co = await find_company_by_name_or_alias(session, company)
    if co is None:
        raise HTTPException(404, detail=f"Company not found: {company}")

    now = datetime.now(timezone.utc)
    horizon = now + timedelta(days=window_days)

    stmt = (
        select(Catalyst)
        .where(
            Catalyst.company_id == co.id,
            Catalyst.event_date >= now - timedelta(hours=12),
            Catalyst.event_date <= horizon,
        )
        .order_by(asc(Catalyst.event_date))
    )
    rows = list((await session.execute(stmt)).scalars().all())
    return {
        "company_name": co.name,
        "ticker": co.ticker,
        "window_days": window_days,
        "catalysts": [
            {
                "id": r.id,
                "event_date": r.event_date.isoformat(),
                "days_out": int((r.event_date - now).total_seconds() // 86400),
                "kind": r.kind,
                "summary": r.summary,
                "source_url": r.source_url,
                "confidence": r.confidence,
            }
            for r in rows
        ],
        "count": len(rows),
    }
