"""GET /api/summary, /api/news, /api/sentiment for a single company."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_session
from app.db.models import CompanyScan, NewsItem, SignalHistory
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
from app.services.summary_builder import build_summary

router = APIRouter(prefix="/api", tags=["dashboard"])


# Comma-separated source_class values the user can request.
_VALID_CLASSES = {"news", "analyst", "filing", "social", "jobs", "other"}


def _parse_classes(class_csv: str | None) -> tuple[str, ...] | None:
    if not class_csv:
        return None
    parts = [p.strip().lower() for p in class_csv.split(",") if p.strip()]
    return tuple(p for p in parts if p in _VALID_CLASSES) or None


async def _load_latest(session: AsyncSession, company: str, scan_id: int | None = None):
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
    return primary, await get_latest_company_scan(session, primary.id)


@router.get("/summary/{company}")
async def get_summary(
    company: str,
    scan_id: int | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
):
    primary, latest = await _load_latest(session, company, scan_id=scan_id)
    if latest is None:
        return {
            "company_name": primary.name,
            "ticker": primary.ticker,
            "news_summary": ["", "", ""],
            "opportunity": None,
            "risk": None,
            "has_data": False,
        }
    # P1.2: prefer the persisted summary_cards if materialized.
    if latest.summary_cards:
        return {**latest.summary_cards, "has_data": True}
    # Fallback: live computation (also used for companies whose materializer
    # hasn't been run yet). P0.3: facts-only inputs.
    fact_signals = [
        s for s in (latest.extracted_signals or [])
        if (s.get("lens_id") or "").lower() != "social"
    ]
    summary = build_summary(
        company_name=primary.name,
        ticker=primary.ticker,
        extracted_signals=fact_signals,
    )
    return {**summary, "has_data": True}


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
    session: AsyncSession = Depends(get_session),
):
    primary, latest = await _load_latest(session, company, scan_id=scan_id)
    if latest is None:
        return {
            "company_name": primary.name,
            "ticker": primary.ticker,
            "items": [],
            "has_data": False,
        }

    class_filter = _parse_classes(classes) or FACT_CLASSES

    # P1.2: read persisted news_items when available; P2.1: scope to scan_id
    # when caller asked for a specific historical snapshot.
    stmt = (
        select(NewsItem)
        .where(
            NewsItem.company_id == primary.id,
            NewsItem.source_class.in_(class_filter),
        )
        .order_by(desc(NewsItem.importance_score))
        .limit(limit)
    )
    if scan_id is not None:
        stmt = stmt.where(NewsItem.scan_id == scan_id)
    if direction is not None:
        stmt = stmt.where(NewsItem.direction == direction)
    if lens is not None:
        stmt = stmt.where(NewsItem.lens_id == lens)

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
                "lens_id": r.lens_id or "unknown",
                "importance_score": r.importance_score or 0.0,
            }
            for r in rows
        ]
    else:
        items = rank_news(
            raw_results=latest.raw_results or [],
            extracted_signals=latest.extracted_signals or [],
            limit=limit,
            direction_filter=direction,
            lens_filter=lens,
            class_filter=class_filter,
        )

    return {
        "company_name": primary.name,
        "ticker": primary.ticker,
        "items": items,
        "has_data": True,
        "applied_class_filter": list(class_filter),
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
    """F9: per-source_class counts so NewsTable tabs can display item counts."""
    primary, latest = await _load_latest(session, company, scan_id=scan_id)
    counts: dict[str, int] = {
        "news": 0, "analyst": 0, "filing": 0,
        "social": 0, "jobs": 0, "other": 0,
    }
    if latest is None:
        return {**counts, "total": 0}

    stmt = (
        select(NewsItem.source_class, func.count(NewsItem.id))
        .where(NewsItem.company_id == primary.id)
        .group_by(NewsItem.source_class)
    )
    if scan_id is not None:
        stmt = stmt.where(NewsItem.scan_id == scan_id)
    rows = (await session.execute(stmt)).all()
    for cls, n in rows:
        if cls in counts:
            counts[cls] = int(n or 0)
    counts["total"] = sum(counts.values())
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
