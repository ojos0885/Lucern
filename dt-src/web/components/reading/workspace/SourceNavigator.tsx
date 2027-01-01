"use client";

import { observeReadingSize } from "../observeReadingSize";
import {
  BookmarkCheck,
  Check,
  ChevronDown,
  ChevronRight,
  Highlighter,
  ListTree,
  Loader2,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import dynamic from "next/dynamic";
import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useReading } from "@/context/ReadingContext";
import {
  type AnnotationItem,
  type OutlineRow,
  type ReadingBookmark,
  type UnitReference,
} from "@/lib/reading-api";
import {
  type OutlineNode,
  type ReaderHeading,
  buildOutlineTree,
  filterOutlineNodes,
  filterReaderHeadings,
  sanitizeOutlineTitle,
} from "@/lib/reading-outline";
import {
  extractBookSmartToc,
  type ReadingLibraryMaterial,
  type ReadingWorkspaceTab,
} from "@/lib/reading-workspace-api";
import { notify } from "@/lib/notifications";
import { useChapterReadState } from "@/lib/chapter-read";
import { formatMediaTime, timeFromSourceHref } from "@/lib/reading-media-time";
import Tooltip from "@/shared/ui/Tooltip";
const AnnotationList = dynamic(
  () => import("../AnnotationList").then((mod) => mod.AnnotationList),
  { ssr: false },
);
import { iconForMaterial } from "./WorkspaceChrome";
import { type TranscriptRow } from "./types";
import { computeTranscriptWindow } from "@/lib/transcript-virtual";

export { WorkspaceOutlineBranch } from './WorkspaceOutlineBranch';
import { WorkspaceOutlineBranch } from './WorkspaceOutlineBranch';

