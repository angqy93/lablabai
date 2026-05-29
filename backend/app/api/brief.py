"""GET /api/brief/{primary} — ecosystem-wide synthesis for the primary."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_session
from app.db.models import (
    Bottleneck, Company, CompanyExposure, CompanyScan, Recommendation, Scan,
)
from app.db.repositories import find_company_by_name_or_alias
from app.models.schemas import normalise_lens_id
from app.services.evidence_resolver import resolve_signal_evidence
from app.services.observability import signal_dropped


async def _build_signal_lookup(session: AsyncSession, scan_id: int) -> dict[str, dict]:
    """G5: map sig_xxx -> {signal_id, headline, lens_id, direction, confidence}.

    H2 writes extracted_signals as a FLAT list of signal dicts (each carries
    its lens_id). Older writers used nested {"lenses": [{"signals": [...]}]}.
    Support both shapes — the flat path is the perf-critical one.

    H16: project ONLY extracted_signals — pulling full CompanyScan rows
    drags ~100KB raw_results per row over the wire (60s on Neon free).
    Skinny projection drops to <3s for 5 rows.
    """
    stmt = select(CompanyScan.extracted_signals).where(
        CompanyScan.scan_id == scan_id
    )
    rows = list((await session.execute(stmt)).all())
    lookup: dict[str, dict] = {}
    for row in rows:
        es = row[0] or []
        # H2 path: flat list of signal dicts.
        if isinstance(es, list) and es and isinstance(es[0], dict) and "lens_id" in es[0]:
            for sig in es:
                if not isinstance(sig, dict):
                    # M4: malformed entry slipped past upsert validation
                    signal_dropped(
                        reason="brief_invalid_sig_shape",
                        scan_id=scan_id,
                        detail=type(sig).__name__,
                    )
                    continue
                sid = sig.get("signal_id") or sig.get("id")
                if not sid:
                    # M4: signal extracted without an id — cannot be cited
                    # downstream by bottlenecks or contradictions.
                    signal_dropped(
                        reason="brief_missing_signal_id",
                        scan_id=scan_id,
                        detail=sig.get("headline", "")[:80],
                    )
                    continue
                lookup[sid] = {
                    "signal_id": sid,
                    "headline": sig.get("headline", ""),
                    "lens_id": normalise_lens_id(sig.get("lens_id", "")),
                    "direction": sig.get("direction", "neutral"),
                    "confidence": sig.get("confidence", 0),
                }
            continue
        # Legacy nested shape.
        if isinstance(es, dict):
            lenses = es.get("lenses", [])
        else:
            lenses = []
        for lens in lenses:
            if not isinstance(lens, dict):
                continue
            lens_id = lens.get("lens_id", "")
            for sig in lens.get("signals", []) or []:
                if not isinstance(sig, dict):
                    continue
                sid = sig.get("signal_id") or sig.get("id")
                if not sid:
                    continue
                lookup[sid] = {
                    "signal_id": sid,
                    "headline": sig.get("headline", ""),
                    "lens_id": normalise_lens_id(lens_id),
                    "direction": sig.get("direction", "neutral"),
                    "confidence": sig.get("confidence", 0),
                }
    return lookup


def _resolve_signals(
    ids: list[str] | None, lookup: dict[str, dict]
) -> list[dict]:
    """G5: turn a list of sig_xxx strings into ResolvedSignal dicts."""
    out: list[dict] = []
    for sid in ids or []:
        if not sid:
            continue
        out.append(lookup.get(sid, {
            "signal_id": sid,
            "headline": sid,
            "lens_id": "",
            "direction": "neutral",
            "confidence": 0,
        }))
    return out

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

    # G5: signal_id lookup once, used for both bottlenecks and contradictions.
    signal_lookup = await _build_signal_lookup(session, scan.id)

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

    # G5: contradictions are stored as a list of dicts; some carry
    # supporting_signal_ids or signal_a_id / signal_b_id. Resolve both shapes.
    resolved_contradictions: list[dict] = []
    for c in (scan.contradictions or []):
        if not isinstance(c, dict):
            resolved_contradictions.append({"raw": c})
            continue
        sids: list[str] = []
        for key in ("supporting_signals", "supporting_signal_ids", "signal_ids"):
            if key in c and isinstance(c[key], list):
                sids.extend(s for s in c[key] if isinstance(s, str))
        for key in ("signal_a_id", "signal_b_id"):
            v = c.get(key)
            if isinstance(v, str):
                sids.append(v)
        resolved_contradictions.append({
            **c,
            "supporting_signals": _resolve_signals(sids, signal_lookup),
        })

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
                # G5: ResolvedSignal[] — frontend renders headline + lens chip.
                "supporting_signals": _resolve_signals(
                    b.supporting_signals or [], signal_lookup,
                ),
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
        "contradictions": resolved_contradictions,
        "corroborations": scan.corroborations or [],
        "scan_completed_at": scan.completed_at.isoformat() if scan.completed_at else None,
        "has_brief": True,
    }
