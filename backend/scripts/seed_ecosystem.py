"""Idempotent seed: load COMPANIES + ECOSYSTEM into the database.

Usage:
    uv run python -m scripts.seed_ecosystem
"""

from __future__ import annotations

import asyncio

from app.data.ecosystem_seed import COMPANIES, ECOSYSTEM
from app.db.engine import SessionLocal
from app.db.repositories import (
    find_company_by_name_or_alias,
    upsert_company,
    upsert_ecosystem_edge,
)


async def main() -> None:
    async with SessionLocal() as session:
        # 1. Upsert companies.
        for c in COMPANIES:
            await upsert_company(
                session,
                name=c["name"],
                ticker=c.get("ticker"),
                sector=c.get("sector"),
                aliases=list(c.get("aliases") or []),
            )
        await session.commit()

        # 2. Build name → id map (case-insensitive resolution).
        name_to_id: dict[str, int] = {}
        for c in COMPANIES:
            row = await find_company_by_name_or_alias(session, c["name"])
            if row is not None:
                name_to_id[c["name"]] = row.id

        # 3. Upsert ecosystem edges.
        edges = 0
        for primary_name, relations in ECOSYSTEM.items():
            primary_id = name_to_id.get(primary_name)
            if primary_id is None:
                print(f"WARN: primary '{primary_name}' missing — skipping")
                continue
            for relation_type, related_names in relations.items():
                for related_name in related_names:
                    related_id = name_to_id.get(related_name)
                    if related_id is None:
                        print(f"WARN: related '{related_name}' missing — skipping")
                        continue
                    if related_id == primary_id:
                        continue
                    await upsert_ecosystem_edge(
                        session,
                        primary_id=primary_id,
                        related_id=related_id,
                        relation_type=relation_type,
                        source="seed",
                    )
                    edges += 1
        await session.commit()
        print(f"Seeded {len(COMPANIES)} companies and {edges} edges.")


if __name__ == "__main__":
    asyncio.run(main())
