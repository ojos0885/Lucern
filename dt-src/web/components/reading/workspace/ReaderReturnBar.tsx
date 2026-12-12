"use client";

import { useCallback, useEffect } from "react";
import { useRouter } from "next/navigation";
import { ArrowLeft, X } from "lucide-react";
import { useTranslation } from "react-i18next";

/**
 * The way back from a citation.
 *
 * A citation click opens the reader, and until now the only trail back was the
 * header's back arrow — which goes to the conversation but loses *where* in it
 * the learner was. This bar names the page the citation pointed at and returns
 * to the exact message, with the card that started the trip ringed on arrival.
 *
 * Rules it holds to:
 *
 * - **Only for citation arrivals.** It renders only when the parked hand-off
 *   says `from: "chat"` and carries a session; a reader opened from the
 *   library never sees it.
 * - **In flow, never over the page.** It is a row under the toolbar, so it
 *   takes height instead of covering the document the way an overlay would.
 * - **Keyboard first.** The whole strip is one button, the dismiss control is
 *   a second, and Escape closes it from anywhere in the reader.
 * - **No motion of its own beyond the shared entrance token**, which the
 *   reduced-motion rule turns into an instant swap.
 */
export function ReaderReturnBar({
  sessionId,
  page,
  messageId,
  returnHref,
  label,
  onDismiss,
}: {
  sessionId?: string;
  page: number;
  messageId?: number;
  /** T11: return to the question bank instead of the conversation. */
  returnHref?: string;
  label?: string;
  onDismiss: () => void;
}) {
  const { t } = useTranslation();
  const router = useRouter();
  const pageLabel = page > 0 ? t("Page {{page}}", { page }) : "";

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented || event.isComposing || event.repeat) return;
      if (document.querySelector('[aria-modal="true"], [role="menu"], [role="listbox"]')) return;
      event.stopPropagation();
      onDismiss();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onDismiss]);

  const goBack = useCallback(() => {
    if (returnHref) {
      router.push(returnHref);
      return;
    }
    if (!sessionId) return;
    const params = new URLSearchParams();
    if (messageId) params.set("focus", String(messageId));
    if (page > 0) params.set("focusPage", String(page));
    const query = params.toString();
    router.push(`/chat/${sessionId}${query ? `?${query}` : ""}`);
  }, [messageId, page, returnHref, router, sessionId]);

  return (
    <div
      data-reader-return-bar="true"
      className="dt-detail-in flex h-8 shrink-0 items-center gap-1.5 border-b border-[var(--dt-color-line)] bg-[var(--dt-color-surface)] px-2.5 text-[12px]"
    >
      <button
        type="button"
        onClick={goBack}
        className="flex min-w-0 flex-1 items-center gap-1.5 rounded-md px-1 py-0.5 text-left text-[var(--dt-color-ink)] transition-colors duration-[var(--dt-duration-short)] hover:bg-[color-mix(in_srgb,var(--dt-color-ink)_6%,transparent)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)]"
      >
        <ArrowLeft size={13} className="shrink-0 text-[var(--dt-color-ink-3)]" aria-hidden="true" />
        <span className="truncate font-medium">{label || t("Back to conversation")}</span>
        {pageLabel ? (
          <span className="shrink-0 text-[var(--dt-color-ink-3)]">· {pageLabel}</span>
        ) : null}
      </button>
      <button
        type="button"
        onClick={onDismiss}
        aria-label={t("Close")}
        className="flex size-6 shrink-0 items-center justify-center rounded-md text-[var(--dt-color-ink-3)] transition-colors duration-[var(--dt-duration-short)] hover:bg-[color-mix(in_srgb,var(--dt-color-ink)_6%,transparent)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)]"
      >
        <X size={12} aria-hidden="true" />
      </button>
    </div>
  );
}

export default ReaderReturnBar;
