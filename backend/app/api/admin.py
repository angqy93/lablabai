"""Admin endpoints for the platform cron + schedule management.

Authenticated by `X-Admin-Token: <ADMIN_TOKEN>` header.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.engine import get_session
from app.db.models import Company, CompanyScan, NewsItem, Scan, ScheduleConfig
from app.db.repositories import find_company_by_name_or_alias

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    if not settings.admin_token or x_admin_token != settings.admin_token:
        raise HTTPException(status_code=401, detail="Bad admin token")


@router.post("/scan/{primary}", dependencies=[Depends(_require_admin)])
async def trigger_scan(
    primary: str,
    background: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
):
    """Cron-triggered refresh: re-runs synthesis + narration + recommendations
    against the latest extracted signals (no new scraping). The full live
    /api/scan SSE pipeline is the other path; this one is for daily refreshes
    of the agent layer."""
    primary_co = await find_company_by_name_or_alias(session, primary)
    if primary_co is None:
        raise HTTPException(404, detail=f"Primary not found: {primary}")

    sc = (
        await session.execute(
            select(ScheduleConfig).where(ScheduleConfig.primary_id == primary_co.id)
        )
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if sc is not None:
        sc.last_run_at = now
        sc.next_run_at = now + timedelta(hours=sc.frequency_hours)
        sc.updated_at = now
        session.add(sc)
        await session.commit()

    async def _run():
        from scripts.materialize_views import main as materialize_main
        from scripts.narrate import main as narrate_main
        from scripts.recommend import main as recommend_main
        from scripts.synthesize_scan import main as synth_main

        await synth_main(primary_co.name)
        await materialize_main(None)
        await recommend_main(primary_co.name)
        await narrate_main(None)

    background.add_task(_run)
    return {
        "status": "scheduled",
        "primary": primary_co.name,
        "queued_at": now.isoformat(),
    }


@router.get("/schedule/{primary}", dependencies=[Depends(_require_admin)])
async def get_schedule(primary: str, session: AsyncSession = Depends(get_session)):
    co = await find_company_by_name_or_alias(session, primary)
    if co is None:
        raise HTTPException(404, detail=f"Primary not found: {primary}")
    sc = (
        await session.execute(
            select(ScheduleConfig).where(ScheduleConfig.primary_id == co.id)
        )
    ).scalar_one_or_none()
    if sc is None:
        return {
            "primary": co.name,
            "frequency_hours": None,
            "enabled": False,
            "last_run_at": None,
            "next_run_at": None,
        }
    return {
        "primary": co.name,
        "frequency_hours": sc.frequency_hours,
        "enabled": sc.enabled,
        "last_run_at": sc.last_run_at.isoformat() if sc.last_run_at else None,
        "next_run_at": sc.next_run_at.isoformat() if sc.next_run_at else None,
    }


@router.put("/schedule/{primary}", dependencies=[Depends(_require_admin)])
async def put_schedule(
    primary: str,
    frequency_hours: int = 24,
    enabled: bool = True,
    session: AsyncSession = Depends(get_session),
):
    if frequency_hours < 1:
        raise HTTPException(400, detail="frequency_hours must be >= 1")
    co = await find_company_by_name_or_alias(session, primary)
    if co is None:
        raise HTTPException(404, detail=f"Primary not found: {primary}")
    now = datetime.now(timezone.utc)
    sc = (
        await session.execute(
            select(ScheduleConfig).where(ScheduleConfig.primary_id == co.id)
        )
    ).scalar_one_or_none()
    if sc is None:
        sc = ScheduleConfig(
            primary_id=co.id,
            frequency_hours=frequency_hours,
            enabled=enabled,
            next_run_at=now + timedelta(hours=frequency_hours),
        )
        session.add(sc)
    else:
        sc.frequency_hours = frequency_hours
        sc.enabled = enabled
        sc.next_run_at = now + timedelta(hours=frequency_hours)
        sc.updated_at = now
        session.add(sc)
    await session.commit()
    return {
        "primary": co.name,
        "frequency_hours": sc.frequency_hours,
        "enabled": sc.enabled,
        "next_run_at": sc.next_run_at.isoformat() if sc.next_run_at else None,
    }


@router.post(
    "/company/{name}/wipe", dependencies=[Depends(_require_admin)]
)
async def wipe_company_history(
    name: str,
    keep_on_watchlist: bool = Query(
        default=False,
        description=(
            "When true, keep Company.cron_enabled and ScheduleConfig.enabled "
            "as-is so the company stays on the watchlist. Default false: a "
            "wiped company drops off the watchlist (same semantics as POST "
            "/api/watchlist/{name}/remove)."
        ),
    ),
    session: AsyncSession = Depends(get_session),
):
    """Delete a company's scan history without removing the company itself.

    Use case: a primary that was scanned and later abandoned, or a peer
    that accumulated orphan CompanyScan/NewsItem rows (those rows carry
    scan_id=NULL when the company appeared only as a peer, so the Scan
    cascade misses them and the dashboard keeps showing stale data).

    Deletes (in this order):
      1. Scan rows where primary_id == company.id
         (cascades CompanyScan/NewsItem/Bottleneck/CompanyExposure/
         DerivedExposure/DashboardSnapshot/Recommendation that
         reference those scans; SignalHistory.scan_id falls to NULL).
      2. Remaining CompanyScan rows where company_id == company.id
         (orphan peer rows whose scan_id was already NULL).
      3. Remaining NewsItem rows where company_id == company.id.
      4. Unless ?keep_on_watchlist=true: flip Company.cron_enabled=false
         and ScheduleConfig.enabled=false so the now-empty company
         doesn't linger on /api/watchlist.

    Preserves the Company row itself, the ScheduleConfig clock anchor
    (scheduled_hour_utc / scheduled_minute_utc — keeps the user's
    picked time so re-enabling the watchlist later still honours it),
    EcosystemEdge rows, and Catalyst rows. Returns a row-count summary
    plus the post-wipe watchlist state.
    """
    co = await find_company_by_name_or_alias(session, name)
    if co is None:
        raise HTTPException(404, detail=f"Company not found: {name}")

    scans_deleted = (
        await session.execute(delete(Scan).where(Scan.primary_id == co.id))
    ).rowcount or 0
    cs_deleted = (
        await session.execute(
            delete(CompanyScan).where(CompanyScan.company_id == co.id)
        )
    ).rowcount or 0
    news_deleted = (
        await session.execute(
            delete(NewsItem).where(NewsItem.company_id == co.id)
        )
    ).rowcount or 0

    # Watchlist cleanup. Mirrors POST /api/watchlist/{co}/remove so the
    # demo doesn't end up with a long row of "scanned this once 3 weeks
    # ago" entries on the watchlist after a series of wipes.
    if not keep_on_watchlist:
        co.cron_enabled = False
        session.add(co)
        sched = (
            await session.execute(
                select(ScheduleConfig).where(
                    ScheduleConfig.primary_id == co.id
                )
            )
        ).scalar_one_or_none()
        if sched is not None and sched.enabled:
            sched.enabled = False
            session.add(sched)

    await session.commit()
    return {
        "primary": co.name,
        "scans_deleted": scans_deleted,
        "company_scans_deleted": cs_deleted,
        "news_items_deleted": news_deleted,
        "cron_enabled": co.cron_enabled,
        "kept_on_watchlist": keep_on_watchlist,
    }
