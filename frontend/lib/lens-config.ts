// R7 (v0.10.2): shared lens display config and legacy-lens normalisation.
// Mirrors backend LEGACY_LENS_MAP so signals persisted under the old
// 9-lens taxonomy render under the new 5-lens buckets without DB rewrite.

export type CanonicalLensId =
  | "social"
  | "news"
  | "industry"
  | "fundamentals"
  | "context";

export interface LensDisplay {
  id: CanonicalLensId;
  label: string;
  icon: string;
  color: string;
  description: string;
}

export const LENS_CONFIG: Record<CanonicalLensId, LensDisplay> = {
  social: {
    id: "social",
    label: "Social",
    icon: "💬",
    color: "#8B5CF6",
    description: "Reddit & X sentiment",
  },
  news: {
    id: "news",
    label: "News",
    icon: "📰",
    color: "#3B82F6",
    description: "Analyst ratings & press",
  },
  industry: {
    id: "industry",
    label: "Industry",
    icon: "🏭",
    color: "#F59E0B",
    description: "Production & competition",
  },
  fundamentals: {
    id: "fundamentals",
    label: "Fundamentals",
    icon: "📊",
    color: "#10B981",
    description: "Earnings & filings",
  },
  context: {
    id: "context",
    label: "Context",
    icon: "🌍",
    color: "#EF4444",
    description: "Policy & workforce",
  },
};

// Legacy 9-lens ids → canonical 5-lens id. Identity for new ids so the
// helper is safe to call on any value.
export const LEGACY_LENS_DISPLAY: Record<string, CanonicalLensId> = {
  social: "social",
  sentiment: "news",
  insider: "news",
  news: "news",
  technical: "industry",
  pricing: "industry",
  competitive: "industry",
  industry: "industry",
  financial: "fundamentals",
  fundamentals: "fundamentals",
  macro: "context",
  workforce: "context",
  context: "context",
};

const FALLBACK: { label: string; icon: string; color: string } = {
  label: "Other",
  icon: "🔍",
  color: "#6B7280",
};

export function getLensDisplay(
  lensId: string | null | undefined
): { label: string; icon: string; color: string } {
  if (!lensId) return FALLBACK;
  const canonical = LEGACY_LENS_DISPLAY[lensId.toLowerCase()];
  if (canonical) return LENS_CONFIG[canonical];
  return FALLBACK;
}

export const LENS_OPTIONS: LensDisplay[] = [
  LENS_CONFIG.social,
  LENS_CONFIG.news,
  LENS_CONFIG.industry,
  LENS_CONFIG.fundamentals,
  LENS_CONFIG.context,
];
