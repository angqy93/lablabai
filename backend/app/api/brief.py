"""GET /api/brief/{primary} — ecosystem-wide synthesis for the primary."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_session
from app.db.models import Bottleneck, Company, CompanyExposure, Recommendation, Scan
from app.db.repositories import find_company_by_name_or_alias
from app.services.evidence_resolver import resolve_signal_evidence

router = APIRouter(prefix="/api", tags=["brief"])


@router.get("/brief/{primary}")
async def get_brief(
    primary: str,
    scan_id: int | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
):
    primary_co = await find_company_by_name_or_alias(session, primary)
    if primary_co is None:
        raise HTTPException(404, detail=f"Primary not found: {primary}")

    if scan_id is not None:
        scan_stmt = select(Scan).where(Scan.id == scan_id)
    else:
        scan_stmt = (
            select(Scan)
            .where(Scan.primary_id == primary_co.id, Scan.status == "completed")
            .order_by(desc(Scan.completed_at))
            .limit(1)
        )
    scan = (await session.execute(scan_stmt)).scalar_one_or_none()

    if scan is None:
        return {
            "scan_id": None,
            "primary": {"name": primary_co.name, "ticker": primary_co.ticker},
            "has_brief": False,
        }

    summary: dict[str, Any] = scan.summary or {}

    # Bottlenecks (sorted by severity desc).
    bn_stmt = (
        select(Bottleneck)
        .where(Bottleneck.scan_id == scan.id)
        .order_by(desc(Bottleneck.severity))
    )
    bottlenecks = list((await session.execute(bn_stmt)).scalars().all())

    # Exposures joined with company names.
    exp_stmt = (
        select(CompanyExposure, Company)
        .join(Company, Company.id == CompanyExposure.company_id)
        .where(CompanyExposure.scan_id == scan.id)
        .order_by(desc(CompanyExposure.severity))
    )
    exp_rows = (await session.execute(exp_stmt)).all()

    beneficiaries: list[dict] = []
    at_risk: list[dict] = []
    neutral: list[dict] = []
    for exp, co in exp_rows:
        item = {
            "company": co.name,
            "ticker": co.ticker,
            "severity": exp.severity,
            "reasoning": exp.reasoning,
        }
        if exp.exposure_type == "beneficiary":
            beneficiaries.append(item)
        elif exp.exposure_type == "at_risk":
            at_risk.append(item)
        else:
            neutral.append(item)

    # Primary's recommendation, if available.
    rec_stmt = (
        select(Recommendation)
        .where(
            Recommendation.scan_id == scan.id,
            Recommendation.company_id == primary_co.id,
        )
        .limit(1)
    )
    primary_rec = (await session.execute(rec_stmt)).scalar_one_or_none()

    primary_payload = {
        "name": primary_co.name,
        "ticker": primary_co.ticker,
        "sector": primary_co.sector,
    }
    if primary_rec is not None:
        primary_payload["verdict"] = primary_rec.verdict
        primary_payload["verdict_conviction"] = primary_rec.conviction
        primary_payload["verdict_horizon"] = primary_rec.time_horizon
        primary_payload["verdict_thesis"] = primary_rec.thesis
        primary_payload["verdict_target_price"] = primary_rec.target_price
        primary_payload["verdict_stop_price"] = primary_rec.stop_price
        primary_payload["verdict_drivers"] = primary_rec.key_drivers or []
        primary_payload["verdict_risks"] = primary_rec.key_risks or []

    # F14 Layer 1: pre-resolve evidence for every signal referenced by a
    # bottleneck so the UI doesn't need a round trip per click.
    all_bottleneck_signal_ids: list[str] = []
    for b in bottlenecks:
        for sid in (b.supporting_signals or []):
            if sid and sid not in all_bottleneck_signal_ids:
                all_bottleneck_signal_ids.append(sid)
    evidence_records = await resolve_signal_evidence(
        session, signal_ids=all_bottleneck_signal_ids, scan_id=scan.id
    )
    evidence_by_signal_id = {e["signal_id"]: e for e in evidence_records}

    return {
        "scan_id": scan.id,
        "primary": primary_payload,
        "headline": summary.get("headline") or "",
        "overall_direction": summary.get("overall_direction") or "neutral",
        "key_risks": summary.get("key_risks") or [],
        "key_opportunities": summary.get("key_opportunities") or [],
        "bottlenecks": [
            {
                "layer": b.layer,
                "description": b.description,
                "severity": b.severity,
                "trend": b.trend,
                "supporting_signals": b.supporting_signals or [],
                "supporting_signal_evidence": [
                    evidence_by_signal_id[sid]
                    for sid in (b.supporting_signals or [])
                    if sid in evidence_by_signal_id
                ],
                "confidence": b.confidence,
            }
            for b in bottlenecks
        ],
        "beneficiaries": beneficiaries,
        "at_risk": at_risk,
        "neutral_exposures": neutral,
        "contradictions": scan.contradictions or [],
        "corroborations": scan.corroborations or [],
        "scan_completed_at": scan.completed_at.isoformat() if scan.completed_at else None,
        "has_brief": True,
    }
