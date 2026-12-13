"use client";

import { useState, type FormEvent } from "react";
import {
  ChevronDown,
  ChevronRight,
  Loader2,
  MapPin,
  MessageCircleQuestion,
  Pause,
  Play,
  Send,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { InlineMathText } from "@/shared/ui/InlineMathText";

export interface InlineInterruptQaItem {
  id: string;
  frameId: string;
  question: string;
  answer: string;
  collapsed: boolean;
  anchorId?: string | null;
  anchorNumber?: number | null;
}

export interface WhiteboardInlineQaSectionProps {
  frameIndex: number;
  composerOpen: boolean;
  asking: boolean;
  items: InlineInterruptQaItem[];
  narrationPlaying: boolean;
  wasPausedByInterrupt: boolean;
  onSubmitQuestion: (question: string) => Promise<void> | void;
  onToggleCollapse: (id: string) => void;
  onRemoveCard: (id: string) => void;
  onCloseComposer: () => void;
  onPauseNarration: () => void;
  onResumeNarration: () => void;
  onJumpToAnchor?: (anchorId: string) => void;
}

export function WhiteboardInlineQaSection({
  frameIndex,
  composerOpen,
  asking,
  items,
  narrationPlaying,
  wasPausedByInterrupt,
  onSubmitQuestion,
  onToggleCollapse,
  onRemoveCard,
  onCloseComposer,
  onPauseNarration,
  onResumeNarration,
  onJumpToAnchor,
}: WhiteboardInlineQaSectionProps) {
  const { t } = useTranslation();
  const [draft, setDraft] = useState("");

  if (!composerOpen && items.length === 0) return null;

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    const cleaned = draft.trim();
    if (!cleaned || asking) return;
    setDraft("");
    await onSubmitQuestion(cleaned);
  };

  return (
    <section
      data-testid="wb-inline-qa-section"
      data-wb-interactive="true"
      aria-label={t("whiteboard.inlineQaSectionLabel")}
      className="space-y-2.5"
    >
      {composerOpen ? (
        <div
          data-testid="wb-inline-qa-composer"
          className="rounded-[var(--dt-radius-xl)] border border-[var(--primary)] bg-[var(--card)] p-3.5"
        >
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-1.5 text-[13px] font-semibold text-[var(--primary)]">
              <MessageCircleQuestion size={14} aria-hidden="true" className="shrink-0" />
              <span>{t("whiteboard.inlineQaComposerTitle")}</span>
              {wasPausedByInterrupt && !narrationPlaying ? (
                <span
                  data-testid="wb-inline-qa-paused-pill"
                  className="rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2 py-0.5 text-[12px] font-medium text-[var(--muted-foreground)]"
                >
                  {t("whiteboard.inlineQaAudioPaused")}
                </span>
              ) : null}
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                data-testid="wb-inline-qa-resume-audio"
                onClick={narrationPlaying ? onPauseNarration : onResumeNarration}
                className="inline-flex min-h-[28px] items-center gap-1 rounded-full border border-[var(--primary)] bg-[var(--accent)] px-2.5 text-[12px] font-semibold text-[var(--accent-foreground)] transition-colors hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)]"
              >
                {narrationPlaying ? (
                  <>
                    <Pause size={12} aria-hidden="true" />
                    <span>{t("whiteboard.pauseAudio")}</span>
                  </>
                ) : (
                  <>
                    <Play size={12} aria-hidden="true" />
                    <span>{t("whiteboard.inlineQaResumeAudio")}</span>
                  </>
                )}
              </button>
              <button
                type="button"
                data-testid="wb-inline-qa-close-composer"
                onClick={onCloseComposer}
                aria-label={t("Close")}
                className="inline-flex h-7 w-7 items-center justify-center rounded-[var(--dt-radius-sm)] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
              >
                <X size={14} aria-hidden="true" />
              </button>
            </div>
          </div>

          <form
            onSubmit={(e) => void handleSubmit(e)}
            className="flex flex-wrap items-center gap-2"
          >
            <input
              type="text"
              data-testid="wb-inline-qa-input"
              maxLength={1000}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder={t("whiteboard.inlineQaPlaceholder")}
              className="min-h-[38px] min-w-[180px] flex-1 rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--background)] px-3 text-[13.5px] text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
            />
            <button
              type="submit"
              data-testid="wb-inline-qa-submit"
              disabled={asking || !draft.trim()}
              className="inline-flex min-h-[38px] shrink-0 items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3.5 text-[13px] font-semibold text-[var(--primary-foreground)] disabled:opacity-50"
            >
              {asking ? (
                <Loader2
                  size={13}
                  aria-hidden="true"
                  className="animate-spin motion-reduce:animate-none"
                />
              ) : (
                <Send size={13} aria-hidden="true" />
              )}
              <span>{t("whiteboard.inlineQaSubmit")}</span>
            </button>
          </form>
        </div>
      ) : null}

      {items.map((item) => (
        <article
          key={item.id}
          data-testid="wb-inline-qa-card"
          data-qa-collapsed={item.collapsed ? "true" : "false"}
          className="overflow-hidden rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)]"
        >
          <div className="flex items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--secondary)] px-3.5 py-2">
            <button
              type="button"
              data-testid="wb-inline-qa-toggle"
              aria-expanded={!item.collapsed}
              onClick={() => onToggleCollapse(item.id)}
              className="flex min-w-0 flex-1 items-center gap-1.5 text-left text-[13px] font-semibold text-[var(--foreground)]"
            >
              {item.collapsed ? (
                <ChevronRight
                  size={14}
                  aria-hidden="true"
                  className="shrink-0 text-[var(--muted-foreground)]"
                />
              ) : (
                <ChevronDown
                  size={14}
                  aria-hidden="true"
                  className="shrink-0 text-[var(--muted-foreground)]"
                />
              )}
              <MessageCircleQuestion
                size={13}
                aria-hidden="true"
                className="shrink-0 text-[var(--primary)]"
              />
              <span className="min-w-0 flex-1 truncate">
                <InlineMathText text={item.question} inlineDisplayMath />
              </span>
            </button>

            <div className="flex shrink-0 items-center gap-1.5">
              {!composerOpen ? (
                <button
                  type="button"
                  data-testid="wb-inline-qa-card-resume-audio"
                  onClick={narrationPlaying ? onPauseNarration : onResumeNarration}
                  className="inline-flex min-h-[26px] items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--background)] px-2 text-[12px] font-medium text-[var(--foreground-secondary)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                >
                  {narrationPlaying ? (
                    <>
                      <Pause size={11} aria-hidden="true" />
                      <span>{t("whiteboard.pauseAudio")}</span>
                    </>
                  ) : (
                    <>
                      <Play size={11} aria-hidden="true" />
                      <span>{t("whiteboard.inlineQaResumeAudio")}</span>
                    </>
                  )}
                </button>
              ) : null}
              <button
                type="button"
                data-testid="wb-inline-qa-remove"
                onClick={() => onRemoveCard(item.id)}
                aria-label={t("whiteboard.inlineQaDismiss")}
                className="inline-flex h-6 w-6 items-center justify-center rounded-[var(--dt-radius-sm)] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
              >
                <X size={13} aria-hidden="true" />
              </button>
            </div>
          </div>

          {!item.collapsed ? (
            <div
              data-testid="wb-inline-qa-body"
              className="space-y-2 px-3.5 py-3 text-[13.5px] leading-[1.6] text-[var(--foreground)]"
            >
              <Markdown content={item.answer} enableMath />
              {item.anchorId && onJumpToAnchor ? (
                <div className="flex justify-end">
                  <button
                    type="button"
                    data-testid="wb-inline-qa-locate"
                    onClick={() => onJumpToAnchor(item.anchorId!)}
                    className="inline-flex min-h-[28px] items-center gap-1 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12px] font-medium text-[var(--primary)] transition-colors hover:border-[var(--primary)]"
                  >
                    <MapPin size={12} aria-hidden="true" />
                    <span>
                      {t("whiteboard.jumpAnchorBtn", {
                        n: item.anchorNumber ?? frameIndex + 1,
                      })}
                    </span>
                  </button>
                </div>
              ) : null}
            </div>
          ) : null}
        </article>
      ))}
    </section>
  );
}

export default WhiteboardInlineQaSection;
