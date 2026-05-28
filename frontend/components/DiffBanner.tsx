import { TrendingUp, TrendingDown, AlertTriangle, Clock } from "lucide-react";
import type { DiffResponse } from "@/lib/types";

const CHANGE_STYLE: Record<
  string,
  { label: string; bg: string; fg: string }
> = {
  new: {
    label: "NEW",
    bg: "var(--color-bullish-bg)",
    fg: "var(--color-bullish)",
  },
  direction_change: {
    label: "FLIPPED",
    bg: "var(--color-bearish-bg)",
    fg: "var(--color-bearish)",
  },
  confidence_shift: {
    label: "SHIFT",
    bg: "rgba(15, 31, 28, 0.07)",
    fg: "var(--color-ink)",
  },
  disappeared: {
    label: "GONE",
    bg: "rgba(15, 31, 28, 0.07)",
    fg: "var(--color-ink-muted)",
  },
};

interface Props {
  data: DiffResponse;
}

export function DiffBanner({ data }: Props) {
  if (!data.has_diff) {
    return (
      <div
        className="card flex items-center gap-3 px-5 py-3 mb-4 text-sm"
        style={{ background: "var(--color-bg-card-alt)" }}
      >
        <Clock size={14} color="var(--color-primary)" />
        <span style={{ color: "var(--color-ink-muted)" }}>
          {data.reason ||
            `Only one scan exists for ${data.company_name}. Once a second scan completes, the diff will appear here.`}
        </span>
      </div>
    );
  }

  const verdictFlipped =
    data.verdict_change &&
    data.verdict_change.prev !== data.verdict_change.new;

  const dirChanges = data.signal_changes.filter(
    (c) => c.change_type === "direction_change"
  );
  const newAdded = data.signal_changes.filter((c) => c.change_type === "new");
  const shifts = data.signal_changes.filter(
    (c) => c.change_type === "confidence_shift"
  );
  const gone = data.signal_changes.filter((c) => c.change_type === "disappeared");

  return (
    <section className="card p-5 mb-4">
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <span
            className="text-[10px] uppercase tracking-widest font-semibold"
            style={{ color: "var(--color-primary)" }}
          >
            What changed
          </span>
          <span className="text-xs" style={{ color: "var(--color-ink-muted)" }}>
            scan #{data.from_scan} → #{data.to_scan}
          </span>
        </div>
        {verdictFlipped && data.verdict_change ? (
          <div className="flex items-center gap-2 text-sm font-semibold">
            <span style={{ color: "var(--color-ink-muted)" }}>
              {data.verdict_change.prev}
            </span>
            <span style={{ color: "var(--color-primary)" }}>→</span>
            <span
              style={{
                color:
                  data.verdict_change.new === "BUY" ||
                  data.verdict_change.new === "ACCUMULATE"
                    ? "var(--color-bullish)"
                    : data.verdict_change.new === "REDUCE" ||
                      data.verdict_change.new === "AVOID"
                    ? "var(--color-bearish)"
                    : "var(--color-ink)",
              }}
            >
              {data.verdict_change.new}
            </span>
          </div>
        ) : null}
      </div>

      <div className="grid grid-cols-4 gap-3 mb-4">
        <CountTile label="Flipped" count={dirChanges.length} icon={<AlertTriangle size={14} />} accent="var(--color-bearish)" />
        <CountTile label="New" count={newAdded.length} icon={<TrendingUp size={14} />} accent="var(--color-bullish)" />
        <CountTile label="Shifted" count={shifts.length} icon={<TrendingUp size={14} />} accent="var(--color-ink)" />
        <CountTile label="Gone" count={gone.length} icon={<TrendingDown size={14} />} accent="var(--color-ink-muted)" />
      </div>

      {data.signal_changes.length === 0 ? (
        <div className="text-xs" style={{ color: "var(--color-ink-muted)" }}>
          No material signal changes between these two scans.
        </div>
      ) : (
        <ul className="flex flex-col gap-1.5">
          {data.signal_changes.slice(0, 6).map((c, i) => {
            const style = CHANGE_STYLE[c.change_type] || CHANGE_STYLE.confidence_shift;
            return (
              <li
                key={i}
                className="flex items-center gap-3 text-sm"
                style={{ color: "var(--color-ink)" }}
              >
                <span
                  className="text-[10px] uppercase tracking-wider font-semibold px-1.5 py-0.5 rounded shrink-0"
                  style={{ background: style.bg, color: style.fg, minWidth: "60px", textAlign: "center" }}
                >
                  {style.label}
                </span>
                <span className="flex-1 truncate">{c.headline || "—"}</span>
                {c.delta_confidence != null ? (
                  <span
                    className="text-xs tabular-nums shrink-0"
                    style={{
                      color:
                        c.delta_confidence > 0
                          ? "var(--color-bullish)"
                          : c.delta_confidence < 0
                          ? "var(--color-bearish)"
                          : "var(--color-ink-muted)",
                    }}
                  >
                    {c.delta_confidence > 0 ? "+" : ""}
                    {(c.delta_confidence * 100).toFixed(0)}%
                  </span>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function CountTile({
  label,
  count,
  icon,
  accent,
}: {
  label: string;
  count: number;
  icon: React.ReactNode;
  accent: string;
}) {
  return (
    <div
      className="rounded-lg flex items-center gap-2 px-3 py-2"
      style={{ background: "rgba(15, 31, 28, 0.04)" }}
    >
      <span style={{ color: accent }}>{icon}</span>
      <span className="text-sm font-semibold tabular-nums">{count}</span>
      <span className="text-xs" style={{ color: "var(--color-ink-muted)" }}>
        {label}
      </span>
    </div>
  );
}
