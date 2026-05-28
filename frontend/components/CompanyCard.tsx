import type { CompanyMeta } from "@/lib/types";
import { formatLastScan } from "@/lib/format";

interface Props {
  company: CompanyMeta;
  onSelect: (name: string) => void;
}

export function CompanyCard({ company, onSelect }: Props) {
  const has = !!company.has_data;
  return (
    <button
      onClick={() => onSelect(company.name)}
      className="card text-left p-5 hover:-translate-y-0.5 transition-transform"
      style={{ minHeight: "120px" }}
    >
      <div className="flex items-start justify-between gap-3 mb-3">
        <div>
          <div className="text-base font-semibold" style={{ color: "var(--color-ink)" }}>
            {company.name}
          </div>
          {company.ticker ? (
            <div
              className="text-xs font-medium mt-0.5"
              style={{ color: "var(--color-ink-muted)" }}
            >
              {company.ticker}
            </div>
          ) : null}
        </div>
        <span
          className={`chip ${has ? "chip-bullish" : "chip-neutral"}`}
          title={has ? "Scan data available" : "No scan data yet"}
        >
          {has ? "Data ready" : "No data"}
        </span>
      </div>
      {company.sector ? (
        <div className="mb-3">
          <span
            className="chip"
            style={{
              background: "var(--color-bg-card-alt)",
              color: "var(--color-primary)",
            }}
          >
            {company.sector}
          </span>
        </div>
      ) : null}
      <div className="flex items-center justify-between text-xs">
        <span style={{ color: "var(--color-ink-muted)" }}>
          {has ? `${company.signal_count ?? 0} signals` : "Awaiting scan"}
        </span>
        <span style={{ color: "var(--color-ink-muted)" }}>
          {formatLastScan(company.last_scan_at)}
        </span>
      </div>
    </button>
  );
}
