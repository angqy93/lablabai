"""GET /api/summary/{company} and GET /api/news/{company}."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_session
from app.db.repositories import (
    find_company_by_name_or_alias,
    get_latest_company_scan,
)
from app.services.news_ranker import rank_news
from app.services.summary_builder import build_summary

router = APIRouter(prefix="/api", tags=["dashboard"])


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
    summary = build_summary(
        company_name=primary.name,
        ticker=primary.ticker,
        extracted_signals=latest.extracted_signals or [],
    )
    return {**summary, "has_data": True}


@router.get("/news/{company}")
async def get_news(
    company: str,
    limit: int = Query(default=10, ge=1, le=50),
    direction: str | None = Query(default=None, pattern="^(positive|negative|neutral)$"),
    lens: str | None = None,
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
    items = rank_news(
        raw_results=latest.raw_results or [],
        extracted_signals=latest.extracted_signals or [],
        limit=limit,
        direction_filter=direction,
        lens_filter=lens,
    )
    return {
        "company_name": primary.name,
        "ticker": primary.ticker,
        "items": items,
        "has_data": True,
    }
