"""F14 Layer 1: resolve signal IDs to evidence (source URLs + matched news_items).

Given a list of signal IDs and a scan_id, walk the persisted
extracted_signals + news_items to produce a structured evidence record per
signal — used by the EvidenceChip popovers in the Master Brief UI.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Company, CompanyScan, NewsItem


_STOP = {
    "the", "a", "an", "is", "are", "was", "were", "in", "on", "at", "to", "for",
    "of", "and", "or", "but", "with", "from", "by", "that", "this", "has", "have",
    "had", "be", "been", "its", "not", "can", "may", "will", "also", "about",
    "more", "most", "some", "any", "all", "new", "one", "two", "into", "out",
    "company", "stock", "shares", "share",
}


def _keywords(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-zA-Z]{4,}", (text or "").lower())} - _STOP


async def resolve_signal_evidence(
    session: AsyncSession,
    *,
    signal_ids: list[str],
    scan_id: int,
) -> list[dict[str, Any]]:
    """Return [{ signal_id, company, lens_id, headline, direction,
                  source_urls, related_news[{ url, headline, source,
                  source_class }] }, ...] for each known signal_id."""
    if not signal_ids:
        return []

    # Pull CompanyScans by scan_id when possible. Historical scans inserted
    # before scan_id propagation persisted with scan_id=NULL, so as a
    # fallback (when no rows match), we fall back to the latest CompanyScan
    # per company. Signal IDs are unique per scan anyway.
    stmt = (
        select(CompanyScan, Company)
        .join(Company, Company.id == CompanyScan.company_id)
        .where(CompanyScan.scan_id == scan_id)
    )
    rows = (await session.execute(stmt)).all()
    if not rows:
        # Fallback: pull every CompanyScan (legacy data with scan_id=NULL).
        fallback = (
            select(CompanyScan, Company)
            .join(Company, Company.id == CompanyScan.company_id)
        )
        rows = (await session.execute(fallback)).all()

    # signal_id -> {raw signal dict, company name}
    signal_index: dict[str, dict[str, Any]] = {}
    for cs, co in rows:
        for sig in cs.extracted_signals or []:
            sid = sig.get("signal_id")
            if sid and sid not in signal_index:
                signal_index[sid] = {"signal": sig, "company": co}

    # All news_items for this scan, indexed by company for keyword overlap.
    # Legacy news rows persisted with scan_id=NULL — fall back to all rows
    # when no scan-scoped rows match.
    ni_stmt = select(NewsItem).where(NewsItem.scan_id == scan_id)
    news_rows = (await session.execute(ni_stmt)).scalars().all()
    if not news_rows:
        news_rows = (await session.execute(select(NewsItem))).scalars().all()
    news_by_company: dict[int, list[NewsItem]] = {}
    for n in news_rows:
        news_by_company.setdefault(n.company_id, []).append(n)

    out: list[dict[str, Any]] = []
    for sid in signal_ids:
        entry = signal_index.get(sid)
        if entry is None:
            continue
        sig: dict[str, Any] = entry["signal"]
        co: Company = entry["company"]
        head = sig.get("headline") or ""

        # Keyword overlap match against news_items in the same company.
        sig_kw = _keywords(head)
        related: list[dict[str, Any]] = []
        if sig_kw:
            candidates = news_by_company.get(co.id, [])
            scored: list[tuple[int, NewsItem]] = []
            for n in candidates:
                overlap = len(sig_kw & _keywords(n.headline or ""))
                if overlap >= 1:
                    scored.append((overlap, n))
            scored.sort(key=lambda t: t[0], reverse=True)
            for _, n in scored[:5]:
                related.append({
                    "url": n.url,
                    "headline": n.headline,
                    "source": n.source or "",
                    "source_class": n.source_class or "other",
                })

        out.append({
            "signal_id": sid,
            "company": co.name,
            "lens_id": sig.get("lens_id"),
            "headline": head,
            "direction": sig.get("direction") or "neutral",
            "source_urls": [u for u in (sig.get("source_urls") or []) if u],
            "related_news": related,
        })
    return out
