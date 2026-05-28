"""Populate the catalysts table.

Sources:
1. yfinance Ticker.calendar / get_earnings_dates for upcoming earnings.
2. A small hand-curated set of thematic catalysts (product launches,
   conferences, regulatory decisions) per company.

Idempotent — unique constraint on (company_id, event_date, kind, summary)
silently skips re-runs.

Usage:
    uv run python -m scripts.sync_catalysts
"""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timedelta, timezone

import yfinance as yf
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.engine import SessionLocal
from app.db.models import Catalyst, Company

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


# Hand-curated thematic catalysts. event_date relative to today; gets
# converted to absolute on insert. Real product would scrape press releases.
NOW = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


def _d(days: int) -> datetime:
    return NOW + timedelta(days=days)


CURATED: dict[str, list[dict]] = {
    "NVIDIA": [
        {"event_date": _d(14), "kind": "product",
         "summary": "Blackwell B300 architecture details expected at GTC keynote",
         "source_url": "https://www.nvidia.com/gtc/", "confidence": 0.7},
        {"event_date": _d(45), "kind": "regulator",
         "summary": "U.S. Department of Commerce review of next-gen H-series export controls",
         "source_url": None, "confidence": 0.5},
    ],
    "AMD": [
        {"event_date": _d(28), "kind": "product",
         "summary": "MI400 series launch announcement (rumored)",
         "source_url": None, "confidence": 0.5},
    ],
    "Intel": [
        {"event_date": _d(60), "kind": "investor_day",
         "summary": "Intel Foundry Direct Connect 2026",
         "source_url": "https://www.intel.com/content/www/us/en/foundry/direct-connect.html", "confidence": 0.7},
    ],
    "TSMC": [
        {"event_date": _d(22), "kind": "filing",
         "summary": "Monthly revenue release",
         "source_url": None, "confidence": 0.9},
    ],
    "Microsoft": [
        {"event_date": _d(55), "kind": "investor_day",
         "summary": "Microsoft Ignite 2026 keynote",
         "source_url": "https://ignite.microsoft.com/", "confidence": 0.8},
    ],
    "Meta": [
        {"event_date": _d(40), "kind": "product",
         "summary": "Llama 4 multi-modal release window",
         "source_url": None, "confidence": 0.4},
    ],
    "Tesla": [
        {"event_date": _d(35), "kind": "product",
         "summary": "FSD v14 wider rollout expected",
         "source_url": None, "confidence": 0.5},
    ],
    "Palantir": [
        {"event_date": _d(20), "kind": "regulator",
         "summary": "DoD JWCC contract award decision window",
         "source_url": None, "confidence": 0.6},
    ],
    "ASML": [
        {"event_date": _d(75), "kind": "investor_day",
         "summary": "Capital Markets Day 2026",
         "source_url": "https://www.asml.com/en/investors", "confidence": 0.85},
    ],
    "Broadcom": [
        {"event_date": _d(38), "kind": "product",
         "summary": "Tomahawk 6 networking chip product update",
         "source_url": None, "confidence": 0.5},
    ],
}


def _fetch_earnings_for(ticker: str) -> list[dict]:
    """Best-effort yfinance earnings dates lookup."""
    out: list[dict] = []
    try:
        t = yf.Ticker(ticker)
        df = t.get_earnings_dates(limit=8)
        if df is None or df.empty:
            return out
        for ts, row in df.iterrows():
            try:
                d = ts.to_pydatetime()
                if d.tzinfo is None:
                    d = d.replace(tzinfo=timezone.utc)
                # Future-only.
                if d < datetime.now(timezone.utc):
                    continue
                out.append(
                    {
                        "event_date": d,
                        "kind": "earnings",
                        "summary": f"{ticker} earnings release",
                        "source_url": f"https://finance.yahoo.com/quote/{ticker}/calendar",
                        "confidence": 0.95,
                    }
                )
            except Exception:
                continue
    except Exception as exc:
        print(f"  yfinance earnings lookup failed for {ticker}: {exc}")
    return out


async def main() -> None:
    async with SessionLocal() as session:
        companies = list(
            (await session.execute(select(Company))).scalars().all()
        )

    print(f"Syncing catalysts for {len(companies)} companies...")
    rows_to_insert: list[dict] = []

    for c in companies:
        # Curated.
        for cat in CURATED.get(c.name, []):
            rows_to_insert.append({
                "company_id": c.id,
                "event_date": cat["event_date"],
                "kind": cat["kind"],
                "summary": cat["summary"],
                "source_url": cat.get("source_url"),
                "confidence": cat.get("confidence"),
            })
        # yfinance earnings.
        if c.ticker:
            for cat in _fetch_earnings_for(c.ticker):
                rows_to_insert.append({"company_id": c.id, **cat})

    if not rows_to_insert:
        print("Nothing to insert.")
        return

    async with SessionLocal() as session:
        stmt = pg_insert(Catalyst.__table__).values(rows_to_insert)
        stmt = stmt.on_conflict_do_nothing(
            index_elements=["company_id", "event_date", "kind", "summary"]
        )
        await session.execute(stmt)
        await session.commit()
    print(f"Done. Submitted {len(rows_to_insert)} candidate catalysts.")


if __name__ == "__main__":
    asyncio.run(main())
