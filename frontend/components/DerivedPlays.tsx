"use client";

import { Sparkles, TrendingUp, TrendingDown, Plus } from "lucide-react";
import type { DerivedPlay, DerivedResponse } from "@/lib/types";

interface Props {
  data: DerivedResponse;
  /** Optional callback for "+ add to sidebar" buttons. */
  onAdd?: (play: DerivedPlay) => void;
}

export function DerivedPlays({ data, onAdd }: Props) {
  if (!data.has_data || data.derived.length === 0) {
    return null;
  }

  const beneficiaries = data.derived.filter((d) => d.exposure_type === "beneficiary");
  const atRisk = data.derived.filter((d) => d.exposure_type === "at_risk");

  return (
    <section className="card p-6 mb-6">
      <div className="flex items-center gap-2 mb-4">
        <Sparkles size={14} color="var(--color-primary)" />
        <h2
          className="text-[10px] uppercase tracking-widest font-semibold"
          style={{ color: "var(--color-primary)" }}
        >
          Derived plays
        </h2>
        <span
          className="text-xs"
          style={{ color: "var(--color-ink-muted)" }}
        >
          Second-order beneficiaries you hadn't considered
        </span>
      </div>

      <div className="grid grid-cols-2 gap-5">
        <DerivedColumn
          title="Beneficiaries"
          icon={<TrendingUp size={14} color="var(--color-bullish)" />}
          items={beneficiaries}
          accent="var(--color-bullish)"
          accentBg="var(--color-bullish-bg)"
          onAdd={onAdd}
        />
        <DerivedColumn
          title="At risk"
          icon={<TrendingDown size={14} color="var(--color-bearish)" />}
          items={atRisk}
          accent="var(--color-bearish)"
          accentBg="var(--color-bearish-bg)"
          onAdd={onAdd}
        />
      </div>
    </section>
  );
}

function DerivedColumn({
  title,
  icon,
  items,
  accent,
  accentBg,
  onAdd,
}: {
  title: string;
  icon: React.ReactNode;
  items: DerivedPlay[];
  accent: string;
  accentBg: string;
  onAdd?: (p: DerivedPlay) => void;
}) {
  return (
    <div>
      <div
        className="flex items-center gap-2 mb-3 text-[10px] uppercase tracking-wider font-semibold"
        style={{ color: "var(--color-ink-muted)" }}
      >
        {icon}
        {title}
        <span style={{ color: "var(--color-ink-muted)" }}>· {items.length}</span>
      </div>
      {items.length === 0 ? (
        <div className="text-xs" style={{ color: "var(--color-ink-muted)" }}>
          None surfaced.
        </div>
      ) : (
        <ul className="flex flex-col gap-3">
          {items.map((p) => (
            <li
              key={p.id}
              className="rounded-lg p-3 flex flex-col gap-2"
              style={{
                background: accentBg,
                border: "1px solid var(--color-border-soft)",
              }}
            >
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <span
                    className="text-xs font-bold tabular-nums"
                    style={{ color: accent }}
                  >
                    {p.target_ticker}
                  </span>
                  <span
                    className="text-sm font-medium"
                    style={{ color: "var(--color-ink)" }}
                  >
                    {p.target_name}
                  </span>
                </div>
                <div
                  className="flex items-center gap-2 text-[10px]"
                  style={{ color: "var(--color-ink-muted)" }}
                >
                  <span>hops {p.hops}</span>
                  {p.severity != null && (
                    <span>· sev {Math.round(p.severity * 100)}%</span>
                  )}
                  {onAdd && (
                    <button
                      onClick={() => onAdd(p)}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full font-semibold"
                      style={{
                        background: "rgba(255,255,255,0.7)",
                        color: accent,
                      }}
                    >
                      <Plus size={9} /> Pin
                    </button>
                  )}
                </div>
              </div>
              {p.reasoning && (
                <div
                  className="text-[12px] leading-snug"
                  style={{ color: "var(--color-ink)" }}
                >
                  {p.reasoning}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
