"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Play, Loader2 } from "lucide-react";

import type { CompanyMeta, RelationType, StartScanRequest } from "@/lib/types";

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

export function ScanTrigger({
  companyName,
  companyTicker,
  selectedCompanies,
}: Props) {
  const router = useRouter();
  const [intensity, setIntensity] = useState<StartScanRequest["intensity"]>(
    "high"
  );
  const [keywords, setKeywords] = useState("");
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function start() {
    if (starting || !companyName) return;
    setStarting(true);
    setError(null);
    const body: StartScanRequest = {
      company_name: companyName,
      company_ticker: companyTicker ?? null,
      intensity,
      custom_keywords: keywords
        .split(",")
        .map((k) => k.trim())
        .filter(Boolean),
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
    };
    // Stash the request so /scanning can pick it up & open the SSE there.
    // (Streaming starts on the dedicated page so navigation doesn't drop it.)
    try {
      sessionStorage.setItem("scan_request", JSON.stringify(body));
    } catch {
      /* sessionStorage can fail in private mode; non-fatal */
    }
    router.push(`/scanning?company=${encodeURIComponent(companyName)}`);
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
            className="text-xs font-semibold uppercase tracking-wider"
            style={{ color: "var(--color-ink-muted)" }}
          >
            Custom keywords (optional)
          </label>
          <input
            type="text"
            value={keywords}
            onChange={(e) => setKeywords(e.target.value)}
            placeholder="e.g. chip shortage, tariff, HBM"
            className="w-full mt-2 px-3 py-2 rounded-md text-sm"
            style={{
              background: "var(--color-bg-card)",
              border: "1px solid var(--color-border-soft)",
              color: "var(--color-ink)",
            }}
          />
          <p
            className="text-[11px] mt-2"
            style={{ color: "var(--color-ink-muted)" }}
          >
            Comma-separated. Becomes sentiment-lens search terms.
          </p>
        </div>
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
