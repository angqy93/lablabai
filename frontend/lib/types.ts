export type RelationType = "competitor" | "customer" | "supplier" | "adjacent";

export type Verdict = "BUY" | "ACCUMULATE" | "HOLD" | "REDUCE" | "AVOID";

export interface OHLCBar {
  date: string;
  close: number | null;
  open: number | null;
  high: number | null;
  low: number | null;
  volume: number | null;
}

export interface Quote {
  ticker: string;
  current: number | null;
  day_change_pct: number | null;
  week_change_pct: number | null;
  month_change_pct: number | null;
  ohlc_30d: OHLCBar[];
  fetched_at?: number;
}

export interface QuotesResponse {
  quotes: Record<string, Quote>;
  count: number;
}

export interface ScanListItem {
  scan_id: number;
  intensity: string;
  status: string;
  started_at: string | null;
  completed_at: string | null;
  headline: string;
  overall_direction: string | null;
  bottleneck_count: number;
  exposure_counts: Record<string, number>;
  verdict_counts: Record<string, number>;
}

export interface ScanListResponse {
  company_name: string;
  ticker: string | null;
  scans: ScanListItem[];
}

export type DiffChangeType =
  | "new"
  | "disappeared"
  | "direction_change"
  | "confidence_shift"
  | "unchanged";

export interface DiffSignalChange {
  signal_id: string | null;
  headline: string | null;
  change_type: DiffChangeType;
  prev_direction: Direction | null;
  new_direction: Direction | null;
  prev_confidence: number | null;
  new_confidence: number | null;
  delta_confidence: number | null;
  company_id?: number;
}

export interface DirectoryItem {
  ticker: string;
  name: string;
  cik: string | null;
  is_curated: boolean;
  source: string;
}

export interface DirectoryResponse {
  query: string;
  count: number;
  items: DirectoryItem[];
}

export interface CalibrationExample {
  signal_id: string;
  company: string;
  ticker: string | null;
  first_seen_at: string | null;
  return_30d: number | null;
  return_90d: number | null;
  headline: string | null;
}

export interface DerivedPlay {
  id: number;
  target_ticker: string;
  target_name: string;
  exposure_type: "beneficiary" | "at_risk";
  hops: number;
  severity: number | null;
  confidence: number | null;
  reasoning: string | null;
  source_signal_id: string | null;
  target_company_id: number | null;
}

export interface DerivedResponse {
  primary: { name: string; ticker: string | null };
  scan_id: number | null;
  derived: DerivedPlay[];
  has_data: boolean;
}

export type CatalystKind =
  | "earnings"
  | "regulator"
  | "product"
  | "investor_day"
  | "filing";

export interface CatalystItem {
  id: number;
  event_date: string;
  days_out: number;
  kind: CatalystKind | string;
  summary: string;
  source_url: string | null;
  confidence: number | null;
}

export interface CatalystsResponse {
  company_name: string;
  ticker: string | null;
  window_days: number;
  catalysts: CatalystItem[];
  count: number;
}

export interface CalibrationResponse {
  signal: {
    signal_id: string;
    signal_type: string | null;
    direction: Direction | null;
    headline: string | null;
  };
  similar_count: number;
  tight_count: number;
  matured_count_30d: number;
  matured_count_90d: number;
  avg_return_30d: number | null;
  avg_return_90d: number | null;
  hit_rate_30d: number | null;
  examples: CalibrationExample[];
  has_calibration: boolean;
  is_matured: boolean;
}

export interface DiffResponse {
  company_name: string;
  ticker: string | null;
  to_scan: number | null;
  to_scan_at?: string | null;
  from_scan: number | null;
  from_scan_at?: string | null;
  signal_changes: DiffSignalChange[];
  verdict_change: {
    prev: Verdict;
    new: Verdict;
    prev_conviction?: number;
    new_conviction?: number;
  } | null;
  has_diff: boolean;
  reason?: string;
}

// G6: per-peer exposure surfaced on the PeerImpactMap card.
export interface PeerExposure {
  exposure_type: "beneficiary" | "at_risk" | "neutral";
  hops: number;
  severity: number | null;
  confidence: number | null;
  blurb: string;
  supporting_signals: ResolvedSignal[];
}

