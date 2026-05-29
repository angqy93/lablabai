"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  FileDown,
  SlidersHorizontal,
  Newspaper,
  MessagesSquare,
} from "lucide-react";
import { api } from "@/lib/api";
import type {
  Direction,
  NewsCountsResponse,
  NewsResponse,
  SentimentResponse,
  SourceClass,
} from "@/lib/types";
import { DirectionChip } from "./DirectionChip";
import { SentimentPulse } from "./SentimentPulse";
import { getLensDisplay } from "@/lib/lens-config";

type Tab = "news" | "sentiment";

const TAB_DEFS: Array<{
  key: Tab;
  label: string;
  icon: React.ReactNode;
  classes?: SourceClass[];
}> = [
  // F11: Filings + Workforce tabs removed (no real content; the
  // filing source_class is always empty and Workforce was LinkedIn /
  // Glassdoor pages that don't move verdicts).
  { key: "news", label: "News & Analyst", icon: <Newspaper size={14} />, classes: ["news", "analyst"] },
  { key: "sentiment", label: "Sentiment", icon: <MessagesSquare size={14} /> },
];

interface Props {
  companyName: string;
  ticker: string | null;
}

export function NewsTable({ companyName, ticker }: Props) {
  const router = useRouter();
  const [tab, setTab] = useState<Tab>("news");
  const [data, setData] = useState<NewsResponse | null>(null);
  const [sentiment, setSentiment] = useState<SentimentResponse | null>(null);
  const [counts, setCounts] = useState<NewsCountsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [directionFilter, setDirectionFilter] = useState<Direction | "all">("all");

  useEffect(() => {
    setDirectionFilter("all");
  }, [tab, companyName]);

  // F9: fetch tab counts once per company.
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

  useEffect(() => {
    let cancelled = false;
    setLoading(true);

    async function load() {
      try {
        if (tab === "sentiment") {
          const r = await api.sentiment(companyName);
          if (!cancelled) {
            setSentiment(r);
            setData(null);
          }
        } else {
          const def = TAB_DEFS.find((t) => t.key === tab)!;
          const r = await api.news(companyName, { limit: 15, classes: def.classes });
          if (!cancelled) {
            setData(r);
            setSentiment(null);
          }
        }
      } catch {
        if (!cancelled) {
          setData(null);
          setSentiment(null);
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    load();
    return () => {
      cancelled = true;
    };
  }, [tab, companyName]);

  const items = data?.items ?? [];
  const filtered = useMemo(
    () =>
      directionFilter === "all"
        ? items
        : items.filter((i) => i.direction === directionFilter),
    [items, directionFilter]
  );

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
        <div className="flex items-center gap-2">
          {/* L4d: PDF export is not built yet. Badge it "Soon" rather than
              dangling a disabled button without explanation. */}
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
          {tab !== "sentiment" && (
            <div className="relative">
              <FilterMenu value={directionFilter} onChange={setDirectionFilter} />
            </div>
          )}
        </div>
      </div>

      <div
        className="flex items-center gap-1 mb-5 -mx-1 border-b"
        style={{ borderColor: "var(--color-border-soft)" }}
      >
        {TAB_DEFS.map((t) => {
          const count =
            t.key === "news"
              ? (counts?.news ?? 0) + (counts?.analyst ?? 0)
              : t.key === "sentiment"
              ? counts?.social ?? 0
              : null;
          return (
            <button
              key={t.key}
              onClick={() => setTab(t.key)}
              className="px-3 py-2 text-sm flex items-center gap-2 -mb-px transition"
              style={{
                color:
                  tab === t.key
                    ? "var(--color-primary)"
                    : "var(--color-ink-muted)",
                borderBottom:
                  tab === t.key
                    ? "2px solid var(--color-primary)"
                    : "2px solid transparent",
                fontWeight: tab === t.key ? 600 : 500,
              }}
            >
              {t.icon}
              {t.label}
              {counts && count !== null ? (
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
          Loading {tab}…
        </div>
      ) : tab === "sentiment" ? (
        sentiment ? (
          <SentimentPulse data={sentiment} />
        ) : (
          <EmptyHint text="No sentiment data available." />
        )
      ) : filtered.length === 0 ? (
        <EmptyHint text="No news items match the current filter." />
      ) : (
        <ul className="flex flex-col">
          {filtered.map((it, idx) => (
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

interface FilterProps {
  value: Direction | "all";
  onChange: (v: Direction | "all") => void;
}

function FilterMenu({ value, onChange }: FilterProps) {
  const [open, setOpen] = useState(false);
  const options: Array<{ value: Direction | "all"; label: string }> = [
    { value: "all", label: "All directions" },
    { value: "positive", label: "Bullish only" },
    { value: "negative", label: "Bearish only" },
    { value: "neutral", label: "Neutral only" },
  ];
  return (
    <>
      <button
        className="btn-ghost flex items-center gap-2"
        onClick={() => setOpen((o) => !o)}
      >
        <SlidersHorizontal size={14} /> Filters
      </button>
      {open ? (
        <div
          className="absolute right-0 mt-2 z-10 card p-2 flex flex-col"
          style={{ minWidth: "180px" }}
        >
          {options.map((o) => (
            <button
              key={o.value}
              onClick={() => {
                onChange(o.value);
                setOpen(false);
              }}
              className={`text-left text-sm px-3 py-2 rounded-lg ${
                value === o.value ? "nav-item-active" : ""
              }`}
              style={{ color: "var(--color-ink)" }}
            >
              {o.label}
            </button>
          ))}
        </div>
      ) : null}
    </>
  );
}
