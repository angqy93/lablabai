"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Bell, Settings, ChevronDown, BookmarkCheck } from "lucide-react";

import { api } from "@/lib/api";
import {
  getEcosystemSelection,
  setEcosystemSelection,
  setLastActiveCompany,
} from "@/lib/storage";
import type {
  BriefResponse,
  CatalystsResponse,
  CompanyMeta,
  CustomCompany,
  DiffResponse,
  EcosystemResponse,
  NewsResponse,
  Quote,
  ReadacrossResponse,
  RelationType,
  SignalFirstSeenItem,
  SummaryResponse,
} from "@/lib/types";
import { Sidebar, SIDEBAR_ICONS } from "@/components/Sidebar";
import { SummaryCards } from "@/components/SummaryCards";
import { NewsTable } from "@/components/NewsTable";
import { ReadacrossPanel } from "@/components/ReadacrossPanel";
import { MasterBrief } from "@/components/MasterBrief";
import { PriceChip } from "@/components/PriceChip";
import { DiffBanner } from "@/components/DiffBanner";
import { CatalystStrip } from "@/components/CatalystStrip";
import { PeerImpactMap } from "@/components/PeerImpactMap";
import { StockChart } from "@/components/StockChart";
import { EmptyState } from "@/components/EmptyState";
import { DatePicker } from "@/components/DatePicker";

