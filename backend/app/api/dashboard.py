"""GET /api/summary, /api/news, /api/sentiment for a single company."""

from __future__ import annotations

import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date as date_cls, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_session
from app.db.models import (
    CompanyScan,
    DashboardSnapshot,
    NewsItem,
    Scan,
    SignalHistory,
)
from app.db.repositories import (
    find_company_by_name_or_alias,
    get_latest_company_scan,
)
from app.services.news_ranker import (
    FACT_CLASSES,
    SOCIAL_CLASSES,
    aggregate_sentiment,
    rank_news,
)
from app.models.schemas import normalise_lens_id
from app.services.summary_builder import build_summary

router = APIRouter(prefix="/api", tags=["dashboard"])

# Thread pool for running rank_news() off the asyncio event loop so that
# 5 simultaneous Intelligence tab prefetch calls can process in parallel.
_news_executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="rank_news")

# Short-lived cache for rank_news results keyed by (company_id, scan_id).
# Prevents re-processing the same raw_results multiple times when the browser
# fires 5 lens calls simultaneously. TTL = 30s (covers the prefetch window).
_rank_cache: dict[str, tuple[float, list]] = {}
_rank_cache_ttl = 30.0


def _cached_rank_news(cache_key: str, **kwargs) -> list:
    now = time.monotonic()
    entry = _rank_cache.get(cache_key)
    if entry and now - entry[0] < _rank_cache_ttl:
        return entry[1]
    result = rank_news(**kwargs)
    _rank_cache[cache_key] = (now, result)
    # Evict entries older than 2× TTL to avoid unbounded growth.
    for k in [k for k, (ts, _) in list(_rank_cache.items()) if now - ts > _rank_cache_ttl * 2]:
        _rank_cache.pop(k, None)
    return result


# Comma-separated source_class values the user can request.
_VALID_CLASSES = {"news", "analyst", "filing", "social", "jobs", "other"}


def _parse_classes(class_csv: str | None) -> tuple[str, ...] | None:
    if not class_csv:
        return None
    parts = [p.strip().lower() for p in class_csv.split(",") if p.strip()]
    return tuple(p for p in parts if p in _VALID_CLASSES) or None


async def _resolve_primary_scan_id(
    session: AsyncSession, primary_name: str | None
) -> tuple[int | None, bool]:
    """Resolve ?primary= into the latest Scan id where that company was primary.

    Returns (scan_id, primary_known). primary_known is True when the
    primary name resolved to a Company row, False otherwise. When the
    primary has no completed scan, returns (None, True) so callers can
    distinguish "no scan yet" from "no primary supplied".
    """
    if primary_name is None or not primary_name.strip():
        return None, False
    primary_co = await find_company_by_name_or_alias(session, primary_name)
    if primary_co is None:
        return None, False
    latest = (
        await session.execute(
            select(Scan.id)
            .where(Scan.primary_id == primary_co.id)
            .order_by(desc(Scan.started_at))
            .limit(1)
        )
    ).scalar_one_or_none()
    return latest, True


async def _load_latest(
    session: AsyncSession,
    company: str,
    scan_id: int | None = None,
    primary_name: str | None = None,
):
    """Resolve the CompanyScan row for `company`.

    Resolution order:
      1. If `scan_id` is supplied — use that scan directly.
      2. Else if `primary_name` is supplied — look up the latest Scan
         where the named primary was scanned, and return the CompanyScan
         under that scan. Returns (primary, None) when:
           - the primary has no completed scan, or
           - the named primary's scan didn't include this company.
         This is the peer-view path: TSMC-as-peer-of-Tesla must NOT
         leak NVIDIA scan data.
      3. Else — legacy path: latest CompanyScan for this company across
         all scans.
    """
    primary = await find_company_by_name_or_alias(session, company)
    if not primary:
        raise HTTPException(status_code=404, detail=f"Company not found: {company}")

    if scan_id is not None:
        stmt = (
            select(CompanyScan)
            .where(
                CompanyScan.company_id == primary.id,
                CompanyScan.scan_id == scan_id,
            )
            .limit(1)
        )
        cs = (await session.execute(stmt)).scalar_one_or_none()
        return primary, cs

    if primary_name is not None and primary_name.strip():
        scoped_scan_id, primary_known = await _resolve_primary_scan_id(
            session, primary_name
        )
        if not primary_known:
            # Unknown primary name — treat as no data rather than
            # silently falling back to the global latest.
            return primary, None
        if scoped_scan_id is None:
            return primary, None
        stmt = (
            select(CompanyScan)
            .where(
                CompanyScan.company_id == primary.id,
                CompanyScan.scan_id == scoped_scan_id,
            )
            .limit(1)
        )
        cs = (await session.execute(stmt)).scalar_one_or_none()
        return primary, cs

    return primary, await get_latest_company_scan(session, primary.id)


