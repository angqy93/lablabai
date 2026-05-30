"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ExternalLink, FileText } from "lucide-react";

import { api } from "@/lib/api";
import type { EvidenceRecord } from "@/lib/types";
import { getLensDisplay } from "@/lib/lens-config";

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

const PANEL_WIDTH = 420;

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
  // Fixed-position coordinates for the portaled panel. Rendering into
  // document.body escapes any ancestor `overflow-hidden` (e.g. the
  // MasterBrief card) that would otherwise clip an absolutely-positioned
  // popover.
  const [pos, setPos] = useState<{ top: number; left: number; width: number } | null>(
    null
  );
  const btnRef = useRef<HTMLButtonElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);

  const count = resolved?.length ?? signalIds?.length ?? 0;

  function computePos() {
    const btn = btnRef.current;
    if (!btn) return;
    const r = btn.getBoundingClientRect();
    const vw = window.innerWidth;
    const width = Math.min(PANEL_WIDTH, vw - 16);
    // Drop the panel straight down from the button, left-aligned to it so it
    // stays visually attached under "Sources". Flip to right-aligned only if
    // that would overflow the right edge; clamp into the viewport last.
    let left = r.left;
    if (left + width > vw - 8) left = r.right - width;
    if (left + width > vw - 8) left = vw - 8 - width;
    if (left < 8) left = 8;
    setPos({ top: r.bottom + 8, left, width });
  }

  // Eagerly prefetch evidence on mount so clicking "Sources" is instant.
  useEffect(() => {
    if (!resolved && !loading && scanId && signalIds?.length) {
      ensureLoaded();
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // While open: reposition on scroll/resize and close on outside click.
  useEffect(() => {
    if (!open) return;
    function onDocClick(e: MouseEvent) {
      const t = e.target as Node;
      if (btnRef.current?.contains(t)) return;
      if (panelRef.current?.contains(t)) return;
      setOpen(false);
    }
    function onReflow() {
      computePos();
    }
    document.addEventListener("mousedown", onDocClick);
    // capture=true so we catch scrolls on any nested scroll container.
    window.addEventListener("scroll", onReflow, true);
    window.addEventListener("resize", onReflow);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      window.removeEventListener("scroll", onReflow, true);
      window.removeEventListener("resize", onReflow);
    };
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

  const panel =
    open && pos && typeof document !== "undefined"
      ? createPortal(
          <div
            ref={panelRef}
            className="fixed z-50 max-h-[400px] overflow-auto rounded-lg p-3"
            style={{
              top: pos.top,
              left: pos.left,
              width: pos.width,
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
                        className="text-[10px] uppercase tracking-wider truncate"
                        style={{ color: "var(--color-ink-muted)" }}
                      >
                        {rec.company}
                        {rec.lens_id ? (() => {
                          const lens = getLensDisplay(rec.lens_id);
                          return (
                            <span
                              className="ml-1.5 px-1 py-0.5 rounded uppercase tracking-wider"
                              style={{ background: `${lens.color}22`, color: lens.color, fontSize: "9px" }}
                            >
                              {lens.icon} {lens.label}
                            </span>
                          );
                        })() : null}
                      </span>
                      <span
                        className="text-[10px] uppercase tracking-wider font-semibold shrink-0"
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
                      className="text-sm mb-1 break-words"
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
                              className="text-xs hover:underline inline-flex items-center gap-1 break-all"
                              style={{ color: "var(--color-primary)" }}
                            >
                              <ExternalLink size={10} className="shrink-0" />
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
                                className="text-xs hover:underline break-words"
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
          </div>,
          document.body
        )
      : null;

  return (
    <span className="relative inline-block">
      <button
        ref={btnRef}
        onClick={(e) => {
          e.stopPropagation();
          if (open) {
            setOpen(false);
            return;
          }
          computePos();
          ensureLoaded();
          setOpen(true);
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
      {panel}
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
