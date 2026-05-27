export type RelationType = "competitor" | "customer" | "supplier" | "adjacent";

export interface CompanyMeta {
  name: string;
  ticker: string | null;
  sector: string | null;
  search_name?: string | null;
  has_data?: boolean;
  signal_count?: number;
  last_scan_at?: string | null;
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
}

export type Direction = "positive" | "negative" | "neutral";

export interface SummaryCard {
  title: string;
  headline: string;
  detail: string;
  upside_label?: string;
  severity_label?: string;
}

export interface SummaryResponse {
  company_name: string;
  ticker: string | null;
  news_summary: string[];
  opportunity: SummaryCard | null;
  risk: SummaryCard | null;
  has_data: boolean;
}

export interface NewsItem {
  id: string;
  source: string;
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
