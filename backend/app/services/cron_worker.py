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
    print(f"[CRON-DIAG] _fire_scan entered for {primary_name}", flush=True)
    from app.api.scan import trigger_scan  # avoid circular import at module load
    print(f"[CRON-DIAG] trigger_scan imported for {primary_name}", flush=True)

    logger.info("cron firing scan for %s", primary_name)
    try:
        response = await trigger_scan(req)
        print(f"[CRON-DIAG] trigger_scan returned for {primary_name}, draining...", flush=True)
        n_chunks = 0
        async for _chunk in response.body_iterator:
            n_chunks += 1
        print(f"[CRON-DIAG] {primary_name} drained {n_chunks} chunks", flush=True)
        logger.info("cron scan complete for %s", primary_name)
    except asyncio.CancelledError:
        print(f"[CRON-DIAG] {primary_name} cancelled", flush=True)
        logger.warning("cron scan for %s cancelled (likely shutdown)", primary_name)
        raise
    except Exception as e:
        import traceback
        print(f"[CRON-DIAG] {primary_name} RAISED: {type(e).__name__}: {e}\n{traceback.format_exc()}", flush=True)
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
    print("[CRON-DIAG] _tick entered", flush=True)
    try:
        await _sweep_orphaned_scans()
    except Exception:
        logger.exception("watchdog sweep failed")
        print("[CRON-DIAG] watchdog sweep raised", flush=True)
    async with SessionLocal() as session:
        try:
            due = await _due_schedules(session)
        except Exception as e:
            print(f"[CRON-DIAG] _due_schedules raised: {type(e).__name__}: {e}", flush=True)
            raise
        print(f"[CRON-DIAG] due count={len(due)}", flush=True)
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
            try:
                req = await _build_scan_request(session, primary)
            except Exception as e:
                print(f"[CRON-DIAG] _build_scan_request raised for {primary.name}: {type(e).__name__}: {e}", flush=True)
                raise
            print(f"[CRON-DIAG] built ScanRequest for {primary.name}: use_picker_only={req.use_picker_only} picks={len(req.additional_companies or [])}", flush=True)
            spawned.append((req, primary.name))
        try:
            await session.commit()
        except Exception as e:
            print(f"[CRON-DIAG] commit raised: {type(e).__name__}: {e}", flush=True)
            raise
        print(f"[CRON-DIAG] committed, spawning {len(spawned)} fire tasks", flush=True)
        for req, name in spawned:
            # Fire-and-forget — outer loop keeps ticking.
            asyncio.create_task(_fire_scan(req, name), name=f"cron-scan-{name}")
            print(f"[CRON-DIAG] create_task done for {name}", flush=True)
            logger.info(
                "cron scheduled scan for %s (use_picker_only=%s, picks=%d)",
                name,
                req.use_picker_only,
                len(req.additional_companies or []),
            )


async def _loop(stop: asyncio.Event) -> None:
    """Worker main loop. Sleeps between ticks; exits cleanly on stop."""
    interval = max(1, int(settings.cron_tick_seconds))
    print(f"[CRON-DIAG] _loop entered, interval={interval}s", flush=True)
    logger.info("cron worker started (interval=%ds)", interval)
    try:
        tick_n = 0
        while not stop.is_set():
            tick_n += 1
            print(f"[CRON-DIAG] _loop tick #{tick_n} about to call _tick()", flush=True)
            try:
                await _tick()
                print(f"[CRON-DIAG] _loop tick #{tick_n} returned cleanly", flush=True)
            except asyncio.CancelledError:
                print(f"[CRON-DIAG] _loop tick #{tick_n} CancelledError", flush=True)
                raise
            except Exception as e:
                import traceback
                print(f"[CRON-DIAG] _loop tick #{tick_n} EXCEPTION: {type(e).__name__}: {e}\n{traceback.format_exc()}", flush=True)
                logger.exception("cron tick failed")
            try:
                await asyncio.wait_for(stop.wait(), timeout=interval)
            except asyncio.TimeoutError:
                continue
    except asyncio.CancelledError:
        print("[CRON-DIAG] _loop CancelledError at outer", flush=True)
        logger.info("cron worker cancelled")
        raise
    finally:
        print("[CRON-DIAG] _loop FINALLY (worker stopped)", flush=True)
        logger.info("cron worker stopped")


def start_cron_worker() -> None:
    """Start the worker (called from main.py lifespan)."""
    global _worker_task, _stop_event
    print(f"[CRON-DIAG] start_cron_worker called, cron_enabled={settings.cron_enabled}", flush=True)
    if not settings.cron_enabled:
        logger.info("cron worker disabled (CRON_ENABLED=false)")
        return
    if _worker_task is not None and not _worker_task.done():
        print("[CRON-DIAG] worker already running, skipping", flush=True)
        return
    _stop_event = asyncio.Event()
    _worker_task = asyncio.create_task(_loop(_stop_event), name="cron-worker")
    print(f"[CRON-DIAG] worker task created: {_worker_task}", flush=True)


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
