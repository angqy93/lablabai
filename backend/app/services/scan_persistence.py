"""Persistence helpers for the live SSE scan pipeline.

Lifts the persistence logic out of scripts/synthesize_scan.py and
scripts/materialize_views.py so /api/scan can write to the DB as
phases complete, instead of leaving results trapped in memory.

Design: in-memory accumulation during the scan, batched flush at the
end. Each function is independently callable so we can wire them into
the SSE event flow at the right phase boundary.
"""

from __future__ import annotations

import hashlib
import logging
import re as _re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import delete, desc, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Bottleneck as BottleneckRow,
    Company,
    CompanyExposure as CompanyExposureRow,
    CompanyScan,
    DerivedExposure,
    NewsItem,
    Scan,
    SignalHistory,
)

_SH_STOP = {
    "the", "a", "an", "is", "are", "and", "or", "of", "for", "to", "in", "on",
    "at", "as", "by", "from", "with", "into", "out", "this", "that", "its",
    "be", "been", "has", "have", "had", "new", "more", "most", "some",
}


def _sh_keywords(text: str) -> list[str]:
    return sorted(
        {w.lower() for w in _re.findall(r"[a-zA-Z]{4,}", text or "")} - _SH_STOP
    )
from app.db.repositories import (
    find_company_by_name_or_alias,
    upsert_company,
)
from app.services.news_ranker import rank_news
from app.services.observability import signal_dropped
from app.services.summary_builder import build_summary

logger = logging.getLogger(__name__)


def _dedupe_key(url: str) -> str:
    try:
        u = urlparse(url)
        host = (u.netloc or "").lower().lstrip("www.")
        path = u.path or "/"
        return f"{host}{path}"
    except Exception:
        return hashlib.sha1(url.encode("utf-8", "ignore")).hexdigest()[:32]


def _to_news_row(
    scan_id: int | None, company_id: int, it: dict[str, Any]
) -> dict:
    published_at = None
    if it.get("published_at"):
        try:
            published_at = datetime.fromisoformat(it["published_at"])
        except (ValueError, TypeError):
            published_at = None
    return {
        "scan_id": scan_id,
        "company_id": company_id,
        "source_class": (it.get("source_class") or "other")[:20],
        "source": (it.get("source") or "")[:200],
        "source_credibility": it.get("source_credibility"),
        "url": it["url"][:2000],
        "headline": (it.get("headline") or "")[:1000],
        "snippet": (it.get("snippet") or "")[:1500],
        "published_at": published_at,
        "direction": it.get("direction"),
        "lens_id": it.get("lens_id"),
        "importance_score": it.get("importance_score"),
        "dedupe_key": _dedupe_key(it["url"]),
    }


