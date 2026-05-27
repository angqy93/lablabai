"""GET /api/quotes — batched Yahoo Finance quotes for a comma-separated ticker list."""

from __future__ import annotations

from fastapi import APIRouter, Query

from app.services.quotes import fetch_quotes

router = APIRouter(prefix="/api", tags=["quotes"])


@router.get("/quotes")
async def get_quotes(
    tickers: str = Query(..., description="Comma-separated tickers, e.g. NVDA,AMD,INTC"),
):
    parts = [t.strip() for t in tickers.split(",") if t.strip()]
    quotes = await fetch_quotes(parts)
    return {"quotes": quotes, "count": len(quotes)}
