"use client";

import { useEffect, useState } from "react";
import { FileDown, ExternalLink } from "lucide-react";
import { api } from "@/lib/api";
import type { NewsCountsResponse, NewsItem, NewsResponse } from "@/lib/types";
import { type CanonicalLensId, LENS_OPTIONS } from "@/lib/lens-config";
import { DirectionChip } from "./DirectionChip";
import { getLensDisplay } from "@/lib/lens-config";

type Tab = CanonicalLensId;

// Initial render shows this many per lens (matches the snapshot bucket cap).
// Show-more grows the visible list in steps of this size to keep payloads small.
const PAGE_SIZE = 5;
// Social tone breakdown is the headline of the social view — it needs to be
// accurate from first paint. Fetch all social items up front rather than
// paginating, so the bullish/bearish/neutral split doesn't shift after a
// Show more click. Social lenses are small (typically <20 items).
const SOCIAL_LIMIT = 100;
function _lensFetchLimit(lens: Tab | string): number {
  return lens === "social" ? SOCIAL_LIMIT : PAGE_SIZE;
}

interface ToneBreakdown { positive: number; negative: number; neutral: number; }

interface Props {
  companyName: string;
  ticker: string | null;
  initialCounts?: Record<string, number>;
  initialIntelligence?: Record<string, NewsItem[]>;
  initialTone?: Record<string, ToneBreakdown>;
}

