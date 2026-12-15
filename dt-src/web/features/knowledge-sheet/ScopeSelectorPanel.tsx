"use client";

import { useEffect, useState } from "react";
import { BookOpen, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { ClassifiedOutlineChapter } from "./scopeUtils";
import type { KnowledgeSheetScopeMode } from "./types";

export interface ScopeSelectorPanelProps {
  mode: KnowledgeSheetScopeMode;
  onModeChange: (mode: KnowledgeSheetScopeMode) => void;
  chapters: readonly ClassifiedOutlineChapter[];
  selectableChapters: readonly ClassifiedOutlineChapter[];
  currentChapter: ClassifiedOutlineChapter | null;
  currentLocator?: number;
  unitCount: number;
  selectedChapterIds: readonly string[];
  onToggleChapter: (nodeId: string) => void;
  pageStart: number;
  pageEnd: number;
  onPageStartChange: (val: number) => void;
  onPageEndChange: (val: number) => void;
  includeFrontMatter: boolean;
  onIncludeFrontMatterChange: (val: boolean) => void;
  frontMatterCount: number;
  streaming: boolean;
  hasDeck: boolean;
  onApplyGenerate?: () => void;
  showApplyButton?: boolean;
  testId?: string;
}

export function ScopeSelectorPanel({
  mode,
  onModeChange,
  chapters,
  selectableChapters,
  currentChapter,
  currentLocator,
  unitCount,
  selectedChapterIds,
  onToggleChapter,
  pageStart,
  pageEnd,
  onPageStartChange,
  onPageEndChange,
  includeFrontMatter,
  onIncludeFrontMatterChange,
  frontMatterCount,
  streaming,
  hasDeck,
  onApplyGenerate,
  showApplyButton = true,
  testId = "ks-scope-panel",
}: ScopeSelectorPanelProps) {
  const { t } = useTranslation();
  const hasLocator =
    typeof currentLocator === "number" && Number.isFinite(currentLocator) && currentLocator >= 1;
  const maxPage = Math.max(1, unitCount);
  const [startDraft, setStartDraft] = useState<string>(() => String(pageStart));
  const [endDraft, setEndDraft] = useState<string>(() => String(pageEnd));
  useEffect(() => {
    setStartDraft(String(pageStart));
  }, [pageStart]);
  useEffect(() => {
    setEndDraft(String(pageEnd));
  }, [pageEnd]);
  const canSubmit =
    !streaming && (mode !== "chapters" || selectedChapterIds.length > 0 || selectableChapters.length === 0);

  const locatorInFrontMatter =
    hasLocator && currentChapter !== null && Math.floor(currentLocator!) < currentChapter.locator;

  return (
    <section
      className="ks-scope-panel"
      data-testid={testId}
      aria-label={t("knowledgeSheet.scopePanelAria", {
        defaultValue: "知识挂图生成范围配置",
      })}
    >
      <div className="ks-scope-header">
        <div
          className="ks-scope-modes"
          role="group"
          aria-label={t("knowledgeSheet.scopeModeGroupAria", {
            defaultValue: "选择生成范围模式",
          })}
        >
          {hasLocator || currentChapter ? (
            <button
              type="button"
              data-testid="ks-scope-mode-current_chapter"
              className="ks-seg-btn"
              aria-pressed={mode === "current_chapter"}
              onClick={() => onModeChange("current_chapter")}
            >
              {t("knowledgeSheet.scopeModeCurrentChapter", {
                defaultValue: "当前所在章",
              })}
            </button>
          ) : null}
          {chapters.length > 0 ? (
            <button
              type="button"
              data-testid="ks-scope-mode-chapters"
              className="ks-seg-btn"
              aria-pressed={mode === "chapters"}
              onClick={() => onModeChange("chapters")}
            >
              {t("knowledgeSheet.scopeModeChapters", {
                defaultValue: "按章节多选",
              })}
            </button>
          ) : null}
          <button
            type="button"
            data-testid="ks-scope-mode-pages"
            className="ks-seg-btn"
            aria-pressed={mode === "pages"}
            onClick={() => onModeChange("pages")}
          >
            {t("knowledgeSheet.scopeModePages", {
              defaultValue: "页码区间",
            })}
          </button>
          <button
            type="button"
            data-testid="ks-scope-mode-full"
            className="ks-seg-btn"
            aria-pressed={mode === "full"}
            onClick={() => onModeChange("full")}
          >
            {t("knowledgeSheet.scopeModeFull", {
              defaultValue: "全书正文",
            })}
          </button>
        </div>

        {showApplyButton && onApplyGenerate ? (
          <button
            type="button"
            data-testid="ks-scope-apply-btn"
            className="ks-pill-btn is-print"
            disabled={!canSubmit}
            onClick={onApplyGenerate}
          >
            <Sparkles size={12} aria-hidden="true" />
            <span>
              {hasDeck
                ? t("knowledgeSheet.scopeApplyRebuild", {
                    defaultValue: "按此范围重新生成",
                  })
                : t("knowledgeSheet.scopeApplyGenerate", {
                    defaultValue: "按此范围生成",
                  })}
            </span>
          </button>
        ) : null}
      </div>

      {mode === "current_chapter" ? (
        <div className="ks-scope-hint" data-testid="ks-scope-current-chapter-hint">
          {currentChapter ? (
            locatorInFrontMatter ? (
              t("knowledgeSheet.scopeCurrentChapterFromFrontMatter", {
                title: currentChapter.title,
                start: currentChapter.locator,
                end: currentChapter.endLocator,
                defaultValue: `当前页位于前置页，已自动聚焦首章正文「${currentChapter.title}」(p.${currentChapter.locator}–${currentChapter.endLocator})。`,
              })
            ) : (
              t("knowledgeSheet.scopeCurrentChapterSummary", {
                title: currentChapter.title,
                start: currentChapter.locator,
                end: currentChapter.endLocator,
                defaultValue: `聚焦当前正文「${currentChapter.title}」(p.${currentChapter.locator}–${currentChapter.endLocator})，自动跳过前言与符号表。`,
              })
            )
          ) : (
            t("knowledgeSheet.scopeCurrentWindowSummary", {
              page: hasLocator ? Math.floor(currentLocator!) : 1,
              defaultValue: `将围绕当前第 ${hasLocator ? Math.floor(currentLocator!) : 1} 页聚焦单章区间生成。`,
            })
          )}
        </div>
      ) : null}

      {mode === "chapters" ? (
        selectableChapters.length > 0 ? (
          <div className="ks-scope-chapter-list" data-testid="ks-scope-chapter-list">
            {selectableChapters.map((ch) => {
              const checked = selectedChapterIds.includes(ch.nodeId);
              return (
                <label
                  key={ch.nodeId}
                  data-testid={`ks-scope-chapter-${ch.nodeId}`}
                  className={`ks-scope-chapter-item${checked ? " is-selected" : ""}${
                    ch.isFrontMatter ? " is-front-matter" : ""
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => onToggleChapter(ch.nodeId)}
                  />
                  <span>{ch.title}</span>
                  <span className="ks-scope-chapter-span">
                    {t("knowledgeSheet.pageSpanBadge", {
                      start: ch.locator,
                      end: ch.endLocator,
                      defaultValue: `p.${ch.locator}–${ch.endLocator}`,
                    })}
                  </span>
                  {ch.isFrontMatter ? (
                    <span className="ks-scope-fm-tag">
                      {t("knowledgeSheet.scopeFrontMatterBadge", {
                        defaultValue: "前置",
                      })}
                    </span>
                  ) : null}
                </label>
              );
            })}
          </div>
        ) : (
          <div className="ks-scope-hint">
            {t("knowledgeSheet.scopeNoOutlineHint", {
              defaultValue: "未检测到目录大纲，可改用「页码区间」或「全书正文」。",
            })}
          </div>
        )
      ) : null}

      {mode === "pages" ? (
        <div className="ks-scope-page-inputs" data-testid="ks-scope-page-inputs">
          <BookOpen size={13} aria-hidden="true" />
          <label className="ks-multisource-field">
            <span>
              {t("knowledgeSheet.scopePageStartLabel", { defaultValue: "起始页" })}
            </span>
            <input
              type="number"
              min={1}
              max={maxPage}
              data-testid="ks-scope-page-start"
              className="ks-scope-num-input"
              aria-label={t("knowledgeSheet.scopePageStartLabel", {
                defaultValue: "起始页",
              })}
              value={startDraft}
              onChange={(e) => {
                const raw = e.target.value;
                setStartDraft(raw);
                const n = Number.parseInt(raw, 10);
                if (Number.isFinite(n)) onPageStartChange(Math.max(1, Math.min(maxPage, n)));
              }}
              onBlur={() => {
                const n = Number.parseInt(startDraft, 10);
                const clamped = Number.isFinite(n) ? Math.max(1, Math.min(maxPage, n)) : pageStart;
                setStartDraft(String(clamped));
                if (clamped !== pageStart) onPageStartChange(clamped);
              }}
            />
          </label>
          <span aria-hidden="true">—</span>
          <label className="ks-multisource-field">
            <span>
              {t("knowledgeSheet.scopePageEndLabel", { defaultValue: "结束页" })}
            </span>
            <input
              type="number"
              min={1}
              max={maxPage}
              data-testid="ks-scope-page-end"
              className="ks-scope-num-input"
              aria-label={t("knowledgeSheet.scopePageEndLabel", {
                defaultValue: "结束页",
              })}
              value={endDraft}
              onChange={(e) => {
                const raw = e.target.value;
                setEndDraft(raw);
                const n = Number.parseInt(raw, 10);
                if (Number.isFinite(n)) onPageEndChange(Math.max(1, Math.min(maxPage, n)));
              }}
              onBlur={() => {
                const n = Number.parseInt(endDraft, 10);
                const clamped = Number.isFinite(n) ? Math.max(1, Math.min(maxPage, n)) : pageEnd;
                setEndDraft(String(clamped));
                if (clamped !== pageEnd) onPageEndChange(clamped);
              }}
            />
          </label>
          <span className="ks-scope-hint">
            {t("knowledgeSheet.scopePageTotalHint", {
              total: maxPage,
              defaultValue: `共 ${maxPage} 页（显式选页可包含前置页）`,
            })}
          </span>
        </div>
      ) : null}

      {mode === "full" ? (
        <div className="ks-scope-hint" data-testid="ks-scope-full-hint">
          {frontMatterCount > 0 && !includeFrontMatter
            ? t("knowledgeSheet.scopeFullSkipFrontMatter", {
                count: frontMatterCount,
                defaultValue: `全书正文模式：已自动跳过 ${frontMatterCount} 项前置非正文（前言/目录/使用说明/符号表等）。`,
              })
            : includeFrontMatter
              ? t("knowledgeSheet.scopeFullIncludeFrontMatter", {
                  defaultValue: "全书模式：已勾选包含前置页（前言/目录/符号表等）。",
                })
              : t("knowledgeSheet.scopeFullDefaultHint", {
                  defaultValue: "全书正文模式：默认自动跳过前言、目录、符号表等非正文页。",
                })}
        </div>
      ) : null}

      {mode === "full" || mode === "chapters" ? (
        <div className="ks-scope-footer">
          <label className="ks-scope-fm-toggle">
            <input
              type="checkbox"
              data-testid="ks-scope-include-fm"
              checked={includeFrontMatter}
              onChange={(e) => onIncludeFrontMatterChange(e.target.checked)}
            />
            <span>
              {t("knowledgeSheet.scopeIncludeFrontMatterLabel", {
                defaultValue: "包含前置页（前言 / 目录 / 符号表等）",
              })}
            </span>
          </label>
          {mode === "chapters" && selectedChapterIds.length === 0 && selectableChapters.length > 0 ? (
            <span className="ks-scope-hint">
              {t("knowledgeSheet.scopeSelectAtLeastOneChapter", {
                defaultValue: "请至少勾选 1 个章节",
              })}
            </span>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
