"""Inspect the news_items for NVIDIA — what sources, how fresh, what classes."""

import asyncio
import sys
from collections import Counter

from sqlalchemy import desc, func, select

from app.db.engine import SessionLocal
from app.db.models import Company, NewsItem
from app.db.repositories import find_company_by_name_or_alias


async def main(name: str) -> None:
    async with SessionLocal() as s:
        co = await find_company_by_name_or_alias(s, name)
        if co is None:
            print(f"no Company '{name}'")
            return
        rows = (
            await s.execute(
                select(NewsItem)
                .where(NewsItem.company_id == co.id)
                .order_by(desc(NewsItem.scan_id), desc(NewsItem.created_at))
                .limit(500)
            )
        ).scalars().all()
        print(f"{co.name}: {len(rows)} news_items rows total")
        by_scan = Counter(r.scan_id for r in rows)
        print(f"  by scan_id: {dict(by_scan)}")
        by_class = Counter(r.source_class for r in rows)
        print(f"  by source_class: {dict(by_class)}")
        by_source = Counter(r.source for r in rows)
        print(f"  by source (top 10):")
        for src, n in by_source.most_common(10):
            print(f"    {src}: {n}")


if __name__ == "__main__":
    nm = sys.argv[1] if len(sys.argv) > 1 else "NVIDIA"
    asyncio.run(main(nm))
