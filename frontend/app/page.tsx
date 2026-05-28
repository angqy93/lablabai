"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Search, ArrowRight, History, BookmarkCheck } from "lucide-react";

import { api } from "@/lib/api";
import { setLastActiveCompany } from "@/lib/storage";
import type { CompanyMeta, DirectoryItem } from "@/lib/types";
import { Brand } from "@/components/Brand";
import { CompanyCard } from "@/components/CompanyCard";
import { EmptyState } from "@/components/EmptyState";

export default function PickerPage() {
  const router = useRouter();
  const [companies, setCompanies] = useState<CompanyMeta[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [directory, setDirectory] = useState<DirectoryItem[]>([]);
  const [customName, setCustomName] = useState("");
  const [customTicker, setCustomTicker] = useState("");
  const [sectorFilter, setSectorFilter] = useState<string>("all");
  const directoryAbort = useRef<AbortController | null>(null);

  // F7: list of unique sectors present in the populated companies.
  const sectors = useMemo(() => {
    const set = new Set<string>();
    for (const c of companies) {
      if (c.sector) set.add(c.sector);
    }
    return Array.from(set).sort();
  }, [companies]);

  useEffect(() => {
    let cancelled = false;
    api
      .companies()
      .then((res) => {
        if (cancelled) return;
        setCompanies(res.companies);
      })
      .catch((e) => !cancelled && setError(String(e)))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, []);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    let out = companies;
    if (sectorFilter !== "all") {
      out = out.filter((c) => (c.sector || "").toLowerCase() === sectorFilter.toLowerCase());
    }
    if (q) {
      out = out.filter((c) => {
        const hay = [c.name, c.ticker || "", c.sector || ""].join(" ").toLowerCase();
        return hay.includes(q);
      });
    }
    return out;
  }, [companies, query, sectorFilter]);

  // Debounced /api/directory search for any US ticker.
  useEffect(() => {
    const q = query.trim();
    if (q.length < 2) {
      setDirectory([]);
      return;
    }
    const t = setTimeout(async () => {
      directoryAbort.current?.abort();
      directoryAbort.current = new AbortController();
      try {
        const r = await api.directory(q, { limit: 8 });
        const knownTickers = new Set(
          companies.map((c) => (c.ticker || "").toUpperCase())
        );
        // Only show suggestions we don't already render as known cards.
        setDirectory(
          r.items.filter((it) => !knownTickers.has(it.ticker))
        );
      } catch {
        setDirectory([]);
      }
    }, 220);
    return () => clearTimeout(t);
  }, [query, companies]);

  function pick(name: string) {
    setLastActiveCompany(name);
    router.push(`/ecosystem?company=${encodeURIComponent(name)}`);
  }

  function pickCustom() {
    const name = customName.trim();
    if (!name) return;
    setLastActiveCompany(name);
    const q = new URLSearchParams({ company: name });
    if (customTicker.trim()) q.set("ticker", customTicker.trim());
    router.push(`/ecosystem?${q.toString()}`);
  }

  return (
    <main className="max-w-6xl mx-auto px-8 py-10">
      <header className="flex items-center justify-between mb-10">
        <Brand />
        <div className="flex items-center gap-3">
          <button
            onClick={() => router.push("/watchlist")}
            className="btn-ghost flex items-center gap-2 text-xs"
          >
            <BookmarkCheck size={12} /> Watchlist
          </button>
          <button
            onClick={() => router.push("/scans")}
            className="btn-ghost flex items-center gap-2 text-xs"
          >
            <History size={12} /> Scan history
          </button>
          <div className="text-xs uppercase tracking-wider" style={{ color: "var(--color-ink-muted)" }}>
            v0.3.0
          </div>
        </div>
      </header>

      <section className="mb-10">
        <h1 className="text-3xl font-semibold mb-2" style={{ color: "var(--color-ink)" }}>
          Pick a company to investigate
        </h1>
        <p className="text-sm max-w-2xl" style={{ color: "var(--color-ink-muted)" }}>
          ConstraintAlpha runs an adaptive supply-chain scan and surfaces ranked
          news, opportunities, and risks for the company and its ecosystem.
        </p>
      </section>

      {sectors.length > 0 && (
        <section className="mb-4 flex flex-wrap gap-2">
          <SectorPill
            label="All sectors"
            active={sectorFilter === "all"}
            onClick={() => setSectorFilter("all")}
          />
          {sectors.map((s) => (
            <SectorPill
              key={s}
              label={s.charAt(0).toUpperCase() + s.slice(1)}
              active={sectorFilter.toLowerCase() === s.toLowerCase()}
              onClick={() => setSectorFilter(s)}
            />
          ))}
        </section>
      )}

      <section className="card mb-8" style={{ background: "white" }}>
        <div className="flex items-center gap-3 p-6">
          <Search size={18} color="var(--color-ink-muted)" />
          <input
            autoFocus
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search known companies, or any US ticker / name"
            className="flex-1 outline-none bg-transparent text-base"
            style={{ color: "var(--color-ink)" }}
          />
          <span className="text-xs" style={{ color: "var(--color-ink-muted)" }}>
            {filtered.length} known
          </span>
        </div>
        {directory.length > 0 ? (
          <div
            className="px-6 py-4 border-t flex flex-col gap-1"
            style={{ borderColor: "var(--color-border-soft)" }}
          >
            <div
              className="text-[10px] uppercase tracking-widest font-semibold mb-1"
              style={{ color: "var(--color-ink-muted)" }}
            >
              Any US-listed company
            </div>
            {directory.map((it) => (
              <button
                key={it.ticker}
                onClick={() => {
                  setLastActiveCompany(it.name);
                  const q = new URLSearchParams({ company: it.name, ticker: it.ticker });
                  router.push(`/ecosystem?${q.toString()}`);
                }}
                className="flex items-center justify-between gap-3 px-3 py-2 rounded-lg text-left transition"
                style={{ background: "transparent" }}
              >
                <span className="flex items-center gap-3 min-w-0">
                  <span
                    className="text-xs font-semibold tabular-nums w-16 shrink-0"
                    style={{ color: "var(--color-primary)" }}
                  >
                    {it.ticker}
                  </span>
                  <span className="text-sm truncate" style={{ color: "var(--color-ink)" }}>
                    {it.name}
                  </span>
                </span>
                {it.is_curated ? (
                  <span
                    className="text-[10px] uppercase tracking-wider px-2 py-0.5 rounded-full"
                    style={{
                      background: "var(--color-primary-soft)",
                      color: "var(--color-primary)",
                    }}
                  >
                    Curated
                  </span>
                ) : (
                  <span
                    className="text-[10px] uppercase tracking-wider"
                    style={{ color: "var(--color-ink-muted)" }}
                  >
                    No scan yet
                  </span>
                )}
              </button>
            ))}
          </div>
        ) : null}
      </section>

      {loading ? (
        <div className="grid grid-cols-3 gap-5">
          {Array.from({ length: 6 }).map((_, i) => (
            <div
              key={i}
              className="card p-5 animate-pulse"
              style={{ minHeight: "120px", background: "#fff" }}
            />
          ))}
        </div>
      ) : error ? (
        <EmptyState
          title="Could not reach the API"
          detail={error}
        />
      ) : filtered.length === 0 ? (
        <EmptyState
          title="No companies found"
          detail="Try a different search or add a custom company below."
        />
      ) : (
        <div className="grid grid-cols-3 gap-5">
          {filtered.map((c) => (
            <CompanyCard key={c.name} company={c} onSelect={pick} />
          ))}
        </div>
      )}

      <section className="card p-6 mt-10">
        <div className="mb-4">
          <h2 className="text-base font-semibold" style={{ color: "var(--color-ink)" }}>
            Or add a custom company
          </h2>
          <p className="text-xs mt-1" style={{ color: "var(--color-ink-muted)" }}>
            You can investigate any company. If it has no scan data yet, the
            dashboard will guide you to run a scan.
          </p>
        </div>
        <div className="flex gap-3 items-center">
          <input
            value={customName}
            onChange={(e) => setCustomName(e.target.value)}
            placeholder="Company name (e.g. Apple)"
            className="flex-1 px-3 py-2 rounded-lg outline-none"
            style={{ border: "1px solid var(--color-border-soft)", color: "var(--color-ink)" }}
          />
          <input
            value={customTicker}
            onChange={(e) => setCustomTicker(e.target.value)}
            placeholder="Ticker (optional)"
            className="w-40 px-3 py-2 rounded-lg outline-none"
            style={{ border: "1px solid var(--color-border-soft)", color: "var(--color-ink)" }}
          />
          <button
            onClick={pickCustom}
            disabled={!customName.trim()}
            className="btn-primary flex items-center gap-2"
          >
            Continue <ArrowRight size={14} />
          </button>
        </div>
      </section>
    </main>
  );
}

interface SectorPillProps {
  label: string;
  active: boolean;
  onClick: () => void;
}

function SectorPill({ label, active, onClick }: SectorPillProps) {
  return (
    <button
      onClick={onClick}
      className="px-3 py-1.5 rounded-full text-xs font-medium transition"
      style={{
        background: active ? "var(--color-primary)" : "var(--color-bg-card)",
        color: active ? "#fff" : "var(--color-ink-muted)",
        border: active
          ? "1px solid var(--color-primary)"
          : "1px solid var(--color-border-soft)",
      }}
    >
      {label}
    </button>
  );
}
