"use client";

import Tooltip from "@/shared/ui/Tooltip";
import type { JumpRequest } from "@/components/reading/PdfDocumentView";
import {
  filterHandoffForWorkspace,
  resolveAnchorJumpOptions,
} from "@/lib/pdf-anchor-navigation";
import { scopedUrl } from "@/lib/workspace-scope";
import { READING_HOME, readingFolderRoute, readingSessionIdFromPath, requestedReadingUnit } from "@/lib/learning-routes";


import dynamic from "next/dynamic";
import Link from "next/link";
const InlineModelConnectModal = dynamic(
  () => import("./InlineModelConnectModal").then((module) => module.InlineModelConnectModal),
  { ssr: false },
);
const BtwOverlay = dynamic(() => import("@/components/shared/BtwOverlay").then((m) => m.BtwOverlay), { ssr: false });
import {
  useParams,
  usePathname,
  useRouter,
  useSearchParams,
} from "next/navigation";
import {
  CircleAlert,
  GraduationCap,
  Loader2,
  NotebookPen,
  Plus,
  PanelLeftOpen,
  PanelLeftClose,
  StickyNote,
} from "lucide-react";
import { recoveryPrincipalVersion, subscribeRecoveryPrincipal } from "@/lib/recovery-principal";
import { createBriefSession } from "./brief-session";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { useTranslation } from "react-i18next";

import { NavigationHistoryButtons } from "@/components/layout/NavigationHistoryButtons";
import { useOptionalAppShell } from "@/context/AppShellContext";
import { useChatStateAdapter } from "@/features/chat/ChatStateAdapter";
import { isImeComposing } from "@/lib/ime";
import { notify } from "@/lib/notifications";
import type { ReaderHeading } from "@/lib/reading-outline";
import { setReadingViewport } from "@/lib/reading-turn-state";
import { LocatedReadingActions, ReadingLocatorRegion, ReadingRangeRegion } from "./ReadingLocatorRegion";
import { useCitationDocumentJump, useReaderHandoff, useWorkspaceCitationJump } from "./useCitationNavigation";
import { consumePendingPrompt } from "@/lib/pending-prompt";
import { TRANSCRIPT_UNAVAILABLE } from "@/lib/video-transcription-api";
import { type ReadingLibraryMaterial } from "@/lib/reading-workspace-api";
import { SourceNavigator } from "./SourceNavigator";
import { ReadingBackgroundTasksCapsule } from "./ReadingBackgroundTasksCapsule";
import { ReadingPanelSeparator } from "./ReadingPanelSeparator";
import {
  useReadingClosedLoopXp,
  useReadingFocusKey,
  useReadingPanelLayout,
  COMPANION_DOCK_QUERY,
  useReadingViewportCoordinator,
} from "./useReadingPanelLayout";
import { ReadingCompanion } from "./ReadingCompanion";
import { ChapterStudyEntry, useChapterStudyState } from "./ChapterStudyEntry";
import { ReadingWorkspaceActions } from "./ReadingWorkspaceActions";
import { ChromeToolButton } from "@/components/reading/ReaderPaneChrome";
import { ReadingWorkspaceDialogs } from "./ReadingWorkspaceDialogs";
import { ReadingWorkspaceStage } from "./ReadingWorkspaceStage";
import { ReaderReturnBar } from "./ReaderReturnBar";
import {
  WorkspaceMenuContext,
  type WorkspaceMenuItem,
} from "@/components/reading/workspace-menu-context";
import { useWorkspaceMenuHost } from "./WorkspaceMenu";
import { useReadingAskActions } from "./useReadingAskActions";
import { detectSampleMaterialKind } from "./sample-material-helpers";
import { useHasConfiguredModel } from "./sample-demo-events";
import { useReadingWorkspace } from "./useReadingWorkspace";
import { useReadingLearningMode } from "./useLearningMode";


