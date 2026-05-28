"""Time each step of /api/ecosystem to find the slow one."""
import asyncio
import time

from sqlalchemy import desc, select

from app.api.ecosystem import _build_signal_lookup
from app.api.readacross import fetch_readacross_directions
from app.api.recommendation import fetch_verdicts_for_scan
from app.db.engine import SessionLocal
from app.db.models import Scan
from app.db.repositories import (
    find_company_by_name_or_alias,
    get_ecosystem_with_edges,
    get_latest_company_scans_summary,
)


async def main() -> None:
    async with SessionLocal() as s:
        t0 = time.time()
        primary = await find_company_by_name_or_alias(s, "NVIDIA")
        print(f"  find: {time.time()-t0:.2f}s")
        t0 = time.time()
        groups = await get_ecosystem_with_edges(s, primary.id)
        print(f"  edges: {time.time()-t0:.2f}s  ({sum(len(a) for a in groups.values())} edges)")
        all_peer_ids = [c.id for arr in groups.values() for (c, _e) in arr]
        all_ids = all_peer_ids + [primary.id]
        t0 = time.time()
        scans = await get_latest_company_scans_summary(s, all_ids)
        print(f"  summaries: {time.time()-t0:.2f}s  ({len(scans)} scans)")
        t0 = time.time()
        dirs = await fetch_readacross_directions(s, primary.id, all_peer_ids)
        print(f"  directions: {time.time()-t0:.2f}s")
        t0 = time.time()
        latest_scan = (
            await s.execute(
                select(Scan)
                .where(Scan.primary_id == primary.id, Scan.status == "completed")
                .order_by(desc(Scan.completed_at))
                .limit(1)
            )
        ).scalar_one_or_none()
        print(f"  latest_scan: {time.time()-t0:.2f}s  id={latest_scan.id if latest_scan else None}")
        if latest_scan:
            t0 = time.time()
            verdicts = await fetch_verdicts_for_scan(s, latest_scan.id, all_ids)
            print(f"  verdicts: {time.time()-t0:.2f}s")
            t0 = time.time()
            lookup = await _build_signal_lookup(s, latest_scan.id)
            print(f"  signal_lookup: {time.time()-t0:.2f}s  size={len(lookup)}")


if __name__ == "__main__":
    asyncio.run(main())