export function SourceNavigator({
  material,
  materials,
  activeMaterialId,
  onSelectMaterial,
  onRemoveMaterial,
  outline,
  pageHeadings,
  activeHeadingId,
  onNavigateHeading: jumpToHeading,
  refs,
  transcript,
  transcriptUnavailable,
  chaptersOnly,
  search,
  onSearch,
  activeLocator,
  annotationCount,
  unitCount,
  open,
  overlay = false,
  onClose,
  onNavigate: jumpToPage,
  bookmarks,
  onRemoveBookmark,
  onOpenAnnotation,
  onRefreshOutline,
  uncalibratedTocCount = 0,
  canRefreshTextToc = false,
}: {
  material: ReadingLibraryMaterial | null;
  materials: ReadingWorkspaceTab[];
  activeMaterialId: string | null;
  onSelectMaterial: (material: ReadingLibraryMaterial) => void;
  onRemoveMaterial: (material: ReadingLibraryMaterial) => void;
  outline: OutlineRow[];
  pageHeadings: ReaderHeading[];
  activeHeadingId: string | null;
  onNavigateHeading: (heading: ReaderHeading) => void;
  refs: UnitReference[];
  transcript: TranscriptRow[];
  transcriptUnavailable: boolean;
  chaptersOnly: boolean;
  search: string;
  onSearch: (value: string) => void;
  activeLocator: number;
  annotationCount: number;
  unitCount: number;
  open: boolean;
  /** When true, float over the reader edge even on desktop so dual-pane companion stays open. */
  overlay?: boolean;
  onClose: () => void;
  onNavigate: (locator: number, quote?: string) => void;
  /** Places the reader kept, listed above the outline. */
  bookmarks: ReadingBookmark[];
  onRemoveBookmark: (bookmarkId: string) => void;
  /**
   * Scroll the document to a mark. Separate from `onNavigate` because a
   * transcript row's quote becomes the companion's quoted context, and
   * opening a highlight should not quietly change what the next question is
   * about.
   */
  onOpenAnnotation?: (locator: number, quote?: string) => void;
  onRefreshOutline?: () => Promise<void> | void;
  uncalibratedTocCount?: number;
  canRefreshTextToc?: boolean;
}) {
  const { t } = useTranslation();
  // A docked outline stays available for browsing. A sheet must uncover
  // the page after the reader activates a destination.
  const onNavigate = (...args: Parameters<typeof jumpToPage>) => {
    jumpToPage(...args);
    if (overlay) onClose();
  };
  const onNavigateHeading = (heading: ReaderHeading) => {
    jumpToHeading(heading);
    if (overlay) onClose();
  };
  const chapterRead = useChapterReadState(material?.material_id ?? "unscoped");
  // The document's marks, listed here rather than in a column of the reader:
  // beside the navigator and the companion, a fourth column left the page
  // itself the narrowest thing on screen.
  const reading = useReading();
  const [view, setView] = useState<"contents" | "notes">("contents");
  const [extractingSmartToc, setExtractingSmartToc] = useState(false);
  const [uncalibratedState, setUncalibratedState] = useState<{
    materialId: string;
    count: number;
    errorReason: string | null;
  } | null>(null);
  const [showManualOffset, setShowManualOffset] = useState(false);
  const [manualPageInput, setManualPageInput] = useState("");
  const [activeAnnotationId, setActiveAnnotationId] = useState<string | null>(
    null,
  );
  useEffect(() => {
    setShowManualOffset(false);
    setManualPageInput("");
  }, [material?.material_id]);

  const localUncalibrated =
    uncalibratedState && uncalibratedState.materialId === material?.material_id
      ? uncalibratedState
      : null;
  const effectiveUncalibratedCount =
    localUncalibrated !== null ? localUncalibrated.count : uncalibratedTocCount;
  const effectiveCalibrationError = localUncalibrated?.errorReason ?? null;

  const handleExtractSmartToc = async (options?: {
    bodyPageOnePhysicalPage?: number;
    refreshTextToc?: boolean;
  }) => {
    const targetId = material?.material_id;
    if (!targetId || extractingSmartToc) return;
    setExtractingSmartToc(true);
    try {
      const res = await extractBookSmartToc({
        material_id: targetId,
        force: true,
        ...(options?.bodyPageOnePhysicalPage !== undefined
          ? { body_page_one_physical_page: options.bodyPageOnePhysicalPage }
          : {}),
        ...(options?.refreshTextToc ? { refresh_text_toc: true } : {}),
      });
      if (res.ok && res.outline_count > 0) {
        setUncalibratedState(null);
        setShowManualOffset(false);
        setManualPageInput("");
        if (onRefreshOutline) {
          await onRefreshOutline();
        } else {
          await reading.refreshMaterial?.(targetId);
        }
        notify(
          t("materialsLibrary.smartTocSuccess", {
            count: res.outline_count,
            defaultValue: "Extracted {{count}} chapter entries.",
          }),
          { tone: "success" },
        );
      } else if (res.calibration_required && (res.uncalibrated_count ?? 0) > 0) {
        setUncalibratedState({
          materialId: targetId,
          count: res.uncalibrated_count ?? 0,
          errorReason: res.error_reason ?? null,
        });
        notify(
          res.message ||
            t("reader.smartTocCalibrationBanner", {
              count: res.uncalibrated_count ?? 0,
              defaultValue:
                "Found {{count}} TOC entries; waiting for body page offset calibration.",
            }),
          { tone: "info" },
        );
      } else if (options?.refreshTextToc) {
        notify(t("reader.smartTocTextUnchanged"), { tone: "info" });
      } else if (res.vision_required) {
        notify(
          t("materialsLibrary.smartTocVisionRequired", {
            defaultValue:
              "Configure a vision-capable model in Settings to extract a scanned PDF table of contents.",
          }),
          { tone: "info" },
        );
      } else {
        notify(
          res.message ||
            t("materialsLibrary.smartTocEmpty", {
              defaultValue:
                "Could not detect a printed table of contents in the opening pages.",
            }),
          { tone: "info" },
        );
      }
    } catch (err) {
      notify(
        err instanceof Error
          ? err.message
          : t("materialsLibrary.smartTocFailed", {
              defaultValue: "Smart TOC extraction failed. Please try again.",
            }),
        { tone: "error" },
      );
    } finally {
      setExtractingSmartToc(false);
    }
  };

  const handleApplyManualOffset = () => {
    const maxPage = Math.max(1, unitCount);
    const parsed = Number.parseInt(manualPageInput.trim(), 10);
    if (!Number.isInteger(parsed) || parsed < 1 || parsed > maxPage) {
      notify(
        t("reader.smartTocCalibrationInvalidPage", {
          max: maxPage,
          defaultValue: "Enter a PDF page number between 1 and {{max}}.",
        }),
        { tone: "error" },
      );
      return;
    }
    void handleExtractSmartToc({ bodyPageOnePhysicalPage: parsed });
  };
  const notesAvailable = Boolean(onOpenAnnotation);
  const showNotes = notesAvailable && view === "notes";
  const openAnnotation = (annotation: AnnotationItem) => {
    setActiveAnnotationId(annotation.annotation_id);
    if (mediaSourceOf(material) && material) {
      window.dispatchEvent(new CustomEvent("reading:review-note", { detail: { materialId: material.material_id, annotation } }));
      onClose();
    } else if (onOpenAnnotation) {
      onOpenAnnotation(annotation.locator, annotation.quote || undefined);
      if (overlay) onClose();
    }
  };
  const [collapsedNodes, setCollapsedNodes] = useState<Set<string>>(new Set());
  const [collapsedMaterials, setCollapsedMaterials] = useState<Set<string>>(
    new Set(),
  );
  const mediaSource = mediaSourceOf(material);
  const isPdf = material?.render_mode === "pdf";
  const reliableOutline = isPdf
    ? outline.filter((row) => !row.synthesised)
    : outline;
  const pageFallback = isPdf && reliableOutline.length === 0 && unitCount > 0;
  const showTextRefresh = isPdf && canRefreshTextToc && reliableOutline.length > 0;
  const documentOutline: OutlineRow[] = pageFallback
    ? Array.from({ length: unitCount }, (_, index) => ({
        locator: index + 1,
        title: t("Page {{page}}", { page: index + 1 }),
        level: 1,
        synthesised: false,
      }))
    : reliableOutline;
  const documentTree = useMemo(
    () => filterOutlineNodes(buildOutlineTree(documentOutline), search),
    [documentOutline, search],
  );
  const activeDocumentRow = documentOutline.reduce<OutlineRow | null>(
    (active, row) => (row.locator <= activeLocator ? row : active),
    null,
  );
  const refsByLocator = useMemo(() => {
    const map = new Map<number, UnitReference>();
    for (const ref of refs) map.set(ref.locator, ref);
    return map;
  }, [refs]);
  const outlineRows = useMemo(
    () =>
      outline.length
        ? outline.map((row) => {
            const ref = refsByLocator.get(row.locator);
            return {
              locator: row.locator,
              title: chaptersOnly
                ? formatMediaTime(timeFromSourceHref(ref?.source_href || "") || 0)
                : ref?.title || String(row.locator).padStart(2, "0"),
              text: row.title,
              sourceHref: ref?.source_href || "",
            };
          })
        : refs.map((row) => ({
            locator: row.locator,
            title: String(row.locator).padStart(2, "0"),
            text: row.title || "",
            sourceHref: row.source_href,
          })),
    [chaptersOnly, outline, refs, refsByLocator],
  );
  const needle = search.toLowerCase();
  const rows = useMemo(() => {
    if (transcriptUnavailable) {
      if (!chaptersOnly) return [];
      return needle
        ? outlineRows.filter((row) =>
            `${row.title} ${row.text}`.toLowerCase().includes(needle),
          )
        : outlineRows;
    }
    if (transcript.length) {
      if (!needle) return transcript;
      return transcript.filter((row) =>
        `${row.title} ${row.text}`.toLowerCase().includes(needle),
      );
    }
    return outlineRows;
  }, [chaptersOnly, needle, outlineRows, transcript, transcriptUnavailable]);
  const navScrollRef = useRef<HTMLDivElement | null>(null);
  const [navScrollTop, setNavScrollTop] = useState(0);
  const [navViewportHeight, setNavViewportHeight] = useState(520);
  const navScrollFrame = useRef<number | null>(null);
  useEffect(() => {
    const node = navScrollRef.current;
    if (!node) return;
    let height = 0;
    const syncHeight = () => {
      const next = node.clientHeight;
      if (next <= 0 || next === height) return;
      height = next;
      setNavViewportHeight(next);
    };
    syncHeight();
    return observeReadingSize([node], syncHeight);
  }, [open, showNotes]);
  useEffect(
    () => () => {
      if (navScrollFrame.current !== null) {
        window.cancelAnimationFrame(navScrollFrame.current);
      }
    },
    [],
  );
  const mediaWindow = useMemo(
    () =>
      computeTranscriptWindow({
        total: rows.length,
        scrollTop: navScrollTop,
        viewportHeight: navViewportHeight,
        rowHeight: 44,
        overscan: 14,
      }),
    [navScrollTop, navViewportHeight, rows.length],
  );
  const visibleMediaRows = useMemo(
    () =>
      mediaWindow.virtualized
        ? rows.slice(mediaWindow.start, mediaWindow.end)
        : rows,
    [mediaWindow.end, mediaWindow.start, mediaWindow.virtualized, rows],
  );

  // A server document outline owns the tree. Local page headings are only a
  // fallback for sources that cannot provide one, so Markdown sources do not
  // show the same structure twice.
  const allHeadings = useMemo(
    () =>
      mediaSource || documentOutline.length > 0 ? [] : pageHeadings,
    [documentOutline.length, mediaSource, pageHeadings],
  );
  const visibleHeadings = useMemo(
    () => filterReaderHeadings(allHeadings, search),
    [allHeadings, search],
  );
  const readHeadingCount = useMemo(
    () =>
      allHeadings.reduce(
        (total, heading) => total + (chapterRead.isRead(heading.id) ? 1 : 0),
        0,
      ),
    [allHeadings, chapterRead],
  );
  const query = search.trim().toLowerCase();
  const activeContentMatches = mediaSource
    ? rows.length > 0
    : documentTree.length > 0 || visibleHeadings.length > 0;
  const visibleMaterials = query
    ? materials.filter(
        ({ material: candidate }) =>
          candidate.title.toLowerCase().includes(query) ||
          candidate.filename.toLowerCase().includes(query) ||
          (candidate.material_id === activeMaterialId && activeContentMatches),
      )
    : materials;

  const selectMaterial = (candidate: ReadingLibraryMaterial) => {
    onSelectMaterial(candidate);
    setCollapsedMaterials((current) => {
      if (!current.has(candidate.material_id)) return current;
      const next = new Set(current);
      next.delete(candidate.material_id);
      return next;
    });
  };

  return (
    <aside
      data-reading-navigator
      role="region"
      aria-label={showNotes ? t("Annotations") : t("Contents")}
      className={`min-h-0 min-w-0 flex-col border-r border-[var(--border)] bg-[var(--card)] dark:border-[var(--border)] dark:bg-[var(--card)] ${
        open
          ? `absolute inset-y-0 left-0 z-30 flex w-[min(300px,88vw)] shadow-[18px_0_42px_rgba(0,0,0,.12)] ${overlay ? "" : "lg:static lg:w-auto lg:shadow-none"}`
          : "hidden"
      }`}
    >
      <div className="flex h-11 shrink-0 items-center gap-1 px-2">
        {notesAvailable ? (
          <div role="tablist" className="flex min-w-0 flex-1 items-center gap-0.5">
            <NavigatorTab
              active={!showNotes}
              icon={ListTree}
              label={t("Contents")}
              onClick={() => setView("contents")}
            />
            <NavigatorTab
              active={showNotes}
              icon={Highlighter}
              label={t("Annotations")}
              count={annotationCount}
              onClick={() => setView("notes")}
            />
          </div>
        ) : (
          <p className="flex min-w-0 flex-1 items-center gap-2 truncate px-1 text-[12px] font-semibold">
            <ListTree size={13} className="shrink-0 text-[var(--primary)]" />
            {t("Contents")}
          </p>
        )}
        <button
          type="button"
          onClick={onClose}
          className="flex size-7 shrink-0 items-center justify-center rounded-md text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
          aria-label={t("Close contents")}
          data-liquid-control="icon"
        >
          <X size={13} />
        </button>
      </div>

      {showNotes && material ? (
        <div className="min-h-0 flex-1">
          <AnnotationList
            annotations={reading.annotations}
            unit={reading.material?.unit ?? "page"}
            materialId={material.material_id}
            materialTitle={material.title}
            activeId={activeAnnotationId}
            onSelect={openAnnotation}
            onDelete={(annotation) => void reading.removeMark(annotation)}
          />
        </div>
      ) : (
        <>
          <label data-liquid-control="field" className="mx-2 mt-2 flex h-8 shrink-0 items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 focus-within:border-[color-mix(in_srgb,var(--foreground)_22%,var(--border))] dark:border-[var(--border)] dark:bg-[var(--card)]">
            <Search size={12} className="text-[var(--muted-foreground)]" />
            <input
              value={search}
              onChange={(event) => onSearch(event.target.value)}
              placeholder={t("Search materials and contents")}
              className="min-w-0 flex-1 rounded-sm bg-transparent text-[12px] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--ring)]"
            />
          </label>

          <div
            ref={navScrollRef}
            onScroll={(event) => {
              const node = event.currentTarget;
              if (navScrollFrame.current !== null) return;
              navScrollFrame.current = window.requestAnimationFrame(() => {
                navScrollFrame.current = null;
                setNavScrollTop(node.scrollTop);
                if (node.clientHeight > 0) setNavViewportHeight(node.clientHeight);
              });
            }}
            className="mt-2 min-h-0 flex-1 overflow-y-auto px-2 pb-3"
          >
            {bookmarks.length > 0 && (
              /* The reader's own short index, in front of the document's long
                 one. Above rather than below because it is the shorter list and
                 the one they came here for — scrolling past 74 outline rows to
                 reach three saved places would defeat the point. */
              <div className="mb-2 pb-1">
                <p className="flex items-center gap-1.5 px-2 py-1 text-xs font-semibold text-[var(--muted-foreground)]">
                  <BookmarkCheck size={11} className="text-[var(--primary)]" />
                  {t("Bookmarks")}
                  <span className="tabular-nums opacity-70">
                    {bookmarks.length}
                  </span>
                </p>
                {bookmarks.map((row) => (
                  <div
                    key={row.bookmark_id}
                    className={`group flex items-center gap-1 rounded-lg transition ${
                      activeLocator === row.locator
                        ? "bg-[color-mix(in_srgb,var(--primary)_10%,transparent)] text-[var(--primary)]"
                        : "text-[var(--foreground)] hover:bg-[var(--muted)]"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => onNavigate(row.locator)}
                      data-liquid-control="nav"
                      aria-current={activeLocator === row.locator ? "location" : undefined}
                      className="flex min-w-0 flex-1 items-baseline gap-2 px-2 py-1.5 text-left"
                    >
                      <span className="w-7 shrink-0 text-right text-[11px] tabular-nums text-[var(--muted-foreground)]">
                        {row.locator}
                      </span>
                      {/* A bookmark saved without a label is "this page", so it
                          borrows the outline's own heading for that locator
                          rather than making the reader name a place before they
                          are allowed to keep it. */}
                      <span className="line-clamp-2 min-w-0 text-[12px] leading-[1.5]">
                        {sanitizeOutlineTitle(
                          row.label ||
                            outline.find((entry) => entry.locator === row.locator)
                              ?.title ||
                            "",
                        ) || t("p. {{page}}", { page: row.locator })}
                      </span>
                    </button>
                    <button
                      type="button"
                      onClick={() => onRemoveBookmark(row.bookmark_id)}
                      aria-label={t("Remove this bookmark")}
                      data-liquid-control="icon"
                      className="mr-1 shrink-0 rounded-md p-1 text-[var(--muted-foreground)] opacity-0 transition hover:bg-[var(--accent)] hover:text-[var(--foreground)] focus-visible:opacity-100 group-hover:opacity-100"
                    >
                      <Trash2 size={11} />
                    </button>
                  </div>
                ))}
              </div>
            )}
            {visibleMaterials.length === 0 ? (
              <div className="px-2 py-4 text-[11.5px] leading-relaxed text-[var(--muted-foreground)]">
                {query ? (
                  <p>{t("No matching materials or contents.")}</p>
                ) : mediaSource && transcriptUnavailable ? (
                  <>
                    <p className="font-medium text-[var(--muted-foreground)]">
                      {t("No transcript available")}
                    </p>
                    <p className="mt-1">
                      {t(
                        "Playback still works. Transcript-grounded explanation and timestamp search are unavailable for this video.",
                      )}
                    </p>
                  </>
                ) : (
                  <p>
                    {material?.status === "ready"
                      ? t("This material has no outline to navigate yet.")
                      : t("The outline appears once processing finishes.")}
                  </p>
                )}
              </div>
            ) : (
              <ul>
                {visibleMaterials.map(({ material: candidate }) => {
                  const active = candidate.material_id === activeMaterialId;
                  const MaterialIcon = iconForMaterial(candidate);
                  const busy =
                    candidate.status === "processing" ||
                    candidate.status === "queued";
                  const expanded =
                    active && !collapsedMaterials.has(candidate.material_id);

                  return (
                    <li key={candidate.material_id} className="mb-1">
                      <div
                        className={`flex items-center gap-1 rounded-lg transition ${
                          active
                            ? "bg-[color-mix(in_srgb,var(--primary)_10%,transparent)] text-[var(--primary)]"
                            : "text-[var(--foreground)] hover:bg-[var(--muted)]"
                        }`}
                      >
                        <button
                          type="button"
                          onClick={() => selectMaterial(candidate)}
                          data-liquid-control="nav"
                          aria-current={active ? "true" : undefined}
                          className="flex min-w-0 flex-1 items-center gap-2 px-2 py-2 text-left"
                        >
                          {busy ? (
                            <Loader2 size={12} className="shrink-0 animate-spin" />
                          ) : (
                            <MaterialIcon size={12} className="shrink-0" />
                          )}
                          <span className="line-clamp-2 min-w-0 text-[12.5px] font-medium leading-[1.35]">
                            {candidate.title || candidate.filename}
                          </span>
                        </button>
                        {active && (
                          <button
                            type="button"
                            data-liquid-control="icon"
                            onClick={() =>
                              setCollapsedMaterials((current) => {
                                const next = new Set(current);
                                if (next.has(candidate.material_id))
                                  next.delete(candidate.material_id);
                                else next.add(candidate.material_id);
                                return next;
                              })
                            }
                            className="mr-1 shrink-0 rounded-md p-1 text-[var(--muted-foreground)] hover:bg-[var(--accent)] hover:text-[var(--foreground)]"
                            aria-expanded={expanded}
                            aria-label={
                              expanded
                                ? t("Collapse section")
                                : t("Expand section")
                            }
                          >
                            {expanded ? (
                              <ChevronDown size={11} />
                            ) : (
                              <ChevronRight size={11} />
                            )}
                          </button>
                        )}
                        <Tooltip label={t("Remove from collection")}>
                          <button
                            type="button"
                            onClick={() => onRemoveMaterial(candidate)}
                            className="mr-1 shrink-0 rounded-md p-1 text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--destructive)]"
                            aria-label={t("Remove from collection")}
                            data-liquid-control="icon"
                          >
                            <X size={10} />
                          </button>
                        </Tooltip>
                      </div>

                      {expanded && (
                        <div className="ml-2 mt-0.5 border-l border-[rgb(var(--dt-ink,55_53_47)/0.08)] pl-1">
                          {mediaSource ? (
                            <div
                              style={
                                mediaWindow.virtualized
                                  ? {
                                      paddingTop: mediaWindow.topPadding,
                                      paddingBottom: mediaWindow.bottomPadding,
                                    }
                                  : undefined
                              }
                            >
                              {visibleMediaRows.map((row) => (
                                <button
                                  key={row.locator}
                                  data-liquid-control="nav"
                                  aria-current={activeLocator === row.locator ? "location" : undefined}
                                  type="button"
                                  onClick={() =>
                                    onNavigate(
                                      row.locator,
                                      !chaptersOnly && transcript.length
                                        ? row.text
                                        : undefined,
                                    )
                                  }
                                  className={`mb-0.5 flex w-full gap-2 rounded-lg px-2 py-2 text-left transition ${
                                    activeLocator === row.locator
                                      ? "bg-[var(--muted)] text-[var(--primary)]"
                                      : "text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
                                  }`}
                                >
                                  <span className="mt-0.5 w-10 shrink-0 text-[11px] font-medium tabular-nums text-[var(--primary)]">
                                    {row.title || row.locator}
                                  </span>
                                  <span className="line-clamp-3 text-[12px] leading-[1.45]">
                                    {row.text}
                                  </span>
                                </button>
                              ))}
                            </div>
                          ) : documentOutline.length > 0 ? (
                            <>
                              {showTextRefresh && onRefreshOutline ? (
                                <button
                                  type="button"
                                  data-testid="reader-refresh-text-toc-btn"
                                  disabled={extractingSmartToc}
                                  onClick={() => void handleExtractSmartToc({ refreshTextToc: true })}
                                  className="mb-1 inline-flex items-center gap-1.5 rounded-md px-2 py-1.5 text-xs font-medium text-[var(--muted-foreground)] hover:bg-[var(--accent)] hover:text-[var(--foreground)] disabled:cursor-wait disabled:opacity-65"
                                >
                                  <RefreshCw
                                    size={12}
                                    aria-hidden="true"
                                    className={extractingSmartToc ? "animate-spin motion-reduce:animate-none" : ""}
                                  />
                                  {t("reader.smartTocRefreshText")}
                                </button>
                              ) : pageFallback && onRefreshOutline ? (
                                <div className="mb-2 px-1 pt-0.5">
                                  {effectiveUncalibratedCount > 0 ? (
                                    <div
                                      data-testid="reader-smart-toc-calibration-banner"
                                      className="space-y-2 rounded-lg border border-warning/35 bg-[var(--warning-surface,var(--accent))] p-2.5 text-[11.5px] leading-[1.45]"
                                    >
                                      <p className="font-medium text-[var(--foreground)]">
                                        {effectiveCalibrationError === "offset_calibration_timeout"
                                          ? t("reader.smartTocCalibrationTimeoutBanner", {
                                              count: effectiveUncalibratedCount,
                                              defaultValue:
                                                "Found {{count}} TOC entries, but page offset calibration timed out.",
                                            })
                                          : t("reader.smartTocCalibrationBanner", {
                                              count: effectiveUncalibratedCount,
                                              defaultValue:
                                                "Found {{count}} TOC entries; waiting for body page offset calibration.",
                                            })}
                                      </p>
                                      <div className="flex flex-wrap items-center gap-1.5">
                                        <button
                                          type="button"
                                          data-testid="reader-smart-toc-recalibrate-btn"
                                          disabled={extractingSmartToc}
                                          onClick={() => void handleExtractSmartToc()}
                                          className="inline-flex items-center gap-1 rounded-md border border-primary/30 bg-[var(--card)] px-2 py-1 text-[11px] font-medium text-[var(--foreground)] transition-opacity hover:opacity-90 disabled:cursor-wait disabled:opacity-65"
                                        >
                                          {extractingSmartToc ? (
                                            <Loader2 size={11} className="shrink-0 animate-spin motion-reduce:animate-none" aria-hidden="true" />
                                          ) : (
                                            <Sparkles size={11} className="shrink-0" aria-hidden="true" />
                                          )}
                                          <span>
                                            {extractingSmartToc
                                              ? t("reader.smartTocCalibrationRecalibrating", {
                                                  defaultValue: "Calibrating…",
                                                })
                                              : t("reader.smartTocCalibrationRecalibrate", {
                                                  defaultValue: "Recalibrate",
                                                })}
                                          </span>
                                        </button>
                                        <button
                                          type="button"
                                          data-testid="reader-smart-toc-manual-toggle-btn"
                                          aria-expanded={showManualOffset}
                                          disabled={extractingSmartToc}
                                          onClick={() => setShowManualOffset((prev) => !prev)}
                                          className="inline-flex items-center rounded-md border border-[var(--border)] bg-transparent px-2 py-1 text-[11px] font-medium text-[var(--muted-foreground)] transition-colors hover:bg-[var(--card)] hover:text-[var(--foreground)] disabled:opacity-65"
                                        >
                                          {t("reader.smartTocCalibrationManualBtn", {
                                            defaultValue: "Set body page 1",
                                          })}
                                        </button>
                                      </div>
                                      {showManualOffset ? (
                                        <form
                                          className="flex items-center gap-1.5 pt-0.5"
                                          onSubmit={(event) => {
                                            event.preventDefault();
                                            handleApplyManualOffset();
                                          }}
                                        >
                                          <label
                                            htmlFor="reader-smart-toc-manual-page"
                                            className="shrink-0 text-[11px] text-[var(--muted-foreground)]"
                                          >
                                            {t("reader.smartTocCalibrationManualLabel", {
                                              defaultValue: "Body page 1 = PDF page",
                                            })}
                                          </label>
                                          <input
                                            id="reader-smart-toc-manual-page"
                                            type="number"
                                            min={1}
                                            max={Math.max(1, unitCount)}
                                            inputMode="numeric"
                                            value={manualPageInput}
                                            onChange={(event) => setManualPageInput(event.target.value)}
                                            placeholder="11"
                                            data-testid="reader-smart-toc-manual-page-input"
                                            className="w-14 rounded-md border border-[var(--border)] bg-[var(--card)] px-1.5 py-0.5 text-[11.5px] tabular-nums text-[var(--foreground)] focus:outline-none focus:ring-1 focus:ring-[var(--ring)]"
                                          />
                                          <button
                                            type="submit"
                                            disabled={extractingSmartToc}
                                            data-testid="reader-smart-toc-manual-apply-btn"
                                            className="shrink-0 rounded-md bg-[var(--primary)] px-2 py-0.5 text-[11px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-60"
                                          >
                                            {t("reader.smartTocCalibrationApply", {
                                              defaultValue: "Apply",
                                            })}
                                          </button>
                                        </form>
                                      ) : null}
                                    </div>
                                  ) : (
                                    <button
                                      type="button"
                                      data-testid="reader-extract-smart-toc-btn"
                                      disabled={extractingSmartToc}
                                      onClick={() => void handleExtractSmartToc()}
                                      className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg border border-primary/30 bg-[var(--accent)] px-2.5 py-1.5 text-[12px] font-medium text-[var(--accent-foreground)] transition-opacity hover:opacity-90 disabled:cursor-wait disabled:opacity-65"
                                    >
                                      {extractingSmartToc ? (
                                        <Loader2 size={12} className="shrink-0 animate-spin motion-reduce:animate-none" aria-hidden="true" />
                                      ) : (
                                        <Sparkles size={12} className="shrink-0" aria-hidden="true" />
                                      )}
                                      <span className="truncate">
                                        {extractingSmartToc
                                          ? t("materialsLibrary.statusSmartTocExtracting", {
                                              defaultValue: "Extracting TOC…",
                                            })
                                          : t("reader.smartTocExtractBtn", {
                                              defaultValue: "Extract Smart TOC",
                                            })}
                                      </span>
                                    </button>
                                  )}
                                </div>
                              ) : null}
                              <WorkspaceOutlineBranch
                                nodes={documentTree}
                                scrollRoot={navScrollRef}
                                scrollTop={navScrollTop}
                                viewportHeight={navViewportHeight}
                                activeRow={activeDocumentRow}
                                pageFallback={pageFallback}
                                collapsedNodes={search ? new Set() : collapsedNodes}
                                onNavigateHeading={onNavigateHeading}
                                showLocator={isPdf}
                                onToggle={(key) =>
                                  setCollapsedNodes((current) => {
                                    const next = new Set(current);
                                    if (next.has(key)) next.delete(key);
                                    else next.add(key);
                                    return next;
                                  })
                                }
                                onNavigate={onNavigate}
                              />
                            </>
                          ) : (
                            <>
                              {allHeadings.length > 0 && (
                                <p className="mb-1 px-2 text-[11px] tabular-nums text-[var(--muted-foreground)]">
                                  {t("{{read}} / {{total}} sections read", {
                                    read: readHeadingCount,
                                    total: allHeadings.length,
                                  })}
                                </p>
                              )}
                              {visibleHeadings.map((heading) => {
                              const read = chapterRead.isRead(heading.id);
                              return (
                              <span
                                key={heading.id}
                                className="flex w-full items-center gap-1 [&>span]:min-w-0 [&>span]:flex-1 [&>span>button]:w-full"
                              >
                                <Tooltip label={heading.title}>
                                  <button
                                    type="button"
                                    onClick={() => onNavigateHeading(heading)}
                                    data-liquid-control="nav"
                                    aria-current={activeHeadingId === heading.id ? "location" : undefined}
                                    style={{
                                      paddingLeft: `${
                                        10 + (Math.min(heading.level, 4) - 1) * 10
                                      }px`,
                                    }}
                                    className={`mb-0.5 block w-full truncate rounded-lg py-1.5 pr-2 text-left text-[12px] leading-[1.4] transition ${
                                      activeHeadingId === heading.id
                                        ? "bg-[var(--muted)] font-medium text-[var(--primary)]"
                                        : "text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                                    }`}
                                  >
                                    {heading.title}
                                  </button>
                                </Tooltip>
                                <button
                                  type="button"
                                  onClick={() => chapterRead.toggle(heading.id)}
                                  aria-pressed={read}
                                  aria-label={read ? t("Mark as unread") : t("Mark as read")}
                                  className={`grid h-5 w-5 flex-none place-items-center rounded-full border transition ${
                                    read
                                      ? "border-transparent bg-[var(--primary)] text-[var(--primary-foreground)]"
                                      : "border-[var(--border)] text-transparent hover:border-[var(--muted-foreground)]"
                                  }`}
                                >
                                  <Check size={11} strokeWidth={3} aria-hidden="true" />
                                </button>
                              </span>
                              );
                            })}
                            </>
                          )}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          <div className="shrink-0 px-3 py-2 text-[11px] text-[var(--muted-foreground)]">
            {material && material.status === "ready"
              ? mediaSource
                ? t("{{count}} passages available to the companion", {
                    count: rows.length,
                  })
                : pageFallback
                  ? t("{{count}} pages", { count: documentOutline.length })
                  : t("{{count}} outline entries", {
                      count: documentOutline.length,
                    })
              : t(material?.status || "queued")}
          </div>
        </>
      )}
    </aside>
  );
}

function mediaSourceOf(material: ReadingLibraryMaterial | null) {
  return (
    material?.render_mode === "video" ||
    material?.render_mode === "audio" ||
    material?.source_kind === "youtube" ||
    material?.source_kind === "bilibili"
  );
}

function NavigatorTab({
  active,
  icon: Icon,
  label,
  count,
  onClick,
}: {
  active: boolean;
  icon: typeof ListTree;
  label: string;
  count?: number;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      role="tab"
      data-liquid-control="tab"
      aria-selected={active}
      onClick={onClick}
      className={`inline-flex h-7 min-w-0 items-center gap-1.5 rounded-md px-2 text-[12px] font-medium transition ${
        active
          ? "bg-[var(--muted)] text-[var(--foreground)]"
          : "text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
      }`}
    >
      <Icon
        size={12}
        className={active ? "shrink-0 text-[var(--primary)]" : "shrink-0"}
      />
      <span className="truncate">{label}</span>
      {count ? (
        <span className="rounded-full bg-[var(--background)] px-1.5 text-[10.5px] tabular-nums text-[var(--muted-foreground)]">
          {count}
        </span>
      ) : null}
    </button>
  );
}
