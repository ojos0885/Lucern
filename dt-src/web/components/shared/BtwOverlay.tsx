"use client";

import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
} from "react";
import {
  AlertCircle,
  Check,
  Copy,
  Pin,
  Send,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";

import { useReading } from "@/context/ReadingContext";
import { copyText } from "@/lib/clipboard";
import { isImeComposing } from "@/lib/ime";
import { notify } from "@/lib/notifications";
import { publishAnnotationsChange } from "@/lib/reading-annotation-sync";
import {
  saveAnnotation,
  type AnnotationDraft,
  type AnnotationItem,
} from "@/lib/reading-api";
import { askBtw, type BtwResponse } from "@/lib/session-api";
import { useImeComposing } from "@/lib/use-ime-composing";
import { InlineMathText, safeMathSlice } from "@/shared/ui/InlineMathText";

export interface BtwOverlayProps {
  open: boolean;
  onClose: () => void;
  initialQuestion?: string;
  contextExcerpt?: string;
  parentSessionId?: string | null;
  materialId?: string | null;
  locator?: number | string | null;
  stepScaffoldSessionId?: string | null;
}

interface BtwExchange {
  id: string;
  question: string;
  response: BtwResponse | null;
  error: string | null;
}

export function BtwOverlay({
  open,
  onClose,
  initialQuestion,
  contextExcerpt,
  parentSessionId,
  materialId,
  locator,
  stepScaffoldSessionId,
}: BtwOverlayProps) {
  const { t, i18n } = useTranslation();
  const readingCtx = useReading();
  const titleId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const autoSubmittedKeyRef = useRef<string | null>(null);
  const { isComposingRef, onCompositionStart, onCompositionEnd } =
    useImeComposing();

  const [exchanges, setExchanges] = useState<BtwExchange[]>([]);
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [savingNote, setSavingNote] = useState(false);

  const submitQuestion = useCallback(
    async (rawQuestion: string) => {
      const trimmed = rawQuestion.trim();
      if (!trimmed) return;
      const boundedQuestion = trimmed.slice(0, 1000);

      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      const id = `btw-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      setExchanges((prev) => [
        ...prev,
        { id, question: boundedQuestion, response: null, error: null },
      ]);
      setLoading(true);

      const language = i18n.language?.startsWith("zh") ? "zh" : "en";
      const excerpt = contextExcerpt?.trim().slice(0, 3000);
      try {
        const res = await askBtw(
          {
            question: boundedQuestion,
            ...(excerpt ? { context_excerpt: excerpt } : {}),
            ...(parentSessionId ? { parent_session_id: parentSessionId } : {}),
            ...(materialId ? { material_id: materialId } : {}),
            ...(locator != null ? { locator: String(locator) } : {}),
            ...(stepScaffoldSessionId
              ? { step_scaffold_session_id: stepScaffoldSessionId }
              : {}),
            language,
          },
          { signal: controller.signal },
        );
        if (controller.signal.aborted) return;
        setExchanges((prev) =>
          prev.map((item) =>
            item.id === id ? { ...item, response: res, error: null } : item,
          ),
        );
      } catch (err) {
        if (
          controller.signal.aborted ||
          (err instanceof DOMException && err.name === "AbortError") ||
          (err instanceof Error && err.name === "AbortError")
        ) {
          return;
        }
        const message = t("phase4_ui.btw.errorMessage", {
          defaultValue: "Could not get an answer right now. Please try again.",
        });
        setExchanges((prev) =>
          prev.map((item) =>
            item.id === id ? { ...item, error: message } : item,
          ),
        );
      } finally {
        if (abortRef.current === controller) {
          abortRef.current = null;
          setLoading(false);
        }
      }
    },
    [
      contextExcerpt,
      i18n.language,
      locator,
      materialId,
      parentSessionId,
      stepScaffoldSessionId,
      t,
    ],
  );

  useEffect(() => {
    if (!open) {
      abortRef.current?.abort();
      abortRef.current = null;
      autoSubmittedKeyRef.current = null;
      isComposingRef.current = false;
      return;
    }
    const trimmed = initialQuestion?.trim() ?? "";
    if (trimmed && autoSubmittedKeyRef.current !== trimmed) {
      autoSubmittedKeyRef.current = trimmed;
      void submitQuestion(trimmed);
    } else if (!trimmed) {
      window.requestAnimationFrame(() => {
        inputRef.current?.focus();
      });
    }
  }, [initialQuestion, isComposingRef, open, submitQuestion]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (isComposingRef.current || isImeComposing(event)) return;
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [isComposingRef, onClose, open]);

  if (!open) return null;

  const latestAnswerable = [...exchanges]
    .reverse()
    .find(
      (item) =>
        item.response &&
        item.response.status !== "error" &&
        item.response.answer.trim().length > 0,
    );

  const handleCopyPrompt = async (exchangeId: string, prompt: string) => {
    try {
      await copyText(prompt);
      setCopiedId(exchangeId);
      window.setTimeout(() => {
        setCopiedId((cur) => (cur === exchangeId ? null : cur));
      }, 2000);
    } catch {
      notify(
        t("phase4_ui.btw.errorMessage", {
          defaultValue: "Could not get an answer right now. Please try again.",
        }),
        { tone: "error" },
      );
    }
  };

  const handleSaveToNote = async () => {
    if (!latestAnswerable?.response || savingNote) return;
    const answerText = latestAnswerable.response.answer.trim();
    if (!answerText) return;
    setSavingNote(true);
    try {
      if (materialId) {
        const normalizedLocator = Math.max(1, Math.floor(Number(locator) || 1));
        const draftAnnotation: AnnotationDraft = {
          locator: normalizedLocator,
          kind: "note",
          color: "yellow",
          quote: safeMathSlice(latestAnswerable.question, 300),
          note: answerText,
        };
        if (readingCtx.material?.material_id === materialId) {
          const now = Math.floor(Date.now() / 1000);
          const optimistic: AnnotationItem = {
            annotation_id: `pending-btw-${Date.now()}`,
            locator: normalizedLocator,
            kind: "note",
            color: "yellow",
            quote: draftAnnotation.quote ?? "",
            note: draftAnnotation.note ?? "",
            rects: [],
            source_anchor: "",
            author: "user",
            created_at: now,
            updated_at: now,
          };
          const ok = await readingCtx.saveMark(draftAnnotation, optimistic);
          if (!ok) throw new Error("Failed to save note");
        } else {
          await saveAnnotation(materialId, draftAnnotation);
          publishAnnotationsChange(materialId);
        }
        notify(
          t("phase4_ui.btw.savedToNote", {
            defaultValue: "Saved to lesson notes",
          }),
          { tone: "success" },
        );
      } else {
        await copyText(`${latestAnswerable.question}\n\n${answerText}`);
        notify(
          t("phase4_ui.btw.savedToClipboard", {
            defaultValue: "Copied Q&A to clipboard",
          }),
          { tone: "success" },
        );
      }
    } catch {
      notify(
        t("phase4_ui.btw.errorMessage", {
          defaultValue: "Could not get an answer right now. Please try again.",
        }),
        { tone: "error" },
      );
    } finally {
      setSavingNote(false);
    }
  };

  const handleFormSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isComposingRef.current) return;
    if (loading || !draft.trim()) return;
    const question = draft;
    setDraft("");
    void submitQuestion(question);
  };

  const hasExchanges = exchanges.length > 0;

  return (
    <section
      role="dialog"
      aria-modal="false"
      aria-labelledby={titleId}
      data-testid="btw-overlay"
      className="fixed inset-x-3 bottom-4 z-modal-popover mx-auto flex max-w-[540px] flex-col rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--popover)] text-[var(--popover-foreground)] shadow-[var(--shadow-raised)] transition-[opacity,transform] duration-medium ease-standard motion-reduce:transition-none sm:inset-x-auto sm:right-6 sm:bottom-6 sm:w-[460px]"
    >
      <header className="flex items-center justify-between gap-2 border-b border-[var(--border)] px-4 py-2.5">
        <div className="flex min-w-0 items-center gap-2">
          <Sparkles
            size={15}
            aria-hidden="true"
            className="shrink-0 text-[var(--primary)]"
          />
          <h2
            id={titleId}
            className="truncate text-[13.5px] font-semibold text-[var(--foreground)]"
          >
            {t("phase4_ui.btw.title", {
              defaultValue: "Side question · Stay in flow",
            })}
          </h2>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          <kbd className="hidden rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--secondary)] px-1.5 py-0.5 text-xs font-medium text-[var(--muted-foreground)] sm:inline-block">
            {t("phase4_ui.btw.escHint", { defaultValue: "Esc" })}
          </kbd>
          <button
            type="button"
            data-testid="btw-close-btn"
            aria-label={t("phase4_ui.btw.closeLabel", {
              defaultValue: "Close side question",
            })}
            onClick={onClose}
            className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-[var(--dt-radius-md)] text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--secondary)] hover:text-[var(--foreground)] active:scale-[0.97] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] sm:min-h-[36px] sm:min-w-[36px]"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>
      </header>

      <div className="max-h-[48vh] space-y-3 overflow-y-auto overscroll-contain px-4 py-3">
        {contextExcerpt?.trim() ? (
          <blockquote
            data-testid="btw-context-excerpt"
            className="rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)] px-3 py-2 text-[12.5px] leading-[1.5] text-[var(--foreground-secondary)]"
          >
            <InlineMathText text={contextExcerpt.trim()} inlineDisplayMath />
          </blockquote>
        ) : null}

        {!hasExchanges ? (
          <p className="text-[13px] leading-[1.55] text-[var(--muted-foreground)]">
            {t("phase4_ui.btw.emptyPromptHint", {
              defaultValue:
                "Ask a quick question without changing your current study progress.",
            })}
          </p>
        ) : (
          <div className="space-y-3">
            {exchanges.map((item) => {
              const res = item.response;
              const isNoLlm = res?.status === "no_llm_configured";
              const isErrorStatus = res?.status === "error";
              return (
                <div key={item.id} className="space-y-2">
                  <div className="text-[13px] font-medium leading-[1.5] text-[var(--foreground)]">
                    <InlineMathText text={item.question} inlineDisplayMath />
                  </div>

                  {!res && !item.error ? (
                    <p
                      data-testid="btw-loading-text"
                      className="text-[13px] text-[var(--muted-foreground)]"
                    >
                      {t("phase4_ui.btw.asking", {
                        defaultValue: "Thinking...",
                      })}
                    </p>
                  ) : null}

                  {item.error ? (
                    <div
                      role="alert"
                      data-testid="btw-error-box"
                      className="flex items-start gap-2 rounded-[var(--dt-radius-md)] border border-[var(--destructive)] bg-[var(--card)] px-3 py-2 text-[13px] leading-[1.5] text-[var(--danger-text)]"
                    >
                      <AlertCircle
                        size={15}
                        aria-hidden="true"
                        className="mt-0.5 shrink-0"
                      />
                      <span>{item.error}</span>
                    </div>
                  ) : null}

                  {res?.spoiler_guarded ? (
                    <div
                      data-testid="btw-spoiler-banner"
                      className="flex items-start gap-2 rounded-[var(--dt-radius-md)] border border-[var(--warning)] bg-[var(--warning-surface)] px-3 py-2 text-[12.5px] leading-[1.5] text-[var(--warning-foreground)]"
                    >
                      <ShieldAlert
                        size={15}
                        aria-hidden="true"
                        className="mt-0.5 shrink-0"
                      />
                      <div className="min-w-0 flex-1">
                        <InlineMathText
                          text={
                            res.spoiler_notice ||
                            t("phase4_ui.btw.spoilerDefaultNotice", {
                              defaultValue:
                                "You are in independent practice, so the final answer is held back to protect your thinking space.",
                            })
                          }
                          inlineDisplayMath
                        />
                      </div>
                    </div>
                  ) : null}

                  {isNoLlm ? (
                    <div
                      data-testid="btw-no-llm-box"
                      className="space-y-2 rounded-[var(--dt-radius-md)] border border-[var(--warning)] bg-[var(--warning-surface)] p-3 text-[12.5px] leading-[1.5] text-[var(--warning-foreground)]"
                    >
                      <p>
                        {t("phase4_ui.btw.noLlmNotice", {
                          defaultValue:
                            "No AI model is connected yet. Copy this study-safe prompt to any web AI:",
                        })}
                      </p>
                      {res.copyable_prompt ? (
                        <pre className="max-h-32 overflow-y-auto whitespace-pre-wrap rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--card)] p-2 font-sans text-[12.5px] leading-[1.5] text-[var(--foreground)]">
                          {res.copyable_prompt}
                        </pre>
                      ) : null}
                      {res.copyable_prompt ? (
                        <button
                          type="button"
                          data-testid="btw-copy-prompt-btn"
                          onClick={() =>
                            void handleCopyPrompt(item.id, res.copyable_prompt)
                          }
                          className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3 text-xs font-medium text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] active:scale-[0.97] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] sm:min-h-[32px]"
                        >
                          {copiedId === item.id ? (
                            <Check size={13} aria-hidden="true" />
                          ) : (
                            <Copy size={13} aria-hidden="true" />
                          )}
                          <span>
                            {copiedId === item.id
                              ? t("phase4_ui.btw.promptCopied", {
                                  defaultValue: "Prompt copied",
                                })
                              : t("phase4_ui.btw.copyPrompt", {
                                  defaultValue: "Copy prompt",
                                })}
                          </span>
                        </button>
                      ) : null}
                    </div>
                  ) : null}

                  {isErrorStatus ? (
                    <div
                      role="alert"
                      data-testid="btw-error-box"
                      className="flex items-start gap-2 rounded-[var(--dt-radius-md)] border border-[var(--destructive)] bg-[var(--card)] px-3 py-2 text-[13px] leading-[1.5] text-[var(--danger-text)]"
                    >
                      <AlertCircle
                        size={15}
                        aria-hidden="true"
                        className="mt-0.5 shrink-0"
                      />
                      <div className="min-w-0 flex-1">
                        <InlineMathText
                          text={
                            res.answer ||
                            t("phase4_ui.btw.errorMessage", {
                              defaultValue:
                                "Could not get an answer right now. Please try again.",
                            })
                          }
                          inlineDisplayMath
                        />
                      </div>
                    </div>
                  ) : null}

                  {res && !isNoLlm && !isErrorStatus && res.answer ? (
                    <div className="space-y-1.5">
                      <div
                        data-testid="btw-answer-text"
                        className="text-[14px] leading-[1.65] text-[var(--foreground)]"
                      >
                        <InlineMathText text={res.answer} inlineDisplayMath />
                      </div>
                      {res.source === "prebaked_offline" ? (
                        <div className="flex justify-end">
                          <span
                            data-testid="btw-instant-offline-badge"
                            className="inline-flex items-center rounded-[var(--dt-radius-sm)] bg-[var(--muted)] px-1.5 py-0.5 text-[11px] text-[var(--muted-foreground)]"
                          >
                            {t("phase4_5.btw.instantOfflineBadge")}
                          </span>
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>
        )}
      </div>

      <footer className="space-y-2 border-t border-[var(--border)] px-4 py-2.5">
        {latestAnswerable ? (
          <div className="flex items-center justify-end">
            <button
              type="button"
              data-testid="btw-save-note-btn"
              disabled={savingNote}
              onClick={() => void handleSaveToNote()}
              className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)] px-3 text-xs font-medium text-[var(--foreground-secondary)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] active:scale-[0.97] disabled:opacity-60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] sm:min-h-[32px]"
            >
              <Pin size={13} aria-hidden="true" />
              <span>
                {t("phase4_ui.btw.saveToNote", {
                  defaultValue: "Save to lesson notes",
                })}
              </span>
            </button>
          </div>
        ) : null}

        <form onSubmit={handleFormSubmit} className="flex items-center gap-2">
          <input
            ref={inputRef}
            type="text"
            data-testid="btw-followup-input"
            maxLength={1000}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onCompositionStart={onCompositionStart}
            onCompositionEnd={onCompositionEnd}
            onKeyDown={(event) => {
              if (
                (event.key === "Enter" ||
                  event.code === "Enter" ||
                  event.code === "NumpadEnter" ||
                  event.key === "Process") &&
                (isComposingRef.current || isImeComposing(event))
              ) {
                event.preventDefault();
              }
            }}
            placeholder={
              hasExchanges
                ? t("phase4_ui.btw.followupPlaceholder", {
                    defaultValue: "Ask a follow-up...",
                  })
                : t("phase4_ui.btw.initialPlaceholder", {
                    defaultValue: "Ask a side question...",
                  })
            }
            aria-label={
              hasExchanges
                ? t("phase4_ui.btw.followupPlaceholder", {
                    defaultValue: "Ask a follow-up...",
                  })
                : t("phase4_ui.btw.initialPlaceholder", {
                    defaultValue: "Ask a side question...",
                  })
            }
            className="min-h-[44px] min-w-0 flex-1 rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--card)] px-3 text-[13.5px] text-[var(--foreground)] placeholder:text-[var(--muted-foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] sm:min-h-[38px]"
          />
          <button
            type="submit"
            data-testid="btw-submit-btn"
            disabled={loading || !draft.trim()}
            className="inline-flex min-h-[44px] shrink-0 items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3 text-xs font-medium text-[var(--primary-foreground)] transition-[opacity,transform] duration-150 motion-reduce:transition-none hover:opacity-90 active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] sm:min-h-[38px]"
          >
            <Send size={13} aria-hidden="true" />
            <span>
              {t("phase4_ui.btw.askButton", { defaultValue: "Ask" })}
            </span>
          </button>
        </form>
      </footer>
    </section>
  );
}
