"""J6: daily cron — scan every Company.cron_enabled primary, then materialise
its dashboard snapshot.

Usage:
    uv run python -m scripts.daily_cron --dry-run            # list what it would do
    uv run python -m scripts.daily_cron                       # run all
    uv run python -m scripts.daily_cron --primary NVIDIA      # one primary
    uv run python -m scripts.daily_cron --intensity medium    # override intensity

Hits POST /api/scan as an SSE client. Does NOT call build_dashboard_snapshot
directly — the scan SSE pipeline already runs it at the end (see scan.py
J2 hook). This script is just the trigger that wakes up the scan pipeline.

Run via crontab or a managed scheduler. Suggested: `0 6 * * *`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os

import httpx
from sqlalchemy import select

from app.db.engine import SessionLocal
from app.db.models import Company

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

API_BASE = os.environ.get("API_BASE", "http://127.0.0.1:8000")


async def _list_cron_targets(name_filter: str | None) -> list[Company]:
    async with SessionLocal() as s:
        stmt = select(Company).where(Company.cron_enabled.is_(True))
        if name_filter is not None:
            stmt = stmt.where(Company.name == name_filter)
        return list((await s.execute(stmt)).scalars().all())


async def _run_one(client: httpx.AsyncClient, primary: Company, intensity: str) -> None:
    body = {
        "company_name": primary.name,
        "company_ticker": primary.ticker,
        "intensity": intensity,
        "custom_keywords": [],
        # cron WANTS LLM-discovered peers, not a fixed picker list.
        "use_picker_only": False,
        "additional_companies": [],
    }
    logger.info("scanning %s (%s)...", primary.name, primary.ticker)
    snapshot_id: int | None = None
    async with client.stream(
        "POST", f"{API_BASE}/api/scan", json=body,
        headers={"Accept": "text/event-stream"},
        timeout=httpx.Timeout(3600.0),
    ) as resp:
        resp.raise_for_status()
        event_name: str | None = None
        async for line in resp.aiter_lines():
            if not line:
                continue
            if line.startswith("event: "):
                event_name = line[len("event: "):].strip()
            elif line.startswith("data: "):
                data_str = line[len("data: "):]
                try:
                    data = json.loads(data_str)
                except Exception:
                    data = {}
                if event_name == "snapshot_built":
                    snapshot_id = data.get("snapshot_id")
                    logger.info("  snapshot_built id=%s date=%s",
                                snapshot_id, data.get("scan_date"))
                elif event_name == "complete":
                    logger.info("  complete db_scan_id=%s status=%s",
                                data.get("db_scan_id"), data.get("status"))
                elif event_name == "error":
                    logger.warning("  error phase=%s msg=%s",
                                   data.get("phase"), data.get("message"))
    if snapshot_id is None:
        logger.warning("%s: scan finished without snapshot_built event", primary.name)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--primary", type=str, default=None)
    parser.add_argument("--intensity", type=str, default="low")
    args = parser.parse_args()

    targets = await _list_cron_targets(args.primary)
    if not targets:
        logger.info("no cron_enabled primaries (filter=%s)", args.primary)
        return

    logger.info("targets: %s", [t.name for t in targets])
    if args.dry_run:
        return

    async with httpx.AsyncClient() as client:
        for t in targets:
            try:
                await _run_one(client, t, args.intensity)
            except Exception as exc:  # noqa: BLE001
                logger.exception("scan failed for %s: %s", t.name, exc)


if __name__ == "__main__":
    asyncio.run(main())
