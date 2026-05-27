import type { Verdict } from "@/lib/types";

interface Props {
  verdict: Verdict | null | undefined;
  conviction?: number | null;
  size?: "sm" | "md" | "lg";
  /** Render with light-on-dark colours, suitable for the Master Brief band. */
  onDark?: boolean;
}

const VERDICT_STYLE: Record<
  Verdict,
  { fg: string; bg: string; bgDark: string; label: string }
> = {
  BUY: {
    fg: "var(--color-bullish)",
    bg: "var(--color-bullish-bg)",
    bgDark: "rgba(15,143,115,0.30)",
    label: "Buy",
  },
  ACCUMULATE: {
    fg: "var(--color-bullish)",
    bg: "var(--color-bullish-bg)",
    bgDark: "rgba(15,143,115,0.22)",
    label: "Accumulate",
  },
  HOLD: {
    fg: "var(--color-ink)",
    bg: "var(--color-bg-card-alt)",
    bgDark: "rgba(255,255,255,0.18)",
    label: "Hold",
  },
  REDUCE: {
    fg: "var(--color-bearish)",
    bg: "var(--color-bearish-bg)",
    bgDark: "rgba(192,57,43,0.25)",
    label: "Reduce",
  },
  AVOID: {
    fg: "var(--color-bearish)",
    bg: "var(--color-bearish-bg)",
    bgDark: "rgba(192,57,43,0.35)",
    label: "Avoid",
  },
};

const SIZE_STYLE: Record<string, { padding: string; fontSize: string; barH: string }> = {
  sm: { padding: "0.15rem 0.5rem", fontSize: "0.625rem", barH: "2px" },
  md: { padding: "0.25rem 0.7rem", fontSize: "0.75rem", barH: "3px" },
  lg: { padding: "0.35rem 0.9rem", fontSize: "0.875rem", barH: "4px" },
};

export function VerdictBadge({
  verdict,
  conviction,
  size = "md",
  onDark = false,
}: Props) {
  if (!verdict) return null;
  const style = VERDICT_STYLE[verdict];
  const sz = SIZE_STYLE[size];
  const conv = Math.max(0, Math.min(1, conviction ?? 0));
  const convPct = Math.round(conv * 100);

  return (
    <span
      className="inline-flex flex-col items-stretch leading-none"
      style={{ minWidth: size === "sm" ? "44px" : "60px" }}
    >
      <span
        className="inline-flex items-center justify-center font-semibold uppercase tracking-wider rounded-full"
        style={{
          color: onDark ? "#fff" : style.fg,
          background: onDark ? style.bgDark : style.bg,
          padding: sz.padding,
          fontSize: sz.fontSize,
        }}
        title={`Conviction ${convPct}%`}
      >
        {style.label}
      </span>
      {conviction != null && (
        <span
          className="mt-1 rounded-full overflow-hidden"
          style={{
            background: onDark
              ? "rgba(255,255,255,0.15)"
              : "var(--color-border-soft)",
            height: sz.barH,
          }}
        >
          <span
            className="block h-full"
            style={{
              width: `${convPct}%`,
              background: onDark ? "rgba(255,255,255,0.85)" : style.fg,
            }}
          />
        </span>
      )}
    </span>
  );
}
