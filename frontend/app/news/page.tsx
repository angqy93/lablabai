"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, Search, BookmarkCheck } from "lucide-react";

import { api } from "@/lib/api";
import type { Direction, NewsResponse } from "@/lib/types";
import {
  LENS_OPTIONS,
  LEGACY_LENS_DISPLAY,
  getLensDisplay,
  type CanonicalLensId,
} from "@/lib/lens-config";
import { Brand } from "@/components/Brand";
import { DirectionChip } from "@/components/DirectionChip";
import { EmptyState } from "@/components/EmptyState";

type SortMode = "importance" | "date";

const PAGE_SIZE = 50;

function NewsPageContent() {
  const router = useRouter();
  const sp = useSearchParams();
  const company = sp.get("company") || "";

  const [data, setData] = useState<NewsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const lensParam = sp.get("lens") as CanonicalLensId | null;
  const [activeLenses, setActiveLenses] = useState<Set<CanonicalLensId>>(
    lensParam && LENS_OPTIONS.some((l) => l.id === lensParam)
      ? new Set([lensParam])
      : new Set(LENS_OPTIONS.map((l) => l.id))
  );
  const [directionFilter, setDirectionFilter] = useState<Direction | "all">(
    "all"
  );
  const [sortMode, setSortMode] = useState<SortMode>("importance");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);

  useEffect(() => {
    if (!company) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    // Fetch all items across all classes; filter by lens client-side.
    api
      .news(company, { limit: 500 })
      .then((r) => !cancelled && setData(r))
      .catch((e) => !cancelled && setError(String(e)))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [company]);

  const filteredItems = useMemo(() => {
    const items = data?.items ?? [];
    const q = search.trim().toLowerCase();
    let out = items.filter((it) => {
      const canonical = LEGACY_LENS_DISPLAY[(it.lens_id || "").toLowerCase()];
      if (!canonical || !activeLenses.has(canonical)) return false;
      if (directionFilter !== "all" && it.direction !== directionFilter)
        return false;
      if (
        q &&
        !(
          it.headline.toLowerCase().includes(q) ||
          it.source.toLowerCase().includes(q)
        )
      )
        return false;
      return true;
    });
    out = [...out];
    if (sortMode === "importance") {
      out.sort((a, b) => b.importance_score - a.importance_score);
    } else {
      out.sort((a, b) => {
        const ad = a.published_at ? Date.parse(a.published_at) : 0;
        const bd = b.published_at ? Date.parse(b.published_at) : 0;
        return bd - ad;
      });
    }
    return out;
  }, [data, activeLenses, directionFilter, sortMode, search]);

  const visible = filteredItems.slice(0, page * PAGE_SIZE);
  const hasMore = visible.length < filteredItems.length;

  function toggleLens(id: CanonicalLensId) {
    setActiveLenses((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
    setPage(1);
  }

  if (!company) {
    return (
      <main className="max-w-6xl mx-auto px-8 py-10">
        <Brand />
        <EmptyState
          title="No company selected"
          detail="Open /news?company=NVIDIA (or click 'View All Intelligence Reports' on a dashboard)."
        />
      </main>
    );
  }

  return (
    <main className="max-w-6xl mx-auto px-8 py-10">
      <header className="flex items-center justify-between mb-6">
        <Brand />
        <div className="flex items-center gap-3">
          <button
            onClick={() => router.push("/watchlist")}
            className="btn-ghost flex items-center gap-2 text-xs"
          >
            <BookmarkCheck size={12} /> Watchlist
          </button>
          <button
            onClick={() =>
              router.push(`/dashboard?company=${encodeURIComponent(company)}`)
            }
            className="btn-ghost flex items-center gap-2 text-sm"
          >
            <ArrowLeft size={14} /> Back to dashboard
          </button>
        </div>
      </header>

      <div className="mb-6">
        <h1
          className="text-3xl font-semibold"
          style={{ color: "var(--color-ink)" }}
        >
          All intelligence for {company}
          {data?.ticker ? (
            <span
              className="ml-2 font-normal text-base"
              style={{ color: "var(--color-ink-muted)" }}
            >
              ({data.ticker})
            </span>
          ) : null}
        </h1>
        <p
          className="text-sm mt-1"
          style={{ color: "var(--color-ink-muted)" }}
        >
          All intelligence signals, filtered by research lens — ranked by
          importance.
        </p>
      </div>

      <section className="card p-5 mb-5">
        <div className="flex flex-wrap items-center gap-2 mb-3">
          {LENS_OPTIONS.map((lens) => {
            const active = activeLenses.has(lens.id);
            return (
              <button
                key={lens.id}
                onClick={() => toggleLens(lens.id)}
                className="px-3 py-1.5 rounded-full text-xs font-medium transition flex items-center gap-1.5"
                style={{
                  background: active ? lens.color : "var(--color-bg-card-alt)",
                  color: active ? "#fff" : "var(--color-ink)",
                  border: `1px solid ${active ? lens.color : "var(--color-border-soft)"}`,
                }}
              >
                <span>{lens.icon}</span>
                {lens.label}
              </button>
            );
          })}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-xs">
            <span style={{ color: "var(--color-ink-muted)" }}>Direction:</span>
            <select
              className="text-sm px-2 py-1 rounded-md"
              style={{
                background: "var(--color-bg-card)",
                border: "1px solid var(--color-border-soft)",
                color: "var(--color-ink)",
              }}
              value={directionFilter}
              onChange={(e) => {
                setDirectionFilter(e.target.value as Direction | "all");
                setPage(1);
              }}
            >
              <option value="all">All</option>
              <option value="positive">Bullish</option>
              <option value="negative">Bearish</option>
              <option value="neutral">Neutral</option>
            </select>
          </label>
          <label className="flex items-center gap-2 text-xs">
            <span style={{ color: "var(--color-ink-muted)" }}>Sort:</span>
            <select
              className="text-sm px-2 py-1 rounded-md"
              style={{
                background: "var(--color-bg-card)",
                border: "1px solid var(--color-border-soft)",
                color: "var(--color-ink)",
              }}
              value={sortMode}
              onChange={(e) => setSortMode(e.target.value as SortMode)}
            >
              <option value="importance">Importance</option>
              <option value="date">Date</option>
            </select>
          </label>
          <label className="flex items-center gap-2 text-xs flex-1 min-w-[200px]">
            <Search size={14} style={{ color: "var(--color-ink-muted)" }} />
            <input
              type="text"
              placeholder="Search headlines or sources…"
              className="text-sm flex-1 px-2 py-1 rounded-md"
              style={{
                background: "var(--color-bg-card)",
                border: "1px solid var(--color-border-soft)",
                color: "var(--color-ink)",
              }}
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </label>
          <span
            className="text-xs ml-auto"
            style={{ color: "var(--color-ink-muted)" }}
          >
            {filteredItems.length} item
            {filteredItems.length === 1 ? "" : "s"}
          </span>
        </div>
      </section>

      {loading ? (
        <div
          className="card p-10 text-center text-sm"
          style={{ color: "var(--color-ink-muted)" }}
        >
          Loading…
        </div>
      ) : error ? (
        <EmptyState title="Could not load news" detail={error} />
      ) : filteredItems.length === 0 ? (
        <EmptyState
          title="No items match the current filters"
          detail="Adjust lens, direction, or search filters."
        />
      ) : (
        <section className="card p-2">
          <ul>
            {visible.map((it, idx) => {
              const lens = getLensDisplay(it.lens_id);
              return (
                <li
                  key={it.id}
                  className="grid grid-cols-12 gap-3 items-center py-3 px-3"
                  style={{
                    borderTop:
                      idx === 0 ? "none" : "1px solid var(--color-border-soft)",
                  }}
                >
                  <div className="col-span-2">
                    <div
                      className="text-xs font-semibold uppercase tracking-wider truncate"
                      style={{ color: "var(--color-ink)" }}
                    >
                      {it.source}
                    </div>
                    <div
                      className="text-xs"
                      style={{ color: "var(--color-ink-muted)" }}
                    >
                      {it.age_label}
                    </div>
                  </div>
                  <div className="col-span-6">
                    <a
                      href={it.url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-sm hover:underline"
                      style={{ color: "var(--color-ink)" }}
                    >
                      {it.headline}
                    </a>
                  </div>
                  <div className="col-span-2 flex justify-start">
                    <span
                      className="px-2 py-0.5 rounded-full text-[10px] uppercase tracking-wider font-semibold flex items-center gap-1"
                      style={{
                        background: `${lens.color}22`,
                        color: lens.color,
                        border: `1px solid ${lens.color}44`,
                      }}
                    >
                      {lens.icon} {lens.label}
                    </span>
                  </div>
                  <div className="col-span-1 flex justify-end">
                    <DirectionChip direction={it.direction} />
                  </div>
                  <div
                    className="col-span-1 text-right text-xs tabular-nums"
                    style={{ color: "var(--color-ink-muted)" }}
                    title="Importance score"
                  >
                    {it.importance_score.toFixed(2)}
                  </div>
                </li>
              );
            })}
          </ul>
          {hasMore ? (
            <div className="p-4 flex justify-center">
              <button
                onClick={() => setPage((p) => p + 1)}
                className="btn-ghost text-sm"
              >
                Load more
              </button>
            </div>
          ) : null}
        </section>
      )}
    </main>
  );
}

function CenteredMessage({ text }: { text: string }) {
  return (
    <main className="min-h-screen flex items-center justify-center">
      <div
        className="text-sm"
        style={{ color: "var(--color-ink-muted)" }}
      >
        {text}
      </div>
    </main>
  );
}

export default function NewsPage() {
  return (
    <Suspense fallback={<CenteredMessage text="Loading…" />}>
      <NewsPageContent />
    </Suspense>
  );
}
