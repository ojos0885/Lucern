"use client";

import { useId, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Loader2, X } from "lucide-react";
import { useTranslation } from "react-i18next";

import { useModalDialog } from "@/hooks/useModalDialog";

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
 * `window.confirm()` prompts. Closes on Escape and on overlay click; the
 * cancel button takes initial focus so a stray Enter never triggers a
 * destructive action, and focus returns to whatever opened it.
 *
 * Everything is DESIGN.md-tokened (`--dt-*`): the dialog is a `surface`
 * card, body copy is `ink-2`, and the destructive action is the only filled
 * `danger` element on screen. The `alertdialog` role makes screen readers
 * announce the title and the consequence together.
 */
export function ConfirmDialog({ open, ...props }: ConfirmDialogProps) {
  // Mounted only while open: `useModalDialog` installs its trap, initial
  // focus and focus restoration on mount, so it must not survive a close.
  if (!open || typeof document === "undefined") return null;
  return createPortal(<ConfirmDialogBody {...props} />, document.body);
}

function ConfirmDialogBody({
  title,
  children,
  confirmLabel,
  cancelLabel,
  tone = "default",
  busy = false,
  busyLabel,
  onConfirm,
  onCancel,
}: Omit<ConfirmDialogProps, "open">) {
  const { t } = useTranslation();
  const resolvedCancelLabel = cancelLabel ?? t("Cancel");
  const titleId = useId();
  const bodyId = useId();
  const dialogRef = useModalDialog(onCancel, busy);

  const danger = tone === "danger";
  const confirmTone = danger
    ? "bg-[var(--dt-color-danger)] text-[var(--dt-color-surface)] hover:brightness-95"
    : "bg-[var(--dt-color-primary)] text-[var(--dt-color-on-primary)] hover:brightness-95";

  return (
    <div
      className="fixed inset-0 z-[130] flex items-end justify-center bg-[var(--overlay)] p-4 backdrop-blur-[2px] sm:items-center"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !busy) onCancel();
      }}
    >
      <div
        ref={dialogRef}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={children ? bodyId : undefined}
        aria-busy={busy || undefined}
        tabIndex={-1}
        data-confirm-dialog="true"
        data-confirm-tone={tone}
        className="animate-pop-in w-full max-w-[calc(100vw-2rem)] rounded-[var(--dt-radius-2xl)] border border-[var(--dt-color-line)] bg-[var(--dt-color-surface)] p-5 text-[var(--dt-color-ink)] shadow-[var(--shadow-raised)] outline-none sm:max-w-sm"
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
  );
}
