"use client";

/**
 * L4a: skeleton that mirrors MasterBrief's 4-column layout, shown while the
 * brief endpoint is in flight (2-5s on cold load). The placeholder reuses the
 * same dark-teal gradient + 4-column grid as the real component so the user
 * sees the band materialise into content rather than appear out of nowhere.
 */
export function MasterBriefSkeleton() {
  return (
    <section
      className="rounded-2xl border overflow-hidden mb-6"
      style={{
        background:
          "linear-gradient(180deg, var(--color-primary) 0%, color-mix(in srgb, var(--color-primary) 92%, black) 100%)",
        borderColor: "var(--color-primary)",
        color: "#fff",
      }}
      aria-busy="true"
      aria-label="Loading Master Brief"
    >
      <div className="px-6 py-4 flex items-center justify-between gap-6">
        <div className="flex items-center gap-3 flex-1 min-w-0">
          <span
            className="inline-flex items-center justify-center w-8 h-8 rounded-full shrink-0"
            style={{ background: "rgba(255,255,255,0.18)" }}
          />
          <div className="flex flex-col min-w-0 w-full gap-1.5">
            <div
              className="h-2 w-24 rounded-full animate-pulse"
              style={{ background: "rgba(255,255,255,0.18)" }}
            />
            <div
              className="h-3.5 w-2/3 rounded-full animate-pulse"
              style={{ background: "rgba(255,255,255,0.28)" }}
            />
          </div>
        </div>
        <div className="flex items-center gap-3 shrink-0">
          <div
            className="h-6 w-20 rounded-full animate-pulse"
            style={{ background: "rgba(255,255,255,0.18)" }}
          />
          <div
            className="h-6 w-16 rounded-full animate-pulse"
            style={{ background: "rgba(255,255,255,0.16)" }}
          />
        </div>
      </div>
      <div style={{ background: "rgba(0,0,0,0.10)" }}>
        <div className="px-6 pb-6 pt-4 grid gap-6 grid-cols-1 md:grid-cols-2 lg:grid-cols-4">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="flex flex-col gap-2.5">
              <div
                className="h-2 w-20 rounded-full animate-pulse"
                style={{ background: "rgba(255,255,255,0.20)" }}
              />
              <div
                className="h-3 w-full rounded-full animate-pulse"
                style={{ background: "rgba(255,255,255,0.16)" }}
              />
              <div
                className="h-3 w-5/6 rounded-full animate-pulse"
                style={{ background: "rgba(255,255,255,0.14)" }}
              />
              <div
                className="h-3 w-3/4 rounded-full animate-pulse"
                style={{ background: "rgba(255,255,255,0.12)" }}
              />
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
