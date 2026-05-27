import { ExternalLink } from "lucide-react";
import type { SentimentResponse } from "@/lib/types";

interface Props {
  data: SentimentResponse;
}

export function SentimentPulse({ data }: Props) {
  const max = Math.max(1, ...data.volume_30d.map((v) => v.count));
  const total = data.tone.bullish + data.tone.bearish + data.tone.neutral;
  const pct = (n: number) => (total === 0 ? 0 : (n / total) * 100);

  return (
    <div className="grid grid-cols-12 gap-6">
      {/* Volume sparkline */}
      <div className="col-span-7">
        <div
          className="text-xs uppercase tracking-wider font-semibold mb-3"
          style={{ color: "var(--color-ink-muted)" }}
        >
          Social volume · 30 days · {data.total_social_items} posts
        </div>
        <div className="flex items-end gap-1 h-24">
          {data.volume_30d.map((v) => {
            const h = (v.count / max) * 100;
            return (
              <div
                key={v.date}
                className="flex-1 rounded-sm transition-all"
                style={{
                  height: `${h}%`,
                  minHeight: v.count > 0 ? "2px" : "0px",
                  background:
                    v.count > 0
                      ? "var(--color-primary)"
                      : "var(--color-border-soft)",
                  opacity: v.count > 0 ? 0.85 : 0.4,
                }}
                title={`${v.date}: ${v.count} posts`}
              />
            );
          })}
        </div>
        <div className="flex justify-between text-[10px] mt-1.5" style={{ color: "var(--color-ink-muted)" }}>
          <span>30 days ago</span>
          <span>Today</span>
        </div>
      </div>

      {/* Tone */}
      <div className="col-span-5">
        <div
          className="text-xs uppercase tracking-wider font-semibold mb-3"
          style={{ color: "var(--color-ink-muted)" }}
        >
          Tone breakdown
        </div>
        <div
          className="flex h-3 rounded-full overflow-hidden mb-3"
          style={{ background: "var(--color-border-soft)" }}
        >
          <div
            style={{ width: `${pct(data.tone.bullish)}%`, background: "var(--color-bullish)" }}
            title={`Bullish: ${data.tone.bullish}`}
          />
          <div
            style={{ width: `${pct(data.tone.bearish)}%`, background: "var(--color-bearish)" }}
            title={`Bearish: ${data.tone.bearish}`}
          />
          <div
            style={{ width: `${pct(data.tone.neutral)}%`, background: "var(--color-neutral)" }}
            title={`Neutral: ${data.tone.neutral}`}
          />
        </div>
        <div className="grid grid-cols-3 gap-2 text-center">
          <ToneCell label="Bullish" count={data.tone.bullish} color="var(--color-bullish)" pct={pct(data.tone.bullish)} />
          <ToneCell label="Bearish" count={data.tone.bearish} color="var(--color-bearish)" pct={pct(data.tone.bearish)} />
          <ToneCell label="Neutral" count={data.tone.neutral} color="var(--color-neutral)" pct={pct(data.tone.neutral)} />
        </div>
      </div>

      {/* Viral threads */}
      <div className="col-span-12 mt-2">
        <div
          className="text-xs uppercase tracking-wider font-semibold mb-3"
          style={{ color: "var(--color-ink-muted)" }}
        >
          Top discussions
        </div>
        {data.viral_threads.length === 0 ? (
          <div className="text-sm" style={{ color: "var(--color-ink-muted)" }}>
            No viral threads in the social feeds.
          </div>
        ) : (
          <ul className="flex flex-col gap-2">
            {data.viral_threads.map((t, i) => (
              <li key={i}>
                <a
                  href={t.url}
                  target="_blank"
                  rel="noreferrer"
                  className="flex items-center justify-between gap-3 px-3 py-2 rounded-lg hover:bg-black/[0.03] transition"
                  style={{ border: "1px solid var(--color-border-soft)" }}
                >
                  <span className="flex items-center gap-3 min-w-0">
                    <span
                      className="text-[10px] uppercase tracking-wider font-semibold w-16 truncate"
                      style={{ color: "var(--color-ink-muted)" }}
                    >
                      {t.source}
                    </span>
                    <span
                      className="text-sm truncate"
                      style={{ color: "var(--color-ink)" }}
                    >
                      {t.title}
                    </span>
                  </span>
                  <span className="flex items-center gap-2 shrink-0 text-[10px]" style={{ color: "var(--color-ink-muted)" }}>
                    {t.age_label}
                    <ExternalLink size={12} />
                  </span>
                </a>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function ToneCell({
  label,
  count,
  color,
  pct,
}: {
  label: string;
  count: number;
  color: string;
  pct: number;
}) {
  return (
    <div className="card p-2.5 flex flex-col items-center">
      <span
        className="inline-block w-2 h-2 rounded-full mb-1.5"
        style={{ background: color }}
      />
      <span className="text-base font-semibold" style={{ color: "var(--color-ink)" }}>
        {count}
      </span>
      <span className="text-[10px] uppercase tracking-wider" style={{ color: "var(--color-ink-muted)" }}>
        {label} · {pct.toFixed(0)}%
      </span>
    </div>
  );
}
