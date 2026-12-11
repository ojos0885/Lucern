"use client";

import {
  FeaturePage,
  PageHeader,
  pageActionClass,
  pageGridClass,
} from "@/components/layout/FeaturePage";
import {
  listKnowledgeBaseFiles,
  type KnowledgeBaseFile,
} from "@/features/knowledge/api/files";
import { knowledgeBaseRef, type KnowledgeBase } from "@/lib/knowledge-helpers";
import {
  MATERIAL_SUBJECTS,
  SUBJECT_META,
  buildMaterialWorkSummary,
  resolveKbSubject,
  type MaterialSubject,
  type MaterialWorkSummary,
} from "@/lib/materials-library-meta";
import type { ReadingLibraryMaterial } from "@/lib/reading-workspace-api";
import { BookOpen, Plus, Search, Upload } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { useTranslation } from "react-i18next";
import TextbookWorkCard from "./TextbookWorkCard";

export interface KnowledgeHomeProps {
  kbs: KnowledgeBase[];
  onOpenKb: (name: string) => void;
  onCreate: () => void;
  onQuickImportFiles: (files: File[]) => Promise<void> | void;
  onOpenReader: (
    kb: KnowledgeBase,
    summary: MaterialWorkSummary,
  ) => Promise<void> | void;
  onExtractSmartToc?: (
    kb: KnowledgeBase,
    summary: MaterialWorkSummary,
  ) => Promise<void> | void;
  onAskBook: (kbRef: string) => void;
  onRepair: (kbRef: string) => Promise<void> | void;
  onDeleteKb?: (kbRef: string) => Promise<void> | void;
}

type SubjectFilter = "all" | MaterialSubject;