export function ReadingWorkspacePage() {
  const params = useParams<{ workspaceId: string }>();
  const workspaceId = params.workspaceId;
  const ownerVersion = useSyncExternalStore(subscribeRecoveryPrincipal, recoveryPrincipalVersion, () => 0);
  const briefSession = useMemo(
    () => createBriefSession(JSON.stringify([workspaceId, ownerVersion])),
    [workspaceId, ownerVersion],
  );
  // From the path, not from route params: the first turn binds its session id
  // with the native history API so the workspace is not torn down mid-answer,
  // and `useParams` does not follow that — `usePathname` does.
  const sessionIdParam = readingSessionIdFromPath(usePathname());
  const pathname = usePathname() ?? "";
  const courseId = useSearchParams().get("course")?.trim() ?? "";
  // A book reopened from the home card carries the page the learner stopped on
  // (`?unit=57`). It has to travel as an explicit jump: opening the workspace is
  // itself a navigation, and the reader deliberately lets a navigation outrank
  // its own "resume where you left off" effect.
  // `useSearchParams()` proved unreliable here — on this route it returned an
  // empty set even though the document URL carried ?unit=24&bbox=…, so every
  // citation opened the bookmark page instead. Read the real URL instead and
  // re-read it whenever the router reports a change.
  const routerQuery = useSearchParams();
  const [query, setQuery] = useState(
    () => (typeof window === "undefined" ? "" : window.location.search),
  );
  useEffect(() => {
    if (typeof window === "undefined") return;
    const sync = () => setQuery(window.location.search);
    sync();
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, [routerQuery]);
  // The citation hand-off does not survive the router: the URL arrives without
  // its query here, and `window.location.search` is empty too. So the citation
  // click parks the target in sessionStorage and we consume it on mount —
  // taking it, never reading it, so a second visit does not replay the jump.
  const rawHandoff = useReaderHandoff(workspaceId);
  const handoff = useMemo(() => filterHandoffForWorkspace(rawHandoff), [rawHandoff]);

  const requestedUnit = useMemo(() => {
    const sp = new URLSearchParams(query);
    const fromQuery = requestedReadingUnit(sp);
    if (fromQuery) return fromQuery;
    return handoff?.page ? String(handoff.page) : "";
  }, [query, handoff]);
  // A citation opens the reader from the conversation; the way back should
  // lead where the learner came from, not to the folder page.
  const cameFromChat = useMemo(
    () => new URLSearchParams(query).get("from") === "chat" || handoff?.from === "chat",
    [query, handoff],
  );
  const originSession = useMemo(
    () => new URLSearchParams(query).get("session")?.trim() || handoff?.session || "",
    [query, handoff],
  );
  // T11: the question bank opens the same reader to the page a mistake came
  // from. Its way back is the question card, not the conversation.
  const cameFromQuestions = useMemo(
    () => new URLSearchParams(query).get("from") === "questions" || handoff?.from === "questions",
    [query, handoff],
  );
  const originQuestion = useMemo(
    () => new URLSearchParams(query).get("question")?.trim() || handoff?.question || "",
    [query, handoff],
  );
  // The return strip is a citation-only affordance: it exists for the trip the
  // learner just made, and is dismissible (Esc / ×) without navigating.
  const [returnBarVisible, setReturnBarVisible] = useState(true);
  const returnPage = useMemo(() => {
    const fromHandoff = Number(handoff?.page);
    if (Number.isFinite(fromHandoff) && fromHandoff > 0) return Math.floor(fromHandoff);
    const fromQuery = Number(new URLSearchParams(query).get("unit") ?? requestedUnit);
    return Number.isFinite(fromQuery) && fromQuery > 0 ? Math.floor(fromQuery) : 0;
  }, [handoff, query, requestedUnit]);
  const returnMessageId = useMemo(
    () => (typeof handoff?.message === "number" ? handoff.message : undefined),
    [handoff],
  );
  // A citation carries the rect the retrieval layer recorded, so the reader can
  // land on the page *and* mark the exact passage it was quoted from.
  const requestedBbox = useMemo(() => {
    const raw = new URLSearchParams(query).get("bbox")?.trim() ?? "";
    const parts = raw.split(",").map((part) => Number.parseFloat(part));
    const fromQuery =
      parts.length === 4 && parts.every((value) => Number.isFinite(value)) ? parts : undefined;
    return fromQuery ?? handoff?.bbox;
  }, [query, handoff]);
  // Text chunks carry no rect, so the excerpt is the locator there: the reader
  // matches it in the text layer and marks the sentence it belongs to.
  const requestedQuote = useMemo(() => {
    const fromQuery = new URLSearchParams(query).get("quote")?.trim() ?? "";
    const raw = fromQuery || handoff?.quote || "";
    return raw ? raw.slice(0, 200) : undefined;
  }, [query, handoff]);
  // A visual slice's rect is on MinerU's 0–1000 grid; the citation says so when
  // it built the jump, because the reader cannot tell a grid from points until
  // the numbers overflow the page.
  const requestedBboxSpace = useMemo(() => {
    const fromQuery = new URLSearchParams(query).get("bboxSpace")?.trim() ?? "";
    const raw = fromQuery || handoff?.bboxSpace || "";
    return raw === "normalised" ? ("normalised" as const) : undefined;
  }, [query, handoff]);
  // Page-only sources: the citation knew the page and nothing else, so nothing
  // can be marked. Consumed once, like the target itself.
  const requestedLocatorOnly = useMemo(() => {
    const fromQuery = new URLSearchParams(query).get("locatorOnly") === "1";
    return fromQuery || handoff?.locatorOnly === true;
  }, [query, handoff]);
  const { scrollAlign: requestedScrollAlign, preferBbox: requestedPreferBbox } = useMemo(
    () => resolveAnchorJumpOptions(query, handoff, requestedBbox, requestedBboxSpace),
    [query, handoff, requestedBbox, requestedBboxSpace],
  );
  const router = useRouter();
  const { t } = useTranslation();
  const appShell = useOptionalAppShell();
  const collapseSidebar = useCallback(() => appShell?.setSidebarCollapsed(true), [appShell]);
  // The shell only needs to *send* (guided one-click prompts). Rendering the
  // transcript, editing, branching and cancelling all belong to the companion,
  // which reads them off the same context.
  const { state, sendMessage } = useChatStateAdapter();

  const {
    workspace,
    setWorkspace,
    conversations,
    loading,
    error,
    notice,
    setNotice,
    material,
    annotations,
    activeTab,
    activeConversation,
    linkedSessionIds,
    locator,
    setActiveLocator,
    bookmarks,
    toggleBookmark,
    removeBookmark,
    transcript,
    transcriptProgress, ensureTranscriptRange, subtitleEditable, applySubtitleCueCorrection,
    organizedNotes,
    setOrganizedNotes,
    refresh,
    refreshMaterial,
    switchMaterial,
    removeMaterial,
    newConversation,
    organizeNotes,
    buildMasteryPath,
    renameWorkspace,
    saveConversationLinks,
    reportViewport,
  } = useReadingWorkspace(
    workspaceId,
    sessionIdParam,
    courseId,
    new URLSearchParams(query).get("material")?.trim() ||
      routerQuery.get("material")?.trim() ||
      handoff?.materialId ||
      "",
  );
  const {showChapterStudy, requestedStudy, openChapterStudy, closeChapterStudy} = useChapterStudyState(query, setQuery);

  // View-only state: what the reader is pointing at and which panels are open.
  const [transcriptSearch, setTranscriptSearch] = useState("");

  useReadingClosedLoopXp(workspaceId, material, annotations);
  const [selection, setSelection] = useState<{
    quote: string;
    locator: number;
  } | null>(null);
  const [btwState, setBtwState] = useState<{ open: boolean; initialQuestion?: string; contextExcerpt?: string }>({ open: false });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!e.defaultPrevented && !isImeComposing(e) && e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey && (e.code === "Slash" || e.key === "/")) { e.preventDefault(); setBtwState({ open: true }); }
    };
    const onOpenBtw = (e: Event) => { e.preventDefault(); const d = (e as CustomEvent<{ initialQuestion?: string; contextExcerpt?: string }>).detail; setBtwState({ open: true, initialQuestion: d?.initialQuestion, contextExcerpt: d?.contextExcerpt }); };
    window.addEventListener("keydown", onKey); window.addEventListener("dt:reading-open-btw", onOpenBtw);
    return () => { window.removeEventListener("keydown", onKey); window.removeEventListener("dt:reading-open-btw", onOpenBtw); };
  }, []);
  const prefillInputRef = useRef<((text: string) => void) | null>(null);
  const [isDesktopWide, setIsDesktopWide] = useState<boolean | null>(null);
  const [isDocked, setIsDocked] = useState(false);
  const [roomForLayoutStrip, setRoomForLayoutStrip] = useState(false);

  // A Course Study hand-off may have written the opening line before sending
  // the learner here. Consumed once, so a refresh does not retype it.
  useEffect(() => {
    const pending = consumePendingPrompt("immersive_reading");
    if (pending) prefillInputRef.current?.(pending);
  }, []);

  useLayoutEffect(() => {
    const docked = window.matchMedia("(min-width: 1024px)");
    const wide = window.matchMedia(COMPANION_DOCK_QUERY);
    // Between 1200 and 1279 the companion fits, but keep its presets in
    // the menu so the title, page indicator and zoom remain reachable.
    const strip = window.matchMedia("(min-width: 1280px)");
    const update = () => {
      setIsDocked(docked.matches || wide.matches || strip.matches);
      setIsDesktopWide(wide.matches || strip.matches);
      setRoomForLayoutStrip(strip.matches);
    };
    update();
    docked.addEventListener("change", update);
    wide.addEventListener("change", update);
    strip.addEventListener("change", update);
    return () => {
      docked.removeEventListener("change", update);
      wide.removeEventListener("change", update);
      strip.removeEventListener("change", update);
    };
  }, []);
  const [showSessions, setShowSessions] = useState(false);
  const [showLinker, setShowLinker] = useState(false);
  // Stable: the companion hands it to the workspace ⋯ inside memoised items,
  // and a fresh arrow every render re-registered them forever.
  const openLinker = useCallback(() => setShowLinker(true), []);
  const [showNotebook, setShowNotebook] = useState(false);
  const [showKnowledgeSheet, setShowKnowledgeSheet] = useState(false);
  const [showAddSource, setShowAddSource] = useState(false);
  const { host: menuHost, sections: menuSections } = useWorkspaceMenuHost();
  const [showRename, setShowRename] = useState(false);
  const [showMastery, setShowMastery] = useState(false);
  const collectionMenu = useMemo<WorkspaceMenuItem[]>(
    () => [
      {
        key: "organize",
        icon: StickyNote,
        label: t("Organize notes"),
        onSelect: () => void organizeNotes(),
      },
      {
        key: "notebook",
        icon: NotebookPen,
        label: t("Send to Notebook"),
        onSelect: () => setShowNotebook(true),
      },
      {
        key: "mastery",
        icon: GraduationCap,
        label: t("Build Mastery Path"),
        onSelect: () => setShowMastery(true),
      },
    ],
    [organizeNotes, t],
  );
  const [removeTarget, setRemoveTarget] =
    useState<ReadingLibraryMaterial | null>(null);
  const {
    closeLearning,
    companionOpen,
    learning,
    mainRef,
    navigatorOpen: preferredNavigatorOpen,
    openLearning,
    setCompanionOpen: setPreferredCompanionOpen,
    setNavigatorOpen,
  } = useReadingLearningMode(workspaceId);
  const sampleKind = detectSampleMaterialKind(activeTab?.material?.filename, activeTab?.material?.title);
  const {
    gridRef,
    applyPreset: applyPanelPreset,
    setRestorePreset,
    toggleFocusShortcut,
    exitFocus,
    navigatorOpen,
    companionDocked,
    ...panels
  } = useReadingPanelLayout({
    enabled: isDocked,
    navigatorOpen: preferredNavigatorOpen,
    companionOpen,
    // Keep the 1200px default, but when the learner opens the panel
    // explicitly, let the measured desktop grid keep the book readable.
    companionDocked: Boolean(isDesktopWide || (isDocked && companionOpen)),
  });
  const setCompanionOpen = useCallback(
    (open: boolean) => {
      if (!open) exitFocus();
      setPreferredCompanionOpen(open);
    },
    [exitFocus, setPreferredCompanionOpen],
  );
  const wasDocked = useRef(false);
  useLayoutEffect(() => {
    // Shrinking the frame must not turn a visible column into an unsolicited sheet.
    if (wasDocked.current && !companionDocked) setCompanionOpen(false);
    wasDocked.current = companionDocked;
  }, [companionDocked, setCompanionOpen]);
  const {
    closeExclusivePanelsNonce,
    exclusivePanelActive,
    closeReaderExclusivePanels,
    toggleNavigator,
    toggleCompanion,
    handleExclusiveReaderPanelOpen,
    handleExclusiveReaderPanelClose,
  } = useReadingViewportCoordinator({
    workspaceId,
    collapseSidebar,
    exitFocus,
    setNavigatorOpen,
    setCompanionOpen,
    navigatorOpen: preferredNavigatorOpen,
    companionOpen,
    preserveCompanionWithOverlayNav: true,
  });
  const activePreset = !companionOpen && !navigatorOpen ? "focus" : companionOpen && (!navigatorOpen || panels.navigatorOverlay) ? "discussion" : "reading";
  const applyPreset = useCallback(
    (preset: "reading" | "discussion" | "focus") => {
      if (preset !== "focus") setRestorePreset(preset);
      closeReaderExclusivePanels();
      const next = applyPanelPreset(preset);
      setNavigatorOpen(next.navigatorOpen);
      setPreferredCompanionOpen(next.companionOpen);
    },
    [applyPanelPreset, closeReaderExclusivePanels, setNavigatorOpen, setPreferredCompanionOpen, setRestorePreset],
  );
  useReadingFocusKey(companionDocked, activePreset, () => toggleFocusShortcut(activePreset, applyPreset));

  const [documentJump, setDocumentJump] = useCitationDocumentJump({
    unit: requestedUnit,
    bbox: requestedBbox,
    bboxSpace: requestedBboxSpace,
    quote: requestedQuote,
  });
  const jumpWithAnchorOpts = useMemo<JumpRequest | null>(() => {
    if (!documentJump) return null;
    if (!requestedScrollAlign && !requestedPreferBbox) return documentJump;
    return {
      ...documentJump,
      ...(requestedScrollAlign ? { scrollAlign: requestedScrollAlign } : {}),
      ...(requestedPreferBbox ? { preferBbox: true } : {}),
    };
  }, [documentJump, requestedScrollAlign, requestedPreferBbox]);
  // Page-only citations: the reader lands on the right page but has nothing to
  // mark, and an unmarked page otherwise reads as a highlight that failed. Say
  // it once, on arrival, then get out of the way.
  const locatorOnlyNoticeShown = useRef(false);
  useEffect(() => {
    if (!requestedLocatorOnly || locatorOnlyNoticeShown.current) return;
    const locator = Number.parseInt(requestedUnit, 10);
    if (!Number.isFinite(locator) || locator <= 0) return;
    locatorOnlyNoticeShown.current = true;
    notify(
      t("This source has only a page number; there is no text to highlight."),
      { tone: "info", durationMs: 6000 },
    );
  }, [requestedLocatorOnly, requestedUnit, t]);
  const [pageHeadings, setPageHeadings] = useState<ReaderHeading[]>([]);
  const [activeHeadingId, setActiveHeadingId] = useState<string | null>(null);
  const [readerHeadSlot, setReaderHeadSlot] = useState<HTMLDivElement | null>(null);
  const [headingJump, setHeadingJump] = useState<{
    id: string;
    nonce: number;
    locator?: number;
    sourceHref?: string;
  } | null>(null);

  const hasConfiguredModel = useHasConfiguredModel();
  const sampleDemoActive = Boolean(sampleKind && hasConfiguredModel === false);
  const defaultedMaterial = useRef("");
  useLayoutEffect(() => {
    if (isDesktopWide === null) return;
    const key = activeTab?.material?.material_id || "__init__";
    if (defaultedMaterial.current === key || (key === "__init__" && defaultedMaterial.current)) return;
    defaultedMaterial.current = key;
    if (learning) return;
    setNavigatorOpen(companionDocked && window.matchMedia("(min-width: 1441px)").matches);
    setCompanionOpen(isDesktopWide && companionDocked);
  }, [activeTab?.material?.material_id, learning, isDesktopWide, companionDocked, setCompanionOpen, setNavigatorOpen]);

  const [modelDialogOpen, setModelDialogOpen] = useState(false);
  const requestModel = useCallback(() => {
    if (hasConfiguredModel !== false) return false;
    setModelDialogOpen(true);
    return true;
  }, [hasConfiguredModel]);
  const quizThisPage = useReadingAskActions({
    requestModel,
    getActiveLocator: locator.get,
    linkedSessionIds,
    activeCapability: state.activeCapability,
    isStreaming: state.isStreaming,
    sendMessage: sendMessage as Parameters<typeof useReadingAskActions>[0]["sendMessage"],
    toggleCompanion,
    setSelection,
    prefillInputRef,
    quizLabel: t("Quiz me on this page"),
    sampleDemoActive,
  });

  const handleEnterLearning = useCallback(() => {
    exitFocus();
    closeReaderExclusivePanels();
    openLearning();
  }, [closeReaderExclusivePanels, exitFocus, openLearning]);

  const handleToggleCompanion = useCallback(() => {
    if (companionOpen) {
      closeReaderExclusivePanels();
      toggleCompanion(false);
    } else {
      toggleCompanion(true);
    }
  }, [closeReaderExclusivePanels, companionOpen, toggleCompanion]);

  const handleStageRefresh = useCallback(async () => {
    const targetId = activeTab?.material?.material_id ?? material?.material_id;
    await Promise.all([
      refresh(),
      targetId ? refreshMaterial?.(targetId) : Promise.resolve(false),
    ]);
  }, [activeTab?.material?.material_id, material?.material_id, refresh, refreshMaterial]);
  const handleReportViewportLocator = useCallback(
    (loc: number) => reportViewport({ locator: loc }),
    [reportViewport],
  );
  const handleToggleBookmark = useCallback(
    (loc: number, label?: string) => void toggleBookmark(loc, label),
    [toggleBookmark],
  );
  const handleCloseReader = useCallback(() => router.push(scopedUrl(READING_HOME)), [router]);
  const handleOpenAddSource = useCallback(() => setShowAddSource(true), []);
  const handleOpenOutline = useCallback(() => toggleNavigator(true), [toggleNavigator]);
  const handleOpenCompanion = useCallback(() => toggleCompanion(true), [toggleCompanion]);
  const handleClearSelection = useCallback(() => setSelection(null), []);
  const notifyLocatorOnly = useCallback(
    () => notify(t("This source has only a page number; there is no text to highlight."), { tone: "info", durationMs: 6000 }),
    [t],
  );
  const handleJumpToCitation = useWorkspaceCitationJump({
    tabs: workspace?.tabs, activeMaterialId: activeTab?.material.material_id, switchMaterial, setActiveLocator, reportViewport, setDocumentJump, onLocatorOnly: notifyLocatorOnly,
  });
  const handleJumpToLocator = useCallback(
    (targetLocator: number, quote?: string, bbox?: number[]) => {
      setActiveLocator(targetLocator);
      reportViewport({ locator: targetLocator });
      setDocumentJump((current) => ({
        locator: targetLocator,
        ...(quote ? { quote } : {}),
        ...(bbox ? { bbox, bboxSpace: "normalised" as const, preferBbox: true, scrollAlign: "upper_third" as const } : {}),
        nonce: (current?.nonce ?? 0) + 1,
      }));
    },
    [reportViewport, setActiveLocator, setDocumentJump],
  );

  const dismissOverlays = useCallback(() => {
    if (!isDocked || panels.navigatorOverlay) setNavigatorOpen(false);
    if (!companionDocked) setCompanionOpen(false);
  }, [isDocked, panels.navigatorOverlay, companionDocked, setNavigatorOpen, setCompanionOpen]);

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center gap-2 bg-[var(--background)] text-[12px] text-[var(--muted-foreground)] dark:bg-[var(--background)]">
        <Loader2 size={16} className="animate-spin" />
        {t("Opening collection…")}
      </div>
    );
  }

  if (error && !workspace) {
    return (
      <div className="flex h-full flex-col items-center justify-center bg-[var(--background)] px-6 text-center dark:bg-[var(--background)]">
        <CircleAlert size={25} className="text-[var(--primary)]" />
        <p className="mt-3 text-[13px] font-medium">{error}</p>
        <Link
          data-liquid-control="icon"
          href={scopedUrl(READING_HOME)}
          className="mt-5 rounded-xl bg-[var(--primary)] px-4 py-2 text-[11px] font-semibold text-[var(--primary-foreground)]"
        >
          {t("Back to library")}
        </Link>
      </div>
    );
  }

  if (!workspace) return null;

  const activeExtractor = material?.extractor || "";
  const transcriptUnavailable = TRANSCRIPT_UNAVAILABLE.has(activeExtractor);
  const chaptersOnly = activeExtractor === "bilibili-chapters-only";

  const isMedia =
    activeTab?.material.source_kind === "youtube" ||
    activeTab?.material.render_mode === "video" ||
    activeTab?.material.render_mode === "audio";

  const showScrim = (companionOpen && !companionDocked) || (navigatorOpen && (!isDocked || panels.navigatorOverlay));
  const materialReady =
    activeTab?.material.status === "ready" && !isMedia && Boolean(material);

  return (
    <LocatedReadingActions
      materialId={materialReady ? (activeTab?.material.material_id ?? null) : null}
      store={locator}
      sessionId={state.sessionId ?? sessionIdParam}
      onStart={() => toggleCompanion(true)}
    >
    <WorkspaceMenuContext.Provider value={menuHost}>
    <section
      ref={mainRef}
      aria-label={t("Reading")}
      data-learning={learning ? "true" : undefined}
      data-reading-workspace=""
      className="reading-v2 flex h-full min-h-0 flex-col overflow-hidden bg-background text-foreground"
    >
      <header data-selection-toolbar className="group/readerbar relative z-30 flex h-11 shrink-0 items-center gap-1.5 border-b border-[var(--border)] bg-[var(--background)] px-2.5 transition-colors hover:bg-[var(--card)]">
        <NavigationHistoryButtons
          variant="compact"
          pathname={pathname}
          fallbackHref={readingFolderRoute(workspace.workspace_id)}
        />
        {/* The outline opens on the left, so its switch lives on the left:
            it sat at the far right, next to the companion's, and a learner
            had to guess which of two panel icons was which. */}
        <ChromeToolButton
          icon={navigatorOpen ? PanelLeftClose : PanelLeftOpen}
          label={navigatorOpen ? t("Collapse contents") : t("Expand contents")}
          shortLabel={t("readingSpeed.chrome.outlineShort")}
          active={navigatorOpen}
          ariaExpanded={navigatorOpen}
          testId="reading-outline-toggle"
          onClick={() => toggleNavigator(!navigatorOpen)}
        />
        {/* The title is the only elastic item on this bar: a long collection
            name (a Chinese textbook filename easily runs past 200px) must
            truncate instead of pushing the action icons off a 390px screen.
            `flex-1` keeps it wide on desktop and lets it shrink on phones. */}
        <span className="inline-flex min-w-0 max-w-[240px] flex-1">
          <Tooltip label={t("Rename collection")} suppressed={showRename} className="min-w-0 w-full">
            <button
              type="button"
              onClick={() => setShowRename(true)}
              className="w-full min-w-0 max-w-[240px] truncate text-left font-serif text-[13.5px] font-semibold tracking-[-0.01em] transition hover:text-[var(--primary)]"
            >
              {workspace.title}
            </button>
          </Tooltip>
        </span>
        <Tooltip label={t("Add material")}>
          <button
            data-liquid-control="icon"
            type="button"
            onClick={() => setShowAddSource(true)}
            className="flex size-7 shrink-0 items-center justify-center rounded-md text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--primary)]"
            aria-label={t("Add material")}
          >
            <Plus size={14} />
          </button>
        </Tooltip>
        <div
          ref={setReaderHeadSlot}
          data-testid="reading-unified-head-slot"
          className="flex min-w-0 items-center gap-0.5"
        />
        <ReadingBackgroundTasksCapsule />
        <ReadingWorkspaceActions
          notice={notice}
          materialReady={materialReady}
          streaming={state.isStreaming}
          onQuiz={quizThisPage}
          onChapterStudy={openChapterStudy}
          onOpenKnowledgeSheet={() => setShowKnowledgeSheet(true)}
          learning={learning}
          onToggleLearning={() => (learning ? closeLearning() : handleEnterLearning())}
          menuSections={menuSections}
          collectionMenu={collectionMenu}
          onNewConversation={newConversation}
          canStartConversation={Boolean(activeConversation)}
          companionOpen={companionOpen}
          onToggleCompanion={handleToggleCompanion}
          showLayoutStrip={companionDocked && roomForLayoutStrip}
          activePreset={exclusivePanelActive ? null : activePreset}
          onApplyLayoutPreset={applyPreset}
        />
      </header>

      {cameFromChat && originSession && returnBarVisible ? (
        <ReaderReturnBar
          sessionId={originSession}
          page={returnPage}
          messageId={returnMessageId}
          onDismiss={() => setReturnBarVisible(false)}
        />
      ) : cameFromQuestions && originQuestion && returnBarVisible ? (
        <ReaderReturnBar
          sessionId={originSession || undefined}
          page={returnPage}
          returnHref={`/learning/practice?entry=${encodeURIComponent(originQuestion)}`}
          label={t("Back to mistake")}
          onDismiss={() => setReturnBarVisible(false)}
        />
      ) : null}

      <div
        ref={gridRef}
        className={`relative grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] grid-rows-[minmax(0,1fr)] overflow-hidden ${
          !panels.gridStyle && companionDocked && companionOpen && !navigatorOpen
            ? "xl:grid-cols-[minmax(0,1fr)_5px_minmax(300px,28%)]" : ""
        }`}
        style={panels.gridStyle}
      >
        {showScrim && (
          <button
            type="button"
            className="absolute inset-0 z-20 bg-[var(--overlay)]"
            onClick={dismissOverlays}
            aria-label={t("Close panels")}
          />
        )}
        <ReadingLocatorRegion store={locator}>{activeLocator => (
          <SourceNavigator
          material={activeTab?.material ?? null}
          materials={workspace.tabs}
          activeMaterialId={workspace.active_material_id}
          onSelectMaterial={(candidate) => void switchMaterial(candidate)}
          onRemoveMaterial={setRemoveTarget}
          outline={material?.outline ?? []}
          pageHeadings={pageHeadings}
          activeHeadingId={activeHeadingId}
          onNavigateHeading={(heading) =>
            setHeadingJump((current) => ({
              id: heading.id,
              nonce: (current?.nonce ?? 0) + 1,
              locator: heading.locator,
              sourceHref: heading.sourceHref,
            }))
          }
          refs={material?.unit_refs ?? []}
          transcript={material?.unit === "segment" ? transcript : []}
          transcriptUnavailable={transcriptUnavailable}
          chaptersOnly={chaptersOnly}
          search={transcriptSearch}
          onSearch={setTranscriptSearch}
          activeLocator={activeLocator}
          bookmarks={bookmarks}
          onRemoveBookmark={(bookmarkId) => void removeBookmark(bookmarkId)}
          onOpenAnnotation={(locator, quote) =>
            setDocumentJump((current) => ({
              locator,
              quote,
              nonce: (current?.nonce ?? 0) + 1,
            }))
          }
          onRefreshOutline={handleStageRefresh}
          uncalibratedTocCount={material?.uncalibrated_toc_count ?? 0}
          canRefreshTextToc={material?.can_refresh_text_toc === true}
          annotationCount={annotations.length}
          unitCount={material?.unit_count ?? 0}
          open={navigatorOpen} overlay={!isDocked || panels.navigatorOverlay}
          onClose={() => setNavigatorOpen(false)}
          onNavigate={(loc, quote) => {
            handleJumpToLocator(loc, quote);
            if (quote) {
              setSelection({ quote, locator: loc });
              setReadingViewport({ locator: loc, selection: quote });
            }
          }}
        />
          )}</ReadingLocatorRegion>

        {panels.showNavigatorHandle && (
          <ReadingPanelSeparator
            label={t("Resize contents navigator")}
            width={panels.navigatorWidth}
            min={panels.navigatorMin}
            max={panels.navigatorMax}
            direction={1}
            onResize={panels.resizeNavigator}
          />
        )}

        {(() => {
          const renderStage = (activeLocator: number) => (
            <ReadingWorkspaceStage
              workspaceId={workspaceId}
              sessionId={state.sessionId ?? sessionIdParam}
              activePreset={exclusivePanelActive ? null : activePreset}
              restorePreset={panels.restorePreset}
              isDesktopWide={companionDocked}
              isMedia={isMedia}
              activeTabMaterial={activeTab?.material ?? null}
              material={material}
              activeLocator={activeLocator}
              linkedSessionIds={linkedSessionIds}
              transcript={transcript}
              transcriptUnavailable={transcriptUnavailable}
              chaptersOnly={chaptersOnly}
              transcriptProgress={transcriptProgress}
              ensureTranscriptRange={ensureTranscriptRange}
              subtitleEditable={subtitleEditable}
              applySubtitleCueCorrection={applySubtitleCueCorrection}
              onRefresh={handleStageRefresh}
              documentJump={jumpWithAnchorOpts}
              breakdownRequested={
                new URLSearchParams(query).get("breakdown") === "1" &&
                new URLSearchParams(query).get("material") === activeTab?.material.material_id
              }
              breakdownBusy={state.isStreaming}
              openCompare={handoff?.compare === true}
              onHeadingsChange={setPageHeadings}
              onActiveHeadingChange={setActiveHeadingId}
              onLocatorChange={setActiveLocator}
              onSearchOpen={dismissOverlays}
              reportViewportLocator={handleReportViewportLocator}
              headingJump={headingJump}
              cameFromQuestions={cameFromQuestions}
              bookmarks={bookmarks}
              onToggleBookmark={handleToggleBookmark}
              onCloseReader={handleCloseReader}
              onOpenAddSource={handleOpenAddSource}
              onOpenOutline={handleOpenOutline}
              onOpenCompanion={handleOpenCompanion}
              onApplyPreset={applyPreset}
              headSlot={readerHeadSlot}
              onExclusivePanelOpen={handleExclusiveReaderPanelOpen}
              onExclusivePanelClose={handleExclusiveReaderPanelClose}
              closeExclusivePanelsNonce={closeExclusivePanelsNonce}
            />
          );
          return isMedia ? (
            <ReadingLocatorRegion store={locator}>{renderStage}</ReadingLocatorRegion>
          ) : (
            renderStage(1)
          );
        })()}

        {panels.showCompanionHandle && (
          <ReadingPanelSeparator
            label={t("Resize reading companion")}
            width={panels.companionWidth}
            min={panels.companionMin}
            max={panels.companionMax}
            direction={-1}
            onResize={panels.resizeCompanion}
          />
        )}

        {isDesktopWide !== null && companionOpen && (
          <ReadingRangeRegion store={locator} material={material}>{(activeLocator, scopePageRange) => (
          <ReadingCompanion
            pageStore={locator}
            docked={companionDocked}
            onCloseSheet={handleToggleCompanion}
            briefSession={briefSession}
            revision={material?.revision}
            workspaceId={workspaceId}
            routeSessionId={sessionIdParam}
            material={activeTab?.material ?? null}
            unit={material && material.material_id === activeTab?.material?.material_id ? material.unit : undefined}
            activeConversation={activeConversation}
            linkedSessionIds={linkedSessionIds}
            activeLocator={activeLocator}
            selection={selection}
            onClearSelection={handleClearSelection}
            onOpenLinker={openLinker}
            prefillInputRef={prefillInputRef}
            scopePageRange={scopePageRange}
            onJumpToLocator={handleJumpToLocator}
            onJumpToCitation={handleJumpToCitation}
            onAddMaterial={handleOpenAddSource}
          />
          )}</ReadingRangeRegion>
        )}
      </div>

      <ReadingWorkspaceDialogs
        workspace={workspace}
        removeTarget={removeTarget}
        showRename={showRename}
        showMastery={showMastery}
        showAddSource={showAddSource}
        showLinker={showLinker}
        showNotebook={showNotebook}
        showKnowledgeSheet={showKnowledgeSheet}
        activeMaterialId={material?.material_id}
        activeMaterialTitle={material?.title || material?.filename || workspace.title}
        currentLocator={locator.get()}
        annotations={annotations}
        organizedNotes={organizedNotes}
        conversations={conversations}
        activeConversation={activeConversation}
        onClose={(dialog) => {
          const close = {
            remove: () => setRemoveTarget(null), rename: () => setShowRename(false),
            mastery: () => setShowMastery(false), add: () => setShowAddSource(false),
            linker: () => setShowLinker(false), notebook: () => setShowNotebook(false),
            notes: () => setOrganizedNotes(null), knowledgeSheet: () => setShowKnowledgeSheet(false),
          };
          close[dialog]();
        }}
        onRemove={removeMaterial}
        onRename={renameWorkspace}
        onBuildMastery={buildMasteryPath}
        onMaterialsAdded={setWorkspace}
        onSaveLinks={saveConversationLinks}
        onNotebookSaved={() => setNotice(t("Reading notes sent to Notebook."))}
        onSwitchMaterial={(candidate) => void switchMaterial(candidate)}
        onJumpToSheetSource={(loc, bbox) => handleJumpToLocator(loc, undefined, bbox)}
      />
      {modelDialogOpen && <InlineModelConnectModal open={modelDialogOpen} onClose={() => setModelDialogOpen(false)} onReady={() => setModelDialogOpen(false)} />}
      {showChapterStudy && material && <ReadingRangeRegion store={locator} material={material}>{(activeLocator, scopePageRange) => (<ChapterStudyEntry key={`${workspaceId}:${sessionIdParam ?? state.sessionId ?? ""}:${material.material_id}`}
        workspaceId={workspaceId} sessionId={sessionIdParam ?? state.sessionId ?? ""} material={material}
        range={scopePageRange} locator={activeLocator} studyId={requestedStudy} prefill={prefillInputRef}
        onOpenCompanion={() => toggleCompanion(true)} onClose={closeChapterStudy} />)}</ReadingRangeRegion>}
      {btwState.open ? <BtwOverlay open onClose={() => setBtwState({ open: false })} initialQuestion={btwState.initialQuestion} contextExcerpt={btwState.contextExcerpt ?? selection?.quote} parentSessionId={state.sessionId ?? sessionIdParam} materialId={material?.material_id} locator={locator.get()} /> : null}
    </section>
    </WorkspaceMenuContext.Provider>
    </LocatedReadingActions>
  );
}
