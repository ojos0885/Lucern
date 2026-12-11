import { browserStorage } from "@/shared/storage";

export const CALENDAR_REMINDER_LOCK = "deeptutor-calendar-reminder";
const LINKED_DELIVERIES_KEY = "deeptutor.calendar.linked-reminders";

/** Call under CALENDAR_REMINDER_LOCK when supported. Calendar and Practice
 * share a claim for the linked event, while each still dedupes its own notices.
 */
export function claimLinkedReminder(
  eventId: string,
  day: string,
  userId: string | null,
  source: "calendar" | "practice",
): boolean {
  const now = Date.now();
  let seen: Record<string, { source: "calendar" | "practice"; deliveredAt: number }> = {};
  try {
    const stored = JSON.parse(browserStorage.readRaw("local", LINKED_DELIVERIES_KEY) ?? "{}");
    seen = Object.fromEntries(Object.entries(stored).filter(([, value]) => {
      const receipt = value as (typeof seen)[string] | null;
      return receipt && receipt.deliveredAt > now - 2 * 86400_000;
    })) as typeof seen;
  } catch {}
  const key = JSON.stringify([userId, eventId, day]);
  if (seen[key] && seen[key].source !== source) return false;
  seen[key] = { source, deliveredAt: now };
  browserStorage.writeRaw("local", LINKED_DELIVERIES_KEY, JSON.stringify(seen));
  return true;
}

export function calendarReminderDay(date: Date, timeZone: string): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);
  const part = (type: Intl.DateTimeFormatPartTypes) => parts.find((item) => item.type === type)?.value;
  return `${part("year")}-${part("month")}-${part("day")}`;
}
