"use client";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { School, X } from "lucide-react";

import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { AlertTriangle, ClipboardList, Inbox, Loader2, Search } from "lucide-react";
import SpaceSectionHeader from "@/components/space/SpaceSectionHeader";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { listCourses, type StudyCourse } from "@/lib/courses-api";
import BankScopeRail from "./BankScopeRail";
import BankSelectionBar from "./BankSelectionBar";
import BankToolbar from "./BankToolbar";
import CategoryManager from "./CategoryManager";
import QuestionCard from "./QuestionCard";
import {
  BankMasteryPanel,
  entryChapterGroupKey,
  entryTopicGroupKey,
  type SelectedEvidenceGroup,
} from "./BankMasteryPanel";
import { useQuestionBank } from "./useQuestionBank";
import { EVIDENCE_BATCH_LIMIT, getEvidenceBatch, type PracticeEvidence } from "@/lib/practice-api";
import { getEntryLinks, type EntryLinks } from "@/lib/notebook-api";
import {
  fetchKcRegistry,
  retagEntryKc,
  triggerKcBackfill,
  type CanonicalKcItem,
  type KcRegistryResponse,
} from "@/lib/closed-loop-api";
import { notify } from "@/lib/notifications";
import { updateEntryKcAndTaxonomy } from "@/features/review/transport/review-workbench-api";

const PracticeExportModal = dynamic(
  () =>
    import("@/components/learning/practice/PracticeExportModal").then(
      (m) => m.PracticeExportModal,
    ),
  { ssr: false },
);

function EmptyState({
  icon: Icon,
  title,
  hint,
}: {
  icon: typeof ClipboardList;
  title: string;
  hint: string;
}) {
  return (
    <div className="flex min-h-[180px] flex-col items-center justify-center rounded-xl border border-dashed border-[var(--border)] py-8 text-center">
      <div className="mb-3 rounded-xl bg-[var(--muted)] p-2.5 text-[var(--muted-foreground)]">
        <Icon size={18} />
      </div>
      <p className="text-[14px] font-medium text-[var(--foreground)]">{title}</p>
      <p className="mt-1.5 max-w-xs text-[13px] text-[var(--muted-foreground)]">{hint}</p>
    </div>
  );
}

/**
 * Learning Space → Question Bank.
 *
 * Everything stateful lives in ``useQuestionBank``; this file is layout and
 * which empty state to show. The three jobs it has to support are review
 * (read a question back), triage (work the unfiled pile down), and filing
 * (put questions into a set) — the last one being what the surface used to
 * make impossible: categories could be created but never filled.
 */
