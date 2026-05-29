"use client";

import { useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  TrendingUp,
  TrendingDown,
  AlertOctagon,
  Sparkles,
  Layers,
  Zap,
  Scale,
  Target,
  ShieldAlert,
} from "lucide-react";
import type {
  BriefBottleneck,
  BriefContradiction,
  BriefExposureItem,
  BriefResponse,
} from "@/lib/types";
import { VerdictBadge } from "./VerdictBadge";
import { EvidenceChip } from "./EvidenceChip";
import { getLensDisplay } from "@/lib/lens-config";

interface Props {
  data: BriefResponse;
  onSelectCompany?: (name: string) => void;
  initiallyExpanded?: boolean;
}

const DIRECTION_STYLE: Record<string, { chipClass: string; label: string }> = {
  positive: { chipClass: "chip chip-bullish", label: "Bullish" },
  negative: { chipClass: "chip chip-bearish", label: "Bearish" },
  neutral: { chipClass: "chip chip-neutral", label: "Neutral" },
  mixed: { chipClass: "chip chip-neutral", label: "Mixed" },
};

const TREND_ARROW: Record<string, string> = {
  worsening: "▲",
  improving: "▼",
  stable: "—",
};

export function MasterBrief({ data, onSelectCompany, initiallyExpanded = true }: Props) {
  const [expanded, setExpanded] = useState(initiallyExpanded);

  if (!data.has_brief) {
    return null;
  }

  const dirStyle = DIRECTION_STYLE[data.overall_direction] || DIRECTION_STYLE.neutral;

  return (
    <section
      className="rounded-2xl border overflow-hidden mb-6"
      style={{
        background:
          "linear-gradient(180deg, var(--color-primary) 0%, color-mix(in srgb, var(--color-primary) 92%, black) 100%)",
        borderColor: "var(--color-primary)",
        color: "#fff",
      }}
    >
      {/* Always-visible band */}
      <div className="px-6 py-4 flex items-center justify-between gap-6">
        <div className="flex items-center gap-3 flex-1 min-w-0">
          <span
            className="inline-flex items-center justify-center w-8 h-8 rounded-full shrink-0"
            style={{ background: "rgba(255,255,255,0.18)" }}
          >
            <Sparkles size={16} color="#fff" />
          </span>
          <div className="flex flex-col min-w-0">
            <div className="text-[10px] uppercase tracking-widest opacity-80">
              Master Brief · {data.primary.name}
              {data.primary.ticker ? ` (${data.primary.ticker})` : ""}
            </div>
            <div className="text-sm font-medium truncate">{data.headline}</div>
          </div>
        </div>
        <div className="flex items-center gap-3 shrink-0">
          {data.primary.verdict ? (
            <VerdictBadge
              verdict={data.primary.verdict}
              conviction={data.primary.verdict_conviction}
              size="md"
              onDark
            />
          ) : null}
          <span
            className={dirStyle.chipClass}
            style={{ background: "rgba(255,255,255,0.20)", color: "#fff" }}
          >
            {dirStyle.label}
          </span>
          <button
            onClick={() => setExpanded((e) => !e)}
            aria-label={expanded ? "Collapse brief" : "Expand brief"}
            className="rounded-lg p-1.5 transition"
            style={{ background: "rgba(255,255,255,0.10)" }}
          >
            {expanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
          </button>
        </div>
      </div>

      {expanded && (
        <div style={{ background: "rgba(0,0,0,0.10)" }}>
          {data.primary.verdict_thesis ? (
            <BriefVerdictRow primary={data.primary} />
          ) : null}
          {/* L4e: responsive — stack on mobile, 2-col on md, weighted 4-col on lg+. */}
          <div
            className="px-6 pb-6 pt-2 grid gap-6 grid-cols-1 md:grid-cols-2 lg:[grid-template-columns:1.4fr_1fr_1fr_1.2fr]"
          >
            <BriefBottlenecksColumn bottlenecks={data.bottlenecks} />
            <BriefExposureColumn
              title="Beneficiaries"
              icon={<TrendingUp size={14} />}
              color="var(--color-bullish-bg)"
              items={data.beneficiaries}
              onSelect={onSelectCompany}
            />
            <BriefExposureColumn
              title="At risk"
              icon={<TrendingDown size={14} />}
              color="var(--color-bearish-bg)"
              items={data.at_risk}
              onSelect={onSelectCompany}
            />
            <BriefRiskOppColumn
              risks={data.key_risks}
              opps={data.key_opportunities}
              contradictions={data.contradictions}
              scanId={data.scan_id}
            />
          </div>
        </div>
      )}
    </section>
  );
}

function BriefVerdictRow({ primary }: { primary: BriefResponse["primary"] }) {
  const drivers = primary.verdict_drivers ?? [];
  const risks = primary.verdict_risks ?? [];
  return (
    <div
      className="px-6 py-4 border-b"
      style={{ borderColor: "rgba(255,255,255,0.10)" }}
    >
      <div className="grid grid-cols-12 gap-6 items-start">
        <div className="col-span-7">
          <div className="flex items-center gap-2 mb-2 text-[10px] uppercase tracking-widest opacity-80">
            <Target size={13} /> Verdict thesis
            {primary.verdict_horizon ? (
              <span className="opacity-70">· {primary.verdict_horizon}</span>
            ) : null}
          </div>
          <p className="text-[13px] leading-relaxed">
            {primary.verdict_thesis}
          </p>
          {(primary.verdict_target_price != null ||
            primary.verdict_stop_price != null) && (
            <div className="mt-2 text-[11px] flex gap-4 opacity-90">
              {primary.verdict_target_price != null && (
                <span>
                  Target ${primary.verdict_target_price}
                </span>
              )}
              {primary.verdict_stop_price != null && (
                <span>
                  Stop ${primary.verdict_stop_price}
                </span>
              )}
            </div>
          )}
        </div>
        <div className="col-span-5 grid grid-cols-2 gap-4">
          <BriefMiniList icon={<Zap size={12} />} label="Drivers" items={drivers} />
          <BriefMiniList
            icon={<ShieldAlert size={12} />}
            label="Risks"
            items={risks}
          />
        </div>
      </div>
    </div>
  );
}

function BriefMiniList({
  icon,
  label,
  items,
}: {
  icon: React.ReactNode;
  label: string;
  items: string[];
}) {
  if (items.length === 0) return <div />;
  return (
    <div>
      <div className="flex items-center gap-1.5 mb-1.5 text-[10px] uppercase tracking-widest opacity-80">
        {icon}
        {label}
      </div>
      <ul className="flex flex-col gap-1 text-[11px] leading-snug">
        {items.slice(0, 3).map((it, i) => (
          <li key={i} className="flex gap-1.5">
            <span className="opacity-60">·</span>
            <span>{it}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function BriefBottlenecksColumn({ bottlenecks }: { bottlenecks: BriefBottleneck[] }) {
  return (
    <div>
      <ColumnHeader icon={<Layers size={14} />} label="Bottlenecks" />
      {bottlenecks.length === 0 ? (
        <EmptyHint text="No bottlenecks surfaced." />
      ) : (
        <ul className="flex flex-col gap-3">
          {bottlenecks.map((b, i) => {
            const sev = Math.round((b.severity ?? 0) * 100);
            return (
              <li key={i}>
                <div className="flex items-baseline justify-between gap-2 mb-1">
                  <span className="text-sm font-semibold truncate">
                    {b.layer || "Unknown layer"}
                  </span>
                  <span className="text-[10px] uppercase tracking-wider opacity-70 shrink-0 whitespace-nowrap ml-2">
                    {sev}% · {TREND_ARROW[b.trend || "stable"]} {b.trend || "stable"}
                  </span>
                </div>
                <div
                  className="h-1 rounded-full overflow-hidden"
                  style={{ background: "rgba(255,255,255,0.20)" }}
                >
                  <div
                    className="h-full"
                    style={{
                      width: `${sev}%`,
                      background:
                        b.trend === "worsening"
                          ? "var(--color-bearish)"
                          : b.trend === "improving"
                          ? "var(--color-bullish)"
                          : "rgba(255,255,255,0.6)",
                    }}
                  />
                </div>
                {b.description && (
                  <div className="text-[12px] opacity-90 leading-snug mt-1.5">
                    {b.description}
                  </div>
                )}
                {b.supporting_signals && b.supporting_signals.length > 0 ? (
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {b.supporting_signals
                      .filter((s) =>
                        (s.headline && !/^sig_[a-z0-9_]+$/i.test(s.headline)) ||
                        s.lens_id
                      )
                      .slice(0, 3)
                      .map((s) => (
                        <span
                          key={s.signal_id}
                          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px]"
                          style={{
                            background: "rgba(255,255,255,0.10)",
                            color: "rgba(255,255,255,0.85)",
                          }}
                          title={s.headline || undefined}
                        >
                          {s.lens_id && (() => {
                            const lens = getLensDisplay(s.lens_id);
                            return (
                              <span
                                className="uppercase tracking-wider text-[9px] px-1 py-0.5 rounded"
                                style={{ background: `${lens.color}33`, color: "#fff" }}
                              >
                                {lens.icon} {lens.label}
                              </span>
                            );
                          })()}
                          {s.headline && (
                            <span className="truncate max-w-[200px]">{s.headline}</span>
                          )}
                        </span>
                      ))}
                    {b.supporting_signals.length > 3 && (
                      <span
                        className="inline-flex items-center px-1.5 py-0.5 rounded text-[9px] opacity-60 cursor-default"
                        style={{ background: "rgba(255,255,255,0.12)" }}
                        title={`${b.supporting_signals.length - 3} more supporting findings`}
                      >
                        +{b.supporting_signals.length - 3} more
                      </span>
                    )}
                  </div>
                ) : (
                  <span
                    className="text-[9px] uppercase tracking-wider opacity-40 mt-1.5 inline-block"
                    title="This bottleneck has no linked signal evidence"
                  >
                    No evidence linked
                  </span>
                )}
                {b.supporting_signal_evidence &&
                b.supporting_signal_evidence.length > 0 ? (
                  <div className="mt-1.5">
                    <EvidenceChip evidence={b.supporting_signal_evidence} />
                  </div>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function BriefExposureColumn({
  title,
  icon,
  color,
  items,
  onSelect,
}: {
  title: string;
  icon: React.ReactNode;
  color: string;
  items: BriefExposureItem[];
  onSelect?: (name: string) => void;
}) {
  return (
    <div>
      <ColumnHeader icon={icon} label={title} />
      {items.length === 0 ? (
        <EmptyHint text={`No ${title.toLowerCase()} surfaced.`} />
      ) : (
        <ul className="flex flex-col gap-2">
          {items.slice(0, 6).map((it, i) => (
            <li key={i}>
              <button
                onClick={() => onSelect?.(it.company)}
                className="w-full text-left flex items-center justify-between gap-3 px-2.5 py-2 rounded-lg transition"
                style={{
                  background: "rgba(255,255,255,0.08)",
                }}
              >
                <span className="flex items-center gap-2 min-w-0">
                  <span
                    className="inline-block w-1.5 h-1.5 rounded-full shrink-0"
                    style={{ background: color }}
                  />
                  <span className="text-sm font-medium truncate">
                    {it.company}
                  </span>
                </span>
                <span className="text-[10px] opacity-75 shrink-0">
                  {Math.round((it.severity ?? 0) * 100)}%
                </span>
              </button>
            </li>
          ))}
          {items.length > 6 && (
            <li className="text-[11px] opacity-70">
              + {items.length - 6} more
            </li>
          )}
        </ul>
      )}
    </div>
  );
}

function BriefRiskOppColumn({
  risks,
  opps,
  contradictions,
  scanId,
}: {
  risks: string[];
  opps: string[];
  contradictions: BriefContradiction[];
  scanId: number | null;
}) {
  return (
    <div className="flex flex-col gap-4">
      {opps.length > 0 && (
        <div>
          <ColumnHeader icon={<Zap size={14} />} label="Top opportunities" />
          <ul className="flex flex-col gap-1.5 text-[12px] leading-snug">
            {opps.slice(0, 3).map((o, i) => (
              <li key={i} className="flex gap-2">
                <span className="opacity-60">→</span>
                <span>{o}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {risks.length > 0 && (
        <div>
          <ColumnHeader icon={<AlertOctagon size={14} />} label="Top risks" />
          <ul className="flex flex-col gap-1.5 text-[12px] leading-snug">
            {risks.slice(0, 3).map((r, i) => (
              <li key={i} className="flex gap-2">
                <span className="opacity-60">→</span>
                <span>{r}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {contradictions.length > 0 && (
        <div>
          <ColumnHeader icon={<Scale size={14} />} label="Contradictions" />
          <ul className="flex flex-col gap-2 text-[12px] leading-snug">
            {contradictions.slice(0, 2).map((c, i) => {
              // G5: prefer the resolved supporting_signals from the backend;
              // fall back to raw signal_a/b IDs for older scans.
              const resolved = c.supporting_signals || [];
              const fallbackSids = [c.signal_a_id, c.signal_b_id].filter(
                (s): s is string => !!s
              );
              const sids =
                resolved.length > 0
                  ? resolved.map((r) => r.signal_id)
                  : fallbackSids;
              return (
                <li key={i} className="flex gap-2 items-start">
                  <span className="opacity-60">⚠</span>
                  <div className="flex-1">
                    <div>{c.description || ""}</div>
                    {resolved.length > 0 && (
                      <div className="mt-1 flex flex-wrap gap-1.5">
                        {resolved.slice(0, 2).map((s) => (
                          <span
                            key={s.signal_id}
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px]"
                            style={{
                              background: "rgba(255,255,255,0.10)",
                              color: "rgba(255,255,255,0.85)",
                            }}
                            title={s.signal_id}
                          >
                            {s.lens_id && (
                              <span className="opacity-70 uppercase tracking-wider">
                                {s.lens_id}
                              </span>
                            )}
                            <span className="truncate max-w-[180px]">
                              {s.headline}
                            </span>
                          </span>
                        ))}
                      </div>
                    )}
                    {sids.length > 0 && scanId != null ? (
                      <div className="mt-1">
                        <EvidenceChip
                          scanId={scanId}
                          signalIds={sids}
                          label={`Sources (${sids.length})`}
                        />
                      </div>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}

function ColumnHeader({ icon, label }: { icon: React.ReactNode; label: string }) {
  return (
    <div className="flex items-center gap-1.5 mb-2 text-[10px] uppercase tracking-widest opacity-80">
      {icon}
      {label}
    </div>
  );
}

function EmptyHint({ text }: { text: string }) {
  return <div className="text-[12px] opacity-60">{text}</div>;
}
