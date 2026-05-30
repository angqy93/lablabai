"""K2: GET /api/watchlist — companies Peter has opted into (cron_enabled).

Demo context: no auth. The single global cron_enabled set is treated as
Peter's view. Each entry carries everything the watchlist UI needs:
  - last scan timestamp + status
  - scanned_today_utc flag (drives the tick mark)
  - total scan count
  - next cron run + frequency (drives the dual-tz time display)
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.engine import get_session
from app.db.models import Company, Scan, ScheduleConfig
from app.db.repositories import (
    find_company_by_name_or_alias,
    upsert_schedule_config,
)


_LIMIT_MESSAGE = (
    "We have limited API capacity for this demo so the watchlist is "
    "capped at {n} companies. Remove a company or try again later."
)
_REMOVE_DISABLED_MESSAGE = (
    "We have limited API capacity for this demo so removing companies "
    "from the watchlist is disabled."
)

router = APIRouter(prefix="/api/watchlist", tags=["watchlist"])


@router.get("")
async def list_watchlist(session: AsyncSession = Depends(get_session)):
    """Return one entry per cron-enabled company, freshest first."""
    today_utc_start = datetime.now(timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    # All cron-enabled companies in one shot.
    companies = (
        await session.execute(
            select(Company).where(Company.cron_enabled.is_(True))
        )
    ).scalars().all()
    if not companies:
        return []

    primary_ids = [c.id for c in companies]

    # Latest Scan per primary (any status — running scans should show too).
    latest_subq = (
        select(
            Scan.primary_id,
            func.max(Scan.started_at).label("latest_started"),
        )
        .where(Scan.primary_id.in_(primary_ids))
        .group_by(Scan.primary_id)
        .subquery()
    )
    latest_scan_stmt = (
        select(Scan)
        .join(
            latest_subq,
            (Scan.primary_id == latest_subq.c.primary_id)
            & (Scan.started_at == latest_subq.c.latest_started),
        )
    )
    latest_scans = {
        s.primary_id: s
        for s in (await session.execute(latest_scan_stmt)).scalars().all()
    }

    # Total scan count per primary.
    count_stmt = (
        select(Scan.primary_id, func.count())
        .where(Scan.primary_id.in_(primary_ids))
        .group_by(Scan.primary_id)
    )
    scan_counts = {pid: int(n) for pid, n in (await session.execute(count_stmt)).all()}

    # Schedule configs.
    schedule_stmt = select(ScheduleConfig).where(
        ScheduleConfig.primary_id.in_(primary_ids)
    )
    schedules = {
        s.primary_id: s
        for s in (await session.execute(schedule_stmt)).scalars().all()
    }

    out: list[dict] = []
    for c in companies:
        scan = latest_scans.get(c.id)
        sched = schedules.get(c.id)
        scanned_today = bool(
            scan and scan.started_at and scan.started_at >= today_utc_start
        )
        out.append({
            "name": c.name,
            "ticker": c.ticker,
            "sector": c.sector,
            "last_scan_at": scan.started_at.isoformat() if scan and scan.started_at else None,
            "last_scan_completed_at": (
                scan.completed_at.isoformat()
                if scan and scan.completed_at else None
            ),
            "last_scan_status": scan.status if scan else None,
            "scanned_today_utc": scanned_today,
            "scan_count": scan_counts.get(c.id, 0),
            "next_run_at_utc": (
                sched.next_run_at.isoformat()
                if sched and sched.next_run_at else None
            ),
            "frequency_hours": sched.frequency_hours if sched else 24,
            "schedule_enabled": sched.enabled if sched else False,
            "scheduled_hour_utc": (
                sched.scheduled_hour_utc if sched else None
            ),
            "scheduled_minute_utc": (
                sched.scheduled_minute_utc if sched else None
            ),
        })

    # Sort: scanned_today desc, then last_scan_at desc, then name asc.
    out.sort(
        key=lambda r: (
            0 if r["scanned_today_utc"] else 1,
            r["last_scan_at"] or "",
            r["name"],
        )
    )
    # Reverse last_scan_at within each scanned_today bucket.
    out_sorted: list[dict] = []
    for bucket in (True, False):
        bucket_rows = [r for r in out if r["scanned_today_utc"] is bucket]
        bucket_rows.sort(key=lambda r: r["last_scan_at"] or "", reverse=True)
        out_sorted.extend(bucket_rows)
    return out_sorted


@router.post("/{company}/remove")
async def remove_from_watchlist(
    company: str, session: AsyncSession = Depends(get_session)
):
    """Flip cron_enabled=false + disable the ScheduleConfig. Idempotent.

    Demo-locked: when settings.allow_watchlist_remove is False (default),
    return 403 so casual visitors can't shrink the picker. Flip the env
    var to True to re-enable.
    """
    if not settings.allow_watchlist_remove:
        raise HTTPException(403, detail=_REMOVE_DISABLED_MESSAGE)
    primary = await find_company_by_name_or_alias(session, company)
    if primary is None:
        raise HTTPException(404, detail=f"Company not found: {company}")
    primary.cron_enabled = False
    session.add(primary)
    sched = (
        await session.execute(
            select(ScheduleConfig).where(ScheduleConfig.primary_id == primary.id)
        )
    ).scalar_one_or_none()
    if sched is not None:
        sched.enabled = False
        session.add(sched)
    await session.commit()
    return Response(status_code=204)


class ScheduleUpdate(BaseModel):
    """User-facing daily-cron clock setting from the ecosystem page."""

    hour_utc: int = Field(..., ge=0, le=23)
    minute_utc: int = Field(..., ge=0, le=59)
    enabled: bool = True


@router.put("/{company}/schedule")
async def set_schedule(
    company: str,
    body: ScheduleUpdate,
    session: AsyncSession = Depends(get_session),
):
    """Save a daily cron time for `company` in UTC.

    The cron worker will fire the next scan at HH:MM UTC. Also flips
    the company's cron_enabled flag so it shows up on the watchlist.
    No admin token required — this is the user-facing setting from
    the /ecosystem page.
    """
    primary = await find_company_by_name_or_alias(session, company)
    if primary is None:
        raise HTTPException(404, detail=f"Company not found: {company}")
    # Demo cap: block new additions when the watchlist is at the limit.
    # Editing an already-tracked company (cron_enabled already True) is
    # always allowed so users can still tweak their schedule.
    if not primary.cron_enabled:
        current_count = (
            await session.execute(
                select(func.count(Company.id)).where(Company.cron_enabled.is_(True))
            )
        ).scalar_one()
        if current_count >= settings.max_watchlist_size:
            raise HTTPException(
                409,
                detail=_LIMIT_MESSAGE.format(n=settings.max_watchlist_size),
            )
    primary.cron_enabled = True
    session.add(primary)
    sched = await upsert_schedule_config(
        session,
        primary_id=primary.id,
        scheduled_hour_utc=body.hour_utc,
        scheduled_minute_utc=body.minute_utc,
    )
    if not body.enabled:
        sched.enabled = False
        session.add(sched)
    await session.commit()
    return {
        "primary": primary.name,
        "scheduled_hour_utc": sched.scheduled_hour_utc,
        "scheduled_minute_utc": sched.scheduled_minute_utc,
        "enabled": sched.enabled,
        "next_run_at": sched.next_run_at.isoformat() if sched.next_run_at else None,
    }
