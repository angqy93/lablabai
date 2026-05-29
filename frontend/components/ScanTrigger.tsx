"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { Play, Loader2, Clock } from "lucide-react";

import { api, startScanStream } from "@/lib/api";
import type { CompanyMeta, RelationType, StartScanRequest } from "@/lib/types";
import { LENS_OPTIONS } from "@/lib/lens-config";

interface Props {
  companyName: string;
  companyTicker?: string | null;
  // H9: each entry carries its relation_type so the backend H6 can
  // build the ecosystem without re-asking the LLM.
  selectedCompanies: (CompanyMeta & { relation_type: RelationType })[];
}

const INTENSITY_DESCRIPTIONS: Record<StartScanRequest["intensity"], string> = {
  low: "Fast — fewer sources, quicker results.",
  medium: "Balanced — moderate coverage and speed.",
  high: "Deep — maximum sources, most thorough.",
};

const KL_TZ = "Asia/Kuala_Lumpur";

// Render the chosen UTC HH:MM as "HH:MM UTC (HH:MM KL)" so the user
// can quickly sanity-check against local time. The KL conversion uses
// a fixed +08:00 offset (KL doesn't observe DST).
function utcLabel(hh: number, mm: number): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  const utc = `${pad(hh)}:${pad(mm)} UTC`;
  const klH = (hh + 8) % 24;
  const kl = `${pad(klH)}:${pad(mm)} ${KL_TZ}`;
  return `${utc} (${kl})`;
}

