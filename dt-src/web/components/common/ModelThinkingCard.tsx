"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { BrainCircuit, ChevronDown, Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";

import { extractReasoningMilestones } from "@/lib/reasoning-milestones";
import MarkdownRenderer from "./MarkdownRenderer";
import ReasoningMilestoneRail from "./ReasoningMilestoneRail";

interface ModelThinkingCardProps {
  /** Inner text of a single <think>...</think> block (already trimmed). */
  content: string;
  /**
   * False while the model is still streaming inside the open <think> tag.
   * Compact extracted milestones update live; raw scratchpad prose mounts only
   * when explicitly opened.
   */
  closed: boolean;
}

/**
 * Collapsible card that distills a reasoning model's `<think>` scratchpad into
 * a minimalist live milestone checklist while keeping the full raw trace tucked
 * behind an explicit disclosure click.
 *
 * Behaviour:
 *  - Raw reasoning prose stays folded by default during streaming and after completion.
 *  - When structured or multi-stage reasoning checkpoints emerge, a compact
 *    milestone checklist renders beneath the header so the learner sees live
 *    progress at a glance.
 *  - Once the user toggles the card themselves, their preference wins for
 *    the rest of the message lifetime.
 */
export default function ModelThinkingCard({
  content,
  closed,
}: ModelThinkingCardProps) {
  const { t } = useTranslation();
  const [userToggled, setUserToggled] = useState<boolean | null>(null);
  const detailsRef = useRef<HTMLDetailsElement>(null);

  const open = userToggled ?? false;

  const milestones = useMemo(
    () => extractReasoningMilestones(content, { closed }),
    [content, closed],
  );

  // Keep the underlying <details> element in sync with our derived `open`
  // state. We do not bind `open` as a controlled prop because React strips
  // the boolean attribute on `false`, which races with the browser's
  // built-in toggle handling and produces a flicker the first time `closed`
  // flips during streaming.
  useEffect(() => {
    const el = detailsRef.current;
    if (el && el.open !== open) {
      el.open = open;
    }
  }, [open]);

  const handleToggle = (event: React.SyntheticEvent<HTMLDetailsElement>) => {
    const next = event.currentTarget.open;
    if (next !== open) {
      setUserToggled(next);
    }
  };

  const hasBody = content.trim().length > 0;
  const placeholder = `${t("Thinking...")}`;

  return (
    <div className="my-3 overflow-hidden rounded-xl border border-border/60 bg-card/40 transition-colors hover:border-[var(--border)]">
      <details
        ref={detailsRef}
        onToggle={handleToggle}
        className="group/think"
      >
        <summary className="flex cursor-pointer list-none items-center gap-2 px-3 py-2 text-[12px] font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)] [&::-webkit-details-marker]:hidden">
          <ChevronDown
            size={12}
            strokeWidth={1.8}
            className="shrink-0 opacity-70 transition-transform group-open/think:rotate-180"
          />
          <BrainCircuit
            size={12}
            strokeWidth={1.6}
            className="shrink-0 opacity-80"
          />
          <span className="tracking-wide">{t("Model thinking")}</span>
          {!closed && (
            <Loader2
              size={11}
              strokeWidth={1.8}
              className="ml-1 animate-spin text-muted-foreground/70 motion-reduce:animate-none"
            />
          )}
        </summary>
        {open && (
          <div className="max-h-60 overflow-y-auto overscroll-contain border-t border-border/40 bg-background/40 px-3 py-2">
            {hasBody ? (
              <MarkdownRenderer content={content} variant="trace" />
            ) : (
              <div className="text-[11px] italic text-muted-foreground/70">
                {placeholder}
              </div>
            )}
          </div>
        )}
      </details>
      {!open && milestones.length > 0 && (
        <div className="border-t border-border/35 px-3 py-2.5">
          <ReasoningMilestoneRail
            milestones={milestones}
            onExpand={() => setUserToggled(true)}
            expandLabel={t("Model thinking")}
          />
        </div>
      )}
    </div>
  );
}
