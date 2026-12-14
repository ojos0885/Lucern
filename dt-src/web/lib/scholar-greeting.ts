export type GreetingPeriod =
  | "lateNight"
  | "earlyMorning"
  | "morning"
  | "noon"
  | "afternoon"
  | "evening";

export function greetingPeriodForHour(hour: number): GreetingPeriod {
  if (hour >= 0 && hour < 5) return "lateNight";
  if (hour >= 5 && hour < 9) return "earlyMorning";
  if (hour >= 9 && hour < 12) return "morning";
  if (hour >= 12 && hour < 14) return "noon";
  if (hour >= 14 && hour < 18) return "afternoon";
  return "evening";
}

export const GREETING_KEYS: Record<GreetingPeriod, { key: string; defaultEn: string }> = {
  lateNight: { key: "greeting.lateNight", defaultEn: "Late night, {{name}}" },
  earlyMorning: { key: "greeting.earlyMorning", defaultEn: "Good morning, {{name}}" },
  morning: { key: "greeting.morning", defaultEn: "Good morning, {{name}}" },
  noon: { key: "greeting.noon", defaultEn: "Good afternoon, {{name}}" },
  afternoon: { key: "greeting.afternoon", defaultEn: "Good afternoon, {{name}}" },
  evening: { key: "greeting.evening", defaultEn: "Good evening, {{name}}" },
};

/**
 * Returns a localized time-of-day personal greeting when the learner has set a
 * preferred name, or `null` when unset so cold-start surfaces keep their calm
 * book-first headline (and never display "Local Learner").
 */
export function resolveScholarGreeting(
  preferredName: string | null | undefined,
  t: (key: string, options?: Record<string, unknown>) => string,
  hour: number = new Date().getHours(),
): string | null {
  const name = (preferredName ?? "").trim();
  if (!name) return null;
  const period = greetingPeriodForHour(hour);
  const spec = GREETING_KEYS[period];
  return t(spec.key, { name, defaultValue: spec.defaultEn.replace("{{name}}", name) });
}
