"""Quick DB inspector for a given scan_id."""

import asyncio
import sys

from sqlalchemy import func, select

from app.db.engine import SessionLocal
from app.db.models import (
    Bottleneck,
    CompanyExposure,
    CompanyScan,
    DerivedExposure,
    NewsItem,
    Scan,
)


async def main(scan_id: int) -> None:
    async with SessionLocal() as s:
        scan = (await s.execute(select(Scan).where(Scan.id == scan_id))).scalar_one_or_none()
        if scan is None:
            print(f"Scan id={scan_id} not found")
            return
        print(f"Scan id={scan_id} status={scan.status}")
        narratives = scan.narratives or {}
        derived = (scan.derived_plays or {}).get("derived", []) or []
        peer = scan.peer_exposures or {}
        bottlenecks_in_summary = (scan.summary or {}).get("bottlenecks", []) or []
        print(f"  narratives keys: {len(narratives)}")
        print(f"  derived_plays.derived: {len(derived)}")
        print(f"  peer_exposures keys: {len(peer)}")
        print(f"  summary.bottlenecks: {len(bottlenecks_in_summary)}")

        cs = int(
            (await s.execute(
                select(func.count(CompanyScan.id)).where(CompanyScan.scan_id == scan_id)
            )).scalar() or 0
        )
        ni = int(
            (await s.execute(
                select(func.count(NewsItem.id)).where(NewsItem.scan_id == scan_id)
            )).scalar() or 0
        )
        bn = int(
            (await s.execute(
                select(func.count(Bottleneck.id)).where(Bottleneck.scan_id == scan_id)
            )).scalar() or 0
        )
        ce = int(
            (await s.execute(
                select(func.count(CompanyExposure.id)).where(CompanyExposure.scan_id == scan_id)
            )).scalar() or 0
        )
        de = int(
            (await s.execute(
                select(func.count(DerivedExposure.id)).where(DerivedExposure.scan_id == scan_id)
            )).scalar() or 0
        )
        print(f"  CompanyScan rows:       {cs}")
        print(f"  NewsItem rows:          {ni}")
        print(f"  Bottleneck rows:        {bn}")
        print(f"  CompanyExposure rows:   {ce}")
        print(f"  DerivedExposure rows:   {de}")


if __name__ == "__main__":
    sid = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    asyncio.run(main(sid))
