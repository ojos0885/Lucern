"use client";

/**
 * Pure geometric, semantic-token miniature UI previews for the 2-step
 * onboarding intent cards and sample walkthrough cards.
 * Zero hardcoded hex colors, zero feTurbulence, zero external assets.
 */

export function PdfDropMiniPreview() {
  return (
    <div
      aria-hidden="true"
      data-testid="onboarding-preview-pdf"
      className="relative overflow-hidden rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-2.5"
    >
      <div className="grid grid-cols-[1.15fr_0.85fr] gap-2">
        {/* Mini PDF page with semantic highlight bar */}
        <div className="space-y-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] p-2">
          <div className="flex items-center justify-between gap-2">
            <span className="h-1.5 w-14 rounded-full bg-[var(--foreground)] opacity-75" />
            <span className="h-1.5 w-5 rounded-full bg-[var(--muted-foreground)] opacity-40" />
          </div>
          <div className="space-y-1 pt-0.5">
            <div className="h-1.5 w-full rounded-full bg-[var(--muted)]" />
            <div className="flex items-center rounded-[var(--dt-radius-xs)] bg-[var(--warning-surface)] px-1 py-0.5">
              <span className="h-1.5 w-4/5 rounded-full bg-[var(--foreground)] opacity-70" />
            </div>
            <div className="h-1.5 w-5/6 rounded-full bg-[var(--muted)]" />
          </div>
          <div className="mt-1 flex items-center justify-between rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--background)] px-2 py-0.5 font-serif text-xs text-[var(--primary)]">
            <span>{"P(A|B)"}</span>
            <span className="h-1.5 w-7 rounded-full bg-[var(--primary)] opacity-40" />
          </div>
        </div>

        {/* Mini synced study card */}
        <div className="flex flex-col justify-between gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] p-2">
          <div className="space-y-1.5">
            <span className="inline-block h-2 w-10 rounded-full bg-[var(--accent)]" />
            <div className="h-1.5 w-full rounded-full bg-[var(--muted)]" />
            <div className="h-1.5 w-3/4 rounded-full bg-[var(--muted)]" />
          </div>
          <div className="flex items-center justify-between gap-1.5 border-t border-[var(--border)] pt-1.5">
            <span className="h-2 w-2 rounded-full bg-[var(--success)]" />
            <span className="h-3.5 flex-1 rounded-[var(--dt-radius-sm)] bg-[var(--primary)] opacity-90" />
          </div>
        </div>
      </div>
    </div>
  );
}

export function SampleLessonMiniPreview() {
  return (
    <div
      aria-hidden="true"
      data-testid="onboarding-preview-sample"
      className="relative overflow-hidden rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-2.5"
    >
      <div className="space-y-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] p-2">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1">
            <span className="h-1.5 w-5 rounded-full bg-[var(--primary)]" />
            <span className="h-1.5 w-3 rounded-full bg-[var(--success)]" />
            <span className="h-1.5 w-3 rounded-full bg-[var(--muted)]" />
          </div>
          <span className="font-mono text-xs font-semibold tabular-nums text-[var(--primary)]">
            {"0.1% → 9%"}
          </span>
        </div>
        <div className="grid grid-cols-10 gap-0.5 rounded-[var(--dt-radius-sm)] bg-[var(--background)] p-1.5">
          {Array.from({ length: 20 }).map((_, idx) => (
            <span
              key={idx}
              className={`h-1.5 rounded-[2px] ${
                idx === 0
                  ? "bg-[var(--primary)]"
                  : idx < 3
                    ? "bg-[var(--warning)]"
                    : "bg-[var(--muted)]"
              }`}
            />
          ))}
        </div>
        <div className="flex items-center justify-between gap-2">
          <span className="h-2 w-16 rounded-full bg-[var(--muted)]" />
          <span className="h-3.5 w-12 rounded-[var(--dt-radius-sm)] bg-[var(--success-surface)] border border-[var(--success)]" />
        </div>
      </div>
    </div>
  );
}

export function SamplePackThumbnail({ packId }: { packId: string }) {
  if (packId === "stem_math") {
    return (
      <svg
        viewBox="0 0 48 36"
        aria-hidden="true"
        className="h-9 w-12 shrink-0 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--background)]"
      >
        <rect x="5" y="7" width="38" height="4" rx="2" fill="var(--muted)" />
        <rect x="5" y="7" width="32" height="4" rx="2" fill="var(--warning)" opacity="0.85" />
        <rect x="5" y="15" width="38" height="4" rx="2" fill="var(--muted)" />
        <rect x="5" y="15" width="7" height="4" rx="2" fill="var(--primary)" />
        <rect x="5" y="24" width="16" height="5" rx="2" fill="var(--success-surface)" stroke="var(--success)" strokeWidth="1" />
        <rect x="25" y="24" width="18" height="5" rx="2" fill="var(--card)" stroke="var(--border)" strokeWidth="1" />
      </svg>
    );
  }
  if (packId === "humanities_reading") {
    return (
      <svg
        viewBox="0 0 48 36"
        aria-hidden="true"
        className="h-9 w-12 shrink-0 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--background)]"
      >
        <circle cx="24" cy="9" r="3.5" fill="var(--primary)" />
        <circle cx="11" cy="26" r="3.5" fill="var(--info)" />
        <circle cx="37" cy="26" r="3.5" fill="var(--success)" />
        <line x1="21.5" y1="12" x2="13.5" y2="23" stroke="var(--foreground)" strokeWidth="1.3" opacity="0.65" />
        <line x1="26.5" y1="12" x2="34.5" y2="23" stroke="var(--foreground)" strokeWidth="1.3" opacity="0.65" />
        <line x1="15" y1="26" x2="33" y2="26" stroke="var(--warning)" strokeWidth="1.3" strokeDasharray="2.5 2" />
      </svg>
    );
  }
  return (
    <svg
      viewBox="0 0 48 36"
      aria-hidden="true"
      className="h-9 w-12 shrink-0 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--background)]"
    >
      <rect x="7" y="22" width="8" height="8" rx="1.5" fill="var(--muted-foreground)" opacity="0.45" />
      <rect x="20" y="14" width="8" height="16" rx="1.5" fill="var(--success)" />
      <rect x="33" y="7" width="8" height="23" rx="1.5" fill="var(--primary)" opacity="0.85" />
      <line x1="5" y1="20" x2="43" y2="20" stroke="var(--warning)" strokeWidth="1.2" strokeDasharray="2.5 2" />
    </svg>
  );
}
