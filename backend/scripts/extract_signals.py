"""Run signal extraction for every company that has scrape data but no signals.

Used when /api/scan crashed mid-flight after scraping but before extraction.
Idempotent: skips companies that already have extracted_signals.
"""

from __future__ import annotations

import asyncio
import sys
import time

from sqlalchemy import select

from app.db.engine import SessionLocal
from app.db.models import Company, CompanyScan
from app.db.repositories import get_latest_company_scan
from app.services.cache import save_extracted_signals
from app.services.pipeline import extract_signals_for_company

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


async def main(only: str | None = None) -> None:
    async with SessionLocal() as session:
        stmt = select(Company).order_by(Company.name.asc())
        result = await session.execute(stmt)
        companies = list(result.scalars().all())

    print(f"Found {len(companies)} companies; running signal extraction where needed...")

    for c in companies:
        if only and c.name.lower() != only.lower():
            continue
        async with SessionLocal() as session:
            latest = await get_latest_company_scan(session, c.id)
            if latest is None:
                print(f"  - {c.name}: no scrape data, skip")
                continue
            if latest.extracted_signals:
                print(f"  - {c.name}: already has {len(latest.extracted_signals)} signals, skip")
                continue
            scrape_data = {
                "company_name": c.name,
                "company_ticker": c.ticker,
                "results": latest.raw_results,
                "result_count": latest.result_count,
                "query_count": latest.query_count,
            }

        t0 = time.time()
        try:
            signals = await extract_signals_for_company(scrape_data)
        except Exception as exc:
            print(f"  ! {c.name}: extraction failed: {exc}")
            continue
        elapsed = time.time() - t0
        lens_count = len(signals.get("lenses", []))
        sig_count = sum(len(l.get("signals", [])) for l in signals.get("lenses", []))
        if sig_count == 0:
            print(f"  ~ {c.name}: 0 signals (LLM returned empty), {elapsed:.1f}s")
        else:
            await save_extracted_signals(c.name, signals)
            print(f"  + {c.name}: {sig_count} signals across {lens_count} lenses, {elapsed:.1f}s")


if __name__ == "__main__":
    only = sys.argv[1] if len(sys.argv) > 1 else None
    asyncio.run(main(only))
