"""GET /api/directory — universal ticker search (SEC EDGAR mirror)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_session
from app.db.models import Directory

router = APIRouter(prefix="/api", tags=["directory"])


@router.get("/directory")
async def search_directory(
    q: str = Query(default="", description="Substring across ticker + name"),
    curated_only: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
):
    norm = q.strip()
    stmt = select(Directory)
    if curated_only:
        stmt = stmt.where(Directory.is_curated == True)  # noqa: E712
    if norm:
        like = f"%{norm.lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(Directory.ticker).like(like),
                func.lower(Directory.name).like(like),
            )
        )
    # Exact-ticker matches first, then curated, then name-length proxy.
    if norm:
        stmt = stmt.order_by(
            (func.lower(Directory.ticker) == norm.lower()).desc(),
            desc(Directory.is_curated),
            func.length(Directory.name).asc(),
        )
    else:
        stmt = stmt.order_by(desc(Directory.is_curated), Directory.ticker.asc())
    stmt = stmt.limit(limit)

    rows = (await session.execute(stmt)).scalars().all()
    return {
        "query": norm,
        "count": len(rows),
        "items": [
            {
                "ticker": r.ticker,
                "name": r.name,
                "cik": r.cik,
                "is_curated": r.is_curated,
                "source": r.source,
            }
            for r in rows
        ],
    }
