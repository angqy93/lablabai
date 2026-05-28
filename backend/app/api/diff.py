"""GET /api/diff/{company}?since=... — what changed between scans."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_session
from app.db.models import CompanyScan, Recommendation, Scan
from app.db.repositories import find_company_by_name_or_alias

router = APIRouter(prefix="/api", tags=["diff"])


def _parse_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def _signals_by_id(extracted: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for s in extracted or []:
        sid = s.get("signal_id")
        if sid:
            out[sid] = s
    return out


def _classify_signal_change(prev: dict | None, curr: dict | None) -> dict[str, Any] | None:
    """Compare a single signal across two scans."""
    if prev is None and curr is None:
        return None
    if prev is None and curr is not None:
        return {
            "signal_id": curr.get("signal_id"),
            "headline": curr.get("headline"),
            "change_type": "new",
            "prev_direction": None,
            "new_direction": curr.get("direction"),
            "prev_confidence": None,
            "new_confidence": curr.get("confidence"),
            "delta_confidence": curr.get("confidence"),
        }
    if prev is not None and curr is None:
        return {
            "signal_id": prev.get("signal_id"),
            "headline": prev.get("headline"),
            "change_type": "disappeared",
            "prev_direction": prev.get("direction"),
            "new_direction": None,
            "prev_confidence": prev.get("confidence"),
            "new_confidence": None,
            "delta_confidence": -(prev.get("confidence") or 0),
        }
    pd = prev.get("direction")
    nd = curr.get("direction")
    pc = prev.get("confidence") or 0
    nc = curr.get("confidence") or 0
    delta = round(nc - pc, 3)
    if pd != nd:
        change_type = "direction_change"
    elif abs(delta) >= 0.1:
        change_type = "confidence_shift"
    else:
        change_type = "unchanged"
    return {
        "signal_id": curr.get("signal_id"),
        "headline": curr.get("headline"),
        "change_type": change_type,
        "prev_direction": pd,
        "new_direction": nd,
        "prev_confidence": pc,
        "new_confidence": nc,
        "delta_confidence": delta,
    }


@router.get("/diff/{company}")
async def get_diff(
    company: str,
    since: str | None = Query(default=None, description="ISO timestamp; defaults to penultimate scan"),
    scan_id: int | None = Query(default=None),
    to_scan_id: int | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
):
    primary = await find_company_by_name_or_alias(session, company)
    if primary is None:
        raise HTTPException(404, detail=f"Company not found: {company}")

    # Resolve TO scan (latest completed unless to_scan_id given).
    if to_scan_id is not None:
        to_scan = (
            await session.execute(select(Scan).where(Scan.id == to_scan_id))
        ).scalar_one_or_none()
    else:
        to_scan = (
            await session.execute(
                select(Scan)
                .where(Scan.primary_id == primary.id, Scan.status == "completed")
                .order_by(desc(Scan.completed_at))
                .limit(1)
            )
        ).scalar_one_or_none()
    if to_scan is None:
        raise HTTPException(404, detail="No completed scan for primary")

    # Resolve FROM scan: explicit scan_id, since-timestamp, or the
    # second-most-recent scan.
    if scan_id is not None:
        from_scan = (
            await session.execute(select(Scan).where(Scan.id == scan_id))
        ).scalar_one_or_none()
    elif since:
        since_dt = _parse_iso(since)
        if since_dt is None:
            raise HTTPException(400, detail="Bad ISO timestamp in ?since=")
        from_scan = (
            await session.execute(
                select(Scan)
                .where(
                    Scan.primary_id == primary.id,
                    Scan.status == "completed",
                    Scan.completed_at <= since_dt,
                )
                .order_by(desc(Scan.completed_at))
                .limit(1)
            )
        ).scalar_one_or_none()
    else:
        from_scan = (
            await session.execute(
                select(Scan)
                .where(
                    Scan.primary_id == primary.id,
                    Scan.status == "completed",
                    Scan.id != to_scan.id,
                )
                .order_by(desc(Scan.completed_at))
                .limit(1)
            )
        ).scalar_one_or_none()

    if from_scan is None:
        return {
            "company_name": primary.name,
            "ticker": primary.ticker,
            "to_scan": to_scan.id,
            "from_scan": None,
            "signal_changes": [],
            "verdict_change": None,
            "has_diff": False,
            "reason": "Only one scan exists for this primary.",
        }

    # Build per-company signal diffs. Iterate over every company touched by
    # either scan via their company_scans rows.
    from_cs_rows = (
        await session.execute(
            select(CompanyScan).where(CompanyScan.scan_id == from_scan.id)
        )
    ).scalars().all()
    to_cs_rows = (
        await session.execute(
            select(CompanyScan).where(CompanyScan.scan_id == to_scan.id)
        )
    ).scalars().all()

    from_by_co = {r.company_id: r for r in from_cs_rows}
    to_by_co = {r.company_id: r for r in to_cs_rows}
    all_co_ids = set(from_by_co) | set(to_by_co)

    signal_changes: list[dict[str, Any]] = []
    for cid in all_co_ids:
        prev_sigs = _signals_by_id(
            (from_by_co.get(cid).extracted_signals if from_by_co.get(cid) else []) or []
        )
        curr_sigs = _signals_by_id(
            (to_by_co.get(cid).extracted_signals if to_by_co.get(cid) else []) or []
        )
        for sid in set(prev_sigs) | set(curr_sigs):
            change = _classify_signal_change(prev_sigs.get(sid), curr_sigs.get(sid))
            if change is None or change["change_type"] == "unchanged":
                continue
            change["company_id"] = cid
            signal_changes.append(change)

    # Verdict change for the primary.
    def _rec_for(sid: int):
        return (
            select(Recommendation)
            .where(Recommendation.scan_id == sid, Recommendation.company_id == primary.id)
            .limit(1)
        )

    prev_rec = (await session.execute(_rec_for(from_scan.id))).scalar_one_or_none()
    curr_rec = (await session.execute(_rec_for(to_scan.id))).scalar_one_or_none()
    verdict_change = None
    if prev_rec and curr_rec and prev_rec.verdict != curr_rec.verdict:
        verdict_change = {
            "prev": prev_rec.verdict,
            "new": curr_rec.verdict,
            "prev_conviction": prev_rec.conviction,
            "new_conviction": curr_rec.conviction,
        }

    # Sort: direction_change first, then confidence_shift, then new/disappeared.
    weight = {"direction_change": 0, "confidence_shift": 1, "new": 2, "disappeared": 3}
    signal_changes.sort(key=lambda c: (weight.get(c["change_type"], 9), -(c.get("delta_confidence") or 0)))

    return {
        "company_name": primary.name,
        "ticker": primary.ticker,
        "to_scan": to_scan.id,
        "to_scan_at": to_scan.completed_at.isoformat() if to_scan.completed_at else None,
        "from_scan": from_scan.id,
        "from_scan_at": from_scan.completed_at.isoformat() if from_scan.completed_at else None,
        "signal_changes": signal_changes[:60],
        "verdict_change": verdict_change,
        "has_diff": True,
    }