@router.get("/summary/{company}")
async def get_summary(
    company: str,
    scan_id: int | None = Query(default=None),
    primary: str | None = Query(
        default=None,
        description=(
            "When set, scope the summary to the latest Scan where the "
            "named primary was scanned. Used by peer-view on the "
            "dashboard so e.g. /summary/TSMC?primary=Tesla returns no "
            "data until Tesla itself has been scanned."
        ),
    ),
    session: AsyncSession = Depends(get_session),
):
    primary_co, latest = await _load_latest(
        session, company, scan_id=scan_id, primary_name=primary
    )
    if latest is None:
        return {
            "company_name": primary_co.name,
            "ticker": primary_co.ticker,
            "news_summary": ["", "", ""],
            "opportunity": None,
            "risk": None,
            "has_data": False,
        }
    # P1.2: prefer the persisted summary_cards if materialized.
    # R7 fix (v0.10.2): an "effectively empty" summary_cards (all empty
    # strings + null opportunity/risk) means a prior scan ran under the
    # old social-only filter and produced no cards. Treat it as missing
    # so the fallback path can re-derive (and pick up Scan.narratives).
    async def _top_news_for(scan_id: int, company_id: int) -> list[dict]:
        rows = (await session.execute(
            select(NewsItem)
            .where(
                NewsItem.company_id == company_id,
                NewsItem.scan_id == scan_id,
                NewsItem.source_class.in_(("news", "analyst")),
            )
            .order_by(desc(NewsItem.importance_score))
            .limit(5)
        )).scalars().all()
        return [
            {
                "headline": r.headline,
                "url": r.url,
                "source": r.source or "",
                "age_label": _age_from_published(r.published_at),
                "direction": r.direction or "neutral",
            }
            for r in rows
        ]

    cards = latest.summary_cards
    if cards and isinstance(cards, dict):
        empty_news = not any((cards.get("news_summary") or []))
        if cards.get("opportunity") or cards.get("risk") or not empty_news:
            return {
                **cards,
                "has_data": True,
                "top_news": await _top_news_for(latest.scan_id, primary_co.id),
            }
    # Fallback: live computation (also used for companies whose materializer
    # hasn't been run yet).
    #
    # R7 fix (v0.10.2): the old P0.3 social-only filter was dropping every
    # signal for primaries whose extraction only produced 'social' lens
    # entries (now common after R3/R6 with deep Reddit+X data feeding the
    # analyst). Drop the filter — SOCIAL signals are now real signal, not
    # 160-char SERP noise.
    summary = build_summary(
        company_name=primary_co.name,
        ticker=primary_co.ticker,
        extracted_signals=list(latest.extracted_signals or []),
    )

    # R7 fix (v0.10.2): if narrative_agent persisted opportunity/risk text on
    # the Scan row, prefer those over the auto-derived headlines. The agent
    # writes richer hook + narrative + why_it_matters than the signal
    # headline alone provides.
    parent_scan = (
        await session.execute(select(Scan).where(Scan.id == latest.scan_id))
    ).scalar_one_or_none()
    narratives = (parent_scan.narratives if parent_scan else None) or {}
    narrative = narratives.get(primary_co.name) if isinstance(narratives, dict) else None
    if isinstance(narrative, dict):
        opp = narrative.get("opportunity")
        if isinstance(opp, dict):
            # Return the narrative format directly so isNarrativeCard() activates
            # the rich card UI (hook + paragraph + why_it_matters) — not the
            # compact legacy signal-type card.
            summary["opportunity"] = {
                "hook": opp.get("hook") or "",
                "narrative": opp.get("narrative") or "",
                "why_it_matters": opp.get("why_it_matters") or "",
                "source_urls": opp.get("source_urls") or [],
            }
        rsk = narrative.get("risk")
        if isinstance(rsk, dict):
            summary["risk"] = {
                "hook": rsk.get("hook") or "",
                "narrative": rsk.get("narrative") or "",
                "why_it_matters": rsk.get("why_it_matters") or "",
                "source_urls": rsk.get("source_urls") or [],
            }
        # News summary: if narrative_agent provided supporting headlines or
        # a top-line hook, surface them when the signal-derived list is empty.
        if not any(summary.get("news_summary") or []):
            hooks = []
            for k in ("opportunity", "risk"):
                section = narrative.get(k)
                if isinstance(section, dict) and section.get("hook"):
                    hooks.append(section["hook"])
            while len(hooks) < 3:
                hooks.append("")
            summary["news_summary"] = hooks[:3]

    return {
        **summary,
        "has_data": True,
        "top_news": await _top_news_for(latest.scan_id, primary_co.id),
    }


