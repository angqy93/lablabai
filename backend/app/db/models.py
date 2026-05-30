"""SQLModel tables for ConstraintAlpha.

Hybrid schema: normalized for company + ecosystem; JSONB for scan analytics.
See spec/SPEC.yaml > db_schema.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlmodel import Field, SQLModel


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Company(SQLModel, table=True):
    __tablename__ = "companies"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(index=True, unique=True)
    search_name: str | None = None
    ticker: str | None = Field(default=None, unique=True, index=True)
    sector: str | None = None
    aliases: list[str] = Field(
        default_factory=list,
        sa_column=Column(ARRAY(String), nullable=False, server_default="{}"),
    )
    created_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(DateTime(timezone=True), nullable=False, default=_utcnow),
    )
    # F8: stamped once when on-demand LLM ecosystem discovery has been attempted,
    # so we don't re-invoke the agent on every /api/ecosystem load.
    discovery_attempted_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    # J6: daily-cron opt-in. Cron iterates rows WHERE cron_enabled = true.
    cron_enabled: bool = Field(
        default=False,
        sa_column=Column(Boolean, nullable=False, server_default="false"),
    )


class EcosystemEdge(SQLModel, table=True):
    __tablename__ = "ecosystem_edges"
    __table_args__ = (
        UniqueConstraint("primary_id", "related_id", "relation_type", name="uq_eco_triple"),
        CheckConstraint(
            "relation_type in ('competitor','customer','supplier','adjacent')",
            name="ck_eco_relation_type",
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    primary_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
        )
    )
    related_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
        )
    )
    relation_type: str
    source: str = Field(default="seed")
    # G6: 1-sentence "why this peer sits in this bucket" (max ~15 words).
    # Populated by ecosystem_agent during discovery. NULL for legacy edges.
    reason: str | None = None


class Scan(SQLModel, table=True):
    __tablename__ = "scans"

    id: int | None = Field(default=None, primary_key=True)
    primary_id: int | None = Field(
        default=None,
        sa_column=Column(Integer, ForeignKey("companies.id"), nullable=True, index=True),
    )
    intensity: str = Field(default="high")
    status: str = Field(default="pending")
    started_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(DateTime(timezone=True), nullable=False, default=_utcnow),
    )
    completed_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    summary: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONB, nullable=True)
    )
    contradictions: list[Any] = Field(
        default_factory=list, sa_column=Column(JSONB, nullable=False, server_default="[]")
    )
    corroborations: list[Any] = Field(
        default_factory=list, sa_column=Column(JSONB, nullable=False, server_default="[]")
    )
    # G4: per-company {news_summary, opportunity, risk} cards keyed by name.
    narratives: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONB, nullable=True)
    )
    # G4: 2-hop discovery output from propagation_agent (discover mode).
    derived_plays: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONB, nullable=True)
    )
    # G6: per-peer {exposure_type, hops, severity, confidence, blurb,
    # supporting_signals} keyed by ticker. Populated by propagation peers mode.
    peer_exposures: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONB, nullable=True)
    )
    # J7: snapshot of the user's picker selection at scan-launch time.
    # Shape: {"competitors":[name,...], "customers":[...], "suppliers":[...],
    # "adjacent":[...]}. Read by /api/ecosystem to filter sidebar + map to
    # the same peers the user actually picked. NULL for legacy scans.
    picker_selection: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONB, nullable=True)
    )


class CompanyScan(SQLModel, table=True):
    """Per-company snapshot from a scan. Replaces the old per-file JSON cache."""

    __tablename__ = "company_scans"
    __table_args__ = (
        UniqueConstraint("scan_id", "company_id", name="uq_scan_company"),
        Index("ix_company_scans_company_latest", "company_id", "cached_at"),
    )

    id: int | None = Field(default=None, primary_key=True)
    scan_id: int | None = Field(
        default=None,
        sa_column=Column(
            Integer, ForeignKey("scans.id", ondelete="CASCADE"), nullable=True, index=True
        ),
    )
    company_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("companies.id"), nullable=False, index=True
        )
    )
    raw_results: list[Any] = Field(
        default_factory=list, sa_column=Column(JSONB, nullable=False, server_default="[]")
    )
    extracted_signals: list[Any] = Field(
        default_factory=list, sa_column=Column(JSONB, nullable=False, server_default="[]")
    )
    summary_cards: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONB, nullable=True)
    )
    result_count: int = Field(default=0)
    query_count: int = Field(default=0)
    cached_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(DateTime(timezone=True), nullable=False, default=_utcnow),
    )


class Bottleneck(SQLModel, table=True):
    __tablename__ = "bottlenecks"
    # L3: covering index for /api/brief: scan_id filter + severity sort.
    __table_args__ = (
        Index("ix_bottleneck_scan_severity", "scan_id", "severity"),
    )

    id: int | None = Field(default=None, primary_key=True)
    scan_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("scans.id", ondelete="CASCADE"), nullable=False, index=True
        )
    )
    layer: str | None = None
    description: str | None = None
    severity: float | None = None
    trend: str | None = None
    supporting_signals: list[str] = Field(
        default_factory=list, sa_column=Column(JSONB, nullable=False, server_default="[]")
    )
    confidence: float | None = None


class CompanyExposure(SQLModel, table=True):
    __tablename__ = "company_exposures"
    # L3: covering index for /api/brief beneficiaries/at_risk ordering.
    __table_args__ = (
        Index("ix_exposure_scan_severity", "scan_id", "severity"),
    )

    id: int | None = Field(default=None, primary_key=True)
    scan_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("scans.id", ondelete="CASCADE"), nullable=False, index=True
        )
    )
    company_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("companies.id"), nullable=False, index=True
        )
    )
    exposure_type: str | None = None
    severity: float | None = None
    reasoning: str | None = None


class NewsItem(SQLModel, table=True):
    __tablename__ = "news_items"
    __table_args__ = (
        UniqueConstraint("scan_id", "company_id", "dedupe_key", name="uq_news_dedupe"),
        # L3: covering index for GET /api/news/{company} — WHERE company_id
        # = ? ORDER BY importance_score DESC. Significant on the /news bulk
        # fetch (limit=200) and the dashboard's top-10 by-company pulls.
        Index("ix_news_company_score", "company_id", "importance_score"),
    )

    id: int | None = Field(default=None, primary_key=True)
    scan_id: int | None = Field(
        default=None,
        sa_column=Column(
            Integer, ForeignKey("scans.id", ondelete="CASCADE"), nullable=True, index=True
        ),
    )
    company_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("companies.id"), nullable=False, index=True
        )
    )
    source_class: str = Field(default="other")
    source: str | None = None
    source_credibility: float | None = None
    url: str
    headline: str
    snippet: str | None = None
    published_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    direction: str | None = None
    lens_id: str | None = None
    importance_score: float | None = None
    dedupe_key: str
    # G2: F10's full_text* columns removed — G1 now writes real article body
    # into raw_content uniformly, deep_fetch is no longer needed.
    created_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(DateTime(timezone=True), nullable=False, default=_utcnow),
    )


class DerivedExposure(SQLModel, table=True):
    """Second-order plays — tickers the primary's signals propagate to."""

    __tablename__ = "derived_exposures"

    id: int | None = Field(default=None, primary_key=True)
    scan_id: int = Field(
        sa_column=Column(Integer, ForeignKey("scans.id", ondelete="CASCADE"), nullable=False, index=True)
    )
    source_signal_id: str | None = Field(default=None, index=True)
    target_company_id: int | None = Field(
        default=None,
        sa_column=Column(Integer, ForeignKey("companies.id"), nullable=True, index=True),
    )
    target_ticker: str = Field(index=True)
    target_name: str
    exposure_type: str  # beneficiary | at_risk
    hops: int = Field(default=2)
    severity: float | None = None
    reasoning: str | None = None
    confidence: float | None = None
    created_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(DateTime(timezone=True), nullable=False, default=_utcnow),
    )


