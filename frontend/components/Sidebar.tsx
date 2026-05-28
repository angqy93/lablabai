"use client";

import { Sparkles, Building2, Users, Truck, Network } from "lucide-react";
import type { CompanyMeta, Quote, RelationType } from "@/lib/types";
import { Brand } from "./Brand";
import { VerdictBadge } from "./VerdictBadge";
import { PriceChip } from "./PriceChip";

interface SidebarGroup {
  type: RelationType;
  label: string;
  icon: React.ReactNode;
  companies: CompanyMeta[];
}

interface Props {
  primary: CompanyMeta;
  groups: SidebarGroup[];
  activeCompany: string;
  onSelect: (name: string) => void;
  quotes?: Record<string, Quote>;
}

export function Sidebar({ primary, groups, activeCompany, onSelect, quotes = {} }: Props) {
  return (
    <aside
      className="flex flex-col gap-1 h-screen sticky top-0 px-3 py-5 border-r"
      style={{
        width: "240px",
        background: "var(--color-bg-app)",
        borderColor: "var(--color-border-soft)",
      }}
    >
      <div className="px-2 mb-4">
        <Brand />
      </div>

      <div className="flex-1 overflow-y-auto pr-1 sidebar-scroll">
        <div className="sidebar-section-title">Primary</div>
        <button
          onClick={() => onSelect(primary.name)}
          className={`nav-item ${activeCompany === primary.name ? "nav-item-active" : ""}`}
        >
          <Sparkles size={15} />
          <span className="flex-1 min-w-0 text-left">
            <span className="block truncate">{primary.name}</span>
            {primary.ticker && quotes[primary.ticker] ? (
              <PriceChip quote={quotes[primary.ticker]} size="sm" />
            ) : null}
          </span>
          {primary.verdict ? (
            <VerdictBadge
              verdict={primary.verdict}
              conviction={primary.verdict_conviction}
              size="sm"
            />
          ) : null}
        </button>

        {groups.map((g) => (
          g.companies.length === 0 ? null : (
            <div key={g.type}>
              <div className="sidebar-section-title">{g.label}</div>
              {g.companies.map((c) => (
                <button
                  key={c.name}
                  onClick={() => onSelect(c.name)}
                  className={`nav-item ${activeCompany === c.name ? "nav-item-active" : ""}`}
                  title={
                    c.readacross_direction === "positive"
                      ? `Bullish read-across for ${primary.name}`
                      : c.readacross_direction === "negative"
                      ? `Bearish read-across for ${primary.name}`
                      : c.readacross_direction === "neutral"
                      ? `Neutral read-across for ${primary.name}`
                      : undefined
                  }
                >
                  {g.icon}
                  <span className="flex-1 min-w-0 text-left">
                    <span className="block truncate">{c.name}</span>
                    {c.ticker && quotes[c.ticker] ? (
                      <PriceChip quote={quotes[c.ticker]} size="sm" />
                    ) : null}
                  </span>
                  {c.verdict ? (
                    <VerdictBadge
                      verdict={c.verdict}
                      conviction={c.verdict_conviction}
                      size="sm"
                    />
                  ) : c.readacross_direction ? (
                    <span
                      className="inline-block w-1.5 h-1.5 rounded-full shrink-0"
                      style={{
                        background:
                          c.readacross_direction === "positive"
                            ? "var(--color-bullish)"
                            : c.readacross_direction === "negative"
                            ? "var(--color-bearish)"
                            : "var(--color-neutral)",
                      }}
                    />
                  ) : null}
                </button>
              ))}
            </div>
          )
        ))}
      </div>

      <div className="px-2 pt-4">
        <button
          className="btn-primary w-full flex items-center justify-center gap-2"
          disabled
          title="Cache-only mode in v0"
        >
          <Sparkles size={14} /> AI Scrape Toggle
        </button>
      </div>
    </aside>
  );
}

export const SIDEBAR_ICONS = {
  competitor: <Building2 size={15} />,
  customer:   <Users size={15} />,
  supplier:   <Truck size={15} />,
  adjacent:   <Network size={15} />,
};