export function NewsTable({ companyName, ticker, initialCounts, initialTone }: Props) {
  const [tab, setTab] = useState<Tab>("news");
  // Per-lens visible-window target. Social shows everything from the start so
  // the tone breakdown is accurate without requiring a Show more click; other
  // lenses paginate in PAGE_SIZE chunks.
  const [visibleByLens, setVisibleByLens] = useState<Record<Tab, number>>({
    social: SOCIAL_LIMIT, news: PAGE_SIZE, industry: PAGE_SIZE,
    fundamentals: PAGE_SIZE, context: PAGE_SIZE,
  });
  const [loadingMore, setLoadingMore] = useState(false);
  const [data, setData] = useState<NewsResponse | null>(null);
  const [counts, setCounts] = useState<NewsCountsResponse | null>(
    initialCounts
      ? ({ by_lens: initialCounts, total: Object.values(initialCounts).reduce((a, b) => a + b, 0),
           news: 0, analyst: 0, filing: 0, social: 0, jobs: 0, other: 0 } as NewsCountsResponse)
      : null
  );
  const [loading, setLoading] = useState(false);

  // Fetch lens counts once per company.
  useEffect(() => {
    let cancelled = false;
    api
      .newsCounts(companyName)
      .then((c) => {
        if (cancelled) return;
        const byLensTotal = Object.values(c.by_lens ?? {}).reduce((a: number, b: number) => a + b, 0);
        if (byLensTotal === 0 && initialCounts && Object.values(initialCounts).some((v) => v > 0)) {
          return; // keep snapshot-derived counts
        }
        setCounts(c);
      })
      .catch(() => !cancelled && setCounts(null));
    return () => {
      cancelled = true;
    };
  }, [companyName, initialCounts]);

  // Switch tab or company: always fetch fresh, never cache. Simpler than
  // managing prefetch state across navigation and mechanically impossible
  // to leak the previous company's items. The parent passes key={...} so
  // this component remounts on company switch — no stale closures either.
  useEffect(() => {
    let cancelled = false;
    setData(null);
    setLoading(true);
    setVisibleByLens((prev) => ({
      ...prev,
      [tab]: tab === "social" ? SOCIAL_LIMIT : PAGE_SIZE,
    }));
    api
      .news(companyName, { limit: _lensFetchLimit(tab), lens: tab })
      .then((r) => {
        if (!cancelled) setData(r);
      })
      .catch(() => { if (!cancelled) setData(null); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [tab, companyName]);

  const allItems = data?.items ?? [];
  const visibleLimit = visibleByLens[tab] ?? PAGE_SIZE;
  const items = allItems.slice(0, visibleLimit);
  // hasMore trusts the API response over lens counts, which can disagree with
  // what the items endpoint actually returns (different bucketing / dedupe
  // paths). If the last fetch gave us fewer rows than we asked for, the API
  // has nothing more — stop offering Show more even if counts say otherwise.
  const localHasMore = items.length < allItems.length;
  const apiHasMore = allItems.length >= visibleLimit;
  const hasMore = localHasMore || apiHasMore;

  async function loadMore() {
    if (loadingMore) return;
    const nextLimit = visibleLimit + PAGE_SIZE;
    const scopedCompany = companyName;
    const scopedTab = tab;
    setLoadingMore(true);
    try {
      // Only hit the API when we've revealed everything we already have AND the
      // last response was "full" (suggests the server has more rows to give).
      if (items.length >= allItems.length && apiHasMore) {
        const r = await api.news(scopedCompany, { limit: nextLimit, lens: scopedTab });
        // Discard if company or tab changed during the fetch.
        if (scopedCompany !== companyName || scopedTab !== tab) return;
        setData(r);
      }
      if (scopedCompany === companyName && scopedTab === tab) {
        setVisibleByLens((prev) => ({ ...prev, [scopedTab]: nextLimit }));
      }
    } finally {
      setLoadingMore(false);
    }
  }

  return (
    <div className="card p-6">
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-base font-semibold flex items-center gap-2">
          <span
            className="inline-block w-1.5 h-4 rounded-sm"
            style={{ background: "var(--color-primary)" }}
          />
          Intelligence: {companyName}
          {ticker ? (
            <span
              className="font-normal"
              style={{ color: "var(--color-ink-muted)" }}
            >
              ({ticker})
            </span>
          ) : null}
        </h2>
        <button
          className="btn-ghost flex items-center gap-2 opacity-60 cursor-not-allowed"
          disabled
          title="PDF export coming soon"
        >
          <FileDown size={14} /> Export PDF
          <span
            className="text-[9px] font-semibold uppercase tracking-wider px-1.5 py-0.5 rounded"
            style={{ background: "var(--color-bg-card-alt)", color: "var(--color-ink-muted)" }}
          >
            Soon
          </span>
        </button>
      </div>

      {/* 5 lens tabs */}
      <div
        className="flex items-center gap-1 mb-5 -mx-1 border-b overflow-x-auto"
        style={{ borderColor: "var(--color-border-soft)" }}
      >
        {LENS_OPTIONS.map((lens) => {
          const count = counts?.by_lens?.[lens.id] ?? null;
          const active = tab === lens.id;
          return (
            <button
              key={lens.id}
              onClick={() => setTab(lens.id)}
              className="px-3 py-2 text-sm flex items-center gap-1.5 -mb-px transition shrink-0"
              style={{
                color: active ? lens.color : "var(--color-ink-muted)",
                borderBottom: active ? `2px solid ${lens.color}` : "2px solid transparent",
                fontWeight: active ? 600 : 500,
              }}
            >
              <span>{lens.icon}</span>
              {lens.label}
              {count !== null ? (
                <span
                  className="text-xs tabular-nums"
                  style={{ color: "var(--color-ink-muted)" }}
                >
                  ({count})
                </span>
              ) : null}
            </button>
          );
        })}
      </div>

      {loading ? (
        <div className="py-10 text-center text-sm" style={{ color: "var(--color-ink-muted)" }}>
          Loading…
        </div>
      ) : items.length === 0 ? (
        <EmptyHint text="No items found for this lens." />
      ) : tab === "social" ? (
        <SocialView items={items} tone={initialTone?.["social"]} />
      ) : (
        <ul className="flex flex-col">
          {items.map((it, idx) => (
            <li
              key={it.id}
              className="grid grid-cols-12 gap-3 items-center py-3"
              style={{
                borderTop: idx === 0 ? "none" : "1px solid var(--color-border-soft)",
              }}
            >
              <div className="col-span-2">
                <div
                  className="text-xs font-semibold uppercase tracking-wider truncate flex items-center gap-1"
                  style={{ color: "var(--color-ink)" }}
                >
                  <span className="truncate">{it.source}</span>
                  {it.lens_id && it.lens_id !== "unknown"
                    ? (() => {
                        const lens = getLensDisplay(it.lens_id);
                        return (
                          <span
                            className="shrink-0 px-1 rounded"
                            style={{
                              background: `${lens.color}22`,
                              color: lens.color,
                              fontSize: "9px",
                            }}
                            title={lens.label}
                          >
                            {lens.icon}
                          </span>
                        );
                      })()
                    : null}
                </div>
                <div className="text-xs" style={{ color: "var(--color-ink-muted)" }}>
                  {it.age_label}
                </div>
              </div>
              <div className="col-span-8">
                <a
                  href={it.url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-sm hover:underline"
                  style={{ color: "var(--color-ink)" }}
                >
                  {it.headline}
                </a>
                {it.snippet ? (
                  <p
                    className="text-xs mt-0.5 line-clamp-2"
                    style={{ color: "var(--color-ink-muted)" }}
                  >
                    {it.snippet}
                  </p>
                ) : null}
              </div>
              <div className="col-span-2 flex justify-end">
                <DirectionChip direction={it.direction} />
              </div>
            </li>
          ))}
        </ul>
      )}

      {hasMore && items.length > 0 ? (
        <div className="mt-5 flex justify-center">
          <button
            className="text-sm font-medium hover:underline disabled:opacity-50"
            style={{ color: "var(--color-primary)" }}
            onClick={loadMore}
            disabled={loadingMore}
          >
            {loadingMore ? "Loading…" : "Show more"}
          </button>
        </div>
      ) : null}
    </div>
  );
}

function EmptyHint({ text }: { text: string }) {
  return (
    <div className="py-10 text-center text-sm" style={{ color: "var(--color-ink-muted)" }}>
      {text}
    </div>
  );
}

function SocialView({ items, tone }: { items: NewsItem[]; tone?: ToneBreakdown }) {
  // Use snapshot tone totals when available (covers ALL items, not just 5 displayed).
  const bullish = tone?.positive ?? items.filter((i) => i.direction === "positive").length;
  const bearish = tone?.negative ?? items.filter((i) => i.direction === "negative").length;
  const neutral = tone?.neutral ?? items.filter((i) => i.direction === "neutral").length;
  const total = tone ? (tone.positive + tone.negative + tone.neutral) : items.length;

  return (
    <div>
      {/* Tone breakdown */}
      <div className="mb-5">
        <div
          className="text-[10px] font-semibold uppercase tracking-widest mb-2"
          style={{ color: "var(--color-ink-muted)" }}
        >
          Tone Breakdown · {total} posts
        </div>
        <div className="flex gap-3">
          {[
            { label: "Bullish", count: bullish, color: "var(--color-bullish)" },
            { label: "Bearish", count: bearish, color: "var(--color-bearish)" },
            { label: "Neutral", count: neutral, color: "var(--color-ink-muted)" },
          ].map(({ label, count, color }) => (
            <div
              key={label}
              className="flex-1 rounded-lg p-3 text-center"
              style={{ background: "var(--color-bg-card-alt)" }}
            >
              <div className="text-xl font-semibold" style={{ color }}>
                {count}
              </div>
              <div className="text-[10px] uppercase tracking-wider mt-0.5" style={{ color: "var(--color-ink-muted)" }}>
                {label} · {total > 0 ? Math.round((count / total) * 100) : 0}%
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Top discussions */}
      <div
        className="text-[10px] font-semibold uppercase tracking-widest mb-2"
        style={{ color: "var(--color-ink-muted)" }}
      >
        Top Discussions
      </div>
      <ul className="flex flex-col divide-y" style={{ borderColor: "var(--color-border-soft)" }}>
        {items.map((it) => {
          const isReddit = it.url.includes("reddit.com");
          const isX = it.url.includes("x.com") || it.url.includes("twitter.com");
          const platform = isReddit ? "Reddit" : isX ? "X" : it.source;
          return (
            <li key={it.id} className="py-2.5 flex items-center gap-3">
              <div
                className="shrink-0 text-[9px] font-semibold uppercase tracking-wider w-14 text-right"
                style={{ color: "var(--color-ink-muted)" }}
              >
                {platform}
                {it.age_label ? (
                  <div className="font-normal normal-case tracking-normal">{it.age_label}</div>
                ) : null}
              </div>
              <a
                href={it.url}
                target="_blank"
                rel="noreferrer"
                className="flex-1 text-sm hover:underline min-w-0 truncate"
                style={{ color: "var(--color-ink)" }}
                title={it.headline}
              >
                {it.headline}
              </a>
              <div className="shrink-0 flex items-center gap-2">
                <DirectionChip direction={it.direction} />
                <a href={it.url} target="_blank" rel="noreferrer" style={{ color: "var(--color-ink-muted)" }}>
                  <ExternalLink size={11} />
                </a>
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
