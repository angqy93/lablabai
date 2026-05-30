"""J2: build_dashboard_snapshot.

Materialises everything the dashboard reads into one JSONB payload per
(scan, company). Reads from the DB, calls existing resolvers, UPSERTs into
dashboard_snapshots. Idempotent. Pure function — no SSE, no external I/O
beyond the fetch_quotes call.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.brief import _build_signal_lookup, _resolve_signals
from app.db.models import (
    Bottleneck,
    Catalyst,
    Company,
    CompanyExposure,
    CompanyScan,
    DashboardSnapshot,
    DerivedExposure,
    NewsItem,
    Recommendation,
    Scan,
    SignalHistory,
)
from app.db.repositories import get_ecosystem_with_edges
from app.services.evidence_resolver import resolve_signal_evidence
from app.services.news_ranker import FACT_CLASSES
from app.services.quotes import fetch_quotes
from app.services.summary_builder import build_summary as _build_summary
from app.models.schemas import normalise_lens_id


def _age_from_published(published_at) -> str:
    from datetime import datetime, timezone
    if published_at is None:
        return "—"
    now = datetime.now(timezone.utc)
    if hasattr(published_at, "tzinfo") and published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=timezone.utc)
    delta = now - published_at
    minutes = int(delta.total_seconds() // 60)
    if minutes < 60:
        return f"{max(minutes, 1)}m ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h ago"
    days = hours // 24
    if days < 7:
        return f"{days}d ago"
    return f"{days // 7}w ago"

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1


def _company_dict(c: Company) -> dict:
    return {
        "name": c.name,
        "ticker": c.ticker,
        "sector": c.sector,
        "search_name": c.search_name,
    }


async def build_dashboard_snapshot(
    session: AsyncSession,
    *,
    scan_id: int,
    primary_id: int,
) -> DashboardSnapshot:
    """Build (or rebuild) the dashboard snapshot for (scan, company).

    Returns the persisted DashboardSnapshot row.
    """
    # 1. Load the Scan row + sanity check.
    scan = (
        await session.execute(select(Scan).where(Scan.id == scan_id))
    ).scalar_one_or_none()
    if scan is None:
        raise ValueError(f"scan_id={scan_id} not found")

    primary = (
        await session.execute(select(Company).where(Company.id == primary_id))
    ).scalar_one_or_none()
    if primary is None:
        raise ValueError(f"primary_id={primary_id} not found")

    scan_date = (scan.completed_at or scan.started_at).date()

    # 2. Build signal lookup once for this scan.
    signal_lookup = await _build_signal_lookup(session, scan.id)

    # 3. Ecosystem with reasons + peer exposures.
    groups = await get_ecosystem_with_edges(session, primary.id)
    peer_exposures_raw = {
        k.upper(): v for k, v in (scan.peer_exposures or {}).items()
    }

    def _exposure_for(ticker: str | None) -> dict | None:
        if not ticker:
            return None
        raw = peer_exposures_raw.get(ticker.upper())
        if not raw:
            return None
        resolved_signals = []
        for sid in raw.get("supporting_signals") or []:
            if not isinstance(sid, str):
                continue
            entry = signal_lookup.get(sid)
            resolved_signals.append(
                entry
                or {
                    "signal_id": sid,
                    "headline": "",
                    "lens_id": "",
                    "direction": "neutral",
                    "confidence": 0,
                }
            )
        return {
            "exposure_type": raw.get("exposure_type") or "neutral",
            "hops": raw.get("hops", 1),
            "severity": raw.get("severity"),
            "confidence": raw.get("confidence"),
            "blurb": raw.get("blurb") or "",
            "supporting_signals": resolved_signals,
        }

    def _project_peers(items: list[tuple[Company, Any]]) -> list[dict]:
        out = []
        for c, edge in items:
            out.append(
                {
                    **_company_dict(c),
                    "reason": edge.reason,
                    "exposure": _exposure_for(c.ticker),
                }
            )
        return out

    ecosystem_payload = {
        "primary": _company_dict(primary),
        "competitors": _project_peers(groups.get("competitor", [])),
        "customers": _project_peers(groups.get("customer", [])),
        "suppliers": _project_peers(groups.get("supplier", [])),
        "adjacent": _project_peers(groups.get("adjacent", [])),
        # J7: carry the scan's picker selection into the snapshot so the
        # dashboard filters the peer map/sidebar by what THIS scan picked
        # (server source of truth) instead of falling back to localStorage.
        "picker_selection": scan.picker_selection,
    }

    # 4. Bottlenecks + evidence.
    bottlenecks_rows = list(
        (
            await session.execute(
                select(Bottleneck)
                .where(Bottleneck.scan_id == scan.id)
                .order_by(desc(Bottleneck.severity))
            )
        )
        .scalars()
        .all()
    )

    all_bottleneck_sids: list[str] = []
    for b in bottlenecks_rows:
        for sid in b.supporting_signals or []:
            if sid and sid not in all_bottleneck_sids:
                all_bottleneck_sids.append(sid)
    evidence_records = await resolve_signal_evidence(
        session, signal_ids=all_bottleneck_sids, scan_id=scan.id
    )
    evidence_by_sid = {e["signal_id"]: e for e in evidence_records}

    bottlenecks = [
        {
            "layer": b.layer,
            "description": b.description,
            "severity": b.severity,
            "trend": b.trend,
            "confidence": b.confidence,
            "supporting_signals": _resolve_signals(
                b.supporting_signals or [], signal_lookup
            ),
            "supporting_signal_evidence": [
                evidence_by_sid[sid]
                for sid in (b.supporting_signals or [])
                if sid in evidence_by_sid
            ],
        }
        for b in bottlenecks_rows
    ]

    # 5. Exposures (beneficiary / at_risk / neutral lists for brief panel).
    exp_rows = (
        await session.execute(
            select(CompanyExposure, Company)
            .join(Company, Company.id == CompanyExposure.company_id)
            .where(CompanyExposure.scan_id == scan.id)
            .order_by(desc(CompanyExposure.severity))
        )
    ).all()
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

    # 6. Contradictions — resolve signal_ids.
    resolved_contradictions: list[dict] = []
    for c in scan.contradictions or []:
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
        resolved_contradictions.append(
            {
                **c,
                "supporting_signals": _resolve_signals(sids, signal_lookup),
            }
        )

    # 7. Recommendation for primary.
    primary_rec = (
        await session.execute(
            select(Recommendation)
            .where(
                Recommendation.scan_id == scan.id,
                Recommendation.company_id == primary.id,
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    primary_payload = _company_dict(primary)
    if primary_rec is not None:
        primary_payload.update(
            {
                "verdict": primary_rec.verdict,
                "verdict_conviction": primary_rec.conviction,
                "verdict_horizon": primary_rec.time_horizon,
                "verdict_thesis": primary_rec.thesis,
                "verdict_target_price": primary_rec.target_price,
                "verdict_stop_price": primary_rec.stop_price,
                "verdict_drivers": primary_rec.key_drivers or [],
                "verdict_risks": primary_rec.key_risks or [],
            }
        )

    summary = scan.summary or {}
    brief_payload = {
        "headline": summary.get("headline") or "",
        "overall_direction": summary.get("overall_direction") or "neutral",
        "key_risks": summary.get("key_risks") or [],
        "key_opportunities": summary.get("key_opportunities") or [],
        "bottlenecks": bottlenecks,
        "contradictions": resolved_contradictions,
        "corroborations": scan.corroborations or [],
        "beneficiaries": beneficiaries,
        "at_risk": at_risk,
        "neutral_exposures": neutral,
    }

    # 8. summary_cards (from primary's CompanyScan).
    # Fetch the full row so we can fall back to extracted_signals when
    # summary_cards hasn't been materialized yet (mirrors /api/summary logic).
    primary_cs_row = (
        await session.execute(
            select(CompanyScan).where(
                CompanyScan.scan_id == scan.id,
                CompanyScan.company_id == primary.id,
            )
        )
    ).scalar_one_or_none()

    _raw_cards = primary_cs_row.summary_cards if primary_cs_row else None
    _has_real = bool(
        (_raw_cards or {}).get("opportunity")
        or (_raw_cards or {}).get("risk")
        or any((_raw_cards or {}).get("news_summary") or [])
    )

    if _has_real:
        summary_cards = _raw_cards
    else:
        # Fallback: derive from extracted_signals + Scan.narratives.
        from app.services.summary_builder import build_summary as _build_summary

        _extracted = list((primary_cs_row.extracted_signals or []) if primary_cs_row else [])
        _derived = _build_summary(
            company_name=primary.name,
            ticker=primary.ticker,
            extracted_signals=_extracted,
        )
        _narratives = (scan.narratives or {}) if isinstance(scan.narratives, dict) else {}
        _narrative = _narratives.get(primary.name)
        if isinstance(_narrative, dict):
            _opp = _narrative.get("opportunity")
            if isinstance(_opp, dict):
                _derived["opportunity"] = {
                    "hook": _opp.get("hook") or "",
                    "narrative": _opp.get("narrative") or "",
                    "why_it_matters": _opp.get("why_it_matters") or "",
                    "source_urls": _opp.get("source_urls") or [],
                }
            _rsk = _narrative.get("risk")
            if isinstance(_rsk, dict):
                _derived["risk"] = {
                    "hook": _rsk.get("hook") or "",
                    "narrative": _rsk.get("narrative") or "",
                    "why_it_matters": _rsk.get("why_it_matters") or "",
                    "source_urls": _rsk.get("source_urls") or [],
                }
            if not any(_derived.get("news_summary") or []):
                _hooks = [
                    _narrative[k]["hook"]
                    for k in ("opportunity", "risk")
                    if isinstance(_narrative.get(k), dict) and _narrative[k].get("hook")
                ]
                while len(_hooks) < 3:
                    _hooks.append("")
                _derived["news_summary"] = _hooks[:3]
        summary_cards = _derived

    # 9. News (top 50 fact-class for primary) + top 5 news/analyst for summary card.
    news_rows = list(
        (
            await session.execute(
                select(NewsItem)
                .where(
                    NewsItem.company_id == primary.id,
                    NewsItem.scan_id == scan.id,
                    NewsItem.source_class.in_(FACT_CLASSES),
                )
                .order_by(desc(NewsItem.importance_score))
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    news_top_50 = [
        {
            "id": str(r.id),
            "url": r.url,
            "headline": r.headline,
            "snippet": r.snippet or "",
            "source": r.source or "",
            "source_class": r.source_class,
            "source_credibility": r.source_credibility,
            "lens_id": r.lens_id or "unknown",
            "direction": r.direction or "neutral",
            "importance_score": r.importance_score or 0.0,
            "published_at": r.published_at.isoformat() if r.published_at else None,
        }
        for r in news_rows
    ]

    # 9b. Intelligence: top-5 items per canonical lens + total counts.
    # One query (no limit) covers all source classes including social.
    _LENS_MAP = {
        "social": "social", "sentiment": "news", "insider": "news", "news": "news",
        "technical": "industry", "pricing": "industry", "competitive": "industry", "industry": "industry",
        "financial": "fundamentals", "fundamentals": "fundamentals",
        "macro": "context", "workforce": "context", "context": "context",
    }
    _all_news_rows = list((await session.execute(
        select(NewsItem)
        .where(NewsItem.company_id == primary.id, NewsItem.scan_id == scan.id)
        .order_by(desc(NewsItem.importance_score))
    )).scalars().all())

    def _to_intelligence_item(r: NewsItem) -> dict:
        return {
            "id": str(r.id),
            "url": r.url,
            "headline": r.headline,
            "snippet": r.snippet or "",
            "source": r.source or "",
            "source_class": r.source_class,
            "source_credibility": r.source_credibility,
            "lens_id": normalise_lens_id(r.lens_id) or "unknown",
            "direction": r.direction or "neutral",
            "importance_score": r.importance_score or 0.0,
            "published_at": r.published_at.isoformat() if r.published_at else None,
            "age_label": _age_from_published(r.published_at),
        }

    _intel_buckets: dict[str, list] = {"social": [], "news": [], "industry": [], "fundamentals": [], "context": []}
    _intel_counts: dict[str, int] = {"social": 0, "news": 0, "industry": 0, "fundamentals": 0, "context": 0}
    _intel_tone: dict[str, dict] = {
        lens: {"positive": 0, "negative": 0, "neutral": 0}
        for lens in _intel_counts
    }
    for _r in _all_news_rows:
        _canonical = _LENS_MAP.get((normalise_lens_id(_r.lens_id) or "").lower())
        if _canonical and _canonical in _intel_buckets:
            _intel_counts[_canonical] += 1
            _dir = (_r.direction or "neutral").lower()
            if _dir in _intel_tone[_canonical]:
                _intel_tone[_canonical][_dir] += 1
            if len(_intel_buckets[_canonical]) < 5:
                _intel_buckets[_canonical].append(_to_intelligence_item(_r))

    intelligence_payload = _intel_buckets
    intelligence_counts_payload = _intel_counts
    intelligence_tone_payload = _intel_tone

    # Top 5 news/analyst articles for the News Summary card.
    top_news = [
        {
            "headline": r.headline,
            "url": r.url,
            "source": r.source or "",
            "age_label": _age_from_published(r.published_at),
            "direction": r.direction or "neutral",
        }
        for r in news_rows
        if r.source_class in ("news", "analyst")
    ][:5]

    # 10. Stock chart — quotes + signal first-seen markers for the primary.
    tickers = [primary.ticker] if primary.ticker else []
    seen = {primary.ticker} if primary.ticker else set()
    for col in ("competitors", "customers", "suppliers", "adjacent"):
        for peer in ecosystem_payload.get(col, []):
            t = peer.get("ticker")
            if t and t not in seen:
                seen.add(t)
                tickers.append(t)
    try:
        quotes = await fetch_quotes(tickers)
    except Exception as exc:  # noqa: BLE001
        logger.warning("fetch_quotes failed during snapshot build: %s", exc)
        quotes = {}

    signal_markers_rows = (
        await session.execute(
            select(
                SignalHistory.signal_id,
                SignalHistory.first_seen_at,
                SignalHistory.direction,
                SignalHistory.headline,
            )
            .where(SignalHistory.company_id == primary.id)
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
        for r in signal_markers_rows
    ]

    stock_chart_payload = {
        "tickers": tickers,
        "quotes": quotes,
        "signal_markers": signal_markers,
    }

    # 11. Catalysts (next 120 days for primary).
    now = datetime.now(timezone.utc)
    horizon = now + timedelta(days=120)
    catalyst_rows = list(
        (
            await session.execute(
                select(Catalyst)
                .where(
                    Catalyst.company_id == primary.id,
                    Catalyst.event_date >= now - timedelta(hours=12),
                    Catalyst.event_date <= horizon,
                )
                .order_by(Catalyst.event_date.asc())
            )
        )
        .scalars()
        .all()
    )
    catalysts_payload = [
        {
            "id": r.id,
            "event_date": r.event_date.isoformat(),
            "days_out": int((r.event_date - now).total_seconds() // 86400),
            "kind": r.kind,
            "summary": r.summary,
            "source_url": r.source_url,
            "confidence": r.confidence,
        }
        for r in catalyst_rows
    ]

    # 12. Derived plays (relational rows, sorted by severity).
    derived_rows = list(
        (
            await session.execute(
                select(DerivedExposure)
                .where(DerivedExposure.scan_id == scan.id)
                .order_by(desc(DerivedExposure.severity))
            )
        )
        .scalars()
        .all()
    )
    derived_plays = [
        {
            "target_ticker": d.target_ticker,
            "target_name": d.target_name,
            "exposure_type": d.exposure_type,
            "hops": d.hops,
            "severity": d.severity,
            "confidence": d.confidence,
            "reasoning": d.reasoning,
            "source_signal": signal_lookup.get(d.source_signal_id) if d.source_signal_id else None,
        }
        for d in derived_rows
    ]

    # 13. Build peer_exposures keyed by ticker with resolved supporting_signals.
    peer_exposures_resolved: dict[str, dict] = {}
    for ticker, raw in peer_exposures_raw.items():
        exposure = _exposure_for(ticker)
        if exposure is not None:
            peer_exposures_resolved[ticker] = exposure

    # 14. Enrich peer_exposures supporting_signals with pre-resolved evidence
    # so EvidenceChip in PeerImpactBrief uses evidence prop (no API call).
    # Much lighter than the old peer_data section — each peer's full content
    # now comes from the peer's own primary snapshot.
    # NOTE: peer signal evidence is resolved lazily by the /api/peer endpoint
    # (which the peer view calls directly). We no longer batch-resolve it here
    # because the frontend never reads snapshot peer_exposures for the peer view.

    # 15. Final payload.
    payload: dict[str, Any] = {
        "scan": {
            "id": scan.id,
            "primary_id": primary.id,
            "scan_date": scan_date.isoformat(),
            "intensity": scan.intensity,
            "status": scan.status,
            "completed_at": scan.completed_at.isoformat()
            if scan.completed_at
            else None,
        },
        "primary": primary_payload,
        "ecosystem": ecosystem_payload,
        "brief": brief_payload,
        "summary_cards": summary_cards,
        "top_news": top_news,
        "narrative": scan.narratives or {},
        "news_top_50": news_top_50,
        "stock_chart": stock_chart_payload,
        "catalysts": catalysts_payload,
        "derived_plays": derived_plays,
        "peer_exposures": peer_exposures_resolved,
        "intelligence": intelligence_payload,
        "intelligence_counts": intelligence_counts_payload,
        "intelligence_tone": intelligence_tone_payload,
        "built_at": datetime.now(timezone.utc).isoformat(),
        "schema_version": SCHEMA_VERSION,
    }

    # 16. UPSERT into dashboard_snapshots.
    now_utc = datetime.now(timezone.utc)
    stmt = pg_insert(DashboardSnapshot.__table__).values(
        scan_id=scan.id,
        company_id=primary.id,
        scan_date=scan_date,
        payload=payload,
        built_at=now_utc,
    )
    stmt = stmt.on_conflict_do_update(
        constraint="uq_dashboard_snap",
        set_={
            "payload": stmt.excluded.payload,
            "scan_date": stmt.excluded.scan_date,
            "built_at": stmt.excluded.built_at,
        },
    )
    await session.execute(stmt)
    await session.flush()

    row = (
        await session.execute(
            select(DashboardSnapshot).where(
                DashboardSnapshot.scan_id == scan.id,
                DashboardSnapshot.company_id == primary.id,
            )
        )
    ).scalar_one()
    return row