class Catalyst(SQLModel, table=True):
    """Upcoming catalysts that subscribers should be aware of: earnings,
    product launches, regulator decisions, investor days, scheduled filings."""

    __tablename__ = "catalysts"
    __table_args__ = (
        UniqueConstraint("company_id", "event_date", "kind", "summary", name="uq_catalyst_dedupe"),
    )

    id: int | None = Field(default=None, primary_key=True)
    company_id: int = Field(
        sa_column=Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    )
    event_date: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False, index=True)
    )
    kind: str  # earnings | regulator | product | investor_day | filing
    summary: str
    source_url: str | None = None
    confidence: float | None = None
    created_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(DateTime(timezone=True), nullable=False, default=_utcnow),
    )


class SignalHistory(SQLModel, table=True):
    """Append-only log of every signal we've ever emitted, plus the forward
    price reaction of the company. Powers the Calibration widget (P2.3)."""

    __tablename__ = "signal_history"

    id: int | None = Field(default=None, primary_key=True)
    signal_id: str = Field(index=True)
    company_id: int = Field(
        sa_column=Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    )
    scan_id: int | None = Field(
        default=None,
        sa_column=Column(Integer, ForeignKey("scans.id", ondelete="SET NULL"), nullable=True, index=True),
    )
    lens_id: str | None = None
    signal_type: str | None = Field(default=None, index=True)
    direction: str | None = Field(default=None, index=True)
    confidence: float | None = None
    headline: str | None = None
    headline_keywords: list[str] = Field(
        default_factory=list, sa_column=Column(JSONB, nullable=False, server_default="[]")
    )
    first_seen_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(DateTime(timezone=True), nullable=False, default=_utcnow, index=True),
    )
    price_t0: float | None = None
    price_30d: float | None = None
    price_90d: float | None = None
    return_30d: float | None = None
    return_90d: float | None = None