function DashboardContent() {
  const router = useRouter();
  const sp = useSearchParams();
  const primaryName = sp.get("company") || "";
  const activeName = sp.get("active") || primaryName;
  const dateParam = sp.get("date");

  const [ecosystem, setEcosystem] = useState<EcosystemResponse | null>(null);
  const [summary, setSummary] = useState<SummaryResponse | null>(null);
  const [news, setNews] = useState<NewsResponse | null>(null);
  const [readacross, setReadacross] = useState<ReadacrossResponse | null>(null);
  const [brief, setBrief] = useState<BriefResponse | null>(null);
  const [quotes, setQuotes] = useState<Record<string, Quote>>({});
  const [diff, setDiff] = useState<DiffResponse | null>(null);
  const [showDiff, setShowDiff] = useState(false);
  const [catalysts, setCatalysts] = useState<CatalystsResponse | null>(null);
  const [signalMarkers, setSignalMarkers] = useState<SignalFirstSeenItem[]>([]);
  const [loadingActive, setLoadingActive] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // J5: when set, all child data comes from this snapshot and the legacy
  // lazy effects below SKIP (snapshotLoaded gates them).
  const [snapshotLoaded, setSnapshotLoaded] = useState(false);
  const [snapshotDate, setSnapshotDate] = useState<string | null>(null);
  // True once the snapshot fetch has settled (either loaded or fell back).
  // Legacy lazy effects only fire after this so we don't double-load the
  // dashboard on every navigation.
  const [snapshotResolved, setSnapshotResolved] = useState(false);

  const isPeerView = !!primaryName && activeName !== primaryName;

  // J5: single fast read — try the pre-materialised dashboard snapshot first.
  // Hydrates ecosystem / brief / summary / news / catalysts / quotes from one
  // round-trip. Falls back to the existing per-endpoint lazy load if missing.
  useEffect(() => {
    if (!primaryName) return;
    let cancelled = false;
    setSnapshotLoaded(false);
    setSnapshotResolved(false);
    setSnapshotDate(null);
    api
      .dashboard(primaryName, dateParam ? { date: dateParam } : {})
      .then((res) => {
        if (cancelled) return;
        if (!res.snapshot || res.fallback) {
          // Legacy path will load below.
          setSnapshotResolved(true);
          return;
        }
        // Hydrate every dashboard piece from the snapshot envelope.
        setSnapshotDate(res.snapshot.scan_date);
        if (res.ecosystem) {
          setEcosystem({
            primary: { ...res.ecosystem.primary, has_data: true },
            competitors: res.ecosystem.competitors,
            customers: res.ecosystem.customers,
            suppliers: res.ecosystem.suppliers,
            adjacent: res.ecosystem.adjacent,
          } as EcosystemResponse);
        }
        if (res.brief) {
          setBrief({
            scan_id: res.scan?.id ?? null,
            primary: res.primary as BriefResponse["primary"],
            headline: res.brief.headline ?? "",
            overall_direction: res.brief.overall_direction ?? "neutral",
            key_risks: res.brief.key_risks ?? [],
            key_opportunities: res.brief.key_opportunities ?? [],
            bottlenecks: res.brief.bottlenecks ?? [],
            beneficiaries: res.brief.beneficiaries ?? [],
            at_risk: res.brief.at_risk ?? [],
            neutral_exposures: res.brief.neutral_exposures ?? [],
            contradictions: res.brief.contradictions ?? [],
            corroborations: res.brief.corroborations ?? [],
            scan_completed_at: res.scan?.completed_at ?? null,
            has_brief: (res.brief.bottlenecks?.length ?? 0) > 0,
          });
        }
        if (res.summary_cards) {
          setSummary({ ...res.summary_cards, has_data: true } as SummaryResponse);
        }
        if (res.news_top_50) {
          setNews({
            company_name: primaryName,
            ticker: res.primary?.ticker ?? null,
            items: res.news_top_50 ?? [],
            has_data: (res.news_top_50?.length ?? 0) > 0,
          } as NewsResponse);
        }
        if (res.stock_chart) {
          setQuotes(res.stock_chart.quotes ?? {});
          setSignalMarkers(res.stock_chart.signal_markers ?? []);
        }
        if (res.catalysts) {
          setCatalysts({
            company_name: primaryName,
            ticker: res.primary?.ticker ?? null,
            window_days: 120,
            catalysts: res.catalysts,
            count: res.catalysts.length,
          } as CatalystsResponse);
        }
        // Snapshot owns the primary view's data — make sure the legacy
        // skeleton gate releases too.
        setLoadingActive(false);
        setSnapshotLoaded(true);
        setSnapshotResolved(true);
      })
      .catch(() => {
        // Snapshot endpoint not available — legacy path runs.
        setSnapshotResolved(true);
      });
    return () => {
      cancelled = true;
    };
  }, [primaryName, dateParam]);

  // Load ecosystem once per primary.
  useEffect(() => {
    if (!primaryName) {
      router.replace("/");
      return;
    }
    setLastActiveCompany(primaryName);
    if (!snapshotResolved) return;
    if (snapshotLoaded) return;
    let cancelled = false;
    api
      .ecosystem(primaryName)
      .then((res) => !cancelled && setEcosystem(res))
      .catch((e) => {
        if (cancelled) return;
        if (String(e).includes("404")) {
          setEcosystem({
            primary: { name: primaryName, ticker: null, sector: null, has_data: false },
            competitors: [],
            customers: [],
            suppliers: [],
            adjacent: [],
          });
        } else {
          setError(String(e));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [primaryName, router, snapshotLoaded, snapshotResolved]);

  // Load batched quotes for every sidebar ticker once the ecosystem lands.
  useEffect(() => {
    if (!ecosystem) return;
    if (!snapshotResolved) return;
    if (snapshotLoaded) return;
    const tickers = [
      ecosystem.primary.ticker,
      ...ecosystem.competitors.map((c) => c.ticker),
      ...ecosystem.customers.map((c) => c.ticker),
      ...ecosystem.suppliers.map((c) => c.ticker),
      ...ecosystem.adjacent.map((c) => c.ticker),
    ].filter((t): t is string => !!t);
    if (tickers.length === 0) return;
    let cancelled = false;
    api
      .quotes(tickers)
      .then((r) => !cancelled && setQuotes(r.quotes))
      .catch(() => !cancelled && setQuotes({}));
    return () => {
      cancelled = true;
    };
  }, [ecosystem, snapshotLoaded, snapshotResolved]);

  // Load the ecosystem-wide Master Brief once per primary.
  useEffect(() => {
    if (!primaryName) return;
    if (!snapshotResolved) return;
    if (snapshotLoaded) return;
    let cancelled = false;
    api
      .brief(primaryName)
      .then((b) => !cancelled && setBrief(b))
      .catch(() => !cancelled && setBrief(null));
    return () => {
      cancelled = true;
    };
  }, [primaryName, snapshotLoaded, snapshotResolved]);

  // Load the diff (latest vs penultimate scan) for the primary.
  useEffect(() => {
    if (!primaryName) return;
    let cancelled = false;
    api
      .diff(primaryName)
      .then((d) => !cancelled && setDiff(d))
      .catch(() => !cancelled && setDiff(null));
    return () => {
      cancelled = true;
    };
  }, [primaryName]);

  // F12: load signal first-seen markers for the active company's stock chart.
  useEffect(() => {
    if (!activeName) {
      setSignalMarkers([]);
      return;
    }
    if (!snapshotResolved && activeName === primaryName) return;
    // Skip when snapshot already populated markers for the primary view.
    if (snapshotLoaded && activeName === primaryName) return;
    let cancelled = false;
    api
      .signalFirstSeen(activeName)
      .then((items) => !cancelled && setSignalMarkers(items))
      .catch(() => !cancelled && setSignalMarkers([]));
    return () => {
      cancelled = true;
    };
  }, [activeName, primaryName, snapshotLoaded, snapshotResolved]);

  // Load the catalyst calendar for whichever company is in focus.
  useEffect(() => {
    if (!activeName) return;
    if (!snapshotResolved && activeName === primaryName) return;
    if (snapshotLoaded && activeName === primaryName) return;
    let cancelled = false;
    api
      .catalysts(activeName, 120)
      .then((c) => !cancelled && setCatalysts(c))
      .catch(() => !cancelled && setCatalysts(null));
    return () => {
      cancelled = true;
    };
  }, [activeName, primaryName, snapshotLoaded, snapshotResolved]);

  // Load read-across whenever the user pivots to a peer.
  useEffect(() => {
    if (!isPeerView) {
      setReadacross(null);
      return;
    }
    let cancelled = false;
    api
      .readacross(primaryName, activeName)
      .then((r) => !cancelled && setReadacross(r))
      .catch(() => !cancelled && setReadacross(null));
    return () => {
      cancelled = true;
    };
  }, [primaryName, activeName, isPeerView]);

  // Reload summary + news whenever active company changes.
  useEffect(() => {
    if (!activeName) return;
    if (!snapshotResolved && activeName === primaryName) return;
    // Snapshot populated summary/news for the primary view — skip refetch.
    if (snapshotLoaded && activeName === primaryName) return;
    let cancelled = false;
    setLoadingActive(true);
    setSummary(null);
    setNews(null);
    Promise.all([
      api.summary(activeName).catch((e) => {
        if (String(e).includes("404")) {
          return {
            company_name: activeName,
            ticker: null,
            news_summary: ["", "", ""],
            opportunity: null,
            risk: null,
            has_data: false,
          };
        }
        throw e;
      }),
      api.news(activeName).catch((e) => {
        if (String(e).includes("404")) {
          return {
            company_name: activeName,
            ticker: null,
            items: [],
            has_data: false,
          };
        }
        throw e;
      }),
    ])
      .then(([s, n]) => {
        if (cancelled) return;
        setSummary(s);
        setNews(n);
      })
      .catch((e) => !cancelled && setError(String(e)))
      .finally(() => !cancelled && setLoadingActive(false));
    return () => {
      cancelled = true;
    };
  }, [activeName, primaryName, snapshotLoaded, snapshotResolved]);

  // J7: filtered peer set used by BOTH the Sidebar and the EcosystemMap.
  // Source of truth:
  //   1. Server-persisted ecosystem.picker_selection (from latest scan)
  //   2. Fall back to localStorage (legacy / pre-scan tabs)
  //   3. Show everything if neither is present (custom company, no scan yet)
  // Custom-added peers from localStorage still get appended so user-typed
  // names continue to surface even after a server-side scan.
  const filteredEcosystem = useMemo(() => {
    if (!ecosystem) return null;
    const dbSel = ecosystem.picker_selection;
    const localSel = getEcosystemSelection(primaryName);
    const localTotal =
      localSel.competitors.length +
      localSel.customers.length +
      localSel.suppliers.length +
      localSel.adjacent.length;
    const useDb = dbSel != null;
    const allowed: Record<RelationType, Set<string>> = {
      competitor: new Set(useDb ? dbSel!.competitors : localSel.competitors),
      customer: new Set(useDb ? dbSel!.customers : localSel.customers),
      supplier: new Set(useDb ? dbSel!.suppliers : localSel.suppliers),
      adjacent: new Set(useDb ? dbSel!.adjacent : localSel.adjacent),
    };
    const applyFilter = useDb || localTotal > 0;
    const customs: Record<RelationType, CompanyMeta[]> = {
      competitor: [],
      customer: [],
      supplier: [],
      adjacent: [],
    };
    for (const c of localSel.custom) {
      customs[c.relation_type].push({
        name: c.name,
        ticker: c.ticker,
        sector: null,
        has_data: false,
      });
    }
    const pick = (arr: CompanyMeta[], type: RelationType): CompanyMeta[] => {
      const base = applyFilter ? arr.filter((c) => allowed[type].has(c.name)) : arr;
      return [...base, ...customs[type]];
    };
    return {
      ...ecosystem,
      competitors: pick(ecosystem.competitors, "competitor"),
      customers: pick(ecosystem.customers, "customer"),
      suppliers: pick(ecosystem.suppliers, "supplier"),
      adjacent: pick(ecosystem.adjacent, "adjacent"),
    };
  }, [ecosystem, primaryName]);

  const filteredGroups = useMemo(() => {
    if (!filteredEcosystem) return [];
    return [
      {
        type: "competitor" as RelationType,
        label: "Competitors",
        icon: SIDEBAR_ICONS.competitor,
        companies: filteredEcosystem.competitors,
      },
      {
        type: "customer" as RelationType,
        label: "Customers",
        icon: SIDEBAR_ICONS.customer,
        companies: filteredEcosystem.customers,
      },
      {
        type: "supplier" as RelationType,
        label: "Suppliers",
        icon: SIDEBAR_ICONS.supplier,
        companies: filteredEcosystem.suppliers,
      },
      {
        type: "adjacent" as RelationType,
        label: "Adjacent",
        icon: SIDEBAR_ICONS.adjacent,
        companies: filteredEcosystem.adjacent,
      },
    ];
  }, [filteredEcosystem]);

  function switchTo(name: string) {
    const q = new URLSearchParams({ company: primaryName });
    if (name !== primaryName) q.set("active", name);
    if (dateParam) q.set("date", dateParam);
    router.replace(`/dashboard?${q.toString()}`);
  }

  // J5: DatePicker callback — updates ?date= in the URL so a fresh snapshot
  // load fires via the useEffect on dateParam.
  function changeDate(date: string | null, _scanId: number | null) {
    const q = new URLSearchParams({ company: primaryName });
    if (activeName !== primaryName) q.set("active", activeName);
    if (date) q.set("date", date);
    router.replace(`/dashboard?${q.toString()}`);
  }

  if (error) {
    return (
      <main className="max-w-5xl mx-auto py-20 px-8">
        <EmptyState title="Could not load dashboard" detail={error} />
      </main>
    );
  }
  if (!ecosystem) {
    return <CenteredMessage text="Loading dashboard…" />;
  }

  return (
    <div className="flex min-h-screen">
      <Sidebar
        primary={ecosystem.primary}
        groups={filteredGroups}
        activeCompany={activeName}
        onSelect={switchTo}
        quotes={quotes}
      />

      <main className="flex-1 px-10 py-8">
        <header className="flex items-center justify-between mb-8">
          <div>
            <h1 className="text-3xl font-semibold flex items-baseline gap-3" style={{ color: "var(--color-ink)" }}>
              {activeName} Intelligence Hub
              {(() => {
                const peer =
                  activeName === ecosystem.primary.name
                    ? ecosystem.primary
                    : [
                        ...ecosystem.competitors,
                        ...ecosystem.customers,
                        ...ecosystem.suppliers,
                        ...ecosystem.adjacent,
                      ].find((c) => c.name === activeName);
                const ticker = peer?.ticker;
                if (!ticker) return null;
                const q = quotes[ticker];
                return q ? <PriceChip quote={q} size="md" /> : null;
              })()}
            </h1>
            <p className="text-sm mt-1" style={{ color: "var(--color-ink-muted)" }}>
              Real-time news processing &amp; portfolio risk assessment.
              {snapshotDate ? (
                <span className="ml-2" style={{ color: "var(--color-ink-muted)" }}>
                  · as of {snapshotDate}
                </span>
              ) : null}
            </p>
          </div>
          <div className="flex items-center gap-3">
            <DatePicker
              company={primaryName}
              selectedDate={dateParam}
              onChange={changeDate}
            />
            <div
              className="flex items-center gap-2 px-3 py-2 rounded-full text-xs"
              style={{ background: "var(--color-bg-card)", border: "1px solid var(--color-border-soft)" }}
              title="Daily AI Scrape is decorative in v0"
            >
              Daily AI Scrape
              <span className="inline-block w-7 h-4 rounded-full relative" style={{ background: "var(--color-primary)" }}>
                <span className="absolute top-0.5 right-0.5 w-3 h-3 rounded-full bg-white" />
              </span>
            </div>
            <button
              onClick={() => router.push("/watchlist")}
              className="btn-ghost flex items-center gap-2 text-xs"
            >
              <BookmarkCheck size={12} /> Watchlist
            </button>
            <IconButton><Bell size={16} /></IconButton>
            <IconButton><Settings size={16} /></IconButton>
            <div
              className="w-9 h-9 rounded-full flex items-center justify-center text-xs font-semibold"
              style={{ background: "var(--color-primary)", color: "#fff" }}
            >
              CA
            </div>
          </div>
        </header>

        {loadingActive || !summary || !news ? (
          <div className="grid grid-cols-12 gap-5">
            <div className="card p-6 col-span-6 animate-pulse" style={{ minHeight: "220px" }} />
            <div className="card-alt p-6 col-span-3 animate-pulse" style={{ minHeight: "220px" }} />
            <div className="card-risk p-6 col-span-3 animate-pulse" style={{ minHeight: "220px" }} />
            <div className="card p-6 col-span-12 animate-pulse mt-3" style={{ minHeight: "360px" }} />
          </div>
        ) : !summary.has_data && !news.has_data ? (
          <EmptyState
            title={`No scan data for ${activeName} yet`}
            detail="Run a scan via POST /api/scan or pick another company in the sidebar."
          />
        ) : (
          <>
            {brief?.has_brief ? (
              <MasterBrief
                data={brief}
                onSelectCompany={switchTo}
                initiallyExpanded={!isPeerView}
              />
            ) : null}
            {(() => {
              const peer =
                activeName === ecosystem.primary.name
                  ? ecosystem.primary
                  : [
                      ...ecosystem.competitors,
                      ...ecosystem.customers,
                      ...ecosystem.suppliers,
                      ...ecosystem.adjacent,
                    ].find((c) => c.name === activeName);
              const tk = peer?.ticker;
              if (!tk) return null;
              return (
                <StockChart
                  ticker={tk}
                  quote={quotes[tk]}
                  markers={signalMarkers}
                />
              );
            })()}
            {catalysts && catalysts.count > 0 ? (
              <CatalystStrip data={catalysts} />
            ) : null}
            {!isPeerView && filteredEcosystem ? (
              <PeerImpactMap
                ecosystem={filteredEcosystem}
                quotes={quotes}
                activeCompany={activeName}
                onSelect={switchTo}
              />
            ) : null}
            {!isPeerView && diff && (showDiff || !!diff.verdict_change) ? (
              <DiffBanner data={diff} />
            ) : !isPeerView && diff ? (
              <button
                onClick={() => setShowDiff(true)}
                className="text-xs mb-4 px-3 py-1.5 rounded-lg"
                style={{
                  background: "var(--color-bg-card)",
                  border: "1px solid var(--color-border-soft)",
                  color: "var(--color-primary)",
                }}
              >
                Show what changed since the previous scan
              </button>
            ) : null}
            {isPeerView && readacross ? (
              <div className="mb-6">
                <ReadacrossPanel data={readacross} />
              </div>
            ) : null}
            <SummaryCards data={summary} />
            <div className="mt-6">
              <NewsTable
                companyName={activeName}
                ticker={news.ticker}
              />
            </div>
          </>
        )}
      </main>
    </div>
  );
}

function IconButton({ children }: { children: React.ReactNode }) {
  return (
    <button
      className="w-9 h-9 rounded-full flex items-center justify-center"
      style={{ background: "var(--color-bg-card)", border: "1px solid var(--color-border-soft)", color: "var(--color-ink-muted)" }}
    >
      {children}
    </button>
  );
}

function CenteredMessage({ text }: { text: string }) {
  return (
    <main className="min-h-screen flex items-center justify-center">
      <div className="text-sm" style={{ color: "var(--color-ink-muted)" }}>{text}</div>
    </main>
  );
}

export default function DashboardPage() {
  return (
    <Suspense fallback={<CenteredMessage text="Loading dashboard…" />}>
      <DashboardContent />
    </Suspense>
  );
}
