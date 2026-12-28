"use client";
import { readingMaterialDisplay } from "@/lib/reading-material-display";
import { randomUuid } from "@/lib/random-uuid";

import {
  LearningEmptyState,
  LearningErrorState,
  LearningSkeleton,
} from "@/components/learning/LearningShell";

import { getSamplePacksStatus } from "@/lib/practice-export-api";
import {
  invalidateLearningLibraryCache,
  learningLibrary,
  libraryItemKey,
  readCachedLearningLibrary,
} from "@/lib/learning-library";
import { invalidateKnowledgeCaches } from "@/features/knowledge/api/catalog";
import { useCreateRequest, requestedLearningCreation } from "@/components/learning/create-request";
import { READING_MATERIALS, readingCollectionRoute, readingFolderRoute, readingMaterialRoute, requestedReadingUnit } from "@/lib/learning-routes";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  BookCheck,
  BookOpen,
  Database,
  FileStack,
  FolderPlus,
  Loader2,
  MoreHorizontal,
  PlayCircle,
  Search,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { loadDefaultTextbook, saveDefaultTextbook } from "@/lib/default-textbook";
import { notify } from "@/lib/notifications";

import {
  addReadingWorkspaceMaterial,
  createReadingWorkspace,
  retryReadingMaterial,
  type ReadingLibraryCounts,
  type ReadingLibraryFilter,
  type ReadingLibraryMaterial,
  type ReadingWorkspace,
} from "@/lib/reading-workspace-api";
import { isArchivedVideo, readingFailureMessage } from "@/lib/reading-failure";
import { normalizeWorkspaceId } from "@/shared/reading/pdf-precise-anchor";
import { listExamPaperSets } from "@/features/exam-heatmap/transport/exam-heatmap-api";

const LazyExamSetManagerDrawer = dynamic(
  () =>
    import("@/features/exam-heatmap/components/ExamSetManagerDrawer").then(
      (m) => m.ExamSetManagerDrawer,
    ),
  { ssr: false },
);

const LazyLectureAudioImportCard = dynamic(
  () =>
    import("@/features/reading-asr/components/LectureAudioImportCard").then(
      (m) => m.LectureAudioImportCard,
    ),
  { ssr: false },
);

const LazyQuickstartSamplePackCard = dynamic(
  () =>
    import("@/components/learning/QuickstartSamplePackCard").then(
      (m) => m.QuickstartSamplePackCard,
    ),
  { ssr: false },
);

import { AddMaterialsDialog } from "./AddMaterialsDialog";
import { AssignDialog } from "./AssignDialog";
import { DeleteMaterialDialog } from "./LibraryDeleteDialogs";
import { LibraryShell } from "./LibraryShell";
import {
  displayUrl,
  formatBytes,
  formatDuration,
  formatTag,
  MaterialGlyph,
  relativeDate,
  sourceKindKey,
} from "./shared";

/**
 * Grid template shared by the header and every row, so columns line up.
 * Membership earns its column before the type does: "which collections is this
 * in, and what is in none of them" is the question this view exists to answer.
 */
const GRID =
  "grid grid-cols-[28px_minmax(0,1fr)_96px_96px_28px] items-center gap-x-3 " +
  "sm:grid-cols-[32px_minmax(0,1fr)_minmax(0,200px)_96px_96px_28px] " +
  "lg:grid-cols-[32px_minmax(0,1fr)_164px_minmax(0,220px)_96px_96px_28px]";

export type MaterialCategory = "all" | "textbook" | "exam" | "video";

export function classifyMaterialCategory(
  row: ReadingLibraryMaterial,
): "textbook" | "video" {
  if (
    row.render_mode === "video" ||
    row.render_mode === "audio" ||
    row.source_kind === "youtube" ||
    row.source_kind === "bilibili" ||
    isArchivedVideo(row)
  ) {
    return "video";
  }
  return "textbook";
}

