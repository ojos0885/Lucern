import type { Notification } from "./notifications";

export interface QueuedNotification extends Notification {
  /** Every returned notify() id can still dismiss a coalesced notification. */
  notificationIds: number[];
  occurrences: number;
}

function isSameNotification(a: Notification, b: Notification): boolean {
  if (a.dedupeKey || b.dedupeKey) {
    return Boolean(a.dedupeKey && a.dedupeKey === b.dedupeKey);
  }
  if (a.tone !== "error" || b.tone !== "error") return false;
  // Identical copy is insufficient when separate tasks expose separate retry
  // callbacks. Keep those actionable failures separate unless their caller
  // explicitly supplies a task identity.
  return (
    a.message === b.message &&
    a.action?.label === b.action?.label &&
    a.action?.onClick === b.action?.onClick
  );
}

export function enqueueNotification(
  queue: QueuedNotification[],
  notification: Notification,
): QueuedNotification[] {
  const existing = queue.find((entry) => isSameNotification(entry, notification));
  if (!existing) {
    return [
      ...queue,
      { ...notification, notificationIds: [notification.id], occurrences: 1 },
    ];
  }
  return queue.map((entry) =>
    entry === existing
      ? {
          ...notification,
          id: entry.id,
          notificationIds: [...entry.notificationIds, notification.id],
          occurrences: entry.occurrences + 1,
        }
      : entry,
  );
}

export function removeNotification(
  queue: QueuedNotification[],
  id: number,
): QueuedNotification[] {
  return queue.filter((entry) => !entry.notificationIds.includes(id));
}
