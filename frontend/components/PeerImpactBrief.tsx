"use client";

import { useState } from "react";
import {
  TrendingUp, TrendingDown, Minus,
  ChevronDown, ChevronUp, Sparkles,
  Zap, ShieldAlert, Activity,
} from "lucide-react";
import type { ReadacrossResponse, ExposureType, RelationType } from "@/lib/types";
import { getLensDisplay } from "@/lib/lens-config";
import { EvidenceChip } from "./EvidenceChip";

interface Props {
  data: ReadacrossResponse;
  relation: RelationType | null;
}

const EXPOSURE_CONFIG: Record<
  ExposureType,
  { label: string; icon: React.ReactNode; chipBg: string }
> = {
  beneficiary: { label: "Beneficiary", icon: <TrendingUp size={12} />, chipBg: "rgba(15,143,115,0.85)" },
  at_risk:     { label: "At Risk",     icon: <TrendingDown size={12} />, chipBg: "rgba(192,57,43,0.85)" },
  neutral:     { label: "Neutral",     icon: <Minus size={12} />,       chipBg: "rgba(255,255,255,0.20)" },
};

const RELATION_LABEL: Record<string, string> = {
  competitor: "Competitor",
  customer:   "Customer",
  supplier:   "Supplier",
  adjacent:   "Adjacent",
};

// ── Shared sub-components mirroring MasterBrief's internal helpers ──────────

function ColHeader({ icon, label }: { icon: React.ReactNode; label: string }) {
  return (
    <div className="flex items-center gap-1.5 mb-2 text-[10px] uppercase tracking-widest opacity-80">
      {icon}{label}
    </div>
  );
}

function Empty({ text }: { text: string }) {
  return <div className="text-[12px] opacity-50 italic">{text}</div>;
}

/** A single signal row styled like a MasterBrief supporting-signal chip. */
function SignalItem({
  signal,
  scanId,
}: {
  signal: ReadacrossResponse["supporting_signals"][number];
  scanId: number | null;
}) {
  const lens = signal.lens_id ? getLensDisplay(signal.lens_id) : null;
  return (
    <li>
      {/* Chip row */}
      <span
        className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] mb-1"
        style={{ background: "rgba(255,255,255,0.10)", color: "rgba(255,255,255,0.85)" }}
        title={signal.headline ?? undefined}
      >
        {lens && (
          <span
            className="uppercase tracking-wider text-[9px] px-1 py-0.5 rounded"
            style={{ background: `${lens.color}33`, color: "#fff" }}
          >
            {lens.icon} {lens.label}
          </span>
        )}
        <span className="truncate max-w-[220px]">{signal.headline ?? signal.signal_id}</span>
        {signal.confidence != null && (
          <span className="opacity-50 tabular-nums">{(signal.confidence * 100).toFixed(0)}%</span>
        )}
      </span>
      {/* Evidence: use pre-resolved data from snapshot when available (no API call) */}
      <div className="mt-0.5">
        {(signal as any).evidence?.length > 0
          ? <EvidenceChip evidence={(signal as any).evidence} />
          : signal.signal_id && scanId
            ? <EvidenceChip scanId={scanId} signalIds={[signal.signal_id]} />
            : null
        }
      </div>
    </li>
  );
}

// ── Main component ────────────────────────────────────────────────────────────

