"""GET /api/summary, /api/news, /api/sentiment for a single company."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_session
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


async def _load_latest(session: AsyncSession, company: str):
    primary = await find_company_by_name_or_alias(session, company)
    if not primary:
        raise HTTPException(status_code=404, detail=f"Company not found: {company}")
    latest = await get_latest_company_scan(session, primary.id)
    return primary, latest


@router.get("/summary/{company}")
async def get_summary(
    company: str, session: AsyncSession = Depends(get_session)
):
    primary, latest = await _load_latest(session, company)
    if latest is None:
        return {
            "company_name": primary.name,
            "ticker": primary.ticker,
            "news_summary": ["", "", ""],
            "opportunity": None,
            "risk": None,
            "has_data": False,
        }
    # P0.3: summary cards should be driven by fact-class signals only.
    # The "social" lens reflects crowd chatter, not factual evidence — exclude.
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
    limit: int = Query(default=10, ge=1, le=50),
    direction: str | None = Query(default=None, pattern="^(positive|negative|neutral)$"),
    lens: str | None = None,
    classes: str | None = Query(
        default=None,
        description="Comma-separated source_class filter (news,analyst,filing,social,jobs,other). Default: news,analyst,filing.",
    ),
    session: AsyncSession = Depends(get_session),
):
    primary, latest = await _load_latest(session, company)
    if latest is None:
        return {
            "company_name": primary.name,
            "ticker": primary.ticker,
            "items": [],
            "has_data": False,
        }

    class_filter = _parse_classes(classes) or FACT_CLASSES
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
