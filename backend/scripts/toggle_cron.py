"""J6: opt a primary in / out of the daily cron.

    uv run python -m scripts.toggle_cron NVIDIA on
    uv run python -m scripts.toggle_cron NVIDIA off
"""

from __future__ import annotations

import asyncio
import sys

from app.db.engine import SessionLocal
from app.db.repositories import find_company_by_name_or_alias


async def main() -> None:
    if len(sys.argv) < 3:
        print("usage: toggle_cron <company> <on|off>")
        return
    name = sys.argv[1]
    state = sys.argv[2].lower() in {"on", "true", "1", "yes"}
    async with SessionLocal() as s:
        co = await find_company_by_name_or_alias(s, name)
        if co is None:
            print(f"company not found: {name}")
            return
        co.cron_enabled = state
        s.add(co)
        await s.commit()
        print(f"{co.name} cron_enabled = {co.cron_enabled}")


if __name__ == "__main__":
    asyncio.run(main())