export function MaterialLibraryPage() {
  const { t, i18n } = useTranslation();
  const [materials, setMaterials] = useState<ReadingLibraryMaterial[]>(
    () =>
      (typeof readCachedLearningLibrary === "function"
        ? readCachedLearningLibrary<ReadingLibraryMaterial>("materials")?.items
        : undefined) ?? [],
  );
  const [counts, setCounts] = useState<ReadingLibraryCounts | null>(null);
  const [collections, setCollections] = useState<ReadingWorkspace[]>(
    () =>
      (typeof readCachedLearningLibrary === "function"
        ? readCachedLearningLibrary<ReadingWorkspace>("reading")?.items
        : undefined) ?? [],
  );
  const [category, setCategory] = useState<MaterialCategory>("all");
  const [filter, setFilter] = useState<ReadingLibraryFilter | "exam_set">("all");
  const [examSetsOpen, setExamSetsOpen] = useState(false);
  const [examSetMaterialIds, setExamSetMaterialIds] = useState<Set<string>>(
    () => new Set(),
  );
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(
    () =>
      typeof readCachedLearningLibrary !== "function" ||
      !readCachedLearningLibrary("materials") ||
      !readCachedLearningLibrary("reading"),
  );
  const [error, setError] = useState("");
  const router = useRouter();
  const [dropped, setDropped] = useState<File[]>([]);
  const [audio, setAudio] = useState(false);
  const [recent, setRecent] = useState<{
    material_id: string; title: string; scope: string; requestId: string;
  } | null>(null);
  const [examLoad, setExamLoad] = useState<"loading" | "error" | "done">("loading");
  const [examAttempt, setExamAttempt] = useState(0);
  const [uploadScope, setUploadScope] = useState(activeWorkspaceId);
  const [showUpload, setShowUpload] = useState(requestedLearningCreation);
  function finishUpload() {
    setDropped([]);
    setShowUpload(false);
  }
  async function openImported(action?: "breakdown") {
    if (!recent || openingMaterialId || recent.scope !== activeWorkspaceId()) return;
    setOpeningMaterialId(recent.material_id);
    try {
      const { openOrReuseReadingWorkspace } = await import("@/lib/reading-workspace-reuse");
      const workspace = await openOrReuseReadingWorkspace({
        title: recent.title.slice(0, 80), material_ids: [recent.material_id], request_id: recent.requestId,
      }, recent.scope);
      if (activeWorkspaceId() !== recent.scope) return;
      invalidateLearningLibraryCache();
      router.push(readingMaterialRoute(workspace.workspace_id, recent.material_id, recent.scope, action));
    } catch {
      notify(t("library.openFailed"), { tone: "error" });
    } finally {
      setOpeningMaterialId(null);
    }
  }
  useCreateRequest(() => {
    setMenuFor(null);
    setUploadScope(activeWorkspaceId());
    setShowUpload(true);
  });
  const [menuFor, setMenuFor] = useState<string | null>(null);

  useEffect(() => {
    if (!menuFor) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        setMenuFor(null);
      }
    };
    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as HTMLElement | null;
      if (target?.closest("[data-material-row-menu]")) return;
      setMenuFor(null);
    };
    document.addEventListener("keydown", onKeyDown, true);
    document.addEventListener("mousedown", onPointerDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown, true);
      document.removeEventListener("mousedown", onPointerDown);
    };
  }, [menuFor]);
  const [assignFor, setAssignFor] = useState<ReadingLibraryMaterial | null>(
    null
  );
  const [deleteFor, setDeleteFor] = useState<ReadingLibraryMaterial | null>(
    null
  );
  const [defaultTextbook, setDefaultTextbook] = useState<string | null>(null);
  const [savingDefault, setSavingDefault] = useState(false);
  const [openingMaterialId, setOpeningMaterialId] = useState<string | null>(null);

  const openMaterialDirect = useCallback(
    async (material: ReadingLibraryMaterial, action?: "breakdown") => {
      const scope = normalizeWorkspaceId(material.content_workspace_id);
      const startedIn = activeWorkspaceId();
      const existingTarget = material.collections?.[0];
      if (existingTarget) {
        router.push(
          readingMaterialRoute(
            existingTarget.workspace_id,
            material.material_id,
            scope,
            action,
          ),
        );
        return;
      }
      if (openingMaterialId) return;
      setOpeningMaterialId(material.material_id);
      try {
        const candidates = collections.filter(
          (row) => normalizeWorkspaceId(row.content_workspace_id) === scope,
        );
        const status = candidates.length
          ? await getSamplePacksStatus(undefined, scope).catch(() => null)
          : null;
        if (activeWorkspaceId() !== startedIn) return;
        const sampleIds = new Set(
          status?.installed?.map((pack) => pack.workspace_id),
        );
        const fallbackCol = Array.isArray(status?.installed)
          ? candidates.find((row) => !sampleIds.has(row.workspace_id))
          : candidates[0];
        if (fallbackCol) {
          await addReadingWorkspaceMaterial(
            fallbackCol.workspace_id,
            material.material_id,
            true,
            scope,
          );
          if (activeWorkspaceId() !== startedIn) return;
          invalidateLearningLibraryCache();
          router.push(
            readingMaterialRoute(
              fallbackCol.workspace_id,
              material.material_id,
              scope,
              action,
            ),
          );
          return;
        }
        const createdWs = await createReadingWorkspace(
          {
            title:
              material.title ||
              material.filename ||
              t("Immersive Reading"),
            material_ids: [material.material_id],
          },
          scope,
        );
        if (activeWorkspaceId() !== startedIn) return;
        if (createdWs?.workspace_id) {
          invalidateLearningLibraryCache();
          router.push(
            readingMaterialRoute(
              createdWs.workspace_id,
              material.material_id,
              scope,
              action,
            ),
          );
          return;
        }
      } catch {
        // Fall back cleanly to manual collection picker if workspace creation fails.
      } finally {
        setOpeningMaterialId(null);
      }
      if (activeWorkspaceId() !== startedIn) return;
      if (action) notify(t("library.openFailed"), { tone: "error" });
      else setAssignFor(material);
    },
    [collections, openingMaterialId, router, t],
  );

  useEffect(() => {
    let alive = true;
    void loadDefaultTextbook()
      .then(value => { if (alive) setDefaultTextbook(value); })
      .catch(() => { if (alive) setDefaultTextbook(null); });
    return () => {
      alive = false;
    };
  }, []);

  const toggleDefaultMaterial = useCallback(async (materialId: string) => {
    if (defaultTextbook === null || savingDefault) return;
    const token = `material:${materialId}`;
    const next = defaultTextbook === token ? "" : token;
    setSavingDefault(true);
    try {
      await saveDefaultTextbook(next);
      setDefaultTextbook(next);
    } catch {
      notify(t("Failed to save."), { tone: "error" });
    } finally {
      setSavingDefault(false);
    }
  }, [defaultTextbook, savingDefault, t]);

  const [dropActive, setDropActive] = useState(false);
  const dropDepthRef = useRef(0);
  const hasRows = useRef(materials.length > 0);
  const lastRefresh = useRef(0);
  const refresh = useCallback(async (force = false) => {
    const request = ++lastRefresh.current;
    setError("");
    if (force && !hasRows.current) setLoading(true);
    try {
      const [library, collectionRows] = await Promise.all([
        learningLibrary<ReadingLibraryMaterial>("materials", { force }),
        learningLibrary<ReadingWorkspace>("reading", { force }),
      ]);
      if (request !== lastRefresh.current) return;
      if (!Array.isArray(library?.items)) throw new Error(t("Could not load your library."));
      const materialItems = library.items;
      const collectionItems = Array.isArray(collectionRows?.items) ? collectionRows.items : [];
      hasRows.current = materialItems.length > 0;
      setMaterials(materialItems);
      setCounts(null);
      setCollections(collectionItems);
      const params = new URLSearchParams(window.location.search);
      const requested = params.get('assign');
      const requestedCategory = params.get('category');
      const requestedTab = params.get('tab');
      if (
        requestedCategory === 'textbook' ||
        requestedCategory === 'exam' ||
        requestedCategory === 'video'
      ) {
        setCategory(requestedCategory);
      } else if (requestedTab === 'textbook' || requestedTab === 'exam' || requestedTab === 'video') {
        setCategory(requestedTab);
      }
      if (requestedTab) {
        const cleaned = new URLSearchParams(window.location.search);
        cleaned.delete('tab');
        router.replace(
          `${window.location.pathname}${cleaned.size ? `?${cleaned}` : ''}`,
          { scroll: false },
        );
      }
      const requestedMaterial = params.get('material');
      const requestedUnit = requestedReadingUnit(params);
      const requestedPage = params.get('page');
      const requestedBbox = params.get('bbox');
      const requestedBboxSpace = params.get('bboxSpace');
      const requestedQuote = params.get('quote');
      const requestedAnchorSrc = params.get('anchor_src');
      const requestedAnchorId = params.get('anchor_id');
      const requestedScrollAlign = params.get('scrollAlign');
      const requestedPreferBbox = params.get('preferBbox');
      if (requestedMaterial) {
        const hit = materialItems.find(row => row.material_id === requestedMaterial) ?? null;
        const unitNum = Number.parseInt(String(requestedUnit || ''), 10);
        const targetCol = hit?.collections?.[0];
        const openInReader = (workspaceId: string, contentWsId: string) => {
          const normalizedContentWs = normalizeWorkspaceId(contentWsId);
          const destBase = readingCollectionRoute(workspaceId, normalizedContentWs);
          const destUrl = new URL(destBase, window.location.origin);
          destUrl.searchParams.set('material', hit!.material_id);
          if (Number.isFinite(unitNum) && unitNum > 0) {
            destUrl.searchParams.set('unit', String(unitNum));
            destUrl.searchParams.set('page', requestedPage?.trim() || String(unitNum));
          }
          if (requestedBbox) destUrl.searchParams.set('bbox', requestedBbox);
          if (requestedBboxSpace) destUrl.searchParams.set('bboxSpace', requestedBboxSpace);
          if (requestedQuote) destUrl.searchParams.set('quote', requestedQuote);
          if (requestedAnchorSrc) destUrl.searchParams.set('anchor_src', requestedAnchorSrc);
          if (requestedAnchorId) destUrl.searchParams.set('anchor_id', requestedAnchorId);
          if (requestedScrollAlign) destUrl.searchParams.set('scrollAlign', requestedScrollAlign);
          if (requestedPreferBbox) destUrl.searchParams.set('preferBbox', requestedPreferBbox);
          router.replace(`${destUrl.pathname}${destUrl.search}`, { scroll: false });
        };
        if (hit && targetCol) {
          openInReader(targetCol.workspace_id, normalizeWorkspaceId(hit.content_workspace_id));
          return;
        }
        // M08: When deep-linking from Practice ("Read p.X") to an unassigned material,
        // auto-open it inside an existing or newly created reading collection so the reader canvas mounts directly.
        if (hit) {
          try {
            const scope = normalizeWorkspaceId(hit.content_workspace_id);
            const candidates = collectionItems.filter(row => normalizeWorkspaceId(row.content_workspace_id) === scope);
            const status = candidates.length ? await getSamplePacksStatus(undefined, scope).catch(() => null) : null;
            const sampleIds = new Set(status?.installed?.map(pack => pack.workspace_id));
            const fallbackCol = Array.isArray(status?.installed)
              ? candidates.find(row => !sampleIds.has(row.workspace_id))
              : undefined;
            if (fallbackCol) {
              await addReadingWorkspaceMaterial(fallbackCol.workspace_id, hit.material_id, true, scope);
              openInReader(fallbackCol.workspace_id, scope);
              return;
            }
            const createdWs = await createReadingWorkspace(
              {
                title: hit.title || hit.filename || t("Immersive Reading"),
                material_ids: [hit.material_id],
              },
              scope,
            );
            if (createdWs?.workspace_id) {
              openInReader(createdWs.workspace_id, scope);
              return;
            }
          } catch {
            // Fall back cleanly to manual collection picker if workspace creation fails.
          }
          setAssignFor(hit);
          setSearch(hit.title || hit.filename || '');
        }
        const cleaned = new URLSearchParams(window.location.search);
        cleaned.delete('material');
        cleaned.delete('unit');
        cleaned.delete('page');
        cleaned.delete('bbox');
        cleaned.delete('bboxSpace');
        cleaned.delete('quote');
        cleaned.delete('anchor_src');
        cleaned.delete('anchor_id');
        cleaned.delete('scrollAlign');
        cleaned.delete('preferBbox');
        router.replace(`${window.location.pathname}${cleaned.size ? `?${cleaned}` : ''}`, { scroll: false });
      } else if (requested) {
        setAssignFor(materialItems.find(row => row.material_id === requested) ?? null);
        const next = new URLSearchParams(window.location.search);
        next.delete('assign');
        router.replace(`${window.location.pathname}${next.size ? `?${next}` : ''}`, { scroll: false });
      }
    } catch (caught) {
      if (request !== lastRefresh.current) return;
      setError(
        caught instanceof Error
          ? caught.message
          : t("Could not load your library.")
      );
    } finally {
      if (request === lastRefresh.current) setLoading(false);
    }
  }, [t, router]);

  useEffect(() => {
    const timer = window.setTimeout(() => void refresh(true), 80);
    return () => window.clearTimeout(timer);
  }, [refresh]);

  // Until the server reports totals, derive what we can from the rows on
  // screen so the filter chips are never blank.
  const tally = useMemo(() => {
    if (counts) return counts;
    return {
      all: materials.length,
      unassigned: materials.filter(row => !(row.collections ?? []).length)
        .length,
      processing: materials.filter(
        row => row.status === "processing" || row.status === "queued"
      ).length,
      failed: materials.filter(row => row.status === "failed").length,
      by_kind: {},
    } satisfies ReadingLibraryCounts;
  }, [counts, materials]);

  const categoryTally = useMemo(() => {
    let textbook = 0;
    let video = 0;
    let exam = 0;
    for (const row of materials) {
      const cat = classifyMaterialCategory(row);
      if (cat === "video") video += 1;
      else textbook += 1;
      if (examSetMaterialIds.has(row.material_id)) exam += 1;
    }
    return { all: materials.length, textbook, exam, video };
  }, [materials, examSetMaterialIds]);

  const examFilterActive = category === "exam" || filter === "exam_set";

  useEffect(() => {
    if (!examFilterActive) return;
    let alive = true;
    setExamLoad("loading");
    void listExamPaperSets()
      .then((res) => {
        if (!alive) return;
        const ids = new Set<string>();
        for (const s of res.sets ?? []) {
          for (const mid of s.member_material_ids ?? []) {
            ids.add(mid);
          }
        }
        setExamSetMaterialIds(ids);
        setExamLoad("done");
      })
      .catch(() => {
        if (alive) setExamLoad("error");
      });
    return () => {
      alive = false;
    };
  }, [examFilterActive, examAttempt]);

  const waitingForExam = examFilterActive && examLoad === "loading";
  const examError = examFilterActive && examLoad === "error";
  const visibleMaterials = materials.filter(row =>
    (category === "all" ||
      (category === "exam"
        ? examSetMaterialIds.has(row.material_id)
        : classifyMaterialCategory(row) === category)) &&
    (!search || `${row.title} ${row.filename}`.toLowerCase().includes(search.toLowerCase())) &&
    (filter === "all" || (filter === "exam_set" ? examSetMaterialIds.has(row.material_id) : filter === "unassigned" ? !(row.collections ?? []).length : filter === "processing" ? ["processing", "queued"].includes(row.status) : row.status === "failed"))
  );

  const categoryTabs: ReadonlyArray<{
    id: MaterialCategory;
    label: string;
    count?: number;
    icon: typeof BookOpen | null;
  }> = [
    { id: "all", label: t("All"), count: categoryTally.all, icon: null },
    { id: "textbook", label: t("materialCategory.textbook"), count: categoryTally.textbook, icon: BookOpen },
    {
      id: "exam",
      label: t("examHeatmap.library.examSetFilterChip", { defaultValue: "Exam Papers" }),
      count: examLoad === "done" ? categoryTally.exam : undefined,
      icon: FileStack,
    },
    { id: "video", label: t("materialCategory.video"), count: categoryTally.video, icon: PlayCircle },
  ];

  return (
    <div
      className={`h-full transition-colors ${
        dropActive ? "rounded-xl ring-2 ring-inset ring-primary/50 bg-accent/25" : ""
      }`}
      data-testid="library-drop-area"
      onDragEnter={event => {
        if (!event.dataTransfer.types.includes("Files")) return;
        event.preventDefault();
        dropDepthRef.current += 1;
        setDropActive(true);
      }}
      onDragOver={event => {
        if (!event.dataTransfer.types.includes("Files")) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = "copy";
        setDropActive(true);
      }}
      onDragLeave={event => {
        if (!event.dataTransfer.types.includes("Files")) return;
        event.preventDefault();
        dropDepthRef.current = Math.max(0, dropDepthRef.current - 1);
        if (dropDepthRef.current === 0) setDropActive(false);
      }}
      onDrop={event => {
        dropDepthRef.current = 0;
        setDropActive(false);
        if (event.defaultPrevented || !event.dataTransfer.files.length) return;
        event.preventDefault();
        if (showUpload || assignFor || deleteFor || examSetsOpen) return;
        setDropped(Array.from(event.dataTransfer.files));
        setUploadScope(activeWorkspaceId());
        setShowUpload(true);
      }}>
    <LibraryShell
      view="materials"
      materialCount={tally.all}
      collectionCount={collections.length}
      actionLabel={t("Upload material")}
      onAction={() => {
        setMenuFor(null);
        setUploadScope(activeWorkspaceId());
        setShowUpload(true);
      }}
    >
      {audio && (
        <LazyLectureAudioImportCard defaultExpanded onImported={() => {
          invalidateLearningLibraryCache();
          invalidateKnowledgeCaches();
          void refresh(true);
        }} />
      )}
      {recent && recent.scope === activeWorkspaceId() && (
        <div role="status" className="flex items-center gap-3 py-2 text-sm">
          <span className="min-w-0 truncate">{t("library.uploaded", { title: recent.title })}</span>
          <button type="button" data-testid="uploaded-breakdown" disabled={Boolean(openingMaterialId)}
            onClick={() => void openImported("breakdown")}
            className="min-h-9 shrink-0 rounded-lg bg-primary px-3 font-medium text-primary-foreground hover:bg-primary/90 disabled:opacity-50">
            {t("problemBreakdown.action")}
          </button>
          <button type="button" disabled={Boolean(openingMaterialId)} onClick={() => void openImported()}
            className="min-h-11 shrink-0 font-medium text-primary hover:underline">
            {t("materialsLibrary.actionRead")}
          </button>
          <button type="button" className="size-11 shrink-0" onClick={() => setRecent(null)} aria-label={t("Dismiss")}>
            <X size={16} />
          </button>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex h-9 min-w-[180px] flex-1 items-center gap-2 rounded-lg border border-[var(--border)] px-2.5 sm:max-w-[330px]">
          <Search
            size={13}
            className="shrink-0 text-[var(--muted-foreground)]"
          />
          <input
            value={search}
            onChange={event => setSearch(event.target.value)}
            placeholder={t("Search by title, file name or link")}
            className="min-w-0 flex-1 bg-transparent text-[12px] outline-none placeholder:text-[var(--muted-foreground)]"
          />
          {!!search && (
            <button
              type="button"
              onClick={() => setSearch("")}
              aria-label={t("Clear")}
            >
              <X size={12} className="text-[var(--muted-foreground)]" />
            </button>
          )}
        </label>
        <div
          data-testid="material-category-tabs"
          className="inline-flex flex-wrap items-center gap-1 rounded-xl border border-border bg-muted/45 p-1"
        >
          {categoryTabs.map((item) => {
            const Icon = item.icon;
            const active = category === item.id;
            return (
              <button
                key={item.id}
                type="button"
                data-testid={`material-category-${item.id}`}
                aria-pressed={active}
                onClick={() => setCategory(item.id)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                  active
                    ? "bg-[var(--card)] text-[var(--foreground)] shadow-xs"
                    : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                }`}
              >
                {Icon && <Icon size={12} className={active ? "text-[var(--primary)]" : ""} aria-hidden="true" />}
                <span>{item.label}</span>
                {typeof item.count === "number" && (
                  <span className="tabular-nums text-xs opacity-70">{item.count}</span>
                )}
              </button>
            );
          })}
        </div>

        <details className="relative">
          <summary className="cursor-pointer py-2 text-sm font-medium text-foreground">
            {filter === "all" ? t("library.moreFilters") : t("library.filterActive")}
          </summary>
          <div className="flex flex-wrap items-center gap-1.5">
          <FilterChip
            label={t("Not in a collection")}
            count={tally.unassigned}
            active={filter === "unassigned"}
            onClick={() => setFilter(cur => (cur === "unassigned" ? "all" : "unassigned"))}
          />
          <FilterChip
            label={t("Preparing")}
            count={tally.processing}
            active={filter === "processing"}
            onClick={() => setFilter(cur => (cur === "processing" ? "all" : "processing"))}
          />
          <FilterChip
            label={t("Failed")}
            count={tally.failed}
            active={filter === "failed"}
            onClick={() => setFilter(cur => (cur === "failed" ? "all" : "failed"))}
          />
          <FilterChip
            testId="material-filter-exam-set"
            label={t("examHeatmap.library.examSetFilterChip", {
              defaultValue: "Exam Sets",
            })}
            active={filter === "exam_set"}
            onClick={() => {
              setExamLoad("loading");
              setFilter(cur => (cur === "exam_set" ? "all" : "exam_set"));
            }}
          />
          <button
            type="button"
            data-testid="manage-exam-sets-btn"
            onClick={() => setExamSetsOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--primary)] transition hover:border-[var(--primary)] hover:bg-[var(--accent)]"
          >
            <FileStack size={12} aria-hidden="true" />
            <span>
              {t("examHeatmap.library.manageExamSetsBtn", {
                defaultValue: "Manage Exam Sets",
              })}
            </span>
          </button>
          </div>
        </details>
      </div>

      {category === "exam" && (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3.5 py-2.5 text-xs">
          <span className="text-[var(--muted-foreground)]">
            {t("examHeatmap.library.examSetFilterChip", { defaultValue: "Exam Papers" })}
          </span>
          <button
            type="button"
            onClick={() => setExamSetsOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs font-medium text-[var(--primary)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)]"
          >
            <FileStack size={12} aria-hidden="true" />
            <span>
              {t("examHeatmap.library.manageExamSetsBtn", { defaultValue: "Manage Exam Sets" })}
            </span>
          </button>
        </div>
      )}

      {category === "video" && (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3.5 py-2.5 text-xs">
          <span className="text-[var(--muted-foreground)]">
            {t("Video learning")}
          </span>
          <Link
            href={scopedUrl(`${READING_MATERIALS}?view=video`)}
            data-testid="material-open-video-hub-link"
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs font-medium text-[var(--primary)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)]"
          >
            <PlayCircle size={12} aria-hidden="true" />
            <span>{t("Video learning")}</span>
          </Link>
        </div>
      )}

      {examError && <LearningErrorState message={t("Could not load your library.")} onRetry={() => {
        setExamLoad("loading");
        setExamAttempt(n => n + 1);
      }} />}
      {error && (
        <LearningErrorState message={error} onRetry={() => void refresh(true)} />
      )}

      {!examError && !waitingForExam && (loading || visibleMaterials.length > 0) && (
        <div
          className={`${GRID} mt-3 border-b border-[var(--border)] pb-2 text-xs text-[var(--muted-foreground)]`}
        >
          <span />
          <span className="min-w-0">{t("reading.column.material")}</span>
          <span className="hidden min-w-0 lg:block">{t("Type")}</span>
          <span className="hidden min-w-0 sm:block">{t("In collections")}</span>
          <span className="text-right">{t("Added")}</span>
          <span />
          <span />
        </div>
      )}

      {examError ? null : loading || waitingForExam ? (
        <LearningSkeleton />
      ) : !visibleMaterials.length ? (
        // Same rule as the collections view: an error already said what
        // happened, and "nothing here" would contradict it.
        error ? null : (
          <div className="space-y-4">
            <LearningEmptyState
              title={
                search || category !== "all" || filter !== "all"
                  ? t("Nothing matches that.")
                  : t("Everything you upload shows up here.")
              }
              action={
                !search && category === "all" && filter === "all" ? (
                  <button
                    type="button"
                    data-testid="material-library-empty-upload-btn"
                    onClick={() => {
                      setMenuFor(null);
                      setUploadScope(activeWorkspaceId());
                      setShowUpload(true);
                    }}
                    className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 py-2 text-[12.5px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
                  >
                    <Upload size={14} aria-hidden="true" />
                    <span>{t("Upload material")}</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => {
                      setSearch("");
                      setCategory("all");
                      setFilter("all");
                    }}
                    className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3.5 py-2 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                  >
                    <span>{t("Clear filters", { defaultValue: "清除筛选" })}</span>
                  </button>
                )
              }
            />
            {!search && category === "all" && filter === "all" && (
              <LazyQuickstartSamplePackCard
                variant="cockpit"
                showPickerWhenEmpty
                onChanged={() => void refresh()}
              />
            )}
          </div>
        )
      ) : (
        <ul>
          {visibleMaterials.map(material => (
            <MaterialRow
              key={libraryItemKey(material, material.material_id)}
              material={material}
              locale={i18n.language}
              menuOpen={menuFor === libraryItemKey(material, material.material_id)}
              onToggleMenu={() =>
                setMenuFor(current =>
                  current === libraryItemKey(material, material.material_id) ? null : libraryItemKey(material, material.material_id)
                )
              }
              onAssign={() => {
                setMenuFor(null);
                setAssignFor(material);
              }}
              onOpen={(action) => {
                setMenuFor(null);
                void openMaterialDirect(material, action);
              }}
              opening={openingMaterialId === material.material_id}
              onDelete={() => {
                setMenuFor(null);
                setDeleteFor(material);
              }}
              isDefaultTextbook={defaultTextbook === `material:${material.material_id}`}
              defaultTextbookDisabled={defaultTextbook === null || savingDefault}
              onToggleDefaultTextbook={() => {
                setMenuFor(null);
                void toggleDefaultMaterial(material.material_id);
              }}
              onOpenVectorIndex={() => {
                setMenuFor(null);
                router.push(scopedUrl(`${READING_MATERIALS}?view=packs`, material.content_workspace_id ?? ""));
              }}
              onRetried={() => void refresh()}
            />
          ))}
        </ul>
      )}

      {showUpload && (
        <AddMaterialsDialog
          mode="upload"
          initialFiles={dropped}
          onChooseAudio={() => { finishUpload(); setAudio(true); }}
          onClose={finishUpload}
          onDone={({ material_id, title }) => {
            finishUpload();
            setRecent(material_id ? {
              material_id, title: title || t("Immersive Reading"), scope: uploadScope, requestId: randomUuid(),
            } : null);
            invalidateLearningLibraryCache();
            invalidateKnowledgeCaches();
            void refresh(true);
          }}
        />
      )}

      {assignFor && (
        <AssignDialog
          material={assignFor}
          collections={collections}
          onClose={() => setAssignFor(null)}
          onAssigned={async () => {
            setAssignFor(null);
            invalidateLearningLibraryCache();
            await refresh(true);
          }}
        />
      )}

      {deleteFor && (
        <DeleteMaterialDialog
          material={deleteFor}
          onClose={() => setDeleteFor(null)}
          onDeleted={async () => {
            setDeleteFor(null);
            invalidateLearningLibraryCache();
            invalidateKnowledgeCaches();
            await refresh(true);
          }}
        />
      )}

      {examSetsOpen && (
        <LazyExamSetManagerDrawer
          open={examSetsOpen}
          availableMaterials={materials}
          onClose={() => setExamSetsOpen(false)}
          onSetsChanged={(sets) => {
            const ids = new Set<string>();
            for (const s of sets) {
              for (const mid of s.member_material_ids ?? []) {
                ids.add(mid);
              }
            }
            setExamSetMaterialIds(ids);
          }}
        />
      )}
    </LibraryShell>
    </div>
  );
}

function FilterChip({
  label,
  count,
  active,
  onClick,
  testId,
}: {
  label: string;
  count?: number;
  active: boolean;
  onClick: () => void;
  testId?: string;
}) {
  return (
    <button
      type="button"
      data-testid={testId}
      onClick={onClick}
      className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition ${
        active
          ? "border-[var(--foreground)] bg-[var(--foreground)] text-[var(--background)]"
          : "border-[var(--border)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
      }`}
    >
      {label}
      {typeof count === "number" && count > 0 && (
        <span className="tabular-nums opacity-70">{count}</span>
      )}
    </button>
  );
}

function MaterialRow({
  material,
  locale,
  menuOpen,
  onToggleMenu,
  onOpen,
  opening,
  onAssign,
  onDelete,
  isDefaultTextbook,
  defaultTextbookDisabled,
  onToggleDefaultTextbook,
  onOpenVectorIndex,
  onRetried,
}: {
  material: ReadingLibraryMaterial;
  locale: string;
  menuOpen: boolean;
  onToggleMenu: () => void;
  onOpen: (action?: "breakdown") => void;
  opening?: boolean;
  onAssign: () => void;
  onDelete: () => void;
  isDefaultTextbook: boolean;
  defaultTextbookDisabled: boolean;
  onToggleDefaultTextbook: () => void;
  onOpenVectorIndex: () => void;
  onRetried: () => void;
}) {
  const { t } = useTranslation();
  const collections = material.collections ?? [];
  const rowCategory = classifyMaterialCategory(material);
  const categoryLabel =
    rowCategory === "video"
      ? t("materialCategory.video")
      : t("materialCategory.textbook");
  const categoryPillTone =
    rowCategory === "video"
      ? "border-primary/20 bg-accent text-accent-foreground"
      : "border-border bg-secondary text-[var(--foreground-secondary)]";
  const tag = formatTag(material);
  const duration = formatDuration(material.duration_seconds);
  const size = formatBytes(material.size_bytes);
  // Pages for a paginated document, sections for everything else: the word
  // has to match what the reader will actually scroll through.
  const display = readingMaterialDisplay(material);
  const extent = display.count
    ? t(display.pages ? "{{count}} pages" : "{{count}} sections", { count: display.count })
    : "";
  const preparing =
    !isArchivedVideo(material) && (material.status === "processing" || material.status === "queued");
  const failed = !isArchivedVideo(material) && material.status === "failed";

  // The file's own identity: what it is called on disk, or where it came from.
  const identity =
    material.source_kind === "web" ||
    material.source_kind === "youtube" ||
    material.source_kind === "bilibili"
      ? displayUrl(material.source_url)
      : material.filename;
  // What the file is called (or where it came from), plus its size. The type
  // facts follow only on narrow screens, where the type column is hidden.
  const readingState = material.status === "ready" && display.state && rowCategory === "textbook" ? t(display.state) : "";
  const secondary = [identity, size, extent, readingState].filter(Boolean).join(" · ");
  const typeTail = [tag, duration].filter(Boolean).join(" · ");
  const originWorkspaceId = material.content_workspace_id ?? "";
  const showOriginBadge = originWorkspaceId !== activeWorkspaceId();
  const originWorkspaceName =
    material.content_workspace_name || originWorkspaceId || t("Default workspace");

  const open = () => {
    onOpen();
  };

  return (
    <li className="group relative border-b border-[var(--border)]">
      <div className={`${GRID} py-2.5`}>
        <button
          type="button"
          onClick={open}
          disabled={opening}
          aria-label={display.title}
          className="flex size-8 items-center justify-center rounded-lg bg-[var(--muted)] text-[var(--muted-foreground)] disabled:opacity-60"
        >
          {preparing || opening ? (
            <Loader2 size={14} className="animate-spin" />
          ) : (
            <MaterialGlyph material={material} />
          )}
        </button>

        <button type="button" onClick={open} disabled={opening} className="min-w-0 text-left disabled:opacity-70">
          <span className="flex min-w-0 items-center gap-1.5">
            <span className="min-w-0 truncate text-[12.5px] font-medium">
              {display.title}
            </span>
            {showOriginBadge && (
              <span
                data-testid={`material-origin-badge-${material.material_id}`}
                className="inline-flex shrink-0 items-center rounded-md border border-[var(--border)] bg-[var(--secondary)] px-1.5 py-0.5 text-[12px] font-normal text-[var(--muted-foreground)]"
              >
                {t("materialsLibrary.workspaceOriginBadge", {
                  name: originWorkspaceName,
                })}
              </span>
            )}
            {preparing && (
              <span className="shrink-0 rounded px-1.5 py-px text-xs text-[var(--primary)]">
                {Number.isFinite(material.progress) ? `${material.progress}%` : t("library.preparing")}
              </span>
            )}
            {failed && (
              <span className="shrink-0 rounded px-1.5 py-px text-xs text-[var(--destructive)]">
                {t("Failed")}
              </span>
            )}
          </span>
          {/* Narrow screens lose the type and collection columns, so those
              facts lead the second line: they are short and certain, while the
              file name is the part that can afford to be cut. */}
          <span className="mt-0.5 flex min-w-0 items-center gap-1.5 text-xs text-[var(--muted-foreground)]">
            {!failed && (
              <span
                data-testid={`material-category-badge-mobile-${material.material_id}`}
                className={`inline-flex shrink-0 items-center rounded-md border px-1.5 py-px text-xs font-medium lg:hidden ${categoryPillTone}`}
              >
                {categoryLabel}
              </span>
            )}
            {!!typeTail && !failed && (
              <span className="shrink-0 tabular-nums lg:hidden">{typeTail} ·</span>
            )}
            {!failed && (
              <span className="hidden max-w-[45%] shrink-0 truncate sm:hidden min-[420px]:inline">
                {collections.length
                  ? collections.map(row => row.title).join("、")
                  : t("Not in a collection")}{" "}
                ·
              </span>
            )}
            <span className="min-w-0 truncate">
              {failed && readingFailureMessage(material, t)
                ? readingFailureMessage(material, t)
                : secondary}
            </span>
          </span>
        </button>

        <span className="hidden min-w-0 items-center gap-1.5 text-xs text-[var(--muted-foreground)] lg:flex">
          <span
            data-testid={`material-category-badge-${material.material_id}`}
            className={`inline-flex shrink-0 items-center rounded-md border px-1.5 py-0.5 text-xs font-medium ${categoryPillTone}`}
          >
            {categoryLabel}
          </span>
          <span className="min-w-0 truncate tabular-nums">
            {[tag || t(sourceKindKey[material.source_kind]), duration]
              .filter(Boolean)
              .join(" · ")}
          </span>
        </span>

        <span className="hidden min-w-0 items-center gap-1 sm:flex">
          {collections.length ? (
            <>
              {/* The first chip may shrink into the room the second one
                  leaves, so a long title truncates before the second is
                  pushed out — but it never grows past its own title. */}
              {collections.slice(0, 2).map((row, index) => (
                <Link
                  key={row.workspace_id}
                  href={readingFolderRoute(row.workspace_id, material.content_workspace_id ?? "")}
                  className={`min-w-0 truncate rounded-full border border-[var(--border)] px-2 py-0.5 text-xs hover:border-[var(--primary)] hover:text-[var(--primary)] ${
                    index === 0 ? "shrink" : "max-w-[96px] shrink-0"
                  }`}
                >
                  {row.title}
                </Link>
              ))}
              {collections.length > 2 && (
                <span className="shrink-0 text-xs text-[var(--muted-foreground)]">
                  +{collections.length - 2}
                </span>
              )}
            </>
          ) : (
            <button
              type="button"
              onClick={onAssign}
              className="flex items-center gap-1 rounded-full border border-dashed border-[var(--border)] px-2 py-0.5 text-xs text-[var(--muted-foreground)] hover:border-[var(--primary)] hover:text-[var(--primary)]"
            >
              <FolderPlus size={10} />
              {t("Add to a collection")}
            </button>
          )}
        </span>

        <span className="whitespace-nowrap text-right text-xs text-[var(--muted-foreground)]">
          {failed && material.source_kind !== "bilibili" ? (
            <button
              type="button"
              onClick={() => {
                void retryReadingMaterial(material.material_id, material.content_workspace_id ?? "")
                  .then(onRetried)
                  .catch(() => undefined);
              }}
              className="font-semibold text-[var(--primary)]"
            >
              {t("Retry")}
            </button>
          ) : (
            relativeDate(material.created_at, locale)
          )}
        </span>

        {rowCategory === "textbook" && !failed && !preparing ? (
          <button
            type="button"
            data-testid="material-breakdown"
            aria-label={t("problemBreakdown.for", { title: material.title || material.filename })}
            onClick={() => onOpen("breakdown")}
            disabled={opening}
            className="min-h-9 whitespace-nowrap rounded-md px-1.5 text-xs font-medium text-primary hover:bg-accent disabled:opacity-50"
          >
            {t("problemBreakdown.action")}
          </button>
        ) : <span />}
        <button
          type="button"
          data-material-row-menu="trigger"
          aria-haspopup="menu"
          aria-expanded={menuOpen}
          onClick={onToggleMenu}
          aria-label={t("Material menu")}
          className="flex size-7 items-center justify-center rounded-md text-[var(--muted-foreground)] opacity-100 transition hover:bg-[var(--muted)] sm:opacity-0 sm:group-hover:opacity-100 sm:focus:opacity-100"
        >
          <MoreHorizontal size={14} />
        </button>
      </div>

      {menuOpen && (
        <div
          role="menu"
          data-material-row-menu="panel"
          className="absolute right-1 top-[calc(100%-8px)] z-popover w-52 rounded-lg border border-[var(--border)] bg-[var(--popover)] p-1 text-xs shadow-md"
        >
          <button
            type="button"
            onClick={onAssign}
            className="flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-left hover:bg-[var(--muted)]"
          >
            <FolderPlus size={12} />
            {t("Add to a collection")}
          </button>
          {material.status === "ready" && (
            <>
              <button
                type="button"
                data-testid={`set-default-textbook-${material.material_id}`}
                disabled={defaultTextbookDisabled}
                onClick={onToggleDefaultTextbook}
                className="flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-left hover:bg-[var(--muted)] disabled:opacity-50"
              >
                <BookCheck size={12} className={isDefaultTextbook ? "text-[var(--primary)]" : ""} />
                {isDefaultTextbook
                  ? t("Clear default textbook")
                  : t("Set as default textbook")}
              </button>
              <button
                type="button"
                onClick={onOpenVectorIndex}
                className="flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-left hover:bg-[var(--muted)]"
              >
                <Database size={12} />
                {t("Search index")}
              </button>
            </>
          )}
          <button
            type="button"
            onClick={onDelete}
            className="flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-left text-[var(--destructive)] hover:bg-[var(--muted)]"
          >
            <Trash2 size={12} />
            {t("Delete material")}
          </button>
        </div>
      )}
    </li>
  );
}
