"""Pull SEC EDGAR's company_tickers.json into the directory table.

Idempotent — uses ON CONFLICT (ticker) DO UPDATE.

Usage:
    uv run python -m scripts.sync_sec_directory
"""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timezone

import httpx
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.engine import SessionLocal
from app.db.models import Directory

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


SEC_URL = "https://www.sec.gov/files/company_tickers.json"
# A small curated head — promotes mega-cap names to is_curated=True so the
# picker can default to a sensible shortlist.
CURATED_TICKERS: set[str] = {
    # Already in ecosystem_seed.
    "NVDA", "AMD", "INTC", "TSM", "ASML", "MU", "AVGO", "QCOM", "MRVL",
    "SMCI", "PLTR", "MSFT", "GOOGL", "META", "AMZN", "TSLA", "ANET",
    # Other obvious mega-caps subscribers will type.
    "AAPL", "NFLX", "ADBE", "ORCL", "CRM", "SHOP", "UBER", "ABNB",
    "JPM", "BAC", "GS", "MS", "WMT", "COST", "HD", "MCD", "KO", "PEP",
    "XOM", "CVX", "JNJ", "PFE", "MRK", "LLY", "UNH", "V", "MA", "PYPL",
    "DIS", "NKE", "BA", "CAT", "GE", "F", "GM",
}


async def main() -> None:
    print(f"Fetching {SEC_URL} ...")
    async with httpx.AsyncClient(
        timeout=30,
        headers={"User-Agent": "ConstraintAlpha/0.3 contact@example.com"},
    ) as client:
        r = await client.get(SEC_URL)
        r.raise_for_status()
        raw = r.json()

    # SEC returns {"0": {"cik_str":..., "ticker":..., "title":...}, "1": {...}, ...}
    rows: list[dict] = []
    seen: set[str] = set()
    for v in raw.values():
        ticker = (v.get("ticker") or "").upper().strip()
        name = (v.get("title") or "").strip()
        if not ticker or not name or ticker in seen:
            continue
        seen.add(ticker)
        rows.append(
            {
                "ticker": ticker,
                "name": name,
                "cik": str(v.get("cik_str") or ""),
                "sic": None,
                "exchange": None,
                "sector": None,
                "market_cap_tier": None,
                "is_curated": ticker in CURATED_TICKERS,
                "source": "sec",
                "synced_at": datetime.now(timezone.utc),
            }
        )
    print(f"  parsed {len(rows)} unique tickers")

    BATCH = 1000
    inserted = 0
    async with SessionLocal() as session:
        for i in range(0, len(rows), BATCH):
            batch = rows[i : i + BATCH]
            stmt = pg_insert(Directory.__table__).values(batch)
            stmt = stmt.on_conflict_do_update(
                index_elements=["ticker"],
                set_={
                    "name": stmt.excluded.name,
                    "cik": stmt.excluded.cik,
                    "is_curated": stmt.excluded.is_curated,
                    "synced_at": stmt.excluded.synced_at,
                },
            )
            await session.execute(stmt)
            inserted += len(batch)
            print(f"  upserted {inserted}/{len(rows)}")
        await session.commit()
    print("Done.")


if __name__ == "__main__":
    asyncio.run(main())
