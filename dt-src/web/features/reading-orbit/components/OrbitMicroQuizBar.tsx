"use client";

import { createPortal } from "react-dom";
import Tooltip from "@/shared/ui/Tooltip";
import { Suspense, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import {
  BookmarkPlus,
  Check,
  ChevronDown,
  ChevronUp,
  Eye,
  EyeOff,
  Loader2,
  Sparkles,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { normalizeLanguage } from "@/i18n";
import {
  LazyInlineMathText as InlineMathText,
  preloadInlineMathText,
} from "@/shared/ui/LazyInlineMathText";
import {
  buildOrbitPromptSnapshot,
  fetchOrbitPrompt,
  submitOrbitAttempt,
  type OrbitPromptResponse,
  type OrbitSubmitResponse,
  type OrbitVerdict,
} from "../transport/orbit-client";

export interface OrbitMicroQuizBarProps {
  materialId: string;
  locator: number;
  materialKind?: "general" | "paper";
  workspaceId?: string;
  hidden?: boolean;
  triggerSlot?: HTMLElement | null;
}

function isAbortError(err: unknown, signal?: AbortSignal): boolean {
  if (signal?.aborted) return true;
  if (!err || typeof err !== "object") return false;
  const rec = err as { name?: unknown; code?: unknown };
  return rec.name === "AbortError" || rec.code === "request_aborted";
}

function feedbackSurfaceStyle(verdict: OrbitVerdict): {
  backgroundColor: string;
  color: string;
  borderColor: string;
} {
  if (verdict === "correct") {
    return {
      backgroundColor: "var(--success-surface)",
      color: "var(--success-foreground)",
      borderColor: "var(--success)",
    };
  }
  if (verdict === "partial" || verdict === "misconception") {
    return {
      backgroundColor: "var(--warning-surface)",
      color: "var(--warning-foreground)",
      borderColor: "var(--warning)",
    };
  }
  return {
    backgroundColor: "var(--info-surface)",
    color: "var(--info-foreground)",
    borderColor: "var(--border)",
  };
}

export function OrbitMicroQuizBar({
  materialId,
  locator,
  materialKind = "general",
  workspaceId,
  hidden = false,
  triggerSlot,
}: OrbitMicroQuizBarProps) {
  const { t, i18n } = useTranslation();
  const language = normalizeLanguage(i18n?.language);

  const [promptData, setPromptData] = useState<OrbitPromptResponse | null>(null);
  const [loadingPrompt, setLoadingPrompt] = useState(false);
  const [generatingPrompt, setGeneratingPrompt] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [answerInput, setAnswerInput] = useState("");
  const [showReference, setShowReference] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [optingIn, setOptingIn] = useState(false);
  const [submitResult, setSubmitResult] = useState<OrbitSubmitResponse | null>(
    null,
  );
  const [errorMsg, setErrorMsg] = useState("");

  const promptAbortRef = useRef<AbortController | null>(null);
  const actionAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    promptAbortRef.current?.abort();
    actionAbortRef.current?.abort();
    setExpanded(false);
    setPromptData(null);
    setAnswerInput("");
    setShowReference(false);
    setSubmitResult(null);
    setErrorMsg("");
    setGeneratingPrompt(false);
    setSubmitting(false);
    setOptingIn(false);

    if (hidden || !materialId || !Number.isFinite(locator) || locator < 1) {
      setLoadingPrompt(false);
      return;
    }

    const controller = new AbortController();
    promptAbortRef.current = controller;
    setLoadingPrompt(true);

    void fetchOrbitPrompt(materialId, locator, {
      allowLlmGenerate: false,
      language,
      signal: controller.signal,
      workspaceId,
    })
      .then((res) => {
        if (!controller.signal.aborted) {
          setPromptData(res);
        }
      })
      .catch((err) => {
        if (!isAbortError(err, controller.signal)) {
          setPromptData(null);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoadingPrompt(false);
        }
      });

    return () => {
      controller.abort();
      promptAbortRef.current?.abort();
      actionAbortRef.current?.abort();
    };
  }, [hidden, language, locator, materialId, workspaceId]);

  const handlePillClick = useCallback(async () => {
    if (generatingPrompt) return;
    if (promptData?.has_prompt) {
      setExpanded((prev) => !prev);
      return;
    }
    if (promptData?.needs_model_config) {
      setExpanded(true);
      return;
    }

    promptAbortRef.current?.abort();
    const controller = new AbortController();
    promptAbortRef.current = controller;
    setLoadingPrompt(false);
    setGeneratingPrompt(true);
    setErrorMsg("");
    setSubmitResult(null);
    setShowReference(false);

    try {
      const res = await fetchOrbitPrompt(materialId, locator, {
        allowLlmGenerate: true,
        language,
        signal: controller.signal,
        workspaceId,
      });
      if (!controller.signal.aborted) {
        setPromptData(res);
        setExpanded(true);
      }
    } catch (err) {
      if (!isAbortError(err, controller.signal)) {
        setErrorMsg(
          err instanceof Error
            ? err.message
            : t("v1_1_orbit.loadError", {
                defaultValue: "暂时无法获取本页助记题，请稍后重试。",
              }),
        );
        setExpanded(true);
      }
    } finally {
      if (!controller.signal.aborted) {
        setGeneratingPrompt(false);
      }
    }
  }, [
    generatingPrompt,
    language,
    locator,
    materialId,
    promptData,
    t,
    workspaceId,
  ]);

  const handleSubmit = useCallback(async () => {
    if (!promptData?.has_prompt || !promptData.prompt_key || submitting) return;
    actionAbortRef.current?.abort();
    const controller = new AbortController();
    actionAbortRef.current = controller;
    setSubmitting(true);
    setErrorMsg("");

    try {
      const res = await submitOrbitAttempt(
        materialId,
        locator,
        {
          prompt_key: promptData.prompt_key,
          action: "answered",
          user_answer: answerInput,
          opt_in_fsrs: false,
          language,
          prompt_snapshot: buildOrbitPromptSnapshot(promptData) ?? null,
        },
        { signal: controller.signal, workspaceId },
      );
      if (!controller.signal.aborted) {
        setSubmitResult(res);
      }
    } catch (err) {
      if (!isAbortError(err, controller.signal)) {
        setErrorMsg(
          err instanceof Error
            ? err.message
            : t("v1_1_orbit.submitError", {
                defaultValue: "提交检验失败，请稍后重试。",
              }),
        );
      }
    } finally {
      if (!controller.signal.aborted) {
        setSubmitting(false);
      }
    }
  }, [
    answerInput,
    language,
    locator,
    materialId,
    promptData,
    submitting,
    t,
    workspaceId,
  ]);

  const handleSkip = useCallback(async () => {
    if (!promptData?.has_prompt || !promptData.prompt_key || submitting) return;
    setShowReference(true);
    actionAbortRef.current?.abort();
    const controller = new AbortController();
    actionAbortRef.current = controller;
    setSubmitting(true);
    setErrorMsg("");

    try {
      const res = await submitOrbitAttempt(
        materialId,
        locator,
        {
          prompt_key: promptData.prompt_key,
          action: "skipped",
          user_answer: "",
          opt_in_fsrs: false,
          language,
          prompt_snapshot: buildOrbitPromptSnapshot(promptData) ?? null,
        },
        { signal: controller.signal, workspaceId },
      );
      if (!controller.signal.aborted) {
        setSubmitResult(res);
      }
    } catch (err) {
      if (!isAbortError(err, controller.signal)) {
        setErrorMsg(
          err instanceof Error
            ? err.message
            : t("v1_1_orbit.submitError", {
                defaultValue: "记录跳过状态失败，仍可查看参考解析。",
              }),
        );
      }
    } finally {
      if (!controller.signal.aborted) {
        setSubmitting(false);
      }
    }
  }, [language, locator, materialId, promptData, submitting, t, workspaceId]);

  const handleAddToReviewPool = useCallback(async () => {
    if (
      !promptData?.has_prompt ||
      !promptData.prompt_key ||
      submitResult?.action !== "answered" ||
      optingIn
    ) {
      return;
    }
    actionAbortRef.current?.abort();
    const controller = new AbortController();
    actionAbortRef.current = controller;
    setOptingIn(true);
    setErrorMsg("");

    try {
      const res = await submitOrbitAttempt(
        materialId,
        locator,
        {
          prompt_key: promptData.prompt_key,
          action: "answered",
          user_answer: answerInput,
          opt_in_fsrs: true,
          language,
          prompt_snapshot: buildOrbitPromptSnapshot(promptData) ?? null,
        },
        { signal: controller.signal, workspaceId },
      );
      if (!controller.signal.aborted) {
        setSubmitResult(res);
      }
    } catch (err) {
      if (!isAbortError(err, controller.signal)) {
        setErrorMsg(
          err instanceof Error
            ? err.message
            : t("v1_1_orbit.optInError", {
                defaultValue: "加入今日复习池失败，请稍后重试。",
              }),
        );
      }
    } finally {
      if (!controller.signal.aborted) {
        setOptingIn(false);
      }
    }
  }, [
    answerInput,
    language,
    locator,
    materialId,
    optingIn,
    promptData,
    submitResult,
    t,
    workspaceId,
  ]);

  if (hidden) {
    return null;
  }

  const hasPrompt = Boolean(promptData?.has_prompt && promptData.question);
  const needsModelConfig = Boolean(promptData?.needs_model_config);
  const effectiveMaterialKind = promptData?.material_kind ?? materialKind;
  const addedToReviewPool = Boolean(submitResult?.fsrs_opted_in);
  const feedbackText =
    submitResult == null
      ? ""
      : language === "en"
        ? submitResult.feedback_en || submitResult.feedback_zh
        : submitResult.feedback_zh || submitResult.feedback_en;

  const quickLabel = hasPrompt ? t("v1_1_orbit.pillHasPrompt") : t("reader.tools.recallHint");
  const trigger = triggerSlot ? createPortal(
    <Tooltip label={quickLabel} suppressed={expanded}>
      <button
        type="button"
        data-testid="orbit-pill-trigger"
        onPointerEnter={preloadInlineMathText}
        onFocus={preloadInlineMathText}
        aria-label={quickLabel}
        aria-expanded={expanded}
        onClick={() => void handlePillClick()}
        disabled={generatingPrompt}
        className="inline-flex min-h-[44px] min-w-9 items-center justify-center gap-1 rounded-lg px-1.5 text-xs font-medium text-muted-foreground hover:bg-secondary hover:text-foreground aria-expanded:text-primary pointer-coarse:min-w-11"
      >
        {generatingPrompt
          ? <Loader2 size={15} aria-hidden className="animate-spin motion-reduce:animate-none" />
          : <BookmarkPlus size={15} aria-hidden />}
        <span className="hidden 2xl:inline">{t("reader.tools.recall")}</span>
      </button>
    </Tooltip>, triggerSlot,
  ) : (
      <div className="flex items-center justify-end gap-2">
        <button
          type="button"
          data-testid="orbit-pill-trigger"
          onPointerEnter={preloadInlineMathText}
          onFocus={preloadInlineMathText}
          disabled={generatingPrompt}
          onClick={() => void handlePillClick()}
          aria-expanded={expanded}
          className={`inline-flex min-h-[44px] items-center gap-2 rounded-full border px-4 text-[12.5px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-60 ${
            hasPrompt
              ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
              : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] hover:border-[var(--primary)]"
          }`}
        >
          {generatingPrompt || loadingPrompt ? (
            <Loader2
              size={14}
              className="shrink-0 animate-spin motion-reduce:animate-none"
              aria-hidden="true"
            />
          ) : (
            <Sparkles size={14} className="shrink-0" aria-hidden="true" />
          )}
          <span>
            {generatingPrompt
              ? t("v1_1_orbit.generating", {
                  defaultValue: "正在生成本页助记题…",
                })
              : hasPrompt
                ? t("v1_1_orbit.pillHasPrompt", {
                    defaultValue: "本页助记 · 1 题",
                  })
                : t("v1_1_orbit.pillGenerate", {
                    defaultValue: "为本页轻生成 1 道助记题",
                  })}
          </span>
          {hasPrompt ? (
            expanded ? (
              <ChevronDown size={14} aria-hidden="true" />
            ) : (
              <ChevronUp size={14} aria-hidden="true" />
            )
          ) : null}
        </button>
      </div>
  );
  // In a hosted reader the collapsed control belongs in the toolbar. Keep
  // the document at full height and mount the exercise only on demand.
  if (triggerSlot !== undefined && !expanded) return triggerSlot ? trigger : null;

  const renderBar = (content: ReactNode) => (
    <section
      data-testid="orbit-micro-quiz-bar"
      aria-label={t("v1_1_orbit.regionLabel", {
        defaultValue: "本页随读助记",
      })}
      style={{
        backgroundColor: "color-mix(in srgb, var(--card) 94%, transparent)",
      }}
      className="max-h-[50%] shrink-0 overflow-y-auto border-t border-border px-3 py-2"
    >
      {content}
    </section>
  );

  // Keep the original trigger mounted while loading. In the toolbar layout
  // the entire strip belongs to the card, so it must not reserve empty space.
  const wrapCard = triggerSlot ? renderBar : (content: ReactNode) => content;
  const card = (
    <Suspense fallback={null}>
      {expanded ? wrapCard(
        <div
          data-testid="orbit-quiz-card"
          className="mx-auto w-full max-w-[68ch] bg-card px-2 py-1 text-sm text-foreground"
        >
          <div className="flex items-start justify-between gap-2 border-b border-[var(--border)] pb-2.5">
            <div className="min-w-0 flex-1 space-y-0.5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[12.5px] font-semibold text-[var(--primary)]">
                  {t("v1_1_orbit.cardTitle", {
                    defaultValue: "本页随读助记",
                  })}
                </span>
                <span className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                  {t("v1_1_orbit.pageTag", {
                    page: locator,
                    defaultValue: "第 {{page}} 页",
                  })}
                </span>
              </div>
              {promptData?.kc_name_zh ? (
                <div className="text-[12.5px] text-[var(--muted-foreground)]">
                  <InlineMathText
                    text={promptData.kc_name_zh}
                    inlineDisplayMath
                  />
                </div>
              ) : null}
            </div>
            <button
              type="button"
              data-testid="orbit-collapse-btn"
              onClick={() => setExpanded(false)}
              aria-label={t("v1_1_orbit.collapse", {
                defaultValue: "收起助记卡",
              })}
              className="inline-flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-lg text-[var(--muted-foreground)] transition-colors hover:bg-[var(--secondary)] hover:text-[var(--foreground)]"
            >
              <X size={15} aria-hidden="true" />
            </button>
          </div>

          {errorMsg ? (
            <div
              role="alert"
              className="mt-3 rounded-lg border border-[var(--destructive)] bg-[var(--background)] px-3 py-2 text-[12.5px] text-[var(--danger-text)]"
            >
              {errorMsg}
            </div>
          ) : null}

          {needsModelConfig ? (
            <div
              data-testid="orbit-needs-model-config"
              className="mt-3 space-y-2 rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-3.5 py-3 text-[13px] text-[var(--secondary-foreground)]"
            >
              <p className="leading-relaxed">
                {t("v1_1_orbit.needsModelConfig", {
                  defaultValue:
                    "当前尚未配置可用的模型服务，暂时无法为本页生成助记题。可在设置中连接模型后再试。",
                })}
              </p>
            </div>
          ) : !hasPrompt ? (
            <div className="mt-3 rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-3.5 py-3 text-[13px] text-[var(--muted-foreground)]">
              {t("v1_1_orbit.noPromptAvailable", {
                defaultValue: "本页暂无可提取的助记知识点或文本片段。",
              })}
            </div>
          ) : (
            <div className="mt-3 space-y-3">
              <div
                data-testid="orbit-question-text"
                className="text-[13.5px] font-medium leading-relaxed text-[var(--foreground)]"
              >
                <InlineMathText text={promptData?.question ?? ""} />
              </div>

              {promptData?.source_excerpt ? (
                <blockquote className="rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[12.5px] leading-relaxed text-[var(--muted-foreground)]">
                  <InlineMathText
                    text={promptData.source_excerpt}
                    inlineDisplayMath
                  />
                </blockquote>
              ) : null}

              <label className="block space-y-1.5">
                <span className="sr-only">
                  {t("v1_1_orbit.answerLabel", {
                    defaultValue: "你的简短回答",
                  })}
                </span>
                <textarea
                  data-testid="orbit-answer-input"
                  rows={2}
                  value={answerInput}
                  onChange={(event) => setAnswerInput(event.target.value)}
                  placeholder={t("v1_1_orbit.answerPlaceholder", {
                    defaultValue: "写下你的简短回答或关键公式…",
                  })}
                  className="min-h-[44px] w-full rounded-lg border border-[var(--input)] bg-[var(--background)] px-3 py-2 text-[13px] leading-relaxed text-[var(--foreground)] placeholder:text-[var(--muted-foreground)] focus:border-[var(--primary)] focus:outline-none"
                />
              </label>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  data-testid="orbit-submit-btn"
                  disabled={submitting}
                  onClick={() => void handleSubmit()}
                  className="inline-flex min-h-[44px] items-center gap-1.5 rounded-lg bg-[var(--primary)] px-4 text-[12.5px] font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-95 disabled:opacity-50"
                >
                  {submitting ? (
                    <Loader2
                      size={14}
                      className="animate-spin motion-reduce:animate-none"
                      aria-hidden="true"
                    />
                  ) : (
                    <Check size={14} aria-hidden="true" />
                  )}
                  <span>
                    {t("v1_1_orbit.submitBtn", {
                      defaultValue: "提交检验",
                    })}
                  </span>
                </button>

                <button
                  type="button"
                  data-testid="orbit-skip-btn"
                  disabled={submitting}
                  onClick={() => void handleSkip()}
                  className="inline-flex min-h-[44px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-3.5 text-[12.5px] font-medium text-[var(--secondary-foreground)] transition-colors hover:border-[var(--primary)] disabled:opacity-50"
                >
                  <span>
                    {t("v1_1_orbit.skipBtn", {
                      defaultValue: "暂跳过 · 看解析",
                    })}
                  </span>
                </button>

                <button
                  type="button"
                  data-testid="orbit-toggle-answer-btn"
                  onClick={() => setShowReference((prev) => !prev)}
                  aria-expanded={showReference}
                  className="ml-auto inline-flex min-h-[44px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 text-[12.5px] font-medium text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--foreground)]"
                >
                  {showReference ? (
                    <EyeOff size={14} aria-hidden="true" />
                  ) : (
                    <Eye size={14} aria-hidden="true" />
                  )}
                  <span>
                    {showReference
                      ? t("v1_1_orbit.hideAnswerBtn", {
                          defaultValue: "收起参考答案与解析",
                        })
                      : t("v1_1_orbit.showAnswerBtn", {
                          defaultValue: "查看参考答案与解析",
                        })}
                  </span>
                </button>
              </div>

              {submitResult ? (
                <div
                  data-testid="orbit-feedback"
                  style={feedbackSurfaceStyle(submitResult.verdict)}
                  className="space-y-2.5 rounded-lg border px-3.5 py-3 text-[12.5px]"
                >
                  <div className="leading-relaxed">
                    <InlineMathText
                      text={
                        feedbackText ||
                        t("v1_1_orbit.recordedFallback", {
                          defaultValue: "已记录本次阅读检验。",
                        })
                      }
                    />
                  </div>

                  {submitResult.action === "answered" ? (
                    <div className="flex flex-wrap items-center gap-2 pt-0.5">
                      {addedToReviewPool ? (
                        <span
                          data-testid="orbit-opted-in-badge"
                          className="inline-flex min-h-[44px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 text-[12.5px] font-medium text-[var(--success)]"
                        >
                          <Check size={14} aria-hidden="true" />
                          <span>
                            {t("v1_1_orbit.addedToReviewPool", {
                              defaultValue: "已加入今日复习池",
                            })}
                          </span>
                        </span>
                      ) : submitResult.paper_guard_suppressed ? (
                        <span
                          data-testid="orbit-paper-guard-note"
                          className="text-[12.5px] text-[var(--muted-foreground)]"
                        >
                          {submitResult.paper_guard_reason ||
                            t("v1_1_orbit.paperGuardNotice", {
                              defaultValue:
                                "当前文献模式默认不写入复习池，仅作本页助记。",
                            })}
                        </span>
                      ) : (
                        <button
                          type="button"
                          data-testid="orbit-opt-in-btn"
                          disabled={optingIn}
                          onClick={() => void handleAddToReviewPool()}
                          className="inline-flex min-h-[44px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:opacity-50"
                        >
                          {optingIn ? (
                            <Loader2
                              size={14}
                              className="animate-spin motion-reduce:animate-none"
                              aria-hidden="true"
                            />
                          ) : (
                            <BookmarkPlus size={14} aria-hidden="true" />
                          )}
                          <span>
                            {t("v1_1_orbit.addToReviewPoolBtn", {
                              defaultValue: "加入今日复习池",
                            })}
                          </span>
                        </button>
                      )}

                      {effectiveMaterialKind === "paper" &&
                      !addedToReviewPool &&
                      !submitResult.paper_guard_suppressed ? (
                        <span className="text-[12.5px] text-[var(--muted-foreground)]">
                          {t("v1_1_orbit.paperOptInHint", {
                            defaultValue: "论文资料仅在你主动点击时才加入复习池",
                          })}
                        </span>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              ) : null}

              {showReference ? (
                <div
                  data-testid="orbit-reference-panel"
                  className="space-y-2 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3.5 py-3 text-[12.5px]"
                >
                  {promptData?.expected_answer ? (
                    <div>
                      <div className="font-semibold text-[var(--foreground)]">
                        {t("v1_1_orbit.expectedAnswerLabel", {
                          defaultValue: "参考答案",
                        })}
                      </div>
                      <div className="mt-1 leading-relaxed text-[var(--foreground)]">
                        <InlineMathText text={promptData.expected_answer} />
                      </div>
                    </div>
                  ) : null}
                  {promptData?.explanation ? (
                    <div>
                      <div className="font-semibold text-[var(--foreground)]">
                        {t("v1_1_orbit.explanationLabel", {
                          defaultValue: "解析要点",
                        })}
                      </div>
                      <div className="mt-1 leading-relaxed text-[var(--muted-foreground)]">
                        <InlineMathText text={promptData.explanation} />
                      </div>
                    </div>
                  ) : null}
                </div>
              ) : null}
            </div>
          )}
        </div>
      ) : null}
    </Suspense>
  );

  const content = <>{trigger}{card}</>;
  return triggerSlot ? content : renderBar(content);
}
