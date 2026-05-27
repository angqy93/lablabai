"""GET /api/readacross/{primary}/{peer} — how a peer's situation affects the primary."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_session
from app.db.models import (
    Bottleneck,
    CompanyExposure,
    CompanyScan,
    EcosystemEdge,
    Scan,
)
from app.db.repositories import find_company_by_name_or_alias

router = APIRouter(prefix="/api", tags=["readacross"])


@router.get("/readacross/{primary}/{peer}")
async def get_readacross(
    primary: str, peer: str, session: AsyncSession = Depends(get_session)
):
    primary_co = await find_company_by_name_or_alias(session, primary)
    if primary_co is None:
        raise HTTPException(404, detail=f"Primary not found: {primary}")
    peer_co = await find_company_by_name_or_alias(session, peer)
    if peer_co is None:
        raise HTTPException(404, detail=f"Peer not found: {peer}")

    # Determine the relation_type of the peer w.r.t. the primary.
    rel_stmt = select(EcosystemEdge.relation_type).where(
        EcosystemEdge.primary_id == primary_co.id,
        EcosystemEdge.related_id == peer_co.id,
    )
    relation_type = (await session.execute(rel_stmt)).scalar_one_or_none()

    # Latest completed scan for the primary.
    scan_stmt = (
        select(Scan)
        .where(Scan.primary_id == primary_co.id, Scan.status == "completed")
        .order_by(desc(Scan.completed_at))
        .limit(1)
    )
    scan = (await session.execute(scan_stmt)).scalar_one_or_none()
    if scan is None:
        return _empty_response(primary_co, peer_co, relation_type)

    # Exposure for this peer in that scan.
    exp_stmt = select(CompanyExposure).where(
        CompanyExposure.scan_id == scan.id,
        CompanyExposure.company_id == peer_co.id,
    )
    exposure = (await session.execute(exp_stmt)).scalar_one_or_none()

    # Bottlenecks whose supporting_signals reference any of the peer's signals.
    bn_stmt = select(Bottleneck).where(Bottleneck.scan_id == scan.id)
    bottlenecks = list((await session.execute(bn_stmt)).scalars().all())

    # Peer's latest extracted signals (flat with lens_id baked in).
    peer_scan_stmt = (
        select(CompanyScan)
        .where(CompanyScan.company_id == peer_co.id)
        .order_by(desc(CompanyScan.cached_at))
        .limit(1)
    )
    peer_scan = (await session.execute(peer_scan_stmt)).scalar_one_or_none()
    peer_signals: list[dict[str, Any]] = (
        peer_scan.extracted_signals if peer_scan else []
    )

    # Signal IDs cited by ecosystem-level bottlenecks.
    cited_ids: set[str] = set()
    for bn in bottlenecks:
        for sid in (bn.supporting_signals or []):
            cited_ids.add(sid)

    # Build supporting signals: prefer signals explicitly cited by bottlenecks,
    # fall back to the peer's top-confidence signals.
    cited_signals = [s for s in peer_signals if s.get("signal_id") in cited_ids]
    if cited_signals:
        supporting = cited_signals
    else:
        supporting = sorted(
            peer_signals,
            key=lambda s: float(s.get("confidence") or 0),
            reverse=True,
        )[:4]
    supporting_payload = [
        {
            "signal_id": s.get("signal_id"),
            "company": peer_co.name,
            "lens_id": s.get("lens_id"),
            "headline": s.get("headline"),
            "direction": s.get("direction"),
            "confidence": s.get("confidence"),
            "cited_by_bottleneck": s.get("signal_id") in cited_ids,
        }
        for s in supporting
    ]

    if exposure is None:
        return {
            "scan_id": scan.id,
            "primary": _co_dict(primary_co),
            "peer": {**_co_dict(peer_co), "relation_type": relation_type},
            "exposure_type": None,
            "severity": None,
            "reasoning": None,
            "supporting_signals": supporting_payload,
            "has_exposure": False,
        }

    return {
        "scan_id": scan.id,
        "primary": _co_dict(primary_co),
        "peer": {**_co_dict(peer_co), "relation_type": relation_type},
        "exposure_type": exposure.exposure_type,
        "severity": exposure.severity,
        "reasoning": exposure.reasoning,
        "supporting_signals": supporting_payload,
        "has_exposure": True,
    }


def _co_dict(c) -> dict:
    return {"name": c.name, "ticker": c.ticker, "sector": c.sector}


def _empty_response(primary_co, peer_co, relation_type):
    return {
        "scan_id": None,
        "primary": _co_dict(primary_co),
        "peer": {**_co_dict(peer_co), "relation_type": relation_type},
        "exposure_type": None,
        "severity": None,
        "reasoning": None,
        "supporting_signals": [],
        "has_exposure": False,
    }


# ---------------------------------------------------------------------------
# Helper used by the /api/ecosystem endpoint to paint sidebar chips.
# ---------------------------------------------------------------------------


async def fetch_readacross_directions(
    session: AsyncSession, primary_id: int, peer_ids: list[int]
) -> dict[int, str]:
    """Return {peer_company_id: "positive"|"negative"|"neutral"} based on the
    primary's latest completed scan's company_exposures."""
    if not peer_ids:
        return {}
    scan_stmt = (
        select(Scan)
        .where(Scan.primary_id == primary_id, Scan.status == "completed")
        .order_by(desc(Scan.completed_at))
        .limit(1)
    )
    scan = (await session.execute(scan_stmt)).scalar_one_or_none()
    if scan is None:
        return {}
    exp_stmt = select(CompanyExposure).where(
        CompanyExposure.scan_id == scan.id,
        CompanyExposure.company_id.in_(peer_ids),
    )
    rows = (await session.execute(exp_stmt)).scalars().all()
    mapping: dict[int, str] = {}
    for r in rows:
        if r.exposure_type == "beneficiary":
            mapping[r.company_id] = "positive"
        elif r.exposure_type == "at_risk":
            mapping[r.company_id] = "negative"
        else:
            mapping[r.company_id] = "neutral"
    return mapping
