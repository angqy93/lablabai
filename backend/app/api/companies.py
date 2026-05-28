"""GET /api/companies — list known companies + scan metadata."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_session
from app.db.repositories import list_companies_with_latest_scan

router = APIRouter(prefix="/api", tags=["companies"])


@router.get("/companies")
async def get_companies(session: AsyncSession = Depends(get_session)):
    rows = await list_companies_with_latest_scan(session)
    return {"companies": rows}


# H12 + J4: cheap endpoint that opens one Neon connection AND touches the
# companies + dashboard_snapshots tables so their page caches warm too.
# Frontend pings on landing + during long-running scans so the post-scan
# dashboard load doesn't hit 30-60s cold spin.
@router.get("/warmup")
async def warmup(session: AsyncSession = Depends(get_session)):
    await session.execute(text("SELECT 1"))
    await session.execute(text("SELECT 1 FROM companies LIMIT 1"))
    await session.execute(text("SELECT 1 FROM dashboard_snapshots LIMIT 1"))
    return {"ok": True}
