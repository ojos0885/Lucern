"use client";

import { Quote, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import Tooltip from "@/shared/ui/Tooltip";

/** The rule-and-words look every quoted passage shares, sent or not. */
export const QUOTE_RULE_CLASS =
  "border-l-2 border-[color-mix(in_srgb,var(--primary)_45%,transparent)] pl-2.5 text-[12.5px] leading-relaxed text-[var(--muted-foreground)]";

/**
 * A passage the next message is about, inside the box it will be sent from.
 *
 * Drawn the way the sent bubble draws it (a rule and the words, no card), so
 * the quote looks the same before and after it goes.
 */
export function QuotedPassage({
  quote,
  sourceLabel,
  onRemove,
}: {
  quote: string;
  sourceLabel?: string;
  onRemove: () => void;
}) {
  const { t } = useTranslation();
  return (
    <div
      data-testid="quoted-passage-bar"
      className="flex items-start gap-1.5 px-4 pt-3"
    >
      <div className={`min-w-0 flex-1 ${QUOTE_RULE_CLASS}`}>
        {sourceLabel ? (
          <div className="mb-0.5 flex items-center gap-1 text-xs font-medium text-[var(--foreground)]">
            <Quote size={11} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
            <span className="truncate">{sourceLabel}</span>
          </div>
        ) : null}
        <p className="line-clamp-2 whitespace-pre-line">
          <InlineMathText text={quote} inlineDisplayMath />
        </p>
      </div>
      <Tooltip label={t("chatQuote.clearQuote")}>
        <button
          type="button"
          data-testid="clear-quote-btn"
          aria-label={t("chatQuote.clearQuote")}
          onClick={onRemove}
          className="-mr-1 inline-flex size-6 shrink-0 items-center justify-center rounded-md text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
        >
          <X size={12} aria-hidden="true" />
        </button>
      </Tooltip>
    </div>
  );
}
