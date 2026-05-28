"use client";

import { useEffect, useRef, useState } from "react";
import { ExternalLink, FileText } from "lucide-react";

import { api } from "@/lib/api";
import type { EvidenceRecord } from "@/lib/types";

interface Props {
  /**
   * Pre-resolved evidence records (preferred). When provided, the chip skips
   * the API round trip.
   */
  evidence?: EvidenceRecord[];
  /**
   * Lazy mode: chip resolves evidence on first open via /api/evidence.
   * Required when `evidence` is not provided.
   */
  scanId?: number | null;
  signalIds?: string[];
  label?: string;
}

export function EvidenceChip({
  evidence,
  scanId,
  signalIds,
  label,
}: Props) {
  const [open, setOpen] = useState(false);
  const [resolved, setResolved] = useState<EvidenceRecord[] | null>(
    evidence ?? null
  );
  const [loading, setLoading] = useState(false);
  const popRef = useRef<HTMLDivElement | null>(null);

  const count = resolved?.length ?? signalIds?.length ?? 0;

  useEffect(() => {
    if (!open) return;
    function onDocClick(e: MouseEvent) {
      if (!popRef.current) return;
      if (!popRef.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [open]);

  async function ensureLoaded() {
    if (resolved || loading) return;
    if (!scanId || !signalIds || signalIds.length === 0) return;
    setLoading(true);
    try {
      const recs = await Promise.all(
        signalIds.map((sid) =>
          api.evidence(scanId, sid).catch(() => null as EvidenceRecord | null)
        )
      );
      setResolved(recs.filter((r): r is EvidenceRecord => r !== null));
    } finally {
      setLoading(false);
    }
  }

  if (count === 0 && !signalIds?.length) return null;

  return (
    <span className="relative inline-block" ref={popRef}>
      <button
        onClick={(e) => {
          e.stopPropagation();
          setOpen((o) => !o);
          ensureLoaded();
        }}
        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider transition"
        style={{
          background: "var(--color-bg-card-alt)",
          color: "var(--color-primary)",
          border: "1px solid var(--color-border-soft)",
        }}
        title="Show evidence"
      >
        <FileText size={10} />
        {label || `Sources (${count})`}
      </button>
      {open ? (
        <div
          className="absolute z-30 mt-2 right-0 w-[420px] max-h-[400px] overflow-auto rounded-lg p-3"
          style={{
            background: "var(--color-bg-card)",
            border: "1px solid var(--color-border-soft)",
            boxShadow: "0 10px 30px rgba(15,31,28,0.15)",
            color: "var(--color-ink)",
          }}
        >
          {loading ? (
            <div className="text-xs italic" style={{ color: "var(--color-ink-muted)" }}>
              Loading evidence…
            </div>
          ) : !resolved || resolved.length === 0 ? (
            <div className="text-xs italic" style={{ color: "var(--color-ink-muted)" }}>
              No evidence found.
            </div>
          ) : (
            <ul className="flex flex-col gap-3">
              {resolved.map((rec) => (
                <li
                  key={rec.signal_id}
                  className="pb-2"
                  style={{ borderBottom: "1px solid var(--color-border-soft)" }}
                >
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <span
                      className="text-[10px] uppercase tracking-wider"
                      style={{ color: "var(--color-ink-muted)" }}
                    >
                      {rec.company}
                      {rec.lens_id ? ` · ${rec.lens_id}` : ""}
                    </span>
                    <span
                      className="text-[10px] uppercase tracking-wider font-semibold"
                      style={{
                        color:
                          rec.direction === "positive"
                            ? "var(--color-bullish)"
                            : rec.direction === "negative"
                            ? "var(--color-bearish)"
                            : "var(--color-neutral)",
                      }}
                    >
                      {rec.direction}
                    </span>
                  </div>
                  <div
                    className="text-sm mb-1"
                    style={{ color: "var(--color-ink)" }}
                  >
                    {rec.headline}
                  </div>
                  {rec.source_urls.length > 0 ? (
                    <ul className="flex flex-col gap-0.5 mb-1">
                      {rec.source_urls.slice(0, 4).map((u) => (
                        <li key={u}>
                          <a
                            href={u}
                            target="_blank"
                            rel="noreferrer"
                            className="text-xs hover:underline inline-flex items-center gap-1"
                            style={{ color: "var(--color-primary)" }}
                          >
                            <ExternalLink size={10} />
                            {prettyUrl(u)}
                          </a>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  {rec.related_news.length > 0 ? (
                    <div>
                      <div
                        className="text-[10px] uppercase tracking-wider mb-1"
                        style={{ color: "var(--color-ink-muted)" }}
                      >
                        Related coverage
                      </div>
                      <ul className="flex flex-col gap-0.5">
                        {rec.related_news.slice(0, 3).map((n) => (
                          <li key={n.url}>
                            <a
                              href={n.url}
                              target="_blank"
                              rel="noreferrer"
                              className="text-xs hover:underline"
                              style={{ color: "var(--color-ink)" }}
                            >
                              <span
                                className="font-semibold uppercase tracking-wider text-[9px] mr-1"
                                style={{ color: "var(--color-ink-muted)" }}
                              >
                                {n.source}
                              </span>
                              {n.headline}
                            </a>
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : null}
    </span>
  );
}

function prettyUrl(u: string): string {
  try {
    const url = new URL(u);
    const host = url.hostname.replace(/^www\./, "");
    return host + (url.pathname && url.pathname !== "/" ? url.pathname.slice(0, 40) : "");
  } catch {
    return u.slice(0, 50);
  }
}
