"use client";

import { useEffect, useState } from "react";
import { Calendar, ChevronDown } from "lucide-react";

import { api } from "@/lib/api";
import type { ScanCalendarEntry } from "@/lib/types";

interface Props {
  company: string;
  selectedDate: string | null;
  onChange: (date: string | null, scanId: number | null) => void;
}

// J5: Renders a compact "May 28 ▾" button that opens a dropdown of every
// completed scan date for the company. Picking a date calls onChange.
// Picking "Latest" sends nulls so the dashboard reverts to the latest read.
export function DatePicker({ company, selectedDate, onChange }: Props) {
  const [entries, setEntries] = useState<ScanCalendarEntry[]>([]);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!company) return;
    let cancelled = false;
    api
      .scanCalendar(company)
      .then((r) => {
        if (!cancelled) setEntries(r.dates);
      })
      .catch(() => {
        if (!cancelled) setEntries([]);
      });
    return () => {
      cancelled = true;
    };
  }, [company]);

  // Label shows the selected date (e.g. "May 28") or "Latest" when unset.
  const label = (() => {
    const d = selectedDate
      ? entries.find((e) => e.scan_date === selectedDate)
      : entries[0];
    if (!d) return "No scans";
    const parsed = new Date(d.scan_date);
    if (Number.isNaN(parsed.valueOf())) return d.scan_date;
    const opts: Intl.DateTimeFormatOptions = { month: "short", day: "numeric" };
    return parsed.toLocaleDateString(undefined, opts);
  })();

  return (
    <div className="relative">
      <button
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-2 px-3 py-2 rounded-full text-xs"
        style={{
          background: "var(--color-bg-card)",
          border: "1px solid var(--color-border-soft)",
          color: "var(--color-ink)",
        }}
        aria-haspopup="listbox"
        aria-expanded={open}
      >
        <Calendar size={14} />
        <span>{label}</span>
        <ChevronDown size={12} />
      </button>
      {open && (
        <div
          className="absolute right-0 mt-2 z-50 min-w-[160px] rounded-lg shadow-lg"
          style={{
            background: "var(--color-bg-card)",
            border: "1px solid var(--color-border-soft)",
          }}
        >
          <button
            onClick={() => {
              setOpen(false);
              onChange(null, null);
            }}
            className="w-full text-left px-3 py-2 text-xs hover:opacity-80"
            style={{ color: "var(--color-ink)" }}
          >
            Latest
          </button>
          <div
            className="h-px"
            style={{ background: "var(--color-border-soft)" }}
          />
          <ul className="max-h-64 overflow-y-auto">
            {entries.map((e) => {
              const parsed = new Date(e.scan_date);
              const human = Number.isNaN(parsed.valueOf())
                ? e.scan_date
                : parsed.toLocaleDateString(undefined, {
                    weekday: "short",
                    month: "short",
                    day: "numeric",
                  });
              return (
                <li key={e.scan_id}>
                  <button
                    onClick={() => {
                      setOpen(false);
                      onChange(e.scan_date, e.scan_id);
                    }}
                    className="w-full text-left px-3 py-2 text-xs hover:opacity-80"
                    style={{
                      color:
                        selectedDate === e.scan_date
                          ? "var(--color-primary)"
                          : "var(--color-ink)",
                    }}
                  >
                    {human}
                    <span
                      className="ml-2 text-[10px]"
                      style={{ color: "var(--color-ink-muted)" }}
                    >
                      #{e.scan_id}
                    </span>
                  </button>
                </li>
              );
            })}
            {entries.length === 0 && (
              <li
                className="px-3 py-2 text-xs"
                style={{ color: "var(--color-ink-muted)" }}
              >
                No completed scans
              </li>
            )}
          </ul>
        </div>
      )}
    </div>
  );
}
