import {
  Calendar,
  ChartLine,
  Gavel,
  Rocket,
  Mic2,
  FileText,
  ExternalLink,
} from "lucide-react";
import type { CatalystItem, CatalystsResponse } from "@/lib/types";

const KIND_STYLE: Record<
  string,
  { label: string; icon: React.ReactNode; color: string }
> = {
  earnings: { label: "Earnings", icon: <ChartLine size={12} />, color: "var(--color-primary)" },
  regulator: { label: "Regulator", icon: <Gavel size={12} />, color: "var(--color-bearish)" },
  product: { label: "Product", icon: <Rocket size={12} />, color: "var(--color-bullish)" },
  investor_day: { label: "Investor", icon: <Mic2 size={12} />, color: "var(--color-primary)" },
  filing: { label: "Filing", icon: <FileText size={12} />, color: "var(--color-ink-muted)" },
};

interface Props {
  data: CatalystsResponse;
}

function fmtDate(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function CatalystStrip({ data }: Props) {
  if (data.count === 0) {
    return (
      <section
        className="card flex items-center gap-3 px-5 py-3 mb-4"
        style={{ background: "var(--color-bg-card)" }}
      >
        <Calendar size={14} color="var(--color-ink-muted)" />
        <span className="text-sm" style={{ color: "var(--color-ink-muted)" }}>
          No catalysts scheduled in the next {data.window_days} days for{" "}
          {data.company_name}.
        </span>
      </section>
    );
  }

  return (
    <section className="card p-5 mb-4">
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <Calendar size={14} color="var(--color-primary)" />
          <span
            className="text-[10px] uppercase tracking-widest font-semibold"
            style={{ color: "var(--color-primary)" }}
          >
            Catalyst calendar
          </span>
          <span className="text-xs" style={{ color: "var(--color-ink-muted)" }}>
            next {data.window_days} days · {data.count} event
            {data.count === 1 ? "" : "s"}
          </span>
        </div>
      </div>

      <ul className="flex items-stretch gap-3 overflow-x-auto pb-1">
        {data.catalysts.map((c) => (
          <CatalystCard key={c.id} item={c} />
        ))}
      </ul>
    </section>
  );
}

function CatalystCard({ item }: { item: CatalystItem }) {
  const style = KIND_STYLE[item.kind] || KIND_STYLE.filing;
  const inWeek = item.days_out <= 7;
  return (
    <li
      className="rounded-lg flex flex-col gap-1 p-3 shrink-0"
      style={{
        background: inWeek
          ? "var(--color-primary-soft)"
          : "rgba(15, 31, 28, 0.04)",
        border: "1px solid var(--color-border-soft)",
        minWidth: "220px",
        maxWidth: "260px",
      }}
    >
      <div className="flex items-center justify-between text-[10px] uppercase tracking-wider">
        <span
          className="inline-flex items-center gap-1 font-semibold"
          style={{ color: style.color }}
        >
          {style.icon}
          {style.label}
        </span>
        <span style={{ color: "var(--color-ink-muted)" }}>
          {fmtDate(item.event_date)} · D-{item.days_out}
        </span>
      </div>
      <div
        className="text-xs leading-snug"
        style={{ color: "var(--color-ink)" }}
      >
        {item.summary}
      </div>
      <div className="flex items-center justify-between mt-auto pt-1">
        {item.confidence != null && (
          <div className="flex items-center gap-1.5">
            <div
              style={{
                width: 40,
                height: 4,
                borderRadius: 2,
                background: "var(--color-border-soft)",
                overflow: "hidden",
              }}
            >
              <div
                style={{
                  width: `${(item.confidence * 100).toFixed(0)}%`,
                  height: "100%",
                  borderRadius: 2,
                  background:
                    item.confidence >= 0.75
                      ? "var(--color-bullish)"
                      : item.confidence >= 0.5
                      ? "#F59E0B"
                      : "var(--color-bearish)",
                }}
              />
            </div>
            <span
              className="text-[10px] tabular-nums"
              style={{ color: "var(--color-ink-muted)" }}
            >
              {(item.confidence * 100).toFixed(0)}%
            </span>
          </div>
        )}
        {item.source_url && (
          <a
            href={item.source_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-[10px]"
            style={{ color: "var(--color-primary)" }}
          >
            source <ExternalLink size={9} />
          </a>
        )}
      </div>
    </li>
  );
}
