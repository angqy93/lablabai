"""One-shot: build a DashboardSnapshot for a given (scan_id, primary_id)."""

import asyncio
import sys

from sqlalchemy import select

from app.db.engine import SessionLocal
from app.db.models import Scan
from app.services.dashboard_snapshot import build_dashboard_snapshot


async def main() -> None:
    scan_id = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    async with SessionLocal() as s:
        scan = (await s.execute(select(Scan).where(Scan.id == scan_id))).scalar_one_or_none()
        if scan is None or scan.primary_id is None:
            print(f"scan_id={scan_id} not found or has no primary")
            return
        snap = await build_dashboard_snapshot(s, scan_id=scan_id, primary_id=scan.primary_id)
        await s.commit()
        keys = sorted((snap.payload or {}).keys())
        print(f"snapshot id={snap.id} keys={keys}")
        print(f"  bottlenecks={len(snap.payload.get('brief', {}).get('bottlenecks', []))}")
        print(f"  ecosystem.competitors={len(snap.payload.get('ecosystem', {}).get('competitors', []))}")
        print(f"  news_top_50={len(snap.payload.get('news_top_50', []))}")
        print(f"  peer_exposures={len(snap.payload.get('peer_exposures', {}))}")


if __name__ == "__main__":
    asyncio.run(main())
