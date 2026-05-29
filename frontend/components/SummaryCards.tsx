import {
  Rocket,
  AlertTriangle,
  FileText,
  ExternalLink,
} from "lucide-react";
import type { SummaryCard, SummaryResponse, TopNewsItem } from "@/lib/types";
import { isNarrativeCard } from "@/lib/types";
import { DirectionChip } from "./DirectionChip";

interface Props {
  data: SummaryResponse;
}

function bulletText(b: string | { text: string; source_urls: string[] }) {
  return typeof b === "string" ? b : b.text;
}
function bulletUrls(b: string | { text: string; source_urls: string[] }) {
  return typeof b === "string" ? [] : b.source_urls || [];
}

export function SummaryCards({ data }: Props) {
  const topNews = data.top_news?.filter((n) => n.headline && n.url) ?? [];
  const bullets = (data.news_summary || []).filter(
    (s) => bulletText(s).length > 0
  );
  const showTopNews = topNews.length > 0;

  return (
    <div className="grid grid-cols-12 gap-5">
      {/* News Summary — left card */}
      <div className="card p-6 col-span-12 md:col-span-12 lg:col-span-6 flex flex-col">
        <div
          className="flex items-center gap-2 mb-4"
          style={{ color: "var(--color-ink)" }}
        >
          <FileText size={18} />
          <h2 className="text-base font-semibold">News Summary</h2>
        </div>

        {showTopNews ? (
          /* Top 5 actual articles from news/analyst lens */
          <ul className="flex flex-col divide-y" style={{ borderColor: "var(--color-border-soft)" }}>
            {topNews.map((item, i) => (
              <li key={i} className="py-2 first:pt-0 last:pb-0 flex items-start gap-2">
                <div className="flex-1 min-w-0">
                  <a
                    href={item.url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-sm leading-snug hover:underline block"
                    style={{ color: "var(--color-ink)" }}
                  >
                    {item.headline}
                  </a>
                  <div className="flex items-center gap-2 mt-0.5">
                    <span className="text-[11px]" style={{ color: "var(--color-ink-muted)" }}>
                      {item.source}
                    </span>
                    {item.age_label && (
                      <span className="text-[11px]" style={{ color: "var(--color-ink-muted)" }}>
                        · {item.age_label}
                      </span>
                    )}
                  </div>
                </div>
                <div className="shrink-0 mt-0.5">
                  <DirectionChip direction={item.direction} />
                </div>
              </li>
            ))}
          </ul>
        ) : bullets.length === 0 ? (
          <p className="text-sm" style={{ color: "var(--color-ink-muted)" }}>
            No signals extracted yet for this company.
          </p>
        ) : (
          /* Fallback: signal headline bullets */
          <ul className="space-y-3 text-sm" style={{ color: "var(--color-ink)" }}>
            {bullets.map((b, i) => {
              const text = bulletText(b);
              const urls = bulletUrls(b);
              return (
                <li key={i} className="flex gap-2">
                  <span
                    className="mt-2 inline-block w-1.5 h-1.5 rounded-full shrink-0"
                    style={{ background: "var(--color-primary)" }}
                  />
                  <span className="leading-relaxed flex-1">
                    {text}
                    {urls.length > 0 && (
                      <span className="ml-2 inline-flex items-center gap-1">
                        {urls.slice(0, 2).map((u, j) => (
                          <a
                            key={j}
                            href={u}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center"
                            style={{ color: "var(--color-primary)" }}
                            title={u}
                          >
                            <ExternalLink size={11} />
                          </a>
                        ))}
                      </span>
                    )}
                  </span>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      <NarrativeCard
        kind="opportunity"
        card={data.opportunity}
        icon={<Rocket size={22} color="var(--color-bullish)" />}
        iconBg="rgba(15, 143, 115, 0.15)"
        title="Investment Opportunity"
        titleColor="var(--color-ink)"
        bgClass="card-alt"
        emptyText="No bullish signal surfaced yet."
      />

      <NarrativeCard
        kind="risk"
        card={data.risk}
        icon={<AlertTriangle size={22} color="var(--color-bearish)" />}
        iconBg="rgba(192, 57, 43, 0.13)"
        title="Identified Risk"
        titleColor="var(--color-bearish)"
        bgClass="card-risk"
        emptyText="No bearish signal surfaced yet."
      />
    </div>
  );
}

interface NarrativeCardProps {
  kind: "opportunity" | "risk";
  card: SummaryCard | null;
  icon: React.ReactNode;
  iconBg: string;
  title: string;
  titleColor: string;
  bgClass: string;
  emptyText: string;
}

function NarrativeCard({
  kind,
  card,
  icon,
  iconBg,
  title,
  titleColor,
  bgClass,
  emptyText,
}: NarrativeCardProps) {
  return (
    <div className={`${bgClass} p-6 col-span-12 md:col-span-6 lg:col-span-3 flex flex-col`}>
      <div className="flex items-center gap-3 mb-3">
        <span
          className="inline-flex items-center justify-center w-10 h-10 rounded-full shrink-0"
          style={{ background: iconBg }}
        >
          {icon}
        </span>
        <div
          className="text-sm font-semibold"
          style={{ color: titleColor }}
        >
          {title}
        </div>
      </div>

      {!card ? (
        <div className="text-xs" style={{ color: "var(--color-ink-muted)" }}>
          {emptyText}
        </div>
      ) : isNarrativeCard(card) ? (
        <>
          <div
            className="text-sm font-semibold leading-snug mb-2"
            style={{
              color:
                kind === "opportunity"
                  ? "var(--color-primary)"
                  : "var(--color-bearish)",
            }}
          >
            {card.hook}
          </div>
          <div
            className="text-xs leading-relaxed mb-3"
            style={{ color: "var(--color-ink)" }}
          >
            {card.narrative}
          </div>
          {card.why_it_matters && (
            <div
              className="text-[11px] italic leading-relaxed mb-3"
              style={{ color: "var(--color-ink-muted)" }}
            >
              {card.why_it_matters}
            </div>
          )}
          {card.source_urls.length > 0 && (
            <div className="mt-auto pt-2 flex flex-wrap gap-1">
              {card.source_urls.slice(0, 3).map((u, i) => {
                let host = u;
                try {
                  host = new URL(u).host.replace(/^www\./, "");
                } catch {}
                return (
                  <a
                    key={i}
                    href={u}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 text-[10px] px-2 py-1 rounded-full"
                    style={{
                      background: "rgba(15, 31, 28, 0.06)",
                      color: "var(--color-ink-muted)",
                    }}
                    title={u}
                  >
                    <ExternalLink size={9} />
                    {host}
                  </a>
                );
              })}
            </div>
          )}
        </>
      ) : (
        <>
          <div
            className="text-sm font-medium mb-2"
            style={{
              color:
                kind === "opportunity"
                  ? "var(--color-primary)"
                  : "var(--color-ink)",
            }}
          >
            {card.title}
          </div>
          <div
            className="text-xs leading-relaxed"
            style={{ color: "var(--color-ink-muted)" }}
          >
            {card.headline}
          </div>
          <div
            className="mt-2 text-[10px] uppercase tracking-wider"
            style={{ color: "var(--color-ink-muted)" }}
          >
            {(card.upside_label || card.severity_label) ?? ""}
          </div>
        </>
      )}
    </div>
  );
}