export interface CompanyMeta {
  name: string;
  ticker: string | null;
  sector: string | null;
  search_name?: string | null;
  has_data?: boolean;
  signal_count?: number;
  last_scan_at?: string | null;
  readacross_direction?: "positive" | "negative" | "neutral" | null;
  verdict?: Verdict | null;
  verdict_conviction?: number | null;
  // G6: "why this peer is in this bucket" (max 15 words). NULL for legacy edges.
  reason?: string | null;
  // G6: per-peer propagation blurb keyed against the primary's signals.
  exposure?: PeerExposure | null;
}

export interface CompanyListResponse {
  companies: CompanyMeta[];
}

export interface EcosystemResponse {
  primary: CompanyMeta;
  competitors: CompanyMeta[];
  customers: CompanyMeta[];
  suppliers: CompanyMeta[];
  adjacent: CompanyMeta[];
  discovered_now?: boolean;
  // J7: server-persisted picker selection from the latest completed scan.
  // null when the primary has no scan yet (treat as "show all").
  picker_selection?: {
    competitors: string[];
    customers: string[];
    suppliers: string[];
    adjacent: string[];
  } | null;
}

export type Direction = "positive" | "negative" | "neutral";

/** Legacy deterministic shape from build_summary. */
export interface SummaryCardLegacy {
  title: string;
  headline: string;
  detail: string;
  upside_label?: string;
  severity_label?: string;
}

/** Richer shape produced by the narrative_agent. */
export interface SummaryCardNarrative {
  hook: string;
  narrative: string;
  why_it_matters: string;
  source_urls: string[];
  supporting_signal_ids: string[];
}

export type SummaryCard = SummaryCardLegacy | SummaryCardNarrative;

export interface SummaryNewsBullet {
  text: string;
  source_urls: string[];
}

export interface TopNewsItem {
  headline: string;
  url: string;
  source: string;
  age_label: string | null;
  direction: Direction;
}

export interface SummaryResponse {
  company_name: string;
  ticker: string | null;
  // News summary can be either old flat strings or new {text, source_urls}.
  news_summary: (string | SummaryNewsBullet)[];
  opportunity: SummaryCard | null;
  risk: SummaryCard | null;
  has_data: boolean;
  top_news?: TopNewsItem[];
}

export function isNarrativeCard(c: SummaryCard | null | undefined): c is SummaryCardNarrative {
  return !!c && "narrative" in c;
}

export type SourceClass =
  | "news"
  | "analyst"
  | "filing"
  | "social"
  | "jobs"
  | "other";

export interface NewsItem {
  id: string;
  source: string;
  source_class?: SourceClass;
  source_credibility: number;
  url: string;
  headline: string;
  snippet: string;
  published_at: string | null;
  age_label: string;
  direction: Direction;
  lens_id: string;
  importance_score: number;
}

export interface NewsResponse {
  company_name: string;
  ticker: string | null;
  items: NewsItem[];
  has_data: boolean;
  applied_class_filter?: SourceClass[];
}

export type ScanStatus = "running" | "completed" | "failed" | "pending";

export interface WatchlistItem {
  name: string;
  ticker: string | null;
  sector: string | null;
  last_scan_at: string | null;
  last_scan_completed_at: string | null;
  last_scan_status: ScanStatus | null;
  scanned_today_utc: boolean;
  scan_count: number;
  next_run_at_utc: string | null;
  frequency_hours: number;
  schedule_enabled: boolean;
  scheduled_hour_utc: number | null;
  scheduled_minute_utc: number | null;
}

export interface SignalFirstSeenItem {
  signal_id: string;
  first_seen_at: string | null;
  direction: Direction | string;
  headline: string;
}

export interface NewsCountsResponse {
  news: number;
  analyst: number;
  filing: number;
  social: number;
  jobs: number;
  other: number;
  total: number;
  by_lens?: {
    social: number;
    news: number;
    industry: number;
    fundamentals: number;
    context: number;
  };
}

export interface SentimentTone {
  bullish: number;
  bearish: number;
  neutral: number;
}

