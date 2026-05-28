"""F8: on-the-fly LLM ecosystem discovery for primary companies whose ticker
the user typed but for which we have no seeded edges.

Flow:
    1. Reuse the existing ecosystem_agent to suggest competitors / customers /
       suppliers / adjacent.
    2. Validate each suggestion's ticker against the SEC directory (P2.2's
       universal mirror) — drop hallucinations.
    3. Upsert the validated peers as Company rows (source='llm') and persist
       EcosystemEdge rows (source='llm').
    4. Stamp Company.discovery_attempted_at so we don't re-invoke the agent
       on every page load.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.agent import ecosystem_agent
from app.db.models import Company, Directory, EcosystemEdge
from app.db.repositories import upsert_company
from app.services.pipeline import _parse_json, _run_agent_once

logger = logging.getLogger(__name__)


_VALID_REL = {"competitor", "customer", "supplier", "adjacent"}


def _clean_reason(value: object) -> str | None:
    """G6: keep the reason short and clean. Cap at 15 words."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    words = text.split()
    if len(words) > 15:
        text = " ".join(words[:15])
    return text


async def _directory_lookup(
    session: AsyncSession, tickers: list[str]
) -> dict[str, Directory]:
    if not tickers:
        return {}
    stmt = select(Directory).where(Directory.ticker.in_(tickers))
    rows = (await session.execute(stmt)).scalars().all()
    return {r.ticker: r for r in rows}


async def discover_and_persist(
    session: AsyncSession, primary: Company, *, force: bool = False
) -> dict:
    """Call the ecosystem_agent for `primary` and persist validated edges.

    Always stamps `discovery_attempted_at` regardless of outcome so failures
    don't re-fire every request. Returns a small summary dict.

    G7: when `force=True`, delete prior LLM-discovered edges for this primary
    before inserting so the new agent output fully replaces the cached one.
    """
    msg = (
        f"Identify the supply-chain ecosystem for {primary.name}"
        + (f" (ticker: {primary.ticker})" if primary.ticker else "")
    )
    try:
        raw = await _run_agent_once(ecosystem_agent, msg)
    except Exception as exc:
        logger.warning("ecosystem_agent failed for %s: %s", primary.name, exc)
        primary.discovery_attempted_at = datetime.now(timezone.utc)
        session.add(primary)
        await session.commit()
        return {"edges_added": 0, "error": str(exc)}

    parsed = _parse_json(raw) or {}

    # G7: when forcing, drop existing edges for this primary so reasons/peers
    # from the new agent run replace stale ones cleanly.
    if force:
        await session.execute(
            delete(EcosystemEdge).where(EcosystemEdge.primary_id == primary.id)
        )

    # Collect (ticker, name, search_name, relation, reason) candidates.
    candidates: list[tuple[str, str, str | None, str, str | None]] = []
    for rel in _VALID_REL:
        key = (
            "competitors" if rel == "competitor"
            else "customers" if rel == "customer"
            else "suppliers" if rel == "supplier"
            else "adjacent"
        )
        for entry in parsed.get(key, []) or []:
            ticker = (entry.get("ticker") or "").strip().upper()
            name = (entry.get("name") or "").strip()
            search_name = entry.get("search_name")
            reason = _clean_reason(entry.get("reason"))
            if not ticker or not name:
                continue
            candidates.append((ticker, name, search_name, rel, reason))

    # Validate every ticker against the SEC directory in one pass.
    directory_by_ticker = await _directory_lookup(
        session, [c[0] for c in candidates]
    )

    edges_added = 0
    dropped: list[str] = []
    for ticker, name, search_name, rel, reason in candidates:
        directory_entry = directory_by_ticker.get(ticker)
        if directory_entry is None:
            dropped.append(f"{ticker} ({name})")
            continue
        # Upsert the peer Company row.
        peer = await upsert_company(
            session,
            name=name,
            ticker=ticker,
            sector=directory_entry.sector,
            search_name=search_name,
        )
        # Avoid duplicate edges (skipped when force=True deleted them already).
        existing = (
            await session.execute(
                select(EcosystemEdge).where(
                    EcosystemEdge.primary_id == primary.id,
                    EcosystemEdge.related_id == peer.id,
                    EcosystemEdge.relation_type == rel,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            session.add(
                EcosystemEdge(
                    primary_id=primary.id,
                    related_id=peer.id,
                    relation_type=rel,
                    source="llm",
                    reason=reason,
                )
            )
            edges_added += 1
        elif reason and not existing.reason:
            # Backfill the reason on an existing edge if we now have one.
            existing.reason = reason
            session.add(existing)

    primary.discovery_attempted_at = datetime.now(timezone.utc)
    session.add(primary)
    await session.commit()

    if dropped:
        logger.info(
            "G6 discovery for %s dropped %d hallucinated tickers: %s",
            primary.name,
            len(dropped),
            ", ".join(dropped),
        )

    return {"edges_added": edges_added, "dropped": len(dropped)}
