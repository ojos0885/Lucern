import { Download } from "lucide-react";
import { useTranslation } from "react-i18next";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { practiceMarkdown } from "@/lib/practice-content";
import { filterChoiceOptionEntries } from "@/lib/practice-source-clean";
import type { PracticeExportRow } from "@/lib/practice-export-api";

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

export function WorksheetPreview({ worksheetRows, deckName, triggerIsolatedPrint }: {
  deckName: string;
  worksheetRows: PracticeExportRow[]; triggerIsolatedPrint: () => void;
}) {
  const { t } = useTranslation();
  return (
<div
  data-testid="worksheet-print-preview"
  className="rounded-2xl border border-[var(--border)] bg-[var(--background)] p-6 print:border-none print:p-0"
>
  {worksheetRows.length === 0 ? (
    <p className="text-center text-xs text-[var(--muted-foreground)]">
      {t("export_empty_rows", { defaultValue: "当前筛选范围内暂无题目可生成重做卷。" })}
    </p>
  ) : (
    <>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] pb-3 print:mb-6">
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
        <button
          type="button"
          data-testid="worksheet-print-now-btn"
          onClick={triggerIsolatedPrint}
          className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] print:hidden"
        >
          <Download size={13} />
          {t("worksheet_print_pdf_btn", { defaultValue: "打印 / 另存为矢量 PDF" })}
        </button>
      </div>

      {/* Section 1: Blank Redo Exam */}
      <ol className="space-y-6">
        {worksheetRows.map((item, idx) => (
          <li
            key={`blank-${item.id}`}
            className="break-inside-avoid border-b border-dashed border-[var(--border)] pb-4"
          >
            <div className="mb-1.5 flex items-center justify-between gap-2 text-[11px] text-[var(--muted-foreground)]">
              <span className="font-semibold text-[var(--foreground)]">
                #{idx + 1}
                {item.kc_tag ? ` · ${item.kc_tag}` : ""}
              </span>
              {item.citation && <span>[{item.citation}]</span>}
            </div>
            <div className="text-sm leading-relaxed">
              <MarkdownRenderer content={practiceMarkdown(item.question)} />
            </div>
            {(() => {
              const choiceEntries = filterChoiceOptionEntries(
                item.options as Record<string, unknown> | undefined,
              );
              return choiceEntries.length > 0 ? (
                <div className="mt-2 grid gap-1.5 sm:grid-cols-2">
                  {choiceEntries.map(([key, val]) => (
                    <div key={key} className="flex items-start gap-1.5 text-xs">
                      <span className="font-semibold">{key}.</span>
                      <MarkdownRenderer content={practiceMarkdown(val)} />
                    </div>
                  ))}
                </div>
              ) : null;
            })()}
            <div
              className={`mt-3 rounded-lg border border-dashed border-[var(--border)] ${scratchpadHeightForType(item.question_type)}`}
              aria-label={t("worksheet_scratchpad_space", { defaultValue: "手写演算留白区" })}
            />
          </li>
        ))}
      </ol>

      {/* Section 2: Answer Key & Textbook Citations (starts on fresh page when printed) */}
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
        <ol className="space-y-4">
          {worksheetRows.map((item, idx) => (
            <li
              key={`ans-${item.id}`}
              className="break-inside-avoid rounded-xl border border-[var(--border)] p-3.5 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 font-semibold">
                <span>
                  #{idx + 1} · {t("Answer")}:{" "}
                  <InlineMathText text={item.correct_answer || "-"} inlineDisplayMath />
                </span>
                {item.citation && (
                  <span className="text-[var(--muted-foreground)]">
                    {item.citation}
                  </span>
                )}
              </div>
              {item.user_answer && (
                <p className="mt-1 text-[var(--muted-foreground)]">
                  <InlineMathText
                    text={t("worksheet_prev_wrong_answer", {
                      answer: item.user_answer,
                      defaultValue: `上次作答记录：${item.user_answer}`,
                    })}
                    inlineDisplayMath
                  />
                </p>
              )}
              {item.explanation && (
                <div className="mt-2 text-xs leading-relaxed">
                  <MarkdownRenderer content={practiceMarkdown(item.explanation)} />
                </div>
              )}
            </li>
          ))}
        </ol>
      </div>
    </>
  )}
</div>
  );
}
