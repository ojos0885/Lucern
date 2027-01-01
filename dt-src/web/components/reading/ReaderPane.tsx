"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { recordBetaEvent } from "@/lib/beta-telemetry";
import { Button } from "@/shared/ui/Button";
import { QuickPdfDropEntry } from "@/components/chat/home/onboarding/QuickPdfDropEntry";
const InlineModelConnectModal = dynamic(
  () => import("./workspace/InlineModelConnectModal").then((module) => module.InlineModelConnectModal),
  { ssr: false },
);
import { useHasConfiguredModel } from "./workspace/sample-demo-events";
import { detectSampleMaterialKind } from "./workspace/sample-material-helpers";
import { browserStorage } from "@/shared/storage";
import Tooltip from "@/shared/ui/Tooltip";
import { DeferredInlineMathText } from "@/shared/ui/DeferredInlineMathText";
import { SkeletonBlock } from "@/components/common/SkeletonBlock";
import {
  buildMathPayloadFromFormula,
  looksLikeMathFormula,
  openLabIntent,
} from "@/features/lab/model/lab-intent-bridge";
import { dispatchOpenCustomLecture } from "@/features/whiteboard/model/custom-lecture-events";
import { isSurfaceVisible } from "@/features/pedagogy/model/surface-visibility";
import { useCognitiveProfile } from "@/features/pedagogy/store/cognitive-profile-store";
import { COGNITIVE_LENS_DESCRIPTORS } from "@/features/pedagogy/model/lenses";
import type { CognitiveLensId } from "@/features/pedagogy/model/types";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  HeaderButton,
  MenuToolButton,
  ReaderDisplayPopover,
  ReaderHead,
  type PdfSplitMode,
} from "./ReaderPaneChrome";
import {
  formatLogicalPageDisplay,
  resolvePageJumpInput,
} from "@/lib/pdf-page-labels";
import {
  READING_SEMANTIC_JUMP_EVENT,
  type ReadingSemanticJumpDetail,
} from "@/lib/reading-semantic-colors";
import {
  ArrowLeft,
  ArrowRight,
  Bookmark,
  BookmarkCheck,
  Check,
  Columns2,
  Crosshair,
  Download,
  Eye,
  EyeOff,
  FileText,
  Highlighter,
  MoreHorizontal,
  Loader2,
  History,
  Maximize2,
  Minimize2,
  PanelRightClose,
  PanelRightOpen,
  Rows2,
  Scissors,
  Search,
  Sparkles,
  SunMoon,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { useOptionalAppShell } from "@/context/AppShellContext";
import { useReading } from "@/context/ReadingContext";
import {
  CITATION_HOVER_EVENT,
  READER_ACTION_EVENT,
  READER_TURN_END_EVENT,
  type CitationHoverDetail,
  type ReaderActionPayload,
} from "@/lib/reading-reader-action";
import {
  loadReaderDisplayPreferences,
  saveReaderDisplayPreferences,
  type ReaderTheme,
} from "@/lib/reading-display-preferences";
import {
  clampPdfZoom,
  cropsPageMargins,
  loadPdfZoomMode,
  loadPdfZoomScale,
  savePdfZoomMode,
  savePdfZoomScale,
  stepPdfZoom,
  type PdfZoomMode,
} from "@/lib/reading-zoom";
import { ReaderSearchBar } from "./ReaderSearchBar";
import { useReadingStudioCopy } from "@/hooks/useReadingStudioCopy";
import { scopedUrl } from "@/lib/workspace-scope";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import { citationTargetFromHref } from "@/lib/reading-citations";
import {
  fetchExport,
  getMaterial,
  getReadingPosition,
  saveReadingPosition,
  type AnnotationColor,
  type AnnotationItem,
  type MaterialDetail,
  type NormalisedRect,
  type ReadingBookmark,
} from "@/lib/reading-api";
import type { PopoverAiAction } from "./AnnotationPopover";
import { passagePrompts } from "@/lib/reading-passage-prompts";
import type { JumpRequest, SelectionPayload } from "./PdfDocumentView";
const QuestionBreakdownBar = dynamic(
  () => import("./QuestionBreakdownBar").then((m) => m.QuestionBreakdownBar),
  { ssr: false },
);

const ReadingExtensionBar = dynamic(
  () => import("./ReadingExtensionBar").then((module) => module.ReadingExtensionBar),
  { ssr: false },
);
import {
  READER_ASK_EVENT,
  useReadingActions,
  type ReadingActionEntry,
} from "./reading-actions-context";
import {
  READER_FOCUS_AMBER_ANCHOR_EVENT,
  createAmberAnchorId,
  saveAmberAnchor,
  type AmberAnchorItem,
} from "@/lib/reading-amber-anchors";
import { dispatchReadingFastFollowUp } from "@/lib/reading-fast-ask";
import {
  useWorkspaceMenuSection,
  type WorkspaceMenuItem,
} from "./workspace-menu-context";
import { unitLabel } from "@/lib/reading-unit-label";
import type { ReaderHeading } from "@/lib/reading-outline";
import {
  EMPTY_READING_HISTORY,
  loadReadingHistory,
  moveReadingHistory,
  pushReadingLocation,
  replaceCurrentReadingLocation,
  sampleResumeHref,
  saveReadingHistory,
  selectReadingHistoryIndex,
  type ReadingLocationEntry,
  type ReadingLocationHistory,
} from "@/lib/reading-location-history";

import { PdfDocumentView, EpubDocumentView, TextUnitView, AnnotationList, AnnotationActions, AnnotationPopover, FeatureSpotlight, ParseComparePanel, PdfVisionOcrBanner, StickyPinTray, OrbitMicroQuizBar } from './ReaderDocumentViews';
import { TextbookKcBridgeChip } from "./TextbookKcBridgeChip";

export { READER_ASK_EVENT } from "./reading-actions-context";
const AUTO_JUMP_KEY = "dt.reader.autoJump";
const HOVER_PEEK_KEY = "dt.reader.hoverPeek";

function locationEntry(
  material: MaterialDetail,
  locator: number,
): ReadingLocationEntry {
  return {
    materialId: material.material_id,
    locator,
    title: material.title || material.filename,
    source: {
      filename: material.filename,
      unit: material.unit,
      mime: material.mime,
      renderMode: material.render_mode,
    },
  };
}

export interface ReaderPaneProps {
  expectedMaterialId?: string;
  onClose: () => void;
  sessionId?: string | null;
  /** User-owned navigation from the workspace's source outline. */
  externalJump?: JumpRequest | null;
  /** Open the page-vs-parse panel once on arrival. */
  openCompare?: boolean;
  breakdownRequested?: boolean;
  breakdownBusy?: boolean;
  /**
   * Headings the text view discovers in the open unit. Only the rendered
   * document knows them, but the workspace navigator is where the reader
   * looks for structure — so they are reported up rather than shown here.
   */
  onHeadingsChange?: (headings: ReaderHeading[]) => void;
  onActiveHeadingChange?: (headingId: string | null) => void;
  /** Heading the navigator asked to scroll to. */
  headingJump?: {
    id: string;
    nonce: number;
    locator?: number;
    sourceHref?: string;
  } | null;
  /**
   * Kept places in this material. Owned by the workspace because the outline
   * panel lists them and this toolbar only needs to answer "is the page I am
   * on one of them?" — see `useReadingWorkspace`.
   */
  bookmarks?: ReadingBookmark[];
  onToggleBookmark?: (locator: number, label?: string) => void;
  /**
   * Where in the material the reader now is.
   *
   * Only the rendered document knows this, and the workspace is where it is
   * needed: the outline panel highlights the row the reader is inside. The
   * media stage has always reported it; the document surface did not, so on
   * an EPUB, PDF or Markdown the outline stayed on whichever row was last
   * clicked while the header counted up (#1447).
   */
  onLocatorChange?: (locator: number) => void;
  onSearchOpen?: () => void;
  workspaceId?: string;
  /**
   * Whether the pane shows its own annotation column beside the document.
   * The workspace turns it off and lists notes in its navigator instead: a
   * fourth column between the page and the companion left the page itself
   * the narrowest thing on screen.
   */
  ownAnnotationList?: boolean;
  /**
   * Where the document's title row goes when the host has a bar for it. The
   * workspace gives its own top bar, so the title, place and bookmark read on
   * one line with the collection rather than as a second strip under it.
   * Without one the row renders here, at the top of the pane.
   */
  headSlot?: HTMLElement | null;
  /**
   * Notifies the host ReadingWorkspace when an exclusive reader drawer opens
   * (Paper Workbench, Spatial Mind-Map, Margin Scratchpad) so competing outer
   * panels can fold and preserve >= 55% PDF canvas width (WP-07).
   */
  onExclusivePanelOpen?: (
    panel: "mindmap" | "scratchpad",
  ) => void;
  onExclusivePanelClose?: (
    panel: "mindmap" | "scratchpad",
  ) => void;
  /** Incremented by the host workspace when a competing right rail opens (RL-4). */
  closeExclusivePanelsNonce?: number;
}

/**
 * The document surface of the Reading workspace, with its own annotations.
 * Source navigation, tabs and the outline are owned by the workspace shell —
 * this component renders one open document and everything anchored to it.
 *
 * Two behaviours are worth calling out because they were explicit product
 * decisions rather than defaults:
 *
 * * **Auto-jump is a user-owned toggle, not a rate limit.** The assistant may
 *   call `reader_goto` as often as it likes — once per passage it discusses is
 *   the intended usage. When the toggle is on, the view follows every call, so
 *   the reader watches the model read. When it is off, jumps are ignored and the
 *   citations in the answer remain clickable, so the user stays in control of
 *   their own scroll position. The preference persists across sessions.
 * * **Annotations are optimistic.** A highlight appears the moment it is drawn
 *   and is reconciled with the server's row when the write returns; a failed
 *   write removes it again and surfaces the error. Waiting for a round trip
 *   before showing ink makes highlighting feel broken.
 */
export function ReaderPane({
  expectedMaterialId,
  onClose,
  sessionId,
  externalJump = null,
  openCompare = false,
  breakdownRequested = false,
  breakdownBusy = false,
  onHeadingsChange,
  onActiveHeadingChange,
  headingJump = null,
  bookmarks = [],
  onToggleBookmark,
  onLocatorChange,
  onSearchOpen,
  workspaceId,
  ownAnnotationList = true,
  headSlot,
}: ReaderPaneProps) {
  const { t, i18n } = useTranslation();
  const appShell = useOptionalAppShell();
  // The reader route identifies a set of open tabs. Material links and the
  // subject catalog belong to the content workspace ("" means General).
  const contentWorkspaceId = useActiveWorkspaceId();
  const { effectiveUiPreset } = useCognitiveProfile();
  // Document + annotations live in the provider (workspace layout), so they
  // survive the remount that sending the first message causes.
  const {
    material,
    annotations,
    loading: loadingMaterial,
    openFailedFor,
    error: notice,
    openMaterial,
    refreshMaterial,
    closeMaterial,
    saveMark,
    removeMark,
    mergeMark,
    dismissError,
    setError,
    reportViewport,
  } = useReading();

  const [activeAnnotationId, setActiveAnnotationId] = useState<string | null>(
    null,
  );
  const studioCopy = useReadingStudioCopy();
  const [pdfTheme, setPdfTheme] = useState<ReaderTheme>(
    () => loadReaderDisplayPreferences().readerTheme,
  );
  const [hideEmbeddedAnnotations, setHideEmbeddedAnnotations] = useState<boolean>(
    () => loadReaderDisplayPreferences().hideEmbeddedAnnotations,
  );
  const toggleHideEmbeddedAnnotations = useCallback(() => {
    setHideEmbeddedAnnotations((prev) => {
      const next = !prev;
      saveReaderDisplayPreferences({
        ...loadReaderDisplayPreferences(),
        hideEmbeddedAnnotations: next,
      });
      return next;
    });
  }, []);
  const [pdfZoom, setPdfZoom] = useState<PdfZoomMode>(() => loadPdfZoomMode());
  const [pdfZoomScale, setPdfZoomScale] = useState<number>(() =>
    loadPdfZoomScale(),
  );
  // Zotero 7-style same-PDF dual-viewport split state.
  const [splitMode, setSplitMode] = useState<PdfSplitMode>("single");
  const [splitRatio, setSplitRatio] = useState<number>(0.5);
  const [lastActivePane, setLastActivePane] = useState<"primary" | "secondary">("primary");
  const [secondaryLocator, setSecondaryLocator] = useState<number>(1);
  const [secondaryZoomScale, setSecondaryZoomScale] = useState<number>(() =>
    loadPdfZoomScale(),
  );
  const [secondaryJump, setSecondaryJump] = useState<JumpRequest | null>(null);
  const secondaryJumpMaterialIdRef = useRef<string | null>(null);
  const splitContainerRef = useRef<HTMLDivElement | null>(null);
  const splitModeRef = useRef<PdfSplitMode>(splitMode);
  splitModeRef.current = splitMode;
  const lastActivePaneRef = useRef<"primary" | "secondary">(lastActivePane);
  lastActivePaneRef.current = lastActivePane;
  const secondaryLocatorRef = useRef<number>(secondaryLocator);
  secondaryLocatorRef.current = secondaryLocator;
  // Fallback PDF.js `/PageLabels` when backend manifest has not extracted them yet.
  const [detectedPageLabels, setDetectedPageLabels] = useState<{
    materialId: string;
    labels: string[];
  } | null>(null);
  const [pageJumpEditing, setPageJumpEditing] = useState(false);
  const [pageJumpDraft, setPageJumpDraft] = useState("");
  const [pageJumpInvalid, setPageJumpInvalid] = useState(false);
  const pageJumpInitialRef = useRef("");
  const pageJumpInputRef = useRef<HTMLInputElement | null>(null);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchFocusNonce, setSearchFocusNonce] = useState(0);
  const searchFocusedPaneRef = useRef<"primary" | "secondary" | null>(null);
  const searchBannerRef = useRef<HTMLDivElement | null>(null);
  const paneRef = useRef<HTMLDivElement>(null);

  const syncSearchFocusedPane = useCallback(() => {
    if (searchFocusedPaneRef.current === null) return;
    searchFocusedPaneRef.current =
      splitModeRef.current !== "single" ? lastActivePaneRef.current : "primary";
  }, []);

  const closeSearch = useCallback(() => {
    const shouldRestorePaneFocus =
      typeof document !== "undefined" &&
      document.activeElement instanceof Node &&
      Boolean(searchBannerRef.current?.contains(document.activeElement));
    const paneToRestore: "primary" | "secondary" =
      splitModeRef.current !== "single" ? lastActivePaneRef.current : "primary";
    searchFocusedPaneRef.current = null;
    setSearchOpen(false);
    if (shouldRestorePaneFocus) {
      const targetDesk =
        paneRef.current?.querySelector<HTMLElement>(
          `[data-split-pane="${paneToRestore}"] .dt-reader-desk`,
        ) ?? paneRef.current?.querySelector<HTMLElement>(".dt-reader-desk");
      targetDesk?.focus();
    }
  }, []);

  const toggleSearchOpen = useCallback(() => {
    if (searchFocusedPaneRef.current !== null || searchOpen) {
      closeSearch();
    } else {
      searchFocusedPaneRef.current =
        splitModeRef.current !== "single" ? lastActivePaneRef.current : "primary";
      onSearchOpen?.();
      setSearchOpen(true);
    }
  }, [closeSearch, onSearchOpen, searchOpen]);
  const [flashcardBanner, setFlashcardBanner] = useState<{
    status: "saving" | "saved" | "error";
    locator: number;
    preview?: string;
    longPassage?: boolean;
    error?: string;
  } | null>(null);
  const cropMargins = cropsPageMargins(pdfZoom);
  const [lockedHighlight, setLockedHighlight] = useState(
    () => browserStorage.readRaw("local", "dt.reader.lockedHighlight") === "1",
  );
  const [lockedColor, setLockedColor] = useState<AnnotationColor>(
    () => (browserStorage.readRaw("local", "dt.reader.lockedColor") as AnnotationColor) || "yellow",
  );
  const [snipMode, setSnipMode] = useState(false);
  const [breakdownChoice, setBreakdownChoice] = useState<{ id: string; open: boolean } | null>(null);
  const [hoverPeekEnabled, setHoverPeekEnabled] = useState(
    () => browserStorage.readRaw("local", HOVER_PEEK_KEY) !== "0",
  );
  const toggleHoverPeek = useCallback(() => {
    setHoverPeekEnabled((prev) => {
      const next = !prev;
      try {
        browserStorage.writeRaw("local", HOVER_PEEK_KEY, next ? "1" : "0");
      } catch {
        // Non-fatal: toggle still works for the active session.
      }
      return next;
    });
  }, []);

  // R90 (RT-15) / WP-07: Alt+H toggles ScholarPhi 350ms PDF Hover Peek and persists preference.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented) return;
      const target = e.target;
      if (
        target instanceof Element &&
        target.closest("input, textarea, select, [contenteditable='true'], [contenteditable='']")
      ) {
        return;
      }
      if (e.altKey && !e.ctrlKey && !e.metaKey && e.key.toLowerCase() === "h") {
        e.preventDefault();
        toggleHoverPeek();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggleHoverPeek]);
  const [activeQuoteHighlight, setActiveQuoteHighlight] = useState<{
    materialId: string;
    locator: number;
    quote: string;
  } | null>(null);
  const [modelDialogOpen, setModelDialogOpen] = useState(false);
  const hasConfiguredModel = useHasConfiguredModel();
  const [sampleTourDismissed, setSampleTourDismissed] = useState(false);
  const [sampleFinishDismissed, setSampleFinishDismissed] = useState(false);
  const [sampleReachedEnd, setSampleReachedEnd] = useState(false);

  const [sampleSnipTried, setSampleSnipTried] = useState(false);

  const isSampleMaterial = Boolean(detectSampleMaterialKind(material?.filename, material?.title));
  const sampleFinishKey = isSampleMaterial && material
    ? `dt.reader.sample-finish.${workspaceId ?? ""}.${material.material_id}`
    : null;
  const reportedSample = useRef("");
  useEffect(() => {
    if (!material || !isSampleMaterial || !sampleReachedEnd || reportedSample.current === material.material_id) return;
    reportedSample.current = material.material_id;
    void recordBetaEvent("sample_walkthrough_completed", { meta: { surface: "reading", mode: "sample" } });
  }, [isSampleMaterial, material, sampleReachedEnd]);
  const snipButtonRef = useRef<HTMLButtonElement | null>(null);
  const [resonantPage, setResonantPage] = useState<number | null>(null);
  const [selection, setSelection] = useState<SelectionPayload | null>(null);
  // Whether the annotation popover is showing, kept apart from whether there
  // IS a selection. They used to be the same flag, and the popover dismisses
  // itself on a document-level, capture-phase `pointerdown` — so pressing a
  // toolbar button cleared `selection` before the click could land, React
  // re-rendered the button as `disabled` (all four selection-gated actions
  // declare `requires: ["selection"]`), and the browser then refused to
  // dispatch the rest of the activation sequence to a disabled control. No
  // fetch, no spinner, no error: 引导我 / 翻译成英文 / 翻译成中文 / 解释词汇
  // have been unreachable by pointer since the toolbar shipped.
  const [popoverOpen, setPopoverOpen] = useState(false);
  const [markAction, setMarkAction] = useState<{ materialId: string; annotation: AnnotationItem; justSaved: boolean } | null>(null);
  const [deletingMarkId, setDeletingMarkId] = useState<string | null>(null);
  const markActionSequence = useRef(0);
  const dismissMarkAction = useCallback(() => {
    markActionSequence.current += 1;
    setMarkAction(null);
    setActiveAnnotationId(null);
  }, []);
  const selectMark = useCallback((annotation: AnnotationItem) => {
    if (!material) return;
    markActionSequence.current += 1;
    setSelection(null);
    setPopoverOpen(false);
    setActiveAnnotationId(annotation.annotation_id);
    setMarkAction({ materialId: material.material_id, annotation, justSaved: false });
  }, [material]);
  const removeSelectedMark = useCallback(async () => {
    if (!markAction || markAction.materialId !== material?.material_id || deletingMarkId) return;
    const sequence = markActionSequence.current;
    setDeletingMarkId(markAction.annotation.annotation_id);
    const removed = await removeMark(markAction.annotation);
    setDeletingMarkId(null);
    if (removed && sequence === markActionSequence.current) dismissMarkAction();
  }, [markAction, material?.material_id, deletingMarkId, removeMark, dismissMarkAction]);
  useEffect(() => {
    dismissMarkAction();
  }, [material?.material_id, dismissMarkAction]);
  useEffect(() => {
    if (!markAction) return;
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") dismissMarkAction(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [markAction, dismissMarkAction]);

  const selectPdfTheme = useCallback((next: ReaderTheme) => {
    setPdfTheme(next);
    saveReaderDisplayPreferences({
      ...loadReaderDisplayPreferences(),
      readerTheme: next,
    });
  }, []);

  const cyclePdfTheme = useCallback(() => {
    setPdfTheme((current) => {
      const next: ReaderTheme =
        current === "auto" ? "sepia" : current === "sepia" ? "night" : "auto";
      saveReaderDisplayPreferences({
        ...loadReaderDisplayPreferences(),
        readerTheme: next,
      });
      return next;
    });
  }, []);

  const togglePdfZoom = useCallback(() => {
    setPdfZoom((current) => {
      const next: PdfZoomMode = current === "fit-text" ? "fit-page" : "fit-text";
      savePdfZoomMode(next);
      return next;
    });
  }, []);

  const updatePdfZoomScale = useCallback((nextScale: number) => {
    const clamped = clampPdfZoom(nextScale);
    setPdfZoomScale(clamped);
    savePdfZoomScale(clamped);
  }, []);

  const updateSecondaryZoomScale = useCallback((nextScale: number) => {
    const clamped = clampPdfZoom(nextScale);
    setSecondaryZoomScale(clamped);
  }, []);

  const activePaneZoomScale =
    splitMode !== "single" && lastActivePane === "secondary"
      ? secondaryZoomScale
      : pdfZoomScale;

  const updateActivePaneZoomScale = useCallback(
    (nextScale: number) => {
      if (splitModeRef.current !== "single" && lastActivePaneRef.current === "secondary") {
        updateSecondaryZoomScale(nextScale);
      } else {
        updatePdfZoomScale(nextScale);
      }
    },
    [updatePdfZoomScale, updateSecondaryZoomScale],
  );

  // R83 B2: Keyboard shortcuts for full-document Ctrl+F search and PDF zoom.
  // Never hijacks focus when the user is typing in an input/textarea/editor.
  useEffect(() => {
    if (!material) return;
    const isEditable = (target: EventTarget | null) => {
      const el = target as HTMLElement | null;
      if (!el) return false;
      const tag = el.tagName;
      return (
        tag === "INPUT" ||
        tag === "TEXTAREA" ||
        tag === "SELECT" ||
        el.isContentEditable
      );
    };
    const onKeyDown = (event: KeyboardEvent) => {
      const mod = event.ctrlKey || event.metaKey;
      if (mod && !event.shiftKey && !event.altKey && event.key.toLowerCase() === "f") {
        const target = event.target;
        const inModalOverlay =
          target instanceof Element &&
          Boolean(target.closest('[role="dialog"], [aria-modal="true"], .dt-palette'));
        const inReaderContext =
          target instanceof Element &&
          !inModalOverlay &&
          (Boolean(paneRef.current?.contains(target)) ||
            Boolean(target.closest("[data-reading-workspace]")));
        if (
          event.defaultPrevented || event.isComposing || event.keyCode === 229 ||
          !(target instanceof Element) || isEditable(target) ||
          !inReaderContext
        ) return;
        const isSplit = splitModeRef.current !== "single";
        const paneAttr = target
          .closest<HTMLElement>("[data-split-pane]")
          ?.getAttribute("data-split-pane");
        const targetPane: "primary" | "secondary" = isSplit
          ? paneAttr === "secondary"
            ? "secondary"
            : paneAttr === "primary"
              ? "primary"
              : lastActivePaneRef.current
          : "primary";
        onSearchOpen?.();
        const alreadyOpen = searchFocusedPaneRef.current !== null;
        if (alreadyOpen && (!isSplit || searchFocusedPaneRef.current === targetPane)) {
          return;
        }
        event.preventDefault();
        if (isSplit && lastActivePaneRef.current !== targetPane) {
          lastActivePaneRef.current = targetPane;
          setLastActivePane(targetPane);
        }
        searchFocusedPaneRef.current = targetPane;
        setSearchOpen(true);
        setSearchFocusNonce((n) => n + 1);
        return;
      }
      if (!material.has_raw_view || isEditable(event.target)) return;
      if (mod && (event.key === "=" || event.key === "+")) {
        event.preventDefault();
        updateActivePaneZoomScale(stepPdfZoom(activePaneZoomScale, 1));
      } else if (mod && event.key === "-") {
        event.preventDefault();
        updateActivePaneZoomScale(stepPdfZoom(activePaneZoomScale, -1));
      } else if (mod && event.key === "0") {
        event.preventDefault();
        updateActivePaneZoomScale(1);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activePaneZoomScale, material, onSearchOpen, updateActivePaneZoomScale]);

  const toggleLockedHighlight = useCallback(() => {
    setLockedHighlight((current) => {
      const next = !current;
      browserStorage.writeRaw("local", "dt.reader.lockedHighlight", next ? "1" : "0");
      return next;
    });
  }, []);

  useEffect(() => {
    const onHover = (event: Event) => {
      const detail = (event as CustomEvent<CitationHoverDetail>).detail;
      setResonantPage(detail?.active && Number.isFinite(detail.page) ? detail.page : null);
    };
    window.addEventListener(CITATION_HOVER_EVENT, onHover);
    return () => window.removeEventListener(CITATION_HOVER_EVENT, onHover);
  }, []);

  const persistSelectionMark = useCallback(
    (
      target: SelectionPayload,
      kind: "highlight" | "underline" | "note" | "citation",
      color: AnnotationColor,
      note = "",
      options?: { showSavedBar?: boolean },
    ) => {
      if (!material) return Promise.resolve(false);
      const sequence = ++markActionSequence.current;
      const showSavedBar = options?.showSavedBar ?? true;
      setMarkAction(null);
      const temporaryId = `pending-${Date.now()}-${Math.round(Math.random() * 1e6)}`;
      const now = Date.now() / 1000;
      return saveMark(
        {
          locator: target.locator,
          kind: kind === "note" ? "highlight" : kind,
          color,
          quote: target.quote,
          note,
          rects: target.rects,
          source_anchor: target.sourceAnchor ?? "",
          selectors: target.selectors ?? [],
        },
        {
          annotation_id: temporaryId,
          locator: target.locator,
          material_revision: material.revision ?? 1,
          kind: kind === "note" ? "highlight" : kind,
          color,
          quote: target.quote,
          note,
          rects: target.rects,
          source_anchor: target.sourceAnchor ?? "",
          selectors: target.selectors ?? [],
          author: "user",
          created_at: now,
          updated_at: now,
        },
        (saved) => {
          if (sequence !== markActionSequence.current || !showSavedBar) return;
          setActiveAnnotationId(saved.annotation_id);
          setMarkAction({ materialId: material.material_id, annotation: saved, justSaved: true });
        },
      );
    },
    [material, saveMark],
  );

  /** One place to open a selection, so the popover cannot drift out of step. */
  const openSelection = useCallback(
    (payload: SelectionPayload | null) => {
      if (payload) dismissMarkAction();
      if (payload && lockedHighlight && material) {
        persistSelectionMark(payload, "highlight", lockedColor);
        setSelection(null);
        setPopoverOpen(false);
        window.getSelection()?.removeAllRanges();
        return;
      }
      setSelection(payload);
      setPopoverOpen(payload !== null);
    },
    [lockedColor, lockedHighlight, material, persistSelectionMark, dismissMarkAction],
  );

  /** Drop the selection entirely — it is stale, not merely unfocused. */
  const clearSelection = useCallback(() => {
    setSelection(null);
    setPopoverOpen(false);
  }, []);
  const [jump, setJump] = useState<JumpRequest | null>(null);
  // `null` = follow the document: show the panel once there is something in it.
  // An empty panel is a whole column of nothing next to the page, which reads as
  // a layout bug rather than an affordance. An explicit true/false means the
  // user decided, and that wins from then on.
  const [annotationPanel, setAnnotationPanel] = useState<boolean | null>(null);
  const [autoJump, setAutoJump] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [currentLocator, setCurrentLocator] = useState(1);
  const [settledLocator, setSettledLocator] = useState(1);
  const [settledScope, setSettledScope] = useState(() => material?.material_id ?? "");
  const locatorCommitTimerRef = useRef<number | null>(null);
  const locatorNotifyTimerRef = useRef<number | null>(null);
  const initialLocatorCommittedRef = useRef(false);
  const settledTimerRef = useRef<number | null>(null);
  const clearSettledTimer = useCallback(() => {
    if (settledTimerRef.current !== null) {
      clearTimeout(settledTimerRef.current);
      settledTimerRef.current = null;
    }
    if (locatorCommitTimerRef.current !== null) {
      clearTimeout(locatorCommitTimerRef.current);
      locatorCommitTimerRef.current = null;
    }
    if (locatorNotifyTimerRef.current !== null) {
      clearTimeout(locatorNotifyTimerRef.current);
      locatorNotifyTimerRef.current = null;
    }
  }, []);
  if (settledScope !== (material?.material_id ?? "")) {
    setSettledScope(material?.material_id ?? "");
    setSettledLocator(1);
  }
  const [citationReturnOrigin, setCitationReturnOrigin] = useState<{
    materialId: string;
    locator: number;
    pane?: "primary" | "secondary";
  } | null>(null);
  const protectedAskTurnRef = useRef<{
    active: boolean;
    materialId: string | null;
  }>({ active: false, materialId: null });
  const snipModeRef = useRef(snipMode);
  snipModeRef.current = snipMode;
  const selectionRef = useRef(selection);
  selectionRef.current = selection;

  // Clean up the outgoing material before the next view reports its locator.
  // A parent mount effect runs after the child's first viewport report.
  useEffect(
    () => () => {
      clearSettledTimer();
      initialLocatorCommittedRef.current = false;
    },
    [clearSettledTimer, material?.material_id],
  );

  useEffect(() => {
    setSampleReachedEnd(false);
    setSampleTourDismissed(false);
    setSampleFinishDismissed(Boolean(sampleFinishKey && browserStorage.readRaw("session", sampleFinishKey) === "1"));
    setCitationReturnOrigin(null);
    splitModeRef.current = "single";
    setSplitMode("single");
    lastActivePaneRef.current = "primary";
    setLastActivePane("primary");
    if (searchFocusedPaneRef.current !== null) {
      searchFocusedPaneRef.current = "primary";
    }
    setSecondaryJump(null);
    setSecondaryLocator(1);
    setPageJumpEditing(false);
    setPageJumpInvalid(false);
    protectedAskTurnRef.current = {
      active: false,
      materialId: material?.material_id ?? null,
    };
  }, [material?.material_id, sampleFinishKey]);

  useEffect(() => {
    if (isSampleMaterial && material && material.unit_count > 0 && currentLocator >= material.unit_count) {
      setSampleReachedEnd(true);
    }
  }, [currentLocator, isSampleMaterial, material]);

  useEffect(() => {
    const onEnableSnip = () => {
      setSnipMode(true);
      setSampleSnipTried(true);
    };
    window.addEventListener("lucern:enable-reader-snip", onEnableSnip);
    return () => window.removeEventListener("lucern:enable-reader-snip", onEnableSnip);
  }, []);
  const [epubPosition, setEpubPosition] = useState<{
    materialId: string; percentage: number | null;
  } | null>(null);
  const handleEpubProgress = useCallback((percentage: number | null) => {
    if (material) setEpubPosition({ materialId: material.material_id, percentage });
  }, [material]);
  const nonceRef = useRef(0);
  const headingLocatorRef = useRef(1);
  const jumpMaterialIdRef = useRef<string | null>(null);
  const [locationHistory, setLocationHistory] =
    useState<ReadingLocationHistory>(EMPTY_READING_HISTORY);
  const [historySessionId, setHistorySessionId] = useState<
    string | null | undefined
  >(undefined);
  const [showHistory, setShowHistory] = useState(false);
  const [showMoreTools, setShowMoreTools] = useState(false);
  // P3: page-vs-parse spot check for the page currently on screen.
  const [showParseCompare, setShowParseCompare] = useState(false);
  // A citation card can arrive asking for the compare panel (its distortion
  // note). The flag is consumed on mount; closing the panel must not reopen it.
  useEffect(() => {
    if (openCompare) setShowParseCompare(true);
  }, [openCompare]);
  const moreToolsButtonRef = useRef<HTMLButtonElement>(null);
  const moreToolsMenuRef = useRef<HTMLDivElement>(null);
  const [unavailableMaterials, setUnavailableMaterials] = useState<Set<string>>(
    new Set(),
  );

  useEffect(() => {
    if (!showMoreTools) return;
    moreToolsMenuRef.current?.querySelector<HTMLElement>("[role^='menuitem']")?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      setShowMoreTools(false);
      moreToolsButtonRef.current?.focus();
    };
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node;
      if (
        !moreToolsMenuRef.current?.contains(target) &&
        !moreToolsButtonRef.current?.contains(target)
      ) {
        setShowMoreTools(false);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("pointerdown", onPointerDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("pointerdown", onPointerDown);
    };
  }, [showMoreTools]);
  // The history list used to close only by picking an entry or by the ⋯ that
  // opened it. Opened from the workspace's menu there is no ⋯ here to click
  // again, so it closes the way the menu does: click away, or Escape.
  const historyPanelRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!showHistory) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      setShowHistory(false);
    };
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node;
      if (
        !historyPanelRef.current?.contains(target) &&
        !moreToolsMenuRef.current?.contains(target)
      ) {
        setShowHistory(false);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("pointerdown", onPointerDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("pointerdown", onPointerDown);
    };
  }, [showHistory]);
  const navigationNonceRef = useRef(0);
  const pendingNavigationRef = useRef<{
    mode: "push" | "replay";
    materialId: string;
    locator: number;
  } | null>(null);
  const historyRestoreAttemptRef = useRef<{
    sessionId: string | null;
  } | null>(null);
  const externalJumpNonceRef = useRef(0);
  /** Set when a jump was explicitly requested, so the page-1 reset leaves it alone. */
  const explicitJumpRef = useRef(false);
  /** Which document that explicit destination belonged to. */
  const explicitJumpMaterialRef = useRef<string | null>(null);
  const positionSaveTimerRef = useRef<number | null>(null);
  /**
   * Set when the last durable position write failed, so the reader can say so
   * instead of showing a saved-looking page number that will not be there next
   * time (T1: 保存失败要显示「未保存」而不是假装成功).
   */
  const [positionUnsaved, setPositionUnsaved] = useState(false);
  /**
   * True until the reader has been placed for the first time. While it is set,
   * the first viewport report is the not-yet-scrolled page 1 of a freshly
   * mounted document - writing that back would destroy the stored position
   * before the resume jump has had a chance to restore it.
   */
  const placementPendingRef = useRef(true);
  /**
   * The locator a jump is currently flying to, or null when none is in flight.
   * The viewer reports whichever page it happens to be on (page 1 right after a
   * mount) while the scroll is still on its way, so the position writer has to
   * ignore everything except the destination.
   */
  const pendingTargetRef = useRef<number | null>(null);
  /** Materials whose stored position has already been honoured. */
  const initialPosition = useRef<{material: string; result: ReturnType<typeof getReadingPosition>} | null>(null);
  const settledPosition = useRef("");
  const headingJumpNonceRef = useRef(0);
  const historyReady = historySessionId === (sessionId ?? null);

  // -- persisted auto-jump preference --------------------------------------

  useEffect(() => {
    try {
      const stored = browserStorage.readRaw("local", AUTO_JUMP_KEY);
      setAutoJump(stored === "1");
    } catch {
      // Private mode / storage disabled — keep the default.
    }
  }, []);

  const toggleAutoJump = useCallback(() => {
    setAutoJump((current) => {
      const next = !current;
      try {
        browserStorage.writeRaw("local", AUTO_JUMP_KEY, next ? "1" : "0");
      } catch {
        // Non-fatal: the toggle still works for this session.
      }
      return next;
    });
  }, []);

  // -- viewport reporting --------------------------------------------------

  const commitLocationHistory = useCallback(
    (locator: number) => {
      if (!material || !historyReady) return;
      const pending = pendingNavigationRef.current;
      if (
        pending?.materialId === material.material_id &&
        pending.locator !== locator
      ) {
        return;
      }
      setLocationHistory((current) => {
        const entry = locationEntry(material, locator);
        return current.entries[current.index]?.materialId ===
          material.material_id
          ? replaceCurrentReadingLocation(current, entry)
          : pushReadingLocation(current, entry);
      });
    },
    [historyReady, material],
  );

  const handleVisibleLocator = useCallback(
    (locator: number) => {
      // A cold PDF reports the cover before the jump can scroll. Even a
      // debounced update would replace the requested page and the tutor's
      // reading context. Keep reporting normal scrolls after arrival.
      const target = pendingTargetRef.current;
      if (
        target !== null &&
        locator !== target &&
        material?.render_mode === "pdf" &&
        jump?.locator === target &&
        jumpMaterialIdRef.current === material.material_id
      ) return;
      headingLocatorRef.current = locator;
      reportViewport({ locator });
      // Remember where the reader got to, so opening this material again
      // starts here instead of at page 1. EPUB writes its own position — a
      // CFI it needs to land inside a reflowed page — so leaving that alone
      // is the difference between resuming a paragraph and resuming a
      // chapter; the media stage does the same with a timestamp.
      //
      // While a jump is in flight the document reports the page it mounted on
      // (usually 1) before it reports the destination. Writing that report
      // stores "page 1" as the reading position, which is how a resumed book or
      // a citation jump silently erased the real position. Only the target page
      // itself is allowed to clear the pending jump and start saving again.
      if (target !== null) {
        if (locator !== target) {
          // A pre-jump report: keep the stored position, debounce UI locator commit
          // and outline sync; never settle or record history until the target arrives.
          if (locatorNotifyTimerRef.current !== null) {
            clearTimeout(locatorNotifyTimerRef.current);
          }
          locatorNotifyTimerRef.current = window.setTimeout(() => {
            locatorNotifyTimerRef.current = null;
            onLocatorChange?.(locator);
          }, 200);
          if (locatorCommitTimerRef.current !== null) {
            clearTimeout(locatorCommitTimerRef.current);
          }
          locatorCommitTimerRef.current = window.setTimeout(() => {
            locatorCommitTimerRef.current = null;
            setCurrentLocator(locator);
          }, 220);
        } else {
          pendingTargetRef.current = null;
          placementPendingRef.current = false;
          initialLocatorCommittedRef.current = true;
          clearSettledTimer();
          onLocatorChange?.(locator);
          setCurrentLocator(locator);
          setSettledLocator(locator);
          commitLocationHistory(locator);
        }
      } else {
        clearSettledTimer();
        if (!initialLocatorCommittedRef.current) {
          initialLocatorCommittedRef.current = true;
          onLocatorChange?.(locator);
          setCurrentLocator(locator);
          settledTimerRef.current = window.setTimeout(() => {
            settledTimerRef.current = null;
            setSettledLocator(locator);
            commitLocationHistory(locator);
          }, 220);
        } else {
          locatorNotifyTimerRef.current = window.setTimeout(() => {
            locatorNotifyTimerRef.current = null;
            onLocatorChange?.(locator);
          }, 200);
          settledTimerRef.current = window.setTimeout(() => {
            settledTimerRef.current = null;
            setCurrentLocator(locator);
            setSettledLocator(locator);
            commitLocationHistory(locator);
          }, 220);
        }
      }
      if (
        material &&
        material.render_mode !== "epub" &&
        !placementPendingRef.current &&
        pendingTargetRef.current === null
      ) {
        const materialId = material.material_id;
        const total = material.unit_count;
        if (positionSaveTimerRef.current !== null) {
          clearTimeout(positionSaveTimerRef.current);
        }
        positionSaveTimerRef.current = window.setTimeout(() => {
          positionSaveTimerRef.current = null;
          const entry = isSampleMaterial && material.render_mode === "pdf" && locator > 1
            ? window.location.href
            : null;
          void saveReadingPosition(materialId, {
            locator,
            source_anchor: "",
            percentage: total > 0 ? locator / total : 0,
          }).then((saved) => {
            if (entry && saved.locator === locator && window.location.href === entry) {
              const resume = sampleResumeHref(entry, materialId);
              if (resume) window.history.replaceState(window.history.state, "", resume);
            }
            setPositionUnsaved(false);
          }).catch(() => {
            // Reading continues when a background progress write fails, but the
            // header must not keep claiming the position is remembered.
            setPositionUnsaved(true);
          });
        }, 400);
      }
    },
    [clearSettledTimer, commitLocationHistory, isSampleMaterial, jump?.locator, material, onLocatorChange, reportViewport],
  );

  useEffect(() => {
    reportViewport({ selection: selection?.quote ?? "" });
  }, [selection, reportViewport]);

  // -- reader actions from the assistant -----------------------------------

  const requestJump = useCallback(
    (
      target: Omit<JumpRequest, "nonce">,
      targetMaterialId?: string,
      explicitPane?: "primary" | "secondary",
    ) => {
      const resolvedMaterialId = targetMaterialId ?? material?.material_id ?? null;
      const targetPane =
        splitModeRef.current !== "single" && material?.has_raw_view
          ? (explicitPane ?? lastActivePaneRef.current)
          : "primary";
      nonceRef.current += 1;
      const nextJump: JumpRequest = { ...target, nonce: nonceRef.current };
      if (targetPane === "secondary") {
        if (Number.isFinite(target.locator) && target.locator >= 1) {
          setSecondaryLocator(target.locator);
        }
        secondaryJumpMaterialIdRef.current = resolvedMaterialId;
        setSecondaryJump(nextJump);
        return;
      }
      clearSettledTimer();
      if (Number.isFinite(target.locator) && target.locator >= 1) {
        setSettledLocator(target.locator);
      }
      setJump(nextJump);
      jumpMaterialIdRef.current = resolvedMaterialId;
    },
    [clearSettledTimer, material?.has_raw_view, material?.material_id],
  );

  const selectSplitMode = useCallback(
    (nextMode: PdfSplitMode) => {
      if (!material?.has_raw_view && nextMode !== "single") return;
      const prev = splitModeRef.current;
      if (prev === nextMode) return;
      if (prev === "single" && nextMode !== "single") {
        const seedLocator = Math.max(1, headingLocatorRef.current || 1);
        setSecondaryLocator(seedLocator);
        setSecondaryZoomScale(pdfZoomScale);
        if (seedLocator > 1) {
          nonceRef.current += 1;
          secondaryJumpMaterialIdRef.current = material?.material_id ?? null;
          setSecondaryJump({ locator: seedLocator, nonce: nonceRef.current });
        } else {
          setSecondaryJump(null);
        }
      } else if (nextMode === "single") {
        lastActivePaneRef.current = "primary";
        setLastActivePane("primary");
        setSecondaryJump(null);
        if (searchFocusedPaneRef.current !== null) {
          searchFocusedPaneRef.current = "primary";
        }
      }
      splitModeRef.current = nextMode;
      setSplitMode(nextMode);
    },
    [material?.has_raw_view, material?.material_id, pdfZoomScale],
  );

  const activatePrimaryPane = useCallback(() => {
    lastActivePaneRef.current = "primary";
    setLastActivePane("primary");
  }, []);

  const activateSecondaryPane = useCallback(() => {
    lastActivePaneRef.current = "secondary";
    setLastActivePane("secondary");
  }, []);

  const cycleSplitMode = useCallback(() => {
    const next: PdfSplitMode =
      splitMode === "single"
        ? "vertical"
        : splitMode === "vertical"
          ? "horizontal"
          : "single";
    selectSplitMode(next);
  }, [selectSplitMode, splitMode]);

  const handleSecondaryVisibleLocator = useCallback((locator: number) => {
    setSecondaryLocator(locator);
  }, []);

  const handlePageLabelsDetected = useCallback(
    (labels: string[]) => {
      if (!material || labels.length === 0) return;
      setDetectedPageLabels((prev) =>
        prev && prev.materialId === material.material_id && prev.labels.length === labels.length
          ? prev
          : { materialId: material.material_id, labels },
      );
    },
    [material],
  );

  const startSplitDividerDrag = useCallback(
    (event: React.PointerEvent<HTMLDivElement>) => {
      if (splitMode === "single") return;
      const container = splitContainerRef.current;
      if (!container) return;
      event.preventDefault();
      const mode = splitMode;
      const onMove = (moveEvent: PointerEvent) => {
        const rect = container.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0) return;
        const raw =
          mode === "vertical"
            ? (moveEvent.clientX - rect.left) / rect.width
            : (moveEvent.clientY - rect.top) / rect.height;
        setSplitRatio(Math.max(0.25, Math.min(0.75, raw)));
      };
      const onUp = () => {
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", onUp);
      };
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onUp);
    },
    [splitMode],
  );

  const rememberExplicitLocation = useCallback(
    (locator: number) => {
      if (!material || !historyReady) return;
      // A citation can arrive before the document has been placed, and it
      // cancels the pending "open where I stopped" read. Recording only the
      // destination then leaves a history with a single entry, so 「后退」 is
      // dead exactly when the learner wants to leave the citation. Seed the
      // page they were on first.
      const origin = Math.max(1, headingLocatorRef.current);
      setLocationHistory((current) => {
        const base =
          current.index < 0 && origin !== locator
            ? pushReadingLocation(current, locationEntry(material, origin))
            : current;
        return pushReadingLocation(base, locationEntry(material, locator));
      });
    },
    [historyReady, material],
  );

  const handlePrimaryInternalLinkJump = useCallback(
    (target: { locator: number; sourceLocator: number; topFraction?: number }) => {
      if (!material || target.locator < 1 || target.locator > material.unit_count) return;
      const origin = Math.max(1, target.sourceLocator || headingLocatorRef.current);
      rememberExplicitLocation(target.locator);
      pendingTargetRef.current = target.locator;
      const hasVerticalTarget =
        typeof target.topFraction === "number" &&
        Number.isFinite(target.topFraction) &&
        target.topFraction > 0.05 &&
        target.topFraction < 0.98;
      requestJump(
        hasVerticalTarget
          ? {
              locator: target.locator,
              bbox: [0, target.topFraction!, 1, Math.min(1, target.topFraction! + 0.05)],
              bboxSpace: "normalised",
              scrollAlign: "upper_third",
              positionOnly: true,
            }
          : { locator: target.locator },
        material.material_id,
        "primary",
      );
      if (origin !== target.locator) {
        setCitationReturnOrigin({
          materialId: material.material_id,
          locator: origin,
          pane: "primary",
        });
      }
    },
    [material, rememberExplicitLocation, requestJump],
  );

  const handleSecondaryInternalLinkJump = useCallback(
    (target: { locator: number; sourceLocator: number; topFraction?: number }) => {
      if (!material || target.locator < 1 || target.locator > material.unit_count) return;
      const origin = Math.max(1, target.sourceLocator || secondaryLocatorRef.current);
      activateSecondaryPane();
      const hasVerticalTarget =
        typeof target.topFraction === "number" &&
        Number.isFinite(target.topFraction) &&
        target.topFraction > 0.05 &&
        target.topFraction < 0.98;
      requestJump(
        hasVerticalTarget
          ? {
              locator: target.locator,
              bbox: [0, target.topFraction!, 1, Math.min(1, target.topFraction! + 0.05)],
              bboxSpace: "normalised",
              scrollAlign: "upper_third",
              positionOnly: true,
            }
          : { locator: target.locator },
        material.material_id,
        "secondary",
      );
      if (origin !== target.locator) {
        setCitationReturnOrigin({
          materialId: material.material_id,
          locator: origin,
          pane: "secondary",
        });
      }
    },
    [activateSecondaryPane, material, requestJump],
  );

  const handleSearchJumpToHit = useCallback(
    (hit: { locator: number; match_text: string }) => {
      if (!material) return;
      syncSearchFocusedPane();
      const targetPane =
        splitModeRef.current !== "single" && material.has_raw_view
          ? lastActivePaneRef.current
          : "primary";
      if (targetPane === "primary") {
        rememberExplicitLocation(hit.locator);
        pendingTargetRef.current = hit.locator;
      }
      requestJump(
        { locator: hit.locator, quote: hit.match_text },
        material.material_id,
        targetPane,
      );
    },
    [material, rememberExplicitLocation, requestJump, syncSearchFocusedPane],
  );

  // Clicking any clickable inline `.dt-cite-pill` in side-tutor chat jumps the open reader to that page.
  useEffect(() => {
    if (!material) return;
    const onCiteJump = (ev: Event) => {
      const detail = (ev as CustomEvent<{ source?: string; page?: number }>).detail;
      const page = Number(detail?.page || 0);
      const sourceHint = String(detail?.source || "").trim().toLowerCase();
      if (sourceHint && sourceHint !== "pdf" && sourceHint !== "document") {
        const activeTitle = String(material.title || "").trim().toLowerCase();
        const activeBase = activeTitle.replace(/\.[a-z0-9]{2,5}$/i, "");
        const hintBase = sourceHint.replace(/\.[a-z0-9]{2,5}$/i, "");
        const matchesActive =
          !activeBase ||
          activeBase.includes(hintBase) ||
          hintBase.includes(activeBase);
        if (!matchesActive) return;
      }
      if (Number.isFinite(page) && page >= 1 && page <= material.unit_count) {
        const targetPage = Math.round(page);
        const targetPane =
          splitModeRef.current !== "single" && material.has_raw_view
            ? lastActivePaneRef.current
            : "primary";
        const origin = Math.max(
          1,
          targetPane === "secondary"
            ? secondaryLocatorRef.current
            : headingLocatorRef.current,
        );
        if (targetPane === "primary") {
          rememberExplicitLocation(targetPage);
          pendingTargetRef.current = targetPage;
        }
        requestJump({ locator: targetPage }, material.material_id, targetPane);
        if (origin !== targetPage) {
          setCitationReturnOrigin({
            materialId: material.material_id,
            locator: origin,
            pane: targetPane,
          });
        }
      }
    };
    window.addEventListener("dt:citation-jump", onCiteJump);
    return () => window.removeEventListener("dt:citation-jump", onCiteJump);
  }, [material, rememberExplicitLocation, requestJump]);

  const openHistoryEntry = useCallback(
    async (
      entry: ReadingLocationEntry,
      mode: "push" | "replay",
      forceOpen = false,
      candidate?: MaterialDetail,
    ) => {
      const navigationNonce = ++navigationNonceRef.current;
      if (forceOpen || entry.materialId !== material?.material_id) {
        setJump(null);
        pendingNavigationRef.current = {
          mode,
          materialId: entry.materialId,
          locator: entry.locator,
        };
        const opened = await openMaterial(candidate ?? entry.materialId);
        if (navigationNonce !== navigationNonceRef.current) return false;
        if (!opened) {
          setUnavailableMaterials((current) =>
            new Set(current).add(entry.materialId),
          );
          pendingNavigationRef.current = null;
          return false;
        }
      } else {
        pendingNavigationRef.current = null;
      }
      setUnavailableMaterials((current) => {
        if (!current.has(entry.materialId)) return current;
        const next = new Set(current);
        next.delete(entry.materialId);
        return next;
      });
      const targetPane =
        entry.materialId === material?.material_id &&
        splitModeRef.current !== "single" &&
        material?.has_raw_view
          ? lastActivePaneRef.current
          : "primary";
      if (targetPane === "primary") {
        // A history/citation entry is a destination too: the newly mounted
        // document reports page 1 first, and that report must not be saved.
        pendingTargetRef.current = entry.locator;
      }
      requestJump({ locator: entry.locator }, entry.materialId, targetPane);
      return true;
    },
    [material?.has_raw_view, material?.material_id, openMaterial, requestJump],
  );

  const selectHistoryEntry = useCallback(
    (index: number) => {
      const next = selectReadingHistoryIndex(locationHistory, index);
      const entry = next.entries[next.index];
      if (!entry) return;
      setLocationHistory(next);
      setShowHistory(false);
      void openHistoryEntry(entry, "replay");
    },
    [locationHistory, openHistoryEntry],
  );

  const stepHistory = useCallback(
    (delta: -1 | 1) => {
      const next = moveReadingHistory(locationHistory, delta);
      if (next.index === locationHistory.index) return;
      const entry = next.entries[next.index];
      if (!entry) return;
      setLocationHistory(next);
      void openHistoryEntry(entry, "replay");
    },
    [locationHistory, openHistoryEntry],
  );

  useEffect(() => {
    const scopedSessionId = sessionId ?? null;
    if (loadingMaterial) return;
    if (!material) return;
    if (historyRestoreAttemptRef.current?.sessionId === scopedSessionId) {
      return;
    }
    historyRestoreAttemptRef.current = { sessionId: scopedSessionId };
    const hadPendingNavigation = pendingNavigationRef.current !== null;
    navigationNonceRef.current += 1;
    pendingNavigationRef.current = null;
    const restored = scopedSessionId
      ? loadReadingHistory(scopedSessionId)
      : EMPTY_READING_HISTORY;
    setLocationHistory(restored);
    setUnavailableMaterials(new Set());
    setHistorySessionId(sessionId ?? null);
    const entry = restored.entries[restored.index];
    if (entry) void openHistoryEntry(entry, "replay", hadPendingNavigation);
    else if (hadPendingNavigation) closeMaterial();
    // Restore once per chat id. Material changes caused by the restore must not
    // restart it with a newly-created callback closure.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, loadingMaterial]);

  useEffect(() => {
    if (!historyReady || !sessionId || historySessionId !== sessionId) return;
    saveReadingHistory(sessionId, locationHistory);
  }, [historyReady, historySessionId, locationHistory, sessionId]);

  useEffect(() => {
    if (!historyReady || !material) return;
    const pending = pendingNavigationRef.current;
    if (pending?.materialId === material.material_id) {
      pendingNavigationRef.current = null;
      setCurrentLocator(pending.locator);
      if (pending.mode === "push") {
        setLocationHistory((current) =>
          pushReadingLocation(
            current,
            locationEntry(material, pending.locator),
          ),
        );
      }
      return;
    }
    if (pending) return;
    // An explicit destination — a citation, a heading, or the page the home
    // card resumed — outranks "start at page 1". Without this guard the reset
    // below runs once history finishes loading and quietly cancels that jump,
    // which is why a resumed book opened at page 1 and stayed there.
    // A citation jump (?unit / hand-off) is a destination the learner chose; it
    // outranks "where I stopped" no matter which promise resolves last.
    if (externalJump) return;
    if (
      explicitJumpRef.current &&
      explicitJumpMaterialRef.current === material.material_id
    ) {
      return;
    }
    setJump(null);
    // "Open the book" is not "open page 1". Ask the server where this reader
    // stopped and start there; only a document that was never opened falls back
    // to the first page. Doing it here (rather than in the resume effect above)
    // is what makes a fresh navigation - the home card, a sidebar link - resume
    // too, because those arrive as a pending navigation and skip that effect.
    const materialId = material.material_id;
    if (material.render_mode === "epub") {
      placementPendingRef.current = false;
      return;
    }
    const identity = materialId;
    if (settledPosition.current === identity) return;
    if (initialPosition.current?.material !== identity) {
      initialPosition.current = {material:identity,result:getReadingPosition(materialId)};
    }
    let cancelled = false;
    void initialPosition.current.result
      .then((position) => {
        if (cancelled || externalJump || pendingNavigationRef.current ||
            (explicitJumpRef.current && explicitJumpMaterialRef.current === materialId)) return;
        settledPosition.current = identity;
        if (position.locator > 1) {
          explicitJumpRef.current = true;
          explicitJumpMaterialRef.current = materialId;
          // Stay "pending" until that page is actually reported: the document
          // will announce page 1 on mount, and saving that would erase the very
          // position this jump is restoring.
          pendingTargetRef.current = position.locator;
          requestJump({ locator: position.locator }, materialId, "primary");
          return;
        }
        placementPendingRef.current = false;
        setCurrentLocator(1);
        setLocationHistory((current) =>
          pushReadingLocation(current, locationEntry(material, 1)),
        );
      })
      .catch(() => {
        // A failed read means "unknown", not "page 1": show the first page but
        // do not let the resulting viewport report overwrite the stored
        // position, and do not keep the writer disabled forever either — the
        // reader may now legitimately move somewhere else.
        placementPendingRef.current = false;
        setCurrentLocator(1);
        setLocationHistory((current) =>
          pushReadingLocation(current, locationEntry(material, 1)),
        );
      });
    return () => {
      cancelled = true;
    };
  }, [externalJump, historyReady, material, requestJump]);

  useEffect(
    () => () => {
      if (positionSaveTimerRef.current !== null) {
        clearTimeout(positionSaveTimerRef.current);
      }
    },
    [],
  );

  const navigateCitation = useCallback(
    async (
      href: string | null | undefined,
      options?: { recordReturn?: boolean },
    ) => {
      const target = citationTargetFromHref(href);
      if (!target) return false;
      if (target.materialId && target.materialId !== material?.material_id) {
        try {
          const candidate = await getMaterial(target.materialId);
          if (
            target.materialRevision &&
            candidate.revision !== target.materialRevision
          ) {
            setError(
              "This citation points to an older material revision that is not available in the reader.",
            );
            return true;
          }
          const entry = locationEntry(candidate, target.locator);
          await openHistoryEntry(entry, "push", false, candidate);
        } catch (caught) {
          setError(
            caught instanceof Error
              ? caught.message
              : "This citation's material could not be opened.",
          );
          return true;
        }
      } else if (
        target.materialRevision &&
        material?.revision !== target.materialRevision
      ) {
        setError(
          "This citation points to an older material revision that is not available in the reader.",
        );
        return true;
      }
      const targetPane =
        splitModeRef.current !== "single" && material?.has_raw_view
          ? lastActivePaneRef.current
          : "primary";
      const origin = Math.max(
        1,
        targetPane === "secondary"
          ? secondaryLocatorRef.current
          : headingLocatorRef.current,
      );
      if (targetPane === "primary") {
        rememberExplicitLocation(target.locator);
        // A citation click is a destination: hold position writes until that
        // page is actually on screen.
        pendingTargetRef.current = target.locator;
      }
      requestJump({ locator: target.locator }, material?.material_id, targetPane);
      if (
        options?.recordReturn &&
        material &&
        (!target.materialId || target.materialId === material.material_id) &&
        origin !== target.locator
      ) {
        setCitationReturnOrigin({
          materialId: material.material_id,
          locator: origin,
          pane: targetPane,
        });
      }
      return true;
    },
    [
      material,
      openHistoryEntry,
      rememberExplicitLocation,
      requestJump,
      setError,
    ],
  );

  const followedSource = useRef('');
  useEffect(() => {
    const follow = () => {
      const href = window.location.hash;
      if (!material || !citationTargetFromHref(href) || followedSource.current === href) return;
      followedSource.current = href;
      void navigateCitation(href);
    };
    follow();
    window.addEventListener('hashchange', follow);
    return () => window.removeEventListener('hashchange', follow);
  }, [material, navigateCitation]);

  const pendingSemanticJumpRef = useRef<{
    locator: number;
    color: AnnotationColor;
    quote?: string;
    materialId?: string;
    ts: number;
  } | null>(null);

  useEffect(() => {
    const onSemanticJump = (event: Event) => {
      const detail = (event as CustomEvent<ReadingSemanticJumpDetail>).detail;
      if (!detail || !Number.isFinite(detail.locator) || detail.locator < 1) return;
      pendingSemanticJumpRef.current = {
        locator: detail.locator,
        color: detail.color,
        quote: detail.quote,
        materialId: detail.materialId,
        ts: Date.now(),
      };
    };
    window.addEventListener(READING_SEMANTIC_JUMP_EVENT, onSemanticJump);
    return () =>
      window.removeEventListener(READING_SEMANTIC_JUMP_EVENT, onSemanticJump);
  }, []);

  useEffect(() => {
    if (!externalJump) return;
    // Wait for the material: `requestJump` labels the jump with the *current*
    // material id, and `materialJump` drops any jump whose label does not match.
    // Running before the material arrives labelled the jump with null, so the
    // viewer was handed `null` and the book never moved.
    if (!material) return;
    if (externalJumpNonceRef.current === externalJump.nonce) return;
    externalJumpNonceRef.current = externalJump.nonce;
    const semanticHint = pendingSemanticJumpRef.current;
    const matchedSemantic =
      semanticHint &&
      semanticHint.locator === externalJump.locator &&
      Date.now() - semanticHint.ts < 3000 &&
      (!semanticHint.materialId || semanticHint.materialId === material.material_id)
        ? semanticHint
        : null;
    if (matchedSemantic) {
      pendingSemanticJumpRef.current = null;
    }
    const enrichedJump: Omit<JumpRequest, "nonce"> = {
      ...externalJump,
      ...(matchedSemantic
        ? {
            flashColor: externalJump.flashColor ?? matchedSemantic.color,
            pulse: externalJump.pulse ?? true,
            quote: externalJump.quote ?? matchedSemantic.quote,
          }
        : {}),
    };
    const targetPane =
      splitModeRef.current !== "single" && material.has_raw_view
        ? lastActivePaneRef.current
        : "primary";
    if (targetPane === "primary") {
      explicitJumpRef.current = true;
      explicitJumpMaterialRef.current = material?.material_id ?? null;
      rememberExplicitLocation(enrichedJump.locator);
      // The viewer only renders pages around `currentLocator`, so jumping without
      // moving it leaves the target page unrendered — the scroll then has nothing
      // to land on and the book stays on the cover. The reset effect that used to
      // set this is skipped for explicit targets, so do it here.
      setCurrentLocator(enrichedJump.locator);
      // The explicit target is the only page allowed to clear the pending jump:
      // the freshly mounted document will first report page 1, and saving that
      // would overwrite the position the learner had before they clicked.
      pendingTargetRef.current = enrichedJump.locator;
    }
    if (enrichedJump.quote) {
      setActiveQuoteHighlight({
        materialId: material.material_id,
        locator: enrichedJump.locator,
        quote: enrichedJump.quote,
      });
    }
    requestJump(enrichedJump, material.material_id, targetPane);
  }, [externalJump, material, rememberExplicitLocation, requestJump]);

  useEffect(() => {
    headingLocatorRef.current = currentLocator;
  }, [currentLocator]);

  useEffect(() => {
    if (!headingJump) return;
    if (headingJumpNonceRef.current === headingJump.nonce) return;
    headingJumpNonceRef.current = headingJump.nonce;
    const targetPane =
      splitModeRef.current !== "single" && material?.has_raw_view
        ? lastActivePaneRef.current
        : "primary";
    const targetLocator = headingJump.locator ?? headingLocatorRef.current;
    if (targetPane === "primary") {
      rememberExplicitLocation(targetLocator);
    }
    if (material?.has_raw_view && headingJump.locator && headingJump.locator >= 1) {
      if (targetPane === "primary") {
        explicitJumpRef.current = true;
        explicitJumpMaterialRef.current = material.material_id;
        setCurrentLocator(headingJump.locator);
        pendingTargetRef.current = headingJump.locator;
      }
      requestJump({ locator: headingJump.locator }, material.material_id, targetPane);
    }
  }, [headingJump, material?.has_raw_view, material?.material_id, rememberExplicitLocation, requestJump]);

  useEffect(() => {
    const onAsk = (event: Event) => {
      const detail = (
        event as CustomEvent<{
          quote?: string;
          locator?: number;
          videoTask?: string;
          attachments?: unknown[];
        }>
      ).detail;
      if (!detail || detail.videoTask) return;
      const hasSnipOrSelection = Boolean(
        detail.attachments?.length ||
          (typeof detail.quote === "string" && detail.quote.trim().length > 0) ||
          (typeof detail.locator === "number" && detail.locator >= 1),
      );
      if (!hasSnipOrSelection) return;
      protectedAskTurnRef.current = {
        active: true,
        materialId: material?.material_id ?? null,
      };
    };
    const onSubmitted = () => {
      protectedAskTurnRef.current = {
        active: true,
        materialId: material?.material_id ?? null,
      };
    };
    const onCleared = () => {
      protectedAskTurnRef.current = {
        active: false,
        materialId: material?.material_id ?? null,
      };
    };
    window.addEventListener(READER_ASK_EVENT, onAsk);
    window.addEventListener("dt:reader-ask-submitted", onSubmitted);
    window.addEventListener("dt:reader-ask-cleared", onCleared);
    return () => {
      window.removeEventListener(READER_ASK_EVENT, onAsk);
      window.removeEventListener("dt:reader-ask-submitted", onSubmitted);
      window.removeEventListener("dt:reader-ask-cleared", onCleared);
    };
  }, [material?.material_id]);

  useEffect(() => {
    const onReaderAction = (event: Event) => {
      const detail = (event as CustomEvent<ReaderActionPayload>).detail;
      if (!detail || !material) return;
      // Ignore actions aimed at a document that is no longer open — a stale
      // event replayed from an earlier turn must not move the current view.
      if (detail.material_id && detail.material_id !== material.material_id)
        return;

      if (detail.reader_action === "annotate" && detail.annotation) {
        const incoming = detail.annotation as unknown as AnnotationItem;
        if (incoming.annotation_id) {
          mergeMark(incoming);
        }
      }
      const hasOpenSnipBar =
        typeof document !== "undefined" &&
        Boolean(document.querySelector('[data-snip-action-bar="true"]'));
      const isProtectedTurn =
        protectedAskTurnRef.current.active &&
        (protectedAskTurnRef.current.materialId === null ||
          protectedAskTurnRef.current.materialId === material.material_id);
      if (
        !autoJump ||
        isProtectedTurn ||
        snipModeRef.current ||
        selectionRef.current !== null ||
        hasOpenSnipBar
      ) {
        return;
      }
      if (detail.reader_action !== "goto") return;
      const locator = Number(detail.locator ?? 0);
      if (locator >= 1) {
        const targetPane =
          splitModeRef.current !== "single" && material.has_raw_view
            ? lastActivePaneRef.current
            : "primary";
        if (targetPane === "primary") {
          rememberExplicitLocation(locator);
          pendingTargetRef.current = locator;
        }
        requestJump(
          { locator, quote: detail.quote || undefined },
          material.material_id,
          targetPane,
        );
      }
    };
    window.addEventListener(READER_ACTION_EVENT, onReaderAction);
    return () =>
      window.removeEventListener(READER_ACTION_EVENT, onReaderAction);
  }, [material, autoJump, requestJump, mergeMark, rememberExplicitLocation]);

  /**
   * Follow the answer when the model did not move the reader itself.
   *
   * `reader_goto` is the intended path and gives a highlighted quote; this is
   * the safety net for the turns where the model cites `[p.5]` in prose and
   * simply never calls it. Without it the reader sits on page 1 next to an
   * answer about page 5, which reads as broken no matter whose fault it is.
   *
   * Deliberately the FIRST citation of the LAST answer, and only when auto-jump
   * is on: it is the same promise the toggle makes — the view follows what the
   * assistant is talking about.
   */
  useEffect(() => {
    let timer: number | undefined;
    const onTurnEnd = (event: Event) => {
      window.clearTimeout(timer);
      const moved = (event as CustomEvent<{ moved?: boolean }>).detail?.moved;
      const isProtectedTurn =
        protectedAskTurnRef.current.active &&
        (protectedAskTurnRef.current.materialId === null ||
          protectedAskTurnRef.current.materialId === material?.material_id);
      protectedAskTurnRef.current.active = false;
      const hasOpenSnipBar =
        typeof document !== "undefined" &&
        Boolean(document.querySelector('[data-snip-action-bar="true"]'));
      if (
        moved ||
        !autoJump ||
        !material ||
        isProtectedTurn ||
        snipModeRef.current ||
        selectionRef.current !== null ||
        hasOpenSnipBar
      ) {
        return;
      }
      // One frame later: the final answer is still being committed to the DOM
      // as the turn closes.
      timer = window.setTimeout(() => {
        const snipBarNow =
          typeof document !== "undefined" &&
          Boolean(document.querySelector('[data-snip-action-bar="true"]'));
        if (
          snipModeRef.current ||
          selectionRef.current !== null ||
          snipBarNow ||
          protectedAskTurnRef.current.active
        ) {
          return;
        }
        const answers = document.querySelectorAll('[role="article"]');
        const last = answers[answers.length - 1];
        const anchor = last?.querySelector<HTMLAnchorElement>(
          'a[href^="#dt-locator-"], a[href^="#dt-material-"]',
        );
        void navigateCitation(anchor?.getAttribute("href"), {
          recordReturn: true,
        });
      }, 120);
    };
    window.addEventListener(READER_TURN_END_EVENT, onTurnEnd);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener(READER_TURN_END_EVENT, onTurnEnd);
    };
  }, [autoJump, material, navigateCitation]);

  /**
   * Citation clicks in assistant prose, intercepted in the CAPTURE phase.
   *
   * It has to be capture, and it has to be here. The shared Markdown renderer
   * calls `preventDefault()` on *every* `#`-prefixed link before looking for an
   * element with that id (RichMarkdownRenderer's hash-link branch), and the chat
   * page's own delegated handler bails on `event.defaultPrevented`. A citation
   * would therefore be swallowed in the bubble phase and do nothing at all.
   * Capture runs before React dispatches any of that, and `stopPropagation`
   * keeps the renderer's hash handling from firing afterwards.
   */
  useEffect(() => {
    const onClick = (event: MouseEvent) => {
      // Leave modified clicks to the browser — a user opening a citation in a
      // new tab is asking for the link, not for the reader to move.
      if (event.button !== 0) return;
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)
        return;
      const element = event.target as HTMLElement | null;
      const anchor = element?.closest?.("a[href]") as HTMLAnchorElement | null;
      const citation = citationTargetFromHref(anchor?.getAttribute("href"));
      if (!citation) return;
      event.preventDefault();
      event.stopPropagation();
      void navigateCitation(anchor?.getAttribute("href"), {
        recordReturn: true,
      });
    };
    document.addEventListener("click", onClick, true);
    return () => document.removeEventListener("click", onClick, true);
  }, [navigateCitation]);

  // -- annotations ---------------------------------------------------------

  const commitSelection = useCallback(
    (
      kind: "highlight" | "underline" | "note" | "citation",
      color: AnnotationColor,
      note = "",
    ) => {
      if (!selection || !material) return;
      if (kind === "highlight") {
        setLockedColor(color);
        browserStorage.writeRaw("local", "dt.reader.lockedColor", color);
      }
      persistSelectionMark(selection, kind, color, note);
      clearSelection();
      window.getSelection()?.removeAllRanges();
    },
    [selection, material, persistSelectionMark, clearSelection],
  );

  // R83 B3: 1-click Highlight -> FSRS Flashcard directly from AnnotationPopover.
  // Saves the highlight and closes the popover immediately so reading is never
  // blocked while the recall card is distilled in the background.
  const makeFlashcardFromSelection = useCallback(
    (color: AnnotationColor) => {
      if (!selection || !material) return;
      const target = selection;
      const quote = (target.text || target.quote || "").trim();
      if (quote.length < 4) return;
      setLockedColor(color);
      browserStorage.writeRaw("local", "dt.reader.lockedColor", color);
      void persistSelectionMark(target, "highlight", color, "", { showSavedBar: false });
      clearSelection();
      window.getSelection()?.removeAllRanges();

      const longPassage = quote.length > 280;
      setFlashcardBanner({
        status: "saving",
        locator: target.locator,
        longPassage,
      });
      void import("@/lib/closed-loop-api")
        .then(({ convertAnnotationToCard }) =>
          convertAnnotationToCard({
            quote,
            note: "",
            material_id: material.material_id,
            material_title: material.title || material.filename,
            locator: target.locator,
            language: i18n.language || "zh",
          }),
        )
        .then((res) => {
          const preview =
            res?.question ||
            res?.blindspot_tag ||
            quote.slice(0, 72);
          setFlashcardBanner({
            status: "saved",
            locator: target.locator,
            preview,
            longPassage,
          });
        })
        .catch((err) => {
          setFlashcardBanner({
            status: "error",
            locator: target.locator,
            error:
              err instanceof Error
                ? err.message
                : t("Failed to generate flashcard."),
          });
        });
    },
    [selection, material, persistSelectionMark, clearSelection, i18n.language, t],
  );

  // The text a question about the selection carries: the reading text where
  // the view could tell it apart from the page furniture (margin line
  // numbers), the raw selection otherwise. Marks keep the raw text, which is
  // what re-anchors them on the page.
  const selectionText = selection ? selection.text || selection.quote : "";

  const quickFollowUpSelection = useCallback(
    (prompt: string) => {
      if (!selection || !material) return;
      const cleanPrompt = prompt.trim();
      if (!cleanPrompt) return;
      const anchorId = createAmberAnchorId();
      const rects = selection.rects ?? [];
      if (rects.length > 0) {
        saveAmberAnchor({
          anchorId,
          materialId: material.material_id,
          locator: selection.locator,
          rects,
          quote: selectionText,
          question: cleanPrompt,
          source: "text",
          createdAt: Date.now(),
        });
      }
      dispatchReadingFastFollowUp({
        question: cleanPrompt,
        quote: selectionText,
        locator: selection.locator,
        rects,
        source: "text",
        anchorId: rects.length > 0 ? anchorId : undefined,
      });
      clearSelection();
      window.getSelection()?.removeAllRanges();
    },
    [selection, selectionText, material, clearSelection],
  );

  useEffect(() => {
    const onFocusAnchor = (event: Event) => {
      const detail = (
        event as CustomEvent<{ anchor?: AmberAnchorItem; skipReaderJump?: boolean }>
      ).detail;
      if (detail?.skipReaderJump) return;
      const target = detail?.anchor;
      if (!target || !material || target.materialId !== material.material_id) return;
      if (target.locator < 1 || target.locator > material.unit_count) return;
      const firstRect = target.rects?.[0];
      requestJump({
        locator: target.locator,
        quote: target.quote || undefined,
        ...(firstRect
          ? {
              bbox: [
                firstRect[0] * 1000,
                firstRect[1] * 1000,
                firstRect[2] * 1000,
                firstRect[3] * 1000,
              ],
              bboxSpace: "normalised" as const,
              preferBbox: true,
              scrollAlign: "upper_third" as const,
            }
          : {}),
      });
    };
    window.addEventListener(READER_FOCUS_AMBER_ANCHOR_EVENT, onFocusAnchor);
    return () => window.removeEventListener(READER_FOCUS_AMBER_ANCHOR_EVENT, onFocusAnchor);
  }, [material, requestJump]);

  const askAboutSelection = useCallback(
    (prompt?: string, breakdown = false) => {
      if (!selection || !material) return;
      const accepted = window.dispatchEvent(
        new CustomEvent(READER_ASK_EVENT, {
          cancelable: breakdown,
          detail: {
            ...(breakdown ? { breakdown } : {}),
            quote: selectionText,
            locator: selection.locator,
            unit: material.unit,
            ...(prompt ? { prompt } : {}),
          },
        }),
      );
      if (!accepted) return;
      clearSelection();
      window.getSelection()?.removeAllRanges();
    },
    [selection, selectionText, material, clearSelection],
  );

  const askWithLens = useCallback(
    (lensId: CognitiveLensId) => {
      if (!selection || !material) return;
      const descriptor = COGNITIVE_LENS_DESCRIPTORS[lensId];
      window.dispatchEvent(
        new CustomEvent(READER_ASK_EVENT, {
          detail: {
            quote: selectionText,
            locator: selection.locator,
            unit: material.unit,
            prompt: t(descriptor.promptKey),
            pedagogyTurn: {
              cognitive_lens: lensId,
              lens_selection_excerpt: selectionText.slice(0, 1200),
            },
          },
        }),
      );
      clearSelection();
      window.getSelection()?.removeAllRanges();
    },
    [selection, selectionText, material, clearSelection, t],
  );

  // Inside a workspace the selection's AI actions sit on the popover, next to
  // the text they act on. Explain, translate and guide are messages in the
  // reading conversation (see reading-passage-prompts); an installed
  // extension's own selection actions follow them and answer as cards.
  const readingActions = useReadingActions();
  const aiActions = useMemo<PopoverAiAction[] | undefined>(() => {
    if (!readingActions || readingActions.ageMode !== "default") return undefined;
    if (!selection || !material) return undefined;
    const target = { locator: selection.locator, selection: selectionText };
    const prompts = passagePrompts(selectionText, i18n.language, t).map(
      (prompt): PopoverAiAction => ({
        key: prompt.key,
        label: prompt.label,
        title: prompt.message,
        onClick: () => askAboutSelection(prompt.message),
      }),
    );
    if (expectedMaterialId === material.material_id && !breakdownBusy) {
      const message = t("problemBreakdown.selectedPrompt");
      prompts.unshift({
        key: "breakdown",
        label: t("problemBreakdown.action"),
        title: message,
        onClick: () => askAboutSelection(message, true),
      });
    }
    const extensions = readingActions.actions
      .filter((entry) => entry.needsSelection)
      .map(
        (entry: ReadingActionEntry): PopoverAiAction => ({
          key: entry.key,
          label: entry.label,
          title: entry.label,
          onClick: () => {
            void readingActions.run(entry, target);
            clearSelection();
            window.getSelection()?.removeAllRanges();
          },
        }),
      );
    const formulaSelected = looksLikeMathFormula(selectionText);
    const mathLabVisible =
      formulaSelected &&
      isSurfaceVisible("math_lab", {
        uiSurfacePreset: effectiveUiPreset,
        context: {
          formulaSelected,
          materialKind: "general",
        },
      }) === "visible";
    const labAction: PopoverAiAction | null = mathLabVisible
      ? {
          key: "lab-explore-formula",
          label: t("lab.entry.exploreShort"),
          title: t("lab.entry.exploreFormula"),
          onClick: async () => {
            const mathPayload = await buildMathPayloadFromFormula(selectionText);
            openLabIntent({
              version: 1,
              mode: "math",
              displayTarget: "drawer",
              title: material.title,
              origin: {
                source: "reading_formula",
                materialId: material.material_id,
                materialTitle: material.title,
                locator: selection.locator,
              },
              rawLatexExpr: selectionText,
              mathPayload,
            });
            setPopoverOpen(false);
            clearSelection();
            window.getSelection()?.removeAllRanges();
          },
        }
      : null;
    const whiteboardAction: PopoverAiAction = {
      key: "whiteboard-custom-lecture",
      label: t("whiteboard.customLecture.launchShort", {
        defaultValue: "Whiteboard",
      }),
      title: t("whiteboard.customLecture.launchPdfTitle", {
        defaultValue: "Explain this passage on the interactive whiteboard",
      }),
      onClick: () => {
        const rawUnit = Number(selection.locator);
        const pageNumber = Number.isFinite(rawUnit) && rawUnit >= 1 ? Math.floor(rawUnit) : 1;
        dispatchOpenCustomLecture({
          request: {
            source_kind: "pdf_excerpt",
            question_text: selectionText,
            pdf_context: {
              material_id: material.material_id,
              page_number: pageNumber,
              excerpt_text: selectionText,
              quote_locator:
                typeof selection.locator === "string"
                  ? selection.locator
                  : JSON.stringify(selection.locator ?? ""),
              title: material.title,
            },
          },
        });
        setPopoverOpen(false);
        clearSelection();
        window.getSelection()?.removeAllRanges();
      },
    };
    // For prose, keep Explain and Translate one click away even beside the
    // lens selector. Formula selections keep the dedicated lab shortcut.
    return labAction
      ? [labAction, ...prompts, whiteboardAction, ...extensions]
      : [...prompts, whiteboardAction, ...extensions];
  }, [
    readingActions,
    breakdownBusy,
    expectedMaterialId,
    selection,
    selectionText,
    material,
    askAboutSelection,
    clearSelection,
    effectiveUiPreset,
    i18n.language,
    t,
  ]);

  // -- export --------------------------------------------------------------

  const runExport = useCallback(async () => {
    if (!material || exporting) return;
    setExporting(true);
    dismissError();
    try {
      const { blob, filename } = await fetchExport(material.material_id);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      // Revoke on the next frame: revoking synchronously can cancel the download
      // in some browsers before it has read the blob.
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      setError(error instanceof Error ? error.message : t("Export failed."));
    } finally {
      setExporting(false);
    }
  }, [material, exporting, t, dismissError, setError]);

  // -- render --------------------------------------------------------------

  const showAnnotations = annotationPanel ?? annotations.length > 0;
  const unitWord = material ? t(unitLabel(material.unit)) : "";
  const isEpub = material?.render_mode === "epub";
  const currentUnitTitle = isEpub
    ? material?.unit_refs.find((row) => row.locator === currentLocator)?.title
    : undefined;
  const epubProgress = epubPosition?.materialId === material?.material_id
    && epubPosition?.percentage != null
    ? Math.round(epubPosition.percentage * 100) : null;
  const activePaneLocator =
    splitMode !== "single" && material?.has_raw_view && lastActivePane === "secondary"
      ? secondaryLocator
      : currentLocator;
  const bookmarkedHere = bookmarks.some(
    (row) => row.locator === activePaneLocator,
  );
  const materialJump =
    material && jumpMaterialIdRef.current === material.material_id
      ? jump
      : null;
  const secondaryMaterialJump =
    material && secondaryJumpMaterialIdRef.current === material.material_id
      ? secondaryJump
      : null;
  const effectivePageLabels = useMemo(() => {
    if (material?.page_labels && material.page_labels.length > 0) {
      return material.page_labels;
    }
    if (detectedPageLabels && detectedPageLabels.materialId === material?.material_id) {
      return detectedPageLabels.labels;
    }
    return undefined;
  }, [detectedPageLabels, material?.material_id, material?.page_labels]);
  const logicalPageDisplay = useMemo(() => {
    if (!material || isEpub) return null;
    return formatLogicalPageDisplay(
      activePaneLocator,
      material.unit_count,
      effectivePageLabels,
    );
  }, [activePaneLocator, effectivePageLabels, isEpub, material]);

  const primaryLogicalDisplay = useMemo(() => {
    if (!material || isEpub) return null;
    return formatLogicalPageDisplay(
      currentLocator,
      material.unit_count,
      effectivePageLabels,
    );
  }, [currentLocator, effectivePageLabels, isEpub, material]);

  const secondaryLogicalDisplay = useMemo(() => {
    if (!material || isEpub) return null;
    return formatLogicalPageDisplay(
      secondaryLocator,
      material.unit_count,
      effectivePageLabels,
    );
  }, [effectivePageLabels, isEpub, material, secondaryLocator]);

  const beginPageJumpEdit = useCallback(() => {
    if (!material || isEpub) return;
    const initial =
      logicalPageDisplay?.logicalLabel ?? String(activePaneLocator);
    pageJumpInitialRef.current = initial;
    setPageJumpDraft(initial);
    setPageJumpInvalid(false);
    setPageJumpEditing(true);
    window.requestAnimationFrame(() => {
      pageJumpInputRef.current?.focus();
      pageJumpInputRef.current?.select();
    });
  }, [activePaneLocator, isEpub, logicalPageDisplay, material]);

  const commitPageJump = useCallback(() => {
    if (!material) {
      setPageJumpEditing(false);
      return;
    }
    const resolved = resolvePageJumpInput(
      pageJumpDraft,
      material.unit_count,
      effectivePageLabels,
    );
    if (resolved === null) {
      setPageJumpInvalid(true);
      return;
    }
    const targetPane =
      splitModeRef.current !== "single" && material.has_raw_view
        ? lastActivePaneRef.current
        : "primary";
    if (targetPane === "primary") {
      rememberExplicitLocation(resolved);
      pendingTargetRef.current = resolved;
    }
    requestJump({ locator: resolved }, material.material_id, targetPane);
    setPageJumpInvalid(false);
    setPageJumpEditing(false);
  }, [
    effectivePageLabels,
    material,
    pageJumpDraft,
    rememberExplicitLocation,
    requestJump,
  ]);

  // Inside a workspace these go to the top bar's ⋯, next to the collection's
  // and the conversation's actions; standing alone, the pane keeps its own.
  const hasHistory = locationHistory.entries.length > 0;
  const hosted = Boolean(headSlot);
  const [recognitionSlot, setRecognitionSlot] = useState<HTMLSpanElement | null>(null);
  const [quizSlot, setQuizSlot] = useState<HTMLSpanElement | null>(null);
  const onToggleBookmarkRef = useRef(onToggleBookmark);
  onToggleBookmarkRef.current = onToggleBookmark;
  const hasBookmarkAction = Boolean(onToggleBookmark);
  const menuItems = useMemo<WorkspaceMenuItem[] | null>(() => {
    if (!material) return null;
    const items: WorkspaceMenuItem[] = [];
    if (hosted && hasBookmarkAction) {
      items.push({
        key: "bookmark",
        icon: bookmarkedHere ? BookmarkCheck : Bookmark,
        label: bookmarkedHere
          ? t("Remove the bookmark on this {{unit}}", {
              unit: unitWord.toLocaleLowerCase(),
            })
          : t("Bookmark this {{unit}}", {
              unit: unitWord.toLocaleLowerCase(),
            }),
        active: bookmarkedHere,
        onSelect: () => onToggleBookmarkRef.current?.(activePaneLocator),
      });
    }
    if (hasHistory) {
      if (hosted) {
        items.push({
          key: "back",
          icon: ArrowLeft,
          label: t("Back"),
          disabled: locationHistory.index <= 0,
          onSelect: () => stepHistory(-1),
        });
      }
      items.push({
        key: "history",
        icon: History,
        label: t("History"),
        onSelect: () => setShowHistory(true),
      });
      // The header's Forward button is desktop-only; on a phone (or when hosted)
      // the menu is where a learner comes back to it after following a citation.
      items.push({
        key: "forward",
        icon: ArrowRight,
        label: t("Forward"),
        disabled:
          locationHistory.index < 0 ||
          locationHistory.index >= locationHistory.entries.length - 1,
        onSelect: () => stepHistory(1),
        mobileOnly: !hosted,
      });
    }
    if (hosted && material.has_raw_view) {
      items.push({
        key: "fit-mode",
        icon: cropMargins ? Minimize2 : Maximize2,
        label: cropMargins ? t("Fit page") : t("Fit text"),
        active: cropMargins,
        onSelect: togglePdfZoom,
      });
      items.push({
        key: "pdf-theme",
        icon: SunMoon,
        label: studioCopy(
          pdfTheme === "sepia"
            ? "pdf_theme_sepia"
            : pdfTheme === "night"
              ? "pdf_theme_night"
              : "pdf_theme_auto",
        ),
        active: pdfTheme !== "auto",
        onSelect: cyclePdfTheme,
      });
      items.push({
        key: "locked-highlight",
        icon: Highlighter,
        label: studioCopy(
          lockedHighlight ? "locked_highlight_on" : "locked_highlight_off",
        ),
        active: lockedHighlight,
        onSelect: toggleLockedHighlight,
      });
      items.push({
        key: "hide-pdf-annotations",
        icon: hideEmbeddedAnnotations ? EyeOff : Eye,
        label: hideEmbeddedAnnotations
          ? t("reader.showEmbeddedAnnotations")
          : t("reader.hideEmbeddedAnnotations"),
        active: hideEmbeddedAnnotations,
        onSelect: toggleHideEmbeddedAnnotations,
      });
    }
    items.push({
      key: "hover-peek",
      icon: hoverPeekEnabled ? Eye : EyeOff,
      label: t("wp07.reader.hoverPeek"),
      hint: hoverPeekEnabled
        ? t("wp07.reader.hoverPeekOn")
        : t("wp07.reader.hoverPeekOff"),
      active: hoverPeekEnabled,
      onSelect: toggleHoverPeek,
    });
    items.push({
      key: "follow",
      icon: Crosshair,
      label: t("Follow the assistant"),
      hint: autoJump
        ? t("Auto-jump on — the view follows what the assistant reads")
        : t("Auto-jump off — the assistant will not move your view"),
      active: autoJump,
      onSelect: toggleAutoJump,
    });
    if (ownAnnotationList) {
      items.push({
        key: "annotations",
        icon: showAnnotations ? PanelRightClose : PanelRightOpen,
        label: t("Annotations"),
        active: showAnnotations,
        onSelect: () => setAnnotationPanel(!showAnnotations),
      });
    }
    items.push({
      key: "parse-compare",
      icon: Columns2,
      label: t("Original page vs parsed text"),
      active: showParseCompare,
      onSelect: () => setShowParseCompare((open) => !open),
    });
    items.push({
      key: "export",
      icon: exporting ? Loader2 : Download,
      label: t("Export annotated file"),
      spinning: exporting,
      disabled: exporting,
      onSelect: () => void runExport(),
    });
    return items;
  }, [
    activePaneLocator,
    autoJump,
    bookmarkedHere,
    cropMargins,
    cyclePdfTheme,
    exporting,
    hasBookmarkAction,
    hasHistory,
    hideEmbeddedAnnotations,
    hosted,
    hoverPeekEnabled,
    locationHistory,
    lockedHighlight,
    material,
    ownAnnotationList,
    pdfTheme,
    runExport,
    showAnnotations,
    showParseCompare,
    stepHistory,
    studioCopy,
    t,
    toggleAutoJump,
    toggleHideEmbeddedAnnotations,
    toggleHoverPeek,
    toggleLockedHighlight,
    togglePdfZoom,
    unitWord,
  ]);
  const handleJumpSettled = useCallback((settledNonce: number) => {
    setJump((cur) => (cur?.nonce === settledNonce ? null : cur));
  }, []);
  const handleSecondaryJumpSettled = useCallback((settledNonce: number) => {
    setSecondaryJump((cur) => (cur?.nonce === settledNonce ? null : cur));
  }, []);
  const handleExitSnipMode = useCallback(() => {
    setSnipMode(false);
  }, []);
  const handleSaveAreaExcerpt = useCallback(
    (info: {
      locator: number;
      rects: NormalisedRect[];
      bbox: [number, number, number, number];
    }) =>
      persistSelectionMark(
        {
          locator: info.locator,
          quote: `[p.${info.locator}]`,
          rects: info.rects,
          anchor: { x: 0, y: 0 },
        },
        "highlight",
        lockedColor,
      ),
    [lockedColor, persistSelectionMark],
  );

  const menuHosted = useWorkspaceMenuSection("material", menuItems);

  // Strict single-banner arbiter: at most 1 continuous strip above and 1 below
  // the reading canvas so the text viewport is never squeezed by stacked chrome.
  const hasVisionOcrCandidate = Boolean(
    material?.render_mode === "pdf" &&
      material.has_raw_view &&
      (material.needs_vision_ocr_pages?.includes(currentLocator) ||
        material.scan_empty_pages?.includes(currentLocator) ||
        ((material.extractor === "pymupdf+scan_pending" ||
          material.extractor === "pdfbackend+scan_pending") &&
          !material.scan_empty_pages?.length)),
  );
  const hasCitationReturnCandidate = Boolean(
    material &&
      citationReturnOrigin &&
      citationReturnOrigin.materialId === material.material_id,
  );
  const canBreakDown = Boolean(
    material && material.material_id === expectedMaterialId && readingActions?.ageMode === "default",
  );
  const showBreakdown = canBreakDown && (
    breakdownChoice?.id === expectedMaterialId ? breakdownChoice?.open : breakdownRequested
  );
  const hasSampleTourCandidate = Boolean(
    material && isSampleMaterial && !sampleTourDismissed && !sampleReachedEnd,
  );
  const hasQuoteHighlightCandidate = Boolean(
    material &&
      !material.has_raw_view &&
      material.render_mode !== "epub" &&
      activeQuoteHighlight &&
      activeQuoteHighlight.materialId === material.material_id &&
      activeQuoteHighlight.locator === currentLocator,
  );
  const activeTopBanner:
    | "search"
    | "notice"
    | "citationReturn"
    | "visionOcr"
    | "breakdown"
    | "sampleTour"
    | "quoteHighlight"
    | null =
    material && searchOpen
      ? "search"
      : notice
        ? "notice"
        : hasCitationReturnCandidate
          ? "citationReturn"
          : !hosted && hasVisionOcrCandidate
            ? "visionOcr"
            : showBreakdown
              ? "breakdown"
              : hasSampleTourCandidate
                ? "sampleTour"
                : hasQuoteHighlightCandidate
                  ? "quoteHighlight"
                  : null;
  const hasMarkActionCandidate = Boolean(
    markAction && markAction.materialId === material?.material_id,
  );
  const activeBottomBanner: "markAction" | "flashcard" | "sampleFinish" | null =
    hasMarkActionCandidate
      ? "markAction"
      : flashcardBanner
        ? "flashcard"
        : material && isSampleMaterial && sampleReachedEnd && !sampleFinishDismissed
          ? "sampleFinish"
          : null;
  const activePaneLabel =
    splitMode !== "single" && material?.has_raw_view
      ? lastActivePane === "secondary"
        ? t("reader.paneBLabel")
        : t("reader.paneALabel")
      : null;

  return (
    <div ref={paneRef} className="dt-reader-pane relative flex h-full min-h-0 min-w-0 flex-col bg-[var(--background)]">
      <ReaderHead slot={headSlot}>
        {/* Under the workspace's bar the document is a crumb of that bar
            (it switches between the collection's files), so the head only
            brings its place, history and bookmark. */}
        {!headSlot && (
          <>
            <FileText
              size={14}
              className="hidden shrink-0 text-[var(--muted-foreground)] md:block"
            />
            {/* The title, not the filename. A material saved from the web is
                stored under its content hash, so this line read
                "65228f9f372d6e9b.md" for every page the learner opened — the one
                place in the reader that names what they are reading, spelling it
                as a checksum. The filename is worth keeping for uploads, where it
                is what the learner recognises, so it stays as the tooltip. */}
            <span
              className="min-w-0 flex-1 truncate text-[12.5px] font-medium text-[var(--foreground)]"
              title={material?.filename || material?.title}
            >
              {material?.title || material?.filename || t("Immersive reading")}
            </span>
          </>
        )}

        {/* Back and Forward stay in the bar because they are how a learner
            returns from a citation the assistant jumped to. Everything else
            that used to sit here — history, auto-jump, export, the notes
            panel — is a setting or a once-a-session action, and seven small
            grey icons beside the title read as noise. They live under ⋯.
            Below 768px the bar converges further (#916): back, title +
            chapter, bookmark, ⋯. Forward is a secondary command there and
            moves into the menu, and the file icon gives its width to the
            chapter indicator. */}
        {!headSlot && locationHistory.entries.length > 0 && (
          <>
            <HeaderButton
              icon={ArrowLeft}
              label={t("Back")}
              disabled={locationHistory.index <= 0}
              onClick={() => stepHistory(-1)}
            />
            <HeaderButton
              icon={ArrowRight}
              label={t("Forward")}
              disabled={
                locationHistory.index < 0 ||
                locationHistory.index >= locationHistory.entries.length - 1
              }
              className="hidden md:inline-flex"
              onClick={() => stepHistory(1)}
            />
          </>
        )}

        {material && (
          <>
            {/* The one place the reader's position is stated. Displays logical
                /PageLabels alongside physical page (e.g. "p.231 (245 / 525)") and
                turns into a direct logical/physical jump box on click. */}
            {positionUnsaved && (
              <Tooltip
                label={t(
                  "Progress on this page turn could not be saved locally; your previous position may load next time. Turning another page will retry.",
                )}
              >
                <span className="shrink-0 rounded px-1 py-[1px] text-[10.5px] font-medium text-[color-mix(in_srgb,var(--destructive,#d9534f)_85%,transparent)] ring-1 ring-inset ring-[color-mix(in_srgb,var(--destructive,#d9534f)_35%,transparent)]">
                  {t("Unsaved")}
                </span>
              </Tooltip>
            )}
            {isEpub ? (
              <span className="inline-flex min-w-0 max-w-[45%] shrink items-center truncate whitespace-nowrap px-1 text-[13px] tabular-nums text-[var(--muted-foreground)] md:max-w-none md:shrink-0">
                <span className="max-w-[180px] truncate">
                  {currentUnitTitle || material.title}
                </span>
                {epubProgress !== null && <span>{` · ${epubProgress}%`}</span>}
              </span>
            ) : pageJumpEditing ? (
              <form
                onSubmit={(event) => {
                  event.preventDefault();
                  commitPageJump();
                }}
                className="inline-flex shrink-0 items-center gap-1 px-1 text-[13px] tabular-nums text-[var(--muted-foreground)]"
              >
                <input
                  ref={pageJumpInputRef}
                  type="text"
                  data-testid="reader-page-jump-input"
                  aria-label={t("reader.jumpToPageInput")}
                  aria-invalid={pageJumpInvalid}
                  value={pageJumpDraft}
                  onChange={(event) => {
                    setPageJumpDraft(event.target.value);
                    if (pageJumpInvalid) setPageJumpInvalid(false);
                  }}
                  onBlur={() => {
                    const trimmed = pageJumpDraft.trim();
                    if (
                      trimmed &&
                      trimmed !== pageJumpInitialRef.current.trim() &&
                      resolvePageJumpInput(
                        trimmed,
                        material.unit_count,
                        effectivePageLabels,
                      ) !== null
                    ) {
                      commitPageJump();
                      return;
                    }
                    setPageJumpEditing(false);
                    setPageJumpInvalid(false);
                  }}
                  onKeyDown={(event) => {
                    if (event.key === "Escape") {
                      event.preventDefault();
                      setPageJumpEditing(false);
                      setPageJumpInvalid(false);
                    }
                  }}
                  placeholder={t("reader.jumpToPagePlaceholder")}
                  className={`h-6 w-20 rounded-md border bg-[var(--background)] px-1.5 text-xs tabular-nums text-[var(--foreground)] outline-none focus:ring-1 ${
                    pageJumpInvalid
                      ? "border-[var(--destructive)] focus:ring-[var(--destructive)]"
                      : "border-[var(--primary)] focus:ring-[var(--primary)]"
                  }`}
                />
                <span
                  className={`dt-caption ${
                    pageJumpInvalid
                      ? "font-medium text-[var(--destructive)]"
                      : "text-[var(--muted-foreground)]"
                  }`}
                >
                  {pageJumpInvalid ? `1–${material.unit_count}` : `/ ${material.unit_count}`}
                </span>
              </form>
            ) : (
              <Tooltip label={t("reader.jumpToPageHint")}>
                <button
                  type="button"
                  data-testid="reader-page-indicator"
                  data-logical-page={logicalPageDisplay?.logicalLabel ?? ""}
                  data-physical-page={activePaneLocator}
                  onClick={beginPageJumpEdit}
                  className="inline-flex min-w-0 max-w-[45%] shrink items-center gap-1 truncate whitespace-nowrap rounded-md px-1 py-0.5 text-[13px] tabular-nums text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--foreground)] md:max-w-none md:shrink-0"
                >
                  {splitMode !== "single" && material.has_raw_view ? (
                    <span className="shrink-0 rounded bg-[color-mix(in_srgb,var(--primary)_14%,transparent)] px-1 text-xs font-semibold text-[var(--primary)]">
                      {lastActivePane === "secondary" ? "B" : "A"}
                    </span>
                  ) : null}
                  {logicalPageDisplay?.logicalLabel
                    ? logicalPageDisplay.display
                    : t("{{unit}} {{n}} / {{total}}", {
                        unit: unitWord,
                        n: activePaneLocator,
                        total: material.unit_count,
                      })}
                </button>
              </Tooltip>
            )}
            {!headSlot && onToggleBookmark && (
              <HeaderButton
                icon={bookmarkedHere ? BookmarkCheck : Bookmark}
                label={
                  bookmarkedHere
                    ? t("Remove the bookmark on this {{unit}}", {
                        unit: unitWord.toLocaleLowerCase(),
                      })
                    : t("Bookmark this {{unit}}", {
                        unit: unitWord.toLocaleLowerCase(),
                      })
                }
                active={bookmarkedHere}
                onClick={() => onToggleBookmark(activePaneLocator)}
              />
            )}
            {canBreakDown && !showBreakdown && (
              <Tooltip label={t("problemBreakdown.document")}>
                <button
                  type="button"
                  data-testid="reader-breakdown-toggle"
                  className="inline-flex min-h-8 shrink-0 items-center rounded-lg border border-primary/25 bg-primary/5 px-2.5 text-xs font-medium text-primary hover:bg-primary/10"
                  onClick={() => {
                    if (searchOpen) toggleSearchOpen();
                    setBreakdownChoice({ id: material.material_id, open: true });
                  }}
                >
                  {t("problemBreakdown.action")}
                </button>
              </Tooltip>
            )}
            <HeaderButton
              icon={Search}
              testId="reader-search-toggle"
              label={t("Search in document (Ctrl+F)")}
              active={searchOpen}
              onClick={toggleSearchOpen}
            />
            {material.has_raw_view && (
              <>
                <ReaderDisplayPopover
                  zoomScale={activePaneZoomScale}
                  onZoomIn={() =>
                    updateActivePaneZoomScale(stepPdfZoom(activePaneZoomScale, 1))
                  }
                  onZoomOut={() =>
                    updateActivePaneZoomScale(stepPdfZoom(activePaneZoomScale, -1))
                  }
                  onZoomReset={() => updateActivePaneZoomScale(1)}
                  cropMargins={cropMargins}
                  onToggleCropMargins={togglePdfZoom}
                  readerTheme={pdfTheme}
                  onSelectTheme={selectPdfTheme}
                  splitMode={splitMode}
                  onSelectSplitMode={selectSplitMode}
                  activePaneLabel={activePaneLabel}
                  hideEmbeddedAnnotations={hideEmbeddedAnnotations}
                  onToggleHideEmbeddedAnnotations={toggleHideEmbeddedAnnotations}
                  hoverPeekEnabled={hoverPeekEnabled}
                  onToggleHoverPeek={toggleHoverPeek}
                  lockedHighlight={lockedHighlight}
                  onToggleLockedHighlight={toggleLockedHighlight}
                />
                <HeaderButton
                  icon={splitMode === "horizontal" ? Rows2 : Columns2}
                  testId="reader-split-toggle"
                  label={t("reader.splitToggleTooltip")}
                  active={splitMode !== "single"}
                  className="hidden md:inline-flex"
                  onClick={cycleSplitMode}
                />
                <HeaderButton
                  icon={Scissors}
                  testId="pdf-area-snip-toggle"
                  buttonRef={snipButtonRef}
                  label={t("snip_area_mode", { defaultValue: "框选识题 (Alt+拖拽)" })}
                  active={snipMode}
                  className="hidden md:inline-flex"
                  onClick={() => setSnipMode((current) => !current)}
                />
                <FeatureSpotlight
                  id="reader_area_snip"
                  anchorRef={snipButtonRef}
                  enabled={false}
                  placement="bottom-end"
                  title={t("spotlight_snip_title", { defaultValue: "框选识题与答疑" })}
                  description={t("spotlight_snip_desc", {
                    defaultValue:
                      "按住 Alt + 鼠标拖拽，可框选 PDF 中任意公式或例题，直发导师追问或一键拆题入智能复习池。",
                  })}
                />
              </>
            )}
            {material && (
              <TextbookKcBridgeChip
                key={`${contentWorkspaceId}:${material.material_id}`}
                workspaceId={contentWorkspaceId}
                materialId={material.material_id}
                currentLocator={activePaneLocator}
                materialTitle={material.title || material.filename}
                onJumpToLocator={(locator) => requestJump({ locator })}
              />
            )}
            <span ref={setRecognitionSlot} className="inline-flex shrink-0" />
            <span ref={setQuizSlot} className="inline-flex shrink-0" />
            {!menuHosted && (
              <HeaderButton
                icon={MoreHorizontal}
                label={t("More")}
                active={showMoreTools}
                menu
                buttonRef={moreToolsButtonRef}
                onClick={() => {
                  setShowMoreTools(!showMoreTools);
                  if (!showMoreTools) setShowHistory(false);
                }}
              />
            )}
          </>
        )}
      </ReaderHead>

      {showMoreTools && material && !menuHosted && (
        <div
          ref={moreToolsMenuRef}
          role="menu"
          aria-label={t("More")}
          className={`absolute ${headSlot ? "top-2" : "top-11"} right-2 z-40 w-64 rounded-xl border border-[var(--border)] bg-[var(--background)] p-1.5 shadow-xl`}
        >
          {locationHistory.entries.length > 0 && (
            <MenuToolButton
              icon={History}
              label={t("History")}
              onClick={() => {
                setShowHistory(true);
                setShowMoreTools(false);
              }}
            />
          )}
          {locationHistory.entries.length > 0 && (
            <MenuToolButton
              icon={ArrowRight}
              label={t("Forward")}
              disabled={
                locationHistory.index < 0 ||
                locationHistory.index >= locationHistory.entries.length - 1
              }
              className="md:hidden"
              onClick={() => {
                stepHistory(1);
                setShowMoreTools(false);
              }}
            />
          )}
          <MenuToolButton
            icon={hoverPeekEnabled ? Eye : EyeOff}
            label={t("wp07.reader.hoverPeek")}
            hint={
              hoverPeekEnabled
                ? t("wp07.reader.hoverPeekOn")
                : t("wp07.reader.hoverPeekOff")
            }
            active={hoverPeekEnabled}
            onClick={toggleHoverPeek}
          />
          <MenuToolButton
            icon={Crosshair}
            label={t("Follow the assistant")}
            hint={
              autoJump
                ? t("Auto-jump on — the view follows what the assistant reads")
                : t("Auto-jump off — the assistant will not move your view")
            }
            active={autoJump}
            onClick={toggleAutoJump}
          />
          {material.has_raw_view && (
            <>
              <MenuToolButton
                icon={cropMargins ? Minimize2 : Maximize2}
                label={cropMargins ? t("Fit page") : t("Fit text")}
                active={cropMargins}
                onClick={() => {
                  togglePdfZoom();
                  setShowMoreTools(false);
                }}
              />
              <MenuToolButton
                icon={SunMoon}
                label={studioCopy(
                  pdfTheme === "sepia"
                    ? "pdf_theme_sepia"
                    : pdfTheme === "night"
                      ? "pdf_theme_night"
                      : "pdf_theme_auto",
                )}
                active={pdfTheme !== "auto"}
                onClick={() => {
                  cyclePdfTheme();
                  setShowMoreTools(false);
                }}
              />
              <MenuToolButton
                icon={Highlighter}
                label={studioCopy(
                  lockedHighlight
                    ? "locked_highlight_on"
                    : "locked_highlight_off",
                )}
                active={lockedHighlight}
                onClick={() => {
                  toggleLockedHighlight();
                  setShowMoreTools(false);
                }}
              />
              <MenuToolButton
                icon={hideEmbeddedAnnotations ? EyeOff : Eye}
                label={
                  hideEmbeddedAnnotations
                    ? t("reader.showEmbeddedAnnotations")
                    : t("reader.hideEmbeddedAnnotations")
                }
                active={hideEmbeddedAnnotations}
                onClick={() => {
                  toggleHideEmbeddedAnnotations();
                  setShowMoreTools(false);
                }}
              />
              <MenuToolButton
                icon={Scissors}
                label={t("snip_area_mode", { defaultValue: "框选识题 (Alt+拖拽)" })}
                active={snipMode}
                className="md:hidden"
                onClick={() => {
                  setSnipMode((current) => !current);
                  setShowMoreTools(false);
                }}
              />
            </>
          )}
          {ownAnnotationList && (
            <MenuToolButton
              icon={showAnnotations ? PanelRightClose : PanelRightOpen}
              label={t("Annotations")}
              active={showAnnotations}
              onClick={() => {
                setAnnotationPanel(!showAnnotations);
                setShowMoreTools(false);
              }}
            />
          )}
          <MenuToolButton
            icon={Columns2}
            label={t("Original page vs parsed text")}
            hint={t("Check a page against the text the parser produced")}
            active={showParseCompare}
            onClick={() => {
              setShowParseCompare((open) => !open);
              setShowMoreTools(false);
            }}
          />
          <div className="my-1 h-px bg-[var(--border)]" aria-hidden />
          <MenuToolButton
            icon={exporting ? Loader2 : Download}
            label={t("Export annotated file")}
            spinning={exporting}
            onClick={() => {
              void runExport();
              setShowMoreTools(false);
            }}
          />
        </div>
      )}

      {showHistory && locationHistory.entries.length > 0 && (
        <div
          ref={historyPanelRef}
          className={`absolute ${headSlot ? "top-2" : "top-11"} right-2 z-30 max-h-72 w-72 overflow-y-auto rounded-xl border border-[var(--border)] bg-[var(--background)] p-1.5 shadow-xl`}>
          {[...locationHistory.entries]
            .map((entry, index) => ({ entry, index }))
            .reverse()
            .map(({ entry, index }) => {
              const unavailable = unavailableMaterials.has(entry.materialId);
              return (
                <button
                  key={`${entry.materialId}:${entry.locator}:${index}`}
                  data-liquid-control="menu-item"
                  type="button"
                  aria-current={
                    index === locationHistory.index ? "location" : undefined
                  }
                  onClick={() => selectHistoryEntry(index)}
                  className={`flex w-full items-start gap-2 rounded-lg px-2.5 py-2 text-left transition hover:bg-[var(--muted)] ${
                    index === locationHistory.index
                      ? "bg-[color-mix(in_srgb,var(--primary)_10%,transparent)] text-[var(--primary)]"
                      : "text-[var(--foreground)]"
                  }`}
                >
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[11.5px] font-medium">
                      {entry.title}
                    </span>
                    <span className="block truncate font-mono text-[10px] text-[var(--muted-foreground)]">
                      {t("{{unit}} {{locator}}", {
                        unit: t(unitLabel(entry.source?.unit || "section")),
                        locator: entry.locator,
                      })}
                      {unavailable ? ` · ${t("Unavailable")}` : ""}
                    </span>
                  </span>
                </button>
              );
            })}
        </div>
      )}

      {activeTopBanner === "search" && material && (
        <div
          ref={searchBannerRef}
          className="relative z-10 min-w-0 shrink-0"
          data-reader-banner="top"
          onFocusCapture={syncSearchFocusedPane}
        >
          <ReaderSearchBar
            materialId={material.material_id}
            open={searchOpen}
            focusNonce={searchFocusNonce}
            activePaneLabel={activePaneLabel}
            onClose={closeSearch}
            onJumpToHit={handleSearchJumpToHit}
          />
        </div>
      )}

      {activeTopBanner === "notice" && notice && (
        <div
          role="alert"
          data-reader-banner="top"
          className="flex items-start gap-2 border-b border-[color-mix(in_srgb,var(--destructive)_25%,transparent)] bg-destructive/[0.06] px-3 py-2"
        >
          <p className="flex-1 text-[11.5px] leading-relaxed text-[var(--destructive)]">
            {notice}
          </p>
          <button
            type="button"
            onClick={dismissError}
            data-liquid-control="icon"
            className="text-[color-mix(in_srgb,var(--destructive)_70%,transparent)] transition hover:text-[var(--destructive)]"
            aria-label={t("Dismiss")}
          >
            <X size={12} />
          </button>
        </div>
      )}

      {material &&
        hasVisionOcrCandidate &&
        (activeTopBanner === "visionOcr" || (hosted && activeTopBanner === null)) && (
          <div data-reader-banner={!hosted ? "top" : undefined}>
            <PdfVisionOcrBanner
              triggerSlot={hosted ? recognitionSlot : undefined}
              materialId={material.material_id}
              locator={currentLocator}
              unitCount={material.unit_count}
              key={material.material_id}
              flaggedPages={Array.from(
                new Set([
                  currentLocator,
                  ...(material.needs_vision_ocr_pages ?? []),
                  ...(material.scan_empty_pages ?? []),
                ]),
              )}
              onConnectModel={() => setModelDialogOpen(true)}
              onEnableSnip={() => setSnipMode(true)}
              onApplied={() => {
                if (refreshMaterial) void refreshMaterial(material.material_id);
                else void openMaterial(material.material_id);
              }}
            />
          </div>
        )}

      {activeTopBanner === "breakdown" && material && (
        <QuestionBreakdownBar
          materialId={material.material_id}
          locator={activePaneLocator}
          unit={material.unit}
          streaming={breakdownBusy}
          snipping={snipMode}
          onToggleSnip={material.has_raw_view && !isEpub ? () => setSnipMode((value) => !value) : undefined}
          onClose={() => {
            setBreakdownChoice({ id: material.material_id, open: false });
            setSnipMode(false);
          }}
        />
      )}
      {activeTopBanner === "sampleTour" && material && (
        <div
          data-testid="sample-pack-reader-tour"
          data-reader-banner="top"
          className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--card)] px-3.5 py-1.5 text-[11.5px] text-[var(--foreground)]"
        >
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <span className="inline-flex shrink-0 items-center rounded-md bg-[var(--muted)] px-2 py-0.5 text-[10.5px] font-medium tabular-nums text-[var(--foreground)]">
              {t("sample_tour_reading_progress", {
                current: currentLocator,
                total: material.unit_count,
              })}
            </span>
            <span className="text-[var(--muted-foreground)]">
              {currentLocator <= 1
                ? t("sample_tour_page1_hint")
                : t("sample_tour_page2_hint")}
            </span>
          </div>
          <div className="flex shrink-0 flex-wrap items-center gap-1.5">
            {currentLocator >= 2 && (
              <button
                type="button"
                data-testid="sample-tour-snip-btn"
                onClick={() => {
                  setSnipMode(true);
                  setSampleSnipTried(true);
                }}
                className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-semibold transition ${
                  snipMode || sampleSnipTried
                    ? "bg-success text-primary-foreground hover:bg-success/90"
                    : "border border-primary/35 bg-[var(--card)] text-[var(--primary)] hover:bg-primary/10"
                }`}
              >
                {snipMode || sampleSnipTried ? (
                  <Check size={11} aria-hidden="true" />
                ) : (
                  <Scissors size={11} aria-hidden="true" />
                )}
                <span>
                  {snipMode
                    ? t("sample_tour_step1_active")
                    : t("sample_tour_step1_snip")}
                </span>
              </button>
            )}
            <button
              type="button"
              onClick={() => setSampleTourDismissed(true)}
              aria-label={t("Dismiss")}
              className="rounded p-1 text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
            >
              <X size={12} />
            </button>
          </div>
        </div>
      )}

      {material && activeTopBanner === null && readingActions?.ageMode !== "default" && (
        <ReadingExtensionBar
          materialId={material.material_id}
          locator={currentLocator}
          selectionLocator={selection?.locator}
          selection={selection?.quote}
          sessionId={sessionId}
          onError={setError}
        />
      )}

      {activeTopBanner === "citationReturn" &&
        material &&
        citationReturnOrigin &&
        citationReturnOrigin.materialId === material.material_id && (
          <div
            data-testid="reader-citation-return-bar"
            data-reader-banner="top"
            className="flex h-8 shrink-0 items-center gap-1.5 border-b border-[var(--border)] bg-[var(--card)] px-2.5 text-xs"
          >
            <button
              type="button"
              data-testid="reader-citation-return-btn"
              onClick={() => {
                const origin = citationReturnOrigin.locator;
                const returnPane = citationReturnOrigin.pane ?? "primary";
                if (returnPane === "primary") {
                  pendingTargetRef.current = origin;
                }
                requestJump({ locator: origin }, material.material_id, returnPane);
                setCitationReturnOrigin(null);
              }}
              className="flex min-w-0 flex-1 items-center gap-1.5 rounded-md px-1 py-0.5 text-left text-[var(--foreground)] transition-colors hover:bg-[var(--secondary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            >
              <ArrowLeft
                size={13}
                className="shrink-0 text-[var(--muted-foreground)]"
                aria-hidden="true"
              />
              <span className="truncate font-medium">
                {t("Return to source")} ·{" "}
                {t("Page {{page}}", { page: citationReturnOrigin.locator })}
              </span>
            </button>
            <button
              type="button"
              data-testid="reader-citation-return-dismiss"
              onClick={() => setCitationReturnOrigin(null)}
              aria-label={t("Dismiss")}
              className="flex size-6 shrink-0 items-center justify-center rounded-md text-[var(--muted-foreground)] transition-colors hover:bg-[var(--secondary)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            >
              <X size={12} aria-hidden="true" />
            </button>
          </div>
        )}

      {activeTopBanner === "quoteHighlight" &&
        material &&
        activeQuoteHighlight && (
          <div
            data-testid="reader-quote-highlight-bar"
            data-reader-banner="top"
            className="flex shrink-0 items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-[12.5px]"
          >
            <div className="min-w-0 flex-1 truncate">
              <span className="mr-2 font-medium text-[var(--muted-foreground)]">
                {t("phase1_ui.textbookBridge.quoteHighlightLabel")}
              </span>
              <span className="dt-citation-paper">
                <mark data-quote-highlight="true" className="dt-reader-flash px-1">
                  {activeQuoteHighlight.quote}
                </mark>
              </span>
            </div>
            <button
              type="button"
              onClick={() => setActiveQuoteHighlight(null)}
              aria-label={t("Dismiss")}
              className="flex size-6 shrink-0 items-center justify-center rounded-md text-[var(--muted-foreground)] transition-colors hover:bg-[var(--secondary)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            >
              <X size={12} aria-hidden="true" />
            </button>
          </div>
        )}

      <div className="relative flex min-h-0 flex-1">
        <div className="min-h-0 min-w-0 flex-1">
          {loadingMaterial || (!material && !(openFailedFor ?? notice)) ? (
            // The page is a white sheet at a fixed ratio; showing that sheet's
            // shape (and two sidebar lines) means the real page replaces it
            // without the column reflowing.
            <div className="flex h-full gap-4 p-6" data-reader-skeleton="true" aria-busy="true">
              <SkeletonBlock className="h-[62%] w-[64%]" rounded="rounded-lg" />
              <div className="hidden min-w-0 flex-1 space-y-2 md:block">
                <SkeletonBlock className="h-4 w-2/3" />
                <SkeletonBlock className="h-3 w-full" />
                <SkeletonBlock className="h-3 w-11/12" />
                <SkeletonBlock className="h-3 w-4/5" />
                <span className="sr-only">{t("Opening document…")}</span>
              </div>
            </div>
          ) : !material || (expectedMaterialId && openFailedFor === expectedMaterialId) ? (
            <div className="flex h-full flex-col items-center justify-center gap-1 px-6 text-center">
              <p className="text-[12.5px] text-[var(--muted-foreground)]">
                {t("This document could not be opened.")}
              </p>
              <button
                type="button"
                onClick={onClose}
                className="text-[11.5px] font-medium text-[var(--primary)] underline-offset-2 hover:underline"
                data-liquid-control="button"
              >
                {t("Back to the library")}
              </button>
            </div>
          ) : material.render_mode === "epub" ? (
            <EpubDocumentView
              key={material.material_id}
              materialId={material.material_id}
              unitCount={material.unit_count}
              unitRefs={material.unit_refs}
              annotations={annotations}
              jump={materialJump}
              highlightedAnnotationId={activeAnnotationId}
              onSelection={openSelection}
              onAnnotationClick={selectMark}
              onVisibleLocatorChange={handleVisibleLocator}
              onProgressChange={handleEpubProgress}
              onHeadingsChange={onHeadingsChange}
              headingJump={headingJump}
              onError={setError}
            />
          ) : material.has_raw_view ? (
            <div
              ref={splitContainerRef}
              data-testid="reader-pdf-viewport"
              data-split-mode={splitMode}
              data-active-pane={lastActivePane}
              className={`flex h-full min-h-0 min-w-0 ${
                splitMode === "horizontal" ? "flex-col" : "flex-row"
              }`}
            >
              <div
                data-testid="reader-split-pane-primary"
                data-split-pane="primary"
                data-pane-active={lastActivePane === "primary"}
                style={
                  splitMode === "single"
                    ? undefined
                    : { flexBasis: `${splitRatio * 100}%`, flexGrow: 0, flexShrink: 0 }
                }
                className={`relative min-h-0 min-w-0 ${
                  splitMode === "single"
                    ? "flex-1"
                    : lastActivePane === "primary"
                      ? "ring-1 ring-inset ring-[color-mix(in_srgb,var(--primary)_40%,transparent)]"
                      : ""
                }`}
              >
                <PdfDocumentView
                  key={material.material_id}
                  paneId="primary"
                  renderWindowRadius={splitMode === "single" ? 3 : 2}
                  splitPaneCount={splitMode === "single" ? 1 : 2}
                  materialId={material.material_id}
                  materialRevision={material.revision}
                  materialTitle={material.title || material.filename}
                  materialKind="general"
                  unitCount={material.unit_count}
                  annotations={annotations}
                  jump={materialJump}
                  onJumpSettled={handleJumpSettled}
                  highlightedAnnotationId={activeAnnotationId}
                  readerTheme={pdfTheme}
                  hideEmbeddedAnnotations={hideEmbeddedAnnotations}
                  cropMargins={cropMargins}
                  zoomScale={pdfZoomScale}
                  onZoomChange={updatePdfZoomScale}
                  resonantPage={resonantPage}
                  snipMode={snipMode}
                  lockedHighlight={lockedHighlight}
                  onExitSnipMode={handleExitSnipMode}
                  onSaveAreaExcerpt={handleSaveAreaExcerpt}
                  onSelection={openSelection}
                  onAnnotationClick={selectMark}
                  onVisibleLocatorChange={handleVisibleLocator}
                  hoverPeekEnabled={hoverPeekEnabled}
                  onPaneActivate={activatePrimaryPane}
                  onInternalLinkJump={handlePrimaryInternalLinkJump}
                  onPageLabelsDetected={handlePageLabelsDetected}
                />
                {splitMode !== "single" && (
                  <div
                    data-testid="split-pane-pill-primary"
                    onPointerDown={activatePrimaryPane}
                    className={`pointer-events-auto absolute bottom-2.5 right-3 z-20 inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium tabular-nums shadow-xs backdrop-blur-sm ${
                      lastActivePane === "primary"
                        ? "border-[color-mix(in_srgb,var(--primary)_45%,var(--border))] bg-[color-mix(in_srgb,var(--card)_92%,var(--primary)_8%)] text-[var(--primary)]"
                        : "border-[var(--border)] bg-[color-mix(in_srgb,var(--card)_88%,transparent)] text-[var(--muted-foreground)]"
                    }`}
                  >
                    <span>A</span>
                    <span>·</span>
                    <span>
                      {primaryLogicalDisplay?.logicalLabel
                        ? primaryLogicalDisplay.display
                        : `${currentLocator}/${material.unit_count}`}
                    </span>
                    <span>·</span>
                    <span>{Math.round(pdfZoomScale * 100)}%</span>
                  </div>
                )}
              </div>

              {splitMode !== "single" && (
                <>
                  <div
                    role="separator"
                    tabIndex={0}
                    data-testid="reader-split-divider"
                    aria-label={t("reader.splitDividerLabel")}
                    aria-orientation={splitMode === "vertical" ? "vertical" : "horizontal"}
                    aria-valuemin={25}
                    aria-valuemax={75}
                    aria-valuenow={Math.round(splitRatio * 100)}
                    onPointerDown={startSplitDividerDrag}
                    onDoubleClick={() => setSplitRatio(0.5)}
                    onKeyDown={(event) => {
                      const delta =
                        (splitMode === "vertical" && event.key === "ArrowLeft") ||
                        (splitMode === "horizontal" && event.key === "ArrowUp")
                          ? -0.05
                          : (splitMode === "vertical" && event.key === "ArrowRight") ||
                              (splitMode === "horizontal" && event.key === "ArrowDown")
                            ? 0.05
                            : 0;
                      if (delta !== 0) {
                        event.preventDefault();
                        setSplitRatio((prev) =>
                          Math.max(0.25, Math.min(0.75, prev + delta)),
                        );
                      }
                    }}
                    className={`group relative z-10 flex shrink-0 items-center justify-center bg-[var(--border)] transition-colors hover:bg-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-0 focus-visible:outline-[var(--primary)] ${
                      splitMode === "vertical"
                        ? "w-1.5 cursor-col-resize"
                        : "h-1.5 cursor-row-resize"
                    }`}
                  >
                    <span
                      aria-hidden="true"
                      className={`rounded-full bg-muted-foreground/45 group-hover:bg-[var(--primary-foreground)] ${
                        splitMode === "vertical" ? "h-8 w-0.5" : "h-0.5 w-8"
                      }`}
                    />
                  </div>
                  <div
                    data-testid="reader-split-pane-secondary"
                    data-split-pane="secondary"
                    data-pane-active={lastActivePane === "secondary"}
                    className={`relative min-h-0 min-w-0 flex-1 ${
                      lastActivePane === "secondary"
                        ? "ring-1 ring-inset ring-[color-mix(in_srgb,var(--primary)_40%,transparent)]"
                        : ""
                    }`}
                  >
                    <PdfDocumentView
                      key={`${material.material_id}:secondary`}
                      paneId="secondary"
                      renderWindowRadius={2}
                      splitPaneCount={2}
                      materialId={material.material_id}
                      materialRevision={material.revision}
                      materialTitle={material.title || material.filename}
                      materialKind="general"
                      unitCount={material.unit_count}
                      annotations={annotations}
                      jump={secondaryMaterialJump}
                      onJumpSettled={handleSecondaryJumpSettled}
                      highlightedAnnotationId={activeAnnotationId}
                      readerTheme={pdfTheme}
                      hideEmbeddedAnnotations={hideEmbeddedAnnotations}
                      cropMargins={cropMargins}
                      zoomScale={secondaryZoomScale}
                      onZoomChange={updateSecondaryZoomScale}
                      resonantPage={resonantPage}
                      snipMode={snipMode}
                      lockedHighlight={lockedHighlight}
                      onExitSnipMode={handleExitSnipMode}
                      onSaveAreaExcerpt={handleSaveAreaExcerpt}
                      onSelection={openSelection}
                      onAnnotationClick={selectMark}
                      onVisibleLocatorChange={handleSecondaryVisibleLocator}
                      hoverPeekEnabled={hoverPeekEnabled}
                      onPaneActivate={activateSecondaryPane}
                      onInternalLinkJump={handleSecondaryInternalLinkJump}
                    />
                    <div
                      data-testid="split-pane-pill-secondary"
                      onPointerDown={activateSecondaryPane}
                      className={`pointer-events-auto absolute bottom-2.5 right-3 z-20 inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium tabular-nums shadow-xs backdrop-blur-sm ${
                        lastActivePane === "secondary"
                          ? "border-[color-mix(in_srgb,var(--primary)_45%,var(--border))] bg-[color-mix(in_srgb,var(--card)_92%,var(--primary)_8%)] text-[var(--primary)]"
                          : "border-[var(--border)] bg-[color-mix(in_srgb,var(--card)_88%,transparent)] text-[var(--muted-foreground)]"
                      }`}
                    >
                      <span>B</span>
                      <span>·</span>
                      <span>
                        {secondaryLogicalDisplay?.logicalLabel
                          ? secondaryLogicalDisplay.display
                          : `${secondaryLocator}/${material.unit_count}`}
                      </span>
                      <span>·</span>
                      <span>{Math.round(secondaryZoomScale * 100)}%</span>
                      <button
                        type="button"
                        data-testid="reader-split-close"
                        aria-label={t("reader.closeSplitViewport")}
                        onClick={(event) => {
                          event.stopPropagation();
                          selectSplitMode("single");
                        }}
                        className="ml-0.5 inline-flex size-4 items-center justify-center rounded-full hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                      >
                        <X size={10} aria-hidden="true" />
                      </button>
                    </div>
                  </div>
                </>
              )}
            </div>
          ) : (
            <TextUnitView
              key={material.material_id}
              materialId={material.material_id}
              unit={material.unit}
              unitCount={material.unit_count}
              contentFormat={material.content_format}
              sourceType={material.source_type}
              annotations={annotations}
              jump={materialJump}
              highlightedAnnotationId={activeAnnotationId}
              onSelection={openSelection}
              onAnnotationClick={selectMark}
              onVisibleLocatorChange={handleVisibleLocator}
              onHeadingsChange={onHeadingsChange}
              onActiveHeadingChange={onActiveHeadingChange}
              headingJump={headingJump}
            />
          )}
        </div>

        {material && ownAnnotationList && showAnnotations && (
          <aside className="hidden w-[248px] shrink-0 bg-[var(--background)] lg:block">
            <AnnotationList
              annotations={annotations}
              unit={material.unit}
              materialId={material.material_id}
              materialTitle={material.title}
              activeId={activeAnnotationId}
              onSelect={(annotation) => {
                setActiveAnnotationId(annotation.annotation_id);
                requestJump({ locator: annotation.locator, quote: annotation.quote || undefined });
              }}
              onDelete={(annotation) => void removeMark(annotation)}
            />
          </aside>
        )}
      </div>

      {material && !appShell?.zenPracticeMode && (
        <OrbitMicroQuizBar
          triggerSlot={quizSlot}
          materialId={material.material_id}
          materialKind={material.material_kind ?? "general"}
          locator={settledLocator}
          hidden={Boolean(appShell?.zenPracticeMode) || activeBottomBanner !== null}
        />
      )}

      {activeBottomBanner === "sampleFinish" && material && (
        <div
          data-testid="sample-tour-finish-cta"
          data-reader-banner="bottom"
          className="flex max-h-[22dvh] shrink-0 flex-wrap items-center justify-between gap-2 overflow-y-auto overscroll-contain border-t border-primary/30 bg-primary/[0.08] px-3 py-2"
        >
          <div className="flex min-w-0 flex-1 items-start gap-2.5">
            <span className="mt-0.5 inline-flex size-8 shrink-0 items-center justify-center rounded-xl bg-[var(--primary)] text-[var(--primary-foreground)]">
              <Sparkles size={15} aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <div className="text-[13px] font-semibold text-[var(--foreground)]">
                {t("sample_tour_finish_title")}
              </div>
              <p className="mt-0.5 text-[11.5px] text-[var(--muted-foreground)]">
                {t("sample_tour_finish_desc")}
              </p>
            </div>
          </div>
          <div className="flex shrink-0 flex-wrap items-center gap-2">
            <Link
              href={scopedUrl("/learning/practice?autostart=daily&limit=3")}
              data-testid="sample-tour-finish-practice-btn"
              className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-[var(--primary)] px-4 text-xs font-semibold text-[var(--primary-foreground)] shadow-xs transition hover:opacity-95"
            >
              <span>{t("sample_tour_finish_practice_cta")}</span>
              <ArrowRight size={14} aria-hidden="true" />
            </Link>
            {hasConfiguredModel === false && <Button size="sm" onClick={() => setModelDialogOpen(true)}>
              {t("sampleShowcase.connectAiBtn")}
            </Button>}
            <QuickPdfDropEntry />
            <button
              type="button"
              onClick={() => {
                setSampleFinishDismissed(true);
                if (sampleFinishKey) browserStorage.writeRaw("session", sampleFinishKey, "1");
              }}
              aria-label={t("Dismiss")}
              className="rounded-lg p-1.5 text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
            >
              <X size={14} />
            </button>
          </div>
        </div>
      )}

      {modelDialogOpen && (
        <InlineModelConnectModal open={modelDialogOpen} onClose={() => setModelDialogOpen(false)} onReady={() => setModelDialogOpen(false)} />
      )}
      {material && (
        <StickyPinTray
          onJumpToLocator={(loc, bbox) => {
            if (loc >= 1 && loc <= material.unit_count) {
              requestJump({ locator: loc, bbox });
            }
          }}
        />
      )}

      {activeBottomBanner === "flashcard" && flashcardBanner && (
        <div
          role="status"
          data-testid="reader-flashcard-status"
          data-reader-banner="bottom"
          className="flex items-center gap-2 border-t border-[var(--border)] bg-[var(--card)] px-3 py-2 text-xs"
        >
          {flashcardBanner.status === "saving" ? (
            <Loader2 size={14} className="shrink-0 animate-spin text-[var(--primary)]" />
          ) : flashcardBanner.status === "saved" ? (
            <Check size={14} className="shrink-0 text-success" />
          ) : (
            <Sparkles size={14} className="shrink-0 text-destructive" />
          )}
          <div className="min-w-0 flex-1">
            {flashcardBanner.status === "saving" ? (
              <span className="text-[var(--foreground)]">
                {t("Distilling flashcard into spaced review pool (p.{{page}})…", {
                  page: flashcardBanner.locator,
                })}
              </span>
            ) : flashcardBanner.status === "saved" ? (
              <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                <span className="font-medium text-success-foreground">
                  {t("Added to spaced review (p.{{page}})", {
                    page: flashcardBanner.locator,
                  })}
                </span>
                {flashcardBanner.preview && (
                  <span className="min-w-0 truncate text-[var(--muted-foreground)]">
                    <DeferredInlineMathText text={flashcardBanner.preview} inlineDisplayMath />
                  </span>
                )}
                {flashcardBanner.longPassage && (
                  <span className="text-[11px] text-[var(--muted-foreground)]">
                    · {t("Auto-distilled core concept for crisp spaced review scheduling")}
                  </span>
                )}
              </div>
            ) : (
              <span className="text-destructive">
                {flashcardBanner.error || t("Failed to generate flashcard.")}
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={() => setFlashcardBanner(null)}
            aria-label={t("Dismiss")}
            className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
          >
            <X size={13} />
          </button>
        </div>
      )}

      {activeBottomBanner === "markAction" && markAction && markAction.materialId === material?.material_id && (
        <div data-reader-banner="bottom">
          <AnnotationActions
            annotation={markAction.annotation}
            materialId={material.material_id}
            materialTitle={material.title}
            justSaved={markAction.justSaved}
            deleting={deletingMarkId === markAction.annotation.annotation_id}
            onRemove={() => void removeSelectedMark()}
            onDismiss={dismissMarkAction}
          />
        </div>
      )}

      {/* `popoverOpen` and not just `selection`: dismissal now leaves the
          selection in place for the toolbar, so gating the mount on the
          selection alone would make Escape and outside-click stop working. */}
      {popoverOpen && selection && material && (
        <AnnotationPopover
          anchor={selection.anchor}
          quote={selection.quote}
          materialKind="general"
          onHighlight={(color) => commitSelection("highlight", color)}
          onUnderline={(color) => commitSelection("underline", color)}
          onNote={(note, color) => commitSelection("note", color, note)}
          onCitation={(color) => commitSelection("citation", color)}
          onMakeFlashcard={(color) => makeFlashcardFromSelection(color)}
          onSelectLens={askWithLens}
          onAsk={() => askAboutSelection()}
          onQuickFollowUp={quickFollowUpSelection}
          aiActions={aiActions}
          // Closes the popover WITHOUT dropping the selection, so the
          // toolbar's selection-gated actions stay reachable.
          onDismiss={() => setPopoverOpen(false)}
        />
      )}

      {showParseCompare && material && (
        <ParseComparePanel
          material={material}
          locator={activePaneLocator}
          onNavigate={(next) => {
            if (next >= 1 && next <= material.unit_count) requestJump({ locator: next });
          }}
          onClose={() => setShowParseCompare(false)}
          onApplied={() =>
            refreshMaterial
              ? refreshMaterial(material.material_id)
              : openMaterial(material.material_id)
          }
        />
      )}
    </div>
  );
}
