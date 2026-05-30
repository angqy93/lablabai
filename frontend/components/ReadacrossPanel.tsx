import { Sparkle, ArrowUpRight, ArrowDownRight, Minus } from "lucide-react";
import type { ReadacrossResponse, ExposureType } from "@/lib/types";
import { EvidenceChip } from "./EvidenceChip";
import { getLensDisplay } from "@/lib/lens-config";

interface Props {
  data: ReadacrossResponse;
}

const TYPE_STYLE: Record<
  ExposureType,
  { label: string; chipClass: string; icon: React.ReactNode; lead: string }
> = {
  beneficiary: {
    label: "Beneficiary",
    chipClass: "chip chip-bullish",
    icon: <ArrowUpRight size={14} />,
    lead: "Bullish for",
  },
  at_risk: {
    label: "At Risk",
    chipClass: "chip chip-bearish",
    icon: <ArrowDownRight size={14} />,
    lead: "Bearish for",
  },
  neutral: {
    label: "Neutral",
    chipClass: "chip chip-neutral",
    icon: <Minus size={14} />,
    lead: "Neutral on",
  },
};

export function ReadacrossPanel({ data }: Props) {
  const relation = data.peer.relation_type
    ? data.peer.relation_type.charAt(0).toUpperCase() + data.peer.relation_type.slice(1)
    : "Ecosystem peer";

  if (!data.has_exposure) {
    return (
      <div className="card p-6">
        <div className="flex items-center gap-2 mb-2" style={{ color: "var(--color-ink-muted)" }}>
          <Sparkle size={14} />
          <span className="text-xs uppercase tracking-wider font-semibold">
            Read-across to {data.primary.name}
          </span>
        </div>
        <div className="text-sm" style={{ color: "var(--color-ink-muted)" }}>
          No cross-company exposure synthesized yet for {data.peer.name}. The
          coordinator hasn't reasoned about this peer's impact on{" "}
          {data.primary.name} in the latest scan.
        </div>
      </div>
    );
  }

  const style = TYPE_STYLE[data.exposure_type as ExposureType] ?? TYPE_STYLE.neutral;
  const severityPct = Math.round((data.severity ?? 0) * 100);

  return (
    <div className="card p-6">
      <div className="flex items-center justify-between gap-3 mb-4">
        <div className="flex items-center gap-2" style={{ color: "var(--color-ink-muted)" }}>
          <Sparkle size={14} />
          <span className="text-xs uppercase tracking-wider font-semibold">
            Read-across to {data.primary.name} · {relation}
          </span>
        </div>
        <div className="flex items-center gap-2">
          <span className={style.chipClass}>
            <span className="flex items-center gap-1">
              {style.icon}
              {style.label}
            </span>
          </span>
          <span className="text-xs" style={{ color: "var(--color-ink-muted)" }}>
            Severity {severityPct}%
          </span>
        </div>
      </div>

      <div className="mb-4">
        <div className="text-xs mb-1" style={{ color: "var(--color-ink-muted)" }}>
          {style.lead} {data.primary.name}
        </div>
        <p
          className="text-base leading-relaxed"
          style={{ color: "var(--color-ink)" }}
        >
          {data.reasoning}
        </p>
      </div>

      <div
        className="h-1.5 rounded-full overflow-hidden mb-5"
        style={{ background: "var(--color-border-soft)" }}
      >
        <div
          className="h-full transition-all"
          style={{
            width: `${severityPct}%`,
            background:
              data.exposure_type === "beneficiary"
                ? "var(--color-bullish)"
                : data.exposure_type === "at_risk"
                ? "var(--color-bearish)"
                : "var(--color-neutral)",
          }}
        />
      </div>

      {data.supporting_signals.filter((s) => s.headline || s.signal_id).length > 0 && (
        <div>
          <div
            className="text-xs uppercase tracking-wider font-semibold mb-2"
            style={{ color: "var(--color-ink-muted)" }}
          >
            Supporting signals
          </div>
          <ul className="flex flex-col gap-2">
            {data.supporting_signals.filter((s) => s.headline || s.signal_id).map((s, i) => (
              <li
                key={s.signal_id ?? i}
                className="flex items-start gap-3 px-3 py-2 rounded-lg"
                style={{
                  background: s.cited_by_bottleneck
                    ? "var(--color-primary-soft)"
                    : "transparent",
                  border: "1px solid var(--color-border-soft)",
                }}
              >
                {(() => {
                  const lens = getLensDisplay(s.lens_id);
                  return (
                    <span
                      className="text-[10px] uppercase font-semibold mt-0.5 px-1.5 py-0.5 rounded"
                      style={{
                        background: s.lens_id ? `${lens.color}22` : "transparent",
                        color: s.lens_id
                          ? lens.color
                          : "var(--color-ink-muted)",
                        minWidth: "68px",
                      }}
                    >
                      {s.lens_id ? `${lens.icon} ${lens.label}` : "—"}
                    </span>
                  );
                })()}
                <span className="flex-1 flex flex-col gap-1 min-w-0">
                  <span
                    className="text-sm"
                    style={{ color: "var(--color-ink)" }}
                  >
                    {s.headline}
                  </span>
                  {(s as any).evidence?.length > 0
                    ? <EvidenceChip evidence={(s as any).evidence} />
                    : s.signal_id && data.scan_id
                      ? <EvidenceChip scanId={data.scan_id} signalIds={[s.signal_id]} />
                      : null
                  }
                </span>
                {s.confidence != null && (
                  <span
                    className="text-xs"
                    style={{ color: "var(--color-ink-muted)" }}
                  >
                    {(s.confidence * 100).toFixed(0)}%
                  </span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
