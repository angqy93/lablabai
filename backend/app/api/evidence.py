"""F14 Layer 1: GET /api/evidence/{scan_id}/{signal_id} — popover lazy load."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_session
from app.services.evidence_resolver import resolve_signal_evidence

router = APIRouter(prefix="/api", tags=["evidence"])


@router.get("/evidence/{scan_id}/{signal_id}")
async def get_evidence(
    scan_id: int,
    signal_id: str,
    session: AsyncSession = Depends(get_session),
):
    items = await resolve_signal_evidence(
        session, signal_ids=[signal_id], scan_id=scan_id
    )
    if not items:
        raise HTTPException(404, detail=f"No evidence for signal {signal_id}")
    return items[0]