export function ScanTrigger({
  companyName,
  companyTicker,
  selectedCompanies,
}: Props) {
  const router = useRouter();
  const [intensity, setIntensity] = useState<StartScanRequest["intensity"]>(
    "high"
  );
  // Default cron time: 09:00 KL = 01:00 UTC. Stored as separate
  // hour + minute so the picker stays an integer pair (matches what
  // the backend persists).
  const [hourUtc, setHourUtc] = useState<number>(1);
  const [minuteUtc, setMinuteUtc] = useState<number>(0);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // R7: lens picker — all 5 lenses active by default.
  const [selectedLenses, setSelectedLenses] = useState<Set<string>>(
    () => new Set(LENS_OPTIONS.map((l) => l.id))
  );

  function toggleLens(id: string) {
    setSelectedLenses((prev) => {
      const next = new Set(prev);
      if (next.has(id)) {
        if (next.size <= 1) return prev; // keep at least 1 lens
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  }

  const timeLabel = useMemo(() => utcLabel(hourUtc, minuteUtc), [hourUtc, minuteUtc]);

  // <input type="time"> uses "HH:MM" — convert in/out.
  const timeValue = useMemo(() => {
    const pad = (n: number) => String(n).padStart(2, "0");
    return `${pad(hourUtc)}:${pad(minuteUtc)}`;
  }, [hourUtc, minuteUtc]);

  function onTimeChange(v: string) {
    const [h, m] = v.split(":").map((x) => parseInt(x, 10));
    if (!Number.isFinite(h) || !Number.isFinite(m)) return;
    setHourUtc(Math.min(23, Math.max(0, h)));
    setMinuteUtc(Math.min(59, Math.max(0, m)));
  }

  async function start() {
    if (starting || !companyName) return;
    setStarting(true);
    setError(null);
    const body: StartScanRequest = {
      company_name: companyName,
      company_ticker: companyTicker ?? null,
      intensity,
      // H9: include relation_type per pick so the backend can route
      // each peer into its column (competitor / customer / supplier /
      // adjacent) without re-asking the ecosystem_agent.
      additional_companies: selectedCompanies.map((c) => ({
        name: c.name,
        ticker: c.ticker ?? null,
        relation_type: c.relation_type,
      })),
      // H6: user came from the /ecosystem picker, so treat their
      // selection as the entire ecosystem (skip LLM discovery).
      use_picker_only: selectedCompanies.length > 0,
      // R7: only send when user narrowed from the default 5.
      lenses:
        selectedLenses.size === LENS_OPTIONS.length
          ? undefined
          : Array.from(selectedLenses),
    };
    try {
      // 1. Save the daily cron time first so the watchlist row shows
      //    the picked HH:MM UTC immediately.
      try {
        await api.setSchedule(companyName, hourUtc, minuteUtc);
      } catch (e) {
        // Non-fatal — let the scan launch even if the schedule save
        // failed; user can retry from the watchlist.
        console.warn("Failed to save cron schedule:", e);
      }

      // 2. Fire the scan SSE in the background. We deliberately do
      //    NOT await stream completion — the backend keeps running
      //    after the response body closes (FastAPI generator + the
      //    safe_stream wrapper). The watchlist polls every 15s and
      //    flips the status pill once the row is updated.
      const resp = await startScanStream(body);
      // Drain in the background to keep the connection alive for as
      // long as the user has the tab open. Errors here just close
      // the stream; the scan continues on the server.
      void drainStream(resp).catch((e) => {
        console.warn("SSE stream ended:", e);
      });

      // 3. Redirect to the watchlist — user will see Samsung's card
      //    flip to "Running…" on the next poll.
      router.push("/watchlist");
    } catch (e) {
      setError(String(e));
      setStarting(false);
    }
  }

  return (
    <section className="card p-6 mb-6">
      <div className="flex items-center gap-2 mb-4">
        <Play size={14} color="var(--color-primary)" />
        <h2
          className="text-[10px] uppercase tracking-widest font-semibold"
          style={{ color: "var(--color-primary)" }}
        >
          Start scan
        </h2>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        <div>
          <label
            className="text-xs font-semibold uppercase tracking-wider"
            style={{ color: "var(--color-ink-muted)" }}
          >
            Intensity
          </label>
          <div className="flex gap-2 mt-2">
            {(["low", "medium", "high"] as const).map((level) => {
              const active = intensity === level;
              return (
                <button
                  key={level}
                  onClick={() => setIntensity(level)}
                  className="px-3 py-1.5 rounded-md text-xs capitalize transition"
                  style={{
                    background: active
                      ? "var(--color-primary)"
                      : "var(--color-bg-card)",
                    color: active ? "#fff" : "var(--color-ink)",
                    border: "1px solid var(--color-border-soft)",
                  }}
                >
                  {level}
                </button>
              );
            })}
          </div>
          <p
            className="text-[11px] mt-2"
            style={{ color: "var(--color-ink-muted)" }}
          >
            {INTENSITY_DESCRIPTIONS[intensity]}
          </p>
        </div>

        <div>
          <label
            className="text-xs font-semibold uppercase tracking-wider flex items-center gap-1.5"
            style={{ color: "var(--color-ink-muted)" }}
          >
            <Clock size={12} /> Daily cron time
          </label>
          <input
            type="time"
            value={timeValue}
            onChange={(e) => onTimeChange(e.target.value)}
            className="w-full mt-2 px-3 py-2 rounded-md text-sm tabular-nums"
            style={{
              background: "var(--color-bg-card)",
              border: "1px solid var(--color-border-soft)",
              color: "var(--color-ink)",
            }}
          />
          <p
            className="text-[11px] mt-2 tabular-nums"
            style={{ color: "var(--color-ink-muted)" }}
          >
            Runs daily at {timeLabel}.
          </p>
        </div>
      </div>

      {/* R7: lens picker — deselect lenses you don't need. */}
      <div className="mt-5">
        <label
          className="text-xs font-semibold uppercase tracking-wider"
          style={{ color: "var(--color-ink-muted)" }}
        >
          Analysis lenses
        </label>
        <div className="flex flex-wrap gap-2 mt-2">
          {LENS_OPTIONS.map((lens) => {
            const active = selectedLenses.has(lens.id);
            return (
              <button
                key={lens.id}
                onClick={() => toggleLens(lens.id)}
                className="px-3 py-1.5 rounded-md text-xs transition flex items-center gap-1.5"
                style={{
                  background: active ? lens.color : "var(--color-bg-card)",
                  color: active ? "#fff" : "var(--color-ink)",
                  border: "1px solid var(--color-border-soft)",
                  opacity: active ? 1 : 0.55,
                }}
                title={lens.description}
              >
                <span>{lens.icon}</span>
                <span>{lens.label}</span>
              </button>
            );
          })}
        </div>
        <p
          className="text-[11px] mt-2"
          style={{ color: "var(--color-ink-muted)" }}
        >
          Deselect lenses you don&apos;t need to save API calls and speed up the
          scan.
        </p>
      </div>

      <div className="flex items-center justify-between mt-5">
        <span
          className="text-xs"
          style={{ color: "var(--color-ink-muted)" }}
        >
          {selectedCompanies.length} additional compan
          {selectedCompanies.length === 1 ? "y" : "ies"} included
        </span>
        <button
          onClick={start}
          disabled={starting}
          className="btn-primary flex items-center gap-2 disabled:opacity-60"
        >
          {starting ? (
            <Loader2 size={14} className="animate-spin" />
          ) : (
            <Play size={14} />
          )}
          {starting ? "Starting…" : "Start scan"}
        </button>
      </div>

      {error ? (
        <div
          className="mt-3 px-3 py-2 rounded-md text-xs"
          style={{
            background: "rgba(244,67,54,0.08)",
            color: "var(--color-bearish)",
          }}
        >
          {error}
        </div>
      ) : null}
    </section>
  );
}

// Read the SSE response stream to keep the connection open without
// rendering anything. Returns once the server closes the stream.
async function drainStream(resp: Response): Promise<void> {
  if (!resp.body) return;
  const reader = resp.body.getReader();
  try {
    // eslint-disable-next-line no-constant-condition
    while (true) {
      const { done } = await reader.read();
      if (done) return;
    }
  } finally {
    try {
      reader.releaseLock();
    } catch {
      /* noop */
    }
  }
}
