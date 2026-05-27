import type {
  BriefResponse,
  CompanyListResponse,
  EcosystemResponse,
  NewsResponse,
  ReadacrossResponse,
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
  news: (company: string, limit = 10) =>
    getJSON<NewsResponse>(
      `/api/news/${encodeURIComponent(company)}?limit=${limit}`
    ),
  readacross: (primary: string, peer: string) =>
    getJSON<ReadacrossResponse>(
      `/api/readacross/${encodeURIComponent(primary)}/${encodeURIComponent(peer)}`
    ),
  brief: (primary: string) =>
    getJSON<BriefResponse>(`/api/brief/${encodeURIComponent(primary)}`),
};
