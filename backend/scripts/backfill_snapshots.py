"""J7: build DashboardSnapshot rows for any completed Scan that doesn't have one.

Usage:
    uv run python -m scripts.backfill_snapshots
    uv run python -m scripts.backfill_snapshots --scan-id 4
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from typing import Sequence

from sqlalchemy import select

from app.db.engine import SessionLocal
from app.db.models import DashboardSnapshot, Scan
from app.services.dashboard_snapshot import build_dashboard_snapshot

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(message)s")


async def _scans_without_snapshots(session, scan_id: int | None) -> Sequence[tuple[int, int]]:
    stmt = (
        select(Scan.id, Scan.primary_id)
        .where(Scan.status == "completed")
        .where(Scan.primary_id.is_not(None))
    )
    if scan_id is not None:
        stmt = stmt.where(Scan.id == scan_id)
    rows = (await session.execute(stmt)).all()
    out: list[tuple[int, int]] = []
    for sid, pid in rows:
        exists = (
            await session.execute(
                select(DashboardSnapshot.id).where(
                    DashboardSnapshot.scan_id == sid,
                    DashboardSnapshot.company_id == pid,
                )
            )
        ).scalar_one_or_none()
        if exists is None:
            out.append((sid, pid))
    return out


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scan-id", type=int, default=None)
    args = parser.parse_args()

    async with SessionLocal() as session:
        targets = await _scans_without_snapshots(session, args.scan_id)
        if not targets:
            logger.info("Nothing to backfill — every completed scan already has a snapshot.")
            return
        logger.info("Backfilling %d snapshot(s)...", len(targets))
        for scan_id, primary_id in targets:
            try:
                snap = await build_dashboard_snapshot(
                    session, scan_id=scan_id, primary_id=primary_id
                )
                await session.commit()
                logger.info(
                    "  ok scan_id=%s primary_id=%s -> snapshot_id=%s scan_date=%s",
                    scan_id, primary_id, snap.id, snap.scan_date,
                )
            except Exception as exc:  # noqa: BLE001
                await session.rollback()
                logger.exception("  FAILED scan_id=%s primary_id=%s: %s", scan_id, primary_id, exc)


if __name__ == "__main__":
    asyncio.run(main())
