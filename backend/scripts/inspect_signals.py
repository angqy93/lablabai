"""Inspect what extracted_signals JSONB actually looks like."""
import asyncio
from sqlalchemy import select
from app.db.engine import SessionLocal
from app.db.models import CompanyScan


async def main() -> None:
    async with SessionLocal() as s:
        rows = (
            await s.execute(select(CompanyScan).where(CompanyScan.scan_id == 4))
        ).scalars().all()
        for r in rows:
            es = r.extracted_signals
            t = type(es).__name__
            n = len(es) if hasattr(es, "__len__") else "?"
            if isinstance(es, dict):
                keys = list(es.keys())[:5]
                print(f"cs_id={r.id} type={t} keys={keys} count={n}")
            elif isinstance(es, list) and es:
                first = es[0]
                if isinstance(first, dict):
                    print(f"cs_id={r.id} type=list[dict] count={n} first_keys={list(first.keys())[:5]}")
                else:
                    print(f"cs_id={r.id} type=list count={n} first_type={type(first).__name__}")
            else:
                print(f"cs_id={r.id} type={t} count={n} value={es}")


if __name__ == "__main__":
    asyncio.run(main())