@router.get("/news/{company}")
async def get_news(
    company: str,
    limit: int = Query(default=10, ge=1, le=500),
    direction: str | None = Query(default=None, pattern="^(positive|negative|neutral)$"),
    lens: str | None = None,
    classes: str | None = Query(
        default=None,
        description="Comma-separated source_class filter (news,analyst,filing,social,jobs,other). Default: news,analyst,filing.",
    ),
    scan_id: int | None = Query(default=None),
    primary: str | None = Query(
        default=None,
        description=(
            "When set, scope news to the latest Scan where the named "
            "primary was scanned. Used by peer-view on the dashboard."
        ),
    ),
    max_age_days: int = Query(default=30, ge=0, le=365),
    session: AsyncSession = Depends(get_session),
):
    primary_co, latest = await _load_latest(
        session, company, scan_id=scan_id, primary_name=primary
    )
    if latest is None:
        return {
            "company_name": primary_co.name,
            "ticker": primary_co.ticker,
            "items": [],
            "has_data": False,
        }

    # Trust the lens: if the SERP query landed in this lens at scrape
    # time, the result belongs to this lens regardless of what
    # source_class the hardcoded host map assigned. Only filter by
    # source_class when the caller explicitly asks (?classes=...).
    class_filter: tuple[str, ...] | None = (
        _parse_classes(classes) if classes is not None else None
    )

    # P1.2: read persisted news_items when available; P2.1: scope to scan_id
    # when caller asked for a specific historical snapshot.
    # Phase 22.1: default to the latest scan only and apply a hard age
    # cutoff so stale rows from prior scans never bleed into the live view.
    # Peer-view: when ?primary= is set, scope news to that primary's
    # latest scan so e.g. /news/TSMC?primary=Tesla returns empty until
    # Tesla itself has been scanned.
    stmt = (
        select(NewsItem)
        .where(NewsItem.company_id == primary_co.id)
        .order_by(desc(NewsItem.importance_score))
        .limit(limit)
    )
    if class_filter:
        stmt = stmt.where(NewsItem.source_class.in_(class_filter))
    if scan_id is not None:
        stmt = stmt.where(NewsItem.scan_id == scan_id)
    elif primary is not None and primary.strip():
        scoped_scan_id, primary_known = await _resolve_primary_scan_id(
            session, primary
        )
        if not primary_known or scoped_scan_id is None:
            # Unknown primary or primary has no scan — no news yet.
            return {
                "company_name": primary_co.name,
                "ticker": primary_co.ticker,
                "items": [],
                "has_data": False,
            }
        stmt = stmt.where(NewsItem.scan_id == scoped_scan_id)
    else:
        latest_scan_id = (await session.execute(
            select(Scan.id)
            .where(Scan.primary_id == primary_co.id)
            .order_by(desc(Scan.started_at))
            .limit(1)
        )).scalar_one_or_none()
        if latest_scan_id is not None:
            stmt = stmt.where(NewsItem.scan_id == latest_scan_id)
    if max_age_days > 0:
        cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
        # Show items that are either undated (pass-through, recency score=0.5)
        # or dated and within the window. Strict NOT NULL would silently hide
        # items created before trafilatura date extraction was deployed.
        stmt = stmt.where(
            or_(
                NewsItem.published_at.is_(None),
                NewsItem.published_at >= cutoff,
            )
        )
    if direction is not None:
        stmt = stmt.where(NewsItem.direction == direction)
    if lens is not None:
        # Tolerate both canonical ("news") and enum-repr ("lensid.news")
        # values that earlier scans wrote into the column.
        stmt = stmt.where(
            or_(
                NewsItem.lens_id == lens,
                NewsItem.lens_id == f"lensid.{lens}",
            )
        )

    rows = (await session.execute(stmt)).scalars().all()

    if rows:
        items = [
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
    else:
        # Run rank_news off the event loop (CPU-bound) and cache by scan so that
        # 5 simultaneous lens prefetch calls only process raw_results once.
        cache_key = f"{primary_co.id}:{getattr(latest, 'scan_id', 'x')}"
        loop = asyncio.get_event_loop()
        all_items = await loop.run_in_executor(
            _news_executor,
            lambda: _cached_rank_news(
                cache_key,
                raw_results=latest.raw_results or [],
                extracted_signals=latest.extracted_signals or [],
                limit=500,
                company_name=primary_co.name,
            ),
        )
        # Filter in Python (cheap) rather than re-running rank_news per lens.
        # Lens match uses normalise_lens_id (imported at module top) so legacy
        # 'lensid.news' values match the canonical 'news' the caller asked for.
        target_lens = lens.lower() if lens else None
        items = [
            it for it in all_items
            if (direction is None or it.get("direction") == direction)
            and (target_lens is None or normalise_lens_id(it.get("lens_id")) == target_lens)
            and (class_filter is None or it.get("source_class") in class_filter)
        ][:limit]

    return {
        "company_name": primary_co.name,
        "ticker": primary_co.ticker,
        "items": items,
        "has_data": True,
        "applied_class_filter": list(class_filter) if class_filter else [],
    }


def _age_from_published(published_at):
    """Lightweight age formatter — duplicated tiny helper to avoid circular imports."""
    from datetime import datetime, timezone

    if published_at is None:
        return "—"
    now = datetime.now(timezone.utc)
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
    weeks = days // 7
    if weeks < 5:
        return f"{weeks}w ago"
    months = days // 30
    if months < 12:
        return f"{months}mo ago"
    return f"{days // 365}y ago"


@router.get("/news/{company}/counts")
async def get_news_counts(
    company: str,
    scan_id: int | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
):
    """F9: per-source_class and per-lens counts so NewsTable tabs can display item counts."""
    primary, latest = await _load_latest(session, company, scan_id=scan_id)
    counts: dict[str, int] = {
        "news": 0, "analyst": 0, "filing": 0,
        "social": 0, "jobs": 0, "other": 0,
    }
    if latest is None:
        return {**counts, "total": 0, "by_lens": {"social": 0, "news": 0, "industry": 0, "fundamentals": 0, "context": 0}}

    # Scope to the same scan that get_news() uses so counts match item lists.
    # get_news() resolves scan_id via Scan.primary_id (the latest scan where
    # the company was the PRIMARY), not via CompanyScan.scan_id (which may be
    # a peer scan with 0 news items for this company).
    if scan_id is not None:
        effective_scan_id = scan_id
    else:
        effective_scan_id = (await session.execute(
            select(Scan.id)
            .where(Scan.primary_id == primary.id)
            .order_by(desc(Scan.started_at))
            .limit(1)
        )).scalar_one_or_none() or latest.scan_id
    base_where = [
        NewsItem.company_id == primary.id,
        NewsItem.scan_id == effective_scan_id,
    ]

    # Source-class counts (legacy, kept for backward compat).
    cls_rows = (await session.execute(
        select(NewsItem.source_class, func.count(NewsItem.id))
        .where(*base_where)
        .group_by(NewsItem.source_class)
    )).all()
    for cls, n in cls_rows:
        if cls in counts:
            counts[cls] = int(n or 0)
    counts["total"] = sum(counts.values())

    # Lens counts (canonical 5-lens taxonomy).
    _LEGACY_LENS_MAP = {
        "social": "social", "sentiment": "news", "insider": "news", "news": "news",
        "technical": "industry", "pricing": "industry", "competitive": "industry", "industry": "industry",
        "financial": "fundamentals", "fundamentals": "fundamentals",
        "macro": "context", "workforce": "context", "context": "context",
    }
    lens_counts: dict[str, int] = {"social": 0, "news": 0, "industry": 0, "fundamentals": 0, "context": 0}
    lens_rows = (await session.execute(
        select(NewsItem.lens_id, func.count(NewsItem.id))
        .where(*base_where)
        .group_by(NewsItem.lens_id)
    )).all()
    for lens_id, n in lens_rows:
        key = (lens_id or "").lower().removeprefix("lensid.")
        canonical = _LEGACY_LENS_MAP.get(key)
        if canonical and canonical in lens_counts:
            lens_counts[canonical] += int(n or 0)

    counts["by_lens"] = lens_counts

    # Supplement any per-lens zero counts from rank_news(raw_results). This handles
    # the common case where e.g. social items were never written to the DB (came via
    # Dataset API before persistence was fixed) but ARE shown in the Social tab via
    # the get_news() fallback path. We only run the fallback when at least one lens
    # is missing, then use it to fill individual zeros rather than replacing all counts.
    if any(v == 0 for v in lens_counts.values()) and latest is not None:
        from app.services.news_ranker import rank_news as _rank_news
        fallback = _rank_news(
            raw_results=latest.raw_results or [],
            extracted_signals=latest.extracted_signals or [],
            limit=500,
            company_name=primary.name,
        )
        fb_lens: dict[str, int] = {k: 0 for k in lens_counts}
        for it in fallback:
            lens = _LEGACY_LENS_MAP.get((it.get("lens_id") or "").lower())
            if lens and lens in fb_lens:
                fb_lens[lens] += 1
        # Only fill in lenses that the DB returned 0 for — don't overwrite real DB counts.
        for lens, fb_count in fb_lens.items():
            if lens_counts.get(lens, 0) == 0 and fb_count > 0:
                lens_counts[lens] = fb_count
        counts["by_lens"] = lens_counts

    return counts


@router.get("/signal_first_seen/{ticker}")
async def get_signal_first_seen(
    ticker: str, session: AsyncSession = Depends(get_session)
):
    """F12: list signal first-seen events for chart markers."""
    primary = await find_company_by_name_or_alias(session, ticker)
    if primary is None:
        raise HTTPException(status_code=404, detail=f"Company not found: {ticker}")
    stmt = (
        select(
            SignalHistory.signal_id,
            SignalHistory.first_seen_at,
            SignalHistory.direction,
            SignalHistory.headline,
        )
        .where(SignalHistory.company_id == primary.id)
        .order_by(SignalHistory.first_seen_at.asc())
    )
    rows = (await session.execute(stmt)).all()
    return [
        {
            "signal_id": r[0],
            "first_seen_at": r[1].isoformat() if r[1] else None,
            "direction": r[2] or "neutral",
            "headline": r[3] or "",
        }
        for r in rows
    ]


# ---------------------------------------------------------------------------
# J3: pre-materialized dashboard snapshot + scan_calendar.
# ---------------------------------------------------------------------------


@router.get("/dashboard/{company}")
async def get_dashboard(
    company: str,
    date: str | None = Query(default=None, description="YYYY-MM-DD"),
    scan_id: int | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
):
    """One fast read of a prebuilt DashboardSnapshot payload.

    Resolution order: explicit scan_id > date > latest by scan_date desc.
    When the requested snapshot is missing but a Scan exists, returns
    fallback=true so the frontend can degrade to legacy endpoints.
    """
    primary = await find_company_by_name_or_alias(session, company)
    if primary is None:
        raise HTTPException(status_code=404, detail=f"Company not found: {company}")

    stmt = select(DashboardSnapshot).where(
        DashboardSnapshot.company_id == primary.id
    )
    parsed_date: date_cls | None = None
    if date is not None:
        try:
            parsed_date = date_cls.fromisoformat(date)
        except ValueError:
            raise HTTPException(status_code=400, detail="date must be YYYY-MM-DD")

    if scan_id is not None:
        stmt = stmt.where(DashboardSnapshot.scan_id == scan_id)
    elif parsed_date is not None:
        # Multiple scans on the same date are possible (manual + cron, or two
        # cron fires). Pick the most recently built so the dashboard reflects
        # the latest data, not whichever row Postgres happens to return first.
        stmt = stmt.where(DashboardSnapshot.scan_date == parsed_date).order_by(
            desc(DashboardSnapshot.built_at)
        )
    else:
        stmt = stmt.order_by(
            desc(DashboardSnapshot.scan_date), desc(DashboardSnapshot.built_at)
        )

    snap = (await session.execute(stmt.limit(1))).scalar_one_or_none()
    if snap is not None:
        return {
            "snapshot": {
                "id": snap.id,
                "scan_id": snap.scan_id,
                "scan_date": snap.scan_date.isoformat(),
                "built_at": snap.built_at.isoformat() if snap.built_at else None,
                "schema_version": (snap.payload or {}).get("schema_version", 1),
            },
            "fallback": False,
            **(snap.payload or {}),
        }

    # No snapshot. Check if a Scan exists so we can hint the frontend.
    scan_q = select(Scan).where(Scan.primary_id == primary.id)
    if scan_id is not None:
        scan_q = scan_q.where(Scan.id == scan_id)
    elif parsed_date is not None:
        scan_q = scan_q.where(func.date(Scan.completed_at) == parsed_date)
    scan_q = scan_q.order_by(desc(Scan.completed_at)).limit(1)
    scan_row = (await session.execute(scan_q)).scalar_one_or_none()

    if scan_row is None:
        return {
            "snapshot": None,
            "fallback": True,
            "scan_id": None,
            "message": "No completed scan for this company / date.",
        }

    # Scan exists but snapshot is not ready yet — the scan pipeline builds it
    # in _tail() after completion. Return fallback immediately so the frontend
    # renders from individual API calls (~1-2s) while the snapshot is built.
    # The next page load (or auto-poll) will find the snapshot ready.
    return {
        "snapshot": None,
        "fallback": True,
        "scan_id": scan_row.id,
        "primary": {"name": primary.name, "ticker": primary.ticker, "sector": primary.sector},
        "message": "Snapshot building — dashboard will auto-update when ready.",
    }


@router.get("/scan_calendar/{company}")
async def get_scan_calendar(
    company: str, session: AsyncSession = Depends(get_session)
):
    """List the completed-scan dates for a company. Powers the DatePicker."""
    primary = await find_company_by_name_or_alias(session, company)
    if primary is None:
        raise HTTPException(status_code=404, detail=f"Company not found: {company}")
    rows = (
        await session.execute(
            text(
                """
                SELECT scan_date, scan_id, status, intensity
                FROM scan_calendar
                WHERE company_id = :cid
                ORDER BY scan_date DESC
                """
            ),
            {"cid": primary.id},
        )
    ).all()
    return {
        "company_name": primary.name,
        "dates": [
            {
                "scan_date": r[0].isoformat(),
                "scan_id": r[1],
                "status": r[2],
                "intensity": r[3],
            }
            for r in rows
        ],
    }


@router.get("/sentiment/{company}")
async def get_sentiment(
    company: str, session: AsyncSession = Depends(get_session)
):
    """Sentiment Pulse: aggregate volume + tone from social class items."""
    primary, latest = await _load_latest(session, company)
    if latest is None:
        return {
            "company_name": primary.name,
            "ticker": primary.ticker,
            "volume_30d": [],
            "tone": {"bullish": 0, "bearish": 0, "neutral": 0},
            "viral_threads": [],
            "total_social_items": 0,
            "has_data": False,
        }
    pulse = aggregate_sentiment(
        raw_results=latest.raw_results or [],
        extracted_signals=latest.extracted_signals or [],
    )
    return {
        "company_name": primary.name,
        "ticker": primary.ticker,
        **pulse,
        "has_data": True,
    }
