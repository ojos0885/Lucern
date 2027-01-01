"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type FormEvent,
} from "react";
import {
  Bookmark,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  Edit3,
  FileText,
  Loader2,
  MapPin,
  Printer,
  RotateCcw,
  Send,
  Sparkles,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { browserStorage, dynamicStorageKey } from "@/shared/storage";
import { Dialog } from "@/shared/ui/Dialog";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  askWhiteboardBtw,
  fetchCoreMemoryCard,
  generateLessonCheatsheet,
  type CoreMemoryCardResponse,
  type LessonCheatsheetResponse,
  type WhiteboardOutcomeItem,
} from "../transport/whiteboard-api";

export interface WhiteboardTutorBubble {
  id: string;
  role: "user" | "assistant";
  content: string;
  anchorId?: string | null;
  anchorNumber?: number | null;
  spoilerGuarded?: boolean;
}

export interface WhiteboardTutorRailProps {
  pathId: string;
  kpId: string;
  subjectId?: string | null;
  currentFrameId: string;
  currentFrameIndex: number;
  frameContextText: string;
  blockAnchorIds: string[];
  highlights: WhiteboardOutcomeItem[];
  feynmanIntuitionZh?: string;
  suggestedQuestionsZh?: string[];
  language?: "zh" | "en";
  workspaceId?: string;
  onJumpToAnchor: (anchorId: string) => void;
  onHighlightSaved?: () => void;
  onAskActivityChange?: (active: boolean) => void;
  onClose?: () => void;
}

function coreMemoryOverrideKey(pathId: string) {
  return dynamicStorageKey<string>(
    {
      scope: "local",
      version: 1,
      fallback: "",
      validate: (value): value is string => typeof value === "string",
    },
    `whiteboard.coreMemoryOverride.${pathId || "default"}`,
  );
}

