"use client";

import {
  useCallback,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { Loader2, X } from "lucide-react";
import { useTranslation } from "react-i18next";

import { OverlayDepth, isTopOverlay, registerOverlay } from "@/shared/ui/overlay-stack";

const CONFIRM_EXIT_MS = 100;

const FOCUSABLE = [
  "button:not([disabled])",
  "[href]",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  "[tabindex]:not([tabindex='-1'])",
].join(",");

function prefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  /** Body content — plain text or richer markup (e.g. an avatar row). */
  children?: ReactNode;
  confirmLabel: string;
  cancelLabel?: string;
  /** "danger" renders a red confirm button for destructive actions. */
  tone?: "default" | "danger";
  /** Disables the buttons and swaps the confirm label while pending. */
  busy?: boolean;
  busyLabel?: string;
  onConfirm: () => void;
  onCancel: () => void;
}

/**
 * The app's one confirmation modal (overlay + card), replacing bare
 * `window.confirm()` prompts. Participates in the shared capture-phase
 * `overlay-stack` above any open `<Dialog>`/`<AnchoredMenu>` so Escape closes
 * only the confirmation layer, initial focus lands on Cancel so a stray Enter
 * never triggers a destructive action, and focus returns to whatever opened it.
 */
export function ConfirmDialog({ open, ...props }: ConfirmDialogProps) {
  const [prevOpen, setPrevOpen] = useState(open);
  const [exiting, setExiting] = useState(false);

  if (open !== prevOpen) {
    setPrevOpen(open);
    if (open) {
      setExiting(false);
    } else if (!prefersReducedMotion()) {
      setExiting(true);
    }
  }

  useEffect(() => {
    if (!exiting) return;
    const timer = window.setTimeout(() => setExiting(false), CONFIRM_EXIT_MS);
    return () => window.clearTimeout(timer);
  }, [exiting]);

  if ((!open && !exiting) || typeof document === "undefined") return null;
  return createPortal(
    <ConfirmDialogBody {...props} open={open} closing={!open && exiting} />,
    document.body,
  );
}

