"use client";

import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ChevronDown, BookmarkCheck } from "lucide-react";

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
  NewsItem,
  NewsResponse,
  Quote,
  ReadacrossResponse,
  RelationType,
  SignalFirstSeenItem,
  SummaryResponse,
  WatchlistItem,
} from "@/lib/types";
import { Sidebar, SIDEBAR_ICONS } from "@/components/Sidebar";
import { SummaryCards } from "@/components/SummaryCards";
import { NewsTable } from "@/components/NewsTable";
import { PeerImpactBrief } from "@/components/PeerImpactBrief";
import { ReadacrossPanel } from "@/components/ReadacrossPanel";
import { MasterBrief } from "@/components/MasterBrief";
import { MasterBriefSkeleton } from "@/components/MasterBriefSkeleton";
import { PriceChip } from "@/components/PriceChip";
import { DiffBanner } from "@/components/DiffBanner";
import { CatalystStrip } from "@/components/CatalystStrip";
import { PeerImpactMap } from "@/components/PeerImpactMap";
import { StockChart } from "@/components/StockChart";
import { EmptyState } from "@/components/EmptyState";
import { DatePicker } from "@/components/DatePicker";

// Peer dashboard cache entry. Holds every fetch that the per-activeName
// useEffects would otherwise re-fire when the user clicks a peer in the
// sidebar. readacross is null for the primary itself (no peer pivot).
interface PeerCacheEntry {
  summary: SummaryResponse;
  news: NewsResponse;
  catalysts: CatalystsResponse | null;
  signalMarkers: SignalFirstSeenItem[];
  readacross: ReadacrossResponse | null;
  intelligence: Record<string, NewsItem[]> | null;
  counts: Record<string, number> | null;
  tone: Record<string, { positive: number; negative: number; neutral: number }> | null;
}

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
  // Snapshot-derived lens counts + intelligence items + tone for instant Intelligence tab render
  const [snapshotCounts, setSnapshotCounts] = useState<Record<string, number> | null>(null);
  const [snapshotIntelligence, setSnapshotIntelligence] = useState<Record<string, import("@/lib/types").NewsItem[]> | null>(null);
  const [snapshotTone, setSnapshotTone] = useState<Record<string, { positive: number; negative: number; neutral: number }> | null>(null);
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
  // Watchlist entry for this primary — used to render the "next scan
  // scheduled at HH:MM UTC" hint in the empty state when no snapshot
  // exists yet.
  const [watchlistEntry, setWatchlistEntry] = useState<WatchlistItem | null>(null);
  // Peer dashboard cache. Once the primary snapshot resolves, all peer
  // dashboards are fetched in the background and stashed here. Clicking
  // a peer in the sidebar then renders instantly from cache instead of
  // showing a skeleton + waiting for 4 round-trips.
  //
  // Key = peer name (case-sensitive, matches activeName in the URL).
  // We use useRef so updates don't trigger re-renders — the per-effect
  // cache lookups only run when activeName changes anyway, and the
  // cache version counter (cacheVersion) wakes those effects up when
  // the prefetch fills the cache.
  const peerCacheRef = useRef<Map<string, PeerCacheEntry>>(new Map());
  const [cacheVersion, setCacheVersion] = useState(0);
  // Bumps on every switchTo() so NewsTable's key changes on repeated
  // navigation even when activeName ends up the same string.
  const [navVersion, setNavVersion] = useState(0);
  // True while the background prefetch is in flight. Currently unused
  // for UI but handy if we ever want a "preloading peers…" indicator.
  const prefetchingRef = useRef(false);
  // True only when the snapshot contained non-empty summary cards. When
  // false, the per-activeName effect still fetches /api/summary even if
  // snapshotLoaded is true, so the richer fallback (build_summary +
  // narratives) kicks in for scans whose materializer didn't persist cards.
  const snapshotHasSummaryRef = useRef(false);
  // Refs that cache the primary company's summary and news loaded from the snapshot.
  // Used to restore primary data instantly when the user navigates back from a peer
  // that had no data (which would have overwritten summary/news with empty state).
  const primarySummaryRef = useRef<SummaryResponse | null>(null);
  const primaryNewsRef = useRef<NewsResponse | null>(null);
  // Holds the primary's bundled intelligence so we can restore it when the
  // user navigates back from a peer (peer clicks overwrite the shared state).
  const primaryIntelRef = useRef<{
    intelligence: Record<string, import("@/lib/types").NewsItem[]> | null;
    counts: Record<string, number> | null;
    tone: Record<string, { positive: number; negative: number; neutral: number }> | null;
  }>({ intelligence: null, counts: null, tone: null });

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
    snapshotHasSummaryRef.current = false;
    api
      .dashboard(primaryName, dateParam ? { date: dateParam } : {})
      .then((res) => {
        if (cancelled) return;
        if (!res.snapshot || res.fallback) {
          // NOTE: no auto-poll. Previously a 5s timer reset snapshotResolved/
          // snapshotLoaded to false WITHOUT re-fetching — which cancelled the
          // in-flight api.ecosystem call and permanently wedged the page on
          // "Loading dashboard…". The legacy fallback path below renders fine;
          // a manual refresh picks up the snapshot once the pipeline finishes.
          // Legacy path will load below. Fire quotes for the primary ticker
          // immediately so the chart doesn't wait for the ecosystem load.
          if (res.primary?.ticker) {
            api.quotes([res.primary.ticker])
              .then((q) => { if (!cancelled) setQuotes(q.quotes); })
              .catch(() => {});
          }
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
            // J7: carry the scan's server-side picker selection so the
            // peer map/sidebar filter by what THIS scan picked instead of
            // falling back to stale localStorage.
            picker_selection: res.ecosystem.picker_selection ?? null,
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
            // Show the MasterBrief band whenever a brief object exists in
            // the snapshot, even if its fields are empty. A scan where
            // the coordinator returned no content should still render the
            // band (with empty-state columns inside) so the user sees the
            // scan completed and isn't left wondering whether the page
            // broke. The component handles empty columns gracefully.
            has_brief: true,
          });
        }
        if (res.summary_cards) {
          const sc = res.summary_cards;
          const hasRealCards =
            (sc.news_summary || []).some((s: unknown) =>
              typeof s === "string" ? s : !!(s as { text?: string })?.text
            ) ||
            !!sc.opportunity ||
            !!sc.risk;
          if (hasRealCards) {
            const primarySummary = {
              ...sc,
              has_data: true,
              top_news: res.top_news ?? [],
            } as SummaryResponse;
            setSummary(primarySummary);
            primarySummaryRef.current = primarySummary;
            snapshotHasSummaryRef.current = true;
          }
        }
        if (res.news_top_50) {
          const primaryNews: NewsResponse = {
            company_name: primaryName,
            ticker: res.primary?.ticker ?? null,
            items: res.news_top_50 ?? [],
            has_data: (res.news_top_50?.length ?? 0) > 0,
          };
          setNews(primaryNews);
          primaryNewsRef.current = primaryNews;
          // Intelligence items + counts + tone from snapshot — instant tab display.
          // Also stash in primaryIntelRef so returning from a peer restores them.
          primaryIntelRef.current = {
            intelligence: res.intelligence ?? null,
            counts: res.intelligence_counts ?? null,
            tone: res.intelligence_tone ?? null,
          };
          // Always reset these on primary switch so a peer/primary whose
          // snapshot lacks `intelligence` doesn't inherit the previous
          // company's items. Matches the peer-view branch below.
          setSnapshotIntelligence(res.intelligence ?? null);
          setSnapshotTone(res.intelligence_tone ?? null);
          if (res.intelligence_counts) {
            setSnapshotCounts(res.intelligence_counts);
          } else {
            // Fallback: derive from news_top_50 if intelligence_counts not in snapshot
            const lensMap: Record<string, number> = { social: 0, news: 0, industry: 0, fundamentals: 0, context: 0 };
            for (const item of res.news_top_50 ?? []) {
              const l = (item.lens_id || "").toLowerCase().replace("lensid.", "");
              if (l in lensMap) lensMap[l]++;
            }
            setSnapshotCounts(lensMap);
          }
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

  // Fetch the watchlist entry for this primary so the empty state can
  // tell the user when the next scheduled scan will fire. Runs once
  // per primary regardless of snapshot resolution.
  useEffect(() => {
    if (!primaryName) return;
    let cancelled = false;
    api
      .watchlist()
      .then((items) => {
        if (cancelled) return;
        const match = items.find(
          (i) => i.name.toLowerCase() === primaryName.toLowerCase()
        );
        setWatchlistEntry(match ?? null);
      })
      .catch(() => {
        // Non-fatal — the empty state falls back to a generic message.
      });
    return () => {
      cancelled = true;
    };
  }, [primaryName]);

  // Background prefetch of every peer's dashboard. Fires once the
  // primary snapshot + ecosystem have resolved, in parallel for all
  // peers. Stashes the results in peerCacheRef so switchTo() renders
  // instantly when the user clicks a sidebar entry.
  //
  // Use the /api/peer/{primary}/{peer} bundle endpoint — one call per peer
  // instead of five parallel calls. Cache misses fall through to on-click
  // fetch paths so a slow/failing prefetch doesn't break anything.
  useEffect(() => {
    if (!primaryName) return;
    // Use filteredEcosystem (picker-selected peers) so unchecked companies
    // don't get prefetched and cause unnecessary /api/peer calls.
    if (!filteredEcosystem) return;
    if (prefetchingRef.current) return;
    const peerNames: string[] = [];
    for (const arr of [
      filteredEcosystem.competitors,
      filteredEcosystem.customers,
      filteredEcosystem.suppliers,
      filteredEcosystem.adjacent,
    ]) {
      for (const c of arr) peerNames.push(c.name);
    }
    if (peerNames.length === 0) return;
    prefetchingRef.current = true;
    let cancelled = false;
    (async () => {
      const cache = peerCacheRef.current;
      await Promise.all(
        peerNames.map(async (name) => {
          if (cancelled) return;
          if (cache.has(name)) return;
          try {
            const pv = await api.peer(primaryName, name);
            if (cancelled) return;
            cache.set(name, {
              summary: pv.summary,
              news: {
                company_name: name,
                ticker: pv.summary.ticker ?? null,
                items: pv.news_items,
                has_data: pv.news_items.length > 0,
              },
              catalysts: pv.catalysts.length > 0
                ? {
                    company_name: name,
                    ticker: pv.summary.ticker ?? null,
                    window_days: 120,
                    catalysts: pv.catalysts,
                    count: pv.catalysts.length,
                  }
                : null,
              signalMarkers: pv.signal_markers,
              readacross: pv.readacross,
              intelligence: pv.intelligence ?? null,
              counts: pv.intelligence_counts ?? null,
              tone: pv.intelligence_tone ?? null,
            });
          } catch {
            /* fall back to on-click fetch */
          }
        })
      );
      if (!cancelled) {
        prefetchingRef.current = false;
        // Bump version so any per-activeName effects that are watching
        // for the cache re-evaluate.
        setCacheVersion((v) => v + 1);
      }
    })();
    return () => {
      cancelled = true;
      prefetchingRef.current = false;
    };
  // filteredEcosystem is derived from ecosystem — use ecosystem as the dep trigger.
  // The effect body safely reads filteredEcosystem after all hooks have run.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [primaryName, ecosystem]);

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
    // Peer cache hit — no fetch needed.
    if (activeName !== primaryName) {
      const cached = peerCacheRef.current.get(activeName);
      if (cached) {
        setSignalMarkers(cached.signalMarkers);
        return;
      }
    }
    let cancelled = false;
    api
      .signalFirstSeen(activeName)
      .then((items) => !cancelled && setSignalMarkers(items))
      .catch(() => !cancelled && setSignalMarkers([]));
    return () => {
      cancelled = true;
    };
  }, [activeName, primaryName, snapshotLoaded, snapshotResolved, cacheVersion]);

  // Load the catalyst calendar for whichever company is in focus.
  useEffect(() => {
    if (!activeName) return;
    if (!snapshotResolved && activeName === primaryName) return;
    if (snapshotLoaded && activeName === primaryName) return;
    if (activeName !== primaryName) {
      const cached = peerCacheRef.current.get(activeName);
      if (cached) {
        setCatalysts(cached.catalysts);
        return;
      }
    }
    let cancelled = false;
    api
      .catalysts(activeName, 120)
      .then((c) => !cancelled && setCatalysts(c))
      .catch(() => !cancelled && setCatalysts(null));
    return () => {
      cancelled = true;
    };
  }, [activeName, primaryName, snapshotLoaded, snapshotResolved, cacheVersion]);

  // Read-across: on non-peer clear it; on peer restore from cache if present.
  // The fresh value otherwise arrives bundled in the api.peer() response
  // (set by the summary/news effect) — no separate api.readacross call needed.
  useEffect(() => {
    if (!isPeerView) {
      setReadacross(null);
      return;
    }
    const cached = peerCacheRef.current.get(activeName);
    if (cached) {
      setReadacross(cached.readacross);
    }
  }, [primaryName, activeName, isPeerView, cacheVersion]);

  // Reload summary + news whenever active company changes.
  useEffect(() => {
    if (!activeName) return;
    if (!snapshotResolved && activeName === primaryName) return;
    // Snapshot populated summary/news for the primary view — skip refetch.
    // Only skip if the snapshot actually contained non-empty summary cards;
    // otherwise fall through so /api/summary's richer fallback runs.
    if (snapshotLoaded && activeName === primaryName) {
      if (snapshotHasSummaryRef.current && primarySummaryRef.current) {
        // Full restore — snapshot had summary cards. Prevents inheriting peer's empty state.
        setSummary(primarySummaryRef.current);
        if (primaryNewsRef.current) setNews(primaryNewsRef.current);
        setLoadingActive(false);
        return;
      }
      // Snapshot loaded but no summary cards yet — re-fetch summary from API.
      // Restore news now so we don't inherit the peer's empty news during loading.
      if (primaryNewsRef.current) setNews(primaryNewsRef.current);
    }
    // Peer cache hit — render instantly from background prefetch.
    // The prefetch runs api.peer() fresh, so the cache is current data.
    if (activeName !== primaryName) {
      const cached = peerCacheRef.current.get(activeName);
      if (cached) {
        setSummary(cached.summary);
        setNews(cached.news);
        setLoadingActive(false);
        return;
      }
    }
    let cancelled = false;
    setLoadingActive(true);
    setSummary(null);
    // news is only nulled for peer views (company switch) or when the
    // snapshot never set it (no snapshot loaded). For the primary view
    // with a snapshot, news was already set from news_top_50 and must
    // not be cleared or the render gate (!news) blocks content forever.

    // Peer view: single /api/peer round-trip. Peers never have their own
    // snapshot (only the primary does), so calling api.dashboard(peer) would
    // always return a fallback then need api.peer anyway. Go straight to
    // api.peer. Brief/bottlenecks are never shown in peer view — only
    // PeerImpactBrief (from readacross) + summary + intelligence.
    if (activeName !== primaryName) {
      setNews(null);
      api.peer(primaryName, activeName)
        .then((pv) => {
          if (cancelled) return;
          const pvNews: NewsResponse = {
            company_name: activeName,
            ticker: pv.summary.ticker ?? null,
            items: pv.news_items,
            has_data: pv.news_items.length > 0,
          };
          setSummary(pv.summary);
          setNews(pvNews);
          setReadacross(pv.readacross);
          // Peer intelligence comes bundled in the same /api/peer call — feed it
          // to the shared snapshot* state so the peer's Intelligence tab renders
          // immediately with no separate per-lens fetches.
          setSnapshotIntelligence(pv.intelligence ?? null);
          setSnapshotCounts(pv.intelligence_counts ?? null);
          setSnapshotTone(pv.intelligence_tone ?? null);
          peerCacheRef.current.set(activeName, {
            summary: pv.summary,
            news: pvNews,
            catalysts: pv.catalysts.length > 0
              ? { company_name: activeName, ticker: pv.summary.ticker ?? null,
                  window_days: 120, catalysts: pv.catalysts, count: pv.catalysts.length }
              : null,
            signalMarkers: pv.signal_markers,
            readacross: pv.readacross,
            intelligence: pv.intelligence ?? null,
            counts: pv.intelligence_counts ?? null,
            tone: pv.intelligence_tone ?? null,
          });
        })
        .catch((e) => !cancelled && setError(String(e)))
        .finally(() => !cancelled && setLoadingActive(false));
      return () => {
        cancelled = true;
      };
    }

    // Primary view fallback (snapshot missing or empty summary_cards).
    // When no snapshot loaded, news was never set — null it and re-fetch.
    // When snapshot loaded but summary was empty, news is already set from
    // the snapshot's news_top_50 — leave it and only re-fetch summary.
    const fetchNews = !snapshotLoaded;
    if (fetchNews) setNews(null);

    const tasks: Promise<void>[] = [
      api
        .summary(activeName)
        .then((s) => {
          if (!cancelled) {
            setSummary(s);
            // Mark summary as loaded so cacheVersion bumps (from peer
            // prefetch) don't re-run this effect and fire a duplicate call.
            snapshotHasSummaryRef.current = true;
          }
        })
        .catch((e) => {
          if (!cancelled && !String(e).includes("404")) setError(String(e));
        }),
    ];
    if (fetchNews) {
      tasks.push(
        api
          .news(activeName)
          .then((n) => { if (!cancelled) setNews(n); })
          .catch(() => {})
      );
    }
    Promise.all(tasks).finally(() => { if (!cancelled) setLoadingActive(false); });
    return () => {
      cancelled = true;
    };
  // cacheVersion intentionally excluded: cache refreshes (background prefetch)
  // should not re-trigger summary/news fetches — that causes double API calls,
  // skeleton flicker, and NewsTable remount. Only genuine navigation
  // (activeName/primaryName change) should trigger this effect.
  // eslint-disable-next-line react-hooks/exhaustive-deps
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
      // Server picks are authoritative: when the scan's picker_selection is
      // present, ignore localStorage custom additions so the dashboard shows
      // exactly what THIS scan picked (no stale-picker drift).
      return useDb ? base : [...base, ...customs[type]];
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
    // Force a NewsTable remount even when the same name is selected
    // twice in a row (e.g. peer A -> peer B -> peer A). router.replace
    // to an unchanged URL is a no-op, so we need our own version
    // counter to invalidate the key.
    setNavVersion((v) => v + 1);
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
            {/* L4d: dropped the decorative "Daily AI Scrape" toggle and Bell /
                Settings icon buttons. The real daily-scrape functionality
                lives behind the Watchlist nav (K3 cron worker). */}
            <button
              onClick={() => router.push("/watchlist")}
              className="btn-ghost flex items-center gap-2 text-xs"
            >
              <BookmarkCheck size={12} /> Watchlist
            </button>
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
            title={`No information for ${activeName} right now`}
            detail={emptyStateDetail(activeName, primaryName, watchlistEntry)}
          />
        ) : (
          <>
            {/* Peer view: show PeerImpactBrief (how this peer affects the primary).
                Primary view: show MasterBrief (primary's ecosystem analysis). */}
            {isPeerView ? (
              readacross?.has_exposure ? (
                <PeerImpactBrief
                  data={readacross}
                  relation={readacross.peer.relation_type ?? null}
                />
              ) : null
            ) : brief === null ? (
              <MasterBriefSkeleton />
            ) : brief.has_brief ? (
              <MasterBrief
                data={brief}
                onSelectCompany={switchTo}
                initiallyExpanded={true}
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
            {isPeerView && readacross && (
              <div className="mb-6">
                <ReadacrossPanel data={readacross} />
              </div>
            )}
            <SummaryCards data={summary} />
            <div className="mt-6">
              {/* key combines activeName + navVersion so NewsTable
                  remounts on every navigation event, including A->B->A
                  bounces where the name happens to repeat. Internal
                  prefetchCache, in-flight fetches, and tab state can't
                  leak across companies because React unmounts the
                  previous instance entirely. */}
              <NewsTable
                key={`${activeName}-${navVersion}`}
                companyName={activeName}
                ticker={news.ticker}
                initialCounts={snapshotCounts ?? undefined}
                initialIntelligence={snapshotIntelligence ?? undefined}
                initialTone={snapshotTone ?? undefined}
              />
            </div>
          </>
        )}
      </main>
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

const _KL_TZ = "Asia/Kuala_Lumpur";

// Build the empty-state detail line that tells the user when the next
// scheduled scan will fire. Mirrors the dual-timezone format used on
// the watchlist (HH:MM UTC + Kuala Lumpur local).
function emptyStateDetail(
  activeName: string,
  primaryName: string,
  entry: WatchlistItem | null
): string {
  // Peer-view (sidebar swap to a non-primary) — keep the old hint.
  if (activeName !== primaryName) {
    return "No scan data on this peer yet. Try the primary company or another peer in the sidebar.";
  }
  // No scheduled cron yet.
  if (!entry || !entry.schedule_enabled || !entry.next_run_at_utc) {
    return "No information right now. Start a scan from the ecosystem page to populate the dashboard.";
  }
  // Format next_run_at_utc as "HH:MM UTC (HH:MM KL)" — matches the
  // watchlist formatting so users see a familiar shape.
  const iso = entry.next_run_at_utc;
  let utcLabel = iso;
  let klLabel = "";
  try {
    const d = new Date(iso);
    const pad = (n: number) => String(n).padStart(2, "0");
    utcLabel = `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())} UTC`;
    klLabel = d.toLocaleTimeString("en-MY", {
      timeZone: _KL_TZ,
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }) + " Kuala Lumpur";
  } catch {
    /* leave utcLabel as raw ISO */
  }
  return `No information right now. The next scan is scheduled at ${utcLabel}${
    klLabel ? ` (${klLabel})` : ""
  }.`;
}

export default function DashboardPage() {
  return (
    <Suspense fallback={<CenteredMessage text="Loading dashboard…" />}>
      <DashboardContent />
    </Suspense>
  );
}
