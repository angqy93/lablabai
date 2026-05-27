"use client";

import { Sparkles, Building2, Users, Truck, Network } from "lucide-react";
import type { CompanyMeta, RelationType } from "@/lib/types";
import { Brand } from "./Brand";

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
}

export function Sidebar({ primary, groups, activeCompany, onSelect }: Props) {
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

      <div className="flex-1 overflow-y-auto pr-1">
        <div className="sidebar-section-title">Primary</div>
        <button
          onClick={() => onSelect(primary.name)}
          className={`nav-item ${activeCompany === primary.name ? "nav-item-active" : ""}`}
        >
          <Sparkles size={15} />
          <span className="truncate">{primary.name}</span>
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
                >
                  {g.icon}
                  <span className="truncate">{c.name}</span>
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
