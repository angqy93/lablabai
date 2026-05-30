"""Pydantic models for the ConstraintAlpha pipeline."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class Tier(str, Enum):
    EARLY = "early"
    CONFIRM = "confirm"
    STRUCTURAL = "structural"


class LensID(str, Enum):
    # R3 (v0.10.2): consolidated 9 → 5 lenses.
    SOCIAL = "social"
    NEWS = "news"
    INDUSTRY = "industry"
    FUNDAMENTALS = "fundamentals"
    CONTEXT = "context"


LENS_TIER: dict[LensID, Tier] = {
    LensID.SOCIAL: Tier.EARLY,
    LensID.NEWS: Tier.EARLY,
    LensID.INDUSTRY: Tier.CONFIRM,
    LensID.FUNDAMENTALS: Tier.STRUCTURAL,
    LensID.CONTEXT: Tier.STRUCTURAL,
}


# R3: legacy → new lens id mapping. Old scans persisted lens_id values from
# the 9-lens taxonomy; readers normalise via this map so historical rows render
# under the new buckets without a DB rewrite.
LEGACY_LENS_MAP: dict[str, str] = {
    "social": "social",
    "sentiment": "news",
    "insider": "news",
    "news": "news",
    "technical": "industry",
    "pricing": "industry",
    "competitive": "industry",
    "industry": "industry",
    "financial": "fundamentals",
    "fundamentals": "fundamentals",
    "macro": "context",
    "workforce": "context",
    "context": "context",
}


def normalise_lens_id(lens_id: str | None) -> str:
    """Return the canonical (5-lens) id for a possibly-legacy lens_id.

    Tolerates the `lensid.` enum-repr prefix that snuck into earlier scan
    rows so callers don't need to strip it themselves before lookup.
    """
    if not lens_id:
        return ""
    key = lens_id.lower().removeprefix("lensid.")
    return LEGACY_LENS_MAP.get(key, key)


class SourceType(str, Enum):
    SERP_NEWS = "serp_news"
    SERP_WEB = "serp_web"
    WEB_SCRAPER = "web_scraper"
    BROWSER = "browser"
    WEB_UNLOCKER = "web_unlocker"


# ---------------------------------------------------------------------------
# Scraping models
# ---------------------------------------------------------------------------

class ScrapeQuery(BaseModel):
    query_id: str
    company_name: str
    company_ticker: str | None = None
    lens_id: LensID
    tier: Tier
    source_type: SourceType
    query_text: str
    priority: int = 1
    time_range: str | None = None  # "d"=24h, "w"=week, "m"=month; None=default
    # G1: per-SERP article-scrape depth. Set by the query generator from the
    # scan intensity (low=1, medium=2, high=3). Ignored for non-SERP queries.
    serp_scrape_depth: int = 3


class ScrapeResult(BaseModel):
    query_id: str
    company_name: str
    lens_id: LensID
    tier: Tier
    source_type: SourceType
    url: str
    title: str
    snippet: str
    raw_content: str | None = None
    source_name: str = ""
    source_credibility: float = 0.5  # 0.0-1.0, set by domain lookup
    article_urls: list[str] = Field(default_factory=list)  # extracted from SERP results
    scraped_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


# ---------------------------------------------------------------------------
# Ecosystem models
# ---------------------------------------------------------------------------

class Company(BaseModel):
    name: str
    ticker: str | None = None
    sector: str = ""
    search_name: str | None = None  # shorter/common name for search queries
    relation_type: Literal[
        "primary", "competitor", "customer", "supplier", "adjacent"
    ] = "primary"


class Ecosystem(BaseModel):
    primary_company: Company
    competitors: list[Company] = Field(default_factory=list)
    customers: list[Company] = Field(default_factory=list)
    suppliers: list[Company] = Field(default_factory=list)
    adjacent: list[Company] = Field(default_factory=list)

    def all_companies(self) -> list[Company]:
        return (
            [self.primary_company]
            + self.competitors
            + self.customers
            + self.suppliers
            + self.adjacent
        )


# ---------------------------------------------------------------------------
# Signal models
# ---------------------------------------------------------------------------

class Signal(BaseModel):
    signal_id: str
    company_name: str
    lens_id: LensID
    tier: Tier
    headline: str
    detail: str
    signal_type: str
    direction: Literal["positive", "negative", "neutral"]
    confidence: float = Field(ge=0.0, le=1.0)
    source_urls: list[str] = Field(default_factory=list)
    company_mentions: list[str] = Field(default_factory=list)
    change_type: str | None = None  # new, unchanged, direction_change, confidence_shift, disappeared


class Bottleneck(BaseModel):
    layer: str
    description: str
    severity: float = Field(ge=0.0, le=1.0)
    trend: Literal["worsening", "stable", "improving"]
    supporting_signals: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)


class CompanyExposure(BaseModel):
    company_name: str
    exposure_type: Literal["beneficiary", "at_risk", "neutral"]
    severity: float = Field(ge=0.0, le=1.0)
    reasoning: str


class Contradiction(BaseModel):
    """Two signals that disagree — surfaced as first-class concept."""
    signal_a_id: str
    signal_b_id: str
    company_a: str
    company_b: str
    lens_a: str
    lens_b: str
    description: str


class CoordinatorResult(BaseModel):
    bottlenecks: list[Bottleneck] = Field(default_factory=list)
    exposures: list[CompanyExposure] = Field(default_factory=list)
    contradictions: list[Contradiction] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Lens-grouped results
# ---------------------------------------------------------------------------

class LensResult(BaseModel):
    """Signals grouped under a single lens for one company."""
    lens_id: LensID
    tier: Tier
    signals: list[Signal] = Field(default_factory=list)
    signal_count: int = 0
    dominant_direction: Literal["positive", "negative", "neutral", "mixed"] = "neutral"
    avg_confidence: float = 0.0


class CompanyReport(BaseModel):
    """All lens results for a single company."""
    company_name: str
    company_ticker: str | None = None
    lenses: list[LensResult] = Field(default_factory=list)
    total_signals: int = 0


class ScanSummary(BaseModel):
    """Top-level consolidated summary across all companies and lenses."""
    headline: str = ""
    overall_direction: Literal["positive", "negative", "neutral", "mixed"] = "neutral"
    key_risks: list[str] = Field(default_factory=list)
    key_opportunities: list[str] = Field(default_factory=list)
    bottlenecks: list[Bottleneck] = Field(default_factory=list)
    exposures: list[CompanyExposure] = Field(default_factory=list)
    contradictions: list[Contradiction] = Field(default_factory=list)


class ScanReport(BaseModel):
    """Full scan output — summary on top, per-company lens breakdowns below."""
    scan_id: str
    status: Literal["pending", "running", "completed", "failed"] = "completed"
    summary: ScanSummary = Field(default_factory=ScanSummary)
    ecosystem: Ecosystem | None = None
    company_reports: list[CompanyReport] = Field(default_factory=list)
    total_signals: int = 0


# ---------------------------------------------------------------------------
# API request / response
# ---------------------------------------------------------------------------

class ScanRequest(BaseModel):
    company_name: str
    company_ticker: str | None = None
    intensity: Literal["low", "medium", "high"] = "high"
    custom_keywords: list[str] = Field(default_factory=list)
    additional_companies: list[Company] = Field(
        default_factory=list,
        description="Extra companies the user wants included in the scan",
    )
    # H6: when true, skip the ecosystem_agent LLM call and build the
    # Ecosystem directly from additional_companies. Frontend should set
    # this true whenever the user came from the /ecosystem picker.
    use_picker_only: bool = False
    # R7 (v0.10.2): user-selected lens subset. None / empty = all 5 lenses.
    lenses: list[str] | None = None


class ScanStatus(BaseModel):
    scan_id: str
    status: Literal["pending", "running", "completed", "failed"]
    phase: str = ""
    progress: float = 0.0
    total_results: int = 0
    signals_found: int = 0
    ecosystem: Ecosystem | None = None
    signals: list[Signal] = Field(default_factory=list)
    coordinator_result: CoordinatorResult | None = None
    error: str | None = None
