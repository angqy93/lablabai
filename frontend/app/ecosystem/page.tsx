"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, ArrowRight, Plus, RefreshCcw } from "lucide-react";

import { api } from "@/lib/api";
import { getEcosystemSelection, setEcosystemSelection } from "@/lib/storage";
import type {
  CompanyMeta,
  CustomCompany,
  EcosystemResponse,
  RelationType,
  StoredEcosystemSelection,
} from "@/lib/types";
import { Brand } from "@/components/Brand";
import { EmptyState } from "@/components/EmptyState";
import { ScanTrigger } from "@/components/ScanTrigger";

function EcosystemContent() {
  const router = useRouter();
  const sp = useSearchParams();
  const primaryName = sp.get("company") || "";

  const [data, setData] = useState<EcosystemResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [rediscovering, setRediscovering] = useState(false);
  const [selection, setSelection] = useState<StoredEcosystemSelection>(() => ({
    competitors: [],
    customers: [],
    suppliers: [],
    adjacent: [],
    custom: [],
  }));

  useEffect(() => {
    if (!primaryName) {
      router.replace("/");
      return;
    }
    let cancelled = false;
    api
      .ecosystem(primaryName)
      .then((res) => {
        if (cancelled) return;
        setData(res);
        const stored = getEcosystemSelection(primaryName);
        const hasAnyStored =
          stored.competitors.length +
            stored.customers.length +
            stored.suppliers.length +
            stored.adjacent.length +
            stored.custom.length >
          0;
        if (hasAnyStored) {
          setSelection(stored);
        } else {
          setSelection({
            competitors: res.competitors.map((c) => c.name),
            customers: res.customers.map((c) => c.name),
            suppliers: res.suppliers.map((c) => c.name),
            adjacent: res.adjacent.map((c) => c.name),
            custom: stored.custom,
          });
        }
      })
      .catch((e) => {
        if (cancelled) return;
        // 404 path: still allow custom-only ecosystem.
        if (String(e).includes("404")) {
          const stored = getEcosystemSelection(primaryName);
          setData({
            primary: { name: primaryName, ticker: null, sector: null, has_data: false },
            competitors: [],
            customers: [],
            suppliers: [],
            adjacent: [],
          });
          setSelection(stored);
        } else {
          setError(String(e));
        }
      })
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [primaryName, router]);

  const totalSelected =
    selection.competitors.length +
    selection.customers.length +
    selection.suppliers.length +
    selection.adjacent.length +
    selection.custom.length;

  // G8 + H9: hydrate selected names back into CompanyMeta-shaped
  // entries that ALSO carry relation_type so ScanTrigger can pass
  // them to the backend (H6 uses this to skip ecosystem_agent).
  const selectedCompanies: (CompanyMeta & { relation_type: RelationType })[] = useMemo(() => {
    if (!data) return [];
    const lookups: Array<[RelationType, CompanyMeta[]]> = [
      ["competitor", data.competitors],
      ["customer", data.customers],
      ["supplier", data.suppliers],
      ["adjacent", data.adjacent],
    ];
    const out: (CompanyMeta & { relation_type: RelationType })[] = [];
    const chosen: Record<RelationType, string[]> = {
      competitor: selection.competitors,
      customer: selection.customers,
      supplier: selection.suppliers,
      adjacent: selection.adjacent,
    };
    for (const [rel, items] of lookups) {
      const names = new Set(chosen[rel]);
      for (const c of items) {
        if (names.has(c.name)) out.push({ ...c, relation_type: rel });
      }
    }
    for (const c of selection.custom) {
      out.push({
        name: c.name,
        ticker: c.ticker ?? null,
        sector: null,
        has_data: false,
        relation_type: c.relation_type,
      });
    }
    return out;
  }, [data, selection]);

  function toggle(group: RelationType, name: string) {
    setSelection((sel) => {
      const key =
        group === "competitor"
          ? "competitors"
          : group === "customer"
          ? "customers"
          : group === "supplier"
          ? "suppliers"
          : "adjacent";
      const arr = new Set(sel[key]);
      if (arr.has(name)) arr.delete(name);
      else arr.add(name);
      return { ...sel, [key]: Array.from(arr) };
    });
  }

  function addCustom(c: CustomCompany) {
    setSelection((sel) => {
      if (sel.custom.some((x) => x.name.toLowerCase() === c.name.toLowerCase())) {
        return sel;
      }
      return { ...sel, custom: [...sel.custom, c] };
    });
  }

  function removeCustom(name: string) {
    setSelection((sel) => ({
      ...sel,
      custom: sel.custom.filter((c) => c.name !== name),
    }));
  }

  function proceed() {
    setEcosystemSelection(primaryName, selection);
    router.push(`/dashboard?company=${encodeURIComponent(primaryName)}`);
  }

  // G7: force ecosystem_agent to re-run; replaces all prior peers + reasons.
  async function rediscover() {
    if (!primaryName || rediscovering) return;
    setRediscovering(true);
    try {
      const fresh = await api.rediscoverEcosystem(primaryName);
      setData(fresh);
    } catch (e) {
      setError(String(e));
    } finally {
      setRediscovering(false);
    }
  }

  if (loading) {
    return (
      <CenteredMessage
        text={`Discovering ${primaryName}'s ecosystem — this can take up to 15 seconds, one time only.`}
      />
    );
  }
  if (error) {
    return (
      <main className="max-w-6xl mx-auto px-8 py-10">
        <EmptyState title="Could not load ecosystem" detail={error} />
      </main>
    );
  }
  if (!data) return null;

  return (
    <main className="max-w-6xl mx-auto px-8 py-10">
      <header className="flex items-center justify-between mb-8">
        <Brand />
        <div className="flex items-center gap-2">
          <button
            onClick={rediscover}
            disabled={rediscovering}
            className="btn-ghost flex items-center gap-2 disabled:opacity-60"
            title="Re-run AI ecosystem discovery — replaces current peers."
          >
            <RefreshCcw
              size={14}
              className={rediscovering ? "animate-spin" : undefined}
            />
            {rediscovering ? "Re-discovering…" : "Re-discover"}
          </button>
          <button
            onClick={() => router.back()}
            className="btn-ghost flex items-center gap-2"
          >
            <ArrowLeft size={14} /> Back
          </button>
        </div>
      </header>

      {data.discovered_now ? (
        <div
          className="mb-6 px-4 py-2 rounded-lg text-sm flex items-center gap-2"
          style={{
            background: "var(--color-primary-soft)",
            color: "var(--color-primary)",
            border: "1px solid var(--color-border-soft)",
          }}
        >
          We just discovered {data.primary.name}'s ecosystem using AI. Edit the
          selection below before continuing.
        </div>
      ) : null}

      <section className="mb-8">
        <div className="text-xs uppercase tracking-wider mb-1" style={{ color: "var(--color-ink-muted)" }}>
          Primary company
        </div>
        <h1 className="text-3xl font-semibold" style={{ color: "var(--color-ink)" }}>
          {data.primary.name}
          {data.primary.ticker ? (
            <span className="ml-3 text-base font-medium" style={{ color: "var(--color-ink-muted)" }}>
              {data.primary.ticker}
            </span>
          ) : null}
        </h1>
        <p className="text-sm mt-2 max-w-2xl" style={{ color: "var(--color-ink-muted)" }}>
          Choose which companies belong to {data.primary.name}'s ecosystem on
          your dashboard. Selections are saved to this browser. You can
          uncheck items or add custom companies before continuing.
        </p>
      </section>

      <section className="grid grid-cols-4 gap-5 mb-8">
        <Column
          title="Competitors"
          relation="competitor"
          items={data.competitors}
          selected={selection.competitors}
          onToggle={toggle}
          customs={selection.custom.filter((c) => c.relation_type === "competitor")}
          onRemoveCustom={removeCustom}
        />
        <Column
          title="Customers"
          relation="customer"
          items={data.customers}
          selected={selection.customers}
          onToggle={toggle}
          customs={selection.custom.filter((c) => c.relation_type === "customer")}
          onRemoveCustom={removeCustom}
        />
        <Column
          title="Suppliers"
          relation="supplier"
          items={data.suppliers}
          selected={selection.suppliers}
          onToggle={toggle}
          customs={selection.custom.filter((c) => c.relation_type === "supplier")}
          onRemoveCustom={removeCustom}
        />
        <Column
          title="Adjacent"
          relation="adjacent"
          items={data.adjacent}
          selected={selection.adjacent}
          onToggle={toggle}
          customs={selection.custom.filter((c) => c.relation_type === "adjacent")}
          onRemoveCustom={removeCustom}
        />
      </section>

      <CustomAddRow onAdd={addCustom} />

      {/* G8: scan trigger panel — intensity, custom keywords, Start scan. */}
      <div className="mt-8">
        <ScanTrigger
          companyName={data.primary.name}
          companyTicker={data.primary.ticker}
          selectedCompanies={selectedCompanies}
        />
      </div>

      <div className="h-24" aria-hidden="true" />
      <div className="sticky bottom-4 mt-8 flex items-center justify-between card px-5 py-3">
        <span className="text-sm" style={{ color: "var(--color-ink-muted)" }}>
          {totalSelected} compan{totalSelected === 1 ? "y" : "ies"} selected
        </span>
        <button
          onClick={proceed}
          disabled={totalSelected === 0}
          className="btn-primary flex items-center gap-2"
        >
          Continue to dashboard <ArrowRight size={14} />
        </button>
      </div>
    </main>
  );
}

interface ColumnProps {
  title: string;
  relation: RelationType;
  items: CompanyMeta[];
  selected: string[];
  onToggle: (group: RelationType, name: string) => void;
  customs: CustomCompany[];
  onRemoveCustom: (name: string) => void;
}

function Column({
  title,
  relation,
  items,
  selected,
  onToggle,
  customs,
  onRemoveCustom,
}: ColumnProps) {
  const all = [...items];
  return (
    <div className="card p-4">
      <div className="text-xs uppercase tracking-wider font-semibold mb-3" style={{ color: "var(--color-ink-muted)" }}>
        {title}
      </div>
      {all.length === 0 && customs.length === 0 ? (
        <div className="text-xs italic" style={{ color: "var(--color-ink-muted)" }}>
          None known. Add a custom entry below.
        </div>
      ) : null}
      <ul className="flex flex-col gap-1">
        {all.map((c) => {
          const checked = selected.includes(c.name);
          return (
            <li key={c.name}>
              <label className="flex items-center gap-2 px-2 py-2 rounded-md cursor-pointer hover:bg-black/[0.03]">
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => onToggle(relation, c.name)}
                  className="accent-current"
                  style={{ accentColor: "var(--color-primary)" }}
                />
                <div className="flex-1">
                  <div className="text-sm" style={{ color: "var(--color-ink)" }}>
                    {c.name}
                  </div>
                  <div className="text-[10px]" style={{ color: "var(--color-ink-muted)" }}>
                    {c.ticker || "—"} · {c.has_data ? "Data ready" : "No data"}
                  </div>
                  {/* G6: ecosystem reason subtitle when populated. */}
                  {c.reason && (
                    <div
                      className="text-[11px] mt-0.5 leading-snug"
                      style={{ color: "var(--color-ink-muted)" }}
                    >
                      {c.reason}
                    </div>
                  )}
                </div>
              </label>
            </li>
          );
        })}
        {customs.map((c) => (
          <li key={c.name} className="px-2 py-2 rounded-md flex items-center gap-2" style={{ background: "var(--color-primary-soft)" }}>
            <div className="flex-1">
              <div className="text-sm" style={{ color: "var(--color-primary)" }}>
                {c.name}
              </div>
              <div className="text-[10px]" style={{ color: "var(--color-ink-muted)" }}>
                Custom · {c.ticker || "—"}
              </div>
            </div>
            <button
              onClick={() => onRemoveCustom(c.name)}
              className="text-xs"
              style={{ color: "var(--color-ink-muted)" }}
              aria-label="Remove custom"
            >
              ×
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function CustomAddRow({ onAdd }: { onAdd: (c: CustomCompany) => void }) {
  const [name, setName] = useState("");
  const [ticker, setTicker] = useState("");
  const [rel, setRel] = useState<RelationType>("competitor");

  function submit() {
    const n = name.trim();
    if (!n) return;
    onAdd({ name: n, ticker: ticker.trim() || null, relation_type: rel });
    setName("");
    setTicker("");
  }

  return (
    <section className="card p-5">
      <div className="mb-3">
        <h2 className="text-base font-semibold" style={{ color: "var(--color-ink)" }}>
          Add a custom related company
        </h2>
        <p className="text-xs mt-1" style={{ color: "var(--color-ink-muted)" }}>
          Saved only on this device. Use this if a relationship is missing from
          the seed map.
        </p>
      </div>
      <div className="flex gap-3 items-center">
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Company name"
          className="flex-1 px-3 py-2 rounded-lg outline-none"
          style={{ border: "1px solid var(--color-border-soft)", color: "var(--color-ink)" }}
        />
        <input
          value={ticker}
          onChange={(e) => setTicker(e.target.value)}
          placeholder="Ticker (optional)"
          className="w-32 px-3 py-2 rounded-lg outline-none"
          style={{ border: "1px solid var(--color-border-soft)", color: "var(--color-ink)" }}
        />
        <select
          value={rel}
          onChange={(e) => setRel(e.target.value as RelationType)}
          className="px-3 py-2 rounded-lg outline-none"
          style={{ border: "1px solid var(--color-border-soft)", color: "var(--color-ink)" }}
        >
          <option value="competitor">Competitor</option>
          <option value="customer">Customer</option>
          <option value="supplier">Supplier</option>
          <option value="adjacent">Adjacent</option>
        </select>
        <button onClick={submit} disabled={!name.trim()} className="btn-primary flex items-center gap-2">
          <Plus size={14} /> Add
        </button>
      </div>
    </section>
  );
}

function CenteredMessage({ text }: { text: string }) {
  return (
    <main className="min-h-screen flex items-center justify-center">
      <div className="text-sm" style={{ color: "var(--color-ink-muted)" }}>
        {text}
      </div>
    </main>
  );
}

export default function EcosystemPage() {
  return (
    <Suspense fallback={<CenteredMessage text="Loading ecosystem…" />}>
      <EcosystemContent />
    </Suspense>
  );
}
