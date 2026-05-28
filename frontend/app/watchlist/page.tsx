"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  Check,
  Clock,
  Loader2,
  RefreshCw,
  Trash2,
  XCircle,
  History,
} from "lucide-react";

import { api } from "@/lib/api";
import type { WatchlistItem } from "@/lib/types";
import { Brand } from "@/components/Brand";
import { EmptyState } from "@/components/EmptyState";

const POLL_MS = 15_000;
const KL_TZ = "Asia/Kuala_Lumpur";

function ago(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  const diffSec = (Date.now() - d.getTime()) / 1000;
  if (diffSec < 60) return "just now";
  if (diffSec < 3600) return `${Math.round(diffSec / 60)} min ago`;
  if (diffSec < 86400) return `${Math.round(diffSec / 3600)} h ago`;
  return `${Math.round(diffSec / 86400)} d ago`;
}

function fmtUtc(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  const y = d.getUTCFullYear();
  const mo = String(d.getUTCMonth() + 1).padStart(2, "0");
  const da = String(d.getUTCDate()).padStart(2, "0");
  const hh = String(d.getUTCHours()).padStart(2, "0");
  const mm = String(d.getUTCMinutes()).padStart(2, "0");
  return `${y}-${mo}-${da} ${hh}:${mm} UTC`;
}

function fmtKL(iso: string | null): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("en-MY", {
      timeZone: KL_TZ,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
  } catch {
    return "—";
  }
}

export default function WatchlistPage() {
  const router = useRouter();
  const [items, setItems] = useState<WatchlistItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const inFlight = useRef(false);

  const fetchItems = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    setRefreshing(true);
    try {
      const r = await api.watchlist();
      setItems(r);
      setError(null);
    } catch (e) {
      setError(String(e));
    } finally {
      inFlight.current = false;
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    fetchItems();
    let timer: ReturnType<typeof setInterval> | null = null;
    function startPoll() {
      if (timer != null) return;
      timer = setInterval(fetchItems, POLL_MS);
    }
    function stopPoll() {
      if (timer != null) {
        clearInterval(timer);
        timer = null;
      }
    }
    function onVis() {
      if (document.visibilityState === "visible") {
        fetchItems();
        startPoll();
      } else {
        stopPoll();
      }
    }
    startPoll();
    document.addEventListener("visibilitychange", onVis);
    return () => {
      stopPoll();
      document.removeEventListener("visibilitychange", onVis);
    };
  }, [fetchItems]);

  async function remove(name: string) {
    if (!confirm(`Remove ${name} from your watchlist? Scan history stays.`)) return;
    // Optimistic.
    setItems((curr) => (curr ? curr.filter((c) => c.name !== name) : curr));
    try {
      await api.removeFromWatchlist(name);
    } catch (e) {
      setError(String(e));
      // Re-fetch to recover.
      fetchItems();
    }
  }

  const total = items?.length ?? 0;
  const today = useMemo(
    () => items?.filter((i) => i.scanned_today_utc).length ?? 0,
    [items]
  );

  return (
    <main className="max-w-6xl mx-auto px-8 py-10">
      <header className="flex items-center justify-between mb-8">
        <Brand />
        <div className="flex items-center gap-3">
          <button
            onClick={() => router.push("/scans")}
            className="btn-ghost flex items-center gap-2 text-sm"
          >
            <History size={14} /> Scan history
          </button>
          <button
            onClick={() => router.push("/")}
            className="btn-ghost text-sm"
          >
            ← Picker
          </button>
        </div>
      </header>

      <section className="mb-8 flex items-end justify-between gap-6">
        <div>
          <div
            className="text-xs uppercase tracking-widest mb-1"
            style={{ color: "var(--color-ink-muted)" }}
          >
            Peter's watchlist
          </div>
          <h1
            className="text-3xl font-semibold"
            style={{ color: "var(--color-ink)" }}
          >
            My Watchlist
          </h1>
          <p
            className="text-sm mt-2 max-w-2xl"
            style={{ color: "var(--color-ink-muted)" }}
          >
            Every company you scan auto-joins this list. The daily cron picks
            them up at the time shown on each card. Click a tile to open the
            dashboard.
          </p>
        </div>
        <div
          className="text-right text-xs flex flex-col gap-1"
          style={{ color: "var(--color-ink-muted)" }}
        >
          <div>
            <span
              className="font-semibold tabular-nums"
              style={{ color: "var(--color-ink)" }}
            >
              {total}
            </span>{" "}
            {total === 1 ? "company" : "companies"} ·{" "}
            <span
              className="font-semibold tabular-nums"
              style={{ color: "var(--color-bullish)" }}
            >
              {today}
            </span>{" "}
            scanned today
          </div>
          <button
            onClick={fetchItems}
            disabled={refreshing}
            className="inline-flex items-center gap-1 self-end hover:underline disabled:opacity-60"
            style={{ color: "var(--color-primary)" }}
          >
            <RefreshCw
              size={12}
              className={refreshing ? "animate-spin" : ""}
            />
            Refresh
          </button>
        </div>
      </section>

      {error ? (
        <div
          className="mb-6 px-4 py-3 rounded-lg text-sm"
          style={{
            background: "var(--color-bg-card-risk)",
            color: "var(--color-bearish)",
            border: "1px solid var(--color-border-soft)",
          }}
        >
          {error}
        </div>
      ) : null}

      {items === null ? (
        <CenteredHint text="Loading watchlist…" />
      ) : items.length === 0 ? (
        <EmptyState
          title="No companies in your watchlist yet"
          detail="Run a scan from the picker to add one."
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {items.map((item) => (
            <WatchlistCard
              key={item.name}
              item={item}
              onOpen={() =>
                router.push(`/dashboard?company=${encodeURIComponent(item.name)}`)
              }
              onRemove={() => remove(item.name)}
            />
          ))}
        </div>
      )}
    </main>
  );
}