export default function KnowledgeHome({
  kbs,
  onOpenKb,
  onCreate,
  onQuickImportFiles,
  onOpenReader,
  onExtractSmartToc,
  onAskBook,
  onRepair,
  onDeleteKb,
}: KnowledgeHomeProps) {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const [subjectFilter, setSubjectFilter] = useState<SubjectFilter>("all");
  const [showAllSubjects, setShowAllSubjects] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const dragDepthRef = useRef(0);

  const [readingMaterials, setReadingMaterials] = useState<
    ReadingLibraryMaterial[]
  >([]);
  const [filesByKb, setFilesByKb] = useState<
    Record<string, KnowledgeBaseFile[]>
  >({});
  const [loadedKbRefs, setLoadedKbRefs] = useState<Record<string, boolean>>({});
  const [openingKbRef, setOpeningKbRef] = useState<string | null>(null);
  const [extractingTocKbRef, setExtractingTocKbRef] = useState<string | null>(null);
  const [repairingKbRef, setRepairingKbRef] = useState<string | null>(null);
  const [deletingKbRef, setDeletingKbRef] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    void import("@/lib/reading-workspace-api")
      .then(({ listReadingLibraryMaterials }) => listReadingLibraryMaterials())
      .then((res) => {
        if (!cancelled) setReadingMaterials(res.materials ?? []);
      })
      .catch(() => {
        if (!cancelled) setReadingMaterials([]);
      });
    return () => {
      cancelled = true;
    };
  }, [kbs.length]);

  const kbRefsKey = useMemo(
    () =>
      kbs
        .filter(
          (kb) =>
            kb.metadata?.type !== "marginnote4" &&
            kb.metadata?.type !== "kiwix",
        )
        .map((kb) => knowledgeBaseRef(kb))
        .join("|"),
    [kbs],
  );

  useEffect(() => {
    const refs = kbRefsKey ? kbRefsKey.split("|").filter(Boolean) : [];
    if (!refs.length) return;
    let cancelled = false;

    const loadBatches = async () => {
      const batchSize = 4;
      for (let i = 0; i < refs.length; i += batchSize) {
        if (cancelled) return;
        const batch = refs.slice(i, i + batchSize);
        const results = await Promise.all(
          batch.map(async (kbRef) => {
            try {
              const files = await listKnowledgeBaseFiles(kbRef);
              return [kbRef, files, true] as const;
            } catch {
              return [kbRef, null, false] as const;
            }
          }),
        );
        if (cancelled) return;
        setFilesByKb((prev) => {
          let changed = false;
          const next = { ...prev };
          for (const [kbRef, files, ok] of results) {
            if (ok && files !== null) {
              next[kbRef] = files;
              changed = true;
            } else if (kbRef in next) {
              delete next[kbRef];
              changed = true;
            }
          }
          return changed ? next : prev;
        });
        setLoadedKbRefs((prev) => {
          let changed = false;
          const next = { ...prev };
          for (const [kbRef, , ok] of results) {
            if (ok) {
              next[kbRef] = true;
              changed = true;
            } else if (next[kbRef]) {
              next[kbRef] = false;
              changed = true;
            }
          }
          return changed ? next : prev;
        });
      }
    };

    void loadBatches();
    return () => {
      cancelled = true;
    };
  }, [kbRefsKey]);

  const workItems = useMemo(
    () =>
      kbs.map((kb) => {
        const kbRef = knowledgeBaseRef(kb);
        const kbFiles = filesByKb[kbRef];
        const summary = buildMaterialWorkSummary(
          kb,
          kbFiles,
          readingMaterials,
        );
        const filenames = summary.files.map((item) => item.name);
        const subject = resolveKbSubject(
          kbRef,
          kb.name,
          filenames,
          kb.metadata?.subject_id,
        );
        return {
          kb,
          kbRef,
          summary,
          filesLoaded: Boolean(loadedKbRefs[kbRef]),
          subject,
        };
      }),
    [filesByKb, kbs, loadedKbRefs, readingMaterials],
  );

  const availableSubjects = useMemo(() => {
    const present = new Set<MaterialSubject>();
    for (const item of workItems) {
      present.add(item.subject);
    }
    if (subjectFilter !== "all") {
      present.add(subjectFilter);
    }
    return MATERIAL_SUBJECTS.filter((s) => present.has(s));
  }, [subjectFilter, workItems]);

  const MAX_PRIMARY_SUBJECT_PILLS = 4;
  const visibleSubjects = showAllSubjects
    ? availableSubjects
    : availableSubjects.slice(0, MAX_PRIMARY_SUBJECT_PILLS);
  const hiddenSubjectCount = Math.max(
    0,
    availableSubjects.length - visibleSubjects.length,
  );

  const filteredItems = useMemo(() => {
    const q = query.trim().toLowerCase();
    return workItems.filter((item) => {
      if (subjectFilter !== "all" && item.subject !== subjectFilter) {
        return false;
      }
      if (!q) return true;
      if (item.kb.name.toLowerCase().includes(q)) return true;
      return item.summary.files.some((file) =>
        file.name.toLowerCase().includes(q),
      );
    });
  }, [query, subjectFilter, workItems]);

  const handleDragEnter = useCallback((event: DragEvent<HTMLElement>) => {
    if (!Array.from(event.dataTransfer.types).includes("Files")) return;
    event.preventDefault();
    event.stopPropagation();
    dragDepthRef.current += 1;
    setDragActive(true);
  }, []);

  const handleDragOver = useCallback((event: DragEvent<HTMLElement>) => {
    if (!Array.from(event.dataTransfer.types).includes("Files")) return;
    event.preventDefault();
    event.stopPropagation();
    event.dataTransfer.dropEffect = "copy";
    setDragActive(true);
  }, []);

  const handleDragLeave = useCallback((event: DragEvent<HTMLElement>) => {
    if (!Array.from(event.dataTransfer.types).includes("Files")) return;
    event.preventDefault();
    event.stopPropagation();
    dragDepthRef.current = Math.max(0, dragDepthRef.current - 1);
    if (dragDepthRef.current === 0) setDragActive(false);
  }, []);

  const handleDrop = useCallback(
    (event: DragEvent<HTMLElement>) => {
      if (!Array.from(event.dataTransfer.types).includes("Files")) return;
      event.preventDefault();
      event.stopPropagation();
      dragDepthRef.current = 0;
      setDragActive(false);
      const dropped = Array.from(event.dataTransfer.files || []);
      if (dropped.length > 0) {
        void onQuickImportFiles(dropped);
      }
    },
    [onQuickImportFiles],
  );

  const handleOpenReaderClick = useCallback(
    async (kb: KnowledgeBase, summary: MaterialWorkSummary) => {
      const ref = knowledgeBaseRef(kb);
      setOpeningKbRef(ref);
      try {
        await onOpenReader(kb, summary);
      } finally {
        setOpeningKbRef((current) => (current === ref ? null : current));
      }
    },
    [onOpenReader],
  );

  const handleExtractSmartTocClick = useCallback(
    async (kb: KnowledgeBase, summary: MaterialWorkSummary) => {
      if (!onExtractSmartToc) return;
      const ref = knowledgeBaseRef(kb);
      setExtractingTocKbRef(ref);
      try {
        await onExtractSmartToc(kb, summary);
      } finally {
        setExtractingTocKbRef((current) => (current === ref ? null : current));
      }
    },
    [onExtractSmartToc],
  );

  const handleRepairClick = useCallback(
    async (kbRef: string) => {
      setRepairingKbRef(kbRef);
      try {
        await onRepair(kbRef);
      } finally {
        setRepairingKbRef((current) => (current === kbRef ? null : current));
      }
    },
    [onRepair],
  );

  const handleDeleteClick = useCallback(
    async (kbRef: string) => {
      if (!onDeleteKb) return;
      setDeletingKbRef(kbRef);
      try {
        await onDeleteKb(kbRef);
      } finally {
        setDeletingKbRef((cur) => (cur === kbRef ? null : cur));
      }
    },
    [onDeleteKb],
  );

  return (
    <FeaturePage>
      <div
        data-testid="materials-library-dropzone"
        onDragEnter={handleDragEnter}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        className="space-y-5"
      >
        <PageHeader
          icon={BookOpen}
          title={t("materialsLibrary.title", {
            defaultValue: "Materials Library",
          })}
          description={t("materialsLibrary.description", {
            defaultValue:
              "Manage your textbooks, handouts, and study materials to read or ask questions anytime.",
          })}
          action={
            <button
              type="button"
              data-testid="materials-import-btn"
              onClick={onCreate}
              className={pageActionClass("primary")}
            >
              <Plus size={14} aria-hidden="true" />
              {t("materialsLibrary.importBtn", {
                defaultValue: "Import textbook / pack",
              })}
            </button>
          }
        />

        {/* Drag-and-drop PDF auto-import strip (shown when library has items; empty state covers initial upload) */}
        {kbs.length > 0 && (
          <div
            data-testid="materials-drop-banner"
            className={`flex items-center gap-2.5 rounded-[var(--dt-radius-lg)] border border-dashed px-4 py-2.5 text-xs transition-colors ${
              dragActive
                ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)]"
            }`}
          >
            <Upload className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>
              {dragActive
                ? t("materialsLibrary.dropActive", {
                    defaultValue: "Release to import into Materials Library",
                  })
                : t("materialsLibrary.dropHint", {
                    defaultValue:
                      "Drop PDF textbooks or handouts here to create and index a pack automatically",
                  })}
            </span>
          </div>
        )}

        {/* Subject filters + search (<= 6 visible pills, overflow collapsed under More) */}
        {kbs.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div
              role="group"
              aria-label={t("materialsLibrary.subjectLabel", {
                defaultValue: "Subject",
              })}
              className="flex flex-wrap items-center gap-1.5"
            >
              <button
                type="button"
                data-testid="materials-filter-all"
                aria-pressed={subjectFilter === "all"}
                onClick={() => setSubjectFilter("all")}
                className={`inline-flex min-h-[36px] items-center rounded-full border px-3 py-1 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] [@media(pointer:coarse)]:min-h-[44px] ${
                  subjectFilter === "all"
                    ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                    : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground-secondary)] hover:border-[var(--ring)]"
                }`}
              >
                {t("materialsLibrary.filterAll", { defaultValue: "All" })}
              </button>
              {visibleSubjects.map((subject) => {
                const active = subjectFilter === subject;
                return (
                  <button
                    key={subject}
                    type="button"
                    data-testid={`materials-filter-${subject}`}
                    aria-pressed={active}
                    onClick={() => setSubjectFilter(subject)}
                    className={`inline-flex min-h-[36px] items-center rounded-full border px-3 py-1 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] [@media(pointer:coarse)]:min-h-[44px] ${
                      active
                        ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                        : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground-secondary)] hover:border-[var(--ring)]"
                    }`}
                  >
                    {t(SUBJECT_META[subject].labelKey, {
                      defaultValue: SUBJECT_META[subject].defaultLabel,
                    })}
                  </button>
                );
              })}
              {(hiddenSubjectCount > 0 || showAllSubjects) &&
                availableSubjects.length > MAX_PRIMARY_SUBJECT_PILLS && (
                  <button
                    type="button"
                    data-testid="materials-filter-more-btn"
                    aria-expanded={showAllSubjects}
                    onClick={() => setShowAllSubjects((prev) => !prev)}
                    className="inline-flex min-h-[36px] items-center rounded-full border border-[var(--border)] bg-[var(--secondary)] px-3 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--ring)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] [@media(pointer:coarse)]:min-h-[44px]"
                  >
                    {showAllSubjects
                      ? t("v1_1_polish_a.trackD.fewerSubjects", {
                          defaultValue: "Fewer",
                        })
                      : t("v1_1_polish_a.trackD.moreSubjects", {
                          count: hiddenSubjectCount,
                          defaultValue: "More (+{{count}})",
                        })}
                  </button>
                )}
            </div>

            <div className="relative w-full sm:w-72 md:w-80">
              <Search
                className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--muted-foreground)]"
                aria-hidden="true"
              />
              <input
                data-testid="materials-search-input"
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder={t("materialsLibrary.searchPlaceholder", {
                  defaultValue: "Search textbooks, packs, or filenames…",
                })}
                aria-label={t("materialsLibrary.searchPlaceholder", {
                  defaultValue: "Search textbooks, packs, or filenames…",
                })}
                className="min-h-[36px] w-full rounded-lg border border-[var(--border)] bg-[var(--card)] py-1.5 pl-8 pr-3 text-[13px] text-[var(--foreground)] outline-none transition-colors placeholder:text-[var(--muted-foreground)] focus:border-[var(--ring)] [@media(pointer:coarse)]:min-h-[44px]"
              />
            </div>
          </div>
        )}

        {/* Library content */}
        {kbs.length === 0 ? (
          <div className="rounded-[var(--dt-radius-xl)] border border-dashed border-[var(--border)] bg-[var(--card)] px-6 py-12 text-center">
            <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-xl bg-[var(--accent)] text-[var(--primary)]">
              <BookOpen className="h-5 w-5" aria-hidden="true" />
            </div>
            <h2 className="text-[15px] font-semibold text-[var(--foreground)]">
              {t("materialsLibrary.emptyTitle", {
                defaultValue: "No textbooks or materials yet",
              })}
            </h2>
            <p className="mx-auto mt-1.5 max-w-md text-[13px] leading-relaxed text-[var(--muted-foreground)]">
              {t("materialsLibrary.emptyDesc", {
                defaultValue:
                  "Drop a PDF textbook here or click Import to read with citations and ask grounded questions.",
              })}
            </p>
            <button
              type="button"
              onClick={onCreate}
              className={`mt-5 ${pageActionClass("secondary")}`}
            >
              <Plus size={14} aria-hidden="true" />
              {t("materialsLibrary.importBtn", {
                defaultValue: "Import textbook / pack",
              })}
            </button>
          </div>
        ) : filteredItems.length === 0 ? (
          <div className="rounded-[var(--dt-radius-xl)] border border-dashed border-[var(--border)] bg-[var(--card)] px-6 py-10 text-center">
            <p className="text-[13px] text-[var(--muted-foreground)]">
              {t("materialsLibrary.noFilterMatches", {
                defaultValue: "No materials match the current subject or search.",
              })}
            </p>
            <button
              type="button"
              onClick={() => {
                setQuery("");
                setSubjectFilter("all");
              }}
              className={`mt-3 ${pageActionClass("secondary")}`}
            >
              {t("materialsLibrary.clearFilters", {
                defaultValue: "Reset filters",
              })}
            </button>
          </div>
        ) : (
          <div className={pageGridClass(2)}>
            {filteredItems.map((item) => (
              <TextbookWorkCard
                key={item.kbRef}
                kb={item.kb}
                summary={item.summary}
                filesLoaded={item.filesLoaded}
                subject={item.subject}
                onOpenReader={handleOpenReaderClick}
                onExtractSmartToc={onExtractSmartToc ? handleExtractSmartTocClick : undefined}
                onAskBook={onAskBook}
                onManage={onOpenKb}
                onRepair={handleRepairClick}
                onDelete={onDeleteKb ? handleDeleteClick : undefined}
                openingReader={openingKbRef === item.kbRef}
                extractingToc={extractingTocKbRef === item.kbRef}
                repairing={repairingKbRef === item.kbRef}
                deleting={deletingKbRef === item.kbRef}
              />
            ))}
          </div>
        )}
      </div>
    </FeaturePage>
  );
}
