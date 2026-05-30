"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { FileDown, ExternalLink } from "lucide-react";
import { api } from "@/lib/api";
import type { NewsCountsResponse, NewsItem, NewsResponse } from "@/lib/types";
import { LENS_OPTIONS, type CanonicalLensId } from "@/lib/lens-config";
import { DirectionChip } from "./DirectionChip";
import { getLensDisplay } from "@/lib/lens-config";

type Tab = CanonicalLensId;

interface Props {
  companyName: string;
  ticker: string | null;
}

export function NewsTable({ companyName, ticker }: Props) {
  const router = useRouter();
  const [tab, setTab] = useState<Tab>("news");
  const [data, setData] = useState<NewsResponse | null>(null);
  const [counts, setCounts] = useState<NewsCountsResponse | null>(null);
  const [loading, setLoading] = useState(false);

  // Fetch lens counts once per company.
  useEffect(() => {
    let cancelled = false;
    api
      .newsCounts(companyName)
      .then((c) => !cancelled && setCounts(c))
      .catch(() => !cancelled && setCounts(null));
    return () => {
      cancelled = true;
    };
  }, [companyName]);

  // Fetch news items for the active lens tab.
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api
      .news(companyName, { limit: 15, lens: tab })
      .then((r) => {
        if (!cancelled) setData(r);
      })
      .catch(() => {
        if (!cancelled) setData(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [tab, companyName]);

  const items = data?.items ?? [];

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
        <SocialView items={items} />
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

      <div className="mt-5 flex justify-center">
        <button
          className="text-sm font-medium hover:underline"
          style={{ color: "var(--color-primary)" }}
          onClick={() =>
            router.push(`/news?company=${encodeURIComponent(companyName)}`)
          }
        >
          View All Intelligence Reports
        </button>
      </div>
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

function SocialView({ items }: { items: NewsItem[] }) {
  const bullish = items.filter((i) => i.direction === "positive").length;
  const bearish = items.filter((i) => i.direction === "negative").length;
  const neutral = items.filter((i) => i.direction === "neutral").length;
  const total = items.length;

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
