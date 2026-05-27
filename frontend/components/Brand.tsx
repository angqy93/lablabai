import { Sparkles } from "lucide-react";

export function Brand({ className = "" }: { className?: string }) {
  return (
    <div className={`flex items-center gap-2 ${className}`}>
      <span
        className="inline-flex items-center justify-center w-7 h-7 rounded-lg"
        style={{ background: "var(--color-primary)" }}
      >
        <Sparkles size={16} color="#FFFFFF" />
      </span>
      <div className="leading-tight">
        <div className="text-sm font-semibold" style={{ color: "var(--color-primary)" }}>
          MarketLens AI
        </div>
        <div className="text-[10px] uppercase tracking-wider" style={{ color: "var(--color-ink-muted)" }}>
          Precision Intelligence
        </div>
      </div>
    </div>
  );
}
