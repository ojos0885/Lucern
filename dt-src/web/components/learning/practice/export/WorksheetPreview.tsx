import { useMemo, useState } from "react";
import { AlertTriangle, Download, FileSpreadsheet, ShieldCheck } from "lucide-react";
import { useTranslation } from "react-i18next";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { practiceMarkdown } from "@/lib/practice-content";
import { filterChoiceOptionEntries } from "@/lib/practice-source-clean";
import type { PracticeExportRow } from "@/lib/practice-export-api";

export const A4_WIDTH_MM = 210;
export const A4_HEIGHT_MM = 297;
const A4_PRINTABLE_HEIGHT_MM = 257;
const FIRST_PAGE_HEADER_MM = 28;
const ANSWER_SECTION_HEADER_MM = 20;

export type A4IndexedRow = {
  item: PracticeExportRow;
  originalIndex: number;
  estimatedHeightMm: number;
  oversized: boolean;
};

export type A4PageSlice = {
  pageNumber: number;
  section: "blank" | "answers";
  rows: A4IndexedRow[];
  usedHeightMm: number;
};

export type A4PaginationPlan = {
  blankPages: A4PageSlice[];
  answerPages: A4PageSlice[];
  totalPages: number;
  protectedSplitsCount: number;
  oversizedQuestionIds: Array<string | number>;
};

function scratchpadHeightForType(qType: string): string {
  const norm = (qType || "").toLowerCase();
  if (norm.includes("choice") || norm === "mcq" || norm === "true_false") {
    return "min-h-[28px]";
  }
  if (norm.includes("fill")) {
    return "min-h-[56px]";
  }
  return "min-h-[128px]";
}

function scratchpadMmForType(qType: string): number {
  const norm = (qType || "").toLowerCase();
  if (norm.includes("choice") || norm === "mcq" || norm === "true_false") {
    return 14;
  }
  if (norm.includes("fill")) {
    return 24;
  }
  return 46;
}

function estimateBlankQuestionHeightMm(item: PracticeExportRow): number {
  const text = String(item.question || "");
  const paragraphs = text.split(/\r?\n/);
  const wrappedLines = paragraphs.reduce(
    (sum, line) => sum + Math.max(1, Math.ceil(line.length / 44)),
    0,
  );
  const stemMm = Math.max(12, wrappedLines * 5.6);
  const choiceEntries = filterChoiceOptionEntries(
    item.options as Record<string, unknown> | undefined,
  );
  let choiceMm = 0;
  if (choiceEntries.length > 0) {
    for (let i = 0; i < choiceEntries.length; i += 2) {
      const lenA = String(choiceEntries[i]?.[1] ?? "").length;
      const lenB = String(choiceEntries[i + 1]?.[1] ?? "").length;
      const rowLines = Math.max(1, Math.ceil(Math.max(lenA, lenB) / 26));
      choiceMm += rowLines * 5.2 + 3.5;
    }
    choiceMm += 4;
  }
  return Math.round(16 + stemMm + choiceMm + scratchpadMmForType(item.question_type));
}

function estimateAnswerRowHeightMm(item: PracticeExportRow): number {
  const explanation = String(item.explanation || "");
  const ans = String(item.correct_answer || "");
  const lines = Math.max(1, Math.ceil((explanation.length + ans.length) / 52));
  const wrongExtra = item.user_answer ? 7 : 0;
  return Math.round(18 + lines * 5.2 + wrongExtra);
}

/**
 * Deterministically estimate A4 (210mm x 297mm) page buckets while keeping every
 * question whole (`break-inside: avoid`) so no single question is sliced across pages.
 */
