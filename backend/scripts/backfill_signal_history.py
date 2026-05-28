"""Insert a signal_history row for every signal currently in
company_scans.extracted_signals. Sets price_t0 via current yfinance quote.

Forward returns (price_30d/return_30d) get filled by a separate cron once
30 days have elapsed past first_seen_at.

Idempotent: only inserts (signal_id, company_id) pairs that don't already
have a row.

Usage:
    uv run python -m scripts.backfill_signal_history
"""

from __future__ import annotations

import asyncio
import re
import sys
from typing import Any

from sqlalchemy import select

from app.db.engine import SessionLocal
from app.db.models import Company, CompanyScan, SignalHistory
from app.services.quotes import fetch_quotes

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


_STOP = {
    "the", "a", "an", "is", "are", "and", "or", "of", "for", "to", "in", "on",
    "at", "as", "by", "from", "with", "into", "out", "this", "that", "its",
    "be", "been", "has", "have", "had", "new", "more", "most", "some",
}


def _keywords(text: str) -> list[str]:
    words = {w.lower() for w in re.findall(r"[a-zA-Z]{4,}", text or "")}
    return sorted(words - _STOP)


async def main() -> None:
    async with SessionLocal() as session:
        companies = list(
            (await session.execute(select(Company))).scalars().all()
        )
        company_by_id = {c.id: c for c in companies}

        # Pre-fetch tickers we need quotes for.
        ticker_to_co_ids: dict[str, list[int]] = {}
        for c in companies:
            if c.ticker:
                ticker_to_co_ids.setdefault(c.ticker, []).append(c.id)

    print(f"Loading current quotes for {len(ticker_to_co_ids)} tickers...")
    quotes = await fetch_quotes(list(ticker_to_co_ids.keys()))

    async with SessionLocal() as session:
        existing = (
            await session.execute(select(SignalHistory.signal_id, SignalHistory.company_id))
        ).all()
        existing_pairs: set[tuple[str, int]] = {(s, c) for s, c in existing}

        inserted = 0
        skipped = 0
        no_signals = 0
        for c in companies:
            cs = (
                await session.execute(
                    select(CompanyScan)
                    .where(CompanyScan.company_id == c.id)
                    .order_by(CompanyScan.cached_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            if cs is None or not cs.extracted_signals:
                no_signals += 1
                continue
            quote = quotes.get(c.ticker) if c.ticker else None
            price_t0 = quote.get("current") if quote else None
            for s in cs.extracted_signals:
                sid = s.get("signal_id")
                if not sid:
                    continue
                if (sid, c.id) in existing_pairs:
                    skipped += 1
                    continue
                session.add(
                    SignalHistory(
                        signal_id=sid,
                        company_id=c.id,
                        scan_id=cs.scan_id,
                        lens_id=s.get("lens_id"),
                        signal_type=s.get("signal_type"),
                        direction=s.get("direction"),
                        confidence=s.get("confidence"),
                        headline=(s.get("headline") or "")[:500],
                        headline_keywords=_keywords(s.get("headline", "")),
                        price_t0=price_t0,
                    )
                )
                inserted += 1
        await session.commit()
        print(
            f"Inserted {inserted}, skipped {skipped} (already present), "
            f"no_signals {no_signals} companies."
        )


if __name__ == "__main__":
    asyncio.run(main())
