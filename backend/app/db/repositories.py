"""Repository / query helpers for DB tables.

Use these from API handlers and services instead of raw SQL.
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from sqlalchemy import and_, desc, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Bottleneck,
    Company,
    CompanyExposure,
    CompanyScan,
    EcosystemEdge,
    Scan,
    ScheduleConfig,
)


# ---------------------------------------------------------------------------
# Companies
# ---------------------------------------------------------------------------


def _norm(name: str) -> str:
    return name.strip().lower()


async def upsert_company(
    session: AsyncSession,
    *,
    name: str,
    ticker: str | None = None,
    sector: str | None = None,
    search_name: str | None = None,
    aliases: list[str] | None = None,
) -> Company:
    """Insert or fetch by name/alias/ticker (case-insensitive). Merges aliases."""
    existing = await find_company_by_name_or_alias(session, name, ticker=ticker)
    if existing:
        changed = False
        if ticker and not existing.ticker:
            existing.ticker = ticker
            changed = True
        if sector and not existing.sector:
            existing.sector = sector
            changed = True
        if search_name and not existing.search_name:
            existing.search_name = search_name
            changed = True
        if aliases:
            merged = set(existing.aliases or []) | set(aliases) | {name}
            if existing.search_name:
                merged.add(existing.search_name)
            new_aliases = sorted(merged)
            if new_aliases != list(existing.aliases or []):
                existing.aliases = new_aliases
                changed = True
        if changed:
            session.add(existing)
            await session.flush()
        return existing

    aliases_set = set(aliases or []) | {name}
    if search_name:
        aliases_set.add(search_name)
    company = Company(
        name=name,
        ticker=ticker,
        sector=sector,
        search_name=search_name,
        aliases=sorted(aliases_set),
    )
    session.add(company)
    await session.flush()
    return company


# J4: tiny in-process TTL cache for Company-name lookups. On Neon free-tier
# cold the 4-clause OR + alias array probe takes ~13s; 6 dashboard endpoints
# each calling it tornadoes the page load. Cache lookups by lowercase
# (name, ticker) -> company_id for 60s. Hit path becomes a PK fetch (<1ms).
_COMPANY_ID_CACHE: dict[tuple[str, str | None], tuple[int, float]] = {}
_COMPANY_ID_CACHE_TTL = 60.0


async def find_company_by_name_or_alias(
    session: AsyncSession,
    name: str,
    *,
    ticker: str | None = None,
) -> Company | None:
    """Case-insensitive lookup by name, search_name, ticker, or alias.

    `ticker` (if given) is an additional matching path — useful when callers
    have both the human name AND a ticker symbol and want to disambiguate
    (e.g. "Samsung" vs "Samsung Heavy Industries"). Matches that hit on
    ticker OR name/alias are both returned (name wins on tie via order of
    clauses).
    """
    norm = _norm(name)
    cache_key = (norm, ticker.lower() if ticker else None)
    now = time.monotonic()
    hit = _COMPANY_ID_CACHE.get(cache_key)
    if hit is not None:
        company_id, expires = hit
        if expires > now:
            company = await session.get(Company, company_id)
            if company is not None:
                return company
        # Expired or row vanished — fall through to a fresh lookup.
        _COMPANY_ID_CACHE.pop(cache_key, None)

    clauses = [
        func.lower(Company.name) == norm,
        func.lower(Company.search_name) == norm,
        func.lower(Company.ticker) == norm,
        Company.aliases.any(name),  # exact alias match
    ]
    if ticker:
        clauses.append(func.lower(Company.ticker) == ticker.lower())
    stmt = select(Company).where(or_(*clauses))
    result = await session.execute(stmt)
    company = result.scalar_one_or_none()
    if company is not None and company.id is not None:
        _COMPANY_ID_CACHE[cache_key] = (company.id, now + _COMPANY_ID_CACHE_TTL)
    return company


async def list_companies_with_latest_scan(
    session: AsyncSession,
) -> list[dict[str, Any]]:
    """Return every company with its latest scan-as-primary summary.

    `has_data` is True iff at least one Scan row exists where this
    company was the primary AND status='completed'. Peer-only rows
    (companies that appeared in someone else's ecosystem but were never
    scanned as a primary themselves) report has_data=False.

    F1: lean projection — pulls signal_count via
    jsonb_array_length(extracted_signals) instead of dragging the whole
    JSONB blob across the wire.
    """
    # Latest completed Scan per primary_id.
    latest_scan_subq = (
        select(
            Scan.primary_id,
            func.max(Scan.completed_at).label("latest"),
        )
        .where(Scan.status == "completed")
        .group_by(Scan.primary_id)
        .subquery()
    )
    # Join to Scan to get its id, then to CompanyScan(scan_id, company_id)
    # so the signal_count comes from the row produced for the company in
    # its OWN scan — not from a peer-mode row from someone else's scan.
    latest_scan = (
        select(Scan.id.label("scan_id"), Scan.primary_id, Scan.completed_at)
        .join(
            latest_scan_subq,
            and_(
                Scan.primary_id == latest_scan_subq.c.primary_id,
                Scan.completed_at == latest_scan_subq.c.latest,
            ),
        )
        .subquery()
    )
    stmt = (
        select(
            Company.name,
            Company.ticker,
            Company.sector,
            Company.search_name,
            latest_scan.c.completed_at.label("scan_completed_at"),
            func.jsonb_array_length(CompanyScan.extracted_signals).label(
                "signal_count"
            ),
        )
        .outerjoin(latest_scan, latest_scan.c.primary_id == Company.id)
        .outerjoin(
            CompanyScan,
            and_(
                CompanyScan.scan_id == latest_scan.c.scan_id,
                CompanyScan.company_id == Company.id,
            ),
        )
        .order_by(Company.name.asc())
    )
    result = await session.execute(stmt)
    out: list[dict[str, Any]] = []
    for row in result.all():
        completed = row.scan_completed_at
        out.append(
            {
                "name": row.name,
                "ticker": row.ticker,
                "sector": row.sector,
                "search_name": row.search_name,
                "has_data": completed is not None,
                "signal_count": row.signal_count or 0,
                "last_scan_at": completed.isoformat() if completed else None,
            }
        )
    return out


# ---------------------------------------------------------------------------
# Ecosystem
# ---------------------------------------------------------------------------


def _next_daily_run_utc(
    *,
    now,
    hour: int,
    minute: int,
):
    """Return the next datetime in UTC at HH:MM strictly after `now`.

    If today's HH:MM is still in the future, that's the next run.
    Otherwise roll forward by one day.
    """
    from datetime import datetime, timedelta, timezone

    candidate = now.replace(
        hour=hour, minute=minute, second=0, microsecond=0, tzinfo=timezone.utc
    )
    if candidate <= now:
        candidate = candidate + timedelta(days=1)
    return candidate


async def upsert_schedule_config(
    session: AsyncSession,
    *,
    primary_id: int,
    frequency_hours: int = 24,
    scheduled_hour_utc: int | None = None,
    scheduled_minute_utc: int | None = None,
) -> ScheduleConfig:
    """K1: ensure a ScheduleConfig row exists for `primary_id`.

    Three call sites distinguished by argument shape:

    1. User picks a clock time on the ecosystem page → caller passes
       `scheduled_hour_utc` + `scheduled_minute_utc`. The row is
       (over)written with that anchor; next_run_at jumps to the next
       HH:MM UTC strictly after `now`.

    2. Scan launch (no clock args) — and a row already exists with a
       clock anchor: PRESERVE the existing anchor and roll next_run_at
       forward to the next HH:MM UTC. The user's picked time must NOT
       be clobbered just because they kicked off an instant scan.

    3. Scan launch (no clock args) — and no row exists (or the existing
       row has no anchor): fall back to the legacy interval mode,
       next_run_at = now + frequency_hours.

    Always sets enabled=True (the caller is opting the company in).
    """
    from datetime import datetime, timezone, timedelta

    now = datetime.now(timezone.utc)

    # Path 1: explicit clock anchor from the picker.
    if scheduled_hour_utc is not None and scheduled_minute_utc is not None:
        next_run = _next_daily_run_utc(
            now=now, hour=scheduled_hour_utc, minute=scheduled_minute_utc
        )
        insert_values = dict(
            primary_id=primary_id,
            frequency_hours=frequency_hours,
            enabled=True,
            scheduled_hour_utc=scheduled_hour_utc,
            scheduled_minute_utc=scheduled_minute_utc,
            last_run_at=None,
            next_run_at=next_run,
            created_at=now,
            updated_at=now,
        )
        update_set = {
            "enabled": True,
            "scheduled_hour_utc": scheduled_hour_utc,
            "scheduled_minute_utc": scheduled_minute_utc,
            "next_run_at": next_run,
            "updated_at": now,
        }
    else:
        # Paths 2/3: scan-launch path. Peek at the existing row so we
        # don't blow away a user-picked clock anchor.
        existing = (
            await session.execute(
                select(ScheduleConfig).where(
                    ScheduleConfig.primary_id == primary_id
                )
            )
        ).scalar_one_or_none()

        if (
            existing is not None
            and existing.scheduled_hour_utc is not None
            and existing.scheduled_minute_utc is not None
        ):
            # Path 2: preserve clock anchor, only advance next_run_at.
            next_run = _next_daily_run_utc(
                now=now,
                hour=existing.scheduled_hour_utc,
                minute=existing.scheduled_minute_utc,
            )
            insert_values = dict(
                primary_id=primary_id,
                frequency_hours=frequency_hours,
                enabled=True,
                scheduled_hour_utc=existing.scheduled_hour_utc,
                scheduled_minute_utc=existing.scheduled_minute_utc,
                last_run_at=now,
                next_run_at=next_run,
                created_at=now,
                updated_at=now,
            )
            update_set = {
                "enabled": True,
                "last_run_at": now,
                "next_run_at": next_run,
                "updated_at": now,
            }
        else:
            # Path 3: legacy interval mode.
            next_run = now + timedelta(hours=frequency_hours)
            insert_values = dict(
                primary_id=primary_id,
                frequency_hours=frequency_hours,
                enabled=True,
                scheduled_hour_utc=None,
                scheduled_minute_utc=None,
                last_run_at=now,
                next_run_at=next_run,
                created_at=now,
                updated_at=now,
            )
            update_set = {
                "enabled": True,
                "last_run_at": now,
                "next_run_at": next_run,
                "updated_at": now,
            }

    stmt = (
        pg_insert(ScheduleConfig.__table__)
        .values(**insert_values)
        .on_conflict_do_update(
            constraint="uq_schedule_primary",
            set_=update_set,
        )
        .returning(ScheduleConfig.__table__)
    )
    await session.execute(stmt)
    # Re-fetch the ORM object so caller can read .frequency_hours etc.
    return (
        await session.execute(
            select(ScheduleConfig).where(ScheduleConfig.primary_id == primary_id)
        )
    ).scalar_one()


async def upsert_ecosystem_edge(
    session: AsyncSession,
    *,
    primary_id: int,
    related_id: int,
    relation_type: str,
    source: str = "seed",
) -> None:
    """Insert (primary_id, related_id, relation_type) if not present."""
    stmt = pg_insert(EcosystemEdge.__table__).values(
        primary_id=primary_id,
        related_id=related_id,
        relation_type=relation_type,
        source=source,
    )
    stmt = stmt.on_conflict_do_nothing(
        index_elements=["primary_id", "related_id", "relation_type"]
    )
    await session.execute(stmt)


async def get_latest_company_scans_batch(
    session: AsyncSession, company_ids: list[int]
) -> dict[int, CompanyScan]:
    """Return {company_id: latest CompanyScan} for many companies in ONE query.

    HEAVY — pulls the whole row including raw_results + extracted_signals
    JSONB. Use only when the caller actually needs those columns (analyst
    extraction, news ranker). For "has_data + count" lookups prefer
    get_latest_company_scans_summary (F1).
    """
    if not company_ids:
        return {}
    latest_subq = (
        select(
            CompanyScan.company_id,
            func.max(CompanyScan.cached_at).label("latest"),
        )
        .where(CompanyScan.company_id.in_(company_ids))
        .group_by(CompanyScan.company_id)
        .subquery()
    )
    stmt = (
        select(CompanyScan)
        .join(
            latest_subq,
            and_(
                CompanyScan.company_id == latest_subq.c.company_id,
                CompanyScan.cached_at == latest_subq.c.latest,
            ),
        )
    )
    rows = (await session.execute(stmt)).scalars().all()
    return {r.company_id: r for r in rows}


async def get_latest_company_scans_summary(
    session: AsyncSession, company_ids: list[int]
) -> dict[int, dict[str, Any]]:
    """Lean projection: {company_id: {id, scan_id, cached_at, signal_count}}.

    F1: replaces the heavy _batch helper for has_data + signal_count
    lookups. Avoids transferring the ~1MB-per-row JSONB blobs.
    """
    if not company_ids:
        return {}
    latest_subq = (
        select(
            CompanyScan.company_id,
            func.max(CompanyScan.cached_at).label("latest"),
        )
        .where(CompanyScan.company_id.in_(company_ids))
        .group_by(CompanyScan.company_id)
        .subquery()
    )
    stmt = (
        select(
            CompanyScan.id,
            CompanyScan.scan_id,
            CompanyScan.company_id,
            CompanyScan.cached_at,
            func.jsonb_array_length(CompanyScan.extracted_signals).label("signal_count"),
        )
        .join(
            latest_subq,
            and_(
                CompanyScan.company_id == latest_subq.c.company_id,
                CompanyScan.cached_at == latest_subq.c.latest,
            ),
        )
    )
    rows = (await session.execute(stmt)).all()
    return {
        r.company_id: {
            "id": r.id,
            "scan_id": r.scan_id,
            "cached_at": r.cached_at,
            "signal_count": r.signal_count or 0,
        }
        for r in rows
    }


async def get_ecosystem(
    session: AsyncSession, primary_id: int
) -> dict[str, list[Company]]:
    """Return ecosystem grouped by relation_type."""
    stmt = (
        select(EcosystemEdge, Company)
        .join(Company, Company.id == EcosystemEdge.related_id)
        .where(EcosystemEdge.primary_id == primary_id)
        .order_by(Company.name.asc())
    )
    result = await session.execute(stmt)
    groups: dict[str, list[Company]] = {
        "competitor": [],
        "customer": [],
        "supplier": [],
        "adjacent": [],
    }
    for edge, company in result.all():
        groups.setdefault(edge.relation_type, []).append(company)
    return groups


async def get_ecosystem_with_edges(
    session: AsyncSession, primary_id: int,
    *, include_legacy: bool = False,
) -> dict[str, list[tuple[Company, EcosystemEdge]]]:
    """G6: same as get_ecosystem but returns the edge with each peer so
    callers can read EcosystemEdge.reason without a second query.

    H14: by default drops edges with reason IS NULL — those are legacy
    rows from before H6/G6 and pollute the PeerImpactMap. Set
    include_legacy=True to bypass this filter (admin / debug paths).
    """
    stmt = (
        select(EcosystemEdge, Company)
        .join(Company, Company.id == EcosystemEdge.related_id)
        .where(EcosystemEdge.primary_id == primary_id)
        .order_by(Company.name.asc())
    )
    if not include_legacy:
        stmt = stmt.where(EcosystemEdge.reason.is_not(None))
    result = await session.execute(stmt)
    groups: dict[str, list[tuple[Company, EcosystemEdge]]] = {
        "competitor": [],
        "customer": [],
        "supplier": [],
        "adjacent": [],
    }
    for edge, company in result.all():
        groups.setdefault(edge.relation_type, []).append((company, edge))
    return groups


# ---------------------------------------------------------------------------
# Company scans (the new "cache")
# ---------------------------------------------------------------------------


async def get_latest_company_scan(
    session: AsyncSession, company_id: int
) -> CompanyScan | None:
    stmt = (
        select(CompanyScan)
        .where(CompanyScan.company_id == company_id)
        .order_by(desc(CompanyScan.cached_at))
        .limit(1)
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def save_company_scan(
    session: AsyncSession,
    *,
    company_id: int,
    scan_id: int | None,
    raw_results: list[dict[str, Any]],
    query_count: int,
    result_count: int,
) -> CompanyScan:
    """Insert a new CompanyScan row. Old rows are kept for history."""
    row = CompanyScan(
        company_id=company_id,
        scan_id=scan_id,
        raw_results=raw_results,
        extracted_signals=[],
        query_count=query_count,
        result_count=result_count,
    )
    session.add(row)
    await session.flush()
    return row


async def update_extracted_signals(
    session: AsyncSession, company_scan_id: int, signals: list[dict[str, Any]]
) -> None:
    stmt = (
        select(CompanyScan).where(CompanyScan.id == company_scan_id).limit(1)
    )
    res = await session.execute(stmt)
    row = res.scalar_one_or_none()
    if row is None:
        return
    row.extracted_signals = signals
    session.add(row)
    await session.flush()


async def previous_extracted_signals(
    session: AsyncSession, company_id: int, exclude_scan_id: int | None = None
) -> list[dict[str, Any]]:
    """Return extracted signals from the most recent OTHER scan for change detection."""
    stmt = (
        select(CompanyScan)
        .where(CompanyScan.company_id == company_id)
        .order_by(desc(CompanyScan.cached_at))
    )
    if exclude_scan_id is not None:
        stmt = stmt.where(CompanyScan.id != exclude_scan_id)
    stmt = stmt.limit(1)
    res = await session.execute(stmt)
    row = res.scalar_one_or_none()
    return row.extracted_signals if row else []


# ---------------------------------------------------------------------------
# Scans
# ---------------------------------------------------------------------------


async def create_scan(
    session: AsyncSession, *, primary_id: int | None, intensity: str
) -> Scan:
    scan = Scan(primary_id=primary_id, intensity=intensity, status="running")
    session.add(scan)
    await session.flush()
    return scan


async def finalize_scan(
    session: AsyncSession,
    scan_id: int,
    *,
    status: str,
    summary: dict[str, Any] | None = None,
    contradictions: list[Any] | None = None,
    corroborations: list[Any] | None = None,
    completed_at: datetime | None = None,
) -> None:
    res = await session.execute(select(Scan).where(Scan.id == scan_id))
    scan = res.scalar_one_or_none()
    if not scan:
        return
    scan.status = status
    if summary is not None:
        scan.summary = summary
    if contradictions is not None:
        scan.contradictions = contradictions
    if corroborations is not None:
        scan.corroborations = corroborations
    if completed_at is not None:
        scan.completed_at = completed_at
    session.add(scan)
    await session.flush()
