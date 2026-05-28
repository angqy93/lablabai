import type {
  BriefResponse,
  CalibrationResponse,
  CatalystsResponse,
  CompanyListResponse,
  DerivedResponse,
  DiffResponse,
  DirectoryResponse,
  EcosystemResponse,
  EvidenceRecord,
  NewsCountsResponse,
  NewsResponse,
  SignalFirstSeenItem,
  QuotesResponse,
  ReadacrossResponse,
  RecommendationResponse,
  ScanListResponse,
  SentimentResponse,
  SourceClass,
  SummaryResponse,
} from "./types";

const BASE = process.env.NEXT_PUBLIC_API_BASE || "http://127.0.0.1:8000";

async function getJSON<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { cache: "no-store" });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(`API ${res.status} ${path}: ${text.slice(0, 200)}`);
  }
  return (await res.json()) as T;
}

export const api = {
  companies: () => getJSON<CompanyListResponse>("/api/companies"),
  ecosystem: (company: string) =>
    getJSON<EcosystemResponse>(`/api/ecosystem/${encodeURIComponent(company)}`),
  summary: (company: string) =>
    getJSON<SummaryResponse>(`/api/summary/${encodeURIComponent(company)}`),
  news: (
    company: string,
    opts: { limit?: number; classes?: SourceClass[] } = {}
  ) => {
    const params = new URLSearchParams();
    params.set("limit", String(opts.limit ?? 10));
    if (opts.classes && opts.classes.length > 0) {
      params.set("classes", opts.classes.join(","));
    }
    return getJSON<NewsResponse>(
      `/api/news/${encodeURIComponent(company)}?${params.toString()}`
    );
  },
  sentiment: (company: string) =>
    getJSON<SentimentResponse>(`/api/sentiment/${encodeURIComponent(company)}`),
  newsCounts: (company: string) =>
    getJSON<NewsCountsResponse>(
      `/api/news/${encodeURIComponent(company)}/counts`
    ),
  readacross: (primary: string, peer: string) =>
    getJSON<ReadacrossResponse>(
      `/api/readacross/${encodeURIComponent(primary)}/${encodeURIComponent(peer)}`
    ),
  brief: (primary: string) =>
    getJSON<BriefResponse>(`/api/brief/${encodeURIComponent(primary)}`),
  recommendation: (company: string, primary?: string) => {
    const qs = primary ? `?primary=${encodeURIComponent(primary)}` : "";
    return getJSON<RecommendationResponse>(
      `/api/recommendation/${encodeURIComponent(company)}${qs}`
    );
  },
  quotes: (tickers: string[]) => {
    const list = tickers.filter(Boolean).join(",");
    return getJSON<QuotesResponse>(
      `/api/quotes?tickers=${encodeURIComponent(list)}`
    );
  },
  scans: (company: string) =>
    getJSON<ScanListResponse>(`/api/scans?company=${encodeURIComponent(company)}`),
  diff: (company: string) =>
    getJSON<DiffResponse>(`/api/diff/${encodeURIComponent(company)}`),
  calibration: (signalId: string) =>
    getJSON<CalibrationResponse>(
      `/api/calibration/${encodeURIComponent(signalId)}`
    ),
  catalysts: (company: string, windowDays = 90) =>
    getJSON<CatalystsResponse>(
      `/api/catalysts/${encodeURIComponent(company)}?window_days=${windowDays}`
    ),
  derived: (primary: string) =>
    getJSON<DerivedResponse>(`/api/derived/${encodeURIComponent(primary)}`),
  evidence: (scanId: number, signalId: string) =>
    getJSON<EvidenceRecord>(
      `/api/evidence/${scanId}/${encodeURIComponent(signalId)}`
    ),
  signalFirstSeen: (company: string) =>
    getJSON<SignalFirstSeenItem[]>(
      `/api/signal_first_seen/${encodeURIComponent(company)}`
    ),
  directory: (q: string, opts: { curatedOnly?: boolean; limit?: number } = {}) => {
    const params = new URLSearchParams();
    params.set("q", q);
    if (opts.curatedOnly) params.set("curated_only", "true");
    if (opts.limit) params.set("limit", String(opts.limit));
    return getJSON<DirectoryResponse>(`/api/directory?${params.toString()}`);
  },
};
