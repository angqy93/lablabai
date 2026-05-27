"""GET /api/companies — list known companies + scan metadata."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_session
from app.db.repositories import list_companies_with_latest_scan

router = APIRouter(prefix="/api", tags=["companies"])


@router.get("/companies")
async def get_companies(session: AsyncSession = Depends(get_session)):
    rows = await list_companies_with_latest_scan(session)
    return {"companies": rows}