export function WhiteboardTutorRail({
  pathId,
  kpId,
  subjectId,
  currentFrameId,
  currentFrameIndex,
  frameContextText,
  blockAnchorIds,
  highlights,
  feynmanIntuitionZh,
  suggestedQuestionsZh,
  language = "zh",
  workspaceId,
  onJumpToAnchor,
  onAskActivityChange,
  onClose,
}: WhiteboardTutorRailProps) {
  const { t } = useTranslation();
  const [activeTab, setActiveTab] = useState<"ask" | "highlights">("ask");

  // Collapsible 120-char CoreMemoryCard with @/shared/storage persistence
  const [memoryOpen, setMemoryOpen] = useState(false);
  const [serverCard, setServerCard] = useState<CoreMemoryCardResponse | null>(null);
  const [overrideText, setOverrideText] = useState<string>(() =>
    browserStorage.read(coreMemoryOverrideKey(pathId)),
  );
  const [editingMemory, setEditingMemory] = useState(false);
  const [memoryDraft, setMemoryDraft] = useState("");

  useEffect(() => {
    setOverrideText(browserStorage.read(coreMemoryOverrideKey(pathId)));
  }, [pathId]);

  useEffect(() => {
    let alive = true;
    void fetchCoreMemoryCard({
      pathId,
      subjectId: subjectId || undefined,
      language,
      workspaceId,
    })
      .then((res) => {
        if (alive) setServerCard(res);
      })
      .catch(() => {
        /* non-fatal */
      });
    return () => {
      alive = false;
    };
  }, [language, pathId, subjectId, workspaceId]);

  const effectiveCoreMemory = useMemo(() => {
    if (overrideText.trim()) return overrideText.trim();
    return serverCard?.rendered_text ?? "";
  }, [overrideText, serverCard?.rendered_text]);

  const handleStartEditMemory = () => {
    setMemoryDraft(effectiveCoreMemory.slice(0, 120));
    setEditingMemory(true);
    setMemoryOpen(true);
  };

  const handleSaveMemory = () => {
    const clean = memoryDraft.trim().slice(0, 120);
    const key = coreMemoryOverrideKey(pathId);
    if (clean) {
      browserStorage.write(key, clean);
      setOverrideText(clean);
    } else {
      browserStorage.remove(key);
      setOverrideText("");
    }
    setEditingMemory(false);
  };

  const handleResetMemory = () => {
    browserStorage.remove(coreMemoryOverrideKey(pathId));
    setOverrideText("");
    setEditingMemory(false);
  };

  // Ephemeral Ask Tutor (/btw) thread
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [bubbles, setBubbles] = useState<WhiteboardTutorBubble[]>([]);

  const resolveAnchorForReply = useCallback(
    (replyAnchorId?: string | null): { anchorId: string | null; anchorNumber: number | null } => {
      if (replyAnchorId) {
        const idx = blockAnchorIds.indexOf(replyAnchorId);
        return {
          anchorId: replyAnchorId,
          anchorNumber: idx >= 0 ? idx + 1 : currentFrameIndex,
        };
      }
      if (blockAnchorIds.length > 0) {
        return {
          anchorId: blockAnchorIds[0],
          anchorNumber: 1,
        };
      }
      return { anchorId: null, anchorNumber: null };
    },
    [blockAnchorIds, currentFrameIndex],
  );

  const submitQuestion = async (rawQuestion: string) => {
    const q = rawQuestion.trim();
    if (!q || asking) return;
    setQuestion("");
    const userMsg: WhiteboardTutorBubble = {
      id: `u-${Date.now()}`,
      role: "user",
      content: q,
    };
    setBubbles((prev) => [...prev, userMsg]);
    setAsking(true);
    onAskActivityChange?.(true);

    const contextPieces = [
      effectiveCoreMemory ? `[CoreMemory] ${effectiveCoreMemory}` : "",
      frameContextText,
    ].filter(Boolean);

    try {
      const res = await askWhiteboardBtw(
        {
          question: q,
          context_excerpt: contextPieces.join("\n\n").slice(0, 2900),
          frame_id: currentFrameId,
          language,
        },
        workspaceId,
      );
      const resolved = resolveAnchorForReply(res.jump_anchor_id);
      setBubbles((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          content: res.answer || res.spoiler_notice || "",
          anchorId: resolved.anchorId,
          anchorNumber: resolved.anchorNumber,
          spoilerGuarded: res.spoiler_guarded,
        },
      ]);
    } catch (err) {
      setBubbles((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: "assistant",
          content: err instanceof Error ? err.message : String(err),
        },
      ]);
    } finally {
      setAsking(false);
      onAskActivityChange?.(false);
    }
  };

  const handleAskSubmit = async (e: FormEvent) => {
    e.preventDefault();
    await submitQuestion(question);
  };

  // Self-contained printable A4 2-column cheatsheet dialog
  const [cheatsheetOpen, setCheatsheetOpen] = useState(false);
  const [cheatsheetLoading, setCheatsheetLoading] = useState(false);
  const [cheatsheet, setCheatsheet] = useState<LessonCheatsheetResponse | null>(null);
  const [copiedSheet, setCopiedSheet] = useState(false);

  const handleOpenCheatsheet = async () => {
    setCheatsheetOpen(true);
    setCheatsheetLoading(true);
    setCopiedSheet(false);
    try {
      const res = await generateLessonCheatsheet(
        {
          path_id: pathId,
          course_filter: subjectId || undefined,
          language,
        },
        workspaceId,
      );
      setCheatsheet(res);
    } catch {
      const fallbackBody = highlights
        .map((h) => `### ${h.title}\n\n${h.body || ""}`)
        .join("\n\n---\n\n");
      setCheatsheet({
        title: t("whiteboard.generateCheatsheet", {
          defaultValue: "Generate Lesson A4 Cheatsheet",
        }),
        markdown: fallbackBody || t("whiteboard.noHighlightsYet"),
      });
    } finally {
      setCheatsheetLoading(false);
    }
  };

  const handleCopyCheatsheet = async () => {
    if (!cheatsheet?.markdown) return;
    try {
      await navigator.clipboard.writeText(cheatsheet.markdown);
      setCopiedSheet(true);
    } catch {
      setCopiedSheet(true);
    }
  };

  const handlePrintCheatsheet = () => {
    if (typeof document === "undefined" || typeof window === "undefined") return;
    document.body.classList.add("wb-printing-cheatsheet");
    const cleanup = () => {
      document.body.classList.remove("wb-printing-cheatsheet");
      window.removeEventListener("afterprint", cleanup);
    };
    window.addEventListener("afterprint", cleanup);
    window.print();
    window.setTimeout(cleanup, 1200);
  };

  return (
    <aside
      data-testid="wb-tutor-rail"
      className={`flex h-full min-h-0 flex-col bg-[var(--card)] ${
        onClose ? "" : "border-t border-[var(--border)] lg:border-l lg:border-t-0"
      }`}
    >
      {/* Collapsible 120-char CoreMemoryCard */}
      <div className="border-b border-[var(--border)] bg-[var(--background)] px-3.5 py-2.5">
        <div className="flex items-center justify-between gap-2">
          <button
            type="button"
            data-testid="wb-core-memory-toggle"
            aria-expanded={memoryOpen}
            onClick={() => setMemoryOpen((v) => !v)}
            className="flex min-w-0 flex-1 items-center gap-1.5 text-left text-[12.5px] font-semibold text-[var(--foreground)]"
          >
            {memoryOpen ? (
              <ChevronDown size={14} aria-hidden="true" />
            ) : (
              <ChevronRight size={14} aria-hidden="true" />
            )}
            <Sparkles size={13} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
            <span className="truncate">
              {t("whiteboard.coreMemoryTitle", { defaultValue: "Core Memory Card" })}
            </span>
          </button>
          <div className="flex shrink-0 items-center gap-1">
            {!editingMemory ? (
              <button
                type="button"
                data-testid="wb-core-memory-edit-btn"
                onClick={handleStartEditMemory}
                className="inline-flex min-h-[28px] items-center gap-1 rounded-[var(--dt-radius-sm)] px-2 text-[12.5px] font-medium text-[var(--foreground-secondary)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
              >
                <Edit3 size={12} aria-hidden="true" />
                <span>{t("whiteboard.coreMemoryEdit", { defaultValue: "Edit" })}</span>
              </button>
            ) : null}
            {overrideText ? (
              <button
                type="button"
                data-testid="wb-core-memory-reset-btn"
                onClick={handleResetMemory}
                className="inline-flex min-h-[28px] items-center gap-1 rounded-[var(--dt-radius-sm)] px-2 text-[12.5px] font-medium text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
              >
                <RotateCcw size={12} aria-hidden="true" />
                <span>{t("whiteboard.coreMemoryReset", { defaultValue: "Reset" })}</span>
              </button>
            ) : null}
            {onClose ? (
              <button
                type="button"
                data-testid="wb-tutor-drawer-close"
                onClick={onClose}
                aria-label={t("Close", { defaultValue: "Close" })}
                className="inline-flex h-7 w-7 items-center justify-center rounded-[var(--dt-radius-sm)] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
              >
                <X size={15} aria-hidden="true" />
              </button>
            ) : null}
          </div>
        </div>

        {memoryOpen ? (
          <div className="mt-2">
            {editingMemory ? (
              <div className="space-y-2">
                <textarea
                  aria-label={t("whiteboard.coreMemoryTitle")}
                  data-testid="wb-core-memory-input"
                  value={memoryDraft}
                  maxLength={120}
                  rows={3}
                  onChange={(e) => setMemoryDraft(e.target.value)}
                  className="w-full rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--card)] px-2.5 py-2 text-[13px] leading-[19px] text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                />
                <div className="flex items-center justify-between gap-2">
                  <span className="wb-mono-num text-[12.5px] text-[var(--muted-foreground)]">
                    {memoryDraft.length}/120
                  </span>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => setEditingMemory(false)}
                      className="inline-flex min-h-[30px] items-center rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--card)] px-2.5 text-[12.5px] text-[var(--foreground-secondary)]"
                    >
                      {t("Close", { defaultValue: "Close" })}
                    </button>
                    <button
                      type="button"
                      data-testid="wb-core-memory-save-btn"
                      onClick={handleSaveMemory}
                      className="inline-flex min-h-[30px] items-center rounded-[var(--dt-radius-sm)] bg-[var(--primary)] px-3 text-[12.5px] font-semibold text-[var(--primary-foreground)]"
                    >
                      {t("whiteboard.coreMemorySave", { defaultValue: "Save" })}
                    </button>
                  </div>
                </div>
              </div>
            ) : (
              <p
                data-testid="wb-core-memory-text"
                className="text-[12.5px] leading-[18px] text-[var(--foreground-secondary)]"
              >
                {effectiveCoreMemory || (
                  <span className="text-[var(--muted-foreground)]">
                    {kpId}
                  </span>
                )}
              </p>
            )}
          </div>
        ) : null}
      </div>

      {/* Dual Tablist: Ask Tutor | My Keypoints */}
      <div
        role="tablist"
        aria-label={t("whiteboard.tabAskTutor", { defaultValue: "Ask Tutor" })}
        className="grid grid-cols-2 border-b border-[var(--border)] bg-[var(--secondary)] p-1"
      >
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "ask"}
          data-testid="wb-rail-tab-ask"
          onClick={() => setActiveTab("ask")}
          className={`min-h-[36px] rounded-[var(--dt-radius-sm)] px-2 text-[13px] transition-colors ${
            activeTab === "ask"
              ? "bg-[var(--card)] font-semibold text-[var(--primary)]"
              : "font-medium text-[var(--foreground-secondary)] hover:text-[var(--foreground)]"
          }`}
        >
          {t("whiteboard.tabAskTutor", { defaultValue: "Ask Tutor" })}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "highlights"}
          data-testid="wb-rail-tab-highlights"
          onClick={() => setActiveTab("highlights")}
          className={`inline-flex min-h-[36px] items-center justify-center gap-1.5 rounded-[var(--dt-radius-sm)] px-2 text-[13px] transition-colors ${
            activeTab === "highlights"
              ? "bg-[var(--card)] font-semibold text-[var(--primary)]"
              : "font-medium text-[var(--foreground-secondary)] hover:text-[var(--foreground)]"
          }`}
        >
          <span>{t("whiteboard.tabMyHighlights", { defaultValue: "My Keypoints" })}</span>
          {highlights.length > 0 ? (
            <span className="wb-mono-num rounded-full bg-[var(--accent)] px-1.5 text-[12.5px] text-[var(--accent-foreground)]">
              {highlights.length}
            </span>
          ) : null}
        </button>
      </div>

      {activeTab === "ask" ? (
        <div className="flex min-h-0 flex-1 flex-col">
          <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3.5">
            {bubbles.length === 0 ? (
              <div className="space-y-3">
                {feynmanIntuitionZh?.trim() ? (
                  <div
                    data-testid="wb-feynman-intuition-card"
                    className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3.5"
                  >
                    <div className="mb-1.5 flex items-center gap-1.5 text-[12px] font-semibold text-[var(--primary)]">
                      <Sparkles size={13} aria-hidden="true" />
                      <span>
                        {t("whiteboard.feynmanIntuitionLabel", {
                          defaultValue: "30s Intuition",
                        })}
                      </span>
                    </div>
                    <p className="text-[13.5px] leading-[21px] text-[var(--foreground)]">
                      <InlineMathText text={feynmanIntuitionZh} inlineDisplayMath />
                    </p>
                  </div>
                ) : null}

                {suggestedQuestionsZh && suggestedQuestionsZh.length > 0 ? (
                  <div
                    data-testid="wb-suggested-questions"
                    className="space-y-2"
                  >
                    <p className="text-[12px] font-medium text-[var(--muted-foreground)]">
                      {t("whiteboard.suggestedQuestionsLabel", {
                        defaultValue: "Suggested follow-ups",
                      })}
                    </p>
                    <div className="flex flex-col gap-1.5">
                      {suggestedQuestionsZh.slice(0, 3).map((sq, idx) => (
                        <button
                          key={idx}
                          type="button"
                          data-testid={`wb-suggested-question-${idx}`}
                          disabled={asking}
                          onClick={() => void submitQuestion(sq)}
                          className="rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-left text-[12.5px] leading-[18px] text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)] disabled:opacity-50"
                        >
                          <InlineMathText text={sq} inlineDisplayMath />
                        </button>
                      ))}
                    </div>
                  </div>
                ) : null}
              </div>
            ) : null}

            {bubbles.map((b) => (
              <div
                key={b.id}
                className={`rounded-[var(--dt-radius-lg)] border p-3 text-[13.5px] leading-[20px] ${
                  b.role === "user"
                    ? "ml-6 border-[var(--primary)] bg-[var(--accent)] text-[var(--foreground)]"
                    : "mr-2 border-[var(--border)] bg-[var(--background)] text-[var(--foreground)]"
                }`}
              >
                <Markdown content={b.content} enableMath />
                {b.role === "assistant" && b.anchorId ? (
                  <div className="mt-2 flex items-center justify-end">
                    <button
                      type="button"
                      data-testid="wb-jump-anchor-btn"
                      onClick={() => onJumpToAnchor(b.anchorId!)}
                      className="inline-flex min-h-[28px] items-center gap-1 rounded-[var(--dt-radius-sm)] border border-[var(--primary)] bg-[var(--card)] px-2.5 text-[12.5px] font-medium text-[var(--primary)] transition-colors hover:bg-[var(--accent)]"
                    >
                      <MapPin size={12} aria-hidden="true" />
                      <span>
                        {t("whiteboard.jumpAnchorBtn", {
                          defaultValue: "Anchor #{{n}}",
                          n: b.anchorNumber ?? currentFrameIndex,
                        })}
                      </span>
                    </button>
                  </div>
                ) : null}
              </div>
            ))}
            {asking ? (
              <div className="flex items-center gap-2 text-[13px] text-[var(--muted-foreground)]">
                <Loader2 size={14} className="animate-spin" aria-hidden="true" />
                <span>{t("Loading…", { defaultValue: "Loading…" })}</span>
              </div>
            ) : null}
          </div>

          <form
            onSubmit={(e) => void handleAskSubmit(e)}
            className="border-t border-[var(--border)] bg-[var(--background)] p-3"
          >
            <div className="flex items-center gap-2">
              <input
                aria-label={t("whiteboard.askTutorPlaceholder")}
                type="text"
                data-testid="wb-ask-tutor-input"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder={t("whiteboard.askTutorPlaceholder", {
                  defaultValue: "Ask anything about this frame…",
                })}
                className="min-h-[40px] min-w-0 flex-1 rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--card)] px-3 text-[13px] text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
              />
              <button
                type="submit"
                data-testid="wb-ask-tutor-send"
                disabled={asking || !question.trim()}
                aria-label={t("whiteboard.askTutorSend", { defaultValue: "Send" })}
                className="inline-flex min-h-[40px] shrink-0 items-center gap-1 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3 text-[13px] font-semibold text-[var(--primary-foreground)] disabled:opacity-50"
              >
                <Send size={13} aria-hidden="true" />
                <span>{t("whiteboard.askTutorSend", { defaultValue: "Send" })}</span>
              </button>
            </div>
          </form>
        </div>
      ) : (
        <div className="flex min-h-0 flex-1 flex-col">
          <div className="min-h-0 flex-1 space-y-2.5 overflow-y-auto p-3.5">
            {highlights.length === 0 ? (
              <div className="rounded-[var(--dt-radius-lg)] border border-dashed border-[var(--border)] bg-[var(--background)] p-4 text-center text-[13px] leading-[20px] text-[var(--muted-foreground)]">
                <Bookmark size={18} className="mx-auto mb-2 text-[var(--primary)]" aria-hidden="true" />
                <p>
                  {t("whiteboard.noHighlightsYet", {
                    defaultValue:
                      "Click Pin Keypoint on any frame or chart to collect formulas here.",
                  })}
                </p>
              </div>
            ) : (
              highlights.map((item, idx) => {
                const metaBlockId =
                  typeof item.metadata?.block_id === "string"
                    ? item.metadata.block_id
                    : null;
                const anchorNum =
                  typeof item.metadata?.anchor_index === "number"
                    ? item.metadata.anchor_index
                    : idx + 1;
                return (
                  <div
                    key={item.id}
                    data-testid={`wb-highlight-item-${idx}`}
                    className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <h4 className="text-[13.5px] font-semibold text-[var(--foreground)]">
                        <InlineMathText text={item.title} inlineDisplayMath />
                      </h4>
                      {metaBlockId ? (
                        <button
                          type="button"
                          onClick={() => onJumpToAnchor(metaBlockId)}
                          className="inline-flex shrink-0 items-center gap-1 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 text-[12.5px] text-[var(--primary)] hover:border-[var(--primary)]"
                        >
                          <MapPin size={11} aria-hidden="true" />
                          <span>
                            {t("whiteboard.jumpAnchorBtn", {
                              defaultValue: "Anchor #{{n}}",
                              n: anchorNum,
                            })}
                          </span>
                        </button>
                      ) : null}
                    </div>
                    {item.body ? (
                      <div className="mt-1.5 text-[13px] leading-[19px] text-[var(--foreground-secondary)]">
                        <InlineMathText text={item.body} inlineDisplayMath />
                      </div>
                    ) : null}
                  </div>
                );
              })
            )}
          </div>

          <div className="border-t border-[var(--border)] bg-[var(--background)] p-3">
            <button
              type="button"
              data-testid="wb-generate-cheatsheet-btn"
              onClick={() => void handleOpenCheatsheet()}
              className="inline-flex min-h-[40px] w-full items-center justify-center gap-2 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3.5 text-[13px] font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-95"
            >
              <FileText size={14} aria-hidden="true" />
              <span>
                {t("whiteboard.generateCheatsheet", {
                  defaultValue: "Generate Lesson A4 Cheatsheet",
                })}
              </span>
            </button>
          </div>
        </div>
      )}

      {/* Self-contained printable A4 2-column cheatsheet preview dialog */}
      <Dialog
        open={cheatsheetOpen}
        onClose={() => setCheatsheetOpen(false)}
        title={
          cheatsheet?.title ||
          t("whiteboard.generateCheatsheet", {
            defaultValue: "Generate Lesson A4 Cheatsheet",
          })
        }
        size="xl"
        closeLabel={t("Close", { defaultValue: "Close" })}
        className="wb-cheatsheet-shell"
        footer={
          cheatsheet ? (
            <div className="wb-cheatsheet-no-print flex flex-wrap items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => void handleCopyCheatsheet()}
                className="inline-flex min-h-[36px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 text-[13px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
              >
                {copiedSheet ? (
                  <Check size={13} aria-hidden="true" />
                ) : (
                  <Copy size={13} aria-hidden="true" />
                )}
                <span>
                  {copiedSheet
                    ? t("closedLoop.cheatsheetCopied", { defaultValue: "Copied" })
                    : t("closedLoop.cheatsheetCopy", { defaultValue: "Copy Markdown" })}
                </span>
              </button>
              <button
                type="button"
                data-testid="wb-cheatsheet-print-btn"
                onClick={handlePrintCheatsheet}
                className="inline-flex min-h-[36px] items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3.5 text-[13px] font-semibold text-[var(--primary-foreground)] hover:opacity-95"
              >
                <Printer size={13} aria-hidden="true" />
                <span>
                  {t("b2b.cheatsheet.printA4", {
                    defaultValue: "Print A4 Cheatsheet",
                  })}
                </span>
              </button>
            </div>
          ) : undefined
        }
      >
        <div
          data-testid="wb-cheatsheet-dialog"
          className="wb-cheatsheet-print-root"
        >
          {cheatsheetLoading ? (
            <div className="flex items-center gap-2 py-8 text-[13.5px] text-[var(--muted-foreground)]">
              <Loader2 size={15} className="animate-spin" aria-hidden="true" />
              <span>
                {t("closedLoop.cheatsheetLoading", {
                  defaultValue: "Synthesizing personal pitfalls & formulas...",
                })}
              </span>
            </div>
          ) : cheatsheet ? (
            <>
              <div className="wb-cheatsheet-print-header hidden">
                <div>
                  <div className="wb-cheatsheet-print-title">
                    {cheatsheet.title ||
                      t("b2b.cheatsheet.printHeader", {
                        defaultValue: "Core Formulas & Pitfalls Cheatsheet",
                      })}
                  </div>
                  <div className="wb-cheatsheet-print-meta">
                    {t("b2b.cheatsheet.printHeader", {
                      defaultValue: "Core Formulas & Pitfalls Cheatsheet",
                    })}
                  </div>
                </div>
                <div className="wb-cheatsheet-print-meta">
                  {t("b2b.cheatsheet.printDate", { defaultValue: "Prepared" })}{" "}
                  {new Date().toLocaleDateString()}
                </div>
              </div>
              <article className="wb-cheatsheet-print-grid prose prose-sm max-w-none">
                <Markdown content={cheatsheet.markdown} enableMath />
              </article>
            </>
          ) : null}
        </div>
      </Dialog>
    </aside>
  );
}
export default WhiteboardTutorRail;
