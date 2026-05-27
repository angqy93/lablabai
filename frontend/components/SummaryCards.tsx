import { Rocket, AlertTriangle, FileText, ArrowRight } from "lucide-react";
import type { SummaryResponse } from "@/lib/types";

interface Props {
  data: SummaryResponse;
}

export function SummaryCards({ data }: Props) {
  const bullets = data.news_summary.filter((s) => s && s.length > 0);

  return (
    <div className="grid grid-cols-12 gap-5">
      {/* News Summary — 2 columns wide */}
      <div className="card p-6 col-span-6 flex flex-col">
        <div className="flex items-center gap-2 mb-4" style={{ color: "var(--color-ink)" }}>
          <FileText size={18} />
          <h2 className="text-base font-semibold">News Summary</h2>
        </div>
        {bullets.length === 0 ? (
          <p className="text-sm" style={{ color: "var(--color-ink-muted)" }}>
            No signals extracted yet for this company.
          </p>
        ) : (
          <ul className="space-y-3 text-sm" style={{ color: "var(--color-ink)" }}>
            {bullets.map((b, i) => (
              <li key={i} className="flex gap-2">
                <span
                  className="mt-2 inline-block w-1.5 h-1.5 rounded-full shrink-0"
                  style={{ background: "var(--color-primary)" }}
                />
                <span className="leading-relaxed">{b}</span>
              </li>
            ))}
          </ul>
        )}
        <div className="mt-auto pt-5 flex justify-end">
          <ArrowRight size={18} color="var(--color-primary)" />
        </div>
      </div>

      {/* Opportunity — 1 column */}
      <div className="card-alt p-6 col-span-3 flex flex-col items-center text-center">
        <span
          className="inline-flex items-center justify-center w-12 h-12 rounded-full mb-3"
          style={{ background: "rgba(15, 143, 115, 0.15)" }}
        >
          <Rocket size={22} color="var(--color-bullish)" />
        </span>
        <div className="text-base font-semibold mb-1" style={{ color: "var(--color-ink)" }}>
          Investment Opportunity
        </div>
        {data.opportunity ? (
          <>
            <div className="text-sm font-medium mb-2" style={{ color: "var(--color-primary)" }}>
              {data.opportunity.title}
            </div>
            <div className="text-xs leading-relaxed" style={{ color: "var(--color-ink-muted)" }}>
              {data.opportunity.headline}
            </div>
            <div
              className="mt-2 text-[10px] uppercase tracking-wider"
              style={{ color: "var(--color-ink-muted)" }}
            >
              {data.opportunity.upside_label}
            </div>
          </>
        ) : (
          <div className="text-xs" style={{ color: "var(--color-ink-muted)" }}>
            No bullish signal surfaced yet.
          </div>
        )}
      </div>

      {/* Risk — 1 column */}
      <div className="card-risk p-6 col-span-3 flex flex-col items-center text-center">
        <span
          className="inline-flex items-center justify-center w-12 h-12 rounded-full mb-3"
          style={{ background: "rgba(192, 57, 43, 0.13)" }}
        >
          <AlertTriangle size={22} color="var(--color-bearish)" />
        </span>
        <div className="text-base font-semibold mb-1" style={{ color: "var(--color-bearish)" }}>
          Identified Risk
        </div>
        {data.risk ? (
          <>
            <div className="text-sm font-medium mb-2" style={{ color: "var(--color-ink)" }}>
              {data.risk.title}
            </div>
            <div className="text-xs leading-relaxed" style={{ color: "var(--color-ink-muted)" }}>
              {data.risk.headline}
            </div>
            <div
              className="mt-2 text-[10px] uppercase tracking-wider"
              style={{ color: "var(--color-ink-muted)" }}
            >
              {data.risk.severity_label}
            </div>
          </>
        ) : (
          <div className="text-xs" style={{ color: "var(--color-ink-muted)" }}>
            No bearish signal surfaced yet.
          </div>
        )}
      </div>
    </div>
  );
}
