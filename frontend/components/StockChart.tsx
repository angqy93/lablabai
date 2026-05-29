"use client";

import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type {
  OHLCBar,
  Quote,
  SignalFirstSeenItem,
} from "@/lib/types";

interface Props {
  ticker: string;
  quote: Quote | undefined;
  markers: SignalFirstSeenItem[];
}

// L4b: width is now derived from the wrapping <div>'s observed width
// (ResizeObserver). Height + paddings stay constant so the chart's
// vertical proportions are predictable across viewports.
const H = 200;
const PAD_L = 48;
const PAD_R = 16;
const PAD_T = 16;
const PAD_B = 28;
const MIN_W = 320; // fall back to a sensible minimum before SSR/measure

function directionColor(d: string): string {
  if (d === "positive") return "var(--color-bullish)";
  if (d === "negative") return "var(--color-bearish)";
  return "var(--color-neutral)";
}

function fmtDate(iso: string): string {
  const d = new Date(iso);
  return `${d.toLocaleString("en-US", { month: "short" })} ${d.getDate()}`;
}

export function StockChart({ ticker, quote, markers }: Props) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const [hoverBarIdx, setHoverBarIdx] = useState<number | null>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const [W, setW] = useState<number>(820);

  // L4b: observe wrapper width so the chart fits the available space
  // instead of relying on a hard-coded 820 viewBox.
  useLayoutEffect(() => {
    if (typeof window === "undefined" || !wrapRef.current) return;
    const initial = Math.max(MIN_W, wrapRef.current.clientWidth || MIN_W);
    setW(initial);
  }, []);

  useEffect(() => {
    if (typeof ResizeObserver === "undefined") return;
    if (!wrapRef.current) return;
    const el = wrapRef.current;
    const obs = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect.width;
      if (w && Math.abs(w - W) > 1) {
        setW(Math.max(MIN_W, Math.round(w)));
      }
    });
    obs.observe(el);
    return () => obs.disconnect();
  }, [W]);

  const bars: OHLCBar[] = useMemo(
    () => (quote?.ohlc_30d || []).filter((b) => b.close !== null),
    [quote]
  );

  if (!quote || bars.length < 2) {
    return (
      <section className="card p-6 mb-6" ref={wrapRef}>
        <div className="flex items-center justify-between mb-2">
          <h2
            className="text-[10px] uppercase tracking-widest font-semibold"
            style={{ color: "var(--color-primary)" }}
          >
            30-day price · {ticker}
          </h2>
          <span
            className="text-xs"
            style={{ color: "var(--color-ink-muted)" }}
          >
            Awaiting price data
          </span>
        </div>
        <div
          className="h-[180px] flex items-center justify-center text-sm italic"
          style={{ color: "var(--color-ink-muted)" }}
        >
          No price history available.
        </div>
      </section>
    );
  }

  const closes = bars.map((b) => b.close as number);
  const lows = bars.map((b) => (b.low ?? b.close) as number);
  const highs = bars.map((b) => (b.high ?? b.close) as number);
  const yMin = Math.min(...lows);
  const yMax = Math.max(...highs);
  const yRange = yMax - yMin || 1;

  const xStep = (W - PAD_L - PAD_R) / (bars.length - 1);
  const x = (i: number) => PAD_L + i * xStep;
  const y = (v: number) =>
    PAD_T + ((yMax - v) / yRange) * (H - PAD_T - PAD_B);

  const path = closes
    .map((v, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(v).toFixed(1)}`)
    .join(" ");

  // Map each bar's date (YYYY-MM-DD) to its index for marker placement.
  const dateIdx = new Map<string, number>();
  bars.forEach((b, i) => dateIdx.set(b.date.slice(0, 10), i));

  // Group markers by snapped index so multiple signals on one day stack.
  const markerByIdx = new Map<number, SignalFirstSeenItem[]>();
  for (const m of markers) {
    if (!m.first_seen_at) continue;
    const day = m.first_seen_at.slice(0, 10);
    let idx = dateIdx.get(day);
    if (idx === undefined) {
      // Snap to the closest bar date.
      const ts = Date.parse(day);
      let best = -1;
      let bestDiff = Infinity;
      bars.forEach((b, i) => {
        const diff = Math.abs(Date.parse(b.date) - ts);
        if (diff < bestDiff) {
          bestDiff = diff;
          best = i;
        }
      });
      if (best === -1) continue;
      idx = best;
    }
    if (!markerByIdx.has(idx)) markerByIdx.set(idx, []);
    markerByIdx.get(idx)!.push(m);
  }

  const first = closes[0];
  const last = closes[closes.length - 1];
  const lineColor =
    last >= first ? "var(--color-bullish)" : "var(--color-bearish)";

  const yTicks = [yMax, (yMax + yMin) / 2, yMin];

  return (
    <section
      className="card p-6 mb-6"
      ref={wrapRef}
    >
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <h2
            className="text-[10px] uppercase tracking-widest font-semibold"
            style={{ color: "var(--color-primary)" }}
          >
            30-day price · {ticker}
          </h2>
          <span
            className="text-xs tabular-nums"
            style={{ color: "var(--color-ink-muted)" }}
          >
            ${first.toFixed(2)} → ${last.toFixed(2)}
            <span
              className="ml-2"
              style={{ color: lineColor }}
            >
              {(((last - first) / first) * 100).toFixed(2)}%
            </span>
          </span>
        </div>
        <span
          className="text-xs"
          style={{ color: "var(--color-ink-muted)" }}
        >
          Markers = signal first-seen
        </span>
      </div>
      <svg
        width="100%"
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="xMidYMid meet"
        style={{ overflow: "visible" }}
      >
        {/* Y-axis gridlines */}
        {yTicks.map((v) => (
          <g key={v}>
            <line
              x1={PAD_L}
              x2={W - PAD_R}
              y1={y(v)}
              y2={y(v)}
              stroke="var(--color-border-soft)"
              strokeDasharray="2 3"
            />
            <text
              x={PAD_L - 8}
              y={y(v) + 4}
              textAnchor="end"
              fontSize="10"
              fill="var(--color-ink-muted)"
            >
              ${v.toFixed(0)}
            </text>
          </g>
        ))}

        {/* X-axis date labels (first, mid, last) */}
        {[0, Math.floor(bars.length / 2), bars.length - 1].map((i) => (
          <text
            key={i}
            x={x(i)}
            y={H - 8}
            textAnchor="middle"
            fontSize="10"
            fill="var(--color-ink-muted)"
          >
            {fmtDate(bars[i].date)}
          </text>
        ))}

        {/* Price polyline */}
        <path
          d={path}
          fill="none"
          stroke={lineColor}
          strokeWidth={1.75}
          strokeLinejoin="round"
        />

        {/* Price hover crosshair */}
        {hoverBarIdx !== null && (
          <>
            <line
              x1={x(hoverBarIdx)}
              x2={x(hoverBarIdx)}
              y1={PAD_T}
              y2={H - PAD_B}
              stroke="var(--color-ink-muted)"
              strokeDasharray="3 3"
              strokeWidth={1}
              pointerEvents="none"
            />
            <circle
              cx={x(hoverBarIdx)}
              cy={y(closes[hoverBarIdx])}
              r={3}
              fill="var(--color-ink)"
              pointerEvents="none"
            />
            {(() => {
              const tooltipW = 108;
              const tooltipH = 18;
              const rawTx = x(hoverBarIdx) - tooltipW / 2;
              const tx = Math.max(PAD_L, Math.min(W - PAD_R - tooltipW, rawTx));
              const ty = PAD_T - tooltipH - 4;
              const label = `${fmtDate(bars[hoverBarIdx].date)}  $${closes[hoverBarIdx].toFixed(2)}`;
              return (
                <>
                  <rect
                    x={tx} y={ty} width={tooltipW} height={tooltipH}
                    rx={3}
                    fill="var(--color-bg-card)"
                    stroke="var(--color-border-soft)"
                    strokeWidth={1}
                    pointerEvents="none"
                  />
                  <text
                    x={tx + tooltipW / 2}
                    y={ty + tooltipH - 5}
                    textAnchor="middle"
                    fontSize="10"
                    fill="var(--color-ink)"
                    pointerEvents="none"
                  >
                    {label}
                  </text>
                </>
              );
            })()}
          </>
        )}

        {/* Transparent rect captures mouse movement over the chart area */}
        <rect
          x={PAD_L}
          y={PAD_T}
          width={W - PAD_L - PAD_R}
          height={H - PAD_T - PAD_B}
          fill="transparent"
          style={{ cursor: "crosshair" }}
          onMouseMove={(e) => {
            const svgEl = (e.currentTarget as SVGElement).closest("svg")!;
            const rect = svgEl.getBoundingClientRect();
            const scaleX = W / rect.width;
            const mouseX = (e.clientX - rect.left) * scaleX;
            const rawIdx = (mouseX - PAD_L) / xStep;
            const idx = Math.max(0, Math.min(bars.length - 1, Math.round(rawIdx)));
            setHoverBarIdx(idx);
          }}
          onMouseLeave={() => setHoverBarIdx(null)}
        />

        {/* Markers */}
        {Array.from(markerByIdx.entries()).map(([i, sigs]) => {
          const tooltipText = sigs
            .map((s) => `${s.direction.toUpperCase()}: ${s.headline}`)
            .join("\n");
          // Use the dominant direction for color (majority vote).
          const counts: Record<string, number> = {};
          for (const s of sigs) {
            counts[s.direction] = (counts[s.direction] || 0) + 1;
          }
          const dom = Object.entries(counts).sort(
            (a, b) => b[1] - a[1]
          )[0][0];
          return (
            <g
              key={i}
              onMouseEnter={() => setHoverIdx(i)}
              onMouseLeave={() => setHoverIdx(null)}
              style={{ cursor: "pointer" }}
            >
              <line
                x1={x(i)}
                x2={x(i)}
                y1={PAD_T}
                y2={H - PAD_B}
                stroke={directionColor(dom)}
                strokeOpacity="0.15"
                strokeWidth={hoverIdx === i ? 6 : 2}
              />
              <circle
                cx={x(i)}
                cy={y(closes[i])}
                r={sigs.length > 1 ? 5 : 4}
                fill={directionColor(dom)}
                stroke="#fff"
                strokeWidth={1.5}
              >
                <title>{tooltipText}</title>
              </circle>
              {sigs.length > 1 ? (
                <text
                  x={x(i)}
                  y={y(closes[i]) + 3}
                  textAnchor="middle"
                  fontSize="8"
                  fontWeight="700"
                  fill="#fff"
                >
                  {sigs.length}
                </text>
              ) : null}
            </g>
          );
        })}
      </svg>
    </section>
  );
}
