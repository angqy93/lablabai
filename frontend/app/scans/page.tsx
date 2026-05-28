"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowRight, Clock, Layers, History, BookmarkCheck } from "lucide-react";

import { api } from "@/lib/api";
import type { CompanyMeta, ScanListResponse } from "@/lib/types";
import { Brand } from "@/components/Brand";
import { EmptyState } from "@/components/EmptyState";
import { VerdictBadge } from "@/components/VerdictBadge";

function fmt(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString();
}

function ScansContent() {
  const router = useRouter();
  const sp = useSearchParams();
  const initialCompany = sp.get("company") || "";

  const [companies, setCompanies] = useState<CompanyMeta[]>([]);
  const [selected, setSelected] = useState<string>(initialCompany);
  const [scans, setScans] = useState<ScanListResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.companies().then((r) => {
      const havingData = r.companies.filter((c) => c.has_data);
      setCompanies(havingData);
      if (!selected && havingData.length > 0) {
        setSelected(havingData[0].name);
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!selected) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    api
      .scans(selected)
      .then((r) => !cancelled && setScans(r))
      .catch((e) => !cancelled && setError(String(e)))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [selected]);

  return (
    <main className="max-w-6xl mx-auto px-8 py-10">
      <header className="flex items-center justify-between mb-8">
        <Brand />
        <div className="flex items-center gap-3">
          <button
            onClick={() => router.push("/watchlist")}
            className="btn-ghost flex items-center gap-2 text-xs"
          >
            <BookmarkCheck size={12} /> Watchlist
          </button>
          <button
            onClick={() => router.push("/")}
            className="btn-ghost flex items-center gap-2"
          >
            <ArrowRight size={14} /> Back to picker
          </button>
        </div>
      </header>

      <section className="mb-6">
        <div
          className="text-xs uppercase tracking-wider mb-1"
          style={{ color: "var(--color-ink-muted)" }}
        >
          Scan history
        </div>
        <h1
          className="text-3xl font-semibold mb-2"
          style={{ color: "var(--color-ink)" }}
        >
          Every scan, every change
        </h1>
        <p
          className="text-sm max-w-2xl"
          style={{ color: "var(--color-ink-muted)" }}
        >
          Each scan is preserved. Click a scan to load that historical snapshot
          on the dashboard. Compare to the latest to see what shifted.
        </p>
      </section>

      <section
        className="card p-4 mb-6 flex items-center gap-3 overflow-x-auto"
        style={{ background: "var(--color-bg-card)" }}
      >
        <Layers size={16} color="var(--color-ink-muted)" />
        <span
          className="text-xs uppercase tracking-wider font-semibold mr-1"
          style={{ color: "var(--color-ink-muted)" }}
        >
          Primary
        </span>
        {companies.length === 0 ? (
          <span className="text-sm" style={{ color: "var(--color-ink-muted)" }}>
            No companies with scans yet.
          </span>
        ) : (
          companies.map((c) => (
            <button
              key={c.name}
              onClick={() => setSelected(c.name)}
              className={`px-3 py-1.5 rounded-lg text-sm whitespace-nowrap ${
                c.name === selected ? "nav-item-active" : ""
              }`}
              style={{
                background:
                  c.name === selected ? "var(--color-primary-soft)" : "transparent",
                color:
                  c.name === selected
                    ? "var(--color-primary)"
                    : "var(--color-ink-muted)",
              }}
            >
              {c.name}
            </button>
          ))
        )}
      </section>

      {error ? (
        <EmptyState title="Could not load scans" detail={error} />
      ) : loading || !scans ? (
        <div className="card p-6 text-sm" style={{ color: "var(--color-ink-muted)" }}>
          Loading scan history…
        </div>
      ) : scans.scans.length === 0 ? (
        <EmptyState
          title={`No scans recorded yet for ${scans.company_name}`}
          detail="Run a scan to start building a history. The dashboard's diff view becomes available once two scans exist."
        />
      ) : (
        <ScanList scans={scans} />
      )}
    </main>
  );
}

function ScanList({ scans }: { scans: ScanListResponse }) {
  const router = useRouter();
  return (
    <div className="flex flex-col gap-3">
      {scans.scans.map((s, i) => {
        const verdictParts = Object.entries(s.verdict_counts || {}).sort(
          (a, b) => b[1] - a[1]
        );
        const expBeneficiaries = s.exposure_counts?.beneficiary ?? 0;
        const expAtRisk = s.exposure_counts?.at_risk ?? 0;
        return (
          <button
            key={s.scan_id}
            onClick={() =>
              router.push(
                `/dashboard?company=${encodeURIComponent(scans.company_name)}&scan_id=${s.scan_id}`
              )
            }
            className="card p-5 text-left hover:-translate-y-0.5 transition-transform flex flex-col gap-2"
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-3">
                <span
                  className="text-[10px] uppercase tracking-widest font-semibold"
                  style={{ color: "var(--color-primary)" }}
                >
                  Scan #{s.scan_id}
                </span>
                {i === 0 && (
                  <span
                    className="text-[10px] uppercase tracking-widest font-semibold px-2 py-0.5 rounded-full"
                    style={{
                      background: "var(--color-primary-soft)",
                      color: "var(--color-primary)",
                    }}
                  >
                    Latest
                  </span>
                )}
                <span
                  className="text-xs flex items-center gap-1"
                  style={{ color: "var(--color-ink-muted)" }}
                >
                  <Clock size={12} /> {fmt(s.completed_at || s.started_at)}
                </span>
              </div>
              <span
                className="text-[10px] uppercase tracking-widest font-semibold px-2 py-0.5 rounded-full"
                style={{
                  background:
                    s.overall_direction === "positive"
                      ? "var(--color-bullish-bg)"
                      : s.overall_direction === "negative"
                      ? "var(--color-bearish-bg)"
                      : "rgba(15, 31, 28, 0.05)",
                  color:
                    s.overall_direction === "positive"
                      ? "var(--color-bullish)"
                      : s.overall_direction === "negative"
                      ? "var(--color-bearish)"
                      : "var(--color-ink-muted)",
                }}
              >
                {s.overall_direction ?? "—"}
              </span>
            </div>
            <div className="text-sm leading-snug" style={{ color: "var(--color-ink)" }}>
              {s.headline || "(no synthesis headline)"}
            </div>
            <div className="flex items-center gap-3 mt-1 text-xs" style={{ color: "var(--color-ink-muted)" }}>
              <span>{s.bottleneck_count} bottlenecks</span>
              <span>·</span>
              <span>{expBeneficiaries} beneficiaries</span>
              <span>·</span>
              <span>{expAtRisk} at-risk</span>
              {verdictParts.length > 0 && (
                <>
                  <span>·</span>
                  <span className="flex items-center gap-1">
                    {verdictParts.slice(0, 3).map(([v, n]) => (
                      <VerdictBadge key={v} verdict={v as never} conviction={0.5} size="sm" />
                    ))}
                  </span>
                </>
              )}
            </div>
          </button>
        );
      })}
    </div>
  );
}

function CenteredMessage({ text }: { text: string }) {
  return (
    <main className="min-h-screen flex items-center justify-center">
      <div className="text-sm" style={{ color: "var(--color-ink-muted)" }}>{text}</div>
    </main>
  );
}

export default function ScansPage() {
  return (
    <Suspense fallback={<CenteredMessage text="Loading scan history…" />}>
      <ScansContent />
    </Suspense>
  );
}