class Directory(SQLModel, table=True):
    """Universal US ticker directory mirrored from SEC EDGAR.

    Seeded by scripts/sync_sec_directory.py. Indexed by ticker for fast
    autocomplete on the picker. is_curated=True flags the head of the
    distribution we proactively support; everything else is long-tail.
    """

    __tablename__ = "directory"

    id: int | None = Field(default=None, primary_key=True)
    ticker: str = Field(index=True, unique=True)
    name: str = Field(index=True)
    cik: str | None = Field(default=None, index=True)
    sic: str | None = None
    exchange: str | None = None
    sector: str | None = None
    market_cap_tier: str | None = None  # mega | large | mid | small | micro
    is_curated: bool = Field(default=False, index=True)
    source: str = Field(default="sec")  # 'sec' | 'user' | 'llm'
    synced_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )


class ScheduleConfig(SQLModel, table=True):
    """Per-primary recurring-scan schedule. One row per primary company.

    The runtime cron lives external to the API process; it polls
    next_run_at <= now() and posts to /api/admin/scan/{primary}.
    """

    __tablename__ = "schedule_configs"
    __table_args__ = (
        UniqueConstraint("primary_id", name="uq_schedule_primary"),
    )

    id: int | None = Field(default=None, primary_key=True)
    primary_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
        )
    )
    frequency_hours: int = Field(default=24)
    enabled: bool = Field(default=True)
    # Optional clock-anchored daily cron. When both columns are set, the
    # cron worker reschedules next_run_at to the next occurrence of
    # HH:MM UTC instead of (now + frequency_hours). NULL means "use the
    # legacy interval-based scheduling".
    scheduled_hour_utc: int | None = Field(
        default=None, sa_column=Column(Integer, nullable=True)
    )
    scheduled_minute_utc: int | None = Field(
        default=None, sa_column=Column(Integer, nullable=True)
    )
    last_run_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    next_run_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    created_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(DateTime(timezone=True), nullable=False, default=_utcnow),
    )
    updated_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(DateTime(timezone=True), nullable=False, default=_utcnow),
    )


class DashboardSnapshot(SQLModel, table=True):
    """J1/J2: pre-materialised dashboard payload per (scan, company)."""

    __tablename__ = "dashboard_snapshots"
    __table_args__ = (
        UniqueConstraint("scan_id", "company_id", name="uq_dashboard_snap"),
        Index("ix_dash_snap_company_date", "company_id", "scan_date"),
    )

    id: int | None = Field(default=None, primary_key=True)
    scan_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("scans.id", ondelete="CASCADE"), nullable=False, index=True
        )
    )
    company_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("companies.id"), nullable=False, index=True
        )
    )
    scan_date: datetime = Field(
        sa_column=Column(Date, nullable=False, index=True)
    )
    payload: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSONB, nullable=False, server_default="{}"),
    )
    built_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(DateTime(timezone=True), nullable=False, default=_utcnow),
    )


class Recommendation(SQLModel, table=True):
    __tablename__ = "recommendations"
    __table_args__ = (
        UniqueConstraint("scan_id", "company_id", name="uq_recommendation_scan_company"),
    )

    id: int | None = Field(default=None, primary_key=True)
    scan_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("scans.id", ondelete="CASCADE"), nullable=False, index=True
        )
    )
    company_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("companies.id"), nullable=False, index=True
        )
    )
    verdict: str  # BUY | ACCUMULATE | HOLD | REDUCE | AVOID
    conviction: float | None = None  # 0..1
    time_horizon: str | None = None  # <30d | 30-90d | 90d-1y | >1y
    target_price: float | None = None
    stop_price: float | None = None
    thesis: str | None = None
    key_drivers: list[str] = Field(
        default_factory=list, sa_column=Column(JSONB, nullable=False, server_default="[]")
    )
    key_risks: list[str] = Field(
        default_factory=list, sa_column=Column(JSONB, nullable=False, server_default="[]")
    )
    created_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(DateTime(timezone=True), nullable=False, default=_utcnow),
    )
