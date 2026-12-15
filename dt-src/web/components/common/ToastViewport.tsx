"use client";

import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  notify,
  subscribeDismissals,
  subscribeNotifications,
  type Notification,
} from "@/lib/notifications";
import {
  enqueueNotification,
  removeNotification,
  type QueuedNotification,
} from "@/lib/notification-queue";
import { clearAuthResume, readAuthResume } from "@/shared/auth/auth-expired";
import {
  canChatResendDraft,
  canChatRetry,
  requestChatDraftResend,
  requestChatRetry,
} from "@/lib/chat-retry-bridge";

/**
 * Renders the toast stack in the bottom-right. Mounted once at the
 * workspace layout level — every call to `notify()` from anywhere in the
 * app appears here.
 *
 * Lifetime rules live in `lib/notifications.ts`: success/info clear after
 * their own `durationMs`, failures stay until the user deals with them. A
 * toast may carry one action ("Retry", "Sign in again"), rendered as a real
 * button inside the toast so it is reachable by Tab and SRs announce it as
 * part of the alert.
 *
 * Look: DESIGN.md's alert contract — `surface` card, hairline border, the
 * semantic colour only on the icon and the border; the sentence itself stays
 * `ink` so a long failure message is still 12:1 rather than red-on-red. The
 * icon carries the tone for anyone who cannot separate the hues.
 *
 * Keyboard: Escape dismisses the newest toast (the same gesture as clicking
 * its X). The glass theme only fades a new toast in, without moving the stack
 * over the transcript. Dismissal stays immediate so the queue never renders
 * more than three alerts or retains a focused action after it was dismissed.
 */
