"""H11: remove EcosystemEdges with reason=NULL for a given primary so the
PeerImpactMap only shows H6-curated picks (which always have reasons).

Usage:
    uv run python -m scripts.clean_legacy_edges NVIDIA
    uv run python -m scripts.clean_legacy_edges  # all primaries
"""

import asyncio
import sys

from sqlalchemy import and_, delete, select

from app.db.engine import SessionLocal
from app.db.models import Company, EcosystemEdge
from app.db.repositories import find_company_by_name_or_alias


async def main(name: str | None = None) -> None:
    async with SessionLocal() as s:
        if name:
            co = await find_company_by_name_or_alias(s, name)
            if co is None:
                print(f"no Company '{name}'")
                return
            primary_filter = EcosystemEdge.primary_id == co.id
            print(f"target primary: {co.name} id={co.id}")
        else:
            primary_filter = True  # all primaries
            print("target: ALL primaries")

        # Count before.
        before = (
            await s.execute(
                select(EcosystemEdge).where(primary_filter)
            )
        ).scalars().all()
        print(f"  edges before: {len(before)}")
        for e in before:
            target = (
                await s.execute(
                    select(Company).where(Company.id == e.related_id)
                )
            ).scalar_one()
            tag = "KEEP" if e.reason else "DROP"
            print(f"    [{tag}] {target.name} ({e.relation_type}) reason={e.reason!r}")

        # Delete legacy (reason IS NULL).
        result = await s.execute(
            delete(EcosystemEdge).where(
                and_(primary_filter, EcosystemEdge.reason.is_(None))
            )
        )
        await s.commit()
        print(f"  deleted: {result.rowcount}")

        # Count after.
        after = (
            await s.execute(
                select(EcosystemEdge).where(primary_filter)
            )
        ).scalars().all()
        print(f"  edges after: {len(after)}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else None))
