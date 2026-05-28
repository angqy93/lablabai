"use client";

import { TrendingUp, TrendingDown, Minus } from "lucide-react";
import type { PeerExposure } from "@/lib/types";

interface Props {
  exposure: PeerExposure;
}

const COLORS: Record<PeerExposure["exposure_type"], string> = {
  beneficiary: "var(--color-bullish)",
  at_risk: "var(--color-bearish)",
  neutral: "var(--color-neutral)",
};

const ICONS: Record<PeerExposure["exposure_type"], React.ReactNode> = {
  beneficiary: <TrendingUp size={10} />,
  at_risk: <TrendingDown size={10} />,
  neutral: <Minus size={10} />,
};

export function PeerExposureBlurb({ exposure }: Props) {
  const color = COLORS[exposure.exposure_type];
  const sev = Math.round((exposure.severity ?? 0) * 100);
  return (
    <div className="flex flex-col gap-1 mt-1">
      <div
        className="inline-flex items-center gap-1 self-start px-1.5 py-0.5 rounded text-[10px] uppercase tracking-wider font-semibold"
        style={{
          background: `${color}1A`,
          color,
        }}
      >
        {ICONS[exposure.exposure_type]}
        {exposure.exposure_type === "at_risk" ? "at risk" : exposure.exposure_type}
        {exposure.severity != null && (
          <span className="opacity-70">· sev {sev}%</span>
        )}
      </div>
      {exposure.blurb && (
        <p
          className="text-[11px] leading-snug"
          style={{ color: "var(--color-ink-muted)" }}
        >
          {exposure.blurb}
        </p>
      )}
    </div>
  );
}
