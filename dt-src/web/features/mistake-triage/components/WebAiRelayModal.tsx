"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Check,
  Copy,
  Eye,
  Loader2,
  ShieldCheck,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { normalizeLanguage } from "@/i18n";
import { Dialog } from "@/shared/ui/Dialog";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  buildWebAiRelayPrompt,
  importWebAiRelayReply,
  type WebAiRelayImportResponse,
  type WebAiRelayPromptResponse,
  type WebAiRelayStrategy,
} from "../transport/mistake-triage-client";

export interface WebAiRelayModalProps {
  isOpen: boolean;
  onClose: () => void;
  entryId?: number | null;
  kcId?: string;
  materialId?: string;
  locator?: number | null;
  question?: string;
  userAnswer?: string;
  workspaceId?: string;
  onImported?: (response: WebAiRelayImportResponse) => void;
}

function isAbortError(err: unknown, signal?: AbortSignal): boolean {
  if (signal?.aborted) return true;
  if (!err || typeof err !== "object") return false;
  const rec = err as { name?: unknown; code?: unknown };
  return rec.name === "AbortError" || rec.code === "request_aborted";
}

export function WebAiRelayModal({
  isOpen,
  onClose,
  entryId = null,
  kcId = "",
  materialId = "",
  locator = null,
  question = "",
  userAnswer = "",
  workspaceId,
  onImported,
}: WebAiRelayModalProps) {
  const { t, i18n } = useTranslation();
  const language = normalizeLanguage(i18n?.language);

  const [step, setStep] = useState<1 | 2>(1);
  const [strategy, setStrategy] = useState<WebAiRelayStrategy>("hint_first");
  const [promptData, setPromptData] = useState<WebAiRelayPromptResponse | null>(null);
  const [loadingPrompt, setLoadingPrompt] = useState(false);
  const [promptError, setPromptError] = useState("");
  const [copiedPrompt, setCopiedPrompt] = useState(false);

  const [rawReply, setRawReply] = useState("");
  const [showLivePreview, setShowLivePreview] = useState(true);
  const [applyToWiki, setApplyToWiki] = useState(true);
  const [applyToMistake, setApplyToMistake] = useState(() => Boolean(entryId));
  const [stageFlashcard, setStageFlashcard] = useState(false);

  const [importing, setImporting] = useState(false);
  const [importError, setImportError] = useState("");
  const [importResult, setImportResult] = useState<WebAiRelayImportResponse | null>(null);

  const promptAbortRef = useRef<AbortController | null>(null);
  const importAbortRef = useRef<AbortController | null>(null);

  const loadPrompt = useCallback(
    async (selectedStrategy: WebAiRelayStrategy) => {
      promptAbortRef.current?.abort();
      const controller = new AbortController();
      promptAbortRef.current = controller;

      setLoadingPrompt(true);
      setPromptError("");
      setCopiedPrompt(false);

      try {
        const res = await buildWebAiRelayPrompt(
          {
            entry_id: entryId,
            kc_id: kcId,
            material_id: materialId,
            locator,
            strategy: selectedStrategy,
            question,
            user_answer: userAnswer,
            language: language === "en" ? "en" : "zh",
          },
          { signal: controller.signal, workspaceId },
        );
        if (!controller.signal.aborted) {
          setPromptData(res);
        }
      } catch (err) {
        if (!isAbortError(err, controller.signal)) {
          setPromptError(
            err instanceof Error
              ? err.message
              : t("v1_1_triage.relay.promptError", {
                  defaultValue: "生成接力提示词失败，请重试。",
                }),
          );
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoadingPrompt(false);
        }
      }
    },
    [entryId, kcId, language, locator, materialId, question, t, userAnswer, workspaceId],
  );

  useEffect(() => {
    if (!isOpen) {
      promptAbortRef.current?.abort();
      importAbortRef.current?.abort();
      return;
    }
    setStep(1);
    setApplyToWiki(true);
    setApplyToMistake(Boolean(entryId));
    setStageFlashcard(false);
    setRawReply("");
    setImportError("");
    setImportResult(null);
    void loadPrompt(strategy);

    return () => {
      promptAbortRef.current?.abort();
      importAbortRef.current?.abort();
    };
    // Intentionally reset & load when modal opens or question context changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, entryId, kcId, materialId, locator]);

  const handleStrategyChange = useCallback(
    (nextStrategy: WebAiRelayStrategy) => {
      setStrategy(nextStrategy);
      void loadPrompt(nextStrategy);
    },
    [loadPrompt],
  );

  const handleCopyPrompt = useCallback(async () => {
    const text = promptData?.prompt_text ?? "";
    if (!text) return;
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      setCopiedPrompt(true);
    } catch {
      setPromptError(
        t("v1_1_triage.relay.copyFailed", {
          defaultValue: "自动复制受限，请手动全选下方提示词复制。",
        }),
      );
    }
  }, [promptData?.prompt_text, t]);

  const handleImport = useCallback(async () => {
    const trimmed = rawReply.trim();
    if (!trimmed || importing) return;

    importAbortRef.current?.abort();
    const controller = new AbortController();
    importAbortRef.current = controller;

    setImporting(true);
    setImportError("");
    setImportResult(null);

    try {
      const res = await importWebAiRelayReply(
        {
          raw_reply: trimmed,
          prompt_digest: promptData?.prompt_digest ?? "",
          strategy,
          entry_id: entryId,
          kc_id: kcId,
          material_id: materialId,
          locator,
          apply_to_wiki: applyToWiki,
          apply_to_mistake: Boolean(entryId && applyToMistake),
          stage_flashcard: stageFlashcard,
        },
        { signal: controller.signal, workspaceId },
      );
      if (!controller.signal.aborted) {
        setImportResult(res);
        if (!res.injection_blocked) {
          onImported?.(res);
        }
      }
    } catch (err) {
      if (!isAbortError(err, controller.signal)) {
        setImportError(
          err instanceof Error
            ? err.message
            : t("v1_1_triage.relay.importError", {
                defaultValue: "导入外部解析失败，请检查内容后重试。",
              }),
        );
      }
    } finally {
      if (!controller.signal.aborted) {
        setImporting(false);
      }
    }
  }, [
    applyToMistake,
    applyToWiki,
    entryId,
    importing,
    kcId,
    locator,
    materialId,
    onImported,
    promptData?.prompt_digest,
    rawReply,
    stageFlashcard,
    strategy,
    t,
    workspaceId,
  ]);

  const strategies: Array<{
    value: WebAiRelayStrategy;
    label: string;
    desc: string;
  }> = [
    {
      value: "hint_first",
      label: t("v1_1_triage.relay.strategyHintFirst", {
        defaultValue: "防剧透思路提示",
      }),
      desc: t("v1_1_triage.relay.strategyHintFirstDesc", {
        defaultValue: "先拆关键切入点与 2 步线索，不直接给答案",
      }),
    },
    {
      value: "full_analysis",
      label: t("v1_1_triage.relay.strategyFullAnalysis", {
        defaultValue: "完整分步精析",
      }),
      desc: t("v1_1_triage.relay.strategyFullAnalysisDesc", {
        defaultValue: "展示完整推导步骤、定理依据与最终答案",
      }),
    },
    {
      value: "mistake_diagnosis",
      label: t("v1_1_triage.relay.strategyMistakeDiagnosis", {
        defaultValue: "错因定位与避坑",
      }),
      desc: t("v1_1_triage.relay.strategyMistakeDiagnosisDesc", {
        defaultValue: "对照我的作答指出哪一步跑偏及同源防坑",
      }),
    },
  ];

  const providers = promptData?.suggested_providers?.length
    ? promptData.suggested_providers
    : ["ChatGPT", "DeepSeek", "Claude", "Kimi"];

  return (
    <Dialog
      open={isOpen}
      onClose={onClose}
      size="lg"
      busy={importing}
      title={t("v1_1_triage.relay.modalTitle", {
        defaultValue: "免 Key 网页 AI 接力",
      })}
      description={t("v1_1_triage.relay.modalSubtitle", {
        defaultValue:
          "无需本地配置 API Key：复制提示词到网页端对话，再将回复粘贴回本地安全入档。",
      })}
      closeLabel={t("v1_1_triage.relay.closeBtn", {
        defaultValue: "关闭接力窗口",
      })}
      footer={
        <div className="flex w-full items-center justify-between gap-2 text-[12.5px] text-[var(--muted-foreground)]">
          <span>
            {t("v1_1_triage.relay.footerGuarantee", {
              defaultValue: "仅作外援笔记整理，绝不伪造独立做对记录或污染复习队列。",
            })}
          </span>
        </div>
      }
    >
      <div data-testid="web-ai-relay-modal" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-3">
          {/* 2-step switcher */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              data-testid="relay-step-1-tab"
              onClick={() => setStep(1)}
              className={`inline-flex min-h-[44px] items-center gap-2 rounded-[var(--dt-radius-md)] border px-3 text-[12.5px] font-medium transition-colors ${
                step === 1
                  ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                  : "border-transparent text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              }`}
            >
              <span className="tabular-nums">1</span>
              <span>
                {t("v1_1_triage.relay.step1Title", {
                  defaultValue: "生成并复制提示词",
                })}
              </span>
            </button>
            <ArrowRight size={14} className="text-[var(--muted-foreground)]" aria-hidden="true" />
            <button
              type="button"
              data-testid="relay-step-2-tab"
              onClick={() => setStep(2)}
              className={`inline-flex min-h-[44px] items-center gap-2 rounded-[var(--dt-radius-md)] border px-3 text-[12.5px] font-medium transition-colors ${
                step === 2
                  ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                  : "border-transparent text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              }`}
            >
              <span className="tabular-nums">2</span>
              <span>
                {t("v1_1_triage.relay.step2Title", {
                  defaultValue: "粘贴回复与安全入档",
                })}
              </span>
            </button>
          </div>

          <span
            data-testid="relay-honest-mastery-badge"
            className="inline-flex items-center gap-1 rounded-full border border-[var(--info)] bg-[var(--info-surface)] px-2.5 py-0.5 text-[12.5px] font-medium text-[var(--info-foreground)]"
          >
            <ShieldCheck size={13} aria-hidden="true" />
            <span>
              {t("v1_1_triage.relay.honestBadge", {
                defaultValue: "外援参考 · 不计入独立掌握度",
              })}
            </span>
          </span>
        </div>

        <div className="space-y-4">
          {step === 1 ? (
            <>
              <div className="space-y-2">
                <p className="text-[12.5px] font-semibold text-[var(--foreground)]">
                  {t("v1_1_triage.relay.strategyLabel", {
                    defaultValue: "选择接力引导策略",
                  })}
                </p>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                  {strategies.map((item) => {
                    const active = strategy === item.value;
                    return (
                      <button
                        key={item.value}
                        type="button"
                        data-testid={`relay-strategy-${item.value}`}
                        aria-pressed={active}
                        onClick={() => handleStrategyChange(item.value)}
                        className={`flex min-h-[44px] flex-col items-start gap-1 rounded-[var(--dt-radius-lg)] border p-3 text-left transition-colors ${
                          active
                            ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                            : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-[var(--primary)]"
                        }`}
                      >
                        <span className="text-[13px] font-semibold">{item.label}</span>
                        <span className="text-[12.5px] leading-snug text-[var(--muted-foreground)]">
                          {item.desc}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>

              {promptError ? (
                <div
                  role="alert"
                  className="rounded-[var(--dt-radius-lg)] border border-[var(--destructive)] bg-[var(--background)] px-3.5 py-2.5 text-[12.5px] text-[var(--danger-text)]"
                >
                  {promptError}
                </div>
              ) : null}

              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[12.5px] font-semibold text-[var(--foreground)]">
                    {t("v1_1_triage.relay.promptBoxLabel", {
                      defaultValue: "防剧透接力提示词",
                    })}
                  </span>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {providers.map((provider) => (
                      <span
                        key={provider}
                        className="rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-0.5 text-[12.5px] text-[var(--secondary-foreground)]"
                      >
                        {provider}
                      </span>
                    ))}
                  </div>
                </div>

                {loadingPrompt ? (
                  <div className="flex min-h-[160px] items-center justify-center gap-2 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-4 text-[13px] text-[var(--muted-foreground)]">
                    <Loader2
                      size={16}
                      className="animate-spin motion-reduce:animate-none"
                      aria-hidden="true"
                    />
                    <span>
                      {t("v1_1_triage.relay.generatingPrompt", {
                        defaultValue: "正在拼装题目上下文与防剧透约束…",
                      })}
                    </span>
                  </div>
                ) : (
                  <textarea
                    readOnly
                    data-testid="relay-prompt-textarea"
                    rows={7}
                    value={promptData?.prompt_text ?? ""}
                    aria-label={t("v1_1_triage.relay.promptTextareaAria", {
                      defaultValue: "生成的接力提示词",
                    })}
                    className="w-full rounded-[var(--dt-radius-lg)] border border-[var(--input)] bg-[var(--background)] p-3 font-mono text-[12.5px] leading-relaxed text-[var(--foreground)] focus:border-[var(--primary)] focus:outline-none"
                  />
                )}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                <button
                  type="button"
                  data-testid="relay-copy-prompt-btn"
                  disabled={loadingPrompt || !promptData?.prompt_text}
                  onClick={() => void handleCopyPrompt()}
                  className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)] px-4 text-[13px] font-medium text-[var(--secondary-foreground)] transition-colors hover:border-[var(--primary)] disabled:opacity-50"
                >
                  {copiedPrompt ? (
                    <Check size={15} className="text-[var(--success)]" aria-hidden="true" />
                  ) : (
                    <Copy size={15} aria-hidden="true" />
                  )}
                  <span>
                    {copiedPrompt
                      ? t("v1_1_triage.relay.copiedBtn", {
                          defaultValue: "已复制提示词",
                        })
                      : t("v1_1_triage.relay.copyBtn", {
                          defaultValue: "一键复制提示词",
                        })}
                  </span>
                </button>

                <button
                  type="button"
                  data-testid="relay-next-step-btn"
                  onClick={() => setStep(2)}
                  className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 text-[13px] font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-95"
                >
                  <span>
                    {t("v1_1_triage.relay.nextStepBtn", {
                      defaultValue: "下一步：粘贴外部 AI 回复",
                    })}
                  </span>
                  <ArrowRight size={15} aria-hidden="true" />
                </button>
              </div>
            </>
          ) : (
            <>
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label
                    htmlFor="web-ai-relay-reply-input"
                    className="text-[12.5px] font-semibold text-[var(--foreground)]"
                  >
                    {t("v1_1_triage.relay.pasteReplyLabel", {
                      defaultValue: "粘贴网页 AI 返回的解析内容",
                    })}
                  </label>
                  <button
                    type="button"
                    data-testid="relay-toggle-preview-btn"
                    onClick={() => setShowLivePreview((prev) => !prev)}
                    aria-pressed={showLivePreview}
                    className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 text-[12.5px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--foreground)]"
                  >
                    <Eye size={14} aria-hidden="true" />
                    <span>
                      {t("v1_1_triage.relay.livePreviewToggle", {
                        defaultValue: "实时公式预览",
                      })}
                    </span>
                  </button>
                </div>

                <textarea
                  id="web-ai-relay-reply-input"
                  data-testid="relay-reply-input"
                  rows={6}
                  value={rawReply}
                  onChange={(event) => setRawReply(event.target.value)}
                  placeholder={t("v1_1_triage.relay.pastePlaceholder", {
                    defaultValue:
                      "将外部 AI 的回复完整粘贴到这里（支持 Markdown 与 $LaTeX$ 公式，导入前会自动做安全扫描）…",
                  })}
                  className="w-full rounded-[var(--dt-radius-lg)] border border-[var(--input)] bg-[var(--background)] p-3 text-[13px] leading-relaxed text-[var(--foreground)] placeholder:text-[var(--muted-foreground)] focus:border-[var(--primary)] focus:outline-none"
                />
              </div>

              {showLivePreview && rawReply.trim() ? (
                <div
                  data-testid="relay-live-katex-preview"
                  className="space-y-1.5 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3.5"
                >
                  <div className="text-[12.5px] font-semibold text-[var(--muted-foreground)]">
                    {t("v1_1_triage.relay.previewHeading", {
                      defaultValue: "排版与公式预览",
                    })}
                  </div>
                  <div className="max-h-[180px] overflow-y-auto whitespace-pre-wrap text-[13.5px] leading-relaxed text-[var(--foreground)]">
                    <InlineMathText text={rawReply} />
                  </div>
                </div>
              ) : null}

              <div className="space-y-2 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3.5">
                <p className="text-[12.5px] font-semibold text-[var(--foreground)]">
                  {t("v1_1_triage.relay.destinationsTitle", {
                    defaultValue: "选择入档去向（显式勾选才会写入）",
                  })}
                </p>

                <label className="flex min-h-[44px] cursor-pointer items-center gap-2.5 text-[13px]">
                  <input
                    type="checkbox"
                    data-testid="relay-dest-wiki"
                    checked={applyToWiki}
                    onChange={(event) => setApplyToWiki(event.target.checked)}
                    className="h-4 w-4 accent-[var(--primary)]"
                  />
                  <span>
                    {t("v1_1_triage.relay.destWikiLabel", {
                      defaultValue: "记入知识档案对应主题页（标注为外部参考）",
                    })}
                  </span>
                </label>

                <label
                  className={`flex min-h-[44px] items-center gap-2.5 text-[13px] ${
                    entryId ? "cursor-pointer" : "cursor-not-allowed opacity-55"
                  }`}
                >
                  <input
                    type="checkbox"
                    data-testid="relay-dest-mistake"
                    checked={Boolean(entryId && applyToMistake)}
                    disabled={!entryId}
                    onChange={(event) => setApplyToMistake(event.target.checked)}
                    className="h-4 w-4 accent-[var(--primary)]"
                  />
                  <span>
                    {t("v1_1_triage.relay.destMistakeLabel", {
                      defaultValue: "追加到本题错题解析（保留原有笔记，绝不覆盖）",
                    })}
                  </span>
                </label>

                <label className="flex min-h-[44px] cursor-pointer items-center gap-2.5 text-[13px]">
                  <input
                    type="checkbox"
                    data-testid="relay-dest-flashcard"
                    checked={stageFlashcard}
                    onChange={(event) => setStageFlashcard(event.target.checked)}
                    className="h-4 w-4 accent-[var(--primary)]"
                  />
                  <span>
                    {t("v1_1_triage.relay.destFlashcardLabel", {
                      defaultValue: "提取问答送入待审卡片收件箱（经本人确认后再加入复习）",
                    })}
                  </span>
                </label>
              </div>

              {importError ? (
                <div
                  role="alert"
                  className="rounded-[var(--dt-radius-lg)] border border-[var(--destructive)] bg-[var(--background)] px-3.5 py-2.5 text-[12.5px] text-[var(--danger-text)]"
                >
                  {importError}
                </div>
              ) : null}

              {importResult?.injection_blocked ? (
                <div
                  role="alert"
                  data-testid="relay-injection-warning"
                  className="space-y-1 rounded-[var(--dt-radius-lg)] border border-[var(--destructive)] bg-[var(--background)] p-3.5 text-[13px] text-[var(--danger-text)]"
                >
                  <div className="flex items-center gap-2 font-semibold">
                    <AlertTriangle size={16} aria-hidden="true" />
                    <span>
                      {t("v1_1_triage.relay.injectionBlockedTitle", {
                        defaultValue: "检测到可疑指令注入载荷，已拦截全部写入",
                      })}
                    </span>
                  </div>
                  <p className="text-[12.5px] text-[var(--foreground)]">
                    {t("v1_1_triage.relay.injectionBlockedBody", {
                      reason: importResult.blocked_reason || "security_rule",
                      defaultValue:
                        "出于本地知识库安全保护，该回复未写入知识档案、错题解析或待审卡片（命中规则：{{reason}}）。",
                    })}
                  </p>
                </div>
              ) : null}

              {importResult && !importResult.injection_blocked ? (
                <div
                  role="status"
                  data-testid="relay-import-success"
                  className="space-y-1.5 rounded-[var(--dt-radius-lg)] border border-[var(--success)] bg-[var(--success-surface)] p-3.5 text-[13px] text-[var(--success-foreground)]"
                >
                  <div className="flex items-center gap-2 font-semibold">
                    <Check size={16} aria-hidden="true" />
                    <span>
                      {t("v1_1_triage.relay.importSuccessTitle", {
                        defaultValue: "已安全核验并完成导入",
                      })}
                    </span>
                  </div>
                  <p className="text-[12.5px]">
                    {t("v1_1_triage.relay.importSuccessMeta", {
                      mode: importResult.parse_mode,
                      cards: importResult.staged_card_ids.length,
                      defaultValue:
                        "解析方式：{{mode}} · 送入收件箱卡片：{{cards}} 张 · 独立掌握度与复习排期保持不变",
                    })}
                  </p>
                  {importResult.dropped_urls.length > 0 ? (
                    <p className="text-[12.5px] text-[var(--warning-foreground)]">
                      {t("v1_1_triage.relay.droppedUrlsNotice", {
                        count: importResult.dropped_urls.length,
                        defaultValue: "已自动过滤 {{count}} 个非安全外部链接。",
                      })}
                    </p>
                  ) : null}
                </div>
              ) : null}

              <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                <button
                  type="button"
                  data-testid="relay-back-step-btn"
                  onClick={() => setStep(1)}
                  className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3.5 text-[13px] text-[var(--foreground)] transition-colors hover:border-[var(--primary)]"
                >
                  <ArrowLeft size={15} aria-hidden="true" />
                  <span>
                    {t("v1_1_triage.relay.backStepBtn", {
                      defaultValue: "返回上一步",
                    })}
                  </span>
                </button>

                <button
                  type="button"
                  data-testid="relay-import-submit-btn"
                  disabled={importing || !rawReply.trim()}
                  onClick={() => void handleImport()}
                  className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 text-[13px] font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-95 disabled:opacity-50"
                >
                  {importing ? (
                    <Loader2
                      size={15}
                      className="animate-spin motion-reduce:animate-none"
                      aria-hidden="true"
                    />
                  ) : (
                    <Check size={15} aria-hidden="true" />
                  )}
                  <span>
                    {t("v1_1_triage.relay.importSubmitBtn", {
                      defaultValue: "核验并安全导入",
                    })}
                  </span>
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </Dialog>
  );
}
