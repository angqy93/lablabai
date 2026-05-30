"""GET /api/peer/{primary}/{peer} — single-call peer dashboard bundle.

Returns summary + news + catalysts + signal_markers + readacross for one peer
scoped to the primary's latest scan. Replaces 5 parallel per-peer calls.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_session
from app.db.models import (
    Bottleneck,
    Catalyst,
    CompanyExposure,
    CompanyScan,
    EcosystemEdge,
    NewsItem,
    Scan,
    SignalHistory,
)
from app.db.repositories import find_company_by_name_or_alias
from app.api.dashboard import _load_latest, _resolve_primary_scan_id, _age_from_published
from app.models.schemas import normalise_lens_id
from app.services.news_ranker import FACT_CLASSES
from app.services.summary_builder import build_summary

router = APIRouter(prefix="/api", tags=["peer"])

_LEGACY_LENS_MAP: dict[str, str] = {
    "social": "social", "sentiment": "news", "insider": "news", "news": "news",
    "technical": "industry", "pricing": "industry", "competitive": "industry", "industry": "industry",
    "financial": "fundamentals", "fundamentals": "fundamentals",
    "macro": "context", "workforce": "context", "context": "context",
}


@router.get("/peer/{primary}/{peer}")
async def get_peer_view(
    primary: str,
    peer: str,
    session: AsyncSession = Depends(get_session),
):
    """Bundle summary + news + catalysts + signal_markers + readacross for one peer."""

    # Resolve peer company and its CompanyScan scoped to primary's latest scan.
    # If the peer isn't in the DB at all (never scanned, not in directory), return
    # an empty 200 instead of propagating the 404 as a 500.
    try:
        peer_co, peer_cs = await _load_latest(session, peer, primary_name=primary)
    except Exception:
        return {
            "summary": {
                "company_name": peer, "ticker": None, "news_summary": [],
                "opportunity": None, "risk": None, "has_data": False,
            },
            "news_items": [], "catalysts": [], "signal_markers": [], "readacross": None,
        }

    # --- Summary ---
    if peer_cs is None:
        summary = {
            "company_name": peer_co.name,
            "ticker": peer_co.ticker,
            "news_summary": ["", "", ""],
            "opportunity": None,
            "risk": None,
            "has_data": False,
        }
    else:
        cards = peer_cs.summary_cards
        _has_real = bool(
            (cards or {}).get("opportunity")
            or (cards or {}).get("risk")
            or any((cards or {}).get("news_summary") or [])
        )
        if _has_real:
            summary = {**cards, "has_data": True}
        else:
            derived = build_summary(
                company_name=peer_co.name,
                ticker=peer_co.ticker,
                extracted_signals=list(peer_cs.extracted_signals or []),
            )
            summary = {**derived, "has_data": True}

    # --- News (top 15 fact-class scoped to primary's scan) ---
    scoped_scan_id, primary_known = await _resolve_primary_scan_id(session, primary)
    news_items = []
    if primary_known and scoped_scan_id:
        rows = (
            await session.execute(
                select(NewsItem)
                .where(
                    NewsItem.company_id == peer_co.id,
                    NewsItem.scan_id == scoped_scan_id,
                    NewsItem.source_class.in_(FACT_CLASSES),
                )
                .order_by(desc(NewsItem.importance_score))
                .limit(15)
            )
        ).scalars().all()
        news_items = [
            {
                "id": str(r.id),
                "source": r.source or "",
                "source_class": r.source_class,
                "source_credibility": r.source_credibility,
                "url": r.url,
                "headline": r.headline,
                "snippet": r.snippet or "",
                "published_at": r.published_at.isoformat() if r.published_at else None,
                "age_label": _age_from_published(r.published_at),
                "direction": r.direction or "neutral",
                "lens_id": normalise_lens_id(r.lens_id) or "unknown",
                "importance_score": r.importance_score or 0.0,
            }
            for r in rows
        ]

    # --- Intelligence (5-lens buckets + counts + tone) ---
    # Same shape as the primary snapshot so the peer's Intelligence tab renders
    # from this single /api/peer call (no separate per-lens api.news fetches).
    # Scoped to the peer's company_id under the primary's scan, all source classes.
    intelligence = {"social": [], "news": [], "industry": [], "fundamentals": [], "context": []}
    intelligence_counts = {"social": 0, "news": 0, "industry": 0, "fundamentals": 0, "context": 0}
    intelligence_tone = {
        lens: {"positive": 0, "negative": 0, "neutral": 0} for lens in intelligence_counts
    }
    if primary_known and scoped_scan_id:
        intel_rows = (
            await session.execute(
                select(NewsItem)
                .where(
                    NewsItem.company_id == peer_co.id,
                    NewsItem.scan_id == scoped_scan_id,
                )
                .order_by(desc(NewsItem.importance_score))
            )
        ).scalars().all()
        for r in intel_rows:
            canonical = _LEGACY_LENS_MAP.get((normalise_lens_id(r.lens_id) or "").lower())
            if not canonical or canonical not in intelligence:
                continue
            intelligence_counts[canonical] += 1
            _dir = (r.direction or "neutral").lower()
            if _dir in intelligence_tone[canonical]:
                intelligence_tone[canonical][_dir] += 1
            if len(intelligence[canonical]) < 5:
                intelligence[canonical].append({
                    "id": str(r.id),
                    "source": r.source or "",
                    "source_class": r.source_class,
                    "source_credibility": r.source_credibility,
                    "url": r.url,
                    "headline": r.headline,
                    "snippet": r.snippet or "",
                    "published_at": r.published_at.isoformat() if r.published_at else None,
                    "age_label": _age_from_published(r.published_at),
                    "direction": r.direction or "neutral",
                    "lens_id": normalise_lens_id(r.lens_id) or "unknown",
                    "importance_score": r.importance_score or 0.0,
                })

    # --- Catalysts (next 120 days) ---
    now = datetime.now(timezone.utc)
    horizon = now + timedelta(days=120)
    cat_rows = (
        await session.execute(
            select(Catalyst)
            .where(
                Catalyst.company_id == peer_co.id,
                Catalyst.event_date >= now - timedelta(hours=12),
                Catalyst.event_date <= horizon,
            )
            .order_by(Catalyst.event_date.asc())
        )
    ).scalars().all()
    catalysts = [
        {
            "id": c.id,
            "event_date": c.event_date.isoformat(),
            "days_out": int((c.event_date - now).total_seconds() // 86400),
            "kind": c.kind,
            "summary": c.summary,
            "source_url": c.source_url,
            "confidence": c.confidence,
        }
        for c in cat_rows
    ]

    # --- Signal markers ---
    sig_rows = (
        await session.execute(
            select(
                SignalHistory.signal_id,
                SignalHistory.first_seen_at,
                SignalHistory.direction,
                SignalHistory.headline,
            )
            .where(SignalHistory.company_id == peer_co.id)
            .order_by(SignalHistory.first_seen_at.asc())
        )
    ).all()
    signal_markers = [
        {
            "signal_id": r[0],
            "first_seen_at": r[1].isoformat() if r[1] else None,
            "direction": r[2] or "neutral",
            "headline": r[3] or "",
        }
        for r in sig_rows
    ]

    # --- Readacross ---
    primary_co = await find_company_by_name_or_alias(session, primary)
    readacross = None
    if primary_co is not None:
        readacross = await _build_readacross(session, primary_co, peer_co)

    # Attach top_news (top 5 news/analyst items) so the News Summary card
    # in the peer view shows articles instead of "No signals extracted yet."
    top_news = [
        {
            "headline": r["headline"], "url": r["url"], "source": r["source"],
            "age_label": r["age_label"], "direction": r["direction"],
        }
        for r in news_items
        if r.get("source_class") in ("news", "analyst")
    ][:5]
    summary["top_news"] = top_news

    return {
        "summary": summary,
        "news_items": news_items,
        "catalysts": catalysts,
        "signal_markers": signal_markers,
        "readacross": readacross,
        "intelligence": intelligence,
        "intelligence_counts": intelligence_counts,
        "intelligence_tone": intelligence_tone,
    }


async def _build_readacross(session, primary_co, peer_co):
    """Inline readacross builder (mirrors readacross.py logic)."""
    rel_stmt = select(EcosystemEdge.relation_type).where(
        EcosystemEdge.primary_id == primary_co.id,
        EcosystemEdge.related_id == peer_co.id,
    )
    relation_type = (await session.execute(rel_stmt)).scalar_one_or_none()

    scan_stmt = (
        select(Scan)
        .where(Scan.primary_id == primary_co.id, Scan.status == "completed")
        .order_by(desc(Scan.completed_at))
        .limit(1)
    )
    scan = (await session.execute(scan_stmt)).scalar_one_or_none()
    if scan is None:
        return None

    exposure = (
        await session.execute(
            select(CompanyExposure).where(
                CompanyExposure.scan_id == scan.id,
                CompanyExposure.company_id == peer_co.id,
            )
        )
    ).scalar_one_or_none()

    bottlenecks = list(
        (await session.execute(select(Bottleneck).where(Bottleneck.scan_id == scan.id)))
        .scalars()
        .all()
    )

    peer_scan = (
        await session.execute(
            select(CompanyScan)
            .where(CompanyScan.company_id == peer_co.id)
            .order_by(desc(CompanyScan.cached_at))
            .limit(1)
        )
    ).scalar_one_or_none()
    peer_signals = peer_scan.extracted_signals if peer_scan else []

    cited_ids: set[str] = set()
    for bn in bottlenecks:
        for sid in (bn.supporting_signals or []):
            cited_ids.add(sid)

    cited = [s for s in peer_signals if s.get("signal_id") in cited_ids]
    supporting = cited if cited else sorted(
        peer_signals, key=lambda s: float(s.get("confidence") or 0), reverse=True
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

    def _co(c):
        return {"name": c.name, "ticker": c.ticker, "sector": c.sector}

    if exposure is None:
        # Fallback: check Scan.peer_exposures JSONB (written by propagation_agent).
        # The coordinator only writes CompanyExposure for companies it explicitly
        # mentions; propagation_agent covers all peers including customers like Amazon.
        if scan.peer_exposures and peer_co.ticker:
            pe = scan.peer_exposures.get(peer_co.ticker)
            if pe and pe.get("exposure_type") not in (None, "neutral"):
                return {
                    "scan_id": scan.id,
                    "primary": _co(primary_co),
                    "peer": {**_co(peer_co), "relation_type": relation_type},
                    "exposure_type": pe.get("exposure_type"),
                    "severity": pe.get("severity"),
                    "reasoning": pe.get("blurb") or pe.get("reasoning"),
                    "supporting_signals": pe.get("supporting_signals") or supporting_payload,
                    "has_exposure": True,
                }
        return {
            "scan_id": scan.id,
            "primary": _co(primary_co),
            "peer": {**_co(peer_co), "relation_type": relation_type},
            "exposure_type": None,
            "severity": None,
            "reasoning": None,
            "supporting_signals": supporting_payload,
            "has_exposure": False,
        }

    return {
        "scan_id": scan.id,
        "primary": _co(primary_co),
        "peer": {**_co(peer_co), "relation_type": relation_type},
        "exposure_type": exposure.exposure_type,
        "severity": exposure.severity,
        "reasoning": exposure.reasoning,
        "supporting_signals": supporting_payload,
        "has_exposure": True,
    }
