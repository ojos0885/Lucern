"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import {
  fetchReviewReminderPrefs,
  setUnifiedDueCount,
  subscribeClosedLoopUpdates,
} from "@/lib/closed-loop-api";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import { useAuthStatus } from "@/hooks/useAuthStatus";
import { CALENDAR_REMINDER_LOCK, claimLinkedReminder } from "@/lib/calendar-reminder-delivery";
import { getUnifiedTodayQueue } from "@/lib/practice-api";
import { subscribeFocusRevalidate } from "@/lib/focus-revalidate";
import { notify } from "@/lib/notifications";
import { navigateTask, scopedUrl } from "@/lib/workspace-scope";
import { browserStorage } from "@/shared/storage";

const REMINDED_DAY_KEY = "dt_daily_review_reminded_day_v2";
const POLL_INTERVAL_MS = 60_000;

function reminderClock(timeZone: string) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date());
  const part = (type: Intl.DateTimeFormatPartTypes) => parts.find((item) => item.type === type)?.value;
  return {
    day: `${part("year")}-${part("month")}-${part("day")}`,
    time: `${part("hour")}:${part("minute")}`,
  };
}

/**
 * Round 68 P0.3 (Q7): Lightweight workspace runtime next to `<CalendarRuntime />`.
 *
 * 1. Keeps the Sidebar Practice due badge synced with the unified daily queue.
 * 2. Fires at most one daily spaced-review reminder (in-app toast + OS Notification
 *    when permitted) at/after `prefs.reminder_time` when due cards exist, clicking
 *    straight into `/learning/practice?autostart=daily`.
 */
export function PracticeReminderRuntime() {
  const { t } = useTranslation();
  const router = useRouter();
  const workspaceId = useActiveWorkspaceId();
  const { loading, enabled: authEnabled, authenticated, userId, learningPolicy } = useAuthStatus();
  const allowed = !loading && (!authEnabled || authenticated) &&
    (!learningPolicy || learningPolicy.allowedSurfaces.includes("chat"));

  useEffect(() => {
    if (!allowed) return;
    const reminderKey = `${REMINDED_DAY_KEY}:${JSON.stringify([userId, workspaceId])}`;
    let active = true;
    let latestRequest = 0;
    let deliveredDay = "";

    const syncDueAndPrefs = async () => {
      const request = ++latestRequest;
      const [queueRes, prefsRes] = await Promise.allSettled([
        getUnifiedTodayQueue(workspaceId),
        fetchReviewReminderPrefs(workspaceId),
      ]);
      if (!active || request !== latestRequest || queueRes.status !== "fulfilled") return;
      const due = Math.max(0, queueRes.value.total_due);
      setUnifiedDueCount(due);
      const prefs = prefsRes.status === "fulfilled" ? prefsRes.value : null;
      if (!prefs?.enabled || !due) return;

      const { day, time } = reminderClock(prefs.timezone);
      if (time < prefs.reminder_time) return;
      const deliver = () => {
        if (!active || request !== latestRequest || deliveredDay === day ||
            browserStorage.readRaw("local", reminderKey) === day) return;
        if (prefs.calendar_event_id &&
            !claimLinkedReminder(prefs.calendar_event_id, day, userId, "practice")) return;
        deliveredDay = day;
        browserStorage.writeRaw("local", reminderKey, day);
        const key = `${reminderKey}:${day}`;
        const openPractice = () => navigateTask(scopedUrl("/learning/practice?autostart=daily", workspaceId), router.push);
        const message = t("closedLoop.reminderToastBody", { count: due });
        notify(message, {
          tone: "info",
          durationMs: 0,
          dedupeKey: key,
          action: { label: t("closedLoop.reminderToastAction"), onClick: openPractice },
        });
        if (window.Notification?.permission === "granted") {
          try {
            const osNote = new window.Notification(t("closedLoop.reminderOsTitle"), { body: message, tag: key });
            osNote.onclick = () => {
              window.focus();
              openPractice();
              osNote.close();
            };
          } catch {
            /* The in-app toast has already been delivered. */
          }
        }
      };
      if (navigator.locks) await navigator.locks.request(CALENDAR_REMINDER_LOCK, deliver);
      else deliver();
    };

    const check = () => {
      if (typeof document !== "undefined" && document.hidden) return;
      void syncDueAndPrefs().catch(() => {});
    };
    check();
    const timer = window.setInterval(check, POLL_INTERVAL_MS);
    const unsubFocus = subscribeFocusRevalidate(
      `practice-reminder:${workspaceId || "default"}`,
      () => syncDueAndPrefs().catch(() => {}),
      { cooldownMs: 60_000 },
    );
    const unsub = subscribeClosedLoopUpdates(check);
    return () => {
      active = false;
      setUnifiedDueCount(0);
      window.clearInterval(timer);
      unsubFocus();
      unsub();
    };
  }, [allowed, router, t, userId, workspaceId]);

  return null;
}

export default PracticeReminderRuntime;
