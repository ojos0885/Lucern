/**
 * Tiny app-wide notification pub-sub. A single ToastViewport (mounted in
 * the workspace layout) subscribes and renders any toast emitted by
 * `notify()`. See `components/common/ToastViewport.tsx` for the renderer.
 *
 * Why pub-sub instead of a context: emitters can be outside React (WS
 * handlers, fetch wrappers, plain utility code). Coupling a context would
 * force every non-React caller into a hook-friendly shape it doesn't need.
 *
 * Replaces three hand-rolled toasts that lived inside individual pages
 * (agents, settings, MemorySection) — each with their own state and
 * styling. New code should call `notify()` rather than start a fourth.
 *
 * ## Actions
 *
 * A toast can carry one action (`{ label, onClick }`) — the affordance that
 * turns "something went wrong" into "here is the fix". Retry-a-submission and
 * sign-in-again are the two that exist today; both used to strand the user
 * with a dead message.
 *
 * ## Lifetime
 *
 * Failures stick until the user deals with them: `error` toasts default to
 * `durationMs: 0`, which the viewport reads as "no auto-dismiss". Success and
 * info toasts still disappear on their own, because they only report
 * something that already finished. Callers can override either way.
 */

export type NotificationTone = "info" | "success" | "error";
export type NotificationPlacement = "bottom-right" | "top-center";

export interface NotificationAction {
  label: string;
  onClick: () => void;
}

export interface Notification {
  id: number;
  message: string;
  tone: NotificationTone;
  /** 0 means "stay until dismissed" — the viewport honours that. */
  durationMs: number;
  action?: NotificationAction;
  /** Stable task/error identity. Only use the same key for the same recovery action. */
  dedupeKey?: string;
  /** Optional viewport anchor when bottom-right overlaps primary playback/nav buttons. */
  placement?: NotificationPlacement;
}

type Listener = (n: Notification) => void;
type DismissListener = (id: number) => void;

const MAX_PENDING_BUFFER = 50;
const listeners = new Set<Listener>();
const dismissListeners = new Set<DismissListener>();
const pendingBuffer: Notification[] = [];
let counter = 0;

const DEFAULT_DURATION_MS: Record<NotificationTone, number> = {
  info: 4000,
  success: 4000,
  // Failures are not ambient information: they wait for a decision.
  error: 0,
};

export function notify(
  message: string,
  options: {
    tone?: NotificationTone;
    durationMs?: number;
    action?: NotificationAction;
    dedupeKey?: string;
    placement?: NotificationPlacement;
  } = {},
): number {
  if (!message) return 0;
  counter += 1;
  const tone = options.tone ?? "info";
  const notification: Notification = {
    id: counter,
    message,
    tone,
    durationMs: options.durationMs ?? DEFAULT_DURATION_MS[tone],
    ...(options.action ? { action: options.action } : {}),
    ...(options.dedupeKey ? { dedupeKey: options.dedupeKey } : {}),
    ...(options.placement ? { placement: options.placement } : {}),
  };
  if (listeners.size === 0) {
    if (pendingBuffer.length >= MAX_PENDING_BUFFER) {
      pendingBuffer.shift();
    }
    pendingBuffer.push(notification);
    return notification.id;
  }
  for (const listener of Array.from(listeners)) {
    try {
      listener(notification);
    } catch {
      /* a misbehaving listener should not break siblings */
    }
  }
  return notification.id;
}

/** Drop one toast by id — an action that fixed its problem uses this. */
export function dismissNotification(id: number): void {
  const bufferedIndex = pendingBuffer.findIndex((item) => item.id === id);
  if (bufferedIndex !== -1) {
    pendingBuffer.splice(bufferedIndex, 1);
  }
  for (const listener of Array.from(dismissListeners)) {
    try {
      listener(id);
    } catch {
      /* ignore */
    }
  }
}

export function subscribeDismissals(listener: DismissListener): () => void {
  dismissListeners.add(listener);
  return () => {
    dismissListeners.delete(listener);
  };
}

export function subscribeNotifications(listener: Listener): () => void {
  listeners.add(listener);
  if (pendingBuffer.length > 0) {
    const queued = pendingBuffer.splice(0, pendingBuffer.length);
    for (const item of queued) {
      try {
        listener(item);
      } catch {
        /* ignore */
      }
    }
  }
  return () => {
    listeners.delete(listener);
  };
}

/** Test-only reset to clear buffered/listener state cleanly between specs. */
export function resetNotificationsForTest(): void {
  pendingBuffer.length = 0;
  listeners.clear();
  dismissListeners.clear();
  counter = 0;
}
