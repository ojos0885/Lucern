export type ReadingAgeMode = "early" | "young" | "older" | "default";

type ReadingAgeInput = {
  learnerMode: boolean;
  profileAge?: number | null;
  policyAgeBand?: string | null;
};

/** Keep a profile age private to the host; extensions only see their usual action input. */
export function resolveReadingAgeMode({
  learnerMode,
  profileAge,
  policyAgeBand,
}: ReadingAgeInput): ReadingAgeMode {
  if (!learnerMode) return "default";
  if (
    typeof profileAge === "number" &&
    Number.isInteger(profileAge) &&
    profileAge >= 3 &&
    profileAge <= 120
  ) {
    if (profileAge <= 6) return "early";
    if (profileAge <= 9) return "young";
    if (profileAge <= 12) return "older";
    return "default";
  }
  // Policy bands are coarser than profile ages. Never guess the 3–6 style
  // from a 6–8 band, which also includes older learners.
  if (policyAgeBand === "6-8") return "young";
  if (policyAgeBand === "9-12") return "older";
  return "default";
}

export const PRIMARY_READING_ACTIONS = [
  "read_aloud:read",
  "vocabulary:explain",
  "quiz:start",
] as const;

export function primaryReadingActionRank(key: string): number {
  return PRIMARY_READING_ACTIONS.findIndex((candidate) => candidate === key);
}

const baseButton =
  "inline-flex min-w-[88px] flex-1 items-center justify-center gap-1.5 border focus-visible:outline-transparent forced-colors:focus-visible:outline-[Highlight] focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:opacity-50";

const adultButton =
  "h-8 rounded-lg border-[var(--border)] bg-[var(--card)] px-2 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]";

const learnerButtons: Record<Exclude<ReadingAgeMode, "default">, string> = {
  early:
    "min-h-14 min-w-[112px] w-max flex-none flex-col gap-0.5 rounded-[20px] border-2 px-3 py-1 text-xs font-bold leading-tight max-sm:min-w-0 max-sm:w-0 max-sm:flex-1 max-sm:px-1 motion-safe:animate-[dt-reading-button-enter_220ms_ease-out_both] motion-safe:transition-transform motion-safe:hover:-translate-y-0.5 motion-safe:active:translate-y-0.5",
  young:
    "min-h-12 min-w-[100px] w-max flex-none rounded-2xl border-2 px-3 text-sm font-semibold max-sm:min-w-0 max-sm:w-0 max-sm:flex-1 max-sm:flex-col max-sm:gap-0.5 max-sm:px-1 motion-safe:transition-transform motion-safe:hover:-translate-y-0.5 motion-safe:active:scale-[.98]",
  older:
    "min-h-11 w-max flex-none rounded-xl border px-3 text-sm font-medium max-sm:min-w-0 max-sm:w-0 max-sm:flex-1 max-sm:flex-col max-sm:gap-0.5 max-sm:px-1 motion-safe:transition-transform motion-safe:active:scale-[.99]",
};

const tones: Record<Exclude<ReadingAgeMode, "default">, Record<string, string>> = {
  early: {
    "read_aloud:read": "border-success/30 bg-success-surface text-success-foreground hover:bg-success/15",
    "vocabulary:explain": "border-warning/30 bg-warning-surface text-warning-foreground hover:bg-warning/15",
    "quiz:start": "border-info/30 bg-info-surface text-info-foreground hover:bg-info/15",
  },
  young: {
    "read_aloud:read": "border-success/30 bg-success-surface text-success-foreground hover:bg-success/15",
    "vocabulary:explain": "border-warning/30 bg-warning-surface text-warning-foreground hover:bg-warning/15",
    "quiz:start": "border-info/30 bg-info-surface text-info-foreground hover:bg-info/15",
  },
  older: {
    "read_aloud:read": "border-success/30 bg-success-surface text-success-foreground hover:bg-success/15",
    "vocabulary:explain": "border-warning/30 bg-warning-surface text-warning-foreground hover:bg-warning/15",
    "quiz:start": "border-info/30 bg-info-surface text-info-foreground hover:bg-info/15",
  },
};

export function readingActionClass(mode: ReadingAgeMode, key: string): string {
  if (mode === "default") return `${baseButton} ${adultButton}`;
  const tone = tones[mode][key];
  return tone ? `${baseButton} ${learnerButtons[mode]} ${tone}` : `${baseButton} ${adultButton}`;
}
