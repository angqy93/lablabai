"""GET /api/ecosystem/{company} — return primary + competitor/customer/supplier/adjacent."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.readacross import fetch_readacross_directions
from app.api.recommendation import fetch_verdicts_for_scan
from app.db.engine import get_session
from app.db.models import CompanyScan, Scan
from app.db.repositories import (
    find_company_by_name_or_alias,
    get_ecosystem_with_edges,
    get_latest_company_scans_summary,
)
from app.services.ecosystem_discovery import discover_and_persist

router = APIRouter(prefix="/api", tags=["ecosystem"])


def _company_dict(c) -> dict:
    return {
        "name": c.name,
        "ticker": c.ticker,
        "sector": c.sector,
        "search_name": c.search_name,
    }


async def _build_signal_lookup(session: AsyncSession, scan_id: int) -> dict[str, dict]:
    """G6: same shape as brief._build_signal_lookup so peer_exposures'
    supporting_signals resolve to headline + lens chips on the frontend.

    H2 writes extracted_signals as a FLAT list of {signal_id, lens_id,
    headline, ...} dicts. Older /api/scan paths wrote the nested
    {"lenses": [{"signals": [...]}]} shape. Support both.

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
                    continue
                sid = sig.get("signal_id") or sig.get("id")
                if not sid:
                    continue
                lookup[sid] = {
                    "signal_id": sid,
                    "headline": sig.get("headline", ""),
                    "lens_id": sig.get("lens_id", ""),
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
                    "lens_id": lens_id,
                    "direction": sig.get("direction", "neutral"),
                    "confidence": sig.get("confidence", 0),
                }
    return lookup


@router.post("/ecosystem/{company}/discover")
async def force_rediscover(
    company: str, session: AsyncSession = Depends(get_session)
):
    """G7: force-rerun ecosystem_agent for `company`, replacing all prior
    LLM-discovered edges so reasons backfill on next GET."""
    primary = await find_company_by_name_or_alias(session, company)
    if primary is None:
        raise HTTPException(status_code=404, detail=f"Company not found: {company}")
    result = await discover_and_persist(session, primary, force=True)
    # Reuse the GET handler to return the fresh shape.
    return await get_ecosystem_for(company=company, session=session)


@router.get("/ecosystem/{company}")
async def get_ecosystem_for(
    company: str, session: AsyncSession = Depends(get_session)
):
    primary = await find_company_by_name_or_alias(session, company)
    if primary is None:
        raise HTTPException(status_code=404, detail=f"Company not found: {company}")

    # Picker UI must surface every known peer (seed + LLM + user-added),
    # not just edges that already carry a G6 reason — otherwise legacy
    # seed rows look like zero edges and trigger F8 even though we have
    # plenty of seeded peers. The dashboard's PeerImpactMap keeps the
    # narrower (reason-only) filter via its own caller.
    groups = await get_ecosystem_with_edges(session, primary.id, include_legacy=True)

    # F8: if no edges (seeded OR LLM-discovered) and we haven't tried LLM
    # discovery yet, run ecosystem_agent synchronously, persist validated
    # edges, then re-fetch.
    discovered_now = False
    total_edges = sum(len(arr) for arr in groups.values())
    if total_edges == 0 and primary.discovery_attempted_at is None:
        try:
            result = await discover_and_persist(session, primary)
            if (result.get("edges_added") or 0) > 0:
                discovered_now = True
                groups = await get_ecosystem_with_edges(
                    session, primary.id, include_legacy=True
                )
        except Exception:
            # Stamp anyway so we don't re-fire on every request.
            pass

    all_peer_ids = [c.id for arr in groups.values() for (c, _e) in arr]
    all_ids = all_peer_ids + [primary.id]

    # F1: lean projection — selects only id/scan_id/cached_at/signal_count
    # instead of the full ORM row (which would pull ~1MB JSONB per row).
    scans_by_id = await get_latest_company_scans_summary(session, all_ids)
    direction_by_id = await fetch_readacross_directions(
        session, primary.id, all_peer_ids
    )

    latest_scan = (
        await session.execute(
            select(Scan)
            .where(Scan.primary_id == primary.id, Scan.status == "completed")
            .order_by(desc(Scan.completed_at))
            .limit(1)
        )
    ).scalar_one_or_none()
    verdicts_by_id: dict[int, dict] = {}
    peer_exposures: dict[str, dict] = {}
    signal_lookup: dict[str, dict] = {}
    if latest_scan is not None:
        verdicts_by_id = await fetch_verdicts_for_scan(
            session, latest_scan.id, all_ids
        )
        # G6: per-peer exposures keyed by ticker (uppercase).
        peer_exposures = {
            k.upper(): v for k, v in (latest_scan.peer_exposures or {}).items()
        }
        if peer_exposures:
            signal_lookup = await _build_signal_lookup(session, latest_scan.id)

    primary_out = {
        **_company_dict(primary),
        "has_data": primary.id in scans_by_id,
        "verdict": verdicts_by_id.get(primary.id, {}).get("verdict"),
        "verdict_conviction": verdicts_by_id.get(primary.id, {}).get("conviction"),
    }

    def _exposure_for(ticker: str | None) -> dict | None:
        """G6: resolve supporting_signals[] (sig_xxx) into ResolvedSignal[]."""
        if not ticker:
            return None
        raw = peer_exposures.get(ticker.upper())
        if not raw:
            return None
        resolved_signals = []
        for sid in raw.get("supporting_signals") or []:
            if not isinstance(sid, str):
                continue
            entry = signal_lookup.get(sid)
            if entry:
                resolved_signals.append(entry)
            else:
                resolved_signals.append({
                    "signal_id": sid, "headline": sid, "lens_id": "",
                    "direction": "neutral", "confidence": 0,
                })
        return {
            "exposure_type": raw.get("exposure_type") or "neutral",
            "hops": raw.get("hops", 1),
            "severity": raw.get("severity"),
            "confidence": raw.get("confidence"),
            "blurb": raw.get("blurb") or "",
            "supporting_signals": resolved_signals,
        }

    def _project(items):
        out = []
        for c, edge in items:
            v = verdicts_by_id.get(c.id, {})
            out.append({
                **_company_dict(c),
                "has_data": c.id in scans_by_id,
                "readacross_direction": direction_by_id.get(c.id),
                "verdict": v.get("verdict"),
                "verdict_conviction": v.get("conviction"),
                # G6: per-edge reason + per-peer exposure from latest scan.
                "reason": edge.reason,
                "exposure": _exposure_for(c.ticker),
            })
        return out

    # J7: surface the user's picker selection from the latest completed
    # scan so the dashboard sidebar + EcosystemMap can render the same
    # peer subset the user actually picked. NULL when no scan has run
    # yet OR the scan predates J7 — UI treats null as "show all".
    picker_selection = None
    if latest_scan is not None and latest_scan.picker_selection:
        picker_selection = latest_scan.picker_selection

    return {
        "primary": primary_out,
        "competitors": _project(groups.get("competitor", [])),
        "customers":   _project(groups.get("customer", [])),
        "suppliers":   _project(groups.get("supplier", [])),
        "adjacent":    _project(groups.get("adjacent", [])),
        "discovered_now": discovered_now,
        "picker_selection": picker_selection,
    }
