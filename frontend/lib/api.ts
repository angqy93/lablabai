import type {
  BriefResponse,
  CalibrationResponse,
  CatalystsResponse,
  CompanyListResponse,
  DashboardSnapshotResponse,
  DerivedResponse,
  DiffResponse,
  DirectoryResponse,
  EcosystemResponse,
  EvidenceRecord,
  NewsCountsResponse,
  NewsResponse,
  PeerViewResponse,
  ScanCalendarResponse,
  SignalFirstSeenItem,
  QuotesResponse,
  ReadacrossResponse,
  RecommendationResponse,
  ScanListResponse,
  SentimentResponse,
  SourceClass,
  StartScanRequest,
  SummaryResponse,
  WatchlistItem,
} from "./types";

// G8: fetch a POST /api/scan SSE stream. Caller iterates response.body
// to consume events.
export async function startScanStream(
  body: StartScanRequest
): Promise<Response> {
  const res = await fetch(`${BASE}/api/scan`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(
      `API ${res.status} /api/scan: ${text.slice(0, 200)}`
    );
  }
  return res;
}

const BASE = process.env.NEXT_PUBLIC_API_BASE || "http://127.0.0.1:8000";

async function getJSON<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { cache: "no-store" });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(`API ${res.status} ${path}: ${text.slice(0, 200)}`);
  }
  return (await res.json()) as T;
}

async function postJSON<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body == null ? "{}" : JSON.stringify(body),
  });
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
  // H12: cheap ping that warms Neon's connection pool. Fire on hover/
  // mount of pages that are about to do heavier queries.
  warmup: () => getJSON<{ ok: boolean }>("/api/warmup"),
  // G7: force ecosystem_agent to re-run and replace prior edges.
  rediscoverEcosystem: (company: string) =>
    postJSON<EcosystemResponse>(
      `/api/ecosystem/${encodeURIComponent(company)}/discover`
    ),
  summary: (company: string, primary?: string) => {
    const qs = primary ? `?primary=${encodeURIComponent(primary)}` : "";
    return getJSON<SummaryResponse>(
      `/api/summary/${encodeURIComponent(company)}${qs}`
    );
  },
  news: (
    company: string,
    opts: { limit?: number; classes?: SourceClass[]; primary?: string; lens?: string } = {}
  ) => {
    const params = new URLSearchParams();
    params.set("limit", String(opts.limit ?? 10));
    if (opts.classes && opts.classes.length > 0) {
      params.set("classes", opts.classes.join(","));
    }
    if (opts.primary) {
      params.set("primary", opts.primary);
    }
    if (opts.lens) {
      params.set("lens", opts.lens);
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
  peer: (primary: string, peer: string) =>
    getJSON<PeerViewResponse>(
      `/api/peer/${encodeURIComponent(primary)}/${encodeURIComponent(peer)}`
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
  // J3: single fast read of a prebuilt DashboardSnapshot.
  dashboard: (
    company: string,
    opts: { date?: string; scanId?: number } = {}
  ) => {
    const params = new URLSearchParams();
    if (opts.date) params.set("date", opts.date);
    if (opts.scanId != null) params.set("scan_id", String(opts.scanId));
    const qs = params.toString();
    return getJSON<DashboardSnapshotResponse>(
      `/api/dashboard/${encodeURIComponent(company)}${qs ? `?${qs}` : ""}`
    );
  },
  scanCalendar: (company: string) =>
    getJSON<ScanCalendarResponse>(
      `/api/scan_calendar/${encodeURIComponent(company)}`
    ),
  watchlist: () => getJSON<WatchlistItem[]>("/api/watchlist"),
  removeFromWatchlist: async (company: string) => {
    const res = await fetch(
      `${BASE}/api/watchlist/${encodeURIComponent(company)}/remove`,
      { method: "POST" }
    );
    if (!res.ok) {
      const text = await res.text().catch(() => "");
      throw new Error(`API ${res.status} watchlist remove: ${text.slice(0, 200)}`);
    }
  },
  setSchedule: async (
    company: string,
    hour_utc: number,
    minute_utc: number
  ) => {
    const res = await fetch(
      `${BASE}/api/watchlist/${encodeURIComponent(company)}/schedule`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ hour_utc, minute_utc, enabled: true }),
      }
    );
    if (!res.ok) {
      const text = await res.text().catch(() => "");
      throw new Error(`API ${res.status} schedule: ${text.slice(0, 200)}`);
    }
    return (await res.json()) as {
      primary: string;
      scheduled_hour_utc: number;
      scheduled_minute_utc: number;
      enabled: boolean;
      next_run_at: string | null;
    };
  },
  directory: (q: string, opts: { curatedOnly?: boolean; limit?: number } = {}) => {
    const params = new URLSearchParams();
    params.set("q", q);
    if (opts.curatedOnly) params.set("curated_only", "true");
    if (opts.limit) params.set("limit", String(opts.limit));
    return getJSON<DirectoryResponse>(`/api/directory?${params.toString()}`);
  },
};
