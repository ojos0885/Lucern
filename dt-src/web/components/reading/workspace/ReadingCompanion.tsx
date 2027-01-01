"use client";

/**
 * The reading companion — the chat panel beside the open material.
 *
 * It is a chat surface first and a reading feature second, so everything a
 * conversation needs is imported from the main chat page's own components
 * rather than reimplemented at 380 px: `ChatMessageList` renders the
 * transcript, `useChatAutoScroll` pins it while a reply streams,
 * `ReadingComposer` wraps the same composer /chat uses, `SessionViewerPanel`
 * is the same activity drawer, and the transcript outline comes from the same
 * `buildChatOutline`. When those change on /chat, they change here.
 *
 * What is genuinely local to reading is the small part that is left: which
 * material is open, the passage the learner has selected, the conversations
 * linked as context, and a placeholder written against the page in view.
 *
 * It lives in its own file because the workspace shell around it is a view,
 * and a `test:node` rule holds that shell under 900 lines — the panel had
 * grown to a third of it.
 */

import { isTopOverlay, registerOverlay } from "@/shared/ui/overlay-stack";
import { useMenuPopover } from "@/shared/ui/useMenuPopover";
import dynamic from "next/dynamic";
import {
  BookmarkPlus,
  Download,
  Link2,
  ListOrdered,
  PanelRight,
  X,
} from "lucide-react";
import type { JumpToCitationHandler } from "./useCitationNavigation";
import type { BriefSession } from "./brief-session";
import { memo, useId, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { buildSessionActivity } from "@/lib/session-activity";
import SessionViewerPanel, {
  type SessionViewerPanelHandle,
} from "@/components/chat/home/LazySessionViewerPanel";
import { ChatViewerBridges } from "@/components/chat/home/ChatViewerBridges";
import {
  type MessageAttachment,
  useChatStateAdapter,
} from "@/features/chat/ChatStateAdapter";
import { useChatAutoScroll } from "@/hooks/useChatAutoScroll";
import { useMeasuredHeight } from "@/hooks/useMeasuredHeight";
import { useReadingAskHint } from "@/hooks/useReadingAskHint";
import { useResearchOutlineContinuation } from "@/hooks/useResearchOutlineContinuation";
import { buildChatOutline, scrollToChatTurn } from "@/lib/chat-outline";
import { copyText } from "@/lib/clipboard";
import { buildConversationNotebookSave } from "@/lib/conversation-notebook-save";
import type { UnitKind } from "@/lib/reading-api";
import { unitLabel } from "@/lib/reading-unit-label";
import { setReadingViewport } from "@/lib/reading-turn-state";
import type { ReadingLocatorStore } from "./reading-locator";
import { ReadingLocatorRegion } from "./ReadingLocatorRegion";
import {
  buildSearchScopePayload,
  readSearchScope,
  type SearchScopeRange,
} from "@/lib/search-scope";
import {
  type ReadingConversation,
  type ReadingLibraryMaterial,
} from "@/lib/reading-workspace-api";
import LabCompanionDrawer from "@/features/lab/components/LabCompanionDrawer";

import { READER_ASK_EVENT } from "@/components/reading/reading-actions-context";
import {
  focusReadingComposer,
  useReadingActions,
  type ReadingActionCard,
} from "@/components/reading/reading-actions-context";
import { ReadingActionCards } from "./ReadingActionCards";
import {
  SAMPLE_FORMULA_SNIP_EVENT,
  detectSampleMaterialKind,
  getRecentSampleFormulaSnip,
  isExperienceChapterKind,
  type ExperienceQuickHook,
  type SampleSnipDemoPayload,
} from "./sample-material-helpers";
import {
  READER_FAST_FOLLOWUP_EVENT,
  type FastAskAnchorRef,
  type FastAskFollowUpDetail,
  type FastAskTurn,
  type PrereqConcept,
} from "@/lib/reading-fast-ask";
import {
  createAmberAnchorId,
  focusAmberAnchor,
  saveAmberAnchor,
} from "@/lib/reading-amber-anchors";
import {
  PAGE_QUIZ_CAPABILITY,
  PAGE_QUIZ_CONFIG,
} from "@/lib/reading-passage-prompts";
import { AnswerSelectionFollowUpPopover } from "./AnswerSelectionFollowUpPopover";
import { CompanionFooterSlot } from "./CompanionFooterSlot";
import { FormulaAnatomyHost } from "@/features/formula-anatomy/components/FormulaAnatomyHost";
import type { FastAskUpgradeAction } from "./FastAskThread";
const ExperienceQuickHooksCard = dynamic(
  () => import("./ExperienceQuickHooksCard").then((module) => module.ExperienceQuickHooksCard),
  { ssr: false },
);
const FastAskThread = dynamic(
  () => import("./FastAskThread").then((module) => module.FastAskThread),
  { ssr: false },
);
import { FeynmanTriggerButton } from "@/features/feynman/FeynmanTriggerButton";
import { dispatchOpenFeynmanRubric } from "@/features/feynman/events";
import { useReadingFastAsk } from "./useReadingFastAsk";
import {
  SAMPLE_DEMO_ASK_EVENT,
  useHasConfiguredModel,
} from "./sample-demo-events";
import {
  OPEN_SOCRATIC_DRILL_EVENT,
  type OpenSocraticDrillDetail,
} from "@/features/pedagogy/model/socratic-drill";
import { updateAccountLearningProfile } from "@/features/pedagogy/store/cognitive-profile-store";

const SocraticDrillDrawer = dynamic(
  () => import("@/features/pedagogy/components/SocraticDrillDrawer").then((module) => module.SocraticDrillDrawer),
  { ssr: false },
);

function CompanionBriefSkeleton() {
  return (
    <div
      aria-hidden="true"
      className="m-3 space-y-2.5 rounded-xl border border-[var(--border)] bg-[var(--card)] p-4"
    >
      <div className="h-4 w-1/2 rounded bg-[var(--secondary)]" />
      <div className="h-16 rounded-lg bg-[var(--secondary)]" />
    </div>
  );
}

function CompanionShowcaseSkeleton() {
  return (
    <div
      aria-hidden="true"
      className="m-3 min-h-[280px] space-y-3 rounded-xl border border-[var(--border)] bg-[var(--card)] p-4"
    >
      <div className="h-5 w-2/3 rounded bg-[var(--secondary)]" />
      <div className="h-24 rounded-lg bg-[var(--secondary)]" />
      <div className="h-24 rounded-lg bg-[var(--secondary)]" />
    </div>
  );
}

function CompanionComposerSkeleton() {
  return (
    <div
      aria-hidden="true"
      className="mx-4 mb-3 h-[88px] rounded-xl border border-[var(--border)] bg-[var(--card)] p-3"
    >
      <div className="h-full rounded-lg bg-[var(--secondary)]" />
    </div>
  );
}

function CompanionMessagesSkeleton() {
  return (
    <div aria-hidden="true" className="min-h-[280px] space-y-3 px-2 py-3">
      <div className="ml-auto h-14 w-3/4 rounded-xl border border-[var(--border)] bg-[var(--card)]" />
      <div className="h-28 w-5/6 rounded-xl border border-[var(--border)] bg-[var(--card)]" />
    </div>
  );
}

const ReadingActiveBriefCard = dynamic(
  () => import("./ReadingActiveBriefCard").then((module) => module.ReadingActiveBriefCard),
  { ssr: false, loading: () => <CompanionBriefSkeleton /> },
);
const SampleExperienceShowcase = dynamic(
  () => import("./SampleExperienceShowcase").then((module) => module.SampleExperienceShowcase),
  { ssr: false, loading: () => <CompanionShowcaseSkeleton /> },
);
const SampleDemoChatView = dynamic(
  () => import("./SampleDemoChatView").then((module) => module.SampleDemoChatView),
  { ssr: false, loading: () => <CompanionShowcaseSkeleton /> },
);
const VideoStudyComposer = dynamic(
  () => import("./VideoStudyComposer").then((module) => module.VideoStudyComposer),
  { ssr: false, loading: () => <CompanionComposerSkeleton /> },
);

const ReadingComposer = dynamic(
  () => import("./ReadingComposer").then(module => module.ReadingComposer),
  { ssr: false, loading: () => <CompanionComposerSkeleton /> },
);
import { CompanionGuideEmptyState, CompanionWelcome } from "./WorkspaceChrome";
import {
  useWorkspaceMenuSection,
  type WorkspaceMenuItem,
} from "@/components/reading/workspace-menu-context";

const ChatMessageList = dynamic(
  () => import("@/features/chat/messages").then(module => module.ChatMessageList),
  { ssr: false, loading: () => <CompanionMessagesSkeleton /> },
);
const InlineModelConnectModal = dynamic(
  () => import("./InlineModelConnectModal").then(module => module.InlineModelConnectModal),
  { ssr: false },
);

const SaveToNotebookModal = dynamic(
  () => import("@/components/notebook/SaveToNotebookModal"),
  { ssr: false },
);

const COMPOSER_FADE =
  "linear-gradient(to bottom, currentColor calc(100% - 32px), transparent)";

export const ReadingCompanion = memo(function ReadingCompanion({
  docked = true,
  briefSession,
  revision,
  onCloseSheet,
  density = "compact",
  workspaceId,
  routeSessionId,
  material,
  unit,
  activeConversation,
  linkedSessionIds,
  activeLocator,
  pageStore,
  selection,
  onClearSelection,
  onOpenLinker,
  prefillInputRef,
  scopePageRange,
  head,
  onJumpToLocator,
  onJumpToCitation,
  onAddMaterial,
}: {
  docked?: boolean;
  briefSession?: BriefSession;
  revision?: number;
  onCloseSheet?: () => void;
  density?: "prose" | "compact";
  workspaceId: string;
  /** The route's session must hydrate before a billed suggestion is requested. */
  routeSessionId: string | null;
  /** The material currently open in the reader, if any. */
  material: ReadingLibraryMaterial | null;
  unit?: UnitKind;
  activeConversation: ReadingConversation | null;
  /** Conversations pinned as extra context for every turn. */
  linkedSessionIds: string[];
  /** Where the reader is, used to write a placeholder about this page. */
  activeLocator: number;
  pageStore?: ReadingLocatorStore;
  selection: { quote: string; locator: number } | null;
  onClearSelection: () => void;
  onOpenLinker: () => void;
  prefillInputRef: React.MutableRefObject<((text: string) => void) | null>;
  /** Pages of the section in view, for the composer's scope chip. */
  scopePageRange?: SearchScopeRange | null;
  /** The sheet's own header, with the companion's controls. */
  head?: React.ReactNode;
  onJumpToLocator?: (locator: number, quote?: string, bbox?: number[]) => void;
  onJumpToCitation?: JumpToCitationHandler;
  onAddMaterial?: () => void;
}) {
  const { t, i18n } = useTranslation();
  const lang: "zh" | "en" = (i18n?.language || "zh").toLowerCase().startsWith("en")
    ? "en"
    : "zh";
  const tabId = useId();
  const isVideo=material?.source_kind==="youtube" || material?.render_mode==="video";
  const {
    state,
    sendMessage,
    submitUserReply,
    regenerateLastMessage,
    resendLastMessage,
    deleteTurn,
    editMessage,
    discardFailedSubmission,
    retryFailedSubmission,
    switchBranch,
    loadMessageTrace,
    releaseMessageTrace,
  } = useChatStateAdapter();
  const confirmResearchOutline = useResearchOutlineContinuation();

  const readingActions = useReadingActions();
  const sampleKind = detectSampleMaterialKind(material?.filename, material?.title);
  const isExperienceChapter = isExperienceChapterKind(sampleKind);
  const isLegacySample = Boolean(sampleKind && !isExperienceChapter);
  const [companionTab, setCompanionTab] = useState<"chat" | "brief">(() =>
    isLegacySample ? "brief" : "chat",
  );
  const {
    gear: askGear,
    setGear: setAskGear,
    turns: fastTurns,
    isStreaming: isFastStreaming,
    submitFastAsk,
    retryFastAsk,
    cancelFastAsk,
    rateTurn: rateFastTurn,
    clearTurns: clearFastTurns,
  } = useReadingFastAsk({
    materialId: material?.material_id,
    parentSessionId: state.sessionId ?? routeSessionId,
    language: lang,
    sampleKind,
    fallbackErrorText: t("readingSpeed.fastAsk.errorFallback"),
  });
  const userToggledTabRef = useRef(false);
  const followDeepStreamRef = useRef(false);
  const [autoTriggerBrief, setAutoTriggerBrief] = useState(false);
  const [drillRange, setDrillRange] = useState<{ pageFrom: number; pageTo: number } | null>(null);
  const [hasDrillNodes, setHasDrillNodes] = useState(false);
  const hasConfiguredModel = useHasConfiguredModel();
  const [connectModalTab, setConnectModalTab] = useState<"apikey" | "local" | null>(null);
  const [sampleSnipDemo, setSampleSnipDemo] = useState<SampleSnipDemoPayload | null>(() =>
    sampleKind ? getRecentSampleFormulaSnip() : null,
  );

  const prevMaterialTabIdRef = useRef<string | undefined>(material?.material_id);
  useEffect(() => {
    const nextMid = material?.material_id;
    if (prevMaterialTabIdRef.current !== nextMid) {
      prevMaterialTabIdRef.current = nextMid;
      userToggledTabRef.current = false;
      if (isExperienceChapter) {
        setCompanionTab("chat");
      } else if (isLegacySample) {
        setCompanionTab("brief");
      }
    }
  }, [isExperienceChapter, isLegacySample, material?.material_id]);

  // Land immediately on the Progressive Guide when opening a Sample Pack (or Zero-Key Brief when no model is configured).
  useEffect(() => {
    if (!material || isVideo || hasConfiguredModel !== false) return;
    if (
      !sampleKind &&
      !selection?.quote &&
      state.messages.length === 0 &&
      fastTurns.length === 0 &&
      !hasDrillNodes &&
      !userToggledTabRef.current
    ) {
      setCompanionTab("brief");
    }
  }, [fastTurns.length, hasConfiguredModel, hasDrillNodes, isVideo, material, sampleKind, selection?.quote, state.messages.length]);

  useEffect(() => {
    if (!sampleKind || hasConfiguredModel !== false) return;
    const onDemoAsk = () => {
      userToggledTabRef.current = true;
      setCompanionTab("chat");
    };
    window.addEventListener(SAMPLE_DEMO_ASK_EVENT, onDemoAsk);
    return () => window.removeEventListener(SAMPLE_DEMO_ASK_EVENT, onDemoAsk);
  }, [hasConfiguredModel, sampleKind]);

  useEffect(() => {
    if (!material || isVideo || !isLegacySample || state.messages.length > 0 || userToggledTabRef.current) {
      return;
    }
    if (!selection?.quote || hasConfiguredModel !== true) {
      setCompanionTab("brief");
    }
  }, [hasConfiguredModel, isLegacySample, isVideo, material, selection?.quote, state.messages.length]);

  useEffect(() => {
    const onOpenDrill = (event: Event) => {
      const detail = (event as CustomEvent<OpenSocraticDrillDetail | undefined>).detail;
      const from = Math.max(1, Math.floor(detail?.pageFrom ?? activeLocator ?? 1));
      const to = Math.max(from, Math.floor(detail?.pageTo ?? from));
      setDrillRange({ pageFrom: from, pageTo: to });
    };
    window.addEventListener(OPEN_SOCRATIC_DRILL_EVENT, onOpenDrill);
    return () => window.removeEventListener(OPEN_SOCRATIC_DRILL_EVENT, onOpenDrill);
  }, [activeLocator]);

  useEffect(() => {
    if (!isLegacySample) return;
    const onSampleSnip = (event: Event) => {
      const detail = (event as CustomEvent<SampleSnipDemoPayload>).detail;
      if (!detail) return;
      setSampleSnipDemo(detail);
      if (hasConfiguredModel !== true) {
        setCompanionTab("brief");
      }
    };
    window.addEventListener(SAMPLE_FORMULA_SNIP_EVENT, onSampleSnip);
    return () => window.removeEventListener(SAMPLE_FORMULA_SNIP_EVENT, onSampleSnip);
  }, [hasConfiguredModel, isLegacySample]);
  const [dismissedSectionKeys, setDismissedSectionKeys] = useState<Set<string>>(() => new Set());
  const [turnsOpen, setTurnsOpen] = useState(false);
  const [showSaveModal, setShowSaveModal] = useState<boolean | null>(null);
  const [viewerOpen, setViewerOpen] = useState(false);
  const viewerPanelRef = useRef<SessionViewerPanelHandle | null>(null);

  const currentPage = Math.max(1, Math.floor(activeLocator || 1));
  // Only the page link follows every viewport notification. The composer and
  // section lookups keep the workspace's settled-page cadence.
  const pageLink = (page: number) => {
    const label = t("{{unit}} {{locator}}", {
      unit: t(unitLabel(unit ?? (material?.render_mode === "pdf" ? "page" : "section"))),
      locator: page,
    });
    return (
      <button type="button" onClick={() => onJumpToLocator?.(page)}
        disabled={!onJumpToLocator} aria-label={t("reader.margin.jump", { page: label })}
        className="inline-flex min-h-11 shrink-0 items-center gap-1.5 whitespace-nowrap text-xs tabular-nums text-muted-foreground hover:text-primary">
        {label}
      </button>
    );
  };
  const sectionCheckpointKey =
    !isVideo && material && scopePageRange && scopePageRange.pageTo > scopePageRange.pageFrom
      ? `${material.material_id}:${scopePageRange.pageFrom}-${scopePageRange.pageTo}`
      : "";
  const [visitedEarlierKey, setVisitedEarlierKey] = useState("");
  const [sectionReadyKey, setSectionReadyKey] = useState("");
  if (
    sectionCheckpointKey &&
    scopePageRange &&
    currentPage >= scopePageRange.pageFrom &&
    currentPage < scopePageRange.pageTo &&
    visitedEarlierKey !== sectionCheckpointKey
  ) {
    setVisitedEarlierKey(sectionCheckpointKey);
  }
  if (
    sectionReadyKey &&
    (!sectionCheckpointKey ||
      !scopePageRange ||
      currentPage !== scopePageRange.pageTo ||
      sectionReadyKey !== sectionCheckpointKey)
  ) {
    setSectionReadyKey("");
  }
  useEffect(() => {
    if (
      !sectionCheckpointKey ||
      !scopePageRange ||
      currentPage !== scopePageRange.pageTo ||
      visitedEarlierKey === sectionCheckpointKey ||
      sectionReadyKey === sectionCheckpointKey
    ) {
      return;
    }
    const timer = window.setTimeout(() => {
      setSectionReadyKey(sectionCheckpointKey);
    }, 12000);
    return () => window.clearTimeout(timer);
  }, [
    currentPage,
    scopePageRange,
    sectionCheckpointKey,
    sectionReadyKey,
    visitedEarlierKey,
  ]);
  const showSectionEndCheckpoint = Boolean(
    sectionCheckpointKey &&
      companionTab === "chat" &&
      scopePageRange &&
      currentPage === scopePageRange.pageTo &&
      (visitedEarlierKey === sectionCheckpointKey ||
        sectionReadyKey === sectionCheckpointKey) &&
      !dismissedSectionKeys.has(sectionCheckpointKey),
  );

  useEffect(() => {
    if (!selection?.quote) return;
    const isZeroKeySampleSnip = Boolean(
      sampleKind &&
        hasConfiguredModel !== true &&
        /^\[p\.\d+\]$/.test(selection.quote.trim()),
    );
    if (!isZeroKeySampleSnip) {
      setCompanionTab("chat");
    }
  }, [hasConfiguredModel, sampleKind, selection?.quote]);

  useEffect(() => {
    const onReaderAsk = (event: Event) => {
      const detail = (
        event as CustomEvent<{
          quote?: string;
          attachments?: unknown[];
          breakdown?: boolean;
          prefillOnly?: boolean;
        }>
      ).detail;
      const isZeroKeySampleSnip = Boolean(
        isLegacySample &&
          hasConfiguredModel !== true &&
          (detail?.attachments?.length || /^\[p\.\d+\]$/.test(String(detail?.quote || "").trim())),
      );
      if (isZeroKeySampleSnip) {
        setCompanionTab("brief");
        return;
      }
      setCompanionTab("chat");
      if (detail?.breakdown && !detail?.prefillOnly && hasConfiguredModel !== false) {
        // One-click breakdowns stream into the deep ChatMessageList thread, so switch
        // the composer gear to deep and keep ChatMessageList framed above any drill tree.
        setAskGear("deep");
        followDeepStreamRef.current = true;
      }
    };
    window.addEventListener(READER_ASK_EVENT, onReaderAsk);
    return () => window.removeEventListener(READER_ASK_EVENT, onReaderAsk);
  }, [hasConfiguredModel, isLegacySample, setAskGear]);

  useEffect(() => {
    const onFastFollowUp = (event: Event) => {
      const detail = (event as CustomEvent<FastAskFollowUpDetail>).detail;
      if (!detail?.question?.trim()) return;
      userToggledTabRef.current = true;
      setCompanionTab("chat");
      const targetLocator = Math.max(1, Math.floor(detail.locator || currentPage));
      const anchor: FastAskAnchorRef | null =
        detail.anchorId && material?.material_id && detail.rects?.length
          ? {
              anchorId: detail.anchorId,
              materialId: material.material_id,
              locator: targetLocator,
              rects: detail.rects,
              quote: detail.quote ?? "",
            }
          : null;

      if (askGear === "fast" || detail.forceFast) {
        void submitFastAsk({
          question: detail.question,
          contextExcerpt: detail.quote,
          locator: targetLocator,
          anchor,
          imageBase64: detail.imageBase64,
          imageMimeType: detail.imageMimeType,
          imagePreviewDataUrl: detail.imageDataUrl,
        });
        return;
      }

      setReadingViewport({ locator: targetLocator, selection: detail.quote ?? "" });
      const scopeKind = readSearchScope();
      sendMessage(
        detail.question,
        detail.imageBase64
          ? [
              {
                type: "image",
                filename: `page-${targetLocator}-snip.png`,
                base64: detail.imageBase64,
                mime_type: detail.imageMimeType ?? "image/png",
              },
            ]
          : undefined,
        {
          search_scope: buildSearchScopePayload(
            scopeKind,
            scopeKind === "section" ? scopePageRange : null,
          ),
        },
        undefined,
        linkedSessionIds,
      );
      window.setTimeout(() => setReadingViewport({ selection: "" }), 0);
    };
    window.addEventListener(READER_FAST_FOLLOWUP_EVENT, onFastFollowUp);
    return () => window.removeEventListener(READER_FAST_FOLLOWUP_EVENT, onFastFollowUp);
  }, [
    askGear,
    currentPage,
    linkedSessionIds,
    material?.material_id,
    scopePageRange,
    sendMessage,
    submitFastAsk,
  ]);

  const handleJumpToAmberAnchor = useCallback(
    (anchor: FastAskAnchorRef) => {
      if (anchor.anchorId) {
        focusAmberAnchor(anchor, { skipReaderJump: Boolean(onJumpToLocator) });
      }
      const firstRect = anchor.rects?.[0];
      onJumpToLocator?.(
        anchor.locator,
        anchor.quote || undefined,
        firstRect
          ? [firstRect[0] * 1000, firstRect[1] * 1000, firstRect[2] * 1000, firstRect[3] * 1000]
          : undefined,
      );
    },
    [onJumpToLocator],
  );

  const handleTriggerExperienceHook = useCallback(
    (hook: ExperienceQuickHook) => {
      userToggledTabRef.current = true;
      setCompanionTab("chat");
      const prompt = lang === "zh" ? hook.promptZh : hook.promptEn;
      const quote = lang === "zh" ? hook.highlightQuoteZh : hook.highlightQuoteEn;
      const anchorId = createAmberAnchorId();
      const targetRect = lang === "zh" ? hook.highlightRectZh : hook.highlightRectEn;
      const anchor: FastAskAnchorRef | null = material?.material_id
        ? {
            anchorId,
            materialId: material.material_id,
            locator: hook.locator,
            rects: [targetRect],
            quote,
          }
        : null;
      if (anchor) {
        saveAmberAnchor({
          ...anchor,
          question: prompt,
          source: "hook",
          createdAt: Date.now(),
        });
        focusAmberAnchor(anchor, { skipReaderJump: Boolean(onJumpToLocator) });
      }
      onJumpToLocator?.(
        hook.locator,
        quote,
        [targetRect[0] * 1000, targetRect[1] * 1000, targetRect[2] * 1000, targetRect[3] * 1000],
      );
      void submitFastAsk({
        question: prompt,
        contextExcerpt: quote,
        locator: hook.locator,
        anchor,
      });
    },
    [lang, material?.material_id, onJumpToLocator, submitFastAsk],
  );

  const handleAskPrereqConcept = useCallback(
    (concept: PrereqConcept, turn: FastAskTurn) => {
      void submitFastAsk({
        question: concept.question,
        contextExcerpt: turn.contextExcerpt,
        locator: turn.locator,
        anchor: turn.anchor ?? null,
      });
    },
    [submitFastAsk],
  );

  const handleRephraseFastTurn = useCallback(
    (turn: FastAskTurn) => {
      const prompt = t("readingSpeed.fastAsk.rephrasePrompt", {
        question: turn.question,
      });
      void submitFastAsk({
        question: prompt,
        contextExcerpt: turn.contextExcerpt,
        locator: turn.locator,
        anchor: turn.anchor ?? null,
      });
    },
    [submitFastAsk, t],
  );

  const handleAnswerSelectionFollowUp = useCallback(
    (quote: string, prompt: string) => {
      if (askGear === "fast") {
        void submitFastAsk({
          question: prompt,
          contextExcerpt: quote,
          locator: currentPage,
        });
        return;
      }
      setReadingViewport({ locator: currentPage, selection: quote });
      const scopeKind = readSearchScope();
      sendMessage(
        prompt,
        undefined,
        {
          search_scope: buildSearchScopePayload(
            scopeKind,
            scopeKind === "section" ? scopePageRange : null,
          ),
        },
        undefined,
        linkedSessionIds,
      );
      window.setTimeout(() => setReadingViewport({ selection: "" }), 0);
    },
    [askGear, currentPage, linkedSessionIds, scopePageRange, sendMessage, submitFastAsk],
  );

  // Attachment cards were rendered without a click handler here, so a
  // generated file or image in the transcript simply did nothing when
  // clicked. The viewer panel below is already mounted; this opens the
  // attachment in it, the same way chat does.
  const handlePreviewMessageAttachment = useCallback(
    (attachment: MessageAttachment) => {
      viewerPanelRef.current?.openFileTab(attachment);
    },
    [],
  );

  const closeTurns = useCallback(() => setTurnsOpen(false), []);

  const turnsRef = useMenuPopover<HTMLDivElement>(turnsOpen, setTurnsOpen);
  const sheet = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const root = sheet.current;
    if (docked || !root || !onCloseSheet) return;
    const trigger = document.querySelector<HTMLElement>("[data-companion-trigger]");
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const unregister = registerOverlay({ root, modal: true, depth: 0, onEscape: onCloseSheet });
    root.focus({ preventScroll: true });
    return () => {
      unregister();
      if (root.contains(document.activeElement) || document.activeElement === document.body) {
        const target = previous?.isConnected && previous !== document.body ? previous : trigger;
        target?.focus({ preventScroll: true });
      }
    };
  }, [docked, onCloseSheet]);

  // "Ask a follow-up" on a card: the passage it answered becomes the quoted
  // context of the next question, exactly as "Ask about this" does from the
  // document. A card with no passage (a quiz on the page) just focuses the box.
  const followUpCard = useCallback(
    (card: ReadingActionCard) => {
      if (card.quote) {
        window.dispatchEvent(
          new CustomEvent(READER_ASK_EVENT, {
            detail: { quote: card.quote, locator: card.locator },
          }),
        );
        return;
      }
      focusReadingComposer();
    },
    [],
  );
  const hasCards = Boolean(readingActions?.cards.length);

  /* ── Transcript scrolling ────────────────────────────────────────────
     The pin-to-bottom hook /chat uses. The companion used to be a bare
     `overflow-y-auto`, so a streaming reply grew below the fold while the
     viewport sat still and the answer looked like it had stopped. */
  const { ref: composerBoxRef, height: composerHeight } =
    useMeasuredHeight<HTMLDivElement>();
  const lastMessage = state.messages[state.messages.length - 1];
  const lastFastTurn = fastTurns[fastTurns.length - 1];
  const hasFastContentBelow = fastTurns.length > 0 || hasDrillNodes;
  const deepOwnsScroll =
    hasFastContentBelow &&
    (state.isStreaming || (askGear === "deep" && state.messages.length > 0));
  const chatListEndRef = useRef<HTMLDivElement | null>(null);
  const {
    containerRef: messagesContainerRef,
    endRef: messagesEndRef,
    shouldAutoScrollRef,
    isScrolledAway,
    scrollToBottom,
    handleScroll: handleMessagesScroll,
  } = useChatAutoScroll({
    hasMessages: !deepOwnsScroll && (state.messages.length > 0 || hasFastContentBelow),
    isStreaming: deepOwnsScroll ? false : (state.isStreaming || isFastStreaming),
    composerHeight,
    messageCount: state.messages.length + fastTurns.length,
    lastMessageContent: `${lastMessage?.content ?? ""}::${lastFastTurn?.answer ?? ""}`,
    lastEventCount: lastMessage?.events?.length,
  });

  const syncedRouteSessionRef = useRef<string | null>(null);
  const computeDeepStreamTargetTop = useCallback((): number | null => {
    const container = messagesContainerRef.current;
    const endNode = chatListEndRef.current;
    if (!container || !endNode) return null;
    const containerRect = container.getBoundingClientRect();
    const endRect = endNode.getBoundingClientRect();
    return Math.max(
      0,
      container.scrollTop + (endRect.bottom - containerRect.bottom) + 72,
    );
  }, [messagesContainerRef]);

  const scrollToDeepEnd = useCallback(() => {
    const container = messagesContainerRef.current;
    const targetTop = computeDeepStreamTargetTop();
    if (!container || targetTop === null) return;
    container.scrollTop = targetTop;
  }, [computeDeepStreamTargetTop, messagesContainerRef]);

  // When opening a saved reading conversation (e.g. a breakdown session clicked from
  // Chat History), switch into deep gear and frame ChatMessageList instead of scrolling
  // past it onto an older persisted drill tree.
  useEffect(() => {
    if (!routeSessionId || state.messages.length === 0) return;
    if (syncedRouteSessionRef.current === routeSessionId) return;
    syncedRouteSessionRef.current = routeSessionId;
    setAskGear("deep");
    if (hasFastContentBelow) {
      shouldAutoScrollRef.current = false;
      window.requestAnimationFrame(() => scrollToDeepEnd());
    }
  }, [
    hasFastContentBelow,
    routeSessionId,
    scrollToDeepEnd,
    setAskGear,
    shouldAutoScrollRef,
    state.messages.length,
  ]);

  const handleCompanionScroll = useCallback(() => {
    handleMessagesScroll();
    if (!followDeepStreamRef.current) return;
    const container = messagesContainerRef.current;
    const targetTop = computeDeepStreamTargetTop();
    if (!container || targetTop === null) return;
    // Release deep-stream auto-follow immediately if the user scrolls upward to read earlier turns.
    if (container.scrollTop < targetTop - 48) {
      followDeepStreamRef.current = false;
    }
  }, [computeDeepStreamTargetTop, handleMessagesScroll, messagesContainerRef]);

  // Arm auto-scroll ONCE at stream start so manual scroll-up is always respected.
  useEffect(() => {
    if (!state.isStreaming && !isFastStreaming) {
      followDeepStreamRef.current = false;
      return;
    }
    const container = messagesContainerRef.current;
    if (!container) return;
    if (state.isStreaming && hasFastContentBelow && chatListEndRef.current) {
      // Keep the deep answer in view above older FastAskThread/DrillTree cards without fighting useChatAutoScroll.
      shouldAutoScrollRef.current = false;
      followDeepStreamRef.current = true;
      scrollToDeepEnd();
      return;
    }
    followDeepStreamRef.current = false;
    shouldAutoScrollRef.current = true;
    container.scrollTop = container.scrollHeight;
  }, [
    hasFastContentBelow,
    isFastStreaming,
    messagesContainerRef,
    scrollToDeepEnd,
    shouldAutoScrollRef,
    state.isStreaming,
  ]);

  // Follow newly streamed deep-derivation tokens only while the user hasn't scrolled away.
  useEffect(() => {
    if (!state.isStreaming || !followDeepStreamRef.current || !hasFastContentBelow) {
      return;
    }
    scrollToDeepEnd();
  }, [
    hasFastContentBelow,
    lastMessage?.content,
    scrollToDeepEnd,
    state.isStreaming,
  ]);

  // Re-anchor deep messages once persisted drill nodes finish hydrating below ChatMessageList.
  useEffect(() => {
    if (!hasFastContentBelow || askGear !== "deep" || state.messages.length === 0) return;
    shouldAutoScrollRef.current = false;
    const raf = window.requestAnimationFrame(() => scrollToDeepEnd());
    return () => window.cancelAnimationFrame(raf);
  }, [
    askGear,
    hasFastContentBelow,
    scrollToDeepEnd,
    shouldAutoScrollRef,
    state.messages.length,
  ]);

  const handleUpgradeFastTurn = useCallback(
    (action: FastAskUpgradeAction, turn: FastAskTurn) => {
      if (state.isStreaming) return;
      const scopeKind = readSearchScope();
      const searchScopePayload = buildSearchScopePayload(
        scopeKind,
        scopeKind === "section" ? scopePageRange : null,
      );
      setReadingViewport({
        locator: turn.locator,
        selection: turn.contextExcerpt ?? "",
      });
      const snipAttachments = turn.imageBase64
        ? [
            {
              type: "image" as const,
              filename: `page-${turn.locator}-snip.png`,
              base64: turn.imageBase64,
              mime_type: turn.imageMimeType ?? "image/png",
            },
          ]
        : undefined;
      if (action === "quiz") {
        const prompt = t("readingSpeed.fastAsk.upgradeQuizPrompt", {
          page: turn.locator,
          question: turn.question,
        });
        sendMessage(
          prompt,
          snipAttachments,
          { ...PAGE_QUIZ_CONFIG, search_scope: searchScopePayload },
          undefined,
          linkedSessionIds,
          { capability: PAGE_QUIZ_CAPABILITY },
        );
      } else if (action === "visual") {
        const prompt = t("readingSpeed.fastAsk.upgradeVisualPrompt", {
          page: turn.locator,
          question: turn.question,
        });
        sendMessage(
          prompt,
          snipAttachments,
          { search_scope: searchScopePayload },
          undefined,
          linkedSessionIds,
          { capability: "visualize" },
        );
      } else {
        const prompt = t("readingSpeed.fastAsk.upgradeDerivationPrompt", {
          page: turn.locator,
          question: turn.question,
        });
        sendMessage(
          prompt,
          snipAttachments,
          { search_scope: searchScopePayload },
          undefined,
          linkedSessionIds,
        );
      }
      shouldAutoScrollRef.current = true;
      window.setTimeout(() => setReadingViewport({ selection: "" }), 0);
    },
    [
      linkedSessionIds,
      scopePageRange,
      sendMessage,
      shouldAutoScrollRef,
      state.isStreaming,
      t,
    ],
  );

  /* ── Going back through a long conversation ──────────────────────────
     Same model as /chat's turn rail, different presentation: that rail
     needs a 52 px gutter it will never get in a 380 px panel, so the
     questions are listed in the header menu instead. */
  const chatOutline = useMemo(
    () => buildChatOutline(state.messages, state.selectedBranches),
    [state.messages, state.selectedBranches],
  );

  const jumpToTurn = useCallback(
    (key: string) => {
      const container = messagesContainerRef.current;
      if (scrollToChatTurn(container, key, { topOffset: 12 })) {
        // Release the pin, or the next streamed delta snaps the reader back.
        shouldAutoScrollRef.current = false;
      }
    },
    [messagesContainerRef, shouldAutoScrollRef],
  );

  /* ── The line above the composer ─────────────────────────────────────
     Use the static placeholder on open, restore, page changes and selection.
     A cosmetic suggestion must not silently start a billed model request. */
  const messageCount = state.messages.length;
  const askHint = useReadingAskHint({
    workspaceId,
    materialId: material?.material_id ?? "",
    materialReady: material?.status === "ready",
    routeSessionId,
    sessionId: state.sessionId,
    isStreaming: state.isStreaming,
    messageCount,
    locator: activeLocator,
    selection: selection?.quote ?? "",
  });

  const hasMessages = messageCount > 0;

  /* ── Session-level actions, the same three /chat puts in its header ── */
  const { modalMessages: chatSaveMessages, payload: chatSavePayload } =
    useMemo(
      () =>
        buildConversationNotebookSave(state.messages, {
          source: "immersive_reading",
          fallbackTitle: material?.title || "Reading conversation",
          activeCapability: state.activeCapability,
          language: state.language,
          sessionId: state.sessionId,
        }),
      [
        material?.title,
        state.activeCapability,
        state.language,
        state.messages,
        state.sessionId,
      ],
    );

  const sessionActivity = useMemo(
    () => buildSessionActivity(state.messages),
    [state.messages],
  );

  const downloadMarkdown = useCallback(async () => {
    if (!state.messages.length) return;
    const { downloadChatMarkdown } = await import("@/lib/chat-export");
    downloadChatMarkdown(state.messages, {
      title:
        activeConversation?.title ||
        material?.title ||
        t("Reading conversation"),
    });
  }, [activeConversation?.title, material?.title, state.messages, t]);

  // Handed to the workspace's single ⋯. Only the question list stays here: it
  // is a long, scrolling list, and it belongs over the conversation it jumps
  // through rather than under the top bar's corner.
  const menuItems = useMemo<WorkspaceMenuItem[]>(() => {
    const items: WorkspaceMenuItem[] = [
      {
        key: "save",
        icon: BookmarkPlus,
        label: t("Save to Notebook"),
        disabled: !chatSavePayload,
        onSelect: () => setShowSaveModal(true),
      },
      {
        key: "markdown",
        icon: Download,
        label: t("Download Markdown"),
        disabled: !hasMessages,
        onSelect: downloadMarkdown,
      },
      {
        key: "activity",
        icon: PanelRight,
        label: t("Activity"),
        onSelect: () => setViewerOpen(true),
      },
      {
        key: "link",
        icon: Link2,
        label: t("Link earlier reading conversations"),
        // A link is stored on the conversation, so there has to be one.
        hint: !activeConversation
          ? t("Send a message first, then link earlier reading conversations")
          : linkedSessionIds.length
            ? t("Using {{count}} linked conversations as context", {
                count: linkedSessionIds.length,
              })
            : undefined,
        disabled: !activeConversation,
        onSelect: onOpenLinker,
      },
    ];
    if (chatOutline.length > 1) {
      items.push({
        key: "turns",
        icon: ListOrdered,
        label: t("Jump to a question"),
        onSelect: () => setTurnsOpen(true),
      });
    }
    return items;
  }, [
    activeConversation,
    chatOutline.length,
    chatSavePayload,
    downloadMarkdown,
    hasMessages,
    linkedSessionIds.length,
    onOpenLinker,
    t,
  ]);
  useWorkspaceMenuSection("conversation", menuItems);

  const copyAssistantMessage = useCallback(
    (content: string) => copyText(content),
    [],
  );

  const handleRegenerateMessage = useCallback(
    (options?: { strictAnswerReview?: boolean }) => {
      if (options?.strictAnswerReview) {
        if (state.isStreaming) return;
        const lastUser = [...state.messages].reverse().find((m) => m.role === "user");
        if (lastUser) {
          const snap = lastUser.requestSnapshot;
          const baseConfig = snap?.config ? { ...snap.config } : {};
          sendMessage(
            lastUser.content,
            undefined,
            { ...baseConfig, strict_answer_review: true },
            snap?.notebookReferences,
            snap?.historyReferences,
            {
              bookReferences: snap?.bookReferences,
              readingReferences: snap?.readingReferences,
              ...(lastUser.parentMessageId !== undefined
                ? { parentMessageId: lastUser.parentMessageId }
                : {}),
              capability: snap?.capability ?? lastUser.capability ?? undefined,
            },
            snap?.questionNotebookReferences,
            undefined,
            snap?.memoryReferences,
          );
          shouldAutoScrollRef.current = true;
          return;
        }
      }
      regenerateLastMessage();
    },
    [
      regenerateLastMessage,
      sendMessage,
      shouldAutoScrollRef,
      state.isStreaming,
      state.messages,
    ],
  );

  return (
    <div
      ref={sheet}
      data-companion-mode={docked ? "docked" : "sheet"}
      role={docked ? "region" : "dialog"}
      tabIndex={docked ? undefined : -1}
      aria-modal={docked ? undefined : true}
      aria-label={t("Reading companion")}
      onKeyDown={event => {
        const root = event.currentTarget;
        if (docked || event.key !== "Tab" || !isTopOverlay(root)) return;
        const stops = [...root.querySelectorAll<HTMLElement>(
          'button, input, textarea, select, a[href], [tabindex], [contenteditable="true"]',
        )].filter(el => el.tabIndex >= 0 && !el.matches(":disabled") && el.getClientRects().length);
        const edge = event.shiftKey ? stops[0] : stops.at(-1);
        if (!stops.length || document.activeElement === edge || document.activeElement === root) {
          event.preventDefault();
          ((event.shiftKey ? stops.at(-1) : stops[0]) ?? root).focus();
        }
      }}
      className={`flex min-h-0 min-w-0 flex-col bg-card ${docked
        ? "border-l border-border xl:static xl:w-auto xl:shadow-none"
        : "absolute inset-y-0 right-0 z-30 w-[min(420px,100%)] border-l border-border"}`}
    >
      {!docked && <button type="button" aria-label={t("Close panels")} onClick={onCloseSheet}
        className="flex size-11 shrink-0 items-center justify-center self-end rounded-lg hover:bg-secondary">
        <X size={16} aria-hidden />
      </button>}
      {/* No header of its own: the workspace bar above already names this
          column, and its actions live there (new conversation, quiz) or in
          the workspace ⋯ (save, export, link). The question list is the one
          thing that still opens here, over the conversation it jumps through. */}
      {head}
      {material && !isVideo && (
        <div className="flex min-h-12 shrink-0 items-center justify-between gap-2 border-b border-border px-5">
          <div role="tablist" aria-label={t("closedLoop.companionModeTabsLabel")}
            className="flex min-w-0 items-center gap-5"
            onKeyDown={event => {
              const keys = ["ArrowLeft", "ArrowRight", "Home", "End"];
              if (!keys.includes(event.key)) return;
              event.preventDefault();
              const tabs = event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]');
              const next = event.key === "Home" ? 0 : event.key === "End" ? 1 : companionTab === "chat" ? 1 : 0;
              tabs[next]?.focus();
              tabs[next]?.click();
            }}>
            {(["chat", "brief"] as const).map(tab => (
              <button
                key={tab}
                id={`${tabId}-${tab}`}
                type="button"
                role="tab"
                data-testid={`reading-companion-tab-${tab}`}
                aria-selected={companionTab === tab}
                aria-controls={`${tabId}-panel`}
                tabIndex={companionTab === tab ? 0 : -1}
                onClick={() => {
                  userToggledTabRef.current = true;
                  setAutoTriggerBrief(false);
                  setCompanionTab(tab);
                }}
                className="min-h-12 border-b-2 border-transparent px-0.5 text-sm font-medium text-muted-foreground hover:text-foreground aria-selected:border-primary aria-selected:text-foreground"
              >
                {tab === "chat" ? t("closedLoop.companionTabChat") : sampleKind
                  ? t("sampleShowcase.tabLabel")
                  : t("reader.margin.guide")}
              </button>
            ))}
          </div>
          {pageStore ? (
            <ReadingLocatorRegion store={pageStore}>{pageLink}</ReadingLocatorRegion>
          ) : pageLink(currentPage)}
        </div>
      )}
      <div id={`${tabId}-panel`} className="flex min-h-0 min-w-0 flex-1 flex-col"
        role={material && !isVideo ? "tabpanel" : undefined}
        aria-labelledby={material && !isVideo ? `${tabId}-${companionTab}` : undefined}>
      {material && !isVideo && companionTab === "brief" ? (
        sampleKind ? (
          <SampleExperienceShowcase
            key={sampleKind}
            kind={sampleKind}
            currentPage={currentPage}
            unitCount={material.unit_count ?? 3}
            snipDemo={sampleSnipDemo}
            onClearSnipDemo={() => setSampleSnipDemo(null)}
            onJumpToLocator={onJumpToLocator}
            onTriggerHook={isExperienceChapter ? handleTriggerExperienceHook : undefined}
            onConnectModel={hasConfiguredModel === false ? () => setConnectModalTab("apikey") : undefined}
          />
        ) : (
          <div className="flex min-h-0 flex-1 flex-col overflow-y-auto [scrollbar-gutter:stable]">
            <ReadingActiveBriefCard
              session={briefSession}
              offline={hasConfiguredModel === false}
              revision={revision}
              isSection={material.render_mode !== "pdf"}
              materialId={material.material_id}
              materialTitle={material.title}
              locator={activeLocator || 1}
              fullHeightTab={false}
              autoTrigger={autoTriggerBrief}
              onAutoTriggered={() => setAutoTriggerBrief(false)}
              onJumpToLocator={onJumpToLocator}
              onStartDrill={(page) =>
                setDrillRange({
                  pageFrom: scopePageRange?.pageFrom ?? page,
                  pageTo: scopePageRange?.pageTo ?? page,
                })
              }
            />
            <div className="px-4 pb-2">
              <FeynmanTriggerButton testId="reading-guide-feynman-btn" compact detail={{ conceptTitle: material.title || material.filename, sourceContext: scopePageRange ? `p.${scopePageRange.pageFrom}-${scopePageRange.pageTo}` : `p.${currentPage}`, materialId: material.material_id, entrySource: "reading_checkpoint" }} />
            </div>
            <CompanionGuideEmptyState
              offline={hasConfiguredModel === false}
              onConnect={() => setConnectModalTab("apikey")}
              onQuickAsk={(prompt) => {
                userToggledTabRef.current = true;
                setCompanionTab("chat");
                window.dispatchEvent(
                  new CustomEvent(READER_ASK_EVENT, {
                    detail: { quote: "", locator: currentPage, prompt },
                  }),
                );
              }}
            />
          </div>
        )
      ) : material && !isVideo && isLegacySample && hasConfiguredModel === false ? (
        <SampleDemoChatView
          kind={sampleKind as "stem" | "humanities" | "business"}
          materialId={material.material_id}
          materialTitle={material.title || material.filename}
          currentPage={currentPage}
          onJumpToLocator={onJumpToLocator}
          onOpenConnectModal={(initial) => setConnectModalTab(initial)}
        />
      ) : (
        <>
          {turnsOpen && (
            <div className="relative z-50 h-0">
              <div className="fixed inset-0" onClick={closeTurns} />
              <div ref={turnsRef} role="menu" aria-label={t("Jump to a question")}
                className="absolute right-2 top-2 w-60 max-w-full rounded-xl border border-border bg-popover p-1.5 text-xs">
                <p className="flex w-full items-center gap-1.5 px-2.5 py-2 text-xs font-medium text-[var(--muted-foreground)]">
                  <ListOrdered size={11} />
                  {t("Jump to a question")}
                </p>
                <div className="max-h-64 overflow-y-auto">
                  {chatOutline.map((entry) => (
                    <button
                      data-liquid-control="menu-item"
                      key={entry.key}
                      role="menuitem"
                      type="button"
                      onClick={() => {
                        closeTurns();
                        jumpToTurn(entry.key);
                      }}
                      className="flex w-full items-start gap-2 rounded-md px-2.5 py-2 text-left transition hover:bg-[var(--muted)]"
                    >
                      <span className="mt-[1px] shrink-0 text-xs tabular-nums text-[var(--muted-foreground)]">
                        {entry.ordinal}
                      </span>
                      <span className="line-clamp-2 min-w-0 flex-1 text-xs leading-relaxed text-[var(--foreground)]">
                        {entry.title}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}

          <div className="relative flex min-h-0 flex-1 flex-col">
          <div
            ref={messagesContainerRef}
            // Opts this scrollport into the global `overflow-anchor: none` rule;
            // without it the browser's own scroll anchoring fights the pin every
            // time a code block or KaTeX span reflows.
            data-chat-scroll-root="true"
            onScroll={handleCompanionScroll}
            className="relative min-h-0 flex-1 overflow-y-auto px-4 pb-10 pt-4 [scrollbar-gutter:stable]"
            style={{
              WebkitMaskImage: COMPOSER_FADE,
              maskImage: COMPOSER_FADE,
            }}
          >
            {state.messages.length ? (
              <ChatMessageList
                density={density}
                omitVideoTasks={isVideo}
                messages={state.messages}
                isStreaming={state.isStreaming}
                sessionId={state.sessionId}
                language={state.language}
                onCopyAssistantMessage={copyAssistantMessage}
                onRegenerateMessage={handleRegenerateMessage}
                canResendLastTurn={state.lastTurnFailed}
                onResendLastTurn={resendLastMessage}
                onDeleteTurn={deleteTurn}
                selectedBranches={state.selectedBranches}
                onEditMessage={editMessage}
                onDiscardFailedSubmission={discardFailedSubmission}
                onRetryFailedSubmission={retryFailedSubmission}
                onSwitchBranch={switchBranch}
                onSubmitUserReply={submitUserReply}
                onConfirmOutline={confirmResearchOutline}
                onPreviewAttachment={handlePreviewMessageAttachment}
                onLoadMessageTrace={(messageId) =>
                  state.sessionId
                    ? loadMessageTrace(state.sessionId, messageId)
                    : Promise.resolve()
                }
                onReleaseMessageTrace={(messageId) => {
                  if (state.sessionId) {
                    releaseMessageTrace(state.sessionId, messageId);
                  }
                }}
                materialId={material?.material_id}
                materialTitle={material?.title}
                materialKind={material?.material_kind === "paper" ? "paper" : "general"}
                defaultLocator={selection?.locator || activeLocator || 0}
                onPrefillInput={(text) => prefillInputRef.current?.(text)}
                onJumpToCitation={onJumpToCitation}
                onPedagogyAction={(action) => {
                  if (!action.prompt.trim() || state.isStreaming) return;
                  const scopeKind = readSearchScope();
                  sendMessage(
                    action.prompt,
                    undefined,
                    {
                      search_scope: buildSearchScopePayload(
                        scopeKind,
                        scopeKind === "section" ? scopePageRange : null,
                      ),
                    },
                    undefined,
                    undefined,
                    { pedagogyTurn: action.pedagogyTurn },
                  );
                  shouldAutoScrollRef.current = true;
                }}
                showModeBadge={false}
              />
            ) : hasCards || fastTurns.length > 0 || hasDrillNodes ? null : (
              isVideo ? (
                <p className="px-2 pt-4 text-sm leading-6 text-[var(--muted-foreground)]">
                  {t("video_chat_intro")}
                </p>
              ) : isExperienceChapter && sampleKind ? (
                <div className="space-y-3 py-2">
                  <ExperienceQuickHooksCard
                    kind={sampleKind}
                    onTriggerHook={handleTriggerExperienceHook}
                  />
                </div>
              ) : (
                <CompanionWelcome
                  hasMaterial={Boolean(material)}
                  onAddMaterial={onAddMaterial}
                  onQuickAsk={(prompt) => {
                    window.dispatchEvent(
                      new CustomEvent(READER_ASK_EVENT, {
                        detail: { quote: "", locator: currentPage, prompt },
                      }),
                    );
                  }}
                />
              )
            )}
            <div ref={chatListEndRef} aria-hidden="true" />
            <ReadingActionCards
              sessionId={state.sessionId}
              onFollowUp={followUpCard}
            />
            <FastAskThread
              turns={fastTurns}
              sessionId={state.sessionId ?? routeSessionId ?? undefined}
              workspaceId={workspaceId}
              materialId={material?.material_id}
              enableDrillTree={true}
              onHasNodesChange={setHasDrillNodes}
              onAskPrereq={handleAskPrereqConcept}
              onUpgrade={handleUpgradeFastTurn}
              onRate={rateFastTurn}
              onRephrase={handleRephraseFastTurn}
              onRetryTurn={retryFastAsk}
              onCancel={cancelFastAsk}
              onClear={clearFastTurns}
              onJumpToAnchor={handleJumpToAmberAnchor}
              onAnalogyFeedback={(action) => {
                void updateAccountLearningProfile({ analogy_feedback: action });
              }}
              onSwapAnalogy={(turn) => {
                void submitFastAsk({
                  question: t("cognitive.lensAnalogyPrompt"),
                  contextExcerpt: turn.contextExcerpt ?? turn.question,
                  locator: turn.locator,
                  anchor: turn.anchor ?? null,
                });
              }}
              onSwitchPureMath={(turn) => {
                void submitFastAsk({
                  question: t("phase4_ui.chips.strictTextbookPrompt", {
                    defaultValue:
                      "请去掉通俗类比，仅按教材严谨定义、前提条件、核心公式与页码依据给出简明推导。",
                  }),
                  contextExcerpt: turn.contextExcerpt ?? turn.question,
                  locator: turn.locator,
                  anchor: turn.anchor ?? null,
                });
              }}
            />
            {isExperienceChapter && sampleKind && fastTurns.length > 0 && (
              <div className="pt-1">
                <ExperienceQuickHooksCard
                  kind={sampleKind}
                  compact
                  onTriggerHook={handleTriggerExperienceHook}
                />
              </div>
            )}
            <div ref={messagesEndRef} className="h-px" />
          </div>
          <AnswerSelectionFollowUpPopover
            containerRef={messagesContainerRef}
            onSubmitFollowUp={handleAnswerSelectionFollowUp}
          />
          <FormulaAnatomyHost />
          </div>

          <div
            ref={composerBoxRef}
            data-reading-composer=""
            className="shrink-0 pt-1"
          >
            <CompanionFooterSlot
              sessionKey={state.sessionId ?? null}
              isScrolledAway={Boolean(isScrolledAway)}
              isStreaming={state.isStreaming || isFastStreaming}
              onJumpToBottom={() => {
                if (askGear === "deep" && state.messages.length > 0 && hasFastContentBelow) {
                  scrollToDeepEnd();
                } else {
                  scrollToBottom("auto");
                }
              }}
              showSectionEndCheckpoint={showSectionEndCheckpoint}
              scopePageRange={scopePageRange}
              onStartCheckpointDrill={() => {
                if (!scopePageRange) return;
                setDrillRange({
                  pageFrom: scopePageRange.pageFrom,
                  pageTo: scopePageRange.pageTo,
                });
              }}
              onOpenFeynmanRubric={() => dispatchOpenFeynmanRubric({ conceptTitle: material?.title || material?.filename || t("feynmanRubric.defaultReadingConcept"), sourceContext: scopePageRange ? `p.${scopePageRange.pageFrom}-${scopePageRange.pageTo}` : `p.${currentPage}`, materialId: material?.material_id, entrySource: "reading_checkpoint" })}
              onDismissCheckpoint={() => {
                setDismissedSectionKeys((prev) => {
                  const next = new Set(prev);
                  next.add(sectionCheckpointKey);
                  return next;
                });
              }}
              showNoModelBanner={Boolean(!isVideo && !sampleKind && hasConfiguredModel === false)}
              onConnectApiKey={() => setConnectModalTab("apikey")}
              onConnectLocal={() => setConnectModalTab("local")}
              linkedSessionCount={linkedSessionIds.length}
            />
            {isVideo ? <VideoStudyComposer key={material?.material_id} linked={linkedSessionIds} clear={onClearSelection} prefill={prefillInputRef} selection={selection} onRemoveSelection={onClearSelection}/> : <ReadingComposer
              placeholder={askHint || t("Ask about this material…")}
              placeholderCompletion={askHint}
              selection={selection}
              onSent={onClearSelection}
              onRemoveSelection={() => {
                onClearSelection();
                setReadingViewport({ selection: "" });
              }}
              linkedSessionIds={linkedSessionIds}
              prefillInputRef={prefillInputRef}
              scopePageRange={scopePageRange}
              material={material}
              activeLocator={currentPage}
              askGear={askGear}
              onAskGearChange={(nextGear) => {
                setAskGear(nextGear);
                if (nextGear === "deep" && state.messages.length > 0 && hasFastContentBelow) {
                  window.requestAnimationFrame(() => scrollToDeepEnd());
                } else if (nextGear === "fast" && hasFastContentBelow) {
                  window.requestAnimationFrame(() => scrollToBottom("auto"));
                }
              }}
              isFastStreaming={isFastStreaming}
              onCancelFastAsk={cancelFastAsk}
              onSubmitFastAsk={({ question, quote, locator, includeBook }) => {
                void submitFastAsk({
                  question,
                  contextExcerpt: quote,
                  locator,
                  includeBook,
                });
              }}
              hideObservedVisualChip
            />}
          </div>
        </>
      )}

      </div>
      {showSaveModal !== null && (
        <SaveToNotebookModal
          open={showSaveModal}
          payload={chatSavePayload}
          messages={chatSaveMessages}
          onClose={() => setShowSaveModal(false)}
        />
      )}

      {/* Fixed right-hand drawer, the same component /chat opens. It overlays
          the companion rather than squeezing it: at this width a third column
          would leave nothing readable. */}
      <SessionViewerPanel
        ref={viewerPanelRef}
        open={viewerOpen}
        sessionId={state.sessionId}
        activity={sessionActivity}
        onClose={() => setViewerOpen(false)}
        onAutoOpen={() => setViewerOpen(true)}
      />
      <ChatViewerBridges viewerPanelRef={viewerPanelRef} />
      <LabCompanionDrawer />
      {connectModalTab !== null && (
        <InlineModelConnectModal
          open
          initialTab={connectModalTab}
          onClose={() => setConnectModalTab(null)}
        />
      )}
      {drillRange && material && (
        <SocraticDrillDrawer
          open
          materialId={material.material_id}
          materialTitle={material.title}
          pageFrom={drillRange.pageFrom}
          pageTo={drillRange.pageTo}
          sessionId={state.sessionId ?? undefined}
          workspaceId={workspaceId}
          onClose={() => setDrillRange(null)}
          onJumpToLocator={onJumpToLocator}
        />
      )}
    </div>
  );
});
