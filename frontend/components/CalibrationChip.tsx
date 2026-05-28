"use client";

import { useEffect, useState } from "react";
import { History } from "lucide-react";
import { api } from "@/lib/api";
import type { CalibrationResponse } from "@/lib/types";

interface Props {
  signalId: string | null | undefined;
  /** Compact inline chip (sm) vs expanded block (md). */
  size?: "sm" | "md";
}

export function CalibrationChip({ signalId, size = "sm" }: Props) {
  const [data, setData] = useState<CalibrationResponse | null>(null);

  useEffect(() => {
    if (!signalId) return;
    let cancelled = false;
    api
      .calibration(signalId)
      .then((r) => !cancelled && setData(r))
      .catch(() => !cancelled && setData(null));
    return () => {
      cancelled = true;
    };
  }, [signalId]);

  if (!signalId) return null;

  if (!data) {
    return (
      <span
        className="inline-flex items-center gap-1 text-[10px] uppercase tracking-wider"
        style={{ color: "var(--color-ink-muted)" }}
      >
        <History size={10} /> Calibrating…
      </span>
    );
  }

  if (data.is_matured && data.avg_return_30d != null) {
    const up = data.avg_return_30d >= 0;
    return (
      <span
        className="inline-flex items-center gap-1 text-[10px] font-semibold tabular-nums px-2 py-0.5 rounded-full"
        style={{
          background: up ? "var(--color-bullish-bg)" : "var(--color-bearish-bg)",
          color: up ? "var(--color-bullish)" : "var(--color-bearish)",
        }}
        title={`${data.matured_count_30d} matured ${data.signal.signal_type ?? ""} signals. Avg ${data.avg_return_30d}% / 30d · ${data.hit_rate_30d != null ? `${Math.round(data.hit_rate_30d * 100)}% hit rate` : ""}`}
      >
        <History size={10} />
        Hist {up ? "+" : ""}{data.avg_return_30d.toFixed(1)}% / 30d
      </span>
    );
  }

  if (data.has_calibration) {
    return (
      <span
        className="inline-flex items-center gap-1 text-[10px] uppercase tracking-wider"
        style={{ color: "var(--color-ink-muted)" }}
        title={`${data.similar_count} past signals of the same type+direction; ${data.tight_count} with keyword overlap. Forward returns not yet matured (need 30 days post first_seen).`}
      >
        <History size={10} />
        {data.similar_count} similar · awaiting maturation
      </span>
    );
  }

  return (
    <span
      className="inline-flex items-center gap-1 text-[10px] uppercase tracking-wider"
      style={{ color: "var(--color-ink-muted)" }}
    >
      <History size={10} /> No history yet
    </span>
  );
}
