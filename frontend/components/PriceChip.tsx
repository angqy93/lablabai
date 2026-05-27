import type { Quote } from "@/lib/types";

interface Props {
  quote: Quote | undefined;
  /** Which timeframe to show as the % change. */
  variant?: "day" | "week" | "month";
  /** "sm" for inline sidebar use, "md" for header. */
  size?: "sm" | "md";
  onDark?: boolean;
}

function fmtPrice(p: number | null | undefined): string {
  if (p == null) return "—";
  if (p >= 1000) return p.toFixed(0);
  if (p >= 10) return p.toFixed(2);
  return p.toFixed(2);
}

function fmtPct(p: number | null | undefined): string {
  if (p == null) return "—";
  const sign = p >= 0 ? "+" : "";
  return `${sign}${p.toFixed(1)}%`;
}

export function PriceChip({ quote, variant = "day", size = "sm", onDark = false }: Props) {
  if (!quote || quote.current == null) {
    return null;
  }
  const pct =
    variant === "week"
      ? quote.week_change_pct
      : variant === "month"
      ? quote.month_change_pct
      : quote.day_change_pct;
  const up = (pct ?? 0) >= 0;
  const color = up ? "var(--color-bullish)" : "var(--color-bearish)";

  if (size === "sm") {
    return (
      <span
        className="inline-flex items-center gap-1 leading-none"
        title={`Day ${fmtPct(quote.day_change_pct)} · Week ${fmtPct(
          quote.week_change_pct
        )} · Month ${fmtPct(quote.month_change_pct)}`}
      >
        <span
          className="text-[10px] font-semibold tabular-nums"
          style={{ color: onDark ? "#fff" : "var(--color-ink)" }}
        >
          ${fmtPrice(quote.current)}
        </span>
        <span className="text-[10px] tabular-nums" style={{ color: onDark ? color : color }}>
          {fmtPct(pct)}
        </span>
      </span>
    );
  }

  return (
    <div className="flex items-baseline gap-2">
      <span className="text-lg font-semibold tabular-nums">
        ${fmtPrice(quote.current)}
      </span>
      <span className="text-xs tabular-nums" style={{ color }}>
        {fmtPct(pct)}
      </span>
    </div>
  );
}