interface CardProps {
  item: WatchlistItem;
  onOpen: () => void;
  onRemove: () => void;
}

function WatchlistCard({ item, onOpen, onRemove }: CardProps) {
  return (
    <article
      className="card p-5 flex flex-col gap-3 transition hover:-translate-y-0.5"
      style={{ borderColor: "var(--color-border-soft)" }}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <button
              onClick={onOpen}
              className="text-base font-semibold truncate text-left hover:underline"
              style={{ color: "var(--color-ink)" }}
            >
              {item.name}
            </button>
            {item.ticker ? (
              <span
                className="px-2 py-0.5 rounded-md text-[10px] font-semibold tracking-wider tabular-nums"
                style={{
                  background: "var(--color-bg-card-alt)",
                  color: "var(--color-primary)",
                  border: "1px solid var(--color-border-soft)",
                }}
              >
                {item.ticker}
              </span>
            ) : null}
          </div>
          {item.sector ? (
            <div
              className="text-[11px] uppercase tracking-wider"
              style={{ color: "var(--color-ink-muted)" }}
            >
              {item.sector}
            </div>
          ) : null}
        </div>
        <StatusPill item={item} />
      </div>

      <div className="grid grid-cols-2 gap-4 text-xs">
        <div>
          <div
            className="text-[10px] uppercase tracking-widest mb-0.5"
            style={{ color: "var(--color-ink-muted)" }}
          >
            Last scan
          </div>
          <div
            className="tabular-nums"
            style={{ color: "var(--color-ink)" }}
          >
            {fmtUtc(item.last_scan_at)}
          </div>
          <div style={{ color: "var(--color-ink-muted)" }}>
            {ago(item.last_scan_at)}
            {" · "}
            <span className="capitalize">{item.last_scan_status || "—"}</span>
            {" · "}
            <span>{item.scan_count} total</span>
          </div>
        </div>
        <div>
          <div
            className="text-[10px] uppercase tracking-widest mb-0.5"
            style={{ color: "var(--color-ink-muted)" }}
          >
            Next cron run
          </div>
          <div
            className="tabular-nums"
            style={{ color: "var(--color-ink)" }}
          >
            {fmtUtc(item.next_run_at_utc)}
          </div>
          <div
            className="tabular-nums"
            style={{ color: "var(--color-ink-muted)" }}
          >
            {fmtKL(item.next_run_at_utc)} {KL_TZ}
          </div>
          <div
            className="text-[10px] mt-0.5"
            style={{ color: "var(--color-ink-muted)" }}
          >
            every {item.frequency_hours}h ·{" "}
            {item.schedule_enabled ? "enabled" : "paused"}
          </div>
        </div>
      </div>

      <div className="flex items-center justify-between gap-3 mt-1">
        <button
          onClick={onRemove}
          className="text-xs inline-flex items-center gap-1 hover:underline"
          style={{ color: "var(--color-ink-muted)" }}
        >
          <Trash2 size={12} /> Remove from list
        </button>
        <button
          onClick={onOpen}
          className="text-sm inline-flex items-center gap-1 font-medium hover:underline"
          style={{ color: "var(--color-primary)" }}
        >
          Open dashboard <ArrowRight size={14} />
        </button>
      </div>
    </article>
  );
}

function StatusPill({ item }: { item: WatchlistItem }) {
  const { scanned_today_utc, last_scan_status } = item;
  let label = "Awaiting next run";
  let Icon = Clock;
  let bg = "var(--color-bg-card-alt)";
  let color = "var(--color-ink-muted)";
  let spin = false;

  if (scanned_today_utc && last_scan_status === "completed") {
    label = "Scanned today";
    Icon = Check;
    bg = "var(--color-bullish-bg)";
    color = "var(--color-bullish)";
  } else if (last_scan_status === "running") {
    label = "Running…";
    Icon = Loader2;
    bg = "var(--color-primary-soft)";
    color = "var(--color-primary)";
    spin = true;
  } else if (scanned_today_utc && last_scan_status === "failed") {
    label = "Failed today";
    Icon = XCircle;
    bg = "var(--color-bg-card-risk)";
    color = "var(--color-bearish)";
  }

  return (
    <span
      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold whitespace-nowrap"
      style={{ background: bg, color, border: "1px solid var(--color-border-soft)" }}
    >
      <Icon size={12} className={spin ? "animate-spin" : ""} />
      {label}
    </span>
  );
}

function CenteredHint({ text }: { text: string }) {
  return (
    <div
      className="card p-10 text-center text-sm"
      style={{ color: "var(--color-ink-muted)" }}
    >
      {text}
    </div>
  );
}