export default function ToastViewport() {
  const { t, i18n } = useTranslation();
  const [toasts, setToasts] = useState<QueuedNotification[]>([]);
  // A stable notification id anchors a historical/interactive batch. Arrival
  // of another notification must not replace a button under the user's focus.
  const [endAnchor, setEndAnchor] = useState<number | null>(null);
  const interactionRef = useRef({
    hovered: false,
    focused: false,
    autoPinned: false,
  });
  const resumeShownRef = useRef(false);
  const anchoredEnd =
    endAnchor === null
      ? toasts.length
      : toasts.filter((toast) => toast.id <= endAnchor).length;
  const end = anchoredEnd || Math.min(3, toasts.length);
  const start = Math.max(0, end - 3);
  const visible = toasts.slice(start, end);

  const beginInteraction = (kind: "hovered" | "focused") => {
    const interaction = interactionRef.current;
    if (!interaction.hovered && !interaction.focused && endAnchor === null) {
      interaction.autoPinned = true;
      setEndAnchor(visible.at(-1)?.id ?? null);
    }
    interaction[kind] = true;
  };

  const endInteraction = (kind: "hovered" | "focused") => {
    const interaction = interactionRef.current;
    interaction[kind] = false;
    if (
      !interaction.hovered &&
      !interaction.focused &&
      interaction.autoPinned
    ) {
      interaction.autoPinned = false;
      setEndAnchor(null);
    }
  };

  const showBatchEndingAt = (nextEnd: number) => {
    const interaction = interactionRef.current;
    const followsLatest = nextEnd >= toasts.length;
    interaction.autoPinned =
      followsLatest && (interaction.hovered || interaction.focused);
    setEndAnchor(
      followsLatest && !interaction.autoPinned
        ? null
        : (toasts[nextEnd - 1]?.id ?? null),
    );
  };

  const dismiss = useCallback((id: number) => {
    const focusedCard =
      document.activeElement?.closest<HTMLElement>("[data-toast-id]");
    if (focusedCard?.dataset.toastId === String(id)) {
      interactionRef.current.focused = false;
      if (
        !interactionRef.current.hovered &&
        interactionRef.current.autoPinned
      ) {
        interactionRef.current.autoPinned = false;
        setEndAnchor(null);
      }
    }
    setToasts((previous) => removeNotification(previous, id));
  }, []);

  useEffect(() => {
    const unsubscribe = subscribeNotifications((toast) => {
      setToasts((prev) => enqueueNotification(prev, toast));
    });
    const unsubscribeDismiss = subscribeDismissals((id) => {
      setToasts((prev) => removeNotification(prev, id));
    });
    return () => {
      unsubscribe();
      unsubscribeDismiss();
    };
  }, []);

  // Coming back from a login detour: offer the send that the 401 interrupted.
  // Fires one beat after mount — the stored UI language arrives with the
  // settings payload, and raising the toast on the first paint rendered it in
  // English inside a Chinese UI.
  useEffect(() => {
    if (resumeShownRef.current) return;
    const resume = readAuthResume();
    if (!resume) return;
    resumeShownRef.current = true;
    clearAuthResume();
    let cancelled = false;
    let timer = window.setTimeout(() => {
      // Two things can be waiting for this click: a submission the 401 parked
      // (workspace retry), or text that only ever existed as a draft in the
      // composer. Offer "Resend" only when one of them is really there — a
      // button that does nothing is worse than no button. Drafts are restored
      // asynchronously, so give the composer a beat before deciding.
      let attempts = 0;
      const raise = () => {
        if (cancelled) return;
        const canRetry = canChatRetry() || canChatResendDraft();
        if (!canRetry && attempts < 10) {
          attempts += 1;
          timer = window.setTimeout(raise, 200);
          return;
        }
        // `i18n.t` reads the language at call time; the `t` captured in this
        // effect's closure was bound to the mount-time (English) language and
        // kept the toast English inside a Chinese UI.
        if (!canRetry) {
          notify(i18n.t("Signed in again."), { tone: "success" });
          return;
        }
        notify(i18n.t("Signed in again. Your last message was not sent."), {
          tone: "error",
          action: {
            label: i18n.t("Resend"),
            onClick: () => {
              if (requestChatRetry()) return;
              if (requestChatDraftResend()) return;
              window.location.href = resume.returnPath;
            },
          },
        });
      };
      raise();
    }, 900);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
    // Runs once per page load on purpose: the marker is consumed above.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Dialogs own Escape. When no dialog is active, dismiss the newest visible
  // notification, not a queued failure the user has not seen.
  useEffect(() => {
    if (toasts.length === 0) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented || event.isComposing)
        return;
      if (
        document.querySelector(
          '[role="dialog"][aria-modal="true"], [role="alertdialog"][aria-modal="true"], dialog[open]',
        )
      )
        return;
      const newest = visible[visible.length - 1];
      if (!newest) return;
      event.preventDefault();
      dismiss(newest.id);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [toasts.length, visible, dismiss]);

  if (toasts.length === 0) return null;

  const topCenterVisible = visible.filter((toast) => toast.placement === "top-center");
  const bottomRightVisible = visible.filter((toast) => toast.placement !== "top-center");

  return (
    <>
      {topCenterVisible.length > 0 ? (
        <div
          role="region"
          aria-label={t("Notifications")}
          data-toast-viewport="top-center"
          onMouseEnter={() => beginInteraction("hovered")}
          onMouseLeave={() => endInteraction("hovered")}
          onFocusCapture={() => beginInteraction("focused")}
          onBlurCapture={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget as Node | null))
              endInteraction("focused");
          }}
          className="pointer-events-none fixed left-1/2 top-[calc(var(--dt-header-h,44px)+12px)] z-[200] flex max-h-[40dvh] w-[min(26rem,calc(100vw-2rem))] -translate-x-1/2 flex-col gap-2 overflow-y-auto overscroll-contain"
        >
          {topCenterVisible.map((toast) => (
            <ToastCard key={toast.id} toast={toast} dismiss={dismiss} />
          ))}
        </div>
      ) : null}
      {bottomRightVisible.length > 0 || toasts.length > 3 ? (
        <div
          role="region"
          aria-label={t("Notifications")}
          data-toast-viewport="true"
          onMouseEnter={() => beginInteraction("hovered")}
          onMouseLeave={() => endInteraction("hovered")}
          onFocusCapture={() => beginInteraction("focused")}
          onBlurCapture={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget as Node | null))
              endInteraction("focused");
          }}
          className="pointer-events-none fixed bottom-[max(1rem,env(safe-area-inset-bottom))] right-4 z-[200] flex max-h-[60dvh] w-[min(24rem,calc(100vw-2rem))] flex-col gap-2 overflow-y-auto overscroll-contain sm:bottom-6 sm:right-6"
        >
          {bottomRightVisible.map((toast) => (
            <ToastCard key={toast.id} toast={toast} dismiss={dismiss} />
          ))}
          {toasts.length > 3 ? (
            <nav
              aria-label={t("Notification history")}
              className="pointer-events-auto flex items-center justify-between gap-2 rounded-[var(--dt-radius-md)] border border-[var(--dt-color-line)] bg-[var(--dt-color-surface)] px-2 text-[var(--dt-color-ink)] shadow-[var(--shadow-raised)]"
            >
              <button
                type="button"
                data-liquid-control="button"
                aria-label={t("Earlier notifications")}
                disabled={start === 0}
                onClick={() => showBatchEndingAt(start)}
                className="min-h-11 rounded-[var(--dt-radius-sm)] px-2 text-[length:var(--dt-text-body-sm)] hover:bg-[var(--muted)] disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-[var(--dt-color-primary)]"
              >
                {t("Previous")}
              </button>
              <span
                aria-live="polite"
                className="text-[length:var(--dt-text-caption)] tabular-nums"
              >
                {t("{{start}}–{{end}} of {{total}}", {
                  start: start + 1,
                  end,
                  total: toasts.length,
                })}
              </span>
              <button
                type="button"
                data-liquid-control="button"
                aria-label={t("Newer notifications")}
                disabled={end >= toasts.length}
                onClick={() => showBatchEndingAt(Math.min(toasts.length, end + 3))}
                className="min-h-11 rounded-[var(--dt-radius-sm)] px-2 text-[length:var(--dt-text-body-sm)] hover:bg-[var(--muted)] disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-[var(--dt-color-primary)]"
              >
                {t("Next")}
              </button>
            </nav>
          ) : null}
        </div>
      ) : null}
    </>
  );
}