export default function QuestionBankSection({
  embedded = false,
  mistakesOnly = false,
  taxonomyScope,
  onPractice,
  onChanged,
  onClearCourse,
  onInspectEntry,
}: {
  embedded?: boolean;
  mistakesOnly?: boolean;
  taxonomyScope?: {
    gradeBand?: string;
    subjectId?: string;
    moduleId?: string;
    kcId?: string;
    uncategorized?: boolean;
  };
  onPractice?: (ids: number[]) => void;
  onChanged?: () => void;
  onClearCourse?: () => void;
  onInspectEntry?: (entryId: number) => void;
}) {
  const { t } = useTranslation();
  const { confirm: confirmAction, dialog: confirmDialog } = useConfirmDialog();
  const router = useRouter();
  // Four-state evidence rides along with the page: one batch request, then the
  // filter/sort/badge all read the same map (no per-row fetch storm).
  const [stateFilter, setStateFilter] = useState("all");
  const [evidenceSort, setEvidenceSort] = useState<"recent" | "default">("recent");
  const [selectedEvidenceGroup, setSelectedEvidenceGroup] = useState<SelectedEvidenceGroup | null>(
    null,
  );
  const search = useSearchParams();
  // A course arrives in the URL — from its page or from a Course Study
  // hand-off — and narrows the whole surface for the visit. It is deliberately
  // not part of the scope rail: the learner keeps clicking through wrong /
  // bookmarked / a category *inside* the course.
  const courseId = search.get("course")?.trim() ?? "";

  useEffect(() => {
    setSelectedEvidenceGroup(null);
  }, [
    taxonomyScope?.gradeBand,
    taxonomyScope?.subjectId,
    taxonomyScope?.moduleId,
    taxonomyScope?.kcId,
    taxonomyScope?.uncategorized,
    courseId,
  ]);
  // T11 return trip: the reader/chat links back with `?entry=<id>`, so the
  // bank scrolls that card into view and rings it instead of dropping the
  // learner at the top of a long list.
  const focusedEntryId = Number(search.get("entry") || 0) || 0;
  const bank = useQuestionBank({
    courseId,
    mistakesOnly,
    gradeBand: taxonomyScope?.gradeBand,
    subjectId: taxonomyScope?.subjectId,
    moduleId: taxonomyScope?.moduleId,
    kcId: taxonomyScope?.kcId,
    uncategorized: taxonomyScope?.uncategorized,
  });
  const [evidenceResult, setEvidenceResult] = useState<{
    items: typeof bank.items;
    values: Record<number, PracticeEvidence>;
    done: number;
  } | null>(null);
  const [linksResult, setLinksResult] = useState<{
    items: typeof bank.items;
    values: Record<number, EntryLinks>;
    error: string;
  } | null>(null);
  // Results belong to the exact page that requested them. A new or empty page
  // renders its initial state immediately, without clearing another request.
  const evidence = evidenceResult?.items === bank.items ? evidenceResult.values : {};
  const evidenceProgress = {
    done: evidenceResult?.items === bank.items ? evidenceResult.done : 0,
    total: bank.items.length,
  };
  const links = linksResult?.items === bank.items ? linksResult.values : {};
  const linksError = linksResult?.items === bank.items ? linksResult.error : "";

  useEffect(() => {
    const ids = bank.items.map((item) => item.id);
    if (!ids.length) return;
    let cancelled = false;
    const map: Record<number, PracticeEvidence> = {};
    const pages: number[][] = [];
    for (let index = 0; index < ids.length; index += EVIDENCE_BATCH_LIMIT) {
      pages.push(ids.slice(index, index + EVIDENCE_BATCH_LIMIT));
    }
    let done = 0;
    (async () => {
      for (const page of pages) {
        try {
          const value = await getEvidenceBatch(page);
          if (cancelled) return;
          for (const item of value.items) map[item.entry_id] = item;
        } catch {
          /* a failed page just leaves those rows without a badge */
        }
        if (cancelled) return;
        done += page.length;
        setEvidenceResult({ items: bank.items, values: { ...map }, done });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [bank.items]);

  // One batch for the whole visible page: resolving page/message/notes per row
  // would be N+1 reads (session + turn + material + annotations each).
  useEffect(() => {
    const ids = bank.items.map((item) => item.id);
    if (!ids.length) return;
    let cancelled = false;
    (async () => {
      try {
        const map = await getEntryLinks(ids);
        if (!cancelled) setLinksResult({ items: bank.items, values: map, error: "" });
      } catch (error) {
        if (!cancelled) {
          setLinksResult({
            items: bank.items,
            values: {},
            error: error instanceof Error ? error.message : String(error),
          });
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [bank.items]);

  // Return-trip focus: `?entry=<id>` scrolls the row into view. The timeout
  // gives the list and its links one paint before measuring, so the ring lands
  // on the real card rather than a not-yet-mounted placeholder.
  useEffect(() => {
    if (!focusedEntryId || !bank.items.length) return;
    const timer = window.setTimeout(() => {
      document
        .querySelector<HTMLElement>(`[data-entry-id="${focusedEntryId}"]`)
        ?.scrollIntoView({ block: "center", behavior: "smooth" });
    }, 300);
    return () => window.clearTimeout(timer);
  }, [focusedEntryId, bank.items]);

  const visibleItems = bank.items
    .filter((item) => {
      if (stateFilter !== "all") {
        const state = evidence[item.id]?.state ?? "unattempted";
        if (state !== stateFilter) return false;
      }
      if (selectedEvidenceGroup) {
        const key =
          selectedEvidenceGroup.groupBy === "chapter"
            ? entryChapterGroupKey(item)
            : entryTopicGroupKey(item);
        if (key !== selectedEvidenceGroup.key) return false;
      }
      return true;
    })
    .slice()
    .sort((a, b) => {
      if (evidenceSort !== "recent") return 0;
      const at = evidence[a.id]?.reviewed_at ?? 0;
      const bt = evidence[b.id]?.reviewed_at ?? 0;
      return bt - at;
    });

  const onChangedRef = useRef(onChanged);
  useEffect(() => {
    onChangedRef.current = onChanged;
  }, [onChanged]);
  const [courseResult, setCourseResult] = useState<{ id: string; value: StudyCourse | null } | null>(null);
  const course = courseResult?.id === courseId ? courseResult?.value ?? null : null;

  useEffect(() => {
    if (!courseId) return;
    let cancelled = false;
    void listCourses()
      .then(courses => {
        if (!cancelled) setCourseResult({ id: courseId, value: courses.find(item => item.id === courseId) ?? null });
      })
      .catch(() => {
        // The scope still applies server-side; only its name is missing, and
        // the chip falls back to saying "this course".
        if (!cancelled) setCourseResult({ id: courseId, value: null });
      });
    return () => {
      cancelled = true;
    };
  }, [courseId]);
  const [managerOpen, setManagerOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [kcRegistry, setKcRegistry] = useState<KcRegistryResponse | null>(null);
  const [backfillingKc, setBackfillingKc] = useState(false);

  const loadKcRegistry = useCallback(async () => {
    try {
      const res = await fetchKcRegistry(200);
      setKcRegistry(res);
    } catch {
      /* non-fatal telemetry & quick-pick list */
    }
  }, []);

  useEffect(() => {
    void loadKcRegistry();
  }, [loadKcRegistry, bank.stats.total]);

  const handleBackfillKc = useCallback(async () => {
    setBackfillingKc(true);
    try {
      const res = await triggerKcBackfill({ limit: 500, use_llm: false });
      notify(
        t("kcRetag.backfillDone", { count: res.updated, coverage: res.coverage_pct }),
        { tone: "success" },
      );
      await Promise.all([bank.refresh(), loadKcRegistry()]);
      onChangedRef.current?.();
    } catch (err) {
      notify(
        err instanceof Error ? err.message : t("kcRetag.backfillFailed"),
        { tone: "error" },
      );
    } finally {
      setBackfillingKc(false);
    }
  }, [bank, loadKcRegistry, t]);

  const handleRetagKc = useCallback(
    async (
      entryId: number,
      payload: {
        kc_label: string;
        kc_id?: string;
        merge_old_alias?: boolean;
        grade_band?: string;
        subject_id?: string;
        module_id?: string;
      },
    ) => {
      const hasTaxonomy = Boolean(
        payload.grade_band || payload.subject_id || payload.module_id,
      );
      const res = hasTaxonomy
        ? await updateEntryKcAndTaxonomy(entryId, payload)
        : await retagEntryKc(entryId, payload);
      notify(
        t("kcRetag.updated", { label: res.kc_label }),
        { tone: "success" },
      );
      await Promise.all([bank.refresh(), loadKcRegistry()]);
      onChangedRef.current?.();
    },
    [bank, loadKcRegistry, t],
  );

  const canonicalKcs: CanonicalKcItem[] = kcRegistry?.kcs ?? [];

  const selectedIds = Array.from(bank.selectedIds);
  const searching = bank.searchInput.trim().length > 0;
  const scopeActive = Boolean(
    taxonomyScope?.gradeBand ||
      taxonomyScope?.subjectId ||
      taxonomyScope?.moduleId ||
      taxonomyScope?.kcId ||
      taxonomyScope?.uncategorized ||
      courseId,
  );

  return (
    <div className="space-y-3 pb-8">
      {!embedded && (
        <SpaceSectionHeader
          title={t("Question Bank")}
          description={t(
            "Review and organize quiz questions across sessions. Bookmark items, group them into categories, and jump back to the original chat.",
          )}
          meta={
            <>
              <span className="rounded-full border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 text-[12.5px] font-medium tabular-nums text-[var(--muted-foreground)]">
                {bank.stats.total} {t("questions.count.suffix")}
              </span>
              {courseId ? (
                <span className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] py-0.5 pl-2 pr-1 text-[12.5px] font-medium text-[var(--muted-foreground)]">
                  <Link
                    href={`/courses/${courseId}`}
                    className="inline-flex items-center gap-1 transition-colors hover:text-[var(--foreground)]"
                  >
                    <School size={11} strokeWidth={1.8} />
                    {course?.name || t("This course")}
                  </Link>
                  <button
                    type="button"
                    data-testid="bank-clear-course-btn"
                    onClick={() => {
                      if (onClearCourse) {
                        onClearCourse();
                        return;
                      }
                      const next = new URLSearchParams(search.toString());
                      next.delete("course");
                      next.set("tab", "bank");
                      router.replace(`/learning/practice?${next.toString()}`, { scroll: false });
                    }}
                    aria-label={t("Show every course")}
                    className="rounded-full p-0.5 transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                  >
                    <X size={11} />
                  </button>
                </span>
              ) : null}
            </>
          }
        />
      )}

      {onPractice && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-[13px] text-[var(--muted-foreground)]">
            {mistakesOnly
              ? t(
                  "Mistakes stay here after review. Mark a question resolved to pause its daily reviews.",
                )
              : t("Questions from every source, together with your own imports.")}
          </p>
          <button
            type="button"
            disabled={
              bank.loading ||
              bank.refreshing ||
              (selectedIds.length === 0 && !visibleItems.length)
            }
            onClick={() =>
              onPractice(
                selectedIds.length ? selectedIds : visibleItems.map(item => item.id),
              )
            }
            className="rounded-lg border border-[var(--border)] px-3 py-1.5 text-[12.5px] font-medium transition-colors hover:bg-[var(--muted)] disabled:opacity-40"
          >
            {selectedIds.length
              ? t("Practice selected ({{count}})", { count: selectedIds.length })
              : t("Practice this page")}
          </button>
        </div>
      )}

      <BankToolbar
        search={bank.searchInput}
        sort={bank.sort}
        refreshing={bank.refreshing}
        managerOpen={managerOpen}
        filters={bank.reviewFilters}
        materials={bank.materials}
        stateFilter={stateFilter}
        evidenceSort={evidenceSort}
        untaggedKcCount={kcRegistry?.coverage.untagged_entries ?? 0}
        backfillingKc={backfillingKc}
        onSearchChange={bank.setSearchInput}
        onSortChange={bank.setSort}
        onFiltersChange={bank.setReviewFilters}
        onStateFilterChange={setStateFilter}
        onEvidenceSortChange={setEvidenceSort}
        onBackfillKc={() => void handleBackfillKc()}
        onToggleManager={() => setManagerOpen(open => !open)}
        onOpenExport={() => setExportOpen(true)}
      />

      {managerOpen && (
        <CategoryManager
          categories={bank.categories}
          onCreate={async (name) => {
            const ok = await bank.addCategory(name);
            if (ok) onChangedRef.current?.();
            return ok;
          }}
          onRename={async (id, name) => {
            const ok = await bank.renameExistingCategory(id, name);
            if (ok) onChangedRef.current?.();
            return ok;
          }}
          onDelete={async (id) => {
            const ok = await bank.removeCategory(id);
            if (ok) onChangedRef.current?.();
            return ok;
          }}
        />
      )}

      <BankScopeRail
        scope={bank.scope}
        stats={bank.stats}
        categories={bank.categories}
        onSelect={bank.setScope}
        collectionMode={embedded}
      />

      <BankMasteryPanel
        scopeActive={scopeActive}
        scopeLoading={bank.loading}
        scopedItems={bank.items}
        selectedGroup={selectedEvidenceGroup}
        onSelectGroup={setSelectedEvidenceGroup}
      />

      {selectedEvidenceGroup && (
        <div className="flex flex-wrap items-center gap-2 text-[12.5px]">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-primary/30 bg-[var(--accent)] px-2.5 py-0.5 font-medium text-[var(--accent-foreground)]">
            <span>{selectedEvidenceGroup.label}</span>
            <button
              type="button"
              data-testid="bank-clear-evidence-group-btn"
              aria-label={t("Clear")}
              onClick={() => setSelectedEvidenceGroup(null)}
              className="rounded-full p-0.5 transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
            >
              <X size={12} />
            </button>
          </span>
        </div>
      )}

      {evidenceProgress.total > EVIDENCE_BATCH_LIMIT ? (
        <p data-evidence-progress="true" className="text-[12px] text-[var(--muted-foreground)]">
          {t("Processed {{done}}/{{total}}", evidenceProgress)}
        </p>
      ) : null}

      {bank.loading ? (
        <div className="flex min-h-[180px] items-center justify-center py-8">
          <Loader2 className="h-5 w-5 animate-spin text-[var(--muted-foreground)]" />
        </div>
      ) : bank.error ? (
        <div className="flex min-h-[180px] flex-col items-center justify-center rounded-[var(--dt-radius-xl)] border border-dashed border-destructive/30 py-8 text-center">
          <div className="mb-3 rounded-[var(--dt-radius-xl)] bg-destructive/10 p-2.5 text-[var(--danger-text)]">
            <AlertTriangle size={18} />
          </div>
          <p className="text-[14px] font-medium text-[var(--foreground)]">
            {t("Failed to load entries")}
          </p>
          <p className="mt-1.5 max-w-xs text-[13px] text-[var(--muted-foreground)]">{bank.error}</p>
          <button
            type="button"
            onClick={() => void bank.refresh()}
            className="mt-3 rounded-lg bg-[var(--primary)] px-4 py-1.5 text-[12px] font-medium text-[var(--primary-foreground)]"
          >
            {t("Retry")}
          </button>
        </div>
      ) : bank.items.length === 0 ? (
        searching ? (
          <EmptyState
            icon={Search}
            title={t("No matching questions")}
            hint={t("Try a different word, or clear the search to see everything.")}
          />
        ) : bank.scope.kind === "uncategorized" ? (
          <EmptyState
            icon={Inbox}
            title={t("Everything is filed")}
            hint={t("No questions are waiting to be sorted into a category.")}
          />
        ) : bank.stats.total === 0 ? (
          courseId ? (
            <EmptyState
              icon={ClipboardList}
              title={t("No questions from this course yet")}
              hint={t("Questions you answer in this course's conversations collect here.")}
            />
          ) : (
            <EmptyState
              icon={ClipboardList}
              title={t("No entries yet")}
              hint={t("Questions from your quizzes will appear here.")}
            />
          )
        ) : (
          <EmptyState
            icon={ClipboardList}
            title={t("Nothing in this view")}
            hint={t("Switch to another filter to see your other questions.")}
          />
        )
      ) : visibleItems.length === 0 ? (
        <EmptyState
          icon={ClipboardList}
          title={t("Nothing in this view")}
          hint={t("Switch to another filter to see your other questions.")}
        />
      ) : (
        <>
          {linksError ? (
            <p role="status" className="mb-2 rounded-lg border border-[var(--border)] px-3 py-2 text-[12px] text-[var(--muted-foreground)]">
              {t("Original-source links could not be resolved right now: {{error}}", { error: linksError })}
            </p>
          ) : null}
          <ul
            className={`flex flex-col gap-2.5 transition-opacity ${
              bank.refreshing ? "opacity-60" : ""
            }`}
          >
            {visibleItems.map(entry => (
              <QuestionCard
                key={entry.id}
                entry={entry}
                links={links[entry.id]}
                focused={focusedEntryId === entry.id}
                evidence={evidence[entry.id]}
                mistakesOnly={mistakesOnly}
                collapseAnswers={embedded}
                categories={bank.categories}
                selected={bank.selectedIds.has(entry.id)}
                disabled={bank.pendingIds.has(entry.id)}
                onToggleSelected={() => bank.toggleSelected(entry.id)}
                onToggleBookmark={() => {
                  void bank.toggleBookmark(entry).then((ok) => {
                    if (ok) onChangedRef.current?.();
                  });
                }}
                onToggleResolved={() => {
                  void bank.toggleResolved(entry).then((ok) => {
                    if (ok) onChangedRef.current?.();
                  });
                }}
                onDelete={() => {
                  void confirmAction({
                    title: t("Delete this entry?"),
                    confirmLabel: t("Delete"),
                    tone: "danger",
                  }).then((ok) => {
                    if (!ok) return;
                    void bank.removeEntry(entry).then((removed) => {
                      if (removed) onChangedRef.current?.();
                    });
                  });
                }}
                onFile={async (categoryId) => {
                  const ok = await bank.fileEntries([entry.id], categoryId);
                  if (ok) onChangedRef.current?.();
                  return ok;
                }}
                onUnfile={async (categoryId) => {
                  const ok = await bank.unfileEntries([entry.id], categoryId);
                  if (ok) onChangedRef.current?.();
                  return ok;
                }}
                onCreateAndFile={async (name) => {
                  const ok = await bank.fileIntoNewCategory([entry.id], name);
                  if (ok) onChangedRef.current?.();
                  return ok;
                }}
                canonicalKcs={canonicalKcs}
                onRetagKc={handleRetagKc}
                onInspectAttempts={onInspectEntry}
              />
            ))}
          </ul>

          {(bank.total > 60 || bank.page > 0) && (
            <nav
              aria-label={t("Question pages")}
              className="flex items-center justify-center gap-4 py-3 text-sm"
            >
              <button
                type="button"
                disabled={bank.page === 0 || bank.refreshing}
                onClick={() => bank.setPage(bank.page - 1)}
                className="rounded-lg border border-[var(--border)] px-3 py-2 disabled:opacity-40"
              >
                {t("Previous page")}
              </button>
              <span className="text-[var(--muted-foreground)]">
                {t("Page {{page}} of {{pages}}", {
                  page: bank.page + 1,
                  pages: Math.max(1, Math.ceil(bank.total / 60)),
                })}
              </span>
              <button
                type="button"
                disabled={(bank.page + 1) * 60 >= bank.total || bank.refreshing}
                onClick={() => bank.setPage(bank.page + 1)}
                className="rounded-lg border border-[var(--border)] px-3 py-2 disabled:opacity-40"
              >
                {t("Next page")}
              </button>
            </nav>
          )}

          <BankSelectionBar
            count={selectedIds.length}
            visibleCount={visibleItems.length}
            scope={bank.scope}
            categories={bank.categories}
            onSelectAll={() => bank.selectAll(visibleItems.map(item => item.id))}
            onClear={bank.clearSelection}
            // Clear the selection only when the write landed — a failed
            // bulk action should leave the rows staged for a retry.
            onFile={async categoryId => {
              const ok = await bank.fileEntries(selectedIds, categoryId);
              if (ok) {
                bank.clearSelection();
                onChangedRef.current?.();
              }
              return ok;
            }}
            onCreateAndFile={async name => {
              const ok = await bank.fileIntoNewCategory(selectedIds, name);
              if (ok) {
                bank.clearSelection();
                onChangedRef.current?.();
              }
              return ok;
            }}
            onUnfileFromCurrent={async () => {
              if (bank.scope.kind !== "category") return false;
              const ok = await bank.unfileEntries(selectedIds, bank.scope.categoryId);
              if (ok) {
                bank.clearSelection();
                onChangedRef.current?.();
              }
              return ok;
            }}
          />
        </>
      )}

      {exportOpen && (
        <PracticeExportModal
          open={exportOpen}
          onClose={() => setExportOpen(false)}
          selectedEntryIds={selectedIds.length > 0 ? selectedIds : undefined}
          subjectId={taxonomyScope?.subjectId}
          moduleId={taxonomyScope?.moduleId}
          defaultScope={mistakesOnly ? "mistakes" : "all"}
        />
      )}
      {confirmDialog}
    </div>
  );
}