export function estimateA4WorksheetPages(rows: PracticeExportRow[]): A4PaginationPlan {
  if (!rows.length) {
    return {
      blankPages: [],
      answerPages: [],
      totalPages: 0,
      protectedSplitsCount: 0,
      oversizedQuestionIds: [],
    };
  }

  let protectedSplitsCount = 0;
  const oversizedQuestionIds: Array<string | number> = [];
  const oversizedSeen = new Set<string | number>();
  const markOversized = (id: string | number) => {
    if (!oversizedSeen.has(id)) {
      oversizedSeen.add(id);
      oversizedQuestionIds.push(id);
    }
  };

  const blankPages: A4PageSlice[] = [];
  let currentBlankRows: A4IndexedRow[] = [];
  let currentBlankUsed = FIRST_PAGE_HEADER_MM;

  rows.forEach((item, idx) => {
    const estMm = estimateBlankQuestionHeightMm(item);
    const firstPageOverflow =
      blankPages.length === 0 &&
      currentBlankRows.length === 0 &&
      currentBlankUsed + estMm > A4_PRINTABLE_HEIGHT_MM;
    const oversized = estMm > A4_PRINTABLE_HEIGHT_MM || firstPageOverflow;
    if (oversized) {
      markOversized(item.id);
    }
    const entry: A4IndexedRow = {
      item,
      originalIndex: idx,
      estimatedHeightMm: estMm,
      oversized,
    };
    if (currentBlankRows.length > 0 && currentBlankUsed + estMm > A4_PRINTABLE_HEIGHT_MM) {
      blankPages.push({
        pageNumber: blankPages.length + 1,
        section: "blank",
        rows: currentBlankRows,
        usedHeightMm: currentBlankUsed,
      });
      protectedSplitsCount += 1;
      currentBlankRows = [entry];
      currentBlankUsed = estMm;
    } else {
      currentBlankRows.push(entry);
      currentBlankUsed += estMm;
    }
  });
  if (currentBlankRows.length > 0) {
    blankPages.push({
      pageNumber: blankPages.length + 1,
      section: "blank",
      rows: currentBlankRows,
      usedHeightMm: currentBlankUsed,
    });
  }

  // Answer key starts on a fresh A4 page (`breakBefore: "page"`).
  const answerPages: A4PageSlice[] = [];
  let currentAnsRows: A4IndexedRow[] = [];
  let currentAnsUsed = ANSWER_SECTION_HEADER_MM;
  const answerPageOffset = blankPages.length;

  rows.forEach((item, idx) => {
    const estMm = estimateAnswerRowHeightMm(item);
    const firstAnsOverflow =
      answerPages.length === 0 &&
      currentAnsRows.length === 0 &&
      currentAnsUsed + estMm > A4_PRINTABLE_HEIGHT_MM;
    const oversized = estMm > A4_PRINTABLE_HEIGHT_MM || firstAnsOverflow;
    if (oversized) {
      markOversized(item.id);
    }
    const entry: A4IndexedRow = {
      item,
      originalIndex: idx,
      estimatedHeightMm: estMm,
      oversized,
    };
    if (currentAnsRows.length > 0 && currentAnsUsed + estMm > A4_PRINTABLE_HEIGHT_MM) {
      answerPages.push({
        pageNumber: answerPageOffset + answerPages.length + 1,
        section: "answers",
        rows: currentAnsRows,
        usedHeightMm: currentAnsUsed,
      });
      protectedSplitsCount += 1;
      currentAnsRows = [entry];
      currentAnsUsed = estMm;
    } else {
      currentAnsRows.push(entry);
      currentAnsUsed += estMm;
    }
  });
  if (currentAnsRows.length > 0) {
    answerPages.push({
      pageNumber: answerPageOffset + answerPages.length + 1,
      section: "answers",
      rows: currentAnsRows,
      usedHeightMm: currentAnsUsed,
    });
  }

  return {
    blankPages,
    answerPages,
    totalPages: blankPages.length + answerPages.length,
    protectedSplitsCount,
    oversizedQuestionIds,
  };
}

function interpolateText(template: string, params?: Record<string, string | number>): string {
  if (!params) return template;
  let out = template;
  for (const [k, v] of Object.entries(params)) {
    out = out.replaceAll(`{{${k}}}`, String(v));
  }
  return out;
}