function ToastCard({
  toast,
  dismiss,
}: {
  toast: QueuedNotification;
  dismiss: (id: number) => void;
}) {
  const { t } = useTranslation();
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const remainingRef = useRef(toast.durationMs);
  const meta = TONE_META[toast.tone];
  const Icon = meta.icon;

  useEffect(() => {
    remainingRef.current = toast.durationMs;
  }, [toast.durationMs, toast.occurrences]);

  // Only mounted (visible) notifications count down. Hovering or focusing an
  // action pauses the remaining time rather than removing it under the user.
  useEffect(() => {
    if (toast.durationMs <= 0 || hovered || focused) return;
    const started = Date.now();
    const timer = window.setTimeout(
      () => dismiss(toast.id),
      remainingRef.current,
    );
    return () => {
      window.clearTimeout(timer);
      remainingRef.current = Math.max(
        0,
        remainingRef.current - (Date.now() - started),
      );
    };
  }, [
    dismiss,
    focused,
    hovered,
    toast.durationMs,
    toast.id,
    toast.occurrences,
  ]);

  return (
    <div
      data-toast-id={toast.id}
      data-toast-tone={toast.tone}
      role={toast.tone === "error" ? "alert" : "status"}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onFocusCapture={() => setFocused(true)}
      onBlurCapture={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null))
          setFocused(false);
      }}
      className={`pointer-events-auto flex w-full items-start gap-2.5 rounded-[var(--dt-radius-xl)] border bg-[var(--dt-color-surface)] px-3 py-2.5 text-[var(--dt-color-ink)] shadow-[var(--shadow-raised)] ${meta.border}`}
    >
      <Icon
        aria-hidden="true"
        className={`mt-0.5 h-4 w-4 shrink-0 ${meta.iconClass}`}
      />
      <span className="min-w-0 flex-1 break-words text-[length:var(--dt-text-body)] leading-[var(--dt-leading-body)]">
        {toast.message}
        {toast.occurrences > 1 ? (
          <span className="ml-2 whitespace-nowrap text-[length:var(--dt-text-caption)] text-[var(--dt-color-ink-2)]">
            {t("Repeated {{count}} times", { count: toast.occurrences })}
          </span>
        ) : null}
      </span>
      {toast.action ? (
        <button
          type="button"
          data-toast-action="true"
          data-liquid-control="button"
          onClick={() => {
            dismiss(toast.id);
            toast.action?.onClick();
          }}
          className={
            toast.tone === "success"
              ? "inline-flex min-h-9 max-sm:min-h-11 shrink-0 items-center rounded-[var(--dt-radius-sm)] bg-[var(--primary)] px-2.5 text-[length:var(--dt-text-body-sm)] font-medium text-[var(--primary-foreground)] transition-opacity duration-[var(--dt-duration-short)] hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)]"
              : "inline-flex min-h-9 max-sm:min-h-11 shrink-0 items-center rounded-[var(--dt-radius-sm)] border border-[var(--dt-color-line)] px-2 text-[length:var(--dt-text-body-sm)] font-medium text-[var(--dt-color-ink)] transition-colors duration-[var(--dt-duration-short)] hover:bg-[color-mix(in_srgb,var(--dt-color-ink)_6%,transparent)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)]"
          }
        >
          {toast.action.label}
        </button>
      ) : null}
      <button
        type="button"
        data-liquid-control="icon"
        onClick={() => dismiss(toast.id)}
        className="-m-2 grid h-11 w-11 shrink-0 place-items-center rounded-[var(--dt-radius-md)] text-[var(--dt-color-ink-3)] transition-colors duration-[var(--dt-duration-short)] hover:text-[var(--dt-color-ink)] hover:bg-[color-mix(in_srgb,var(--dt-color-ink)_6%,transparent)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)]"
        aria-label={t("Dismiss")}
      >
        <X size={14} strokeWidth={1.8} aria-hidden="true" />
      </button>
    </div>
  );
}

const TONE_META: Record<
  Notification["tone"],
  { icon: typeof AlertCircle; iconClass: string; border: string }
> = {
  error: {
    icon: AlertCircle,
    iconClass: "text-[var(--dt-color-danger)]",
    border:
      "border-[color-mix(in_srgb,var(--dt-color-danger)_40%,var(--dt-color-line))]",
  },
  success: {
    icon: CheckCircle2,
    iconClass: "text-[var(--dt-color-success)]",
    border:
      "border-[color-mix(in_srgb,var(--dt-color-success)_40%,var(--dt-color-line))]",
  },
  info: {
    icon: Info,
    iconClass: "text-[var(--dt-color-ink-3)]",
    border: "border-[var(--dt-color-line)]",
  },
};
