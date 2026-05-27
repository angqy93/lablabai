import { Inbox } from "lucide-react";

interface Props {
  title: string;
  detail?: string;
  cta?: React.ReactNode;
}

export function EmptyState({ title, detail, cta }: Props) {
  return (
    <div className="card p-10 flex flex-col items-center text-center gap-3">
      <span
        className="inline-flex items-center justify-center w-12 h-12 rounded-full"
        style={{ background: "var(--color-primary-soft)" }}
      >
        <Inbox size={22} color="var(--color-primary)" />
      </span>
      <div className="text-base font-semibold" style={{ color: "var(--color-ink)" }}>
        {title}
      </div>
      {detail ? (
        <div className="text-sm max-w-md" style={{ color: "var(--color-ink-muted)" }}>
          {detail}
        </div>
      ) : null}
      {cta}
    </div>
  );
}
