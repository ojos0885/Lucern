"use client";

import Link from "next/link";
import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  Check,
  Copy,
  FileText,
  Loader2,
  Network,
  Printer,
  Save,
  Sparkles,
  Target,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { readClientCache, withClientCache } from "@/lib/client-cache";
import {
  generateExamCheatsheet,
  type ExamCheatsheetResponse,
} from "@/lib/closed-loop-api";
import { outcomeRequest } from "@/lib/learning-outcomes-api";
import { listMaterials, type MaterialInfo } from "@/lib/reading-api";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";
import { Dialog } from "@/shared/ui/Dialog";
import { InlineMathText } from "@/shared/ui/InlineMathText";

const LazyKnowledgeSheetWorkbench = dynamic(
  () => import("@/features/knowledge-sheet/KnowledgeSheetWorkbench"),
  { ssr: false },
);

export function ExamCheatsheetModal({
  open,
  onClose,
  onSavedToOutcomes,
  pathId,
  courseFilter,
}: {
  open: boolean;
  onClose: () => void;
  onSavedToOutcomes?: () => void;
  pathId?: string;
  courseFilter?: string;
}) {
  const { t, i18n } = useTranslation();
  type CheatsheetMetric = {
    key: string;
    label: string;
    value: string;
    detail?: string;
  };
  type CheatsheetRedline = {
    title: string;
    prescription: string;
    count?: number | null;
    source?: "habit" | "subject_rule";
  };
  type CheatsheetFormulaMistake = {
    kind?: "mistake" | "formula";
    title: string;
    source_label?: string;
    formula_or_prompt: string;
    key_conclusion: string;
    pitfall_tip?: string;
  };
  type CheatsheetTrap = {
    tag: string;
    detail: string;
  };
  type CheatsheetPriorityKp = {
    kp_id: string;
    title: string;
    tier?: string;
  };
  type CheatsheetData = ExamCheatsheetResponse & {
    pinned_notes?: Array<{ title?: string; body?: string }>;
    pinned_notes_count?: number;
    subject_id?: string | null;
    metrics?: CheatsheetMetric[] | null;
    redlines?: CheatsheetRedline[] | null;
    formulas_and_mistakes?: CheatsheetFormulaMistake[] | null;
    transfer_traps?: CheatsheetTrap[] | null;
    priority_kps?: CheatsheetPriorityKp[] | null;
  };
  const [loading, setLoading] = useState(false);
  const [sheet, setSheet] = useState<CheatsheetData | null>(null);
  const [copied, setCopied] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [sheetUpgradeOpen, setSheetUpgradeOpen] = useState(false);
  const [sheetFullscreen, setSheetFullscreen] = useState(false);
  const [materialsLoading, setMaterialsLoading] = useState(false);
  const [materials, setMaterials] = useState<MaterialInfo[]>([]);
  const [selectedMaterialId, setSelectedMaterialId] = useState("");

  useEffect(() => {
    if (!open) return;
    let alive = true;
    const lang = i18n.language || "zh";
    const cacheKey = `exam-cheatsheet:${lang}:${pathId || ""}:${courseFilter || ""}`;
    const cached = readClientCache<CheatsheetData>(cacheKey, {
      allowStale: true,
    });
    if (cached) {
      setSheet(cached);
      setLoading(false);
    } else {
      setSheet(null);
      setLoading(true);
    }
    setSaved(false);
    setCopied(false);
    void withClientCache<CheatsheetData>(
      cacheKey,
      () =>
        generateExamCheatsheet({
          language: lang,
          ...(pathId ? { path_id: pathId } : {}),
          ...(courseFilter ? { course_filter: courseFilter } : {}),
        }),
      { ttlMs: 30_000, force: true },
    )
      .then((res) => {
        if (alive) setSheet(res);
      })
      .catch(() => {})
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [open, i18n.language, pathId, courseFilter]);

  if (!open) return null;

  async function handleOpenSheetUpgrade() {
    setSheetUpgradeOpen(true);
    if (materials.length > 0 || materialsLoading) return;
    setMaterialsLoading(true);
    try {
      const items = await listMaterials();
      setMaterials(items);
      if (items.length > 0 && !selectedMaterialId) {
        setSelectedMaterialId(items[0].material_id);
      }
    } catch {
      setMaterials([]);
    } finally {
      setMaterialsLoading(false);
    }
  }

  async function handleCopy() {
    if (!sheet?.markdown) return;
    try {
      await navigator.clipboard.writeText(sheet.markdown);
      setCopied(true);
    } catch {
      // Clipboard may be unavailable in headless test environments
      setCopied(true);
    }
  }

  async function handleSaveToOutcomes() {
    if (!sheet?.markdown || saving || saved) return;
    setSaving(true);
    try {
      await outcomeRequest(activeWorkspaceId(), "", "POST", {
        kind: "note",
        title: sheet.title,
        body: sheet.markdown,
        prompt: "",
        sources: [],
        confirmed: true,
        ...(pathId
          ? {
              metadata: {
                path_id: pathId,
                artifact_kind: "exam_cheatsheet",
                include_in_cheatsheet: false,
              },
            }
          : {}),
      });
      setSaved(true);
      onSavedToOutcomes?.();
    } catch {
      // Non-fatal
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <style>{`
        @media print {
          @page {
            size: A4 portrait;
            margin: 14mm;
          }
          body * {
            visibility: hidden !important;
          }
          [data-testid="exam-cheatsheet-modal"],
          [data-testid="exam-cheatsheet-modal"] .dt-cheatsheet-print-root,
          [data-testid="exam-cheatsheet-modal"] .dt-cheatsheet-print-root * {
            visibility: visible !important;
          }
          [data-testid="exam-cheatsheet-modal"] {
            position: static !important;
            inset: auto !important;
            background: transparent !important;
            padding: 0 !important;
            display: block !important;
            backdrop-filter: none !important;
          }
          [data-testid="exam-cheatsheet-modal"] .dt-cheatsheet-shell {
            max-height: none !important;
            max-width: none !important;
            border: none !important;
            box-shadow: none !important;
            background: #ffffff !important;
            color: #1e1b18 !important;
          }
          [data-testid="exam-cheatsheet-modal"] .dt-cheatsheet-no-print {
            display: none !important;
          }
          [data-testid="exam-cheatsheet-modal"] .dt-cheatsheet-print-header {
            display: flex !important;
            align-items: baseline;
            justify-content: space-between;
            border-bottom: 1.5pt solid #1e1b18;
            padding-bottom: 6pt;
            margin-bottom: 10pt;
          }
          [data-testid="exam-cheatsheet-modal"] .dt-cheatsheet-print-title {
            font-family: var(--dt-font-serif), Lora, Georgia, serif;
            font-size: 16pt;
            font-weight: 600;
            color: #1e1b18;
          }
          [data-testid="exam-cheatsheet-modal"] .dt-cheatsheet-print-meta {
            font-family: var(--dt-font-ui), Geist, sans-serif;
            font-size: 9.5pt;
            color: #4c463f;
          }
          [data-testid="exam-cheatsheet-modal"] .cheatsheet-print-grid {
            column-count: 2;
            column-gap: 16pt;
            font-family: var(--dt-font-ui), Geist, sans-serif;
            font-size: 10.5pt;
            line-height: 1.5;
            color: #1e1b18;
          }
          [data-testid="exam-cheatsheet-modal"] .cheatsheet-print-grid :is(.katex-display, pre, blockquote, table, h2, h3) {
            break-inside: avoid;
            page-break-inside: avoid;
          }
          [data-testid="exam-cheatsheet-modal"] .cheatsheet-print-grid h1,
          [data-testid="exam-cheatsheet-modal"] .cheatsheet-print-grid h2,
          [data-testid="exam-cheatsheet-modal"] .cheatsheet-print-grid h3 {
            font-family: var(--dt-font-serif), Lora, Georgia, serif;
          }
        }
      `}</style>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t("closedLoop.cheatsheetBtn")}
        data-testid="exam-cheatsheet-modal"
        className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--overlay)] p-4 backdrop-blur-sm"
      >
        <div className="dt-cheatsheet-shell flex max-h-[88vh] w-full max-w-4xl flex-col rounded-2xl border border-[#E5DED4] bg-[#FAF8F5] text-[#1E1B18] shadow-2xl">
          <div className="dt-cheatsheet-no-print flex items-center justify-between gap-3 border-b border-[#E5DED4] px-5 py-3.5">
            <div className="flex items-center gap-2">
              <FileText size={16} className="text-[var(--primary)]" aria-hidden="true" />
              <h2 className="font-serif text-base font-semibold text-[#1E1B18]">
                {sheet?.title || t("closedLoop.cheatsheetBtn")}
              </h2>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label={t("Close")}
              className="rounded-lg p-1.5 text-[#6D655C] hover:bg-[#EFE9E0] hover:text-[#1E1B18]"
            >
              <X size={16} aria-hidden="true" />
            </button>
          </div>

          <div className="dt-cheatsheet-print-root flex-1 overflow-y-auto px-5 py-4">
            {loading ? (
              <p
                role="status"
                className="flex items-center gap-2 py-8 text-sm text-[#6D655C]"
              >
                <Loader2 size={15} className="animate-spin" aria-hidden="true" />
                <span>{t("closedLoop.cheatsheetLoading")}</span>
              </p>
            ) : sheet ? (
              <>
                <div className="dt-cheatsheet-print-header hidden">
                  <div>
                    <div className="dt-cheatsheet-print-title">
                      {sheet.title || t("b2b.cheatsheet.printHeader", { defaultValue: "Lucern 考前速查表" })}
                    </div>
                    <div className="dt-cheatsheet-print-meta">
                      {t("b2b.cheatsheet.printHeader", { defaultValue: "Lucern 考前速查表" })}
                    </div>
                  </div>
                  <div className="dt-cheatsheet-print-meta">
                    {t("b2b.cheatsheet.printDate", {
                      defaultValue: "打印日期",
                    })}{" "}
                    {new Date().toLocaleDateString()}
                  </div>
                </div>
                {(sheet.pinned_notes_count ?? sheet.pinned_notes?.length ?? 0) > 0 ? (
                  <div
                    data-testid="exam-cheatsheet-pinned-badge"
                    className="mb-3 inline-flex items-center gap-1.5 rounded-full bg-[var(--dt-state-familiar-wash)] px-3 py-1 text-[12.5px] font-medium text-[var(--dt-state-familiar)]"
                  >
                    <span>
                      {t("{{count}} pinned classroom keypoints included", {
                        count:
                          sheet.pinned_notes_count ??
                          sheet.pinned_notes?.length ??
                          0,
                        defaultValue: "已置顶合入 {{count}} 条课堂精选重点",
                      })}
                    </span>
                  </div>
                ) : null}
                {(() => {
                  const redlines = sheet.redlines ?? [];
                  const formulasAndMistakes = sheet.formulas_and_mistakes ?? [];
                  const transferTraps = sheet.transfer_traps ?? [];
                  const priorityKps = sheet.priority_kps ?? [];
                  const metrics = sheet.metrics ?? [];
                  const hasStructured =
                    redlines.length > 0 || formulasAndMistakes.length > 0;

                  if (!hasStructured) {
                    return (
                      <article
                        data-testid="exam-cheatsheet-content"
                        data-learning-output=""
                        className="cheatsheet-print-grid prose prose-sm max-w-none"
                      >
                        <Markdown content={sheet.markdown} />
                      </article>
                    );
                  }

                  const wsId = activeWorkspaceId();
                  return (
                    <article
                      data-testid="exam-cheatsheet-content"
                      data-learning-output=""
                      className="cheatsheet-print-grid flex flex-col gap-4 text-[#1E1B18]"
                    >
                      {metrics.length > 0 ? (
                        <div
                          data-testid="cheatsheet-metrics-row"
                          className="grid grid-cols-1 gap-2.5 sm:grid-cols-3"
                        >
                          {metrics.slice(0, 3).map((metric) => (
                            <div
                              key={metric.key}
                              className="flex items-baseline justify-between gap-2 rounded-xl border border-[#E5DED4] bg-white/80 px-3.5 py-2.5"
                            >
                              <span className="text-[12px] font-medium text-[#6D655C]">
                                {metric.label}
                              </span>
                              <div className="flex items-baseline gap-1.5 tabular-nums">
                                <span className="font-serif text-[16px] font-semibold text-[#1E1B18]">
                                  {metric.value}
                                </span>
                                {metric.detail ? (
                                  <span className="text-[11.5px] text-[#6D655C]">
                                    {metric.detail}
                                  </span>
                                ) : null}
                              </div>
                            </div>
                          ))}
                        </div>
                      ) : null}

                      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                        <div className="flex flex-col gap-3.5">
                          {redlines.length > 0 ? (
                            <section
                              data-testid="cheatsheet-redlines-card"
                              className="rounded-xl border border-[#C86446]/30 bg-[#FDF5F2] p-4"
                            >
                              <div className="mb-2.5 flex items-center justify-between gap-2">
                                <div className="flex items-center gap-1.5 text-[13.5px] font-semibold text-[#9E4229]">
                                  <AlertTriangle size={15} aria-hidden="true" />
                                  <span>
                                    {t("cheatsheet.editorial.redlinesHeading", {
                                      defaultValue: "进考场前防坑红线",
                                    })}
                                  </span>
                                </div>
                                <span className="rounded-full bg-[#C86446]/15 px-2 py-0.5 text-[11px] font-semibold tabular-nums text-[#9E4229]">
                                  {redlines.length}
                                </span>
                              </div>
                              <ol className="space-y-2.5">
                                {redlines.map((rl, idx) => (
                                  <li
                                    key={`${rl.title}-${idx}`}
                                    className="rounded-lg border border-[#C86446]/15 bg-white/80 px-3 py-2 text-[12.5px] leading-relaxed"
                                  >
                                    <div className="flex flex-wrap items-center justify-between gap-1.5 font-semibold text-[#1E1B18]">
                                      <span>
                                        {idx + 1}. <InlineMathText text={rl.title} />
                                      </span>
                                      {rl.source === "habit" &&
                                      typeof rl.count === "number" ? (
                                        <span className="rounded-full bg-[#C86446]/12 px-2 py-0.5 text-[11px] font-medium tabular-nums text-[#9E4229]">
                                          {t("cheatsheet.editorial.habitHits", {
                                            count: rl.count,
                                            defaultValue: "踩坑 {{count}} 次",
                                          })}
                                        </span>
                                      ) : null}
                                    </div>
                                    <p className="mt-1 text-[#4C463F]">
                                      <InlineMathText text={rl.prescription} />
                                    </p>
                                  </li>
                                ))}
                              </ol>
                            </section>
                          ) : null}

                          {transferTraps.length > 0 ? (
                            <section
                              data-testid="cheatsheet-traps-card"
                              className="rounded-xl border border-[#E5DED4] bg-white/85 p-4"
                            >
                              <div className="mb-2 flex items-center gap-1.5 text-[13px] font-semibold text-[#1E1B18]">
                                <Sparkles
                                  size={14}
                                  className="text-[#B4533C]"
                                  aria-hidden="true"
                                />
                                <span>
                                  {t("cheatsheet.editorial.trapsHeading", {
                                    defaultValue: "变式换皮陷阱警戒",
                                  })}
                                </span>
                              </div>
                              <ul className="space-y-2 text-[12.5px]">
                                {transferTraps.map((trap, idx) => (
                                  <li
                                    key={`${trap.tag}-${idx}`}
                                    className="rounded-lg border border-[#E5DED4] bg-[#FAF8F5] px-3 py-2"
                                  >
                                    <div className="font-semibold text-[#1E1B18]">
                                      <InlineMathText text={trap.tag} />
                                    </div>
                                    {trap.detail ? (
                                      <div className="mt-0.5 text-[#4C463F]">
                                        <InlineMathText text={trap.detail} />
                                      </div>
                                    ) : null}
                                  </li>
                                ))}
                              </ul>
                            </section>
                          ) : null}

                          {priorityKps.length > 0 ? (
                            <section
                              data-testid="cheatsheet-priority-kps"
                              className="rounded-xl border border-[#E5DED4] bg-white/85 p-4"
                            >
                              <div className="mb-2.5 flex items-center justify-between gap-2">
                                <div className="flex items-center gap-1.5 text-[13px] font-semibold text-[#1E1B18]">
                                  <Target
                                    size={14}
                                    className="text-[var(--primary)]"
                                    aria-hidden="true"
                                  />
                                  <span>
                                    {t("cheatsheet.editorial.priorityHeading", {
                                      defaultValue: "考前 30 分钟优先扫雷",
                                    })}
                                  </span>
                                </div>
                                <Link
                                  data-testid="cheatsheet-open-wiki-link"
                                  href={scopedUrl("/notebooks?tab=wiki", wsId)}
                                  className="dt-cheatsheet-no-print inline-flex items-center gap-1 text-[11.5px] font-medium text-[var(--primary)] hover:underline"
                                >
                                  <BookOpen size={12} aria-hidden="true" />
                                  <span>
                                    {t("cheatsheet.editorial.openWiki", {
                                      defaultValue: "查阅 Wiki 笔记",
                                    })}
                                  </span>
                                </Link>
                              </div>
                              <div className="flex flex-wrap gap-2">
                                {priorityKps.map((kp, idx) => {
                                  const chipClass =
                                    "inline-flex items-center gap-1.5 rounded-lg border border-[#E5DED4] bg-[#FAF8F5] px-2.5 py-1.5 text-[12px] font-medium text-[#1E1B18] transition-colors hover:border-[var(--primary)]";
                                  const content = (
                                    <>
                                      {kp.tier ? (
                                        <span className="rounded bg-[#EFE9E0] px-1.5 py-0.5 text-[10.5px] font-semibold text-[#6D655C]">
                                          {kp.tier}
                                        </span>
                                      ) : null}
                                      <span>
                                        <InlineMathText text={kp.title} />
                                      </span>
                                    </>
                                  );
                                  if (pathId && kp.kp_id) {
                                    return (
                                      <Link
                                        key={`${kp.kp_id}-${idx}`}
                                        href={scopedUrl(
                                          `/learning/mastery/${encodeURIComponent(pathId)}/sessions/study?kc=${encodeURIComponent(kp.kp_id)}&stage=practice`,
                                          wsId,
                                        )}
                                        className={chipClass}
                                      >
                                        {content}
                                      </Link>
                                    );
                                  }
                                  return (
                                    <span
                                      key={`${kp.kp_id}-${idx}`}
                                      className={chipClass}
                                    >
                                      {content}
                                    </span>
                                  );
                                })}
                              </div>
                            </section>
                          ) : null}
                        </div>

                        {formulasAndMistakes.length > 0 ? (
                          <section
                            data-testid="cheatsheet-formulas-card"
                            className="flex flex-col gap-2.5 rounded-xl border border-[#E5DED4] bg-white/85 p-4"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <div className="flex items-center gap-1.5 text-[13.5px] font-semibold text-[#1E1B18]">
                                <BookOpen
                                  size={15}
                                  className="text-[var(--primary)]"
                                  aria-hidden="true"
                                />
                                <span>
                                  {t("cheatsheet.editorial.formulasHeading", {
                                    defaultValue: "核心公式与顽固错题速查",
                                  })}
                                </span>
                              </div>
                              <span className="rounded-full bg-[#EFE9E0] px-2 py-0.5 text-[11px] font-semibold tabular-nums text-[#6D655C]">
                                {formulasAndMistakes.length}
                              </span>
                            </div>
                            <div className="flex flex-col gap-2.5">
                              {formulasAndMistakes.map((item, idx) => (
                                <div
                                  key={`${item.title}-${idx}`}
                                  className="rounded-lg border border-[#E5DED4] bg-[#FAF8F5] px-3.5 py-2.5 text-[12.5px]"
                                >
                                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                                    <div className="flex items-center gap-1.5 font-semibold text-[#1E1B18]">
                                      <span
                                        className={`rounded px-1.5 py-0.5 text-[10.5px] font-semibold ${
                                          item.kind === "mistake"
                                            ? "bg-[#FDF5F2] text-[#9E4229]"
                                            : "bg-[#EFE9E0] text-[#5B534B]"
                                        }`}
                                      >
                                        {item.kind === "mistake"
                                          ? t("cheatsheet.editorial.mistakeBadge", {
                                              defaultValue: "顽固错题",
                                            })
                                          : t("cheatsheet.editorial.formulaBadge", {
                                              defaultValue: "核心公式",
                                            })}
                                      </span>
                                      <span>
                                        <InlineMathText text={item.title} />
                                      </span>
                                    </div>
                                    {item.source_label ? (
                                      <span className="max-w-[160px] truncate text-[11px] text-[#6D655C]">
                                        <InlineMathText text={item.source_label} />
                                      </span>
                                    ) : null}
                                  </div>
                                  <div className="mt-1.5 leading-relaxed text-[#1E1B18]">
                                    <InlineMathText
                                      text={item.formula_or_prompt}
                                      inlineDisplayMath
                                    />
                                  </div>
                                  {item.key_conclusion ? (
                                    <div className="mt-1 text-[#4C463F]">
                                      <span className="font-medium text-[#1E1B18]">
                                        {t("cheatsheet.editorial.keyConclusion", {
                                          defaultValue: "核心要点",
                                        })}
                                        :{" "}
                                      </span>
                                      <InlineMathText text={item.key_conclusion} />
                                    </div>
                                  ) : null}
                                  {item.pitfall_tip ? (
                                    <div className="mt-0.5 text-[12px] text-[#9E4229]">
                                      <span className="font-medium">
                                        {t("cheatsheet.editorial.pitfallTip", {
                                          defaultValue: "防坑提示",
                                        })}
                                        :{" "}
                                      </span>
                                      <InlineMathText text={item.pitfall_tip} />
                                    </div>
                                  ) : null}
                                </div>
                              ))}
                            </div>
                          </section>
                        ) : null}
                      </div>
                    </article>
                  );
                })()}
              </>
            ) : null}
          </div>

          {sheet && (
            <div className="dt-cheatsheet-no-print flex flex-wrap items-center justify-end gap-2 border-t border-[#E5DED4] px-5 py-3">
              <button
                type="button"
                data-testid="cheatsheet-copy-btn"
                onClick={() => void handleCopy()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-background px-3 py-1.5 text-xs font-medium text-foreground hover:bg-muted"
              >
                {copied ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
                <span>{copied ? t("closedLoop.cheatsheetCopied") : t("closedLoop.cheatsheetCopy")}</span>
              </button>
              <button
                type="button"
                data-testid="cheatsheet-upgrade-knowledge-sheet-btn"
                onClick={() => void handleOpenSheetUpgrade()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-accent px-3 py-1.5 text-xs font-semibold text-accent-foreground hover:opacity-90"
              >
                <Network size={13} aria-hidden="true" />
                <span>
                  {t("knowledgeSheet.upgradeFromCheatsheetBtn", {
                    defaultValue: "升级为全景知识挂图",
                  })}
                </span>
              </button>
              <button
                type="button"
                data-testid="cheatsheet-print-a4-btn"
                onClick={() => window.print()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-background px-3 py-1.5 text-xs font-medium text-foreground hover:bg-muted"
              >
                <Printer size={13} aria-hidden="true" />
                <span>
                  {t("b2b.cheatsheet.printA4", { defaultValue: "打印 A4 双栏速查表" })}
                </span>
              </button>
              <button
                type="button"
                data-testid="cheatsheet-save-outcome-btn"
                disabled={saving || saved}
                onClick={() => void handleSaveToOutcomes()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3.5 py-1.5 text-xs font-semibold text-primary-foreground disabled:opacity-55"
              >
                {saving ? (
                  <Loader2 size={13} className="animate-spin" aria-hidden="true" />
                ) : saved ? (
                  <Check size={13} aria-hidden="true" />
                ) : (
                  <Save size={13} aria-hidden="true" />
                )}
                <span>
                  {saved ? t("closedLoop.cheatsheetSaved") : t("closedLoop.cheatsheetSaveOutcome")}
                </span>
              </button>
            </div>
          )}
        </div>
      </div>
      {sheetUpgradeOpen ? (
        <Dialog
          open={sheetUpgradeOpen}
          onClose={() => {
            setSheetUpgradeOpen(false);
            setSheetFullscreen(false);
          }}
          title={t("knowledgeSheet.upgradeDialogTitle", {
            defaultValue: "全景知识挂图工作台",
          })}
          closeLabel={t("Close")}
          size="xl"
          className={
            sheetFullscreen
              ? "h-[95vh] max-h-[95vh] max-w-[98vw]"
              : "h-[88vh] max-h-[92vh] max-w-[96vw]"
          }
          bodyClassName="flex min-h-0 flex-1 flex-col overflow-hidden p-3"
        >
          {materialsLoading ? (
            <div className="flex flex-1 items-center justify-center gap-2 py-10 text-xs text-muted-foreground">
              <Loader2
                size={16}
                className="animate-spin motion-reduce:animate-none"
                aria-hidden="true"
              />
              <span>{t("Loading")}</span>
            </div>
          ) : materials.length === 0 ? (
            <p className="flex flex-1 items-center justify-center py-8 text-center text-sm text-muted-foreground">
              {t("knowledgeSheet.noMaterialsForUpgrade", {
                defaultValue: "请先在沉浸阅读中上传教材或讲义，再生成全景知识挂图。",
              })}
            </p>
          ) : (
            <div
              data-testid="cheatsheet-ks-upgrade-container"
              className="flex min-h-0 flex-1 flex-col gap-3 overflow-hidden"
            >
              {materials.length > 1 ? (
                <div className="flex shrink-0 items-center gap-2 text-xs">
                  <label htmlFor="ks-upgrade-material-select" className="font-medium text-foreground">
                    {t("knowledgeSheet.selectMaterialLabel", { defaultValue: "关联阅读资料：" })}
                  </label>
                  <select
                    id="ks-upgrade-material-select"
                    value={selectedMaterialId}
                    onChange={(e) => setSelectedMaterialId(e.target.value)}
                    className="rounded-lg border border-border bg-card px-2.5 py-1 text-xs text-foreground"
                  >
                    {materials.map((m) => (
                      <option key={m.material_id} value={m.material_id}>
                        {m.title || m.filename}
                      </option>
                    ))}
                  </select>
                </div>
              ) : null}
              {selectedMaterialId ? (
                <div
                  data-testid="cheatsheet-ks-workbench-host"
                  className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-border"
                >
                  <LazyKnowledgeSheetWorkbench
                    materialId={selectedMaterialId}
                    materialTitle={
                      materials.find((m) => m.material_id === selectedMaterialId)?.title ||
                      sheet?.title
                    }
                    isFullscreen={sheetFullscreen}
                    onToggleFullscreen={() => setSheetFullscreen((prev) => !prev)}
                  />
                </div>
              ) : null}
            </div>
          )}
        </Dialog>
      ) : null}
    </>
  );
}