export interface SentimentVolumeBucket {
  date: string;
  count: number;
}

export interface SentimentViralThread {
  source: string;
  url: string;
  title: string;
  score: number;
  age_label: string;
}

export interface SentimentResponse {
  company_name: string;
  ticker: string | null;
  volume_30d: SentimentVolumeBucket[];
  tone: SentimentTone;
  viral_threads: SentimentViralThread[];
  total_social_items: number;
  has_data: boolean;
}

export interface CustomCompany {
  name: string;
  ticker: string | null;
  relation_type: RelationType;
}

export interface StoredEcosystemSelection {
  competitors: string[];
  customers: string[];
  suppliers: string[];
  adjacent: string[];
  custom: CustomCompany[];
}

export type ExposureType = "beneficiary" | "at_risk" | "neutral";

export interface ReadacrossSignal {
  signal_id: string | null;
  company: string;
  lens_id: string | null;
  headline: string | null;
  direction: Direction | null;
  confidence: number | null;
  cited_by_bottleneck: boolean;
  // Pre-resolved evidence records (when the backend embeds them). PeerImpactBrief
  // uses these to render the Sources chip without a lazy /api/evidence fetch.
  evidence?: EvidenceRecord[];
}

export interface ReadacrossResponse {
  scan_id: number | null;
  primary: { name: string; ticker: string | null; sector: string | null };
  peer: {
    name: string;
    ticker: string | null;
    sector: string | null;
    relation_type: RelationType | null;
  };
  exposure_type: ExposureType | null;
  severity: number | null;
  reasoning: string | null;
  supporting_signals: ReadacrossSignal[];
  has_exposure: boolean;
}

export interface EvidenceRelatedNews {
  url: string;
  headline: string;
  source: string;
  source_class: SourceClass | string;
}

export interface EvidenceRecord {
  signal_id: string;
  company: string;
  lens_id: string | null;
  headline: string;
  direction: Direction | string;
  source_urls: string[];
  related_news: EvidenceRelatedNews[];
}

// G5: a sig_xxx code resolved to a readable record by the backend.
export interface ResolvedSignal {
  signal_id: string;
  headline: string;
  lens_id: string;
  direction: Direction | string;
  confidence: number;
}

// G8: POST /api/scan request body. Mirrors backend ScanRequest.
export interface StartScanRequest {
  company_name: string;
  company_ticker?: string | null;
  intensity: "low" | "medium" | "high";
  custom_keywords?: string[];
  // H9: each pick carries its relation_type so backend H6 can build the
  // ecosystem without re-asking the LLM.
  additional_companies?: {
    name: string;
    ticker?: string | null;
    relation_type?: RelationType | null;
  }[];
  // H6: when true, skip ecosystem_agent on the backend and use
  // additional_companies as the entire ecosystem.
  use_picker_only?: boolean;
  // R7 (v0.10.2): subset of 5 canonical lens ids to run. Omit / empty
  // = all 5 lenses (backward compatible).
  lenses?: string[];
}

export interface BriefBottleneck {
  layer: string | null;
  description: string | null;
  severity: number | null;
  trend: "worsening" | "stable" | "improving" | null;
  // G5: was string[]; backend now returns ResolvedSignal[].
  supporting_signals: ResolvedSignal[];
  supporting_signal_evidence?: EvidenceRecord[];
  confidence: number | null;
}

export interface BriefExposureItem {
  company: string;
  ticker: string | null;
  severity: number | null;
  reasoning: string | null;
}

export interface BriefContradiction {
  signal_a_id?: string;
  signal_b_id?: string;
  company_a?: string;
  company_b?: string;
  lens_a?: string;
  lens_b?: string;
  description?: string;
  // G5: same resolved-signal treatment as bottlenecks.
  supporting_signals?: ResolvedSignal[];
}

export interface RecommendationResponse {
  company: { name: string; ticker: string | null; sector: string | null };
  scan_id?: number;
  verdict?: Verdict;
  conviction?: number;
  time_horizon?: string;
  target_price?: number | null;
  stop_price?: number | null;
  thesis?: string;
  key_drivers?: string[];
  key_risks?: string[];
  created_at?: string;
  has_recommendation: boolean;
}