function ConfirmDialogBody({
  open,
  closing,
  title,
  children,
  confirmLabel,
  cancelLabel,
  tone = "default",
  busy = false,
  busyLabel,
  onConfirm,
  onCancel,
}: ConfirmDialogProps & { closing: boolean }) {
  const { t } = useTranslation();
  const resolvedCancelLabel = cancelLabel ?? t("Cancel");
  const titleId = useId();
  const bodyId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const parentDepth = useContext(OverlayDepth);
  // ConfirmDialog always sits above regular Dialogs/Popovers even when rendered
  // outside their React tree (e.g. from a sibling hook or page root).
  const depth = Math.max(parentDepth + 1, 100);
  const dismissRef = useRef(() => {});

  useLayoutEffect(() => {
    dismissRef.current = () => {
      if (!busy) onCancel();
    };
  }, [busy, onCancel]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!open || !dialog) return;
    const previousFocus =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    const unregister = registerOverlay({
      root: dialog,
      depth,
      modal: true,
      onEscape: () => dismissRef.current(),
    });
    let disposed = false;
    queueMicrotask(() => {
      if (disposed || !isTopOverlay(dialog)) return;
      const first =
        dialog.querySelector<HTMLElement>("[data-modal-initial-focus]") ??
        dialog.querySelector<HTMLElement>(FOCUSABLE);
      (first ?? dialog).focus();
    });
    return () => {
      disposed = true;
      const ownedFocus =
        dialog.contains(document.activeElement) ||
        document.activeElement === document.body;
      unregister();
      if (ownedFocus && previousFocus?.isConnected) previousFocus.focus();
    };
  }, [open, depth]);

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    // Prevent React portal bubbling from reaching parent <Modal> Escape handlers.
    if (event.key === "Escape") {
      event.stopPropagation();
      return;
    }
    if (event.key !== "Tab" || !isTopOverlay(dialogRef.current)) return;
    const focusable = Array.from(
      event.currentTarget.querySelectorAll<HTMLElement>(FOCUSABLE),
    ).filter((element) => element.offsetParent !== null);
    if (focusable.length === 0) {
      event.preventDefault();
      dialogRef.current?.focus();
      return;
    }
    const first = focusable[0];
    const last = focusable.at(-1) ?? first;
    if (
      event.shiftKey &&
      (document.activeElement === first ||
        document.activeElement === event.currentTarget)
    ) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  };

  const danger = tone === "danger";
  const confirmTone = danger
    ? "bg-[var(--dt-color-danger)] text-[var(--dt-color-surface)] hover:brightness-95"
    : "bg-[var(--dt-color-primary)] text-[var(--dt-color-on-primary)] hover:brightness-95";

  return (
    <OverlayDepth.Provider value={depth}>
      <div
        data-dialog-layer=""
        data-state={closing ? "closing" : "open"}
        aria-hidden={closing || undefined}
        className={`fixed inset-0 z-confirm flex items-end justify-center bg-[var(--overlay)] p-4 backdrop-blur-[2px] sm:items-center ${
          closing ? "pointer-events-none" : ""
        }`}
        onMouseDown={
          closing
            ? undefined
            : (event) => {
                event.stopPropagation();
                if (
                  event.target === event.currentTarget &&
                  isTopOverlay(dialogRef.current) &&
                  !busy
                ) {
                  onCancel();
                }
              }
        }
        onKeyDown={closing ? undefined : handleKeyDown}
      >
        <div
          ref={dialogRef}
          role={closing ? undefined : "alertdialog"}
          aria-modal={closing ? undefined : "true"}
          aria-labelledby={closing ? undefined : titleId}
          aria-describedby={!closing && children ? bodyId : undefined}
          aria-busy={busy || undefined}
          tabIndex={-1}
          data-confirm-dialog="true"
          data-confirm-tone={tone}
          data-state={closing ? "closing" : "open"}
          className="dt-dialog-panel w-full max-w-[calc(100vw-2rem)] rounded-[var(--dt-radius-xl)] border border-[var(--dt-color-line)] bg-[var(--dt-color-surface)] p-5 text-[var(--dt-color-ink)] shadow-[var(--shadow-raised)] outline-none sm:max-w-sm"
        >
          <div className="flex items-start justify-between gap-3">
            <h2
              id={titleId}
              className="text-[length:var(--dt-text-title-3)] font-semibold leading-[var(--dt-leading-title-3)]"
            >
              {title}
            </h2>
            <button
              type="button"
              data-liquid-control="icon"
              onClick={onCancel}
              disabled={busy}
              aria-label={t("Close")}
              className="-m-2 grid h-11 w-11 shrink-0 place-items-center rounded-[var(--dt-radius-md)] text-[var(--dt-color-ink-3)] transition-colors duration-[var(--dt-duration-short)] hover:text-[var(--dt-color-ink)] hover:bg-[color-mix(in_srgb,var(--dt-color-ink)_6%,transparent)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)] disabled:opacity-40"
            >
              <X size={16} aria-hidden="true" />
            </button>
          </div>

          {children ? (
            <div
              id={bodyId}
              className="mt-2 text-[length:var(--dt-text-body)] leading-[var(--dt-leading-body)] text-[var(--dt-color-ink-2)]"
            >
              {children}
            </div>
          ) : null}

          <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <button
              type="button"
              data-liquid-control="button"
              data-modal-initial-focus
              onClick={onCancel}
              disabled={busy}
              className="inline-flex h-11 items-center justify-center rounded-[var(--dt-radius-md)] border border-[var(--dt-color-line)] px-4 text-[length:var(--dt-text-body-sm)] font-medium text-[var(--dt-color-ink)] transition-colors duration-[var(--dt-duration-short)] hover:bg-[color-mix(in_srgb,var(--dt-color-ink)_6%,transparent)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)] disabled:opacity-40"
            >
              {resolvedCancelLabel}
            </button>
            <button
              type="button"
              data-liquid-control="primary"
              onClick={onConfirm}
              disabled={busy}
              className={`inline-flex h-11 items-center justify-center gap-2 rounded-[var(--dt-radius-md)] px-4 text-[length:var(--dt-text-body-sm)] font-semibold transition-colors duration-[var(--dt-duration-short)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)] disabled:opacity-50 ${confirmTone}`}
            >
              {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
              {busy ? (busyLabel ?? confirmLabel) : confirmLabel}
            </button>
          </div>
        </div>
      </div>
    </OverlayDepth.Provider>
  );
}

export interface ConfirmDialogOptions {
  title: string;
  description?: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  tone?: "default" | "danger";
}

export function useConfirmDialog() {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [lastOptions, setLastOptions] = useState<ConfirmDialogOptions | null>(null);
  const resolverRef = useRef<((ok: boolean) => void) | null>(null);

  useEffect(() => {
    return () => {
      resolverRef.current?.(false);
      resolverRef.current = null;
    };
  }, []);

  const confirm = useCallback(
    (options: ConfirmDialogOptions): Promise<boolean> =>
      new Promise<boolean>((resolve) => {
        resolverRef.current?.(false);
        resolverRef.current = resolve;
        setLastOptions(options);
        setOpen(true);
      }),
    [],
  );

  const settle = useCallback((accepted: boolean) => {
    const resolve = resolverRef.current;
    resolverRef.current = null;
    setOpen(false);
    resolve?.(accepted);
  }, []);

  const dialog = lastOptions ? (
    <ConfirmDialog
      open={open}
      title={lastOptions.title}
      confirmLabel={lastOptions.confirmLabel ?? t("Delete")}
      cancelLabel={lastOptions.cancelLabel}
      tone={lastOptions.tone ?? "danger"}
      onConfirm={() => settle(true)}
      onCancel={() => settle(false)}
    >
      {lastOptions.description}
    </ConfirmDialog>
  ) : null;

  return { confirm, dialog };
}
