"""Materialize news_items + company_scans.summary_cards from raw_results +
extracted_signals. Idempotent.

Usage:
    uv run python -m scripts.materialize_views               # all companies
    uv run python -m scripts.materialize_views NVIDIA        # single company
"""

from __future__ import annotations

import asyncio
import hashlib
import sys
from datetime import datetime
from typing import Any

from sqlalchemy import delete, desc, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.engine import SessionLocal
from app.db.models import Company, CompanyScan, NewsItem
from app.db.repositories import find_company_by_name_or_alias
from app.services.news_ranker import rank_news
from app.services.summary_builder import build_summary

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def _dedupe_key(url: str) -> str:
    from urllib.parse import urlparse

    try:
        u = urlparse(url)
        host = (u.netloc or "").lower().lstrip("www.")
        path = u.path or "/"
        return f"{host}{path}"
    except Exception:
        return hashlib.sha1(url.encode("utf-8", "ignore")).hexdigest()[:32]


def _to_news_row(scan_id: int | None, company_id: int, it: dict[str, Any]) -> dict:
    published_at = None
    if it.get("published_at"):
        try:
            published_at = datetime.fromisoformat(it["published_at"])
        except (ValueError, TypeError):
            published_at = None
    return {
        "scan_id": scan_id,
        "company_id": company_id,
        "source_class": (it.get("source_class") or "other")[:20],
        "source": (it.get("source") or "")[:200],
        "source_credibility": it.get("source_credibility"),
        "url": it["url"][:2000],
        "headline": (it.get("headline") or "")[:1000],
        "snippet": (it.get("snippet") or "")[:1500],
        "published_at": published_at,
        "direction": it.get("direction"),
        "lens_id": it.get("lens_id"),
        "importance_score": it.get("importance_score"),
        "dedupe_key": _dedupe_key(it["url"]),
    }


async def materialize_company(session, *, company: Company, latest: CompanyScan) -> tuple[int, bool]:
    """Materialize news_items + summary_cards for one company. Returns
    (news_items_count, summary_set)."""
    raw_results = latest.raw_results or []
    extracted = latest.extracted_signals or []
    scan_id = latest.scan_id

    # ── news_items ───
    items = rank_news(
        raw_results=raw_results,
        extracted_signals=extracted,
        limit=200,
        class_filter=("news", "analyst", "filing", "social", "jobs", "other"),
        suppress_low_value=True,
    )
    rows = [_to_news_row(scan_id, company.id, it) for it in items]

    if scan_id is not None:
        await session.execute(
            delete(NewsItem).where(
                NewsItem.scan_id == scan_id, NewsItem.company_id == company.id
            )
        )
    else:
        # Backfill: no scan_id on the parent CompanyScan. Clear by company.
        await session.execute(
            delete(NewsItem).where(NewsItem.company_id == company.id)
        )

    if rows:
        # Bulk-insert with on-conflict-do-nothing on the dedupe key.
        stmt = (
            pg_insert(NewsItem.__table__)
            .values(rows)
            .on_conflict_do_nothing(
                index_elements=["scan_id", "company_id", "dedupe_key"]
            )
        )
        await session.execute(stmt)

    # ── summary_cards ──
    fact_signals = [
        s for s in extracted
        if (s.get("lens_id") or "").lower() != "social"
    ]
    summary = build_summary(
        company_name=company.name,
        ticker=company.ticker,
        extracted_signals=fact_signals,
    )
    # Re-fetch the company_scan row in this session to mutate it.
    cs = (
        await session.execute(
            select(CompanyScan).where(CompanyScan.id == latest.id)
        )
    ).scalar_one()
    cs.summary_cards = summary
    session.add(cs)

    return len(rows), summary is not None


async def main(only: str | None = None) -> None:
    async with SessionLocal() as session:
        if only is not None:
            co = await find_company_by_name_or_alias(session, only)
            if co is None:
                print(f"  '{only}' not in DB. Abort.")
                return
            companies = [co]
        else:
            companies = list(
                (await session.execute(select(Company).order_by(Company.name))).scalars().all()
            )

    print(f"Materialising views for {len(companies)} companies...")

    for co in companies:
        async with SessionLocal() as session:
            latest = (
                await session.execute(
                    select(CompanyScan)
                    .where(CompanyScan.company_id == co.id)
                    .order_by(desc(CompanyScan.cached_at))
                    .limit(1)
                )
            ).scalar_one_or_none()
            if latest is None:
                print(f"  - {co.name}: no scan data, skip")
                continue

            news_count, summary_ok = await materialize_company(
                session, company=co, latest=latest
            )
            await session.commit()
            print(f"  + {co.name}: news_items={news_count} summary={'ok' if summary_ok else 'empty'}")


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else None
    asyncio.run(main(name))
