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
} from "lucide-react";
import type {
  BriefBottleneck,
  BriefContradiction,
  BriefExposureItem,
  BriefResponse,
} from "@/lib/types";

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
        <div
          className="px-6 pb-6 pt-2 grid gap-6"
          style={{
            background: "rgba(0,0,0,0.10)",
            gridTemplateColumns: "1.4fr 1fr 1fr 1.2fr",
          }}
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
          />
        </div>
      )}
    </section>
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
                  <span className="text-[10px] uppercase tracking-wider opacity-70">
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
}: {
  risks: string[];
  opps: string[];
  contradictions: BriefContradiction[];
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
          <ul className="flex flex-col gap-1.5 text-[12px] leading-snug">
            {contradictions.slice(0, 2).map((c, i) => (
              <li key={i} className="flex gap-2">
                <span className="opacity-60">⚠</span>
                <span>{c.description || ""}</span>
              </li>
            ))}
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
