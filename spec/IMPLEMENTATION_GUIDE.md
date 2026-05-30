# ConstraintAlpha — Complete Implementation Guide

> **Version**: 2.0 — Hackathon Submission  
> **Last Updated**: May 27, 2026  
> **Track**: Finance & Market Intelligence  
> **Product**: Enterprise Supply Chain Intelligence Platform

---

## Executive Summary

**The Enterprise Problem We Solve:**

Finance teams making supplier risk, procurement, and investment decisions rely on data that's weeks old by the time it reaches them. Earnings calls, SEC filings, news, and social signals exist across hundreds of sources — but synthesizing them into actionable intelligence takes analysts 40+ hours per company.

**Our Solution:**

ConstraintAlpha is a multi-agent intelligence platform that ingests live web data across news, filings, social, and pricing sources, extracts structured signals, and detects supply chain bottlenecks before they become consensus — delivering the "alternative data at the coverage and frequency real decisions require."

**Why Bright Data is Essential:**

The web is the largest source of financial intelligence, but it's designed to block automated access. Bright Data's infrastructure (SERP API, Web Scraper, Browser API, Web Unlocker) is the only way to reliably access this data at enterprise scale without breaking. Without Bright Data, this product cannot exist.

---

## Table of Contents

### Part I: Problem & Solution
1. [Enterprise Problem Statement](#1-enterprise-problem-statement)
2. [Solution Architecture](#2-solution-architecture)
3. [Why Bright Data is Required](#3-why-bright-data-is-required)

### Part II: Intelligence Design
4. [Structured Intelligence Objects](#4-structured-intelligence-objects)
5. [User Flow & 6 Screens](#5-user-flow--6-screens)
6. [Data Models](#6-data-models)

### Part III: Data Ingestion
7. [Scraping Strategy — Where to Scrape](#7-scraping-strategy--where-to-scrape)
8. [Alternative Data Pipelines](#8-alternative-data-pipelines)

### Part IV: Agentic System
9. [Agentic Pipeline — How Data Becomes Intelligence](#9-agentic-pipeline--how-data-becomes-intelligence)
10. [Agent Flow Diagrams](#10-agent-flow-diagrams)

### Part V: Implementation
11. [API Endpoints](#11-api-endpoints)
12. [Frontend Implementation](#12-frontend-implementation)
13. [Demo Mode](#13-demo-mode)
14. [Deployment](#14-deployment)
15. [Implementation Checklist](#15-implementation-checklist)

### Part VI: Appendix
- [Signal Type Taxonomy](#appendix-signal-type-taxonomy)
- [Hackathon Compliance](#appendix-hackathon-compliance)

---

## 1. Enterprise Problem Statement

### 1.1 Who This Is For

**Primary Users:**
- **Buy-side analysts** covering semiconductor, tech, manufacturing sectors
- **Procurement teams** managing supplier risk in complex supply chains
- **Competitive intelligence teams** tracking competitor pricing and capacity
- **Risk managers** monitoring vendor financial health

### 1.2 The Problem We Solve

| Current Reality | What They Need |
|-----------------|----------------|
| Analysts spend 40+ hours/week reading news, filings, social | Intelligence delivered in minutes |
| Data reflects last week's export, not right now | Real-time signals as events happen |
| Single-company analysis misses supply chain connections | Cross-company bottleneck detection |
| Unstructured data across 50+ sources | Structured intelligence objects ready for decisions |
| Manual synthesis of conflicting signals | AI-powered signal extraction with confidence scores |

### 1.3 The Enterprise Outcome

**Before ConstraintAlpha:**
> "We found out about the HBM memory shortage 3 weeks after it started impacting our suppliers. By then, procurement costs had already spiked 15%."

**After ConstraintAlpha:**
> "ConstraintAlpha detected the HBM capacity constraint 2 weeks before it became consensus news. We secured contracts at pre-spike pricing, saving $2.3M."

---

## 2. Solution Architecture

### 2.1 High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                              CONSTRAINTALPHA ARCHITECTURE                       │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                 │
│  ┌─────────────┐         ┌─────────────────────────────────────────────────┐   │
│  │   FRONTEND  │         │                    BACKEND                      │   │
│  │   (React)   │ ◄─────► │                   (FastAPI)                     │   │
│  │             │  HTTP   │                                                 │   │
│  │  - Search   │  & WS   │  ┌──────────────────────────────────────────┐  │   │
│  │  - Ecosystem│         │  │           SCAN ORCHESTRATOR              │  │   │
│  │  - Lenses   │         │  │                                          │  │   │
│  │  - Scan     │         │  │  ┌─────────┐ ┌─────────┐ ┌─────────┐    │  │   │
│  │  - Dashboard│         │  │  │ Agent 1 │ │ Agent 2 │ │ Agent N │    │  │   │
│  │             │         │  │  │ Company │ │ Company │ │ Company │    │  │   │
│  └─────────────┘         │  │  └────┬────┘ └────┬────┘ └────┬────┘    │  │   │
│                          │  │       │           │           │          │  │   │
│                          │  │       ▼           ▼           ▼          │  │   │
│                          │  │  ┌────────────────────────────────────┐  │  │   │
│                          │  │  │         COORDINATOR AGENT          │  │  │   │
│                          │  │  │   (Cross-Company Analysis)         │  │  │   │
│                          │  │  └────────────────────────────────────┘  │  │   │
│                          │  └──────────────────────────────────────────┘  │   │
│                          │                                                 │   │
│                          │  ┌──────────────────────────────────────────┐  │   │
│                          │  │              EXTERNAL SERVICES           │  │   │
│                          │  │                                          │  │   │
│                          │  │  ┌──────────┐ ┌──────────┐ ┌──────────┐ │  │   │
│                          │  │  │  BRIGHT  │ │ DEEPSEEK │ │  YAHOO   │ │  │   │
│                          │  │  │   DATA   │ │  (LLM)   │ │ FINANCE  │ │  │   │
│                          │  │  └──────────┘ └──────────┘ └──────────┘ │  │   │
│                          │  └──────────────────────────────────────────┘  │   │
│                          │                                                 │   │
│                          │  ┌──────────────────────────────────────────┐  │   │
│                          │  │              DATA STORES                 │  │   │
│                          │  │  ┌──────────┐         ┌──────────┐      │  │   │
│                          │  │  │ POSTGRES │         │  REDIS   │      │  │   │
│                          │  │  │ (persist)│         │ (cache)  │      │  │   │
│                          │  │  └──────────┘         └──────────┘      │  │   │
│                          │  └──────────────────────────────────────────┘  │   │
│                          └─────────────────────────────────────────────────┘   │
│                                                                                 │
└─────────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 Component Responsibilities

| Component | Responsibility |
|-----------|---------------|
| **Frontend** | User interface for search, configuration, scan progress, dashboards |
| **Scan Orchestrator** | Coordinates the 6-phase scan pipeline |
| **Company Agents** | Per-company scraping and signal extraction (parallel) |
| **Coordinator Agent** | Cross-company analysis: bottlenecks, inefficiencies, exposures |
| **Bright Data** | Web scraping across SERP, news, social media |
| **DeepSeek** | LLM for ecosystem discovery, signal extraction, analysis |
| **Yahoo Finance** | Stock price data (15-min delayed) |
| **PostgreSQL** | Permanent storage of scan results, signals |
| **Redis** | Caching layer for scrape results, stock data |

---

## 3. Why Bright Data is Required

### 3.1 The Web Access Problem

Enterprise financial intelligence lives across hundreds of websites that actively block automated access:

| Source Type | Why It's Blocked | Why It's Essential |
|-------------|------------------|-------------------|
| Google News/SERP | Rate limits, CAPTCHA, IP blocks | Real-time news is the fastest signal source |
| Twitter/X | Auth walls, anti-bot detection | Earnings reactions happen here first |
| Reddit | API limits, rendering | Retail sentiment at scale |
| LinkedIn | Aggressive bot detection | Job postings = hiring/layoff signals |
| SEC EDGAR | Rate limits, structure changes | Official filings = ground truth |
| Industry sites (SemiAnalysis) | Paywalls, anti-scraping | Deep technical analysis unavailable elsewhere |

**Without Bright Data, this product cannot exist.** Traditional scraping would be blocked within hours.

### 3.2 Bright Data Products We Use

| Bright Data Product | Our Use Case | Why This Product |
|--------------------|--------------|------------------|
| **SERP API** | Google News, Google Search for earnings, capacity, pricing news | Structured search results without CAPTCHA |
| **Web Scraper API** | SeekingAlpha transcripts, SEC filings, TrendForce pricing | Pre-built extractors for complex sites |
| **Web Unlocker** | SemiAnalysis, protected industry sites | Bypasses anti-bot on high-value sources |
| **Browser API (Scraping Browser)** | Twitter, Reddit, LinkedIn | Full JS rendering for dynamic content |

### 3.3 Data Freshness Requirements

| Data Type | Required Freshness | Bright Data Enables |
|-----------|-------------------|-------------------|
| Earnings news | < 5 minutes | SERP API returns news within minutes of publication |
| Social sentiment | < 15 minutes | Browser API captures real-time Twitter/Reddit |
| SEC filings | < 1 hour | Web Scraper monitors EDGAR continuously |
| Pricing data | < 4 hours | Web Scraper pulls TrendForce, DRAMeXchange |
| Job postings | < 24 hours | Browser API scrapes LinkedIn job boards |

---

## 4. Structured Intelligence Objects

### 4.1 What Are Intelligence Objects?

The hackathon requires "combining signals from multiple live sources into **structured intelligence objects**." This is our core output.

An Intelligence Object is a machine-readable, confidence-scored insight synthesized from multiple raw sources.

### 4.2 Intelligence Object Types

| Object Type | What It Contains | Enterprise Use |
|-------------|-----------------|----------------|
| **Signal** | Single extracted insight (headline, detail, confidence, sources) | Feed into dashboards, alerts |
| **Bottleneck** | Supply/demand imbalance across companies (layer, severity, trend) | Procurement planning, risk |
| **Inefficiency** | Market narrative vs. reality divergence | Investment alpha |
| **Company Exposure** | How a company is affected by a bottleneck (beneficiary/at-risk) | Portfolio positioning |
| **Risk Score** | Aggregated supplier/vendor financial health | Vendor management |

### 4.3 Signal Taxonomy

Signals are classified into types that map directly to enterprise decisions:

| Category | Signal Types | Decision Impact |
|----------|-------------|-----------------|
| **Capacity** | capacity_expansion, capacity_constraint | Procurement timing |
| **Pricing** | price_increase, price_decrease | Contract negotiation |
| **Demand** | demand_strong, demand_weak | Inventory planning |
| **Regulatory** | regulatory_risk, regulatory_benefit | Compliance, M&A |
| **Financial** | earnings_beat, earnings_miss, guidance_raised, guidance_lowered | Investment |
| **Competitive** | competitive_win, competitive_loss, partnership | Strategy |
| **Sentiment** | sentiment_bullish, sentiment_bearish | Market timing |

---

## 5. User Flow (6 Screens)

### 5.1 Six-Screen Flow

```
Screen 1: Company Search
    User enters "Micron" or clicks popular pick
                ↓
Screen 2: Ecosystem Discovery
    AI discovers: competitors, customers, suppliers, adjacent
    User can edit the list
                ↓
Screen 3: Signal Lens Configuration
    User configures 9 lenses (toggle, intensity, keywords)
    Presets auto-applied based on company sector
                ↓
Screen 4: Scan Progress
    Real-time agent trace showing 6 phases
    WebSocket updates every step
                ↓
Screen 5: Overview Dashboard
    Bottleneck detection, inefficiency detection
    Company exposure matrix (beneficiary/at-risk)
                ↓
Screen 6: Company Dashboard
    Per-company signals, stock data, competitor intel
    Risks, opportunities, analyst questions
```

### 5.2 The 9 Signal Lenses (3-Tier Temporal Architecture)

Lenses are organized by **lead time** — how far in advance they typically signal changes:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                     TIER 1: EARLY WARNING (2-72 hours)                      │
│                                                                             │
│  ┌───────────────┐   ┌───────────────┐   ┌───────────────┐                 │
│  │ SOCIAL PULSE  │   │   SENTIMENT   │   │    INSIDER    │                 │
│  │ Twitter/Reddit│   │ Analyst tone  │   │   Form 4s     │                 │
│  │ 2-24h lead    │   │ 12-72h lead   │   │ 24-72h lead   │                 │
│  └───────┬───────┘   └───────┬───────┘   └───────┬───────┘                 │
│          │                   │                   │                          │
│          └───────────────────┼───────────────────┘                          │
│                              ▼                                              │
├─────────────────────────────────────────────────────────────────────────────┤
│                     TIER 2: CONFIRMATION (1-14 days)                        │
│                                                                             │
│  ┌───────────┐  ┌───────────┐  ┌───────────┐  ┌───────────┐                │
│  │ TECHNICAL │  │  PRICING  │  │COMPETITIVE│  │ WORKFORCE │                │
│  │ Capacity  │  │ ASP/Leads │  │ Mkt share │  │  Hiring   │                │
│  │ 1-7d lead │  │ 1-14d lead│  │ 3-14d lead│  │ 7-30d lead│                │
│  └─────┬─────┘  └─────┬─────┘  └─────┬─────┘  └─────┬─────┘                │
│        │              │              │              │                       │
│        └──────────────┴──────────────┴──────────────┘                       │
│                              │                                              │
│                              ▼                                              │
├─────────────────────────────────────────────────────────────────────────────┤
│                     TIER 3: STRUCTURAL (30-90 days)                         │
│                                                                             │
│  ┌─────────────────┐   ┌─────────────────┐                                 │
│  │    FINANCIAL    │   │ MACRO/POLITICAL │                                 │
│  │  Earnings, 10-K │   │ Tariffs, Geo    │                                 │
│  │  30-90d confirm │   │ 30-90d confirm  │                                 │
│  └─────────────────┘   └─────────────────┘                                 │
└─────────────────────────────────────────────────────────────────────────────┘
```

**The 9 Lenses:**

| # | Lens | Tier | Lead Time | What It Captures | Key Signal Types |
|---|------|------|-----------|------------------|------------------|
| 1 | **Social Pulse** | Early | 2-24h | Twitter, Reddit, viral content | `social_spike`, `meme_momentum`, `influencer_alert` |
| 2 | **Sentiment Shift** | Early | 12-72h | Analyst tone, media narrative | `sentiment_bullish`, `sentiment_bearish`, `narrative_change` |
| 3 | **Insider Activity** | Early | 24-72h | Form 4 filings, unusual options | `insider_buy`, `insider_sell`, `options_unusual` |
| 4 | **Technical Capacity** | Confirm | 1-7d | Production, yield, utilization | `capacity_expansion`, `capacity_constraint`, `yield_change` |
| 5 | **Pricing Dynamics** | Confirm | 1-14d | ASP, lead times, contracts | `price_increase`, `price_decrease`, `lead_time_change` |
| 6 | **Competitive Position** | Confirm | 3-14d | Market share, wins/losses | `competitive_win`, `competitive_loss`, `partnership` |
| 7 | **Workforce Signals** | Confirm | 7-30d | Hiring, layoffs, key moves | `hiring_surge`, `hiring_freeze`, `executive_departure` |
| 8 | **Financial Fundamentals** | Structural | 30-90d | Earnings, guidance, debt | `earnings_beat`, `earnings_miss`, `guidance_raised`, `guidance_lowered` |
| 9 | **Macro Environment** | Structural | 30-90d | Tariffs, sanctions, logistics | `regulatory_risk`, `regulatory_benefit`, `supply_disruption` |

**Tier-Based Thresholds:**

| Tier | Confidence Threshold | Recency Decay | Weight in Risk Score |
|------|---------------------|---------------|---------------------|
| Early Warning | ≥0.55 (noise expected) | 2-24h half-life | 25% |
| Confirmation | ≥0.70 (clearer signals) | 3-14d half-life | 45% |
| Structural | ≥0.80 (high reliability) | 30-90d half-life | 30% |

**Signal Confidence Calculation:**
```
signal_confidence = base_confidence × source_weight × recency_factor × corroboration_bonus

Where:
- base_confidence: LLM extraction confidence (0.0-1.0)
- source_weight: Official filings (1.0), Industry analyst (0.9), News (0.8), Social (0.6)
- recency_factor: exp(-hours_old / decay_hours)
- corroboration_bonus: 1.0 + (0.05 × other_sources_count), max 1.25
```

**Cross-Tier Signal Propagation:**

When signals appear in one tier, watch for confirmation in the next:

| When This Happens | Watch For | Expected Delay |
|-------------------|-----------|----------------|
| Social Pulse spike | Sentiment Shift confirmation | 24-48 hours |
| Sentiment turns negative | Pricing/Technical impact | 7-14 days |
| Insider buying surge | Financial earnings beat | 30-60 days |
| Workforce hiring freeze | Competitive loss signals | 14-30 days |
| Macro tariff news | Pricing/Technical adjustment | 7-30 days |

**Tier Divergence = Alpha Opportunity:**

| Divergence Pattern | Meaning | Action |
|--------------------|---------|--------|
| Tier 1 bullish + Tier 3 neutral | Early momentum, not priced in | Watch for confirmation |
| Tier 1 bearish + Tier 3 bullish | Fear-driven, fundamentals solid | Potential opportunity |
| Tier 2 constraint + Tier 1 quiet | Market hasn't noticed yet | **High alpha signal** |
| All tiers aligned bearish | Confirmed risk | Risk mitigation urgent |

### 5.3 Screen Details

**Screen 1: Company Search**
- Search input with autocomplete
- Popular picks grid (Nvidia, Micron, Tesla, Apple, etc.)
- Recent searches (localStorage)

**Screen 2: Ecosystem Discovery**
- Supply chain position diagram
- Company cards grouped by category
- Edit capability to add/remove companies

**Screen 3: Signal Lens Configuration**
- 3x3 grid of lens cards organized by tier (Early/Confirm/Structural)
- Toggle switches per lens with intensity slider (Low/Medium/High)
- Custom keyword input per lens
- Tier color coding: Red (Early), Yellow (Confirm), Blue (Structural)

**Screen 4: Scan Progress**
- 6 phase cards with real-time progress
- Per-company progress grid
- Live counters (sources scraped, signals found)
- WebSocket updates every step

**Screen 5: Overview Dashboard**
- Bottleneck detection card (the key insight)
- Inefficiency detection card (market vs reality)
- Exposure matrix (beneficiary/at-risk classification)
- Cross-company signal feed

**Screen 6: Company Dashboard**
- Stock chart with price and volume
- Market position card (beneficiary/at-risk + reasoning)
- Signal feed grouped by lens
- Risks, opportunities, and analyst questions

---

## 6. Data Models

### 6.1 Company & Ecosystem Models

**Field Constraints:**
| Field | Type | Constraints | Example |
|-------|------|------------|---------|
| `id` | UUID v4 | Auto-generated, unique | `"a1b2c3d4-..."` |
| `name` | string | 2-100 chars, required | `"Micron Technology"` |
| `ticker` | string | 1-5 uppercase, optional | `"MU"` |
| `sector` | enum | From 11 GICS sectors | `"Information Technology"` |
| `relation_type` | enum | 4 values | `"competitor"` |
| `reason` | string | 10-200 chars, LLM-generated | `"Both produce DRAM/NAND"` |

```python
from pydantic import BaseModel, Field, field_validator
from datetime import datetime
from typing import Literal
import re

GICS_SECTORS = [
    "Information Technology", "Health Care", "Financials", "Consumer Discretionary",
    "Communication Services", "Industrials", "Consumer Staples", "Energy",
    "Utilities", "Real Estate", "Materials"
]

class Company(BaseModel):
    id: str = Field(..., pattern=r'^[a-f0-9\-]{36}$')
    name: str = Field(..., min_length=2, max_length=100)
    ticker: str | None = Field(None, pattern=r'^[A-Z]{1,5}$')
    sector: str = Field(..., description="GICS sector")
    
    @field_validator('sector')
    def validate_sector(cls, v):
        if v not in GICS_SECTORS:
            raise ValueError(f'Sector must be one of {GICS_SECTORS}')
        return v
    
class EcosystemRelation(BaseModel):
    company: Company
    relation_type: Literal["competitor", "customer", "supplier", "adjacent"]
    reason: str = Field(..., min_length=10, max_length=200)

class Ecosystem(BaseModel):
    id: str = Field(..., pattern=r'^[a-f0-9\-]{36}$')
    primary_company: Company
    competitors: list[Company] = Field(default_factory=list, max_length=10)
    customers: list[Company] = Field(default_factory=list, max_length=10)
    suppliers: list[Company] = Field(default_factory=list, max_length=10)
    adjacent: list[Company] = Field(default_factory=list, max_length=5)
    created_at: datetime
```

### 6.2 Signal Models

**Signal Field Constraints:**
| Field | Type | Range/Constraints | Validation |
|-------|------|-------------------|------------|
| `confidence` | float | 0.0-1.0 | Reject if < lens threshold |
| `headline` | string | 20-150 chars | Must be declarative sentence |
| `detail` | string | 50-500 chars | 2-3 sentences |
| `signal_type` | enum | 24 values | Must match lens category |
| `direction` | enum | 3 values | Derived from signal_type |
| `source_urls` | list[str] | 1-10 URLs | Must be valid HTTP(S) |
| `company_mentions` | list[str] | 0-15 companies | Cross-reference ecosystem |

```python
class Signal(BaseModel):
    signal_id: str = Field(..., pattern=r'^sig_[a-f0-9]{12}$')
    company_id: str = Field(..., pattern=r'^[a-f0-9\-]{36}$')
    lens_id: Literal[
        # Tier 1: Early Warning
        "social", "sentiment", "insider",
        # Tier 2: Confirmation  
        "technical", "pricing", "competitive", "workforce",
        # Tier 3: Structural
        "financial", "macro"
    ]
    tier: Literal["early", "confirm", "structural"]
    headline: str = Field(..., min_length=20, max_length=150)
    detail: str = Field(..., min_length=50, max_length=500)
    signal_type: Literal[
        # Tier 1: Early Warning signals
        "social_spike", "meme_momentum", "influencer_alert",
        "sentiment_bullish", "sentiment_bearish", "narrative_change",
        "insider_buy", "insider_sell", "options_unusual",
        # Tier 2: Confirmation signals
        "capacity_expansion", "capacity_constraint", "yield_change",
        "price_increase", "price_decrease", "lead_time_change",
        "competitive_win", "competitive_loss", "partnership",
        "hiring_surge", "hiring_freeze", "executive_departure",
        # Tier 3: Structural signals
        "earnings_beat", "earnings_miss", "guidance_raised", "guidance_lowered",
        "regulatory_risk", "regulatory_benefit", "supply_disruption"
    ]
    direction: Literal["positive", "negative", "neutral"]
    impact: str = Field(..., min_length=10, max_length=200)
    confidence: float = Field(..., ge=0.0, le=1.0)
    source_urls: list[str] = Field(..., min_length=1, max_length=10)
    company_mentions: list[str] = Field(default_factory=list, max_length=15)
    timestamp: datetime
    
    @field_validator('source_urls')
    def validate_urls(cls, v):
        for url in v:
            if not re.match(r'^https?://[\w\-\.]+\.\w+', url):
                raise ValueError(f'Invalid URL: {url}')
        return v
```

### 6.3 Coordinator Output Models

**Bottleneck & Exposure Constraints:**
| Field | Type | Range | Interpretation |
|-------|------|-------|----------------|
| `severity` | float | 0.0-0.3: Low, 0.3-0.6: Medium, 0.6-0.85: High, 0.85-1.0: Critical | Alert thresholds |
| `confidence` | float | <0.65: Tentative, 0.65-0.80: Moderate, >0.80: Strong | Display prominence |
| `trend` | enum | 3 values | Arrow icon direction |
| `min_signals` | int | ≥3 | Minimum signals to declare bottleneck |

```python
class Bottleneck(BaseModel):
    bottleneck_id: str = Field(..., pattern=r'^btl_[a-f0-9]{8}$')
    layer: str = Field(..., min_length=3, max_length=50)
    description: str = Field(..., min_length=50, max_length=300)
    severity: float = Field(..., ge=0.0, le=1.0)
    trend: Literal["worsening", "stable", "improving"]
    supporting_signals: list[str] = Field(..., min_length=3, max_length=30)
    confidence: float = Field(..., ge=0.0, le=1.0)

class Inefficiency(BaseModel):
    inefficiency_id: str
    description: str
    market_focus: str                # What market is watching
    reality: str                     # What signals actually show
    confidence: float

class CompanyExposure(BaseModel):
    company_id: str
    exposure_type: Literal["beneficiary", "at_risk", "neutral"]
    severity: float
    reasoning: str
    risks: list[str]
    opportunities: list[str]
    analyst_questions: list[str]
```

---

## 7. Scraping Strategy — Where to Scrape

This section details **exactly where to scrape** for each type of intelligence.

### 7.1 Source Overview

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                           SCRAPING SOURCE MATRIX                                │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                 │
│  SOURCE                 BRIGHT DATA TOOL      INTELLIGENCE TYPE                │
│  ─────────────────────────────────────────────────────────────────────────────  │
│                                                                                 │
│  Google News            SERP API              Breaking news, earnings reports  │
│  Google Web             SERP API              Company info, industry analysis  │
│  Google Trends          SERP API              Search interest trends           │
│                                                                                 │
│  Twitter/X              Browser API           Real-time sentiment, influencers │
│  Reddit                 Browser API           Retail sentiment, discussions    │
│  LinkedIn               Browser API           Job postings, company updates    │
│  StockTwits             Web Scraper API       Trader sentiment                 │
│                                                                                 │
│  SeekingAlpha           Web Scraper API       Earnings transcripts, analysis   │
│  Bloomberg (free)       Web Scraper API       Market news                      │
│  Reuters                Web Scraper API       Breaking news                    │
│                                                                                 │
│  SemiAnalysis           Web Unlocker          Semiconductor deep dives         │
│  TrendForce             Web Scraper API       Memory/display pricing           │
│  Company IR Pages       Web Scraper API       Press releases, earnings         │
│                                                                                 │
│  SEC EDGAR              Web Scraper API       10-K, 10-Q, 8-K filings         │
│  Commerce.gov           Web Scraper API       Regulatory announcements         │
│                                                                                 │
│  Indeed/LinkedIn Jobs   Web Scraper API       Hiring signals                   │
│                                                                                 │
└─────────────────────────────────────────────────────────────────────────────────┘
```

### 7.2 Source Details by Lens

#### 5.2.1 Financial / Earnings Lens

**Primary Sources**:

| Source | URL Pattern | What to Extract | Bright Data Tool |
|--------|-------------|-----------------|------------------|
| Google News | `{company} earnings {year}` | Earnings reports, analyst reactions | SERP API |
| SeekingAlpha | `site:seekingalpha.com {company} earnings` | Earnings call transcripts | Web Scraper |
| Yahoo Finance | `site:finance.yahoo.com {ticker}` | Financial metrics, news | Web Scraper |
| SEC EDGAR | `site:sec.gov {ticker} 10-K 10-Q` | Official filings | Web Scraper |
| Company IR | `{company} investor relations` | Press releases | Web Scraper |

**Query Templates**:
```python
FINANCIAL_QUERIES = [
    '"{company}" earnings Q{quarter} {year}',
    '"{company}" revenue guidance outlook',
    '"{company}" margin gross profit',
    '"{company}" capex capital expenditure',
    'site:seekingalpha.com "{company}" earnings transcript',
]
```

**What to Look For**:
- Earnings beats/misses
- Guidance raised/lowered
- Margin expansion/compression
- Capex announcements
- Cash flow statements
- Debt levels

---

#### 5.2.2 Technical / Capacity Lens

**Primary Sources**:

| Source | URL Pattern | What to Extract | Bright Data Tool |
|--------|-------------|-----------------|------------------|
| Google News | `{company} production capacity` | Capacity announcements | SERP API |
| SemiAnalysis | `site:semianalysis.com {company}` | Deep technical analysis | Web Unlocker |
| EE Times | `site:eetimes.com {company}` | Industry technical news | Web Scraper |
| AnandTech | `site:anandtech.com {company}` | Technical reviews | Web Scraper |
| Company News | `{company} fab expansion` | Factory announcements | SERP API |

**Query Templates**:
```python
TECHNICAL_QUERIES = [
    '"{company}" production capacity expansion',
    '"{company}" yield rate issues',
    '"{company}" fab factory construction',
    '"{company}" technology roadmap node',
    'site:semianalysis.com "{company}"',
]
```

**What to Look For**:
- Capacity expansion announcements
- Yield issues or improvements
- New fab construction
- Technology node advances
- Production ramp schedules
- Equipment purchases

---

#### 5.2.3 Pricing / Procurement Lens

**Primary Sources**:

| Source | URL Pattern | What to Extract | Bright Data Tool |
|--------|-------------|-----------------|------------------|
| TrendForce | `site:trendforce.com {product}` | Memory/display pricing | Web Scraper |
| DRAMeXchange | `site:dramexchange.com` | DRAM spot prices | Web Scraper |
| Google News | `{product} price ASP` | Pricing news | SERP API |
| DigiKey/Mouser | Component search | Availability, lead times | Web Unlocker |
| Contract News | `{company} supply agreement` | Contract announcements | SERP API |

**Query Templates**:
```python
PRICING_QUERIES = [
    '"{product}" price ASP trend',
    '"{company}" shortage lead time',
    '"{company}" contract deal agreement',
    'site:trendforce.com "{product}" price',
    '"{company}" supply allocation',
]
```

**What to Look For**:
- ASP (Average Selling Price) trends
- Lead time extensions
- Contract announcements
- Supply allocation changes
- Spot vs contract pricing gaps

---

#### 5.2.4 Political / Regulatory Lens

**Primary Sources**:

| Source | URL Pattern | What to Extract | Bright Data Tool |
|--------|-------------|-----------------|------------------|
| Google News | `{company} sanctions` | Regulatory news | SERP API |
| Commerce.gov | `site:commerce.gov {company}` | Export controls | Web Scraper |
| USTR | `site:ustr.gov tariff` | Tariff announcements | Web Scraper |
| EU Regulatory | `{company} EU regulation` | EU policies | SERP API |
| BIS | Entity List additions | Export restrictions | Web Scraper |

**Query Templates**:
```python
POLITICAL_QUERIES = [
    '"{company}" sanctions export control',
    '"{company}" CHIPS Act subsidy grant',
    '"{company}" tariff import duty',
    '"{company}" China ban restriction',
    'site:commerce.gov "{company}"',
]
```

**What to Look For**:
- Sanctions and export controls
- Subsidy announcements (CHIPS Act, EU Chips Act)
- Tariff changes
- Entity list additions
- Technology transfer restrictions
- Antitrust investigations

---

#### 5.2.5 Geographical / Logistics Lens

**Primary Sources**:

| Source | URL Pattern | What to Extract | Bright Data Tool |
|--------|-------------|-----------------|------------------|
| Google News | `{company} factory location` | Facility news | SERP API |
| Supply Chain News | `{company} supply chain` | Logistics issues | SERP API |
| Local News | `{company} {location} plant` | Regional news | SERP API |
| Shipping News | `semiconductor shipping` | Logistics disruptions | Web Scraper |

**Query Templates**:
```python
GEOGRAPHICAL_QUERIES = [
    '"{company}" factory location {region}',
    '"{company}" supply chain disruption',
    '"{company}" shipping logistics delay',
    '"{company}" single source dependency',
]
```

**What to Look For**:
- Geographic concentration risks
- Factory locations and expansions
- Shipping and logistics issues
- Natural disaster impacts
- Labor disputes
- Regional policy changes

---

#### 5.2.6 Sentiment / Narrative Lens

**Primary Sources**:

| Source | URL Pattern | What to Extract | Bright Data Tool |
|--------|-------------|-----------------|------------------|
| Google News | `{company} analyst upgrade` | Analyst ratings | SERP API |
| TipRanks | `site:tipranks.com {ticker}` | Analyst consensus | Web Scraper |
| MarketBeat | `site:marketbeat.com {ticker}` | Analyst ratings | Web Scraper |
| Reddit r/stocks | `site:reddit.com/r/stocks {ticker}` | Retail sentiment | Browser API |
| StockTwits | StockTwits API | Trader sentiment | Web Scraper |

**Query Templates**:
```python
SENTIMENT_QUERIES = [
    '"{company}" analyst rating upgrade downgrade',
    '"{company}" bullish bearish outlook',
    '"{company}" buy sell hold recommendation',
    'site:reddit.com/r/stocks "{ticker}"',
]
```

**What to Look For**:
- Analyst upgrades/downgrades
- Price target changes
- Consensus shifts
- Retail investor sentiment
- Institutional positioning
- Options activity

---

#### 5.2.7 Social / Influencer Lens

**Primary Sources**:

| Source | Search Method | What to Extract | Bright Data Tool |
|--------|---------------|-----------------|------------------|
| Twitter/X | `{ticker} OR {company}` | Real-time mentions | Browser API |
| Twitter Key Accounts | @SemiAnalysis, etc. | Expert opinions | Browser API |
| Reddit | Multiple subreddits | Community discussion | Browser API |
| LinkedIn | Company pages | Corporate announcements | Browser API |
| YouTube | Earnings calls, analysis | Video analysis | SERP API |

**Query Templates**:
```python
SOCIAL_QUERIES = [
    '{ticker} OR "{company}"',                    # Twitter search
    'site:reddit.com "{company}"',                # Reddit
    'from:SemiAnalysis {company}',                # Key accounts
    '"{company}" trending viral',                 # Trending content
]
```

**Twitter/X Key Accounts to Monitor** (Semiconductors):
- @SemiAnalysis
- @chiikiee
- @dyaborkin
- @Snorlax_tech
- @Patrick_Aventea

**Reddit Subreddits to Monitor**:
- r/stocks
- r/investing
- r/wallstreetbets
- r/semiconductor
- r/AMD_Stock
- r/nvidia

**What to Look For**:
- Viral posts about company
- Influencer opinions
- Community sentiment shifts
- Unusual activity spikes
- Meme potential (for meme stocks)

---

#### 5.2.8 Competitive Lens

**Primary Sources**:

| Source | URL Pattern | What to Extract | Bright Data Tool |
|--------|-------------|-----------------|------------------|
| Google News | `{competitor} vs {company}` | Comparisons | SERP API |
| Industry Reports | `{sector} market share` | Market share data | SERP API |
| Company Announcements | `{competitor} customer win` | Competitive wins | SERP API |
| Patent Filings | `site:patents.google.com {company}` | R&D direction | Web Scraper |

**Query Templates**:
```python
COMPETITIVE_QUERIES = [
    '"{company}" market share competitor',
    '"{competitor}" vs "{company}"',
    '"{company}" customer win contract',
    '"{company}" partnership collaboration',
]
```

**What to Look For**:
- Market share shifts
- Customer wins/losses
- Partnership announcements
- Competitive product launches
- Talent moves between companies

---

### 7.3 Bright Data Implementation

#### 5.3.1 SERP API (News & Web Search)

**Use For**: Google News, Google Web, Google Trends

**Endpoint**: `https://api.brightdata.com/serp/search`

**Python Implementation**:
```python
import httpx
import asyncio

class BrightDataSERP:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://api.brightdata.com/serp/search"
    
    async def search_news(self, query: str, num_results: int = 10) -> list[dict]:
        """
        Search Google News
        """
        async with httpx.AsyncClient() as client:
            response = await client.post(
                self.base_url,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "query": query,
                    "search_type": "news",
                    "num_results": num_results,
                    "time_range": "week",  # Last 7 days
                    "country": "us",
                    "language": "en"
                }
            )
            
            data = response.json()
            
            return [
                {
                    "url": item.get("link"),
                    "title": item.get("title"),
                    "snippet": item.get("snippet"),
                    "source": item.get("source"),
                    "date": item.get("date")
                }
                for item in data.get("organic_results", [])
            ]
    
    async def search_web(self, query: str, num_results: int = 10) -> list[dict]:
        """
        Search Google Web
        """
        async with httpx.AsyncClient() as client:
            response = await client.post(
                self.base_url,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "query": query,
                    "search_type": "web",
                    "num_results": num_results,
                    "country": "us",
                    "language": "en"
                }
            )
            
            data = response.json()
            
            return [
                {
                    "url": item.get("link"),
                    "title": item.get("title"),
                    "snippet": item.get("snippet")
                }
                for item in data.get("organic_results", [])
            ]
```

---

#### 5.3.2 Web Scraper API (Structured Sites)

**Use For**: SeekingAlpha, Yahoo Finance, TrendForce, SEC EDGAR, Company IR pages

**Python Implementation**:
```python
class BrightDataScraper:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://api.brightdata.com/scraper"
    
    async def scrape_page(self, url: str) -> dict:
        """
        Scrape a specific page
        """
        async with httpx.AsyncClient() as client:
            response = await client.post(
                self.base_url,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "url": url,
                    "format": "json",
                    "render_js": False,  # Set True for JS-heavy sites
                    "extract_rules": {
                        "title": "h1",
                        "content": "article",
                        "date": "time",
                        "author": ".author"
                    }
                }
            )
            
            return response.json()
    
    async def scrape_seeking_alpha(self, ticker: str) -> list[dict]:
        """
        Scrape SeekingAlpha earnings transcripts
        """
        # Use site: search to find pages first
        search_query = f'site:seekingalpha.com "{ticker}" earnings transcript'
        # Then scrape each result page
        # ...
```

---

#### 5.3.3 Browser API (Social Media)

**Use For**: Twitter/X, Reddit, LinkedIn, StockTwits

**Why Browser API**: These sites require JavaScript rendering and have anti-bot protection.

**Python Implementation**:
```python
class BrightDataBrowser:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://api.brightdata.com/browser"
    
    async def scrape_twitter(self, query: str, max_posts: int = 20) -> list[dict]:
        """
        Scrape Twitter/X search results
        """
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                self.base_url,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "url": f"https://twitter.com/search?q={query}&f=live",
                    "render_js": True,
                    "wait_for": ".tweet",  # Wait for tweets to load
                    "scroll": True,        # Scroll to load more
                    "scroll_count": 3,
                    "extract_rules": {
                        "tweets": {
                            "selector": "[data-testid='tweet']",
                            "type": "list",
                            "output": {
                                "text": "[data-testid='tweetText']",
                                "user": "[data-testid='User-Name']",
                                "time": "time",
                                "likes": "[data-testid='like']",
                                "retweets": "[data-testid='retweet']"
                            }
                        }
                    }
                }
            )
            
            return response.json().get("tweets", [])
    
    async def scrape_reddit(self, subreddit: str, query: str) -> list[dict]:
        """
        Scrape Reddit posts
        """
        url = f"https://www.reddit.com/r/{subreddit}/search/?q={query}&sort=new"
        
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                self.base_url,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "url": url,
                    "render_js": True,
                    "wait_for": "[data-testid='post-container']",
                    "extract_rules": {
                        "posts": {
                            "selector": "[data-testid='post-container']",
                            "type": "list",
                            "output": {
                                "title": "h3",
                                "author": "[data-testid='post-author']",
                                "upvotes": "[data-testid='vote-count']",
                                "comments": "a[data-testid='comments-count']",
                                "text": "[data-testid='post-content']"
                            }
                        }
                    }
                }
            )
            
            return response.json().get("posts", [])
    
    async def scrape_linkedin_jobs(self, company: str) -> list[dict]:
        """
        Scrape LinkedIn job postings (for hiring signals)
        """
        url = f"https://www.linkedin.com/jobs/search/?keywords={company}"
        
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                self.base_url,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "url": url,
                    "render_js": True,
                    "wait_for": ".job-card-container",
                    "extract_rules": {
                        "jobs": {
                            "selector": ".job-card-container",
                            "type": "list",
                            "output": {
                                "title": ".job-card-title",
                                "company": ".job-card-company",
                                "location": ".job-card-location",
                                "posted": ".job-card-posted"
                            }
                        }
                    }
                }
            )
            
            return response.json().get("jobs", [])
```

---

#### 5.3.4 Web Unlocker (Protected Sites)

**Use For**: SemiAnalysis, other sites with anti-bot protection

**Python Implementation**:
```python
class BrightDataUnlocker:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.proxy = f"http://brd-customer-{api_key}:@brd.superproxy.io:22225"
    
    async def fetch_page(self, url: str) -> str:
        """
        Fetch a protected page through Web Unlocker
        """
        async with httpx.AsyncClient(
            proxies={"all://": self.proxy},
            timeout=60.0
        ) as client:
            response = await client.get(url)
            return response.text
    
    async def scrape_semianalysis(self, query: str) -> list[dict]:
        """
        Scrape SemiAnalysis articles
        """
        # First, search for articles
        search_url = f"https://www.semianalysis.com/?s={query}"
        html = await self.fetch_page(search_url)
        
        # Parse HTML to extract article links
        # Then fetch each article
        # ...
```

---

### 7.4 Query Generation by Company Type

Different company types get different query priorities:

```python
def get_queries_for_company_type(
    company: Company,
    company_type: str,  # "primary", "competitor", "customer", "supplier", "adjacent"
    lenses: LensProfile
) -> list[ScrapeQuery]:
    """
    Generate queries based on company type
    """
    
    # Which lenses apply to each company type
    APPLICABLE_LENSES = {
        "primary": [
            "financial", "technical", "pricing", "political",
            "geographical", "sentiment", "social", "competitive"
        ],
        "competitor": ["financial", "technical", "pricing", "competitive"],
        "customer": ["financial", "technical", "sentiment"],
        "supplier": ["technical", "pricing", "geographical"],
        "adjacent": ["financial", "technical"]
    }
    
    queries = []
    
    for lens in lenses.lenses:
        if not lens.enabled:
            continue
        if lens.lens_id not in APPLICABLE_LENSES[company_type]:
            continue
        
        # Get query templates for this lens
        templates = QUERY_TEMPLATES[lens.lens_id]
        
        # Number of queries based on intensity
        num_queries = {"low": 1, "medium": 3, "high": 5}[lens.intensity]
        
        # Generate queries from templates
        for template in templates[:num_queries]:
            query_text = template.format(
                company=company.name,
                ticker=company.ticker or "",
                year=datetime.now().year,
                quarter=get_current_quarter()
            )
            
            queries.append(ScrapeQuery(
                query_id=str(uuid.uuid4()),
                company_id=company.id,
                lens_id=lens.lens_id,
                query_text=query_text,
                source_type=LENS_SOURCE_MAP[lens.lens_id],
                priority=1 if lens.intensity == "high" else 2
            ))
    
    return queries
```

---

## 8. Alternative Data Pipelines

The hackathon explicitly mentions alternative data pipelines. This section covers the specific alternative data sources we ingest.

### 8.1 SEC Filing & Regulatory Monitor

**Why This Matters:** SEC filings are ground truth for financial analysis. Detecting new filings before they hit news creates information advantage.

**What We Monitor:**

| Filing Type | Signal Extracted | Frequency |
|-------------|-----------------|-----------|
| **8-K** | Material events, leadership changes, M&A | Real-time (within 1 hour) |
| **10-K/10-Q** | Revenue, margins, guidance, risk factors | Quarterly |
| **DEF 14A** | Executive compensation, proxy fights | Annual |
| **Form 4** | Insider buying/selling | Daily |
| **13-F** | Institutional holdings changes | Quarterly |

**SEC EDGAR Implementation Details:**

| Component | Specification |
|-----------|--------------|
| RSS Feed URL | `https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&CIK=0&type=&company=&dateb=&owner=include&count=40&output=atom` |
| Poll Interval | 30 minutes (hackathon), 5 minutes (production) |
| Filing Detail URL | `https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type={filing_type}&dateb=&owner=include&count=10&output=atom` |
| Document URL Pattern | `https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{filename}` |

**Extraction Rules for SEC Filings:**
```
extract_rules:
  8-K:
    item_numbers: "Item [0-9]+\.[0-9]+"     # Identifies event type
    keywords: ["material", "significant", "departure", "acquisition", "termination"]
    risk_phrases: ["material weakness", "going concern", "restatement", "default"]
  
  10-K/10-Q:
    revenue_section: "Item 2. Management's Discussion"
    risk_factors: "Item 1A. Risk Factors"
    guidance_section: "Outlook" OR "Forward-Looking"
    extract_numbers: true
  
  Form 4:
    transaction_type: "TransactionCode"
    shares: "TransactionShares"
    price: "TransactionPricePerShare"
    insider_role: "OfficerTitle"
```

**Alert Thresholds:**
| Condition | Threshold | Alert Level |
|-----------|-----------|-------------|
| Insider Buy | >$100K in 7 days | Moderate |
| Insider Sell | >$500K in 7 days | High |
| Risk Phrase Detected | Any occurrence | Critical |
| Guidance Change | ≥5% revision | High |

**Signal Output:**
- `regulatory_filing`: New filing detected
- `leadership_change`: Executive departure/appointment in 8-K
- `insider_activity`: Significant insider buying/selling in Form 4
- `guidance_change`: Revised guidance in 10-Q

---

### 8.2 Competitive Pricing Tracker

**Why This Matters:** "Competitive pricing systems tracking price changes across markets in real time" is explicitly mentioned in the hackathon requirements.

**What We Track:**

| Industry | Pricing Source | Update Frequency |
|----------|---------------|-----------------|
| Semiconductors | TrendForce, DRAMeXchange | Weekly |
| Cloud/SaaS | Company pricing pages | Daily |
| Commodities | News + trading sites | Real-time |
| Consumer Electronics | Retail sites (BestBuy, Amazon) | Daily |

**Pricing Source URLs:**

| Source | URL Pattern | Extraction Target |
|--------|-------------|-------------------|
| TrendForce DRAM | `https://www.trendforce.com/presscenter/type/18` | Price tables |
| TrendForce NAND | `https://www.trendforce.com/presscenter/type/22` | Price tables |
| DRAMeXchange | `https://www.dramexchange.com/` | Spot prices |
| AWS Pricing | `https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/index.json` | API pricing |
| Azure Pricing | `https://prices.azure.com/api/retail/prices` | API pricing |

**Price Change Detection Algorithm:**
```
price_change_pct = (current_price - previous_price) / previous_price * 100

Signal triggers:
- |change| ≥ 5%: Generate signal
- |change| ≥ 10%: High priority signal
- |change| ≥ 20%: Critical alert
- Trend detection: 3+ consecutive same-direction changes
```

**Pricing Signals:**

| Signal Type | Trigger | Impact |
|-------------|---------|--------|
| `price_increase` | >5% price rise detected | Margin expansion for seller |
| `price_decrease` | >5% price drop detected | Competitive pressure |
| `price_premium` | Premium vs. competitors detected | Pricing power indicator |
| `price_parity` | Competitor matched pricing | Commoditization risk |

**Bright Data Integration:**
- **Web Scraper API** extracts pricing tables from TrendForce, industry reports
- **SERP API** searches for "{product} price increase/decrease" news
- LLM compares current vs. historical prices to detect trends

---

### 8.3 Job Posting & Hiring Signals

**Why This Matters:** Job postings are a leading indicator of company expansion, contraction, and strategic direction. The hackathon mentions "job postings" as key alternative data.

**What We Extract:**

| Signal | Detection Method | What It Indicates |
|--------|-----------------|-------------------|
| Hiring surge (>20% increase) | LinkedIn job count trend | Expansion, bullish outlook |
| Hiring freeze | Sudden drop in new postings | Cost cutting, bearish |
| Strategic roles | New "AI," "Cloud," "M&A" titles | Strategic pivots |
| Leadership hiring | C-suite, VP postings | Succession, restructuring |
| Location shifts | New geo job clusters | Market entry, reshoring |

**LinkedIn Job Search URLs:**

| Search Type | URL Pattern |
|-------------|-------------|
| All jobs | `https://www.linkedin.com/jobs/search/?keywords={company}&location=Worldwide` |
| Recent 24h | `https://www.linkedin.com/jobs/search/?keywords={company}&f_TPR=r86400` |
| Remote | `https://www.linkedin.com/jobs/search/?keywords={company}&f_WT=2` |
| Engineering | `https://www.linkedin.com/jobs/search/?keywords={company}%20engineer` |

**Job Classification Rules:**
```
strategic_keywords:
  ai_ml: ["AI", "Machine Learning", "LLM", "Deep Learning", "ML Engineer"]
  cloud: ["Cloud", "AWS", "Azure", "GCP", "Kubernetes", "DevOps"]
  data: ["Data Engineer", "Data Scientist", "Analytics"]
  security: ["Security", "Cybersecurity", "CISO", "SOC"]
  finance: ["M&A", "Investment", "Treasury", "FP&A"]
  executive: ["CEO", "CFO", "CTO", "VP", "Director", "Head of"]

classification_priority: executive > ai_ml > cloud > data > security > finance
```

**Hiring Trend Calculation:**
```
baseline = avg(job_count_past_90_days)
current = job_count_past_7_days × (90/7)  # Annualized
change_pct = (current - baseline) / baseline × 100

Thresholds:
- change_pct > 20%: hiring_surge
- change_pct < -30%: hiring_freeze
- new_locations > 2: expansion_signal
```

**Bright Data Integration:**
- **Browser API** scrapes LinkedIn job search results (requires JS rendering)
- Extract: job title, location, posting date, department
- Count jobs per company over time to detect trends
- LLM classifies job titles into strategic categories

**Signal Output:**
- `hiring_surge`: Company posting 20%+ more jobs than baseline
- `hiring_freeze`: Significant drop in job postings
- `strategic_hire`: Executive or strategic role posted
- `expansion_signal`: New geography or business unit hiring

---

### 8.4 Supplier & Vendor Risk Scoring

**Why This Matters:** The hackathon mentions "supplier and vendor risk systems monitoring financial health and leadership signals at scale."

**Risk Factors We Monitor:**

| Risk Factor | Source | Weight |
|-------------|--------|--------|
| **Financial Health** | SEC filings, earnings news | 30% |
| **Leadership Stability** | 8-K filings, news | 15% |
| **Capacity Constraints** | Technical news, earnings calls | 20% |
| **Geographic Risk** | News about factory locations | 15% |
| **Customer Concentration** | 10-K disclosures | 10% |
| **Sentiment** | Social media, analyst ratings | 10% |

**Risk Score Calculation:**

```
risk_score = Σ(factor_score × weight) × decay_factor

Where:
- factor_score: 0-100 for each risk factor
- weight: As defined in table above (sum = 100%)
- decay_factor: 1.0 (fresh signal) → 0.5 (30 days old)

factor_score calculation by type:
- Financial: earnings_miss → +30, guidance_lowered → +25, debt_warning → +40
- Leadership: CEO departure → +35, CFO departure → +30, multiple execs → +45
- Capacity: constraint_mentioned → +25, expansion_delayed → +30
- Geographic: single_factory_risk → +20, sanctions_exposure → +40
- Customer: top_customer_loss → +35, concentration > 50% → +25
- Sentiment: analyst_downgrade → +15, social_negative_spike → +10
```

Each supplier gets a risk score from 0-100:

| Score Range | Risk Level | Action | Alert Frequency |
|-------------|-----------|--------|-----------------|
| 0-25 | Low Risk | Monitor quarterly | None |
| 26-50 | Medium Risk | Monitor monthly | Email digest |
| 51-75 | Elevated Risk | Monitor weekly, prepare alternatives | Slack alert |
| 76-100 | High Risk | Immediate escalation, activate backup | Real-time push |

**Signal Output:**
- `supplier_risk_elevated`: Risk score crossed threshold
- `supplier_financial_warning`: Negative financial signals detected
- `supplier_leadership_change`: Key executive departure
- `supplier_capacity_alert`: Capacity constraints affecting this supplier

---

## 9. Agentic Pipeline — How Data Becomes Intelligence

This section explains how raw scraped data transforms into actionable intelligence.

### 9.1 The 6-Phase Pipeline

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                        DATA → INTELLIGENCE PIPELINE                             │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                 │
│  PHASE 1: ECOSYSTEM DISCOVERY                                                   │
│  ─────────────────────────────                                                  │
│  Input:  Company name ("Micron")                                               │
│  Agent:  DeepSeek (single call)                                                │
│  Output: Categorized ecosystem (competitors, customers, suppliers)             │
│  Time:   ~3-5 seconds                                                          │
│                                                                                 │
│           "Micron"                                                              │
│               │                                                                 │
│               ▼                                                                 │
│         ┌─────────────────┐                                                    │
│         │    DeepSeek     │                                                    │
│         │  "Discover the  │                                                    │
│         │   ecosystem"    │                                                    │
│         └────────┬────────┘                                                    │
│                  │                                                              │
│                  ▼                                                              │
│    ┌───────────────────────────────────┐                                       │
│    │  Competitors: SK hynix, Samsung   │                                       │
│    │  Customers: Nvidia, AMD, Meta     │                                       │
│    │  Suppliers: Applied Materials     │                                       │
│    └───────────────────────────────────┘                                       │
│                                                                                 │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                 │
│  PHASE 2: QUERY GENERATION                                                      │
│  ─────────────────────────                                                      │
│  Input:  Ecosystem + Lens configuration                                        │
│  Agent:  Rule-based (templates + LLM for keywords)                             │
│  Output: ~275 targeted search queries                                          │
│  Time:   ~2-3 seconds                                                          │
│                                                                                 │
│    Ecosystem + Lenses                                                          │
│           │                                                                     │
│           ▼                                                                     │
│    ┌─────────────────────────────────────────────────────────────┐             │
│    │  For each company:                                          │             │
│    │    For each applicable lens:                                │             │
│    │      Generate 1-5 queries based on intensity                │             │
│    │      Apply user keywords                                    │             │
│    │      Tag with source type (SERP, Browser, etc.)            │             │
│    └─────────────────────────────────────────────────────────────┘             │
│           │                                                                     │
│           ▼                                                                     │
│    [275 ScrapeQuery objects ready for execution]                               │
│                                                                                 │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                 │
│  PHASE 3: DATA COLLECTION (Parallel Company Agents)                            │
│  ──────────────────────────────────────────────────                            │
│  Input:  Queries grouped by company                                            │
│  Agents: 15 Company Agents (parallel)                                          │
│  Output: Raw scrape results per company                                        │
│  Time:   ~10-15 seconds (network-bound, parallelized)                          │
│                                                                                 │
│    ┌─────────────────────────────────────────────────────────────┐             │
│    │            ALL COMPANY AGENTS RUN IN PARALLEL               │             │
│    │                                                             │             │
│    │  ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐           │             │
│    │  │ Agent 1 │ │ Agent 2 │ │ Agent 3 │ │ Agent 4 │  ...      │             │
│    │  │ Micron  │ │SK hynix │ │ Nvidia  │ │  AMD    │           │             │
│    │  │40 queries│ │20 queries│ │15 queries│ │15 queries│          │             │
│    │  └────┬────┘ └────┬────┘ └────┬────┘ └────┬────┘           │             │
│    │       │           │           │           │                 │             │
│    │       ▼           ▼           ▼           ▼                 │             │
│    │  ┌─────────────────────────────────────────────────────┐   │             │
│    │  │            BRIGHT DATA (Parallel Requests)          │   │             │
│    │  │                                                     │   │             │
│    │  │  SERP API ──────────────────────────▶  News, Web   │   │             │
│    │  │  Browser API ───────────────────────▶  Social       │   │             │
│    │  │  Web Scraper ───────────────────────▶  Structured   │   │             │
│    │  │  Web Unlocker ──────────────────────▶  Protected    │   │             │
│    │  │                                                     │   │             │
│    │  │  Rate limited: Semaphore(20) per agent              │   │             │
│    │  └─────────────────────────────────────────────────────┘   │             │
│    │       │           │           │           │                 │             │
│    │       ▼           ▼           ▼           ▼                 │             │
│    │  Raw Results  Raw Results  Raw Results  Raw Results        │             │
│    │  (47 pages)  (42 pages)   (35 pages)   (35 pages)          │             │
│    │                                                             │             │
│    └─────────────────────────────────────────────────────────────┘             │
│                                                                                 │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                 │
│  PHASE 4: SIGNAL EXTRACTION (Parallel, Sequential within)                      │
│  ─────────────────────────────────────────────────────────                      │
│  Input:  Raw results per company                                               │
│  Agents: 15 Extraction agents (parallel), 8 lens calls each (sequential)      │
│  Output: Structured Signal objects per company                                 │
│  Time:   ~15-20 seconds                                                        │
│                                                                                 │
│    ┌─────────────────────────────────────────────────────────────┐             │
│    │  PER-COMPANY EXTRACTION (Parallel across companies)         │             │
│    │                                                             │             │
│    │  Company: Micron                                            │             │
│    │  Raw Results: 47 pages of scraped content                   │             │
│    │                                                             │             │
│    │  SEQUENTIAL within each company (by lens):                  │             │
│    │                                                             │             │
│    │  ┌────────────────┐                                        │             │
│    │  │ Lens: Financial │                                        │             │
│    │  │ 8 raw results   │                                        │             │
│    │  └───────┬────────┘                                        │             │
│    │          │                                                  │             │
│    │          ▼                                                  │             │
│    │  ┌─────────────────────────────────────────────────────┐   │             │
│    │  │  DeepSeek Extraction Prompt:                        │   │             │
│    │  │                                                     │   │             │
│    │  │  "Analyze these 8 sources about Micron.             │   │             │
│    │  │   Category: Financial / Earnings                    │   │             │
│    │  │                                                     │   │             │
│    │  │   Source 1: [title] [snippet]                       │   │             │
│    │  │   Source 2: [title] [snippet]                       │   │             │
│    │  │   ...                                               │   │             │
│    │  │                                                     │   │             │
│    │  │   Extract market signals. For each signal:          │   │             │
│    │  │   - headline: one-line summary                      │   │             │
│    │  │   - detail: 2-3 sentence explanation                │   │             │
│    │  │   - signal_type: (from taxonomy)                    │   │             │
│    │  │   - direction: positive/negative/neutral            │   │             │
│    │  │   - confidence: 0.0-1.0                             │   │             │
│    │  │   - company_mentions: other companies affected      │   │             │
│    │  │                                                     │   │             │
│    │  │   Return JSON array."                               │   │             │
│    │  └─────────────────────────────────────────────────────┘   │             │
│    │          │                                                  │             │
│    │          ▼                                                  │             │
│    │  ┌─────────────────────────────────────────────────────┐   │             │
│    │  │  Signals extracted:                                 │   │             │
│    │  │                                                     │   │             │
│    │  │  {                                                  │   │             │
│    │  │    "headline": "Micron Q2 earnings beat estimates", │   │             │
│    │  │    "detail": "Revenue of $8.7B exceeded...",        │   │             │
│    │  │    "signal_type": "earnings_beat",                  │   │             │
│    │  │    "direction": "positive",                         │   │             │
│    │  │    "confidence": 0.95,                              │   │             │
│    │  │    "company_mentions": ["Nvidia", "SK hynix"]       │   │             │
│    │  │  }                                                  │   │             │
│    │  └─────────────────────────────────────────────────────┘   │             │
│    │          │                                                  │             │
│    │          ▼                                                  │             │
│    │  ┌────────────────┐                                        │             │
│    │  │ Lens: Technical │  → Repeat for all 9 lenses            │             │
│    │  └────────────────┘                                        │             │
│    │                                                             │             │
│    │  Output: 15-25 signals per company                         │             │
│    └─────────────────────────────────────────────────────────────┘             │
│                                                                                 │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                 │
│  PHASE 5: COORDINATOR ANALYSIS (Sequential, must have all signals)             │
│  ─────────────────────────────────────────────────────────────────              │
│  Input:  All signals from all companies (~150-200 signals)                     │
│  Agent:  Single Coordinator Agent                                              │
│  Output: Bottlenecks, Inefficiencies, Company Exposures                        │
│  Time:   ~10-15 seconds                                                        │
│                                                                                 │
│    ┌─────────────────────────────────────────────────────────────┐             │
│    │                   COORDINATOR AGENT                         │             │
│    │                                                             │             │
│    │  Input: 150-200 signals from 15 companies                  │             │
│    │                                                             │             │
│    │  STEP 5.1: Cluster Signals by Theme                        │             │
│    │  ─────────────────────────────────                         │             │
│    │  DeepSeek groups related signals:                          │             │
│    │                                                             │             │
│    │  Cluster 1: "HBM Supply Tightening" (12 signals)           │             │
│    │    - Micron: capacity_expansion                            │             │
│    │    - SK hynix: capacity_constraint                         │             │
│    │    - Nvidia: demand_strong                                 │             │
│    │    - AMD: demand_strong                                    │             │
│    │                                                             │             │
│    │  Cluster 2: "Memory Pricing Rising" (8 signals)            │             │
│    │    - Micron: price_increase                                │             │
│    │    - Samsung: price_increase                               │             │
│    │                                                             │             │
│    │  STEP 5.2: Detect Bottlenecks                              │             │
│    │  ─────────────────────────────                             │             │
│    │  DeepSeek analyzes clusters for supply/demand imbalance:   │             │
│    │                                                             │             │
│    │  ┌─────────────────────────────────────────────────────┐   │             │
│    │  │  Bottleneck Detected:                               │   │             │
│    │  │                                                     │   │             │
│    │  │  Layer: HBM Memory                                  │   │             │
│    │  │  Description: Production capacity cannot keep up    │   │             │
│    │  │               with AI accelerator demand            │   │             │
│    │  │  Severity: 0.87                                     │   │             │
│    │  │  Trend: Worsening                                   │   │             │
│    │  │  Evidence: 12 signals from 4 companies              │   │             │
│    │  │  Confidence: 0.85                                   │   │             │
│    │  └─────────────────────────────────────────────────────┘   │             │
│    │                                                             │             │
│    │  STEP 5.3: Detect Market Inefficiencies                    │             │
│    │  ────────────────────────────────────                      │             │
│    │  Compare sentiment signals vs technical/pricing signals:   │             │
│    │                                                             │             │
│    │  ┌─────────────────────────────────────────────────────┐   │             │
│    │  │  Inefficiency Detected:                             │   │             │
│    │  │                                                     │   │             │
│    │  │  Market Focus: GPU shortage (Nvidia, AMD)           │   │             │
│    │  │  Reality: HBM memory is the binding constraint      │   │             │
│    │  │  Confidence: 0.82                                   │   │             │
│    │  │                                                     │   │             │
│    │  │  Insight: "Investor attention is on GPU companies,  │   │             │
│    │  │  but memory suppliers have more pricing power than  │   │             │
│    │  │  currently reflected in sentiment."                 │   │             │
│    │  └─────────────────────────────────────────────────────┘   │             │
│    │                                                             │             │
│    │  STEP 5.4: Map Company Exposures (Parallel)                │             │
│    │  ──────────────────────────────────────────                │             │
│    │  For each company, classify exposure to bottleneck:        │             │
│    │                                                             │             │
│    │  asyncio.gather(                                           │             │
│    │    classify(Micron, bottleneck, signals),                  │             │
│    │    classify(SK_hynix, bottleneck, signals),                │             │
│    │    classify(Nvidia, bottleneck, signals),                  │             │
│    │    ...                                                     │             │
│    │  )                                                         │             │
│    │                                                             │             │
│    │  ┌─────────────────────────────────────────────────────┐   │             │
│    │  │  Company Exposures:                                 │   │             │
│    │  │                                                     │   │             │
│    │  │  Micron:    BENEFICIARY (severity: 0.2)            │   │             │
│    │  │             "Pricing power from HBM shortage"       │   │             │
│    │  │                                                     │   │             │
│    │  │  SK hynix:  BENEFICIARY (severity: 0.2)            │   │             │
│    │  │             "Market leader benefits from supply"    │   │             │
│    │  │                                                     │   │             │
│    │  │  Nvidia:    AT_RISK (severity: 0.8)                │   │             │
│    │  │             "GPU production depends on HBM supply"  │   │             │
│    │  │                                                     │   │             │
│    │  │  AMD:       AT_RISK (severity: 0.75)               │   │             │
│    │  │             "MI300 ramp constrained by memory"      │   │             │
│    │  └─────────────────────────────────────────────────────┘   │             │
│    │                                                             │             │
│    └─────────────────────────────────────────────────────────────┘             │
│                                                                                 │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                 │
│  PHASE 6: DASHBOARD ASSEMBLY (Parallel, just data merge)                       │
│  ────────────────────────────────────────────────────────                       │
│  Input:  Coordinator results + all company signals                             │
│  Agent:  None (just data transformation)                                       │
│  Output: Dashboard-ready data objects                                          │
│  Time:   ~1-2 seconds                                                          │
│                                                                                 │
│    ┌─────────────────────────────────────────────────────────────┐             │
│    │  For each company, assemble:                                │             │
│    │                                                             │             │
│    │  DashboardData = {                                         │             │
│    │    company: Company,                                       │             │
│    │    signals: Signal[],                                      │             │
│    │    exposure: CompanyExposure,                              │             │
│    │    stock_data: StockSnapshot,                              │             │
│    │    sentiment_score: float,                                 │             │
│    │    competitor_intel: Signal[],  // From competitor agents  │             │
│    │    customer_demand: Signal[],   // From customer agents    │             │
│    │    supplier_risk: Signal[]      // From supplier agents    │             │
│    │  }                                                         │             │
│    └─────────────────────────────────────────────────────────────┘             │
│                                                                                 │
└─────────────────────────────────────────────────────────────────────────────────┘
```

### 9.2 Signal Extraction Prompts (Detailed)

#### 6.2.1 Financial Lens Extraction

```python
FINANCIAL_EXTRACTION_PROMPT = """
You are analyzing financial news and data about {company_name}.

Sources:
{sources}

Extract FINANCIAL signals. For each signal, identify:

1. **Signal Type** (choose one):
   - earnings_beat: Earnings exceeded expectations
   - earnings_miss: Earnings below expectations
   - guidance_raised: Forward guidance increased
   - guidance_lowered: Forward guidance decreased
   - price_increase: Pricing power, ASP increases
   - price_decrease: Pricing pressure, ASP declines
   - demand_strong: Strong demand indicators
   - demand_weak: Weak demand indicators

2. **Direction**: positive, negative, or neutral for the company

3. **Confidence**: 0.0-1.0 based on:
   - Source reliability (official > news > social)
   - Specificity (concrete numbers > vague statements)
   - Recency (last 24h > last week > older)

4. **Company Mentions**: Other companies affected by this signal

Output JSON array:
[
  {
    "headline": "One-line summary",
    "detail": "2-3 sentence explanation with specific numbers if available",
    "signal_type": "earnings_beat",
    "direction": "positive",
    "confidence": 0.95,
    "source_urls": ["url1"],
    "company_mentions": ["Nvidia", "SK hynix"],
    "impact": "Who is affected and how"
  }
]

Rules:
- Only include signals with real substance
- Skip generic mentions without news value
- If no meaningful signals, return []
- Include specific numbers when available (revenue, margins, percentages)
"""
```

#### 6.2.2 Technical Lens Extraction

```python
TECHNICAL_EXTRACTION_PROMPT = """
You are analyzing technical/capacity news about {company_name}.

Sources:
{sources}

Extract TECHNICAL signals about production, capacity, technology. For each:

1. **Signal Type**:
   - capacity_expansion: New capacity coming online
   - capacity_constraint: Production bottleneck
   - supply_risk: Supply chain issue
   - partnership: Technical partnership or collaboration

2. **Direction**: positive, negative, or neutral

3. **Confidence**: Based on source quality and specificity

4. **Company Mentions**: Suppliers, customers, competitors affected

Output JSON array with same format as above.

Look specifically for:
- Fab expansions or new facilities
- Yield improvements or issues
- Technology node transitions
- Equipment purchases
- Production ramp schedules
- Capacity allocation decisions
"""
```

#### 6.2.3 Social/Sentiment Lens Extraction

```python
SOCIAL_EXTRACTION_PROMPT = """
You are analyzing social media and sentiment data about {company_name}.

Sources:
{sources}

Extract SENTIMENT signals from social discussions. For each:

1. **Signal Type**:
   - sentiment_bullish: Positive sentiment, optimism
   - sentiment_bearish: Negative sentiment, pessimism
   - competitive_win: Positive competitive development
   - competitive_loss: Negative competitive development

2. **Direction**: positive, negative, or neutral

3. **Confidence**: Lower for social (0.5-0.8), higher for expert accounts

4. **Context**: Is this retail sentiment, expert opinion, or institutional?

Output JSON array.

Consider:
- Volume of discussion (trending or isolated?)
- Quality of accounts (expert vs random)
- Specific claims vs general sentiment
- Alignment with technical data
"""
```

### 9.3 Coordinator Prompts (Detailed)

#### 6.3.1 Bottleneck Detection Prompt

```python
BOTTLENECK_DETECTION_PROMPT = """
You are a market analyst examining signals across the {ecosystem_name} ecosystem.

All Signals (grouped by company):
{all_signals_grouped}

Ecosystem Structure:
- Primary Company: {primary_company}
- Competitors: {competitors}
- Customers: {customers}
- Suppliers: {suppliers}

TASK: Identify BOTTLENECKS where supply cannot meet demand.

A bottleneck exists when:
1. Multiple signals indicate capacity constraints at a layer
2. Downstream companies show demand signals that exceed supply
3. Pricing signals indicate supply tightness

For each bottleneck found, output:
{
  "layer": "Which part of the chain (e.g., 'HBM Memory', 'Advanced Packaging')",
  "description": "2-3 sentence explanation of the constraint",
  "severity": 0.0-1.0 (0.8+ = critical, 0.5-0.8 = significant),
  "trend": "worsening | stable | improving",
  "supporting_signal_ids": ["list of signal IDs as evidence"],
  "confidence": 0.0-1.0,
  "affected_companies": ["companies impacted by this bottleneck"]
}

Return JSON array. If no clear bottleneck, return [].
"""
```

#### 6.3.2 Inefficiency Detection Prompt

```python
INEFFICIENCY_DETECTION_PROMPT = """
You are looking for MARKET INEFFICIENCIES — places where market attention 
is misaligned with what the data actually shows.

Sentiment Signals (what the market is focused on):
{sentiment_signals}

Technical/Pricing Signals (what the data shows):
{technical_signals}

Bottlenecks Already Identified:
{bottlenecks}

TASK: Find where market narrative diverges from reality.

Examples of inefficiencies:
- "Market focused on X, but Y is the real constraint"
- "Sentiment bullish on A, but fundamentals are weakening"
- "Attention on headline companies, but suppliers have more leverage"
- "Price reflects concern about Z, but data shows Z improving"

For each inefficiency, output:
{
  "description": "Summary of the misalignment",
  "market_focus": "What the market/sentiment is focused on",
  "reality": "What the technical/pricing data actually shows",
  "confidence": 0.0-1.0,
  "trading_implication": "What this might mean for positioning"
}

Return JSON array. If no clear inefficiency, return [].
"""
```

#### 6.3.3 Company Exposure Prompt

```python
COMPANY_EXPOSURE_PROMPT = """
Classify how {company_name} is affected by the detected bottleneck.

Bottleneck:
{bottleneck}

Signals about {company_name}:
{company_signals}

{company_name}'s position:
- Type: {company_type} (competitor/customer/supplier/adjacent)
- Sector: {sector}

TASK: Classify exposure as BENEFICIARY, AT_RISK, or NEUTRAL.

BENEFICIARY if:
- Company has capacity others need
- Company has pricing power due to the constraint
- Company's competitors are more affected

AT_RISK if:
- Company depends on the constrained resource
- Company may face delivery delays
- Company may face margin pressure from input costs

NEUTRAL if:
- Not significantly affected
- Mixed exposure (some benefit, some risk)

Output:
{
  "exposure_type": "beneficiary | at_risk | neutral",
  "severity": 0.0-1.0 (how much affected),
  "reasoning": "1-2 sentence explanation",
  "risks": ["Specific risks for this company"],
  "opportunities": ["Specific opportunities for this company"],
  "analyst_questions": ["Questions an analyst should ask about this company"]
}
"""
```

---

## 10. Agent Flow Diagrams

### 10.1 Company Agent Flow (Per Company)

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                         COMPANY AGENT: {company_name}                           │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                 │
│  INPUT: Company + Queries (e.g., 40 queries for primary, 20 for competitors)   │
│                                                                                 │
│  ┌─────────────────────────────────────────────────────────────────────────┐   │
│  │  STEP 1: PARALLEL SCRAPING                                              │   │
│  │                                                                         │   │
│  │  Semaphore(20) — max 20 concurrent requests                            │   │
│  │                                                                         │   │
│  │  for query in queries:                                                  │   │
│  │      async with semaphore:                                              │   │
│  │          if query.source_type == "serp_news":                           │   │
│  │              result = await bright_data.serp_news(query.text)           │   │
│  │          elif query.source_type == "serp_web":                          │   │
│  │              result = await bright_data.serp_web(query.text)            │   │
│  │          elif query.source_type == "browser":                           │   │
│  │              result = await bright_data.browser(query.url)              │   │
│  │          elif query.source_type == "scraper":                           │   │
│  │              result = await bright_data.scrape(query.url)               │   │
│  │          elif query.source_type == "unlocker":                          │   │
│  │              result = await bright_data.unlocker(query.url)             │   │
│  │                                                                         │   │
│  │  results = await asyncio.gather(*all_scrape_tasks)                      │   │
│  │                                                                         │   │
│  │  Output: ~40-50 RawResult objects                                       │   │
│  │  Time: ~5-10 seconds                                                    │   │
│  └─────────────────────────────────────────────────────────────────────────┘   │
│                              │                                                  │
│                              ▼                                                  │
│  ┌─────────────────────────────────────────────────────────────────────────┐   │
│  │  STEP 2: GROUP BY LENS                                                  │   │
│  │                                                                         │   │
│  │  grouped = {}                                                           │   │
│  │  for result in results:                                                 │   │
│  │      lens_id = get_lens_for_query(result.query_id)                      │   │
│  │      grouped[lens_id].append(result)                                    │   │
│  │                                                                         │   │
│  │  Output:                                                                │   │
│  │  {                                                                      │   │
│  │    "financial": [8 results],                                            │   │
│  │    "technical": [7 results],                                            │   │
│  │    "pricing": [6 results],                                              │   │
│  │    ...                                                                  │   │
│  │  }                                                                      │   │
│  └─────────────────────────────────────────────────────────────────────────┘   │
│                              │                                                  │
│                              ▼                                                  │
│  ┌─────────────────────────────────────────────────────────────────────────┐   │
│  │  STEP 3: SEQUENTIAL EXTRACTION (by lens)                                │   │
│  │                                                                         │   │
│  │  all_signals = []                                                       │   │
│  │                                                                         │   │
│  │  for lens_id, results in grouped.items():                               │   │
│  │      # Prepare context for DeepSeek                                     │   │
│  │      context = format_results_for_prompt(results[:8])                   │   │
│  │                                                                         │   │
│  │      # Call DeepSeek with lens-specific prompt                          │   │
│  │      prompt = EXTRACTION_PROMPTS[lens_id].format(                       │   │
│  │          company_name=company.name,                                     │   │
│  │          sources=context                                                │   │
│  │      )                                                                  │   │
│  │      response = await deepseek.chat(prompt)                             │   │
│  │                                                                         │   │
│  │      # Parse JSON response                                              │   │
│  │      signals = parse_signals(response, company_id, lens_id)             │   │
│  │      all_signals.extend(signals)                                        │   │
│  │                                                                         │   │
│  │  Output: ~15-25 Signal objects                                          │   │
│  │  Time: ~8-12 seconds (8 LLM calls × ~1-1.5s each)                       │   │
│  └─────────────────────────────────────────────────────────────────────────┘   │
│                              │                                                  │
│                              ▼                                                  │
│  OUTPUT: CompanyAgentResult                                                    │
│  {                                                                             │
│    company_id: "...",                                                          │
│    signals: Signal[15-25],                                                     │
│    raw_count: 47,                                                              │
│    failed_count: 3,                                                            │
│    status: "complete" | "partial"                                              │
│  }                                                                             │
│                                                                                 │
└─────────────────────────────────────────────────────────────────────────────────┘
```

### 10.2 Coordinator Agent Flow

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                           COORDINATOR AGENT                                     │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                 │
│  INPUT: All signals from all 15 company agents (~150-200 signals)              │
│                                                                                 │
│  ┌─────────────────────────────────────────────────────────────────────────┐   │
│  │  STEP 1: CLUSTER SIGNALS                                 [SEQUENTIAL]   │   │
│  │                                                                         │   │
│  │  Group signals by theme/topic using DeepSeek:                          │   │
│  │                                                                         │   │
│  │  prompt = f"""                                                         │   │
│  │  Here are {len(signals)} market signals across {len(companies)} companies.│   │
│  │                                                                         │   │
│  │  {format_all_signals(signals)}                                          │   │
│  │                                                                         │   │
│  │  Group these signals into THEMATIC CLUSTERS.                            │   │
│  │  A cluster represents signals about the same underlying market dynamic. │   │
│  │                                                                         │   │
│  │  Output:                                                                │   │
│  │  [                                                                      │   │
│  │    {{                                                                   │   │
│  │      "cluster_name": "HBM Supply Tightening",                          │   │
│  │      "signal_ids": ["sig_001", "sig_005", ...],                        │   │
│  │      "companies_involved": ["Micron", "SK hynix", "Nvidia"],           │   │
│  │      "summary": "Multiple signals indicate HBM memory supply..."       │   │
│  │    }}                                                                   │   │
│  │  ]                                                                      │   │
│  │  """                                                                    │   │
│  │                                                                         │   │
│  │  clusters = await deepseek.chat(prompt)                                 │   │
│  │                                                                         │   │
│  │  Time: ~2-3 seconds                                                     │   │
│  └─────────────────────────────────────────────────────────────────────────┘   │
│                              │                                                  │
│                              ▼                                                  │
│  ┌─────────────────────────────────────────────────────────────────────────┐   │
│  │  STEP 2: DETECT BOTTLENECKS                              [SEQUENTIAL]   │   │
│  │                                                                         │   │
│  │  Analyze clusters for supply/demand imbalances:                         │   │
│  │                                                                         │   │
│  │  prompt = BOTTLENECK_DETECTION_PROMPT.format(                           │   │
│  │      ecosystem_name=ecosystem.primary_company.name,                     │   │
│  │      all_signals_grouped=format_clusters(clusters),                     │   │
│  │      primary_company=ecosystem.primary_company.name,                    │   │
│  │      competitors=[c.name for c in ecosystem.competitors],               │   │
│  │      customers=[c.name for c in ecosystem.customers],                   │   │
│  │      suppliers=[c.name for c in ecosystem.suppliers]                    │   │
│  │  )                                                                      │   │
│  │                                                                         │   │
│  │  bottlenecks = await deepseek.chat(prompt)                              │   │
│  │                                                                         │   │
│  │  Time: ~2-3 seconds                                                     │   │
│  └─────────────────────────────────────────────────────────────────────────┘   │
│                              │                                                  │
│                              ▼                                                  │
│  ┌─────────────────────────────────────────────────────────────────────────┐   │
│  │  STEP 3: DETECT INEFFICIENCIES                           [SEQUENTIAL]   │   │
│  │                                                                         │   │
│  │  Compare sentiment signals vs technical/pricing signals:                │   │
│  │                                                                         │   │
│  │  sentiment_signals = [s for s in signals if s.lens_id in               │   │
│  │                       ["sentiment", "social"]]                          │   │
│  │  technical_signals = [s for s in signals if s.lens_id in               │   │
│  │                       ["technical", "pricing", "financial"]]            │   │
│  │                                                                         │   │
│  │  prompt = INEFFICIENCY_DETECTION_PROMPT.format(                         │   │
│  │      sentiment_signals=format_signals(sentiment_signals[:10]),          │   │
│  │      technical_signals=format_signals(technical_signals[:15]),          │   │
│  │      bottlenecks=format_bottlenecks(bottlenecks)                        │   │
│  │  )                                                                      │   │
│  │                                                                         │   │
│  │  inefficiencies = await deepseek.chat(prompt)                           │   │
│  │                                                                         │   │
│  │  Time: ~2-3 seconds                                                     │   │
│  └─────────────────────────────────────────────────────────────────────────┘   │
│                              │                                                  │
│                              ▼                                                  │
│  ┌─────────────────────────────────────────────────────────────────────────┐   │
│  │  STEP 4: MAP COMPANY EXPOSURES                             [PARALLEL]   │   │
│  │                                                                         │   │
│  │  Classify each company's exposure to the bottleneck:                    │   │
│  │                                                                         │   │
│  │  async def classify_company(company):                                   │   │
│  │      company_signals = [s for s in signals                              │   │
│  │                         if company.id in s.company_mentions             │   │
│  │                         or s.company_id == company.id]                  │   │
│  │                                                                         │   │
│  │      prompt = COMPANY_EXPOSURE_PROMPT.format(                           │   │
│  │          company_name=company.name,                                     │   │
│  │          bottleneck=format_bottleneck(bottlenecks[0]),                  │   │
│  │          company_signals=format_signals(company_signals[:10]),          │   │
│  │          company_type=get_company_type(company),                        │   │
│  │          sector=company.sector                                          │   │
│  │      )                                                                  │   │
│  │                                                                         │   │
│  │      return await deepseek.chat(prompt)                                 │   │
│  │                                                                         │   │
│  │  # Run all classifications in parallel                                  │   │
│  │  all_companies = get_all_companies(ecosystem)                           │   │
│  │  exposures = await asyncio.gather(*[                                    │   │
│  │      classify_company(c) for c in all_companies                         │   │
│  │  ])                                                                     │   │
│  │                                                                         │   │
│  │  Time: ~2-3 seconds (parallel LLM calls)                                │   │
│  └─────────────────────────────────────────────────────────────────────────┘   │
│                              │                                                  │
│                              ▼                                                  │
│  OUTPUT: CoordinatorResult                                                     │
│  {                                                                             │
│    bottlenecks: Bottleneck[],                                                  │
│    inefficiencies: Inefficiency[],                                             │
│    exposures: {company_id: CompanyExposure}                                    │
│  }                                                                             │
│                                                                                 │
│  Total Coordinator Time: ~10-15 seconds                                        │
│                                                                                 │
└─────────────────────────────────────────────────────────────────────────────────┘
```

### 10.3 Full Pipeline Timing

```
TIME ────────────────────────────────────────────────────────────────────▶

0s        5s       10s       15s       20s       25s       30s       35s       40s       45s       50s
│         │         │         │         │         │         │         │         │         │         │
├─────────┤
│  P1-P2  │ Ecosystem + Query Generation
│         │
├─────────┴──────────────────────────────┤
│              P3: Data Collection       │ (15 agents × 20-40 queries each)
│  ┌─ Agent 1 ─────────────────────────┐ │
│  ├─ Agent 2 ─────────────────────────┤ │ ALL PARALLEL
│  ├─ Agent 3 ─────────────────────────┤ │
│  ├─ Agent 4-15 ──────────────────────┤ │
│                                        │
├────────────────────────────────────────┴────────────────────────────┤
│                     P4: Signal Extraction                          │
│  ┌─ Extract 1 ─────────────────────────────────────────────┐      │
│  ├─ Extract 2 ─────────────────────────────────────────────┤      │ PARALLEL
│  ├─ Extract 3-15 ──────────────────────────────────────────┤      │
│                                                                    │
├────────────────────────────────────────────────────────────────────┴─────────┤
│                          P5: Coordinator                                     │
│  ├─ Cluster ─┤─ Bottleneck ─┤─ Inefficiency ─┤─ Exposures (parallel) ─┤     │
│                                                                              │
├──────────────────────────────────────────────────────────────────────────────┼──┤
│                                                                              │P6│
│                                                                      Assembly │
│                                                                                │
▼ DONE (~45-55 seconds)
```

---

## 11. API Endpoints

**API Configuration:**

| Setting | Value | Notes |
|---------|-------|-------|
| Base URL | `http://localhost:8000/api` | Development |
| Rate Limit | 100 req/min per IP | Redis-based |
| Request Timeout | 60 seconds | Configurable |
| Max Payload | 10 MB | For file uploads |
| Auth | Bearer Token (JWT) | 24h expiry |

**Standard Response Format:**
```json
{
  "success": true,
  "data": { ... },
  "meta": {
    "request_id": "req_abc123",
    "duration_ms": 145,
    "timestamp": "2024-01-15T10:30:00Z"
  }
}
```

**Error Codes:**

| HTTP Code | Error Type | Description |
|-----------|-----------|-------------|
| 400 | `INVALID_REQUEST` | Malformed request or missing params |
| 401 | `UNAUTHORIZED` | Invalid or expired token |
| 404 | `NOT_FOUND` | Resource doesn't exist |
| 429 | `RATE_LIMITED` | Too many requests |
| 500 | `INTERNAL_ERROR` | Server error |
| 503 | `SERVICE_UNAVAILABLE` | Bright Data or DeepSeek down |

### 11.1 Company Endpoints

| Endpoint | Method | Response Time | Description |
|----------|--------|---------------|-------------|
| `/company/search` | GET | <100ms (DB), 2-3s (LLM) | Search companies |
| `/company/{id}` | GET | <50ms | Get company by ID |
| `/company/popular` | GET | <50ms (cached) | Popular company picks |

```python
# GET /api/company/search?q={query}
# Search for companies

@router.get("/company/search")
async def search_companies(q: str) -> list[Company]:
    """
    Search companies by name or ticker.
    Uses a combination of:
    1. Local database lookup
    2. External API (for unknown companies)
    """
    # First, check local database
    results = await db.query(
        "SELECT * FROM companies WHERE name ILIKE %s OR ticker ILIKE %s",
        (f"%{q}%", f"%{q}%")
    )
    
    if results:
        return [Company(**r) for r in results]
    
    # Fallback to DeepSeek for discovery
    prompt = f"Identify the company: {q}. Return name, ticker, sector."
    response = await deepseek.chat(prompt)
    # ...
```

### 11.2 Ecosystem Endpoints

```python
# POST /api/ecosystem/discover
# Discover ecosystem for a company

@router.post("/ecosystem/discover")
async def discover_ecosystem(request: DiscoverRequest) -> Ecosystem:
    """
    Use DeepSeek to discover company ecosystem.
    """
    prompt = ECOSYSTEM_DISCOVERY_PROMPT.format(
        company_name=request.company_name
    )
    
    response = await deepseek.chat(prompt)
    ecosystem_data = parse_json(response)
    
    # Save to database
    ecosystem = Ecosystem(
        id=str(uuid.uuid4()),
        primary_company=Company(**ecosystem_data["primary"]),
        competitors=[Company(**c) for c in ecosystem_data["competitors"]],
        customers=[Company(**c) for c in ecosystem_data["customers"]],
        suppliers=[Company(**c) for c in ecosystem_data["suppliers"]],
        adjacent=[Company(**c) for c in ecosystem_data["adjacent"]],
        created_at=datetime.now()
    )
    
    await db.save(ecosystem)
    return ecosystem


# PUT /api/ecosystem/{id}
# Edit ecosystem

@router.put("/ecosystem/{ecosystem_id}")
async def update_ecosystem(
    ecosystem_id: str,
    request: UpdateEcosystemRequest
) -> Ecosystem:
    """
    Add/remove companies from ecosystem.
    """
    ecosystem = await db.get(Ecosystem, ecosystem_id)
    
    if request.add_companies:
        for company in request.add_companies:
            if company.relation_type == "competitor":
                ecosystem.competitors.append(company)
            # ... etc
    
    if request.remove_company_ids:
        ecosystem.competitors = [
            c for c in ecosystem.competitors 
            if c.id not in request.remove_company_ids
        ]
        # ... etc
    
    await db.save(ecosystem)
    return ecosystem
```

### 11.3 Scan Endpoints

| Endpoint | Method | Response Time | Description |
|----------|--------|---------------|-------------|
| `/scan/start` | POST | <200ms (async start) | Initiate scan |
| `/scan/{id}/stream` | WS | N/A (streaming) | Real-time updates |
| `/scan/{id}/status` | GET | <50ms | Poll status |
| `/scan/{id}/cancel` | POST | <100ms | Cancel running scan |

**WebSocket Message Types:**

| Event | Payload | When Sent |
|-------|---------|-----------|
| `phase_start` | `{phase: "collection", total_queries: 275}` | Phase begins |
| `progress` | `{completed: 45, total: 275, current_company: "Micron"}` | Every 5 queries |
| `signal_extracted` | `{company: "Micron", lens: "financial", count: 3}` | Per-lens extraction done |
| `bottleneck_found` | `{layer: "HBM Memory", severity: 0.87}` | Coordinator detection |
| `scan_complete` | `{total_signals: 187, duration_sec: 48}` | Scan finished |
| `error` | `{code: "BRIGHT_DATA_ERROR", message: "..."}` | Error occurred |

```python
# POST /api/scan/start
# Start a new scan

@router.post("/scan/start")
async def start_scan(request: StartScanRequest) -> ScanStartResponse:
    """
    Start ecosystem scan.
    Returns scan_id for tracking.
    """
    scan_id = str(uuid.uuid4())
    
    # Create scan record
    scan = ScanResult(
        scan_id=scan_id,
        ecosystem_id=request.ecosystem_id,
        status="pending",
        phases=[],
        started_at=datetime.now()
    )
    await db.save(scan)
    
    # Start scan in background
    asyncio.create_task(
        scan_orchestrator.run(
            scan_id=scan_id,
            ecosystem_id=request.ecosystem_id,
            lens_profile=request.lens_profile
        )
    )
    
    return ScanStartResponse(scan_id=scan_id)


# WS /api/scan/{scan_id}/stream
# WebSocket for real-time updates

@router.websocket("/scan/{scan_id}/stream")
async def scan_stream(websocket: WebSocket, scan_id: str):
    """
    WebSocket endpoint for real-time scan updates.
    """
    await websocket_manager.connect(scan_id, websocket)
    
    try:
        while True:
            # Keep connection alive
            await websocket.receive_text()
    except WebSocketDisconnect:
        websocket_manager.disconnect(scan_id, websocket)


# GET /api/scan/{scan_id}/status
# Poll scan status (fallback for WebSocket)

@router.get("/scan/{scan_id}/status")
async def get_scan_status(scan_id: str) -> ScanResult:
    """
    Get current scan status.
    """
    scan = await db.get(ScanResult, scan_id)
    return scan
```

### 11.4 Dashboard Endpoints

| Endpoint | Method | Response Time | Cache | Description |
|----------|--------|---------------|-------|-------------|
| `/dashboard/{id}` | GET | <200ms | 5min | Full ecosystem dashboard |
| `/dashboard/{id}/company/{cid}` | GET | <100ms | 5min | Single company view |
| `/dashboard/{id}/signals` | GET | <100ms | 5min | All signals list |
| `/dashboard/{id}/export` | GET | 1-3s | None | CSV/PDF export |

**Dashboard Response Structure:**
```json
{
  "ecosystem": { "id": "...", "primary_company": {...}, ... },
  "scan": { "scan_id": "...", "status": "completed", "duration_sec": 48 },
  "bottlenecks": [
    {
      "bottleneck_id": "btl_abc12345",
      "layer": "HBM Memory",
      "description": "Production capacity cannot keep up with AI accelerator demand",
      "severity": 0.87,
      "trend": "worsening",
      "confidence": 0.85,
      "supporting_signals": ["sig_001", "sig_002", "sig_003"]
    }
  ],
  "inefficiencies": [
    {
      "market_focus": "GPU shortage",
      "reality": "HBM memory is the binding constraint",
      "confidence": 0.82,
      "insight": "Investor attention on GPU companies..."
    }
  ],
  "exposures": {
    "company_uuid_1": {"exposure_type": "BENEFICIARY", "severity": 0.2, "rationale": "..."},
    "company_uuid_2": {"exposure_type": "AT_RISK", "severity": 0.8, "rationale": "..."}
  },
  "signals_by_company": {
    "company_uuid_1": [{"signal_id": "sig_001", ...}, ...]
  },
  "stock_data": {
    "company_uuid_1": {"price": 98.45, "change_pct": 2.3, "volume": 15000000}
  },
  "meta": {
    "generated_at": "2024-01-15T10:30:00Z",
    "cache_expires_at": "2024-01-15T10:35:00Z"
  }
}
```

```python
# GET /api/dashboard/{ecosystem_id}
# Get full dashboard data

@router.get("/dashboard/{ecosystem_id}")
async def get_dashboard(ecosystem_id: str) -> DashboardData:
    """
    Get complete dashboard data for ecosystem.
    """
    # Get latest scan
    scan = await db.query_one(
        "SELECT * FROM scans WHERE ecosystem_id = %s ORDER BY completed_at DESC LIMIT 1",
        (ecosystem_id,)
    )
    
    # Get all signals
    signals = await db.query(
        "SELECT * FROM signals WHERE scan_id = %s",
        (scan.scan_id,)
    )
    
    # Get coordinator results
    coordinator = await db.get(CoordinatorResult, scan.scan_id)
    
    # Get stock data
    ecosystem = await db.get(Ecosystem, ecosystem_id)
    stock_data = {}
    for company in get_all_companies(ecosystem):
        if company.ticker:
            stock_data[company.id] = await stock_service.get_snapshot(company.ticker)
    
    return DashboardData(
        ecosystem=ecosystem,
        scan=scan,
        bottlenecks=coordinator.bottlenecks,
        inefficiencies=coordinator.inefficiencies,
        exposures=coordinator.exposures,
        signals_by_company=group_signals_by_company(signals),
        stock_data=stock_data
    )


# GET /api/dashboard/{ecosystem_id}/company/{company_id}
# Get per-company dashboard

@router.get("/dashboard/{ecosystem_id}/company/{company_id}")
async def get_company_dashboard(
    ecosystem_id: str,
    company_id: str
) -> CompanyDashboard:
    """
    Get dashboard data for a specific company.
    """
    # Similar to above, but filtered for one company
    # ...
```

---

## 12. Frontend Implementation

### 12.1 Project Structure

```
frontend/
├── src/
│   ├── App.tsx
│   ├── main.tsx
│   │
│   ├── pages/
│   │   ├── CompanySearchPage.tsx      # Screen 1
│   │   ├── EcosystemPage.tsx          # Screen 2
│   │   ├── LensConfigPage.tsx         # Screen 3
│   │   ├── ScanProgressPage.tsx       # Screen 4
│   │   ├── OverviewDashboard.tsx      # Screen 5
│   │   └── CompanyDashboard.tsx       # Screen 6
│   │
│   ├── components/
│   │   ├── company/
│   │   │   ├── CompanyCard.tsx
│   │   │   ├── CompanySearch.tsx
│   │   │   └── PopularPicks.tsx
│   │   │
│   │   ├── ecosystem/
│   │   │   ├── SupplyChainDiagram.tsx
│   │   │   ├── CompanyGrid.tsx
│   │   │   └── AddCompanyModal.tsx
│   │   │
│   │   ├── lens/
│   │   │   ├── LensCard.tsx
│   │   │   ├── IntensitySlider.tsx
│   │   │   └── KeywordInput.tsx
│   │   │
│   │   ├── scan/
│   │   │   ├── PhaseCard.tsx
│   │   │   ├── CompanyProgress.tsx
│   │   │   ├── ProgressRing.tsx
│   │   │   └── ScanSummary.tsx
│   │   │
│   │   └── dashboard/
│   │       ├── BottleneckCard.tsx
│   │       ├── InefficiencyCard.tsx
│   │       ├── ExposureMatrix.tsx
│   │       ├── SignalFeed.tsx
│   │       ├── SignalCard.tsx
│   │       ├── StockChart.tsx
│   │       ├── SentimentGauge.tsx
│   │       ├── RiskOpportunityCard.tsx
│   │       └── EvidenceDrawer.tsx
│   │
│   ├── hooks/
│   │   ├── useCompanySearch.ts
│   │   ├── useEcosystem.ts
│   │   ├── useLensConfig.ts
│   │   ├── useScanStream.ts           # WebSocket hook
│   │   └── useDashboard.ts
│   │
│   ├── api/
│   │   └── client.ts                  # API client
│   │
│   ├── types/
│   │   └── index.ts                   # TypeScript types
│   │
│   └── utils/
│       └── formatters.ts
│
├── package.json
├── tailwind.config.js
├── tsconfig.json
└── vite.config.ts
```

### 12.2 Key Components

#### 9.2.1 WebSocket Hook for Scan Progress

```typescript
// src/hooks/useScanStream.ts

import { useEffect, useState, useCallback } from 'react';

interface ScanEvent {
  type: string;
  phase?: number;
  progress?: number;
  message?: string;
  detail?: Record<string, unknown>;
}

interface PhaseStatus {
  phase: number;
  name: string;
  status: 'pending' | 'running' | 'completed' | 'failed';
  progress: number;
  message: string;
  duration?: number;
}

export function useScanStream(scanId: string | null) {
  const [phases, setPhases] = useState<PhaseStatus[]>([
    { phase: 1, name: 'Query Generation', status: 'pending', progress: 0, message: '' },
    { phase: 2, name: 'Data Collection', status: 'pending', progress: 0, message: '' },
    { phase: 3, name: 'Signal Extraction', status: 'pending', progress: 0, message: '' },
    { phase: 4, name: 'Signal Scoring', status: 'pending', progress: 0, message: '' },
    { phase: 5, name: 'Bottleneck Detection', status: 'pending', progress: 0, message: '' },
    { phase: 6, name: 'Dashboard Assembly', status: 'pending', progress: 0, message: '' },
  ]);
  const [companyProgress, setCompanyProgress] = useState<Record<string, any>>({});
  const [isComplete, setIsComplete] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!scanId) return;

    const ws = new WebSocket(`ws://localhost:8000/api/scan/${scanId}/stream`);

    ws.onmessage = (event) => {
      const data: ScanEvent = JSON.parse(event.data);

      switch (data.type) {
        case 'phase_started':
          setPhases(prev => prev.map(p => 
            p.phase === data.phase 
              ? { ...p, status: 'running', message: data.message || '' }
              : p
          ));
          break;

        case 'phase_progress':
          setPhases(prev => prev.map(p =>
            p.phase === data.phase
              ? { ...p, progress: data.progress || 0, message: data.message || '' }
              : p
          ));
          break;

        case 'phase_completed':
          setPhases(prev => prev.map(p =>
            p.phase === data.phase
              ? { ...p, status: 'completed', progress: 100, duration: data.detail?.duration_ms }
              : p
          ));
          break;

        case 'company_progress':
          setCompanyProgress(prev => ({
            ...prev,
            [data.detail?.company_id as string]: data.detail
          }));
          break;

        case 'scan_completed':
          setIsComplete(true);
          break;

        case 'scan_failed':
          setError(data.detail?.error as string);
          break;
      }
    };

    ws.onerror = () => {
      setError('WebSocket connection failed');
    };

    return () => {
      ws.close();
    };
  }, [scanId]);

  return { phases, companyProgress, isComplete, error };
}
```

#### 9.2.2 Phase Card Component

```typescript
// src/components/scan/PhaseCard.tsx

import { CheckCircle, XCircle, Loader2 } from 'lucide-react';

interface PhaseCardProps {
  phase: number;
  name: string;
  status: 'pending' | 'running' | 'completed' | 'failed';
  progress: number;
  message: string;
  duration?: number;
  children?: React.ReactNode; // For expandable content
}

export function PhaseCard({ 
  phase, 
  name, 
  status, 
  progress, 
  message, 
  duration,
  children 
}: PhaseCardProps) {
  return (
    <div className={`
      border rounded-lg p-4 transition-all
      ${status === 'running' ? 'border-blue-500 bg-blue-50' : 'border-gray-200'}
      ${status === 'completed' ? 'border-green-500 bg-green-50' : ''}
      ${status === 'failed' ? 'border-red-500 bg-red-50' : ''}
    `}>
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          {/* Phase number */}
          <div className={`
            w-8 h-8 rounded-full flex items-center justify-center text-sm font-bold
            ${status === 'pending' ? 'bg-gray-200 text-gray-500' : ''}
            ${status === 'running' ? 'bg-blue-500 text-white' : ''}
            ${status === 'completed' ? 'bg-green-500 text-white' : ''}
            ${status === 'failed' ? 'bg-red-500 text-white' : ''}
          `}>
            {phase}
          </div>
          
          {/* Phase name */}
          <div>
            <h3 className="font-medium">{name}</h3>
            <p className="text-sm text-gray-500">{message}</p>
          </div>
        </div>
        
        {/* Status icon / spinner */}
        <div className="flex items-center gap-2">
          {status === 'running' && (
            <>
              <Loader2 className="w-5 h-5 animate-spin text-blue-500" />
              <span className="text-sm text-gray-500">{progress}%</span>
            </>
          )}
          {status === 'completed' && (
            <>
              <CheckCircle className="w-5 h-5 text-green-500" />
              {duration && (
                <span className="text-sm text-gray-500">
                  {(duration / 1000).toFixed(1)}s
                </span>
              )}
            </>
          )}
          {status === 'failed' && (
            <XCircle className="w-5 h-5 text-red-500" />
          )}
        </div>
      </div>
      
      {/* Progress bar */}
      {status === 'running' && (
        <div className="mt-3 h-2 bg-gray-200 rounded-full overflow-hidden">
          <div 
            className="h-full bg-blue-500 transition-all duration-300"
            style={{ width: `${progress}%` }}
          />
        </div>
      )}
      
      {/* Expandable content (for company progress in Phase 3-4) */}
      {children && (
        <div className="mt-3 border-t pt-3">
          {children}
        </div>
      )}
    </div>
  );
}
```

#### 9.2.3 Signal Card Component

```typescript
// src/components/dashboard/SignalCard.tsx

import { ExternalLink, TrendingUp, TrendingDown, Minus } from 'lucide-react';

interface SignalCardProps {
  signal: {
    headline: string;
    detail: string;
    signal_type: string;
    direction: 'positive' | 'negative' | 'neutral';
    confidence: number;
    source_urls: string[];
    timestamp: string;
  };
}

export function SignalCard({ signal }: SignalCardProps) {
  const directionIcon = {
    positive: <TrendingUp className="w-4 h-4 text-green-500" />,
    negative: <TrendingDown className="w-4 h-4 text-red-500" />,
    neutral: <Minus className="w-4 h-4 text-gray-500" />
  };

  const confidenceColor = signal.confidence >= 0.8 
    ? 'text-green-600' 
    : signal.confidence >= 0.5 
      ? 'text-yellow-600' 
      : 'text-red-600';

  return (
    <div className="border rounded-lg p-4 hover:shadow-md transition-shadow">
      <div className="flex items-start justify-between">
        <div className="flex items-center gap-2">
          {directionIcon[signal.direction]}
          <span className="text-xs px-2 py-1 bg-gray-100 rounded">
            {signal.signal_type.replace(/_/g, ' ')}
          </span>
        </div>
        <span className={`text-sm font-medium ${confidenceColor}`}>
          {(signal.confidence * 100).toFixed(0)}%
        </span>
      </div>
      
      <h4 className="font-medium mt-2">{signal.headline}</h4>
      <p className="text-sm text-gray-600 mt-1">{signal.detail}</p>
      
      <div className="flex items-center justify-between mt-3 text-xs text-gray-500">
        <span>{new Date(signal.timestamp).toLocaleDateString()}</span>
        {signal.source_urls.length > 0 && (
          <a 
            href={signal.source_urls[0]} 
            target="_blank" 
            rel="noopener noreferrer"
            className="flex items-center gap-1 text-blue-500 hover:underline"
          >
            Evidence <ExternalLink className="w-3 h-3" />
          </a>
        )}
      </div>
    </div>
  );
}
```

---

## 13. Demo Mode

### 13.1 Purpose

Demo mode provides:
1. **Fallback** when APIs fail during hackathon demo
2. **Fast iteration** during development without API costs
3. **Predictable output** for presentation

### 13.2 Mock Data

```python
# backend/demo/mock_data.py

DEMO_ECOSYSTEM = {
    "id": "demo-ecosystem-001",
    "primary_company": {
        "id": "micron",
        "name": "Micron Technology",
        "ticker": "MU",
        "sector": "Semiconductors"
    },
    "competitors": [
        {"id": "sk-hynix", "name": "SK hynix", "ticker": "000660.KS", "sector": "Semiconductors"},
        {"id": "samsung", "name": "Samsung Electronics", "ticker": "005930.KS", "sector": "Semiconductors"}
    ],
    "customers": [
        {"id": "nvidia", "name": "Nvidia", "ticker": "NVDA", "sector": "Semiconductors"},
        {"id": "amd", "name": "AMD", "ticker": "AMD", "sector": "Semiconductors"},
        {"id": "microsoft", "name": "Microsoft", "ticker": "MSFT", "sector": "Technology"},
        {"id": "meta", "name": "Meta Platforms", "ticker": "META", "sector": "Technology"},
        {"id": "amazon", "name": "Amazon", "ticker": "AMZN", "sector": "Technology"}
    ],
    "suppliers": [
        {"id": "applied-materials", "name": "Applied Materials", "ticker": "AMAT", "sector": "Semiconductors"},
        {"id": "lam-research", "name": "Lam Research", "ticker": "LRCX", "sector": "Semiconductors"},
        {"id": "asml", "name": "ASML", "ticker": "ASML", "sector": "Semiconductors"}
    ],
    "adjacent": [
        {"id": "tsmc", "name": "TSMC", "ticker": "TSM", "sector": "Semiconductors"}
    ]
}

DEMO_SIGNALS = {
    "micron": [
        {
            "signal_id": "sig-001",
            "headline": "Micron Q2 earnings beat estimates with HBM revenue surge",
            "detail": "Micron reported Q2 revenue of $8.7B, beating estimates of $8.2B. HBM memory revenue grew 40% YoY driven by AI server demand.",
            "signal_type": "earnings_beat",
            "direction": "positive",
            "confidence": 0.95,
            "lens_id": "financial",
            "source_urls": ["https://www.bloomberg.com/..."],
            "company_mentions": ["Nvidia", "SK hynix"]
        },
        {
            "signal_id": "sig-002",
            "headline": "Micron expanding HBM3E production capacity in Idaho",
            "detail": "Micron announced $3B investment to expand HBM3E production at its Idaho fab, aiming to double HBM capacity by Q4 2026.",
            "signal_type": "capacity_expansion",
            "direction": "positive",
            "confidence": 0.92,
            "lens_id": "technical",
            "source_urls": ["https://www.semianalysis.com/..."],
            "company_mentions": []
        },
        {
            "signal_id": "sig-003",
            "headline": "HBM pricing expected to rise 15-20% in Q3",
            "detail": "TrendForce reports HBM contract prices increasing 15-20% for Q3 due to supply constraints and strong AI demand.",
            "signal_type": "price_increase",
            "direction": "positive",
            "confidence": 0.88,
            "lens_id": "pricing",
            "source_urls": ["https://www.trendforce.com/..."],
            "company_mentions": ["SK hynix", "Samsung"]
        }
    ],
    "nvidia": [
        {
            "signal_id": "sig-010",
            "headline": "Nvidia H200 production constrained by HBM supply",
            "detail": "Multiple sources indicate Nvidia H200 shipments are being limited by HBM3E availability, with lead times extending to 16+ weeks.",
            "signal_type": "capacity_constraint",
            "direction": "negative",
            "confidence": 0.87,
            "lens_id": "technical",
            "source_urls": ["https://www.reuters.com/..."],
            "company_mentions": ["Micron", "SK hynix"]
        },
        {
            "signal_id": "sig-011",
            "headline": "Strong demand for AI GPUs continues",
            "detail": "Cloud providers Microsoft, Meta, and Amazon have increased H100/H200 orders, with demand exceeding supply through 2026.",
            "signal_type": "demand_strong",
            "direction": "positive",
            "confidence": 0.93,
            "lens_id": "financial",
            "source_urls": ["https://www.bloomberg.com/..."],
            "company_mentions": ["Microsoft", "Meta", "Amazon"]
        }
    ]
    # ... more signals for other companies
}

DEMO_BOTTLENECK = {
    "bottleneck_id": "bn-001",
    "layer": "HBM Memory",
    "description": "High-bandwidth memory production capacity cannot keep up with AI accelerator demand. SK hynix, Micron, and Samsung are all operating at maximum capacity with no significant expansion until late 2026.",
    "severity": 0.87,
    "trend": "worsening",
    "supporting_signals": ["sig-001", "sig-002", "sig-003", "sig-010"],
    "confidence": 0.85,
    "affected_companies": ["Nvidia", "AMD", "Microsoft", "Meta", "Amazon"]
}

DEMO_INEFFICIENCY = {
    "inefficiency_id": "ineff-001",
    "description": "Market attention is disproportionately focused on GPU companies (Nvidia, AMD) while the actual bottleneck is in memory supply.",
    "market_focus": "GPU shortage and Nvidia stock performance",
    "reality": "HBM memory is the binding constraint; memory suppliers have more pricing power than reflected in current valuations",
    "confidence": 0.82,
    "trading_implication": "Memory suppliers (Micron, SK hynix) may outperform expectations relative to GPU companies"
}

DEMO_EXPOSURES = {
    "micron": {
        "exposure_type": "beneficiary",
        "severity": 0.2,
        "reasoning": "Micron benefits from HBM bottleneck with strong pricing power and capacity expansion",
        "risks": ["Execution risk on Idaho expansion", "Potential demand slowdown"],
        "opportunities": ["Pricing power through 2026", "Market share gain vs Samsung"],
        "analyst_questions": ["What is HBM yield rate?", "When will new capacity come online?"]
    },
    "nvidia": {
        "exposure_type": "at_risk",
        "severity": 0.8,
        "reasoning": "Nvidia GPU production is constrained by HBM supply, limiting shipments",
        "risks": ["Delivery delays to cloud customers", "Potential market share loss to AMD"],
        "opportunities": ["Locked-in demand backlog", "Price increases possible"],
        "analyst_questions": ["Has Nvidia secured HBM supply?", "Impact on Q3-Q4 guidance?"]
    }
    # ... more exposures
}
```

### 13.3 Demo Mode Implementation

```python
# backend/config.py

import os

class Settings:
    DEMO_MODE: bool = os.getenv("DEMO_MODE", "false").lower() == "true"
    DEMO_SCAN_DURATION_MS: int = 5000  # Simulate 5-second scan
    
settings = Settings()


# backend/services/scan_orchestrator.py

from demo.mock_data import (
    DEMO_ECOSYSTEM, DEMO_SIGNALS, DEMO_BOTTLENECK, 
    DEMO_INEFFICIENCY, DEMO_EXPOSURES
)

class ScanOrchestrator:
    async def run(self, scan_id: str, ecosystem_id: str, lens_profile: LensProfile):
        if settings.DEMO_MODE:
            return await self._run_demo(scan_id)
        else:
            return await self._run_real(scan_id, ecosystem_id, lens_profile)
    
    async def _run_demo(self, scan_id: str):
        """
        Run a simulated scan with demo data.
        Sends realistic WebSocket events with delays.
        """
        # Phase 1: Query Generation
        await self._emit(scan_id, "phase_started", phase=1, message="Generating queries...")
        await asyncio.sleep(0.5)
        await self._emit(scan_id, "phase_completed", phase=1, duration_ms=500)
        
        # Phase 2: Data Collection (with company progress)
        await self._emit(scan_id, "phase_started", phase=2, message="Collecting data...")
        companies = ["Micron", "SK hynix", "Samsung", "Nvidia", "AMD", "Microsoft"]
        for i, company in enumerate(companies):
            await asyncio.sleep(0.3)
            await self._emit(scan_id, "company_progress", 
                detail={"company": company, "status": "completed", "sources": 35 + i*5})
            await self._emit(scan_id, "phase_progress", phase=2, 
                progress=int((i+1) / len(companies) * 100))
        await self._emit(scan_id, "phase_completed", phase=2, duration_ms=2000)
        
        # Phase 3-6: Similar pattern...
        # ...
        
        # Final: Return demo data
        await self._emit(scan_id, "scan_completed", 
            detail={"signals": 47, "bottlenecks": 1})
        
        # Save demo results to database
        await self._save_demo_results(scan_id)
```

---

## 14. Deployment

### 14.1 Environment Variables

```bash
# .env

# Bright Data
BRIGHT_DATA_API_KEY=your-api-key
BRIGHT_DATA_SERP_ENDPOINT=https://api.brightdata.com/serp
BRIGHT_DATA_SCRAPER_ENDPOINT=https://api.brightdata.com/scraper
BRIGHT_DATA_BROWSER_ENDPOINT=https://api.brightdata.com/browser

# DeepSeek (Azure)
AZURE_OPENAI_ENDPOINT=https://your-resource.openai.azure.com
AZURE_OPENAI_API_KEY=your-api-key
DEEPSEEK_MODEL=deepseek-r4-pro

# Database
DATABASE_URL=postgresql://user:pass@localhost:5432/constraintalpha
REDIS_URL=redis://localhost:6379

# Yahoo Finance
YAHOO_FINANCE_API_KEY=your-api-key  # Optional, free tier works without

# App Settings
DEMO_MODE=false
LOG_LEVEL=INFO
CORS_ORIGINS=http://localhost:3000
```

### 14.2 Docker Compose

```yaml
# docker-compose.yml

version: '3.8'

services:
  backend:
    build: ./backend
    ports:
      - "8000:8000"
    environment:
      - DATABASE_URL=postgresql://postgres:postgres@db:5432/constraintalpha
      - REDIS_URL=redis://redis:6379
    env_file:
      - .env
    depends_on:
      - db
      - redis

  frontend:
    build: ./frontend
    ports:
      - "3000:3000"
    environment:
      - VITE_API_URL=http://localhost:8000

  db:
    image: postgres:15
    environment:
      - POSTGRES_USER=postgres
      - POSTGRES_PASSWORD=postgres
      - POSTGRES_DB=constraintalpha
    volumes:
      - postgres_data:/var/lib/postgresql/data

  redis:
    image: redis:7
    volumes:
      - redis_data:/data

volumes:
  postgres_data:
  redis_data:
```

### 14.3 Quick Start

```bash
# Clone and setup
git clone https://github.com/your-repo/constraintalpha
cd constraintalpha

# Copy environment file
cp .env.example .env
# Edit .env with your API keys

# Start with Docker
docker-compose up -d

# Or run locally
# Backend
cd backend
pip install -r requirements.txt
uvicorn main:app --reload --port 8000

# Frontend (new terminal)
cd frontend
npm install
npm run dev
```

---

## 15. Implementation Checklist

### Phase 1: Core MVP (Hackathon)

- [ ] **Backend Setup**
  - [ ] FastAPI project structure
  - [ ] Database models (SQLAlchemy)
  - [ ] Redis connection
  - [ ] Environment configuration

- [ ] **Bright Data Integration**
  - [ ] SERP API client
  - [ ] Test news search
  - [ ] Test web search

- [ ] **DeepSeek Integration**
  - [ ] Azure OpenAI client
  - [ ] Test ecosystem discovery prompt
  - [ ] Test signal extraction prompt

- [ ] **Company Agent**
  - [ ] Query generation logic
  - [ ] Parallel scraping with semaphore
  - [ ] Signal extraction per lens

- [ ] **Coordinator Agent**
  - [ ] Signal clustering
  - [ ] Bottleneck detection
  - [ ] Company exposure mapping

- [ ] **API Endpoints**
  - [ ] POST /api/ecosystem/discover
  - [ ] POST /api/scan/start
  - [ ] WS /api/scan/{id}/stream
  - [ ] GET /api/dashboard/{ecosystem_id}

- [ ] **Demo Mode**
  - [ ] Mock ecosystem data
  - [ ] Mock signals
  - [ ] Mock bottleneck/exposures
  - [ ] Simulated scan with WebSocket events

- [ ] **Frontend**
  - [ ] Company search page
  - [ ] Ecosystem review page
  - [ ] Lens configuration page
  - [ ] Scan progress page (WebSocket)
  - [ ] Overview dashboard
  - [ ] Company dashboard

### Phase 2: Full Features

- [ ] **Additional Scraping**
  - [ ] Browser API for Twitter
  - [ ] Browser API for Reddit
  - [ ] Web Unlocker for SemiAnalysis
  - [ ] LinkedIn job postings

- [ ] **Caching**
  - [ ] Redis caching layer
  - [ ] Cache invalidation logic
  - [ ] TTL configuration per source

- [ ] **Stock Data**
  - [ ] Yahoo Finance integration
  - [ ] Real-time price updates
  - [ ] Historical charts

- [ ] **Error Handling**
  - [ ] Graceful degradation
  - [ ] Partial results handling
  - [ ] Retry logic

### Phase 3: Polish

- [ ] **Historical Tracking**
  - [ ] Daily snapshots
  - [ ] Trend charts
  - [ ] Change detection

- [ ] **Alerts**
  - [ ] Bottleneck severity threshold alerts
  - [ ] New signal notifications
  - [ ] Email/Slack integration

- [ ] **Export**
  - [ ] PDF report generation
  - [ ] CSV data export

- [ ] **Mobile**
  - [ ] Responsive design
  - [ ] Mobile-optimized dashboard

---

## Appendix: Quick Reference

### A. Signal Type Taxonomy

```
CAPACITY:     capacity_expansion, capacity_constraint
PRICING:      price_increase, price_decrease
REGULATORY:   regulatory_risk, regulatory_benefit
DEMAND:       demand_strong, demand_weak
COMPETITIVE:  competitive_win, competitive_loss
SENTIMENT:    sentiment_bullish, sentiment_bearish
SUPPLY:       supply_risk
PARTNERSHIP:  partnership
EARNINGS:     earnings_beat, earnings_miss
GUIDANCE:     guidance_raised, guidance_lowered
```

### B. Lens to Source Mapping

```python
LENS_SOURCE_MAP = {
    "financial": ["serp_news", "scraper"],      # SERP + SeekingAlpha
    "technical": ["serp_news", "unlocker"],     # SERP + SemiAnalysis
    "pricing": ["serp_news", "scraper"],        # SERP + TrendForce
    "political": ["serp_news", "scraper"],      # SERP + Commerce.gov
    "geographical": ["serp_news"],              # SERP only
    "sentiment": ["serp_news", "browser"],      # SERP + Reddit
    "social": ["browser"],                      # Twitter, Reddit
    "competitive": ["serp_news"]                # SERP only
}
```

### C. API Quick Reference

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/company/search?q=` | Search companies |
| POST | `/api/ecosystem/discover` | Discover ecosystem |
| PUT | `/api/ecosystem/{id}` | Edit ecosystem |
| GET | `/api/lens/preset/{ecosystem_id}` | Get lens preset |
| POST | `/api/scan/start` | Start scan |
| WS | `/api/scan/{id}/stream` | Scan progress |
| GET | `/api/scan/{id}/status` | Scan status |
| GET | `/api/dashboard/{ecosystem_id}` | Dashboard data |
| GET | `/api/dashboard/{ecosystem_id}/company/{company_id}` | Company data |

---

### D. Hackathon Compliance Checklist

**Track 2: Finance & Market Intelligence Requirements:**

| Requirement | How We Meet It | Section |
|-------------|---------------|---------|
| "Ingest and structure live financial web data" | Multi-source scraping → structured Signal objects | §4, §7 |
| "Combine signals from multiple sources into structured intelligence objects" | Signal, Bottleneck, Exposure objects with confidence scores | §4 |
| "Deliver alternative data at coverage and frequency real decisions require" | SEC filings, job postings, pricing data, social signals | §6 |
| "Give AI agents live financial context" | Company Agents + Coordinator Agent with live web data | §8 |

**Specific Use Cases from Hackathon:**

| Use Case | Our Feature | Status |
|----------|-------------|--------|
| Alternative data pipelines (job postings, pricing) | Job posting signals, competitive pricing tracker | ✅ |
| Filing and regulatory monitors | SEC EDGAR monitor with real-time alerts | ✅ |
| Competitive pricing systems | TrendForce, DRAMeXchange, pricing news integration | ✅ |
| Earnings intelligence tools | Earnings signals with pre-earnings indicator detection | ✅ |
| Supplier/vendor risk systems | Supplier risk scoring with financial health signals | ✅ |
| Multi-source synthesis engines | Bottleneck detection across 15+ companies | ✅ |

**Bright Data Integration (Required):**

| Bright Data Product | Our Usage | Why Required |
|--------------------|-----------|--------------|
| **SERP API** | Google News, earnings searches | Real-time news without CAPTCHA |
| **Web Scraper API** | SEC EDGAR, SeekingAlpha, TrendForce | Extract structured data from complex sites |
| **Web Unlocker** | SemiAnalysis, protected industry sites | Access high-value blocked content |
| **Browser API** | Twitter, Reddit, LinkedIn jobs | JS rendering for dynamic social content |

---

### E. Key Differentiators vs Competition

| Feature | ConstraintAlpha | Generic Sentiment Tools |
|---------|-----------------|------------------------|
| **Multi-company analysis** | ✅ 15+ companies per scan | ❌ Single company |
| **Supply chain bottleneck detection** | ✅ Cross-company constraint mapping | ❌ Not supported |
| **Structured intelligence objects** | ✅ Confidence-scored, source-linked | ❌ Raw text output |
| **Real-time frequency** | ✅ News < 5min, social < 15min | ❌ Batch processing |
| **Alternative data** | ✅ Jobs, filings, pricing, social | ❌ News only |
| **Agentic architecture** | ✅ Parallel company agents | ❌ Sequential processing |

---

**End of Implementation Guide**

*Version 2.0 — Hackathon Submission*  
*Track: Finance & Market Intelligence*  
*Last updated: May 27, 2026*
