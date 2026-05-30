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
from app.db.models import Company, CompanyScan, DashboardSnapshot, NewsItem, Scan, ScheduleConfig, SignalHistory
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


@router.post("/company/{name}/rebuild-snapshot", dependencies=[Depends(_require_admin)])
async def rebuild_snapshot(
    name: str,
    session: AsyncSession = Depends(get_session),
):
    """Rebuild the dashboard snapshot for a company from existing scan data.

    No re-scan required — reprocesses the latest completed scan and regenerates
    the snapshot JSONB (including peer_data, intelligence, evidence, etc.).
    Returns immediately with the new snapshot's built_at timestamp.
    """
    from app.db.repositories import find_company_by_name_or_alias
    from app.db.models import Scan
    from app.services.dashboard_snapshot import build_dashboard_snapshot
    from sqlalchemy import desc

    company = await find_company_by_name_or_alias(session, name)
    if not company:
        raise HTTPException(status_code=404, detail=f"Company not found: {name}")

    latest_scan = (await session.execute(
        select(Scan)
        .where(Scan.primary_id == company.id, Scan.status == "completed")
        .order_by(desc(Scan.completed_at))
        .limit(1)
    )).scalar_one_or_none()

    if not latest_scan:
        raise HTTPException(status_code=404, detail=f"No completed scan found for {name}")

    snap = await build_dashboard_snapshot(
        session, scan_id=latest_scan.id, primary_id=company.id
    )
    return {
        "company": name,
        "scan_id": latest_scan.id,
        "built_at": snap.built_at.isoformat() if snap.built_at else None,
        "ok": True,
    }


@router.get("/scan/{scan_id}/health", dependencies=[Depends(_require_admin)])
async def get_scan_health(
    scan_id: int,
    session: AsyncSession = Depends(get_session),
):
    """Audit a scan's data quality across all pipeline phases.

    Returns per-company counts for raw_results, signals, news_items,
    signal_history, and a list of companies that have issues (zero counts).
    """
    from sqlalchemy import func, text as _text

    scan = (
        await session.execute(select(Scan).where(Scan.id == scan_id))
    ).scalar_one_or_none()
    if scan is None:
        raise HTTPException(404, detail=f"Scan not found: {scan_id}")

    primary = (
        await session.execute(select(Company).where(Company.id == scan.primary_id))
    ).scalar_one_or_none()

    # Load all CompanyScans for this scan.
    cs_rows = (
        await session.execute(
            select(CompanyScan, Company)
            .join(Company, Company.id == CompanyScan.company_id)
            .where(CompanyScan.scan_id == scan_id)
        )
    ).all()

    # Count NewsItem rows per company for this scan.
    ni_counts_rows = (
        await session.execute(
            select(NewsItem.company_id, func.count(NewsItem.id))
            .where(NewsItem.scan_id == scan_id)
            .group_by(NewsItem.company_id)
        )
    ).all()
    ni_counts = {r[0]: int(r[1]) for r in ni_counts_rows}

    # Count SignalHistory rows per company for this scan.
    sh_counts_rows = (
        await session.execute(
            select(SignalHistory.company_id, func.count(SignalHistory.signal_id))
            .where(SignalHistory.scan_id == scan_id)
            .group_by(SignalHistory.company_id)
        )
    ).all()
    sh_counts = {r[0]: int(r[1]) for r in sh_counts_rows}

    # Check snapshot exists.
    snap_exists = (
        await session.execute(
            select(DashboardSnapshot.id).where(DashboardSnapshot.scan_id == scan_id).limit(1)
        )
    ).scalar_one_or_none() is not None

    companies = []
    issues = []
    for cs, co in cs_rows:
        raw_count = len(cs.raw_results or [])
        raw_non_empty = sum(
            1 for r in (cs.raw_results or [])
            if r.get("raw_content")
        )
        signals = len(cs.extracted_signals or [])
        news_items = ni_counts.get(co.id, 0)
        sig_hist = sh_counts.get(co.id, 0)
        sc = cs.summary_cards or {}
        summary_ok = bool(sc.get("opportunity") or sc.get("risk") or any(sc.get("news_summary") or []))
        role = "primary" if co.id == scan.primary_id else "peer"

        entry = {
            "name": co.name,
            "ticker": co.ticker,
            "role": role,
            "raw_results_count": raw_count,
            "raw_content_non_empty": raw_non_empty,
            "signals_count": signals,
            "news_items_count": news_items,
            "signal_history_count": sig_hist,
            "summary_cards_ok": summary_ok,
        }
        companies.append(entry)

        item_issues = []
        if raw_count == 0:
            item_issues.append("no raw_results")
        if signals == 0:
            item_issues.append("0 signals")
        if news_items == 0:
            item_issues.append("0 news_items")
        if not summary_ok:
            item_issues.append("empty summary_cards")
        if item_issues:
            issues.append(f"{co.name}: {', '.join(item_issues)}")

    # Sort: primary first, then by name.
    companies.sort(key=lambda c: (0 if c["role"] == "primary" else 1, c["name"]))

    return {
        "scan_id": scan_id,
        "primary": primary.name if primary else None,
        "status": scan.status,
        "snapshot_ok": snap_exists,
        "companies_count": len(companies),
        "issues_count": len(issues),
        "issues": issues,
        "companies": companies,
    }