export function PeerImpactBrief({ data, relation }: Props) {
  const [expanded, setExpanded] = useState(true);

  if (!data.has_exposure) return null;

  const cfg =
    EXPOSURE_CONFIG[(data.exposure_type as ExposureType) ?? "neutral"] ??
    EXPOSURE_CONFIG.neutral;
  const sev = Math.round((data.severity ?? 0) * 100);
  const relLabel = relation ? RELATION_LABEL[relation] ?? relation : "Peer";

  // Split signals by direction — maps to Opp / Risk / Context columns
  const oppSignals  = data.supporting_signals.filter((s) => s.direction === "positive");
  const riskSignals = data.supporting_signals.filter((s) => s.direction === "negative");
  const ctxSignals  = data.supporting_signals.filter((s) => !s.direction || s.direction === "neutral");

  return (
    <section
      className="rounded-2xl border overflow-hidden mb-6"
      style={{
        background: "linear-gradient(180deg, var(--color-primary) 0%, color-mix(in srgb, var(--color-primary) 92%, black) 100%)",
        borderColor: "var(--color-primary)",
        color: "#fff",
      }}
    >
      {/* ── Always-visible header band — mirrors MasterBrief's band ── */}
      <div className="px-6 py-4 flex items-center justify-between gap-6">
        <div className="flex items-center gap-3 flex-1 min-w-0">
          <span
            className="inline-flex items-center justify-center w-8 h-8 rounded-full shrink-0"
            style={{ background: "rgba(255,255,255,0.18)" }}
          >
            <Sparkles size={15} color="#fff" />
          </span>
          <div className="flex flex-col min-w-0">
            <div className="text-[10px] uppercase tracking-widest opacity-70">
              Peer Analysis · {data.peer.name}
              {relLabel ? ` · ${relLabel}` : ""}
            </div>
            <div className="text-sm font-medium line-clamp-2 opacity-90">
              {data.reasoning ?? "No cross-company exposure reasoning yet."}
            </div>
          </div>
        </div>

        {/* Right cluster: exposure badge + severity + chevron */}
        <div className="flex items-center gap-3 shrink-0">
          <span
            className="inline-flex items-center gap-1 text-[11px] font-semibold px-2.5 py-1 rounded-full"
            style={{ background: cfg.chipBg, color: "#fff" }}
          >
            {cfg.icon}{cfg.label}
          </span>
          {sev > 0 && (
            <div className="text-right hidden sm:block">
              <div className="text-[9px] uppercase tracking-wider opacity-50">Severity</div>
              <div className="text-base font-bold tabular-nums">{sev}%</div>
            </div>
          )}
          <button
            onClick={() => setExpanded((e) => !e)}
            className="rounded-lg p-1.5 transition"
            style={{ background: "rgba(255,255,255,0.10)" }}
            aria-label={expanded ? "Collapse" : "Expand"}
          >
            {expanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
          </button>
        </div>
      </div>

      {/* Severity bar */}
      {sev > 0 && (
        <div className="h-0.5 w-full" style={{ background: "rgba(255,255,255,0.10)" }}>
          <div className="h-full" style={{ width: `${sev}%`, background: cfg.chipBg }} />
        </div>
      )}

      {/* ── Expandable body — same dark panel + grid as MasterBrief ── */}
      {expanded && (() => {
        // Collapse to fewer columns when Opp/Risk are empty to avoid dead space.
        // Always show at least the Impact column; add Opp/Risk only when they
        // have signals or when both are present (keeps layout symmetric).
        const hasOpp = oppSignals.length > 0;
        const hasRisk = riskSignals.length > 0;
        const cols = hasOpp || hasRisk ? "1.4fr 1fr 1fr" : "1fr";
        return (
        <div
          className="px-6 pb-6 pt-4 grid gap-6"
          style={{ background: "rgba(0,0,0,0.10)", gridTemplateColumns: cols }}
        >
          {/* Col 1: Impact Assessment — min-w-0 prevents long text from forcing overflow */}
          <div className="min-w-0">
            <ColHeader icon={<Activity size={14} />} label="Impact assessment" />
            {data.reasoning ? (
              <div className="flex flex-col gap-2">
                {/* Exposure type card */}
                <div
                  className="rounded-lg px-3 py-2"
                  style={{ background: "rgba(255,255,255,0.08)" }}
                >
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <span className="text-xs font-semibold opacity-90">
                      {data.peer.name} → {data.primary.name}
                    </span>
                    <span
                      className="inline-flex items-center gap-1 text-[10px] font-semibold px-2 py-0.5 rounded-full"
                      style={{ background: cfg.chipBg, color: "#fff" }}
                    >
                      {cfg.icon}{cfg.label}
                    </span>
                  </div>
                  {sev > 0 && (
                    <div
                      className="h-1 rounded-full overflow-hidden mb-2"
                      style={{ background: "rgba(255,255,255,0.15)" }}
                    >
                      <div className="h-full" style={{ width: `${sev}%`, background: cfg.chipBg }} />
                    </div>
                  )}
                  <p className="text-[12px] opacity-80 leading-snug">{data.reasoning}</p>
                </div>
                {/* Signal count hint — signals shown in full in Opp/Risk columns */}
                {data.supporting_signals.filter(s => s.headline || s.signal_id).length > 0 && (
                  <div className="mt-1.5 text-[10px]" style={{ color: "rgba(255,255,255,0.45)" }}>
                    {data.supporting_signals.filter(s => s.headline || s.signal_id).length} supporting signal
                    {data.supporting_signals.filter(s => s.headline || s.signal_id).length !== 1 ? "s" : ""}
                    {" "}— see Opportunities &amp; Risks →
                  </div>
                )}
              </div>
            ) : (
              <Empty text="No impact reasoning yet." />
            )}
          </div>

          {/* Col 2: Opportunities — only render when signals exist */}
          {(hasOpp || hasRisk) && (
            <div className="min-w-0">
              <ColHeader icon={<Zap size={14} />} label="Opportunities" />
              {oppSignals.length === 0 ? (
                <Empty text="No bullish signals from this peer." />
              ) : (
                <ul className="flex flex-col gap-3">
                  {oppSignals.map((s, i) => (
                    <SignalItem key={s.signal_id ?? i} signal={s} scanId={data.scan_id} />
                  ))}
                </ul>
              )}
            </div>
          )}

          {/* Col 3: Risks + Context — only render when signals exist */}
          {(hasOpp || hasRisk) && (
            <div className="min-w-0 flex flex-col gap-4">
              <div>
                <ColHeader icon={<ShieldAlert size={14} />} label="Risks" />
                {riskSignals.length === 0 ? (
                  <Empty text="No bearish signals from this peer." />
                ) : (
                  <ul className="flex flex-col gap-3">
                    {riskSignals.map((s, i) => (
                      <SignalItem key={s.signal_id ?? i} signal={s} scanId={data.scan_id} />
                    ))}
                  </ul>
                )}
              </div>
              {ctxSignals.length > 0 && (
                <div>
                  <ColHeader icon={<Minus size={14} />} label="Context" />
                  <ul className="flex flex-col gap-2">
                    {ctxSignals.map((s, i) => (
                      <SignalItem key={s.signal_id ?? i} signal={s} scanId={data.scan_id} />
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </div>
        );
      })()}
    </section>
  );
}
