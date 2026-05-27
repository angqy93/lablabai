"""Merge duplicate companies created by LLM emitting variant names.

Strategy: for each pair (canonical, duplicate) reassign company_scans + delete duplicate.
"""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select, update, delete

from app.db.engine import SessionLocal
from app.db.models import Company, CompanyScan, EcosystemEdge

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


# (duplicate name in DB, canonical name to merge into)
MERGE = [
    ("SK hynix Inc.", "SK Hynix"),
]


async def main() -> None:
    async with SessionLocal() as session:
        for dup_name, canon_name in MERGE:
            dup = (await session.execute(
                select(Company).where(Company.name == dup_name)
            )).scalar_one_or_none()
            canon = (await session.execute(
                select(Company).where(Company.name == canon_name)
            )).scalar_one_or_none()
            if dup is None or canon is None:
                print(f"skip {dup_name}: dup={bool(dup)} canon={bool(canon)}")
                continue
            print(f"merging {dup_name} (id={dup.id}) -> {canon_name} (id={canon.id})")
            await session.execute(
                update(CompanyScan)
                .where(CompanyScan.company_id == dup.id)
                .values(company_id=canon.id)
            )
            await session.execute(
                delete(EcosystemEdge).where(
                    (EcosystemEdge.primary_id == dup.id)
                    | (EcosystemEdge.related_id == dup.id)
                )
            )
            await session.execute(
                delete(Company).where(Company.id == dup.id)
            )
            new_aliases = list({*(canon.aliases or []), dup_name})
            await session.execute(
                update(Company).where(Company.id == canon.id).values(aliases=new_aliases)
            )
        await session.commit()
        print("done")


if __name__ == "__main__":
    asyncio.run(main())