export function WorksheetPreview({
  worksheetRows,
  deckName,
  triggerIsolatedPrint,
  defaultShowA4Guides = true,
}: {
  deckName: string;
  worksheetRows: PracticeExportRow[];
  triggerIsolatedPrint: () => void;
  defaultShowA4Guides?: boolean;
}) {
  const { t, i18n } = useTranslation();
  const zh = (i18n?.language || "zh").startsWith("zh");
  const tr = (
    key: string,
    en: string,
    cn: string,
    params?: Record<string, string | number>,
  ): string => {
    const fallback = interpolateText(zh ? cn : en, params);
    if (typeof i18n?.exists === "function" && i18n.exists(key)) {
      return t(key, { ...params, defaultValue: fallback });
    }
    return fallback;
  };

  const [showA4Guides, setShowA4Guides] = useState<boolean>(defaultShowA4Guides);

  const plan = useMemo(() => estimateA4WorksheetPages(worksheetRows), [worksheetRows]);

  const renderBlankQuestionItem = (entry: A4IndexedRow) => {
    const { item, originalIndex: idx, oversized } = entry;
    const choiceEntries = filterChoiceOptionEntries(
      item.options as Record<string, unknown> | undefined,
    );
    return (
      <li
        key={`blank-${item.id}`}
        style={{ breakInside: "avoid" }}
        className="break-inside-avoid border-b border-dashed border-[var(--border)] pb-4"
      >
        <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--muted-foreground)]">
          <span className="font-semibold text-[var(--foreground)]">
            #{idx + 1}
            {item.kc_tag ? ` · ${item.kc_tag}` : ""}
          </span>
          <span className="flex items-center gap-2">
            {showA4Guides && oversized ? (
              <span
                data-testid={`worksheet-oversized-warning-${item.id}`}
                className="inline-flex items-center gap-1 rounded-full border border-[var(--dt-color-warning)] px-2 py-0.5 text-xs font-medium text-[color:var(--dt-color-warning)] print:hidden"
              >
                <AlertTriangle size={12} aria-hidden="true" />
                {tr(
                  "worksheet.a4Preview.oversizedItemWarning",
                  "Long item may span an A4 page",
                  "单题较长，可能超出单页 A4",
                )}
              </span>
            ) : null}
            {item.citation ? <span>[{item.citation}]</span> : null}
          </span>
        </div>
        <div className="text-sm leading-relaxed">
          <MarkdownRenderer content={practiceMarkdown(item.question)} />
        </div>
        {choiceEntries.length > 0 ? (
          <div className="mt-2 grid gap-1.5 sm:grid-cols-2">
            {choiceEntries.map(([key, val]) => (
              <div key={key} className="flex items-start gap-1.5 text-xs">
                <span className="font-semibold">{key}.</span>
                <MarkdownRenderer content={practiceMarkdown(val)} />
              </div>
            ))}
          </div>
        ) : null}
        <div
          className={`mt-3 rounded-lg border border-dashed border-[var(--border)] ${scratchpadHeightForType(item.question_type)}`}
          aria-label={t("worksheet_scratchpad_space", { defaultValue: "手写演算留白区" })}
        />
      </li>
    );
  };

  const renderAnswerItem = (entry: A4IndexedRow) => {
    const { item, originalIndex: idx, oversized } = entry;
    return (
      <li
        key={`ans-${item.id}`}
        style={{ breakInside: "avoid" }}
        className="break-inside-avoid rounded-xl border border-[var(--border)] p-3.5 text-xs"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 font-semibold">
          <span>
            #{idx + 1} · {t("Answer")}:{" "}
            <InlineMathText text={item.correct_answer || "-"} inlineDisplayMath />
          </span>
          <span className="flex items-center gap-2">
            {showA4Guides && oversized ? (
              <span
                data-testid={`worksheet-answer-oversized-warning-${item.id}`}
                className="inline-flex items-center gap-1 rounded-full border border-[var(--dt-color-warning)] px-2 py-0.5 text-xs font-medium text-[color:var(--dt-color-warning)] print:hidden"
              >
                <AlertTriangle size={12} aria-hidden="true" />
                {tr(
                  "worksheet.a4Preview.oversizedItemWarning",
                  "Long item may span an A4 page",
                  "单题较长，可能超出单页 A4",
                )}
              </span>
            ) : null}
            {item.citation ? (
              <span className="text-[var(--muted-foreground)]">{item.citation}</span>
            ) : null}
          </span>
        </div>
        {item.user_answer ? (
          <p className="mt-1 text-[var(--muted-foreground)]">
            <InlineMathText
              text={t("worksheet_prev_wrong_answer", {
                answer: item.user_answer,
                defaultValue: `上次作答记录：${item.user_answer}`,
              })}
              inlineDisplayMath
            />
          </p>
        ) : null}
        {item.explanation ? (
          <div className="mt-2 text-xs leading-relaxed">
            <MarkdownRenderer content={practiceMarkdown(item.explanation)} />
          </div>
        ) : null}
      </li>
    );
  };

  const renderPageHeaderBadge = (pageNumber: number) => (
    <div
      data-testid="worksheet-a4-page-indicator"
      className="mb-4 flex items-center justify-between border-b border-dashed border-[var(--dt-color-line)] pb-2 text-xs text-[var(--muted-foreground)] print:hidden"
    >
      <span className="font-semibold text-[var(--dt-color-ink-2)]">
        {tr(
          "worksheet.a4Preview.pageNumber",
          "Page {{page}} / {{total}}",
          "第 {{page}} / {{total}} 页",
          { page: pageNumber, total: plan.totalPages },
        )}
      </span>
      <span className="font-mono text-xs text-[var(--dt-color-ink-3)]">
        {`A4 · ${A4_WIDTH_MM}mm × ${A4_HEIGHT_MM}mm`}
      </span>
    </div>
  );

  const renderPageBreakLine = (nextPageNumber: number) => (
    <div
      data-testid="worksheet-a4-page-break-line"
      aria-hidden="true"
      className="my-4 flex items-center gap-3 print:hidden"
    >
      <span className="h-px flex-1 border-t border-dashed border-[var(--dt-color-primary)]" />
      <span className="rounded-full border border-dashed border-[var(--dt-color-line)] bg-[var(--card)] px-2.5 py-0.5 text-xs font-medium text-[var(--muted-foreground)]">
        {tr(
          "worksheet.a4Preview.pageBreakGuide",
          "A4 page break · Next page {{page}} / {{total}} (intact question shift)",
          "A4 分页虚线 · 第 {{page}} / {{total}} 页（整题顺延防腰斩）",
          { page: nextPageNumber, total: plan.totalPages },
        )}
      </span>
      <span className="h-px flex-1 border-t border-dashed border-[var(--dt-color-primary)]" />
    </div>
  );

  return (
    <div
      data-testid="worksheet-print-preview"
      data-a4-guides={showA4Guides ? "on" : "off"}
      className="rounded-2xl border border-[var(--border)] bg-[var(--background)] p-6 print:border-none print:p-0"
    >
      {worksheetRows.length === 0 ? (
        <p className="text-center text-xs text-[var(--muted-foreground)]">
          {t("export_empty_rows", { defaultValue: "当前筛选范围内暂无题目可生成重做卷。" })}
        </p>
      ) : (
        <>
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] pb-3 print:mb-6">
            <div>
              <h3 className="text-lg font-bold">
                {deckName.trim() || "Lucern · A4 个人错题重做卷"}
              </h3>
              <p className="text-xs text-[var(--muted-foreground)]">
                {t("worksheet_section1_subtitle", {
                  count: worksheetRows.length,
                  defaultValue: `第一部分：空白重做卷（共 ${worksheetRows.length} 题 · 答案与原书出处附于卷末分页后）`,
                })}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2 print:hidden">
              <button
                type="button"
                data-testid="worksheet-a4-guides-toggle"
                aria-pressed={showA4Guides}
                onClick={() => setShowA4Guides((prev) => !prev)}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors duration-[var(--dt-duration-short)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)] ${
                  showA4Guides
                    ? "border-[var(--dt-color-primary)] bg-[var(--card)] text-[var(--dt-color-primary)]"
                    : "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)]"
                }`}
              >
                <FileSpreadsheet size={13} aria-hidden="true" />
                {tr(
                  "worksheet.a4Preview.toggleLabel",
                  "A4 Page Guides",
                  "A4 分页虚线框",
                )}
              </button>
              <button
                type="button"
                data-testid="worksheet-print-now-btn"
                onClick={triggerIsolatedPrint}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1.5 text-xs font-semibold text-[var(--primary-foreground)]"
              >
                <Download size={13} aria-hidden="true" />
                {t("worksheet_print_pdf_btn", { defaultValue: "打印 / 另存为矢量 PDF" })}
              </button>
            </div>
          </div>

          {/* A4 Pagination Summary & Anti-Split Protection Bar (hidden in print) */}
          <div
            data-testid="worksheet-a4-summary"
            className="mb-5 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-dashed border-[var(--dt-color-line)] bg-[var(--card)] px-3.5 py-2 text-xs print:hidden"
          >
            <span className="font-medium text-[var(--dt-color-ink)]">
              {tr(
                "worksheet.a4Preview.pageCountSummary",
                "Estimated {{pages}} A4 pages ({{width}}×{{height}}mm)",
                "预计排版 {{pages}} 页 A4（{{width}}×{{height}}mm）",
                { pages: plan.totalPages, width: A4_WIDTH_MM, height: A4_HEIGHT_MM },
              )}
            </span>
            <span
              data-testid="worksheet-page-split-guard-badge"
              className={`inline-flex items-center gap-1.5 font-medium ${
                plan.oversizedQuestionIds.length > 0
                  ? "text-[color:var(--dt-color-warning)]"
                  : "text-[color:var(--dt-color-success)]"
              }`}
            >
              {plan.oversizedQuestionIds.length > 0 ? (
                <>
                  <AlertTriangle size={13} aria-hidden="true" />
                  {tr(
                    "worksheet.a4Preview.oversizedWarning",
                    "{{count}} oversized item(s) may exceed one A4 page",
                    "预警：{{count}} 道超长题可能跨页溢出",
                    { count: plan.oversizedQuestionIds.length },
                  )}
                </>
              ) : (
                <>
                  <ShieldCheck size={13} aria-hidden="true" />
                  {plan.protectedSplitsCount > 0
                    ? tr(
                        "worksheet.a4Preview.antiSplitProtectedCount",
                        "Anti-split active (break-inside: avoid · {{count}} boundary shifts)",
                        "防跨页腰斩已开启（break-inside: avoid · 已顺延 {{count}} 处临界分页）",
                        { count: plan.protectedSplitsCount },
                      )
                    : tr(
                        "worksheet.a4Preview.antiSplitActive",
                        "Anti-split active (break-inside: avoid)",
                        "防跨页腰斩保护已开启（break-inside: avoid）",
                      )}
                </>
              )}
            </span>
          </div>

          {/* Section 1: Blank Redo Exam */}
          {showA4Guides ? (
            <div data-testid="worksheet-a4-sheets-container" className="space-y-2 print:space-y-6">
              {plan.blankPages.map((page, pageIdx) => (
                <div key={`blank-page-${page.pageNumber}`}>
                  {pageIdx > 0 ? renderPageBreakLine(page.pageNumber) : null}
                  <div
                    data-testid={`worksheet-a4-page-${page.pageNumber}`}
                    className="mx-auto max-w-[794px] rounded-xl border border-dashed border-[var(--dt-color-line)] bg-[var(--background)] p-5 aspect-[210/297] print:max-w-none print:aspect-auto print:border-none print:p-0"
                  >
                    {renderPageHeaderBadge(page.pageNumber)}
                    <ol className="space-y-6">
                      {page.rows.map((entry) => renderBlankQuestionItem(entry))}
                    </ol>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <ol className="space-y-6">
              {plan.blankPages.flatMap((page) => page.rows).map((entry) => renderBlankQuestionItem(entry))}
            </ol>
          )}

          {/* Section 2: Answer Key & Textbook Citations (starts on fresh page when printed) */}
          {showA4Guides && plan.answerPages.length > 0
            ? renderPageBreakLine(plan.answerPages[0].pageNumber)
            : null}
          <div
            data-testid="worksheet-answer-key-section"
            style={{ breakBefore: "page" }}
            className="mt-8 border-t-2 border-[var(--border)] pt-6"
          >
            <h4 className="mb-4 text-base font-bold">
              {t("worksheet_section2_title", {
                defaultValue: "第二部分：标准答案、历史错因与原书页码定位",
              })}
            </h4>
            {showA4Guides ? (
              <div className="space-y-2 print:space-y-4">
                {plan.answerPages.map((page, pageIdx) => (
                  <div key={`ans-page-${page.pageNumber}`}>
                    {pageIdx > 0 ? renderPageBreakLine(page.pageNumber) : null}
                    <div
                      data-testid={`worksheet-a4-page-${page.pageNumber}`}
                      className="mx-auto max-w-[794px] rounded-xl border border-dashed border-[var(--dt-color-line)] bg-[var(--background)] p-5 aspect-[210/297] print:max-w-none print:aspect-auto print:border-none print:p-0"
                    >
                      {renderPageHeaderBadge(page.pageNumber)}
                      <ol className="space-y-4">
                        {page.rows.map((entry) => renderAnswerItem(entry))}
                      </ol>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <ol className="space-y-4">
                {plan.answerPages.flatMap((page) => page.rows).map((entry) => renderAnswerItem(entry))}
              </ol>
            )}
          </div>
        </>
      )}
    </div>
  );
}
