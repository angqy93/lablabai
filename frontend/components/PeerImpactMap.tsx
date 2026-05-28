"use client";

import { Building2, Users, Truck, Network } from "lucide-react";
import type {
  CompanyMeta,
  EcosystemResponse,
  Quote,
  RelationType,
} from "@/lib/types";
import { VerdictBadge } from "./VerdictBadge";
import { PriceChip } from "./PriceChip";
import { PeerExposureBlurb } from "./PeerExposureBlurb";

interface Props {
  ecosystem: EcosystemResponse;
  quotes: Record<string, Quote>;
  activeCompany: string;
  onSelect: (name: string) => void;
}

const COLUMN_DEFS: Array<{
  type: RelationType;
  label: string;
  icon: React.ReactNode;
}> = [
  { type: "competitor", label: "Competitors", icon: <Building2 size={14} /> },
  { type: "customer", label: "Customers", icon: <Users size={14} /> },
  { type: "supplier", label: "Suppliers", icon: <Truck size={14} /> },
  { type: "adjacent", label: "Adjacent", icon: <Network size={14} /> },
];

function sortPeers(peers: CompanyMeta[]): CompanyMeta[] {
  // G6: peers with exposure go first (by severity desc), then no-exposure
  // peers (alphabetical by name). Within each tier, readacross direction
  // and verdict conviction still influence order as a tie-breaker.
  const order = (d: string | null | undefined) =>
    d === "positive" ? 0 : d === "neutral" ? 1 : d === "negative" ? 2 : 3;
  return [...peers].sort((a, b) => {
    const aHas = !!a.exposure;
    const bHas = !!b.exposure;
    if (aHas !== bHas) return aHas ? -1 : 1;
    if (aHas && bHas) {
      const sevDiff = (b.exposure!.severity ?? 0) - (a.exposure!.severity ?? 0);
      if (sevDiff !== 0) return sevDiff;
    }
    const da = order(a.readacross_direction);
    const db = order(b.readacross_direction);
    if (da !== db) return da - db;
    return (b.verdict_conviction ?? 0) - (a.verdict_conviction ?? 0);
  });
}

export function PeerImpactMap({
  ecosystem,
  quotes,
  activeCompany,
  onSelect,
}: Props) {
  const columns: Record<RelationType, CompanyMeta[]> = {
    competitor: ecosystem.competitors,
    customer: ecosystem.customers,
    supplier: ecosystem.suppliers,
    adjacent: ecosystem.adjacent,
  };

  return (
    <section className="card p-6 mb-6">
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-2">
          <Network size={14} color="var(--color-primary)" />
          <h2
            className="text-[10px] uppercase tracking-widest font-semibold"
            style={{ color: "var(--color-primary)" }}
          >
            Peer impact map · {ecosystem.primary.name}
          </h2>
        </div>
        <span className="text-xs" style={{ color: "var(--color-ink-muted)" }}>
          1-hop peers · how {ecosystem.primary.name}'s signals propagate
        </span>
      </div>

      {/* L4e: responsive — stack on mobile, 2-col on small screens, 4-col on lg. */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {COLUMN_DEFS.map((col) => {
          const peers = sortPeers(columns[col.type]);
          return (
            <div key={col.type}>
              <div
                className="flex items-center gap-1.5 mb-2 text-[10px] uppercase tracking-wider font-semibold"
                style={{ color: "var(--color-ink-muted)" }}
              >
                {col.icon}
                {col.label}
                <span style={{ color: "var(--color-ink-muted)" }}>
                  · {peers.length}
                </span>
              </div>
              {peers.length === 0 ? (
                <div
                  className="text-xs italic"
                  style={{ color: "var(--color-ink-muted)" }}
                >
                  None mapped.
                </div>
              ) : (
                <ul className="flex flex-col gap-2">
                  {peers.map((p) => (
                    <PeerCard
                      key={p.name}
                      peer={p}
                      quote={p.ticker ? quotes[p.ticker] : undefined}
                      active={p.name === activeCompany}
                      onSelect={onSelect}
                      primaryName={ecosystem.primary.name}
                    />
                  ))}
                </ul>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}

interface PeerCardProps {
  peer: CompanyMeta;
  quote: Quote | undefined;
  active: boolean;
  onSelect: (name: string) => void;
  primaryName: string;
}

function PeerCard({ peer, quote, active, onSelect, primaryName }: PeerCardProps) {
  const directionColor =
    peer.readacross_direction === "positive"
      ? "var(--color-bullish)"
      : peer.readacross_direction === "negative"
      ? "var(--color-bearish)"
      : peer.readacross_direction === "neutral"
      ? "var(--color-neutral)"
      : "transparent";

  return (
    <li>
      <button
        onClick={() => onSelect(peer.name)}
        className="w-full text-left rounded-lg p-2.5 flex flex-col gap-1.5 transition hover:-translate-y-0.5"
        style={{
          background: active
            ? "var(--color-primary-soft)"
            : "var(--color-bg-card)",
          border: active
            ? "1px solid var(--color-primary)"
            : "1px solid var(--color-border-soft)",
        }}
        title={
          peer.readacross_direction
            ? `Read-across to ${primaryName}: ${peer.readacross_direction}`
            : undefined
        }
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <span
              className="inline-block w-1.5 h-1.5 rounded-full shrink-0"
              style={{ background: directionColor }}
            />
            <span
              className="text-xs font-bold tabular-nums shrink-0"
              style={{ color: "var(--color-primary)" }}
            >
              {peer.ticker || "—"}
            </span>
          </div>
          {peer.verdict ? (
            <VerdictBadge
              verdict={peer.verdict}
              conviction={peer.verdict_conviction}
              size="sm"
            />
          ) : null}
        </div>
        <span
          className="text-sm truncate"
          style={{ color: "var(--color-ink)" }}
        >
          {peer.name}
        </span>
        {/* G6: ecosystem reason — "why this peer is in this bucket". */}
        {peer.reason && (
          <p
            className="text-[11px] leading-snug"
            style={{ color: "var(--color-ink-muted)" }}
          >
            {peer.reason}
          </p>
        )}
        {/* G6: per-peer propagation blurb — only when present. */}
        {peer.exposure && <PeerExposureBlurb exposure={peer.exposure} />}
        {quote ? (
          <PriceChip quote={quote} size="sm" />
        ) : (
          <span
            className="text-[10px]"
            style={{ color: "var(--color-ink-muted)" }}
          >
            {peer.has_data ? "no quote" : "no data"}
          </span>
        )}
      </button>
    </li>
  );
}
