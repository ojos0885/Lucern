"use client";

import { useEffect, useState } from "react";
import { ChevronDown, ChevronRight, Compass, FolderOpen, Inbox, Layers, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { isImeComposing } from "@/lib/ime";
import { stripMathDelimitersToPlainText } from "@/lib/math-plain-text";
import { findStemAtlasSubject } from "@/features/pedagogy/data/stem-atlas-catalog";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { STEM_GRADE_BAND_ORDER, type ReviewScope } from "../model/review-scope";
import type {
  SubjectOverviewNode,
  SubjectsOverviewResponse,
} from "../transport/review-workbench-api";

export interface ReviewScopeTreeProps {
  overview: SubjectsOverviewResponse | null;
  loading?: boolean;
  scope: ReviewScope;
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
  onSelectOverview: () => void;
  onSelectSubject: (subject: SubjectOverviewNode) => void;
  onSelectModule: (subject: SubjectOverviewNode, moduleId: string) => void;
  onSelectUncategorized: () => void;
  onLaunchPlacement?: (subject: SubjectOverviewNode) => void;
}

function formatPct(value: number | null): string {
  return typeof value === "number" ? `${Math.round(value)}%` : "—";
}

function resolveSubjectDisplayName(subject: SubjectOverviewNode, zh: boolean): string {
  const catalogMeta = findStemAtlasSubject(subject.subject_id);
  const rawName =
    subject.name && subject.name !== subject.subject_id ? subject.name : "";
  return (
    rawName ||
    (zh ? catalogMeta?.nameZh : catalogMeta?.nameEn) ||
    catalogMeta?.nameZh ||
    catalogMeta?.nameEn ||
    subject.subject_id
  );
}

export function ReviewScopeTree({
  overview,
  loading = false,
  scope,
  mobileOpen = false,
  onCloseMobile,
  onSelectOverview,
  onSelectSubject,
  onSelectModule,
  onSelectUncategorized,
  onLaunchPlacement,
}: ReviewScopeTreeProps) {
  const { t, i18n } = useTranslation();
  const zh = String(i18n?.language ?? "zh").toLowerCase().startsWith("zh");
  const [expandedSubjects, setExpandedSubjects] = useState<Record<string, boolean>>({});
  const [inactiveExpanded, setInactiveExpanded] = useState(false);

  useEffect(() => {
    if (!mobileOpen || !onCloseMobile) return;
    const onKey = (event: KeyboardEvent) => {
      if (isImeComposing(event)) return;
      if (event.key === "Escape") onCloseMobile();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mobileOpen, onCloseMobile]);

  const isOverviewActive =
    !scope.subjectId &&
    !scope.moduleId &&
    !scope.gradeBand &&
    !scope.uncategorized &&
    !scope.courseId &&
    !scope.materialId;

  const stemByBand = STEM_GRADE_BAND_ORDER.map((band) => {
    const items = overview?.stem_groups?.[band] ?? [];
    const active = items.filter((s) => s.activated);
    const inactive = items.filter((s) => !s.activated);
    return { band, items, active, inactive };
  });

  const inactiveStemSubjects = stemByBand.flatMap((g) => g.inactive);
  const customSubjects = overview?.custom_subjects ?? [];

  const toggleSubjectExpand = (subjectId: string) => {
    setExpandedSubjects((prev) => ({
      ...prev,
      [subjectId]: !(prev[subjectId] ?? (scope.subjectId === subjectId)),
    }));
  };

  const renderSubjectRow = (subject: SubjectOverviewNode) => {
    const displayName = resolveSubjectDisplayName(subject, zh);
    const selectedSubject =
      scope.subjectId === subject.subject_id && !scope.moduleId && !scope.uncategorized;
    const isExpanded =
      expandedSubjects[subject.subject_id] ??
      (scope.subjectId === subject.subject_id && subject.modules.length > 0);
    const hasModules = subject.modules.length > 0;
    const subjectMasteryPct = formatPct(subject.avg_mastery_pct);
    const subjectMasteryTitle =
      subject.covered_kcs > 0 &&
      typeof subject.covered_avg_mastery_pct === "number" &&
      Number.isFinite(subject.covered_avg_mastery_pct) &&
      subject.covered_avg_mastery_pct !== subject.avg_mastery_pct
        ? `${t("reviewWorkbench.scopeTree.masteryProgressTitle", {
            pct: subjectMasteryPct,
            defaultValue: "Mastery {{pct}}",
          })} · ${t("reviewWorkbench.diagnosis.coveredAvgAnnotation", {
            covered: subject.covered_kcs,
            pct: Math.round(subject.covered_avg_mastery_pct),
            defaultValue: "Practiced {{covered}} avg {{pct}}% (small sample)",
          })}`
        : t("reviewWorkbench.scopeTree.masteryProgressTitle", {
            pct: subjectMasteryPct,
            defaultValue: "Mastery {{pct}}",
          });
    const subjectMasteryWidth =
      typeof subject.avg_mastery_pct === "number"
        ? Math.max(4, Math.min(100, Math.round(subject.avg_mastery_pct)))
        : 0;

    return (
      <div key={`${subject.content_workspace_id}:${subject.subject_id}`} className="space-y-0.5">
        <div
          className={`flex items-center gap-1 rounded-[var(--dt-radius-md)] px-2 py-1.5 text-[13px] transition-colors duration-[var(--dt-duration-short)] ${
            selectedSubject
              ? "bg-[var(--accent)] font-semibold text-[var(--accent-foreground)]"
              : "text-[var(--foreground)] hover:bg-muted/60"
          }`}
        >
          {hasModules ? (
            <button
              type="button"
              aria-label={t("reviewWorkbench.scopeTree.toggleModules", {
                name: stripMathDelimitersToPlainText(displayName || subject.name),
              })}
              aria-expanded={isExpanded}
              onClick={() => toggleSubjectExpand(subject.subject_id)}
              className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-[var(--dt-radius-sm)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
            >
              {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            </button>
          ) : (
            <span className="inline-block w-6 shrink-0" />
          )}

          <button
            type="button"
            data-testid={`review-tree-subject-${subject.subject_id}`}
            onClick={() => {
              onSelectSubject(subject);
              onCloseMobile?.();
            }}
            className="flex min-w-0 flex-1 items-center justify-between gap-2 text-left"
          >
            <span className="min-w-0 truncate">{displayName}</span>
            <span className="inline-flex shrink-0 items-center gap-1.5 tabular-nums">
              {subject.due_count > 0 ? (
                <span className="rounded-[var(--dt-radius-sm)] bg-[var(--warning-surface)] px-1.5 py-0.5 text-[11px] font-medium text-[var(--warning-foreground)]">
                  {t("reviewWorkbench.scopeTree.dueBadge", {
                    count: subject.due_count,
                    defaultValue: "{{count}} due",
                  })}
                </span>
              ) : null}
              <span
                title={subjectMasteryTitle}
                className="text-[12.5px] text-[var(--muted-foreground)]"
              >
                {subjectMasteryPct}
              </span>
              <span
                aria-hidden="true"
                title={subjectMasteryTitle}
                className="inline-block h-1.5 w-5 overflow-hidden rounded-full bg-[var(--muted)]"
              >
                <span
                  className="block h-full rounded-full bg-[var(--primary)]"
                  style={{ width: `${subjectMasteryWidth}%` }}
                />
              </span>
            </span>
          </button>
        </div>

        {hasModules && isExpanded && (
          <div className="ml-5 space-y-0.5 border-l border-[var(--border)] pl-2">
            {subject.modules.map((mod) => {
              const selectedModule =
                scope.subjectId === subject.subject_id && scope.moduleId === mod.module_id;
              const modMasteryPct = formatPct(mod.avg_mastery_pct);
              const modPlainName = stripMathDelimitersToPlainText(mod.name);
              const modMasteryTitle =
                mod.covered_kcs > 0 &&
                typeof mod.covered_avg_mastery_pct === "number" &&
                Number.isFinite(mod.covered_avg_mastery_pct) &&
                mod.covered_avg_mastery_pct !== mod.avg_mastery_pct
                  ? `${modPlainName} · ${t("reviewWorkbench.scopeTree.masteryProgressTitle", {
                      pct: modMasteryPct,
                      defaultValue: "Mastery {{pct}}",
                    })} · ${t("reviewWorkbench.diagnosis.coveredAvgAnnotation", {
                      covered: mod.covered_kcs,
                      pct: Math.round(mod.covered_avg_mastery_pct),
                      defaultValue: "Practiced {{covered}} avg {{pct}}% (small sample)",
                    })}`
                  : `${modPlainName} · ${t("reviewWorkbench.scopeTree.masteryProgressTitle", {
                      pct: modMasteryPct,
                      defaultValue: "Mastery {{pct}}",
                    })}`;
              return (
                <button
                  key={mod.module_id}
                  type="button"
                  data-testid={`review-tree-module-${mod.module_id}`}
                  onClick={() => {
                    onSelectModule(subject, mod.module_id);
                    onCloseMobile?.();
                  }}
                  className={`flex w-full items-center justify-between gap-2 rounded-[var(--dt-radius-sm)] px-2 py-1 text-left text-[12.5px] transition-colors duration-[var(--dt-duration-short)] ${
                    selectedModule
                      ? "bg-[var(--accent)] font-semibold text-[var(--accent-foreground)]"
                      : "text-[var(--foreground-secondary)] hover:bg-muted/60 hover:text-[var(--foreground)]"
                  }`}
                >
                  <span className="min-w-0 truncate">
                    <InlineMathText text={mod.name} inlineDisplayMath />
                  </span>
                  <span className="inline-flex shrink-0 items-center gap-1.5 tabular-nums">
                    {mod.due_count > 0 ? (
                      <span className="rounded-[var(--dt-radius-sm)] bg-[var(--warning-surface)] px-1.5 py-0.5 text-[11px] font-medium text-[var(--warning-foreground)]">
                        {t("reviewWorkbench.scopeTree.dueBadge", {
                          count: mod.due_count,
                          defaultValue: "{{count}} due",
                        })}
                      </span>
                    ) : null}
                    <span
                      title={modMasteryTitle}
                      className="text-[12.5px] text-[var(--muted-foreground)]"
                    >
                      {modMasteryPct}
                    </span>
                    <span
                      aria-hidden="true"
                      title={modMasteryTitle}
                      className="inline-block h-1.5 w-5 overflow-hidden rounded-full bg-[var(--muted)]"
                    >
                      <span
                        className="block h-full rounded-full bg-[var(--primary)]"
                        style={{
                          width: `${
                            typeof mod.avg_mastery_pct === "number"
                              ? Math.max(4, Math.min(100, Math.round(mod.avg_mastery_pct)))
                              : 0
                          }%`,
                        }}
                      />
                    </span>
                  </span>
                </button>
              );
            })}
          </div>
        )}
      </div>
    );
  };

  const treeContent = (
    <nav
      data-testid="review-scope-tree"
      aria-label={t("reviewWorkbench.scopeTree.ariaLabel")}
      className="flex flex-col gap-3 p-3"
    >
      <div className="flex items-center justify-between md:hidden">
        <span className="text-[13px] font-semibold text-[var(--foreground)]">
          {t("reviewWorkbench.scopeTree.title")}
        </span>
        <button
          type="button"
          onClick={onCloseMobile}
          aria-label={t("Close")}
          className="inline-flex h-9 w-9 items-center justify-center rounded-[var(--dt-radius-md)] text-[var(--muted-foreground)] hover:bg-muted"
        >
          <X size={16} />
        </button>
      </div>

      <button
        type="button"
        data-testid="review-tree-overview"
        onClick={() => {
          onSelectOverview();
          onCloseMobile?.();
        }}
        className={`flex w-full items-center justify-between gap-2 rounded-[var(--dt-radius-md)] px-2.5 py-2 text-left text-[13px] transition-colors duration-[var(--dt-duration-short)] ${
          isOverviewActive
            ? "bg-[var(--accent)] font-semibold text-[var(--accent-foreground)]"
            : "text-[var(--foreground)] hover:bg-muted/60"
        }`}
      >
        <span className="flex min-w-0 items-center gap-2">
          <Layers size={14} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
          <span className="truncate">{t("reviewWorkbench.scopeTree.allOverview")}</span>
        </span>
        <span className="shrink-0 text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
          {overview
            ? t("reviewWorkbench.scopeTree.overviewSummary", {
                due: overview.total_due,
                total: overview.total_cards,
                defaultValue: "{{due}} due / {{total}}",
              })
            : "—"}
        </span>
      </button>

      {loading && !overview ? (
        <div className="space-y-2 px-2 py-2" aria-busy="true">
          <div className="h-6 rounded-[var(--dt-radius-sm)] bg-muted/60" />
          <div className="h-6 rounded-[var(--dt-radius-sm)] bg-muted/60" />
          <div className="h-6 rounded-[var(--dt-radius-sm)] bg-muted/60" />
        </div>
      ) : null}

      <div className="space-y-3 overflow-y-auto">
        {stemByBand.map(({ band, active }) =>
          active.length > 0 ? (
            <div key={band} className="space-y-1">
              <div className="px-2 text-[12.5px] font-medium text-[var(--muted-foreground)]">
                {t(`reviewWorkbench.gradeBand.${band}`)}
              </div>
              <div className="space-y-0.5">{active.map(renderSubjectRow)}</div>
            </div>
          ) : null,
        )}

        {inactiveStemSubjects.length > 0 && (
          <div className="space-y-1 border-t border-[var(--border)] pt-2">
            <button
              type="button"
              data-testid="review-tree-explore-more-btn"
              aria-expanded={inactiveExpanded}
              onClick={() => setInactiveExpanded((prev) => !prev)}
              className="flex w-full items-center justify-between gap-2 rounded-[var(--dt-radius-md)] px-2 py-1.5 text-left text-[12.5px] font-medium text-[var(--muted-foreground)] transition-colors hover:bg-muted/60 hover:text-[var(--foreground)]"
            >
              <span className="flex min-w-0 items-center gap-1.5">
                <Compass size={13} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
                <span className="truncate">
                  {t("reviewWorkbench.scopeTree.exploreMoreSubjects", {
                    count: inactiveStemSubjects.length,
                  })}
                </span>
              </span>
              {inactiveExpanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
            </button>

            {inactiveExpanded && (
              <div className="space-y-1 pl-2">
                {inactiveStemSubjects.map((subject) => (
                  <div
                    key={`inactive:${subject.subject_id}`}
                    className="flex items-center justify-between gap-1 rounded-[var(--dt-radius-sm)] px-2 py-1 text-[12.5px] hover:bg-muted/50"
                  >
                    <button
                      type="button"
                      data-testid={`review-tree-subject-${subject.subject_id}`}
                      onClick={() => {
                        onSelectSubject(subject);
                        onCloseMobile?.();
                      }}
                      className="min-w-0 flex-1 truncate text-left text-[var(--foreground-secondary)] hover:text-[var(--foreground)]"
                    >
                      {resolveSubjectDisplayName(subject, zh)}
                    </button>
                    {onLaunchPlacement && (
                      <button
                        type="button"
                        onClick={() => onLaunchPlacement(subject)}
                        className="shrink-0 text-[12.5px] font-medium text-[var(--primary)] hover:underline"
                      >
                        {t("reviewWorkbench.scopeTree.placementStart")}
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {customSubjects.length > 0 && (
          <div className="space-y-1 border-t border-[var(--border)] pt-2">
            <div className="flex items-center gap-1.5 px-2 text-[12.5px] font-medium text-[var(--muted-foreground)]">
              <FolderOpen size={13} className="shrink-0" aria-hidden="true" />
              <span>{t("reviewWorkbench.scopeTree.customGroup")}</span>
            </div>
            <div className="space-y-0.5">{customSubjects.map(renderSubjectRow)}</div>
          </div>
        )}

        {overview && overview.uncategorized_count > 0 && (
          <div className="border-t border-[var(--border)] pt-2">
            <button
              type="button"
              data-testid="review-tree-uncategorized"
              onClick={() => {
                onSelectUncategorized();
                onCloseMobile?.();
              }}
              className={`flex w-full items-center justify-between gap-2 rounded-[var(--dt-radius-md)] px-2.5 py-1.5 text-left text-[13px] transition-colors ${
                scope.uncategorized
                  ? "bg-[var(--accent)] font-semibold text-[var(--accent-foreground)]"
                  : "text-[var(--foreground-secondary)] hover:bg-muted/60 hover:text-[var(--foreground)]"
              }`}
            >
              <span className="flex min-w-0 items-center gap-1.5">
                <Inbox size={13} className="shrink-0" aria-hidden="true" />
                <span className="truncate">{t("reviewWorkbench.scopeTree.uncategorized")}</span>
              </span>
              <span className="shrink-0 text-[12.5px] tabular-nums">
                {overview.uncategorized_count}
              </span>
            </button>
          </div>
        )}
      </div>
    </nav>
  );

  return (
    <>
      <aside className="hidden w-64 shrink-0 rounded-l-[var(--dt-radius-xl)] border-r border-[var(--border)] bg-[var(--paper-sidebar)] md:block">
        <div
          data-testid="review-scope-tree-sticky"
          className="md:sticky md:top-3 md:max-h-[calc(100vh-5.5rem)] md:overflow-y-auto"
        >
          {treeContent}
        </div>
      </aside>

      {mobileOpen && (
        <div
          className="fixed inset-0 z-modal flex md:hidden"
          onKeyDown={(event) => {
            if (isImeComposing(event)) return;
            if (event.key === "Escape") onCloseMobile?.();
          }}
        >
          <div
            className="fixed inset-0 bg-[var(--overlay)]"
            aria-hidden="true"
            onClick={onCloseMobile}
          />
          <aside className="relative z-10 h-full w-72 max-w-[85vw] overflow-y-auto border-r border-[var(--border)] bg-[var(--paper-sidebar)] shadow-[var(--shadow-raised)]">
            {treeContent}
          </aside>
        </div>
      )}
    </>
  );
}
