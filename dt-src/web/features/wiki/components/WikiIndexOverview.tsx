"use client";

import { useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  BookOpenCheck,
  CheckCircle2,
  ChevronRight,
  FileText,
  GraduationCap,
  Library,
  RefreshCw,
  Search,
  ShieldCheck,
  Video,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { Tooltip } from "@/shared/ui/Tooltip";
import type { WikiTreeBookNode, WikiTreeResponse, WikiTreeSubjectNode } from "../model/types";

export interface WikiIndexOverviewProps {
  tree: WikiTreeResponse;
  compiledMd: string;
  openLintCount?: number;
  runningLint?: boolean;
  onRunLint?: () => void;
  onOpenMistakeArchive?: () => void;
  onNavigateWikilink: (target: string) => void;
  onSelectSubject?: (subjectId: string) => void;
}

type StageId = "junior" | "high" | "univ" | "intl";
type UnitKind = "pages" | "segments" | "chapters";

interface ParsedBookUnitMeta {
  count: number;
  unitKind: UnitKind;
}

const STAGE_ORDER: readonly StageId[] = ["junior", "high", "univ", "intl"];

function resolveSubjectStage(subj: WikiTreeSubjectNode): StageId {
  const ext = subj as WikiTreeSubjectNode & {
    grade_band?: string;
    is_intl?: boolean;
  };
  if (ext.is_intl || ext.grade_band === "international" || subj.subject_id.startsWith("intl_")) {
    return "intl";
  }
  if (ext.grade_band === "junior_high" || subj.subject_id.startsWith("j_")) {
    return "junior";
  }
  if (ext.grade_band === "high_school" || subj.subject_id.startsWith("h_")) {
    return "high";
  }
  if (ext.grade_band === "university" || subj.subject_id.startsWith("u_")) {
    return "univ";
  }
  return "univ";
}

function parseBookUnitsFromMarkdown(
  compiledMd: string,
): Map<string, ParsedBookUnitMeta> {
  const map = new Map<string, ParsedBookUnitMeta>();
  if (!compiledMd) return map;
  const lineRe =
    /\[\[(books\/[^\]|\n]+?)(?:\|[^\]\n]*)?\]\][^\n]*?\(`(\d+)\s*([^`\s)]+)`\)/gi;
  for (const match of compiledMd.matchAll(lineRe)) {
    const key = (match[1] ?? "").trim();
    const count = Number.parseInt(match[2] ?? "0", 10);
    const rawUnit = (match[3] ?? "").trim().toLowerCase();
    if (!key || !Number.isFinite(count) || count <= 0) continue;
    let unitKind: UnitKind = "pages";
    if (rawUnit === "片段" || rawUnit.startsWith("segment")) {
      unitKind = "segments";
    } else if (rawUnit === "章" || rawUnit === "节" || rawUnit.startsWith("chapter")) {
      unitKind = "chapters";
    }
    map.set(key, { count, unitKind });
  }
  return map;
}

function prettifyBookTitle(rawTitle: string): string {
  const stripped = rawTitle
    .trim()
    .replace(/\.(pdf|epub|txt|md|docx?|mp4|m4v|mkv|webm|mov|avi|vtt|srt)$/i, "");
  const cleaned = stripped.replace(/_+/g, " ").replace(/\s{2,}/g, " ").trim();
  return cleaned || rawTitle.trim();
}

function isVideoBook(
  book: WikiTreeBookNode,
  parsedUnit?: ParsedBookUnitMeta,
): boolean {
  if (parsedUnit?.unitKind === "segments") return true;
  if (parsedUnit?.unitKind === "pages" || parsedUnit?.unitKind === "chapters") {
    return false;
  }
  const mid = (book.material_id || "").toLowerCase();
  if (mid.startsWith("bili_") || mid.startsWith("lec_")) return true;
  const raw = `${book.title} ${book.book_root_key}`.toLowerCase();
  if (/\.(pdf|epub)(?:\b|$)/i.test(book.title)) return false;
  return (
    /\.(mp4|m4v|mkv|webm|mov|avi|vtt|srt)(?:\b|$)/i.test(raw) ||
    /\b(youtube|bilibili|bili|lecture)\b/i.test(raw) ||
    /视频|讲座|公开课|录播/.test(book.title)
  );
}

function bookRootKey(book: WikiTreeBookNode): string {
  return (
    book.book_root_key ||
    (book as WikiTreeBookNode & { book_page_key?: string }).book_page_key ||
    ""
  );
}

export function WikiIndexOverview({
  tree,
  compiledMd,
  openLintCount,
  runningLint = false,
  onRunLint,
  onOpenMistakeArchive,
  onNavigateWikilink,
  onSelectSubject,
}: WikiIndexOverviewProps) {
  const { t } = useTranslation();
  const [bookFilter, setBookFilter] = useState("");
  const liveLintCount =
    typeof openLintCount === "number" ? openLintCount : tree.open_lint_count;

  const subjectsByStage = useMemo(() => {
    const labels: Record<StageId, string> = {
      junior: t("v1_1_wiki.index.stageJunior", { defaultValue: "Middle School" }),
      high: t("v1_1_wiki.index.stageHigh", { defaultValue: "High School" }),
      univ: t("v1_1_wiki.index.stageUniv", { defaultValue: "University" }),
      intl: t("v1_1_wiki.index.stageIntl", {
        defaultValue: "International Courses",
      }),
    };
    const grouped: Record<StageId, WikiTreeSubjectNode[]> = {
      junior: [],
      high: [],
      univ: [],
      intl: [],
    };
    for (const subj of tree.subjects) {
      grouped[resolveSubjectStage(subj)].push(subj);
    }
    return STAGE_ORDER.map((stage) => ({
      stage,
      label: labels[stage],
      subjects: grouped[stage],
    })).filter((g) => g.subjects.length > 0);
  }, [t, tree.subjects]);

  const parsedUnits = useMemo(
    () => parseBookUnitsFromMarkdown(compiledMd),
    [compiledMd],
  );

  const { pdfBooks, videoBooks } = useMemo(() => {
    const q = bookFilter.trim().toLowerCase();
    const pdf: Array<{
      book: WikiTreeBookNode;
      rootKey: string;
      displayTitle: string;
      unitMeta?: ParsedBookUnitMeta;
    }> = [];
    const video: Array<{
      book: WikiTreeBookNode;
      rootKey: string;
      displayTitle: string;
      unitMeta?: ParsedBookUnitMeta;
    }> = [];

    for (const book of tree.books) {
      const rootKey = bookRootKey(book);
      const displayTitle = prettifyBookTitle(book.title);
      if (
        q &&
        !`${book.title} ${displayTitle} ${rootKey}`.toLowerCase().includes(q)
      ) {
        continue;
      }
      const parsed = rootKey ? parsedUnits.get(rootKey) : undefined;
      const videoFlag = isVideoBook(book, parsed);
      const fallbackMeta: ParsedBookUnitMeta | undefined =
        parsed ??
        (book.section_count > 0
          ? {
              count: book.section_count,
              unitKind: videoFlag ? "segments" : "chapters",
            }
          : undefined);
      const entry = { book, rootKey, displayTitle, unitMeta: fallbackMeta };
      if (videoFlag) {
        video.push(entry);
      } else {
        pdf.push(entry);
      }
    }
    return { pdfBooks: pdf, videoBooks: video };
  }, [bookFilter, parsedUnits, tree.books]);

  const formatUnitChip = (meta?: ParsedBookUnitMeta): string | null => {
    if (!meta || meta.count <= 0) return null;
    switch (meta.unitKind) {
      case "segments":
        return t("v1_1_wiki.index.unitSegments", {
          count: meta.count,
          defaultValue: "{{count}} segments",
        });
      case "chapters":
        return t("v1_1_wiki.index.unitChapters", {
          count: meta.count,
          defaultValue: "{{count}} chapters",
        });
      default:
        return t("v1_1_wiki.index.unitPages", {
          count: meta.count,
          defaultValue: "{{count}} pages",
        });
    }
  };

  return (
    <div
      data-testid="wiki-index-overview"
      className="space-y-5"
    >
      {/* ① Subject Knowledge Atlas */}
      <section
        data-testid="wiki-index-subjects-section"
        className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5"
      >
        <div className="mb-4 flex items-center gap-2">
          <GraduationCap
            size={17}
            className="shrink-0 text-[var(--primary)]"
            aria-hidden="true"
          />
          <h2 className="font-serif text-[16px] font-semibold text-[var(--foreground)]">
            {t("v1_1_wiki.index.subjectsHeading", {
              defaultValue: "Subject Knowledge Atlas",
            })}
          </h2>
        </div>

        <div className="space-y-5">
          {subjectsByStage.map(({ stage, label, subjects }) => (
            <div key={stage} className="space-y-2.5">
              <div className="text-[12.5px] font-semibold text-[var(--muted-foreground)]">
                {label}
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {subjects.map((subj) => {
                  const pct =
                    subj.kc_count > 0
                      ? Math.min(
                          100,
                          Math.round((subj.compiled_count / subj.kc_count) * 100),
                        )
                      : 0;
                  const countText =
                    subj.kc_count === 0
                      ? t("v1_1_wiki.tree.pendingCompile", {
                          defaultValue: "Pending",
                        })
                      : `${subj.compiled_count}/${subj.kc_count}`;

                  return (
                    <button
                      key={subj.subject_id}
                      type="button"
                      data-testid={`wiki-index-subject-${subj.subject_id}`}
                      onClick={() => {
                        if (onSelectSubject) {
                          onSelectSubject(subj.subject_id);
                        } else if (subj.pages[0]) {
                          onNavigateWikilink(subj.pages[0].page_key);
                        }
                      }}
                      className="flex min-h-[44px] flex-col justify-between gap-2.5 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3.5 text-left transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)]"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className="text-[14px] font-semibold leading-snug text-[var(--foreground)]">
                          {subj.title}
                        </span>
                        <span className="shrink-0 tabular-nums text-[12.5px] font-medium text-[var(--muted-foreground)]">
                          {countText}
                        </span>
                      </div>

                      <div className="space-y-1.5">
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--muted)]">
                          <div
                            className="h-full rounded-full bg-[var(--primary)] transition-[width]"
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                        <div className="flex flex-wrap items-center justify-between gap-1.5 text-[12.5px]">
                          <span className="tabular-nums text-[var(--muted-foreground)]">
                            {t("v1_1_wiki.index.compiledPages", {
                              count: subj.compiled_count,
                              defaultValue: "{{count}} compiled",
                            })}
                          </span>
                          {subj.stale_count > 0 ? (
                            <span
                              className="rounded-full px-2 py-0.5 text-[12.5px] font-medium tabular-nums"
                              style={{
                                backgroundColor: "var(--dt-state-decaying-wash)",
                                color: "var(--dt-state-decaying)",
                              }}
                            >
                              {t("v1_1_wiki.index.stalePages", {
                                count: subj.stale_count,
                                defaultValue: "{{count}} stale",
                              })}
                            </span>
                          ) : null}
                        </div>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* ② Textbooks & Course Catalog */}
      {tree.books.length > 0 ? (
        <section
          data-testid="wiki-index-books-section"
          className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5"
        >
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Library
                size={17}
                className="shrink-0 text-[var(--primary)]"
                aria-hidden="true"
              />
              <h2 className="font-serif text-[16px] font-semibold text-[var(--foreground)]">
                {t("v1_1_wiki.index.booksHeading", {
                  defaultValue: "Textbooks & Course Catalog",
                })}
              </h2>
            </div>

            <div className="relative w-full sm:w-[240px]">
              <Search
                size={14}
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--muted-foreground)]"
                aria-hidden="true"
              />
              <input
                type="text"
                data-testid="wiki-index-books-filter"
                value={bookFilter}
                onChange={(event) => setBookFilter(event.target.value)}
                aria-label={t("v1_1_wiki.index.filterPlaceholder", {
                  defaultValue: "Filter books or lectures…",
                })}
                placeholder={t("v1_1_wiki.index.filterPlaceholder", {
                  defaultValue: "Filter books or lectures…",
                })}
                className="min-h-[44px] w-full rounded-xl border border-[var(--input)] bg-[var(--background)] pl-9 pr-3 text-[13px] text-[var(--foreground)] outline-none focus:border-[var(--primary)]"
              />
            </div>
          </div>

          <div className="space-y-4">
            {pdfBooks.length > 0 ? (
              <div className="space-y-2">
                <div className="text-[12.5px] font-semibold text-[var(--muted-foreground)]">
                  {t("v1_1_wiki.index.booksPdfSection", {
                    defaultValue: "Textbooks & PDFs",
                  })}
                </div>
                <div className="grid grid-cols-1 gap-2">
                  {pdfBooks.map(({ book, rootKey, displayTitle, unitMeta }) => {
                    const chip = formatUnitChip(unitMeta);
                    return (
                      <Tooltip
                        key={book.material_id}
                        label={book.title}
                        as="div"
                        anchorTarget="child"
                        className="w-full"
                      >
                        <button
                          type="button"
                          data-testid={`wiki-index-book-${book.material_id}`}
                          aria-label={book.title}
                          onClick={() => {
                            if (rootKey) onNavigateWikilink(rootKey);
                          }}
                          className="flex min-h-[44px] w-full items-center justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 py-2.5 text-left transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)]"
                        >
                          <span className="flex min-w-0 items-center gap-2.5">
                            <FileText
                              size={15}
                              className="shrink-0 text-[var(--primary)]"
                              aria-hidden="true"
                            />
                            <span className="truncate text-[13.5px] font-medium text-[var(--foreground)]">
                              {displayTitle}
                            </span>
                          </span>
                          <span className="flex shrink-0 items-center gap-2">
                            {chip ? (
                              <span className="rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-0.5 text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                                {chip}
                              </span>
                            ) : null}
                            <ChevronRight
                              size={15}
                              className="text-[var(--muted-foreground)]"
                              aria-hidden="true"
                            />
                          </span>
                        </button>
                      </Tooltip>
                    );
                  })}
                </div>
              </div>
            ) : null}

            {videoBooks.length > 0 ? (
              <div className="space-y-2">
                <div className="text-[12.5px] font-semibold text-[var(--muted-foreground)]">
                  {t("v1_1_wiki.index.booksVideoSection", {
                    defaultValue: "Videos & Lectures",
                  })}
                </div>
                <div className="grid grid-cols-1 gap-2">
                  {videoBooks.map(({ book, rootKey, displayTitle, unitMeta }) => {
                    const chip = formatUnitChip(unitMeta);
                    return (
                      <Tooltip
                        key={book.material_id}
                        label={book.title}
                        as="div"
                        anchorTarget="child"
                        className="w-full"
                      >
                        <button
                          type="button"
                          data-testid={`wiki-index-book-${book.material_id}`}
                          aria-label={book.title}
                          onClick={() => {
                            if (rootKey) onNavigateWikilink(rootKey);
                          }}
                          className="flex min-h-[44px] w-full items-center justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 py-2.5 text-left transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)]"
                        >
                          <span className="flex min-w-0 items-center gap-2.5">
                            <Video
                              size={15}
                              className="shrink-0 text-[var(--primary)]"
                              aria-hidden="true"
                            />
                            <span className="truncate text-[13.5px] font-medium text-[var(--foreground)]">
                              {displayTitle}
                            </span>
                          </span>
                          <span className="flex shrink-0 items-center gap-2">
                            {chip ? (
                              <span className="rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-0.5 text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                                {chip}
                              </span>
                            ) : null}
                            <ChevronRight
                              size={15}
                              className="text-[var(--muted-foreground)]"
                              aria-hidden="true"
                            />
                          </span>
                        </button>
                      </Tooltip>
                    );
                  })}
                </div>
              </div>
            ) : null}
          </div>
        </section>
      ) : null}

      {/* ③ Study Health & Mistake Archive */}
      <section
        data-testid="wiki-index-health-section"
        className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5"
      >
        <div className="mb-4 flex items-center gap-2">
          <ShieldCheck
            size={17}
            className="shrink-0 text-[var(--primary)]"
            aria-hidden="true"
          />
          <h2 className="font-serif text-[16px] font-semibold text-[var(--foreground)]">
            {t("v1_1_wiki.index.healthHeading", {
              defaultValue: "Memory Check & Mistake Archive",
            })}
          </h2>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {/* Memory & Note Health Check */}
          <div className="flex flex-col justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--background)] p-4">
            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[13.5px] font-semibold text-[var(--foreground)]">
                  {t("v1_1_wiki.index.healthCheckTitle", {
                    defaultValue: "Memory & Note Check",
                  })}
                </span>
                {liveLintCount > 0 ? (
                  <span
                    data-testid="wiki-index-lint-count"
                    className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[12px] font-medium tabular-nums"
                    style={{
                      backgroundColor: "var(--dt-state-decaying-wash)",
                      color: "var(--dt-state-decaying)",
                    }}
                  >
                    <AlertTriangle size={12} aria-hidden="true" />
                    {t("v1_1_wiki.index.healthCountBadge", {
                      count: liveLintCount,
                      defaultValue: "{{count}} to review",
                    })}
                  </span>
                ) : (
                  <span
                    data-testid="wiki-index-lint-count"
                    className="inline-flex items-center gap-1 rounded-full bg-[var(--dt-state-verified-wash)] px-2 py-0.5 text-[12px] font-medium text-[var(--dt-state-verified)]"
                  >
                    <CheckCircle2 size={12} aria-hidden="true" />
                    {t("v1_1_wiki.index.healthCleanBadge", {
                      defaultValue: "All clear",
                    })}
                  </span>
                )}
              </div>
              <p className="text-[12.5px] leading-relaxed text-[var(--muted-foreground)]">
                {liveLintCount > 0
                  ? t("v1_1_wiki.index.healthOpenDesc", {
                      count: liveLintCount,
                      defaultValue:
                        "{{count}} decay or note consistency reminders are ready above.",
                    })
                  : t("v1_1_wiki.index.healthCleanDesc", {
                      defaultValue:
                        "Checks memory decay, broken links, and contradictions against verified practice.",
                    })}
              </p>
            </div>

            {onRunLint ? (
              <div>
                <button
                  type="button"
                  data-testid="wiki-index-run-lint-btn"
                  disabled={runningLint}
                  onClick={onRunLint}
                  className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:opacity-50"
                >
                  <RefreshCw
                    size={13}
                    className={runningLint ? "animate-spin motion-reduce:animate-none" : ""}
                    aria-hidden="true"
                  />
                  <span>
                    {runningLint
                      ? t("v1_1_wiki.index.healthRunningBtn", {
                          defaultValue: "Checking…",
                        })
                      : t("v1_1_wiki.index.healthRunBtn", {
                          defaultValue: "Run check now",
                        })}
                  </span>
                </button>
              </div>
            ) : null}
          </div>

          {/* Mistake Archive Entry */}
          <div className="flex flex-col justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--background)] p-4">
            <div className="space-y-1.5">
              <div className="flex items-center gap-1.5 text-[13.5px] font-semibold text-[var(--foreground)]">
                <BookOpenCheck
                  size={15}
                  className="shrink-0 text-[var(--primary)]"
                  aria-hidden="true"
                />
                <span>
                  {t("v1_1_wiki.index.mistakesCardTitle", {
                    defaultValue: "Mistake Archive & Index",
                  })}
                </span>
              </div>
              <p className="text-[12.5px] leading-relaxed text-[var(--muted-foreground)]">
                {t("v1_1_wiki.index.mistakesCardDesc", {
                  defaultValue:
                    "Review missed questions by subject, chapter, and root cause with source anchors.",
                })}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                data-testid="wiki-index-open-mistakes-btn"
                onClick={() => {
                  if (onOpenMistakeArchive) {
                    onOpenMistakeArchive();
                  } else {
                    onNavigateWikilink("errors/index");
                  }
                }}
                className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-primary/35 bg-[var(--accent)] px-3 text-[12.5px] font-medium text-[var(--accent-foreground)] transition-opacity hover:opacity-90"
              >
                <span>
                  {t("v1_1_wiki.index.openMistakesArchiveBtn", {
                    defaultValue: "Open Mistake Archive",
                  })}
                </span>
                <ArrowRight size={13} aria-hidden="true" />
              </button>
              {onOpenMistakeArchive ? (
                <button
                  type="button"
                  data-testid="wiki-index-open-errors-wiki-btn"
                  onClick={() => onNavigateWikilink("errors/index")}
                  className="inline-flex min-h-[38px] items-center rounded-lg px-2.5 text-[12.5px] text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
                >
                  {t("v1_1_wiki.index.openErrorsWikiBtn", {
                    defaultValue: "Wiki summary",
                  })}
                </button>
              ) : null}
            </div>
          </div>
        </div>
      </section>

      <p className="px-1 text-[12px] leading-relaxed text-[var(--muted-foreground)]">
        {t("v1_1_wiki.index.readonlyFootnote", {
          defaultValue:
            "Notes and wiki edits stay read-only with respect to verified mastery and spaced review schedules.",
        })}
      </p>
    </div>
  );
}
