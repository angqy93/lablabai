"use client";

import { useState } from "react";
import { FileDown, SlidersHorizontal } from "lucide-react";
import type { Direction, NewsItem } from "@/lib/types";
import { DirectionChip } from "./DirectionChip";

interface Props {
  companyName: string;
  ticker: string | null;
  items: NewsItem[];
}

export function NewsTable({ companyName, ticker, items }: Props) {
  const [directionFilter, setDirectionFilter] = useState<Direction | "all">("all");
  const filtered =
    directionFilter === "all"
      ? items
      : items.filter((i) => i.direction === directionFilter);

  return (
    <div className="card p-6">
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-base font-semibold flex items-center gap-2">
          <span className="inline-block w-1.5 h-4 rounded-sm" style={{ background: "var(--color-primary)" }} />
          Top {items.length} News: {companyName}
          {ticker ? (
            <span className="font-normal" style={{ color: "var(--color-ink-muted)" }}>
              ({ticker})
            </span>
          ) : null}
        </h2>
        <div className="flex items-center gap-2">
          <button
            className="btn-ghost flex items-center gap-2"
            disabled
            title="PDF export is decorative in v0"
          >
            <FileDown size={14} /> Export PDF
          </button>
          <div className="relative">
            <FilterMenu
              value={directionFilter}
              onChange={(v) => setDirectionFilter(v)}
            />
          </div>
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="py-10 text-center text-sm" style={{ color: "var(--color-ink-muted)" }}>
          No news items match the current filter.
        </div>
      ) : (
        <ul className="flex flex-col">
          {filtered.map((it, idx) => (
            <li
              key={it.id}
              className="grid grid-cols-12 gap-3 items-center py-3"
              style={{
                borderTop: idx === 0 ? "none" : "1px solid var(--color-border-soft)",
              }}
            >
              <div className="col-span-2">
                <div className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--color-ink)" }}>
                  {it.source}
                </div>
                <div className="text-xs" style={{ color: "var(--color-ink-muted)" }}>
                  {it.age_label}
                </div>
              </div>
              <div className="col-span-8">
                <a
                  href={it.url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-sm hover:underline"
                  style={{ color: "var(--color-ink)" }}
                >
                  {it.headline}
                </a>
              </div>
              <div className="col-span-2 flex justify-end">
                <DirectionChip direction={it.direction} />
              </div>
            </li>
          ))}
        </ul>
      )}

      <div className="mt-5 flex justify-center">
        <a
          className="text-sm font-medium hover:underline"
          style={{ color: "var(--color-primary)" }}
          href="#"
        >
          View All Intelligence Reports
        </a>
      </div>
    </div>
  );
}

interface FilterProps {
  value: Direction | "all";
  onChange: (v: Direction | "all") => void;
}

function FilterMenu({ value, onChange }: FilterProps) {
  const [open, setOpen] = useState(false);
  const options: Array<{ value: Direction | "all"; label: string }> = [
    { value: "all", label: "All directions" },
    { value: "positive", label: "Bullish only" },
    { value: "negative", label: "Bearish only" },
    { value: "neutral", label: "Neutral only" },
  ];
  return (
    <>
      <button
        className="btn-ghost flex items-center gap-2"
        onClick={() => setOpen((o) => !o)}
      >
        <SlidersHorizontal size={14} /> Filters
      </button>
      {open ? (
        <div
          className="absolute right-0 mt-2 z-10 card p-2 flex flex-col"
          style={{ minWidth: "180px" }}
        >
          {options.map((o) => (
            <button
              key={o.value}
              onClick={() => {
                onChange(o.value);
                setOpen(false);
              }}
              className={`text-left text-sm px-3 py-2 rounded-lg ${value === o.value ? "nav-item-active" : ""}`}
              style={{ color: "var(--color-ink)" }}
            >
              {o.label}
            </button>
          ))}
        </div>
      ) : null}
    </>
  );
}
