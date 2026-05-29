"use client";

import { Suspense, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { CheckCircle2, Loader2, AlertTriangle, Circle } from "lucide-react";

import { api, startScanStream } from "@/lib/api";
import { readSSE } from "@/lib/sse";
import type { ScanPhaseId, StartScanRequest } from "@/lib/types";
import { Brand } from "@/components/Brand";
import { EmptyState } from "@/components/EmptyState";

// Module-scoped flag survives React StrictMode's double-mount in dev
// so the second effect run doesn't see the cleared sessionStorage and
// flash a "No scan request found" error.
let scanLaunched = false;

// G8: ordered phase list rendered as a checklist while the scan runs.
const PHASES: { id: ScanPhaseId; label: string }[] = [
  { id: "ecosystem", label: "Ecosystem discovery" },
  { id: "scraping", label: "Parallel scraping" },
  { id: "analysis", label: "Signal extraction" },
  { id: "reinforcement", label: "Cross-lens reinforcement" },
  { id: "followup", label: "Follow-up loop" },
  { id: "synthesis", label: "Synthesis" },
  { id: "verification", label: "Verification" },
  { id: "narrative", label: "Narrative cards" },
  { id: "propagation", label: "Propagation (peers + derived)" },
];

type PhaseState = "pending" | "running" | "done" | "error";

function ScanningContent() {
  const router = useRouter();
  const sp = useSearchParams();
  const company = sp.get("company") || "";

  const [phaseState, setPhaseState] = useState<Record<string, PhaseState>>({});
  const [eventsSeen, setEventsSeen] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  // H12: keep Neon's connection pool warm during the scan so the
  // post-scan dashboard load doesn't hit a 30-60s cold connect.
  useEffect(() => {
    const id = setInterval(() => {
      api.warmup().catch(() => {});
    }, 30_000);
    api.warmup().catch(() => {});
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    if (!company) {
      router.replace("/");
      return;
    }
    // StrictMode double-fire guard: only one effect run launches the scan.
    if (scanLaunched) return;
    const raw = sessionStorage.getItem("scan_request");
    if (!raw) {
      setError(
        "No scan request found. Start a scan from the ecosystem page."
      );
      return;
    }
    let req: StartScanRequest;
    try {
      req = JSON.parse(raw) as StartScanRequest;
    } catch {
      setError("Stored scan request was invalid.");
      return;
    }
    // Mark launched + clear stored request so a refresh of this page
    // doesn't refire the scan accidentally.
    scanLaunched = true;
    sessionStorage.removeItem("scan_request");

    let cancelled = false;

    (async () => {
      try {
        const resp = await startScanStream(req);
        if (!resp.body) {
          setError("Backend returned no SSE body.");
          return;
        }
        for await (const evt of readSSE(resp.body)) {
          if (cancelled) return;
          setEventsSeen((s) => [...s.slice(-50), evt.event]);
          handle(evt.event, evt.data);
        }
      } catch (e) {
        if (!cancelled) setError(String(e));
      }
    })();

    function handle(event: string, data: unknown) {
      if (event === "phase") {
        const p = (data as { phase?: string })?.phase;
        if (!p) return;
        setPhaseState((s) => {
          const next = { ...s };
          // Mark previously-running phases as done.
          for (const k of Object.keys(next)) {
            if (next[k] === "running") next[k] = "done";
          }
          next[p] = "running";
          return next;
        });
      } else if (event === "error") {
        const p = (data as { phase?: string })?.phase;
        if (p) {
          setPhaseState((s) => ({ ...s, [p]: "error" }));
        }
      } else if (event === "complete") {
        setPhaseState((s) => {
          const next = { ...s };
          for (const k of Object.keys(next)) {
            if (next[k] === "running") next[k] = "done";
          }
          // Mark every PHASES entry that's still pending as done too.
          for (const ph of PHASES) {
            if (!next[ph.id]) next[ph.id] = "done";
          }
          return next;
        });
        setDone(true);
        // Reset guard so a future scan can launch again from /ecosystem.
        scanLaunched = false;
        // No auto-redirect: the snapshot is now built, so surface an
        // explicit "Continue to dashboard" button (below) and let the user
        // move on when ready instead of yanking them away.
      }
    }

    return () => {
      cancelled = true;
    };
  }, [company, router]);

  if (error) {
    return (
      <main className="max-w-3xl mx-auto px-8 py-12">
        <header className="flex items-center justify-between mb-8">
          <Brand />
        </header>
        <EmptyState title="Scan failed" detail={error} />
        <div className="mt-6">
          <button
            onClick={() =>
              router.push(`/ecosystem?company=${encodeURIComponent(company)}`)
            }
            className="btn-ghost"
          >
            ← Back to ecosystem
          </button>
        </div>
      </main>
    );
  }

  return (
    <main className="max-w-3xl mx-auto px-8 py-12">
      <header className="flex items-center justify-between mb-8">
        <Brand />
      </header>

      <h1
        className="text-2xl font-semibold mb-1"
        style={{ color: "var(--color-ink)" }}
      >
        {done ? `Scan complete — ${company}` : `Scanning ${company}…`}
      </h1>
      <p
        className="text-sm mb-8"
        style={{ color: "var(--color-ink-muted)" }}
      >
        {done
          ? "Snapshot built. Continue to the dashboard when ready."
          : "This may take several minutes at high intensity. Progress streams below. Keep this page open until it finishes."}
      </p>

      {done ? (
        <div className="mb-8">
          <button
            onClick={() =>
              router.push(`/dashboard?company=${encodeURIComponent(company)}`)
            }
            className="btn-primary flex items-center gap-2"
          >
            <CheckCircle2 size={16} /> Continue to dashboard
          </button>
        </div>
      ) : null}

      <ul className="flex flex-col gap-2">
        {PHASES.map((p) => {
          const state: PhaseState = phaseState[p.id] || "pending";
          return (
            <li
              key={p.id}
              className="flex items-center gap-3 px-3 py-2 rounded-md"
              style={{
                background:
                  state === "running"
                    ? "var(--color-primary-soft)"
                    : "var(--color-bg-card)",
                border: "1px solid var(--color-border-soft)",
              }}
            >
              <PhaseIcon state={state} />
              <span
                className="text-sm"
                style={{
                  color:
                    state === "pending"
                      ? "var(--color-ink-muted)"
                      : "var(--color-ink)",
                }}
              >
                {p.label}
              </span>
            </li>
          );
        })}
      </ul>

      {eventsSeen.length > 0 && (
        <div
          className="mt-6 text-[10px] uppercase tracking-wider"
          style={{ color: "var(--color-ink-muted)" }}
        >
          Last events: {eventsSeen.slice(-8).join(" · ")}
        </div>
      )}
    </main>
  );
}

function PhaseIcon({ state }: { state: PhaseState }) {
  if (state === "running")
    return <Loader2 size={16} className="animate-spin" color="var(--color-primary)" />;
  if (state === "done")
    return <CheckCircle2 size={16} color="var(--color-bullish)" />;
  if (state === "error")
    return <AlertTriangle size={16} color="var(--color-bearish)" />;
  return <Circle size={16} color="var(--color-ink-muted)" />;
}

export default function ScanningPage() {
  return (
    <Suspense
      fallback={
        <main className="min-h-screen flex items-center justify-center text-sm">
          Loading…
        </main>
      }
    >
      <ScanningContent />
    </Suspense>
  );
}