async def persist_picker_ecosystem(
    session: AsyncSession,
    *,
    primary_id: int,
    additional_companies: list,
) -> int:
    """H11/H6: when user chose use_picker_only, the picks become the
    authoritative ecosystem. Write/refresh EcosystemEdges with source=
    'picker' so /api/ecosystem still has rows to render.

    Synthesizes a placeholder reason if the pick doesn't carry one.
    """
    from app.db.models import Company as CompanyRow, EcosystemEdge
    from app.db.repositories import upsert_company as _upsert_co

    edges_written = 0
    for c in additional_companies or []:
        if not c.ticker and not c.name:
            continue
        peer = await _upsert_co(
            session,
            name=c.name,
            ticker=c.ticker,
            sector=getattr(c, "sector", None),
            search_name=getattr(c, "search_name", None),
        )
        rel = (c.relation_type or "adjacent").lower()
        if rel not in {"competitor", "customer", "supplier", "adjacent"}:
            rel = "adjacent"
        # Synthesize a minimal reason so the PeerImpactMap card has a
        # subtitle. Real reasons come from ecosystem_agent's discovery
        # path; picker rows just label the relationship.
        synthetic_reason = {
            "competitor": "User-picked competitor.",
            "customer": "User-picked customer.",
            "supplier": "User-picked supplier.",
            "adjacent": "User-picked adjacent peer.",
        }[rel]
        existing = (
            await session.execute(
                select(EcosystemEdge).where(
                    EcosystemEdge.primary_id == primary_id,
                    EcosystemEdge.related_id == peer.id,
                    EcosystemEdge.relation_type == rel,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            session.add(
                EcosystemEdge(
                    primary_id=primary_id,
                    related_id=peer.id,
                    relation_type=rel,
                    source="picker",
                    reason=synthetic_reason,
                )
            )
            edges_written += 1
        elif not existing.reason:
            existing.reason = synthetic_reason
            existing.source = "picker"
            session.add(existing)
    return edges_written


async def create_scan_row(
    session: AsyncSession, *, primary_id: int | None, intensity: str
) -> Scan:
    """Phase 0: insert a scans row with status=running. Returns the row."""
    scan = Scan(
        primary_id=primary_id,
        intensity=intensity,
        status="running",
        started_at=datetime.now(timezone.utc),
    )
    session.add(scan)
    await session.flush()
    return scan


async def upsert_company_scan(
    session: AsyncSession,
    *,
    scan_id: int,
    company_name: str,
    company_ticker: str | None,
    raw_results: list[dict],
    extracted_signals: list[dict] | dict,
) -> Company:
    """Phase 3 (per-company): UPSERT CompanyScan + materialize NewsItem rows.

    `extracted_signals` may be the nested {lenses:[...]} shape from the
    analyst agent OR a flat list of signal dicts. Both are accepted.
    Returns the Company row.
    """
    company = await find_company_by_name_or_alias(session, company_name)
    if company is None:
        company = await upsert_company(
            session, name=company_name, ticker=company_ticker
        )

    # Flatten nested {lenses:[{signals:[...]}]} into the flat list shape
    # that downstream code expects.
    flat_signals: list[dict]
    if isinstance(extracted_signals, dict):
        lenses = extracted_signals.get("lenses") or []
        flat_signals = []
        for lens in lenses:
            if not isinstance(lens, dict):
                # M4: malformed lens — likely an analyst LLM hiccup.
                signal_dropped(
                    reason="persist_invalid_lens_shape",
                    scan_id=scan_id,
                    company=company.name,
                    detail=type(lens).__name__,
                )
                continue
            lens_id = lens.get("lens_id")
            for sig in lens.get("signals", []) or []:
                if isinstance(sig, dict):
                    flat_signals.append({**sig, "lens_id": lens_id})
                else:
                    signal_dropped(
                        reason="persist_invalid_sig_shape",
                        scan_id=scan_id,
                        company=company.name,
                        detail=type(sig).__name__,
                    )
    elif isinstance(extracted_signals, list):
        flat_signals = extracted_signals
    else:
        flat_signals = []

    # H7: real upsert — on (scan_id, company_id) conflict, REPLACE the
    # row's payload columns. Lets follow-up deep-dives enrich an
    # already-analyzed company without raising UniqueViolationError.
    cs_values = {
        "scan_id": scan_id,
        "company_id": company.id,
        "raw_results": raw_results or [],
        "extracted_signals": flat_signals,
        "result_count": len(raw_results or []),
        "query_count": 0,
        "cached_at": datetime.now(timezone.utc),
    }
    cs_stmt = pg_insert(CompanyScan.__table__).values(cs_values)
    cs_stmt = cs_stmt.on_conflict_do_update(
        constraint="uq_scan_company",
        set_={
            "raw_results": cs_stmt.excluded.raw_results,
            "extracted_signals": cs_stmt.excluded.extracted_signals,
            "result_count": cs_stmt.excluded.result_count,
            "cached_at": cs_stmt.excluded.cached_at,
        },
    )
    await session.execute(cs_stmt)

    # H7: wipe + re-materialize news_items for this (scan, company) so the
    # deeper enrichment fully replaces the earlier shallow rows.
    await session.execute(
        delete(NewsItem).where(
            NewsItem.scan_id == scan_id,
            NewsItem.company_id == company.id,
        )
    )
    items = rank_news(
        raw_results=raw_results or [],
        extracted_signals=flat_signals,
        limit=200,
        class_filter=("news", "analyst", "filing", "social", "jobs", "other"),
        suppress_low_value=True,
        company_name=company.name,
    )
    rows = [_to_news_row(scan_id, company.id, it) for it in items]
    logger.info(
        "rank_news → %d news items for %s (scan=%s, raw_results=%d)",
        len(rows), company.name, scan_id, len(raw_results or []),
    )
    if rows:
        stmt = (
            pg_insert(NewsItem.__table__)
            .values(rows)
            .on_conflict_do_nothing(
                index_elements=["scan_id", "company_id", "dedupe_key"]
            )
        )
        await session.execute(stmt)

    # Materialize summary_cards. Refetch the row we just upserted to write
    # the summary back.
    #
    # R7 fix (v0.10.2): dropped the legacy "social-only filter" — SOCIAL
    # signals are now backed by real Reddit Posts + X Posts Dataset payloads
    # (full post bodies + comments + engagement), not 160-char SERP snippets,
    # so they are legitimate inputs for the dashboard's three summary cards.
    summary = build_summary(
        company_name=company.name,
        ticker=company.ticker,
        extracted_signals=flat_signals,
    )
    cs_row = (
        await session.execute(
            select(CompanyScan).where(
                CompanyScan.scan_id == scan_id,
                CompanyScan.company_id == company.id,
            )
        )
    ).scalar_one_or_none()
    if cs_row is not None:
        cs_row.summary_cards = summary
        session.add(cs_row)

    # Populate SignalHistory so calibration API and signal charts have data.
    # on_conflict_do_nothing keeps this idempotent across re-scans.
    sh_rows = []
    for sig in flat_signals:
        sid = sig.get("signal_id")
        if not sid:
            continue
        sh_rows.append(
            {
                "signal_id": sid,
                "company_id": company.id,
                "scan_id": scan_id,
                "lens_id": sig.get("lens_id"),
                "signal_type": sig.get("signal_type"),
                "direction": sig.get("direction"),
                "confidence": sig.get("confidence"),
                "headline": (sig.get("headline") or "")[:500],
                "headline_keywords": _sh_keywords(sig.get("headline", "")),
                "first_seen_at": datetime.now(timezone.utc),
                "price_t0": None,
            }
        )
    if sh_rows:
        # ON CONFLICT DO NOTHING without index_elements = ignore any constraint
        # violation (works even when the DB has no compound unique constraint on
        # signal_id + company_id; still deduplicates against any existing rows).
        await session.execute(
            pg_insert(SignalHistory.__table__)
            .values(sh_rows)
            .on_conflict_do_nothing()
        )

    await session.flush()
    return company


async def persist_synthesis(
    session: AsyncSession,
    *,
    scan_id: int,
    summary: dict,
    contradictions: list,
    corroborations: list,
    company_name_to_id: dict[str, int],
) -> None:
    """Phase 4 (synthesis done): update Scan.summary + insert Bottleneck +
    CompanyExposure rows."""
    scan = (
        await session.execute(select(Scan).where(Scan.id == scan_id))
    ).scalar_one()
    scan.summary = summary or {}
    scan.contradictions = contradictions or []
    scan.corroborations = [
        {"a": c["a"], "b": c["b"], "boost": c["boost"]}
        for c in (corroborations or [])
        if isinstance(c, dict) and "a" in c and "b" in c
    ]
    session.add(scan)

    for b in (summary or {}).get("bottlenecks", []) or []:
        session.add(
            BottleneckRow(
                scan_id=scan_id,
                layer=b.get("layer"),
                description=b.get("description"),
                severity=b.get("severity"),
                trend=b.get("trend"),
                supporting_signals=b.get("supporting_signals") or [],
                confidence=b.get("confidence"),
            )
        )

    for e in (summary or {}).get("exposures", []) or []:
        exposure_company = e.get("company_name")
        if not exposure_company:
            # M4: synthesis returned an exposure without a company_name
            signal_dropped(
                reason="exposure_missing_company_name",
                scan_id=scan_id,
                detail=str(e)[:80],
            )
            continue
        cid = company_name_to_id.get(exposure_company)
        if cid is None:
            resolved = await find_company_by_name_or_alias(
                session, exposure_company
            )
            if resolved is None:
                # M4: synthesis referenced a company not in directory
                # or current ecosystem — exposure has nothing to anchor.
                signal_dropped(
                    reason="exposure_unresolved_company",
                    scan_id=scan_id,
                    company=exposure_company,
                )
                continue
            cid = resolved.id
        session.add(
            CompanyExposureRow(
                scan_id=scan_id,
                company_id=cid,
                exposure_type=e.get("exposure_type"),
                severity=e.get("severity"),
                reasoning=e.get("reasoning"),
            )
        )

    await session.flush()


async def persist_narratives(
    session: AsyncSession, *, scan_id: int, narratives: dict[str, dict]
) -> None:
    """G4 Phase 4.75: stamp Scan.narratives JSONB."""
    scan = (
        await session.execute(select(Scan).where(Scan.id == scan_id))
    ).scalar_one()
    scan.narratives = narratives or {}
    session.add(scan)
    await session.flush()


async def persist_propagation(
    session: AsyncSession,
    *,
    scan_id: int,
    derived_plays: dict | None,
    peer_exposures: dict[str, dict] | None,
    company_name_to_id: dict[str, int],
) -> None:
    """G4 Phase 4.8 + G6: stamp Scan.derived_plays + Scan.peer_exposures
    AND insert DerivedExposure rows for the relational read path."""
    scan = (
        await session.execute(select(Scan).where(Scan.id == scan_id))
    ).scalar_one()
    scan.derived_plays = derived_plays or {}
    scan.peer_exposures = peer_exposures or {}
    session.add(scan)

    # DerivedExposure rows mirror Scan.derived_plays for /api/derived.
    for r in (derived_plays or {}).get("derived", []) or []:
        if not isinstance(r, dict):
            continue
        target_ticker = (r.get("target_ticker") or "").strip().upper()
        target_name = (r.get("target_name") or "").strip()
        if not target_ticker or not target_name:
            continue
        # Resolve to a Company id if we know it; else leave null.
        cid = company_name_to_id.get(target_name)
        if cid is None:
            resolved = await find_company_by_name_or_alias(
                session, target_name
            )
            if resolved is not None:
                cid = resolved.id
        session.add(
            DerivedExposure(
                scan_id=scan_id,
                source_signal_id=r.get("source_signal_id"),
                target_company_id=cid,
                target_ticker=target_ticker,
                target_name=target_name,
                exposure_type=r.get("exposure_type") or "neutral",
                hops=r.get("hops") or 2,
                severity=r.get("severity"),
                reasoning=r.get("reasoning"),
                confidence=r.get("confidence"),
            )
        )

    await session.flush()


async def finalize_scan_row(
    session: AsyncSession, *, scan_id: int, status: str = "completed"
) -> None:
    """Final phase: mark Scan as completed (or failed)."""
    scan = (
        await session.execute(select(Scan).where(Scan.id == scan_id))
    ).scalar_one()
    scan.status = status
    scan.completed_at = datetime.now(timezone.utc)
    session.add(scan)
    await session.flush()
