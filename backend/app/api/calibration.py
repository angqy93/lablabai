"""GET /api/calibration/{signal_id} — past similar signals + market response."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_session
from app.db.models import Company, SignalHistory

router = APIRouter(prefix="/api", tags=["calibration"])


_STOP = {
    "the", "a", "an", "is", "are", "and", "or", "of", "for", "to", "in", "on",
    "at", "as", "by", "from", "with", "into", "out", "this", "that", "its",
    "be", "been", "has", "have", "had", "new", "more", "most", "some",
}


def _keywords(text: str) -> set[str]:
    return {w.lower() for w in re.findall(r"[a-zA-Z]{4,}", text or "")} - _STOP


def _safe_avg(values: list[float]) -> float | None:
    nonnull = [v for v in values if v is not None]
    if not nonnull:
        return None
    return round(sum(nonnull) / len(nonnull), 3)


@router.get("/calibration/{signal_id}")
async def get_calibration(
    signal_id: str, session: AsyncSession = Depends(get_session)
):
    target = (
        await session.execute(
            select(SignalHistory)
            .where(SignalHistory.signal_id == signal_id)
            .order_by(desc(SignalHistory.first_seen_at))
            .limit(1)
        )
    ).scalar_one_or_none()
    if target is None:
        return {
            "signal": {"signal_id": signal_id, "signal_type": None, "direction": None, "headline": None},
            "similar_count": 0,
            "tight_count": 0,
            "matured_count_30d": 0,
            "matured_count_90d": 0,
            "avg_return_30d": None,
            "avg_return_90d": None,
            "hit_rate_30d": None,
            "examples": [],
            "has_calibration": False,
            "is_matured": False,
        }

    # Match by (signal_type, direction) — this is the coarse-grained universe.
    stmt = (
        select(SignalHistory, Company)
        .join(Company, Company.id == SignalHistory.company_id)
        .where(
            SignalHistory.signal_type == target.signal_type,
            SignalHistory.direction == target.direction,
            SignalHistory.signal_id != signal_id,
        )
        .order_by(desc(SignalHistory.first_seen_at))
        .limit(200)
    )
    rows = (await session.execute(stmt)).all()

    target_kw = set(target.headline_keywords or [])
    # `similar` = anything sharing type+direction (the type-universe).
    # `tight` = the subset with at least one keyword overlap.
    similar: list[tuple[SignalHistory, Company]] = list(rows)
    tight: list[tuple[SignalHistory, Company]] = []
    for sh, co in rows:
        overlap = len(target_kw & set(sh.headline_keywords or []))
        if overlap >= 1:
            tight.append((sh, co))

    returns_30d = [s.return_30d for s, _ in similar if s.return_30d is not None]
    returns_90d = [s.return_90d for s, _ in similar if s.return_90d is not None]

    hit_rate_30d: float | None = None
    if returns_30d:
        right_sign = 0
        for r in returns_30d:
            if target.direction == "positive" and r > 0:
                right_sign += 1
            elif target.direction == "negative" and r < 0:
                right_sign += 1
        hit_rate_30d = round(right_sign / len(returns_30d), 3)

    example_pool = tight if tight else similar
    examples = [
        {
            "signal_id": s.signal_id,
            "company": co.name,
            "ticker": co.ticker,
            "first_seen_at": s.first_seen_at.isoformat() if s.first_seen_at else None,
            "return_30d": s.return_30d,
            "return_90d": s.return_90d,
            "headline": s.headline,
        }
        for s, co in example_pool[:8]
    ]

    return {
        "signal": {
            "signal_id": target.signal_id,
            "signal_type": target.signal_type,
            "direction": target.direction,
            "headline": target.headline,
        },
        "similar_count": len(similar),
        "tight_count": len(tight),
        "matured_count_30d": len(returns_30d),
        "matured_count_90d": len(returns_90d),
        "avg_return_30d": _safe_avg(returns_30d),
        "avg_return_90d": _safe_avg(returns_90d),
        "hit_rate_30d": hit_rate_30d,
        "examples": examples,
        "has_calibration": len(similar) > 0,
        "is_matured": len(returns_30d) > 0,
    }