export interface BriefPrimary {
  name: string;
  ticker: string | null;
  sector: string | null;
  verdict?: Verdict;
  verdict_conviction?: number;
  verdict_horizon?: string;
  verdict_thesis?: string;
  verdict_target_price?: number | null;
  verdict_stop_price?: number | null;
  verdict_drivers?: string[];
  verdict_risks?: string[];
}

export interface BriefResponse {
  scan_id: number | null;
  primary: BriefPrimary;
  headline: string;
  overall_direction: "positive" | "negative" | "neutral" | "mixed";
  key_risks: string[];
  key_opportunities: string[];
  bottlenecks: BriefBottleneck[];
  beneficiaries: BriefExposureItem[];
  at_risk: BriefExposureItem[];
  neutral_exposures: BriefExposureItem[];
  contradictions: BriefContradiction[];
  corroborations: Array<{ a: string; b: string; boost: number }>;
  scan_completed_at: string | null;
  has_brief: boolean;
}

// J3: prebuilt dashboard snapshot. payload mirrors the existing endpoint
// shapes (BriefResponse, EcosystemResponse, etc.) but in one envelope so
// the dashboard renders from a single round-trip.
export interface DashboardSnapshotEnvelope {
  id: number;
  scan_id: number;
  scan_date: string;
  built_at: string | null;
  schema_version: number;
}

export interface DashboardSnapshotResponse {
  snapshot: DashboardSnapshotEnvelope | null;
  fallback: boolean;
  scan_id?: number | null;
  message?: string;
  // payload fields (flattened beside snapshot envelope)
  scan?: {
    id: number;
    primary_id: number;
    scan_date: string;
    intensity: string;
    status: string;
    completed_at: string | null;
  };
  primary?: BriefPrimary;
  ecosystem?: {
    primary: CompanyMeta;
    competitors: CompanyMeta[];
    customers: CompanyMeta[];
    suppliers: CompanyMeta[];
    adjacent: CompanyMeta[];
    // J7: scan's server-side picker selection, carried in the snapshot.
    picker_selection?: {
      competitors: string[];
      customers: string[];
      suppliers: string[];
      adjacent: string[];
    } | null;
  };
  brief?: Omit<BriefResponse, "scan_id" | "primary" | "scan_completed_at" | "has_brief">;
  summary_cards?: SummaryResponse;
  top_news?: TopNewsItem[];
  narrative?: Record<string, SummaryResponse>;
  news_top_50?: NewsItem[];
  stock_chart?: {
    tickers: string[];
    quotes: QuotesResponse["quotes"];
    signal_markers: SignalFirstSeenItem[];
  };
  catalysts?: CatalystsResponse["catalysts"];
  derived_plays?: Array<{
    target_ticker: string;
    target_name: string;
    exposure_type: string;
    hops: number;
    severity: number | null;
    confidence: number | null;
    reasoning: string | null;
    source_signal: ResolvedSignal | null;
  }>;
  peer_exposures?: Record<string, PeerExposure>;
  peer_data?: Record<string, PeerViewResponse>;
  intelligence?: Record<string, NewsItem[]>;
  intelligence_counts?: Record<string, number>;
  intelligence_tone?: Record<string, { positive: number; negative: number; neutral: number }>;
  built_at?: string;
  schema_version?: number;
}

export interface ScanCalendarEntry {
  scan_date: string;
  scan_id: number;
  status: string;
  intensity: string;
}

export interface ScanCalendarResponse {
  company_name: string;
  dates: ScanCalendarEntry[];
}

export interface PeerViewResponse {
  summary: SummaryResponse;
  news_items: NewsItem[];
  catalysts: CatalystItem[];
  signal_markers: SignalFirstSeenItem[];
  readacross: ReadacrossResponse | null;
  // Bundled so the peer Intelligence tab renders from this one call
  // (same shape as the primary snapshot) — no separate per-lens fetches.
  intelligence?: Record<string, NewsItem[]>;
  intelligence_counts?: Record<string, number>;
  intelligence_tone?: Record<string, { positive: number; negative: number; neutral: number }>;
}
