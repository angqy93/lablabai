"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { FileDown } from "lucide-react";
import { api } from "@/lib/api";
import type { NewsCountsResponse, NewsResponse } from "@/lib/types";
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
