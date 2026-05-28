"""One-shot: backfill NVIDIA's EcosystemEdges with the 4 picks from
the H10 validation scan so the dashboard renders.
"""

import asyncio
from app.db.engine import SessionLocal
from app.db.repositories import find_company_by_name_or_alias
from app.services.scan_persistence import persist_picker_ecosystem
from app.models.schemas import Company


PICKS = [
    Company(name="Advanced Micro Devices", ticker="AMD", relation_type="competitor"),
    Company(name="Microsoft Corporation", ticker="MSFT", relation_type="customer"),
    Company(
        name="Taiwan Semiconductor Manufacturing Company", ticker="TSM",
        relation_type="supplier",
    ),
    Company(
        name="Arista Networks, Inc.", ticker="ANET", relation_type="adjacent",
    ),
]


async def main() -> None:
    async with SessionLocal() as s:
        primary = await find_company_by_name_or_alias(s, "NVIDIA")
        if primary is None:
            print("NVIDIA not in DB"); return
        n = await persist_picker_ecosystem(
            s, primary_id=primary.id, additional_companies=PICKS,
        )
        await s.commit()
        print(f"persisted {n} new ecosystem edges for NVIDIA")


if __name__ == "__main__":
    asyncio.run(main())
