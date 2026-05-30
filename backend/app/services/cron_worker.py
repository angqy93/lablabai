"""K3: in-process asyncio cron worker.

Wakes every CRON_TICK_SECONDS, finds ScheduleConfigs whose next_run_at has
passed (and whose owning Company has cron_enabled=true), advances
next_run_at BEFORE firing (so a crash mid-scan doesn't loop), then spawns a
fire-and-forget task that runs the full /api/scan pipeline in-process.

Demo context: there is no auth, so the worker iterates the global
cron_enabled set. For the live demo override CRON_TICK_SECONDS=5 so judges
see a watchlist tile flip "awaiting → running → scanned today" in seconds.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.engine import SessionLocal
from app.db.models import Company, Scan, ScheduleConfig
from app.models.schemas import Company as CompanySchema, ScanRequest

logger = logging.getLogger(__name__)


_worker_task: asyncio.Task | None = None
_stop_event: asyncio.Event | None = None


async def _due_schedules(session: AsyncSession) -> list[tuple[ScheduleConfig, Company]]:
    """Return (schedule, primary_company) pairs that are due to fire now."""
    now = datetime.now(timezone.utc)
    stmt = (
        select(ScheduleConfig, Company)
        .join(Company, Company.id == ScheduleConfig.primary_id)
        .where(
            ScheduleConfig.enabled.is_(True),
            Company.cron_enabled.is_(True),
            (ScheduleConfig.next_run_at.is_(None))
            | (ScheduleConfig.next_run_at <= now),
        )
    )
    return [(s, c) for s, c in (await session.execute(stmt)).all()]


async def _latest_picker_selection(
    session: AsyncSession, primary_id: int
) -> dict | None:
    """Read the most recent NON-EMPTY picker_selection for this primary.

    Walks the scan history newest-first and returns the first non-null,
    non-empty selection found. Skips scans where the user typed a name
    without picking peers (picker_selection=NULL) or where the row was
    written by a script path that doesn't persist picker_selection.

    Falling back through the history matters because admin-triggered
    or partially-completed scans can leave NULL picker rows ahead of
    the most recent real user-picked scan, and we don't want the cron
    to lose the user's curation just because of a recent NULL row.
    """
    rows = (
        await session.execute(
            select(Scan.picker_selection)
            .where(Scan.primary_id == primary_id)
            .order_by(Scan.started_at.desc())
            .limit(20)
        )
    ).all()
    for (picker,) in rows:
        if not picker:
            continue
        # Treat all-empty buckets as "no selection".
        if not any(
            (picker.get(k) or [])
            for k in ("competitors", "customers", "suppliers", "adjacent")
        ):
            continue
        return picker
    return None


async def _build_scan_request(
    session: AsyncSession, primary: Company
) -> ScanRequest:
    """Reconstruct a ScanRequest from the company's latest picker_selection.

    Falls back to use_picker_only=False (full LLM ecosystem discovery) when
    we have no prior selection on record.
    """
    selection = await _latest_picker_selection(session, primary.id)
    additional: list[CompanySchema] = []
    if selection:
        # Look up each name to fill in ticker.
        names_by_rel: dict[str, list[str]] = {
            "competitor": selection.get("competitors") or [],
            "customer": selection.get("customers") or [],
            "supplier": selection.get("suppliers") or [],
            "adjacent": selection.get("adjacent") or [],
        }
        all_names = [n for arr in names_by_rel.values() for n in arr]
        if all_names:
            rows = (
                await session.execute(select(Company).where(Company.name.in_(all_names)))
            ).scalars().all()
            ticker_by_name = {c.name: c.ticker for c in rows}
            for rel, names in names_by_rel.items():
                for n in names:
                    additional.append(
                        CompanySchema(
                            name=n,
                            ticker=ticker_by_name.get(n),
                            relation_type=rel,
                        )
                    )
    return ScanRequest(
        company_name=primary.name,
        company_ticker=primary.ticker,
        intensity="high",  # parity with picked-ecosystem first scan
        additional_companies=additional,
        use_picker_only=bool(additional),
    )


async def _fire_scan(req: ScanRequest, primary_name: str) -> None:
    """Run the existing /api/scan pipeline in-process and drain SSE events.

    Reuses the FastAPI endpoint handler so every K1/J7/J8 fix applies.
    Events are discarded — the DB writes inside the pipeline are what
    matters.
    """
    from app.api.scan import trigger_scan  # avoid circular import at module load

    logger.info("cron firing scan for %s", primary_name)
    try:
        response = await trigger_scan(req)
        async for _chunk in response.body_iterator:
            pass
        logger.info("cron scan complete for %s", primary_name)
    except asyncio.CancelledError:
        logger.warning("cron scan for %s cancelled (likely shutdown)", primary_name)
        raise
    except Exception:
        logger.exception("cron scan for %s failed", primary_name)


async def _sweep_orphaned_scans() -> None:
    """Watchdog: fail scans stuck in 'running' past the watchdog threshold.

    A scan's pipeline runs inside the POST /api/scan request. If that
    request dies (client disconnect / process restart) before the pipeline
    reaches its finalising tail, the row is left 'running' forever. The
    in-request guaranteed-finalize (scan.py safe_stream finally) handles the
    common disconnect case in seconds; this sweep is the backstop for cases
    that miss it (e.g. a process crash that left a row behind). Threshold is
    kept above the 30-min in-request hard cap so we never kill a live scan.
    """
    minutes = max(1, int(settings.scan_watchdog_minutes))
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    async with SessionLocal() as session:
        rows = (
            await session.execute(
                select(Scan).where(
                    Scan.status == "running",
                    Scan.started_at < cutoff,
                )
            )
        ).scalars().all()
        if not rows:
            return
        for scan in rows:
            scan.status = "failed"
            scan.completed_at = datetime.now(timezone.utc)
            session.add(scan)
            logger.warning(
                "watchdog: scan %s stuck 'running' since %s (> %dm) — "
                "marking failed",
                scan.id, scan.started_at, minutes,
            )
        await session.commit()


async def _tick() -> None:
    """One iteration: watchdog sweep, then advance + spawn due schedules."""
    try:
        await _sweep_orphaned_scans()
    except Exception:
        logger.exception("watchdog sweep failed")
    async with SessionLocal() as session:
        due = await _due_schedules(session)
        if not due:
            return
        now = datetime.now(timezone.utc)
        spawned: list[tuple[ScanRequest, str]] = []
        for sched, primary in due:
            # Advance BEFORE firing so a crash mid-scan doesn't loop.
            # Clock-anchored daily schedules roll forward to the next
            # HH:MM UTC; legacy interval schedules use frequency_hours.
            if (
                sched.scheduled_hour_utc is not None
                and sched.scheduled_minute_utc is not None
            ):
                from app.db.repositories import _next_daily_run_utc

                next_run = _next_daily_run_utc(
                    now=now,
                    hour=sched.scheduled_hour_utc,
                    minute=sched.scheduled_minute_utc,
                )
            else:
                next_run = now + timedelta(hours=sched.frequency_hours)
            sched.last_run_at = now
            sched.next_run_at = next_run
            sched.updated_at = now
            session.add(sched)
            req = await _build_scan_request(session, primary)
            spawned.append((req, primary.name))
        await session.commit()
        for req, name in spawned:
            # Fire-and-forget — outer loop keeps ticking.
            asyncio.create_task(_fire_scan(req, name), name=f"cron-scan-{name}")
            logger.info(
                "cron scheduled scan for %s (use_picker_only=%s, picks=%d)",
                name,
                req.use_picker_only,
                len(req.additional_companies or []),
            )


async def _loop(stop: asyncio.Event) -> None:
    """Worker main loop. Sleeps between ticks; exits cleanly on stop."""
    interval = max(1, int(settings.cron_tick_seconds))
    logger.info("cron worker started (interval=%ds)", interval)
    try:
        while not stop.is_set():
            try:
                await _tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("cron tick failed")
            try:
                await asyncio.wait_for(stop.wait(), timeout=interval)
            except asyncio.TimeoutError:
                continue
    except asyncio.CancelledError:
        logger.info("cron worker cancelled")
        raise
    finally:
        logger.info("cron worker stopped")


def start_cron_worker() -> None:
    """Start the worker (called from main.py lifespan)."""
    global _worker_task, _stop_event
    if not settings.cron_enabled:
        logger.info("cron worker disabled (CRON_ENABLED=false)")
        return
    if _worker_task is not None and not _worker_task.done():
        return
    _stop_event = asyncio.Event()
    _worker_task = asyncio.create_task(_loop(_stop_event), name="cron-worker")


async def stop_cron_worker() -> None:
    """Signal shutdown and await clean stop (called from main.py lifespan)."""
    global _worker_task, _stop_event
    if _stop_event is not None:
        _stop_event.set()
    if _worker_task is not None:
        try:
            await asyncio.wait_for(_worker_task, timeout=5)
        except asyncio.TimeoutError:
            _worker_task.cancel()
            try:
                await _worker_task
            except (asyncio.CancelledError, Exception):
                pass
    _worker_task = None
    _stop_event = None
