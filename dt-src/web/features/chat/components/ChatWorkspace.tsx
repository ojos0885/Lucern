"use client";
import { useSearchParams } from "next/navigation";
import { createChatTimers } from "../model/chat-timers";

import { COMMAND_CONFIRMATION_FAILED } from "@/features/chat/transport/command-delivery";

import { ResourceReuseContext, useResourceReusePolicy } from "@/components/chat/home/ResourceReuse";
import { retainedKnowledgeBases } from "@/lib/resource-reuse";
import {
  formatKnowledgeBaseDisplayName,
  knowledgeBaseRef,
} from "@/lib/knowledge-helpers";
import { apiFetch, apiUrl } from "@/lib/api";
import { scopedUrl } from "@/lib/workspace-scope";
import { readingCollectionRoute, watchingRoute } from "@/lib/learning-routes";
import { writeReaderTarget } from "@/lib/reader-target";
import {
  createReadingWorkspace,
  listReadingWorkspaces,
} from "@/lib/reading-workspace-api";

import { useChatWorkspaces } from "@/hooks/useChatWorkspaces";
import { useComposerResources } from "@/hooks/useComposerResources";
import { useHasStudyHistory } from "@/features/course-study/pointer";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import dynamic from "next/dynamic";
const TaskWaitStatus = dynamic(() => import("@/components/activity/TaskWaitStatus").then(module => module.TaskWaitStatus));
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";

const useIsomorphicLayoutEffect =
  typeof window !== "undefined" ? useLayoutEffect : useEffect;
import { useChatRouteSession } from "@/features/chat/controllers/useChatRouteSession";
import { waitForReplyLanguageSave } from "@/features/chat/controllers/reply-language-save";

import {
  AlertCircle,
  RotateCcw,
  Sparkles,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { isImeComposing } from "@/lib/ime";
import type { SelectedRecord } from "@/lib/notebook-selection-types";
import type { SelectedHistorySession } from "@/components/chat/HistorySessionPicker";
import type { SelectedQuestionEntry } from "@/components/chat/QuestionBankPicker";
import { createComposerDraftSignal } from "@/lib/composer-draft-signal";
import ChatComposer from "@/components/chat/home/ChatComposer";
import { useDataSaverMode, useStrictAnswerReview } from "@/components/chat/home/AnswerModeMenu";
import { useComposerPetEnabled } from "@/components/chat/home/ComposerPet";
import { ScopeSelector } from "@/components/chat/home/ScopeSelector";
const ChatMessageList = dynamic(
  () => import("@/features/chat/messages").then((m) => m.ChatMessageList),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="mx-auto min-h-[360px] w-full max-w-[740px] space-y-4 px-6 py-6"
      >
        <div className="ml-auto h-[44px] w-2/3 rounded-2xl border border-[var(--border)] bg-[var(--secondary)]" />
        <div className="h-[140px] w-full rounded-2xl border border-[var(--border)] bg-[var(--card)]" />
        <div className="h-[112px] w-5/6 rounded-2xl border border-[var(--border)] bg-[var(--card)]" />
      </div>
    ),
  },
);
const SessionLoadingView = dynamic(
  () => import("@/components/chat/home/SessionLoadingView"),
  { ssr: false },
);
const BtwOverlay = dynamic(
  () => import("@/components/shared/BtwOverlay").then((m) => m.BtwOverlay),
  { ssr: false },
);
import {
  SESSION_LOAD_TIMEOUT_MS,
  shouldSurfaceLoadFailure,
} from "@/lib/session-load";
import {
  subscribeOpenVisualArtifactTab,
  subscribeVisualizePrompt,
} from "@/lib/visual-artifact-bridge";
import {
  attachObservedVisualStateToPrompt,
  clearObservedVisualState,
  getObservedVisualState,
  shouldConsumeObservedVisualState,
} from "@/lib/visual-state-store";
import { ObservedVisualStateChip } from "@/components/visualize/ObservedVisualStateChip";
import { usePageCustomization } from "@/context/PageCustomizationContext";
import StarterSuggestions from "@/components/chat/home/StarterSuggestions";
const LargeFileHandoffBanner = dynamic(
  () =>
    import("@/components/chat/home/LargeFileHandoffBanner").then(
      (m) => m.LargeFileHandoffBanner,
    ),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="mx-4 mt-2 h-[56px] rounded-xl border border-[var(--border)] bg-[var(--card)]"
      />
    ),
  },
);
import {
  consumeKbChatHandoff,
  isReadableKbDocument,
  MAX_STREAMING_MATERIAL_BYTES,
  promptForKbPresetAction,
} from "@/lib/kb-chat-handoff";
import {
  buildStageSteps,
  deriveTurnPetActivity,
} from "@/features/chat/stages/step-checklist-selector";
const TurnStageBar = dynamic(
  () => import("@/features/chat/stages/TurnStageBar").then((m) => m.TurnStageBar),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="mx-auto mb-2 w-full max-w-[960px] px-6"
      >
        <div className="h-[40px] w-full rounded-xl border border-[var(--border)] bg-[var(--card)]" />
      </div>
    ),
  },
);
import { buildSessionActivity } from "@/lib/session-activity";
import { type SessionViewerPanelHandle } from "@/components/chat/home/LazySessionViewerPanel";
import {
  QuizFollowupProvider,
  useQuizFollowupController,
} from "@/context/QuizFollowupContext";
import {
  GeogebraTabProvider,
  useGeogebraTabOpener,
} from "@/context/GeogebraTabContext";
import { SHORTCUTS, matchesShortcut } from "@/lib/shortcuts";
import {
  useChatStateAdapter,
  type MessageAttachment,
  type MessageRequestSnapshot,
} from "@/features/chat/ChatStateAdapter";
import { useAppShell } from "@/context/AppShellContext";
import { readStoredResponseLanguage } from "@/context/app-shell-storage";
import { RESPONSE_LANGUAGE_OPTIONS } from "@/features/settings/store/response-language-options";

import type { FilePreviewSource } from "@/components/chat/preview/previewerFor";
import type { CitationPeekRequest } from "@/components/chat/home/CitationPeekDrawer";
import type { Citation } from "@/lib/citation-sources";
import { listMaterials, type MaterialInfo } from "@/lib/reading-api";
import type { LLMSelection, StreamEvent } from "@/features/chat/model/protocol";
import type { PedagogyTurnClientConfig } from "@/contracts/generated/turn-protocol";
import { selectAttachmentProcessing } from "@/features/chat/selectors/attachment-processing";
import {
  extractBase64FromDataUrl,
  readFileAsDataUrl,
} from "@/lib/file-attachments";
import {
  fileToPendingAttachment,
  makeQuoteReplyAttachment,
  selectAttachmentFiles,
  toOutgoingAttachment,
  type PendingAttachment,
} from "@/features/chat/controllers/pending-attachments";
import { readChatLaunchIntent } from "@/lib/chat-launch-intent";
import { useAttachmentLimits } from "@/lib/attachment-limits";
import {
  hasPendingAskUser,
  hasPendingUserCard,
  REPLY_SENT_AS_NEW_MESSAGE,
} from "@/lib/ask-user-state";
import { notify } from "@/lib/notifications";
import { copyText } from "@/lib/clipboard";
import { useChatAutoScroll } from "@/hooks/useChatAutoScroll";
import { registerChatRetry } from "@/lib/chat-retry-bridge";
import {
  registerPaletteContextActions,
  triggerStudioPalette,
  type PaletteContextAction,
} from "@/lib/studio-chrome";
import { useContextBudget } from "@/hooks/useContextBudget";
import { useMeasuredHeight } from "@/hooks/useMeasuredHeight";
import { useSessionThreads } from "@/hooks/useSessionThreads";
import { useSetupSync } from "@/hooks/useSetupSync";
import { listCourses, type StudyCourse } from "@/lib/courses-api";
import { consumePendingPrompt } from "@/lib/pending-prompt";
import {
  deleteSession,
  fetchSessionAskHint,
  updateSessionOrganization,
  type SessionSummary,
} from "@/lib/session-api";
import {
  DEFAULT_QUIZ_CONFIG,
  buildQuizWSConfig,
  type DeepQuestionFormConfig,
} from "@/lib/quiz-types";
import {
  DEFAULT_VISUALIZE_CONFIG,
  buildVisualizeWSConfig,
  type VisualizeFormConfig,
} from "@/lib/visualize-types";
import { listKnowledgeBases } from "@/features/knowledge/api/catalog";
import { useLLMOptions } from "@/hooks/useLLMOptions";
import {
  getEnabledOptionalTools,
  invalidateEnabledOptionalToolsCache,
} from "@/lib/tools-settings";
import {
  ALL_TOOLS,
  getChatCapability,
  type ToolName,
} from "@/features/capabilities/presentation";
import { useCapabilityCatalog } from "@/features/capabilities/useCapabilityCatalog";
import { browserStorage } from "@/shared/storage";
import { buildChatOutline, scrollToChatTurn } from "@/lib/chat-outline";
import { buildConversationNotebookSave, notebookTitle } from "@/lib/conversation-notebook-save";
import { isPlaceholderSessionTitle } from "@/lib/session-title";
import type { SpaceMemoryFile } from "@/lib/space-items";
import {
  selectedBooksToPayload,
  type SelectedBookReference,
} from "@/lib/book-references";
import {
  selectedReadingsToPayload,
  type SelectedReadingReference,
} from "@/lib/reading-references";
import { normalizeSelectedText, textFromDomSelection } from "@/lib/selection-text";
import {
  buildSearchScopePayload,
  pageRangeFromReadingReferences,
  readReaderTargetPage,
  readSearchScope,
  resolveSectionPageRange,
  writeSearchScope,
  type SearchScopeKind,
  type SearchScopeRange,
} from "@/lib/search-scope";
import {
  type SelectionTutorContext,
} from "@/lib/selection-tutor";
import {
  isQuoteAttachment,
  quoteAttachment,
  quoteText,
  type QuotePendingAttachment,
} from "@/lib/quote-attachments";
import type { SideChatResponder } from "@/lib/side-chat";
const QueuedMessages = dynamic(
  () => import("@/features/chat/components/QueuedMessages"),
  {
    ssr: false,
    loading: () => null,
  },
);
import { ChatWelcomeStage } from "@/features/chat/components/ChatWelcomeStage";
import {
  getGuidancePolicy,
  type GuidancePolicyMode,
  type GuidancePolicySettings,
} from "@/features/pedagogy/transport/guidance-policy-api";
const ChatConversationPane = dynamic(
  () =>
    import("@/features/chat/components/ChatConversationPane").then(
      (m) => m.ChatConversationPane,
    ),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="mx-auto min-h-[420px] w-full max-w-[960px] flex-1 px-6 py-6"
      >
        <div className="h-[360px] w-full rounded-2xl border border-[var(--border)] bg-[var(--card)]" />
      </div>
    ),
  },
);
const ChatCompanionDock = dynamic(
  () =>
    import("@/features/chat/components/ChatCompanionDock").then(
      (m) => m.ChatCompanionDock,
    ),
  { ssr: false },
);
import type { SelectionAnchor } from "@/features/chat/components/SelectionActions";
import { shouldReturnToChatAfterResearch } from "@/lib/deep-research-report";

// Activity-panel config card hosts the capability-specific form (Quiz /
// Animator / Visualize / Research). Lazy-loaded so capabilities that
// don't need a form (Chat / Solve) don't ship the form JS.
const CapabilityConfigCard = dynamic(
  () => import("@/components/chat/home/CapabilityConfigCard"),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="h-[120px] w-full rounded-2xl border border-[var(--border)] bg-[var(--card)]"
      />
    ),
  },
);
const QuizConfigPanel = dynamic(
  () => import("@/components/quiz/QuizConfigPanel"),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="h-[140px] w-full rounded-2xl border border-[var(--border)] bg-[var(--card)]"
      />
    ),
  },
);
const VisualizeConfigPanel = dynamic(
  () => import("@/components/visualize/VisualizeConfigPanel"),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="h-[140px] w-full rounded-2xl border border-[var(--border)] bg-[var(--card)]"
      />
    ),
  },
);

/* ------------------------------------------------------------------ */
/*  Type & data definitions                                           */
/* ------------------------------------------------------------------ */

interface KnowledgeBase {
  name: string;
  is_default?: boolean;
  metadata?: {
    /** Connected-source kind, e.g. "obsidian" | "subagent". */
    type?: string;
    /** Backend of a connected subagent: "claude_code" | "codex" | "partner". */
    agent_kind?: string;
    rag_provider?: string;
  };
  statistics?: {
    rag_provider?: string;
  };
}

/* ------------------------------------------------------------------ */
/*  Helpers                                                           */
/* ------------------------------------------------------------------ */


const EMPTY_SELECTION_AGENTS: Array<{ name: string; kind?: string }> = [];

/* ------------------------------------------------------------------ */
/*  Chat page                                                         */
/* ------------------------------------------------------------------ */

/**
 * The citation card inside a message that points at ``page``.
 *
 * The chat renderer styles citation chips by href prefix and does not put a
 * page attribute on them, so the only stable handle is the label — the same
 * label the learner reads ("第 57 页", "Page 57", "p.57"). Returns null when
 * the answer cited that page in prose only, in which case the return lands on
 * the message and stops there.
 */
function citationCardFor(root: HTMLElement, page: string): HTMLElement | null {
  const target = Number(page);
  if (!Number.isFinite(target) || target <= 0) return null;
  const pattern = new RegExp(
    "(?:第\\s*" + target + "\\s*页|page\\s*" + target + "\\b|p\\.?\\s*" + target + "\\b)",
    "i",
  );
  const buttons = Array.from(root.querySelectorAll<HTMLElement>("button, a"));
  return buttons.find((element) => pattern.test(element.innerText || element.textContent || "")) ?? null;
}

export default function ChatWorkspace() {
  const { router, sessionId: sessionIdParam } = useChatRouteSession();
  const requestedWorkspaceId = useActiveWorkspaceId() || null;
  const { t } = useTranslation();
  const {
    capabilities,
    visibleCapabilities,
    isLoading: isCapabilityCatalogLoading,
    error: capabilityCatalogError,
  } = useCapabilityCatalog();
  const {
    setActiveSessionId,
    language: appLanguage,
    fullscreenOnboarding,
    setFullscreenOnboarding,
  } = useAppShell();

  const {
    state,
    setTools,
    setCapability,
    setKBs,
    setLLMSelection,
    setPersonaSelection,
    setResourceSelection,
    setCreateTarget,
    setReplyLanguageOverride,
    sendMessage,
    queueMessage,
    withdrawQueuedMessage,
    cancelStreamingTurn,
    reconnectStream,
    abandonAndResendStream,
    submitUserReply,
    regenerateLastMessage,
    resendLastMessage,
    deleteTurn,
    discardFailedSubmission,
    retryFailedSubmission,
    editMessage,
    switchBranch,
    newSession,
    loadSession,
    showCachedSession,
    loadMessageTrace,
    releaseMessageTrace,
    setCourseId,
    configureSession,
  } = useChatStateAdapter();

  const entrySessionId = useRef(state.sessionId);
  const prevObservedSessionIdRef = useRef<string | null>(state.sessionId ?? null);
  useEffect(() => {
    const prev = prevObservedSessionIdRef.current;
    const next = state.sessionId ?? null;
    if (prev !== next) {
      clearObservedVisualState(undefined, prev);
    }
    prevObservedSessionIdRef.current = next;
  }, [state.sessionId]);
  const [replyLanguageSavingKey, setReplyLanguageSavingKey] = useState<string | null>(null);
  const replyLanguageSaveRef = useRef<{ key: string; pending: Promise<void> } | null>(null);
  const handleReplyLanguageChange = useCallback((value: string) => {
    const language = value || null;
    const key = state.sessionKey;
    const pending = setReplyLanguageOverride(language);
    replyLanguageSaveRef.current = { key, pending };
    setReplyLanguageSavingKey(key);
    void pending
      .catch((error: unknown) => {
        notify(error instanceof Error ? error.message : t("Action failed"));
      })
      .finally(() => {
        if (replyLanguageSaveRef.current?.pending === pending) {
          replyLanguageSaveRef.current = null;
          setReplyLanguageSavingKey(null);
        }
      });
  }, [setReplyLanguageOverride, state.sessionKey, t]);

  const resourceReuse = useResourceReusePolicy(state.sessionKey || "draft", state.messages[0]?.id);
  const strictAnswerReview = useStrictAnswerReview();
  const dataSaverMode = useDataSaverMode();
  const [guidancePolicy, setGuidancePolicy] = useState<GuidancePolicySettings | null>(null);
  useEffect(() => {
    let alive = true;
    void getGuidancePolicy()
      .then((policy) => {
        if (alive) setGuidancePolicy(policy);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);
  const [knowledgeBases, setKnowledgeBases] = useState<KnowledgeBase[]>([]);
  // L2: the workspace default textbook. Read once per mount from settings; the
  // dismissal lives in sessionStorage so a reload does not resurrect the chip,
  // and the turn carries the flag once (see handleSend) for the server to keep.
  const [defaultBook, setDefaultBook] = useState<{
    name: string;
    onDismiss: () => void;
  } | null>(null);
  const [defaultBookDismissed, setDefaultBookDismissed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const response = await apiFetch(apiUrl("/api/settings"));
        if (!response.ok) return;
        const payload = (await response.json()) as {
          ui?: { default_knowledge_base?: string };
        };
        const name = String(payload?.ui?.default_knowledge_base ?? "").trim();
        if (!name || cancelled) return;
        const dismissKey = `dt:default-kb-dismissed:${name}`;
        if (browserStorage.readRaw("session", dismissKey) === "1") {
          setDefaultBookDismissed(true);
          return;
        }
        setDefaultBook({
          name,
          onDismiss: () => {
            browserStorage.writeRaw("session", dismissKey, "1");
            setDefaultBook(null);
            setDefaultBookDismissed(true);
          },
        });
      } catch {
        // Fail closed: an unreadable setting means "no default", never an error.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);
  const [knowledgeBasesLoaded, setKnowledgeBasesLoaded] = useState(false);
  const availableKbNames = useMemo(
    () => new Set(knowledgeBases.map(knowledgeBaseRef)),
    [knowledgeBases],
  );
  // Sent-message reference chips show the readable KB name; the snapshot
  // stores the qualified ref, so the label is resolved through this map.
  const kbDisplayNames = useMemo(
    () => Object.fromEntries(knowledgeBases.map((kb) => [knowledgeBaseRef(kb), kb.name])),
    [knowledgeBases],
  );
  // Which course this conversation belongs to. Lives in chat state (not a
  // one-shot ref) because the binding is now visible and changeable in the
  // composer for the whole life of the conversation, not only on the turn that
  // created it: a `?course=` link seeds it, the pill edits it, and the server's
  // session preferences are the truth whenever an existing session is opened.
  const courseId = state.courseId;
  const [courses, setCourses] = useState<StudyCourse[]>([]);
  // Which workspace's files this conversation shares. The list is shared with
  // the sidebar groups and the settings page through one hook, so a workspace
  // created or renamed elsewhere shows up here without a reload.
  const { workspaces } = useChatWorkspaces();
  // What the composer's skill / MCP pickers may offer, clipped to what this
  // conversation's workspace already allows.
  const resourceCatalog = useComposerResources(state.workspaceId, workspaces);
  const [draftTaskSelections, setDraftTaskSelections] = useState<Record<string, string[]>>({});
  const draftTaskIds = useMemo(
    () => draftTaskSelections[state.sessionKey] ?? [],
    [draftTaskSelections, state.sessionKey],
  );
  const activeWorkspace = useMemo(
    () =>
      state.workspaceId
        ? (workspaces.find(
            (row) => row.workspace_id === state.workspaceId,
          ) ?? null)
        : null,
    [state.workspaceId, workspaces],
  );
  // The course this conversation was *launched* into, and whether its defaults
  // have been applied. A course declares the mode and persona its conversations
  // start in; applying them to an existing transcript would silently rewrite
  // how an ongoing conversation behaves, so they only ever seed a fresh one.
  const launchCourseRef = useRef<string | null>(null);
  const launchIntentAppliedRef = useRef(false);
  const courseDefaultsAppliedRef = useRef(false);
  useEffect(() => {
    void listCourses()
      .then(setCourses)
      // No courses to offer is a legitimate answer, and the pill degrades to
      // an empty menu with a link to make one.
      .catch(() => setCourses([]));
  }, []);
  const {
    options: llmOptions,
    activeDefault: activeLLMDefault,
    loading: llmOptionsLoading,
    error: llmOptionsError,
    refresh: refreshLLMOptions,
  } = useLLMOptions();
  const [wizardReopenSignal, setWizardReopenSignal] = useState(0);
  const [wizardDismissedSignal, setWizardDismissedSignal] = useState<number | null>(() => {
    return browserStorage.readRaw("session", "lucern.onboarding.dismissed") === "1" ? 0 : null;
  });
  const needsModelSetup =
    !llmOptionsLoading && !llmOptionsError && llmOptions.length === 0;
  // User-toggleable tools the user has enabled in /settings#tools. This is
  // the single source of truth for which optional tools the chat agent may
  // use; the chat composer no longer exposes a picker.
  const [userEnabledTools, setUserEnabledTools] = useState<string[] | null>(
    null,
  );
  const [attachments, setAttachments] = useState<PendingAttachment[]>([]);
  const [handoffFiles, setHandoffFiles] = useState<File[]>([]);
  const attachmentLimits = useAttachmentLimits();
  const [dragging, setDragging] = useState(false);
  const [attachmentError, setAttachmentError] = useState<string | null>(null);
  const [previewSource, setPreviewSource] = useState<FilePreviewSource | null>(
    null,
  );
  const [citationPeek, setCitationPeek] = useState<CitationPeekRequest | null>(
    null,
  );
  // Right-side panels — Activity (floating cards) and Viewer (full sidebar
  // with tabs for file previews + web pages). Each independently togglable
  // and persisted across reloads.
  //
  // We initialise both to `false` so the SSR-rendered HTML matches the
  // first client render exactly (no hydration mismatch). The persisted
  // preference is then applied in a post-mount effect below.
  // Single right-side panel: the Activity/Viewer. Its home view is the
  // session activity; files and web pages open as tabs alongside it.
  const [viewerPanelOpen, setViewerPanelOpen] = useState(false);
  // A passage selected in a reply, and where its actions float. The message
  // it came from rides along: it is what files a Little Tutor thread under
  // the message that prompted it.
  const [selectedPassage, setSelectedPassage] = useState<{
    text: string;
    anchor: SelectionAnchor;
    messageId: number | string | null;
  } | null>(null);
  useEffect(() => {
    if (typeof window === "undefined") return;
    if (browserStorage.readRaw("local", "dt:chat:viewer-panel") === "1") {
      setViewerPanelOpen(true);
    }
  }, []);
  useEffect(() => {
    if (typeof window === "undefined") return;
    const preload = () => {
      void import("@/components/chat/home/ContinueLearning");
      void import("@/features/chat/components/ChatConversationPane");
      void import("@/features/chat/components/ChatCompanionDock");
    };
    const w = window as unknown as {
      requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => number;
      cancelIdleCallback?: (id: number) => void;
    };
    if (typeof w.requestIdleCallback === "function") {
      const id = w.requestIdleCallback(preload, { timeout: 1500 });
      return () => w.cancelIdleCallback?.(id);
    }
    const timer = window.setTimeout(preload, 300);
    return () => window.clearTimeout(timer);
  }, []);
  const setViewerOpen = useCallback((next: boolean) => {
    setViewerPanelOpen(next);
    if (typeof window !== "undefined") {
      browserStorage.writeRaw(
        "local",
        "dt:chat:viewer-panel",
        next ? "1" : "0",
      );
    }
  }, []);
  const toggleViewerPanel = useCallback(() => {
    setViewerPanelOpen((prev) => {
      const next = !prev;
      if (typeof window !== "undefined") {
        browserStorage.writeRaw(
          "local",
          "dt:chat:viewer-panel",
          next ? "1" : "0",
        );
      }
      return next;
    });
  }, []);
  /**
   * Force the panel open on its Activity home. Used by the send-gate when the
   * user tries to send while the active capability still needs its config
   * confirmed — the config card lives on the Activity home, so we open the
   * panel and switch to it. Also used by the capability-switch auto-open
   * effect below.
   */
  const viewerPanelRef = useRef<SessionViewerPanelHandle | null>(null);
  const ensureActivityPanelOpen = useCallback(() => {
    setViewerOpen(true);
    viewerPanelRef.current?.focusActivityHome();
  }, [setViewerOpen]);
  const attachmentErrorTimer = useRef<ReturnType<typeof setTimeout> | null>(
    null,
  );
  const [capMenuOpen, setCapMenuOpen] = useState(false);
  const [quizConfig, setQuizConfig] = useState<DeepQuestionFormConfig>({
    ...DEFAULT_QUIZ_CONFIG,
  });
  const [quizValidationErrors, setQuizValidationErrors] = useState<string[]>(
    [],
  );
  const [quizPdf, setQuizPdf] = useState<File | null>(null);
  const [visualizeConfig, setVisualizeConfig] = useState<VisualizeFormConfig>({
    ...DEFAULT_VISUALIZE_CONFIG,
  });
  // Capability-config confirmation gate.
  //
  // For capabilities that need explicit configuration (Quiz, Visualize,
  // Research), the user must click *Confirm* in the right-side Activity
  // panel before sending. Any subsequent edit to the underlying config
  // invalidates the confirmation, so the user re-confirms once they've
  // adjusted settings. Capability switches also reset this flag.
  const [capabilityConfigConfirmed, setCapabilityConfigConfirmed] =
    useState(false);
  // Per-session persistence of the capability-config form. The form lives
  // in local React state, so anything that remounts the page (browser
  // back/forward to /chat/<id>, URL-driven session swap, etc.) would
  // otherwise wipe a confirmed-and-already-sent setup back to defaults.
  // Storing the form by sessionId in localStorage keeps the selections —
  // and the Confirmed badge — stable for the rest of the session.
  const capabilityConfigStorageKey = useMemo(() => {
    const sid = state.sessionId || sessionIdParam || "";
    return sid ? `dt:chat:capability-config:${sid}` : null;
  }, [state.sessionId, sessionIdParam]);
  const lastHydratedConfigKeyRef = useRef<string | null>(null);
  // Hydrate the form configs on first encounter of each session id, so
  // the user's prior selections come back when they return to a session.
  useEffect(() => {
    if (typeof window === "undefined") return;
    if (!capabilityConfigStorageKey) return;
    if (lastHydratedConfigKeyRef.current === capabilityConfigStorageKey) return;
    lastHydratedConfigKeyRef.current = capabilityConfigStorageKey;
    const raw = browserStorage.readRaw("local", capabilityConfigStorageKey);
    if (!raw) return;
    try {
      const parsed = JSON.parse(raw) as {
        quizConfig?: DeepQuestionFormConfig;
        visualizeConfig?: VisualizeFormConfig;
        capabilityConfigConfirmed?: boolean;
      };
      if (parsed.quizConfig) setQuizConfig(parsed.quizConfig);
      if (parsed.visualizeConfig) setVisualizeConfig(parsed.visualizeConfig);
      if (typeof parsed.capabilityConfigConfirmed === "boolean") {
        setCapabilityConfigConfirmed(parsed.capabilityConfigConfirmed);
      }
    } catch {
      /* corrupted entry — ignore */
    }
  }, [capabilityConfigStorageKey]);
  // Persist on every change. Write is synchronous and small, and
  // localStorage already de-dupes identical writes at the browser level.
  useEffect(() => {
    if (typeof window === "undefined") return;
    if (!capabilityConfigStorageKey) return;
    browserStorage.writeRaw(
      "local",
      capabilityConfigStorageKey,
      JSON.stringify({
        quizConfig,
        visualizeConfig,
        capabilityConfigConfirmed,
      }),
    );
  }, [
    capabilityConfigStorageKey,
    quizConfig,
    visualizeConfig,
    capabilityConfigConfirmed,
  ]);
  const [saveTarget, setSaveTarget] = useState<
    null | "conversation" | (ReturnType<typeof buildConversationNotebookSave> & { replyKey: string })
  >(null);
  const replyTarget = saveTarget && saveTarget !== "conversation" ? saveTarget : null;
  const showSaveModal = saveTarget !== null;
  const [savedReplies, setSavedReplies] = useState<ReadonlyMap<string, string>>(() => new Map());
  useEffect(() => {
    setSaveTarget(null);
    setSavedReplies(new Map());
  }, [state.sessionId]);
  const [showNotebookPicker, setShowNotebookPicker] = useState(false);
  const [showBookPicker, setShowBookPicker] = useState(false);
  const [showReadingPicker, setShowReadingPicker] = useState(false);
  const [showHistoryPicker, setShowHistoryPicker] = useState(false);
  const [showQuestionBankPicker, setShowQuestionBankPicker] = useState(false);
  // Session persona selector (toolbar chip / `/persona` / @space entry all
  // open the same dropdown). The selection itself lives in the unified chat
  // context (state.personaSelection) so it follows the session.
  const [personaSelectorOpen, setPersonaSelectorOpen] = useState(false);
  const [showMemoryPicker, setShowMemoryPicker] = useState(false);
  const [spaceMenuOpen, setSpaceMenuOpen] = useState(false);
  const [selectedNotebookRecords, setSelectedNotebookRecords] = useState<
    SelectedRecord[]
  >([]);
  const [selectedBookReferences, setSelectedBookReferences] = useState<
    SelectedBookReference[]
  >([]);
  const [selectedReadingReferences, setSelectedReadingReferences] = useState<
    SelectedReadingReference[]
  >([]);
  // What the next question may search. Persisted per browser rather than per
  // session (the choice is about how the learner works, not about this
  // conversation) and read in an effect so the SSR markup and the first client
  // render agree — the same shape as the viewer-panel preference above.
  const [searchScope, setSearchScope] = useState<SearchScopeKind>("book");
  // The pages "this section" currently means. Resolved after mount and when the
  // mounted reading references change; never during render, because the
  // citation hand-off it falls back to lives in sessionStorage.
  const [sectionRange, setSectionRange] = useState<SearchScopeRange | null>(
    null,
  );
  useEffect(() => {
    setSearchScope(readSearchScope());
  }, []);
  useEffect(() => {
    if (searchScope !== "section") {
      setSectionRange(null);
      return;
    }
    setSectionRange(
      resolveSectionPageRange({
        readingRange: pageRangeFromReadingReferences(
          selectedReadingReferences,
        ),
        readerTargetPage: readReaderTargetPage(),
      }),
    );
  }, [searchScope, selectedReadingReferences]);
  const handleSearchScopeChange = useCallback((kind: SearchScopeKind) => {
    setSearchScope(kind);
    writeSearchScope(kind);
  }, []);
  const [selectedHistorySessions, setSelectedHistorySessions] = useState<
    SelectedHistorySession[]
  >([]);
  // Imported-agent conversation references. Same shape as history sessions —
  // they fold into the same history_references payload (see below), so the
  // backend treats them identically; the separate state only keeps the
  // composer's "My Agents" group distinct from "Chat History".
  const [selectedAgentSessions, setSelectedAgentSessions] = useState<
    SelectedHistorySession[]
  >([]);
  const [selectedQuestionEntries, setSelectedQuestionEntries] = useState<
    SelectedQuestionEntry[]
  >([]);
  const [selectedMemoryFiles, setSelectedMemoryFiles] = useState<
    SpaceMemoryFile[]
  >([]);
  const dragCounter = useRef(0);
  const capMenuRef = useRef<HTMLDivElement>(null);
  const capBtnRef = useRef<HTMLButtonElement>(null);
  const spaceMenuRef = useRef<HTMLDivElement>(null);
  const spaceBtnRef = useRef<HTMLButtonElement>(null);
  const initialLoadRef = useRef(false);
  // Session-loading overlay: shown while navigating from chat-history →
  // session detail. Holds an AbortController so the user can cancel.
  const [sessionLoading, setSessionLoading] = useState(false);
  // A load that ended without a session: terminal, and retryable. Kept
  // separate from `sessionLoading` so the overlay can tell "still
  // arriving" apart from "never arrived".
  const [sessionLoadFailed, setSessionLoadFailed] = useState(false);
  const sendInFlightRef = useRef(false);
  const [sendPreflight, setSendPreflight] = useState(false);
  const loadAbortRef = useRef<AbortController | null>(null);
  // Bridge ref: ``ChatComposer`` writes a prefill function into this on
  // mount; ``ChatMessageList`` reads it via ``handlePrefillComposer`` so an
  // ``AskUserOptions`` chip click can drop text into the composer textarea.
  const prefillInputRef = useRef<((text: string) => void) | null>(null);
  const focusComposerRef = useRef<(() => void) | null>(null);
  const handlePrefillComposer = useCallback((text: string) => {
    prefillInputRef.current?.(text);
  }, []);

  // A message handed over by another page (Settings' "set up with DeepTutor"
  // button). Prefilled rather than sent: the user reads what will be asked and
  // presses enter themselves. Consumed once, so a refresh does not retype it.
  //
  // Retried on a short bounded schedule rather than fired once: the composer
  // installs its prefill bridge from its own effect, and it is not mounted at
  // all while a session is still loading. A single attempt would land on a null
  // ref and drop the message silently — the user arrives from Settings at an
  // empty box with no idea the button did anything.
  useEffect(() => {
    // Two producers: the Settings hub writes the unscoped slot, and a Course
    // Study hand-off to chat writes the "chat" one.
    const pending = consumePendingPrompt() || consumePendingPrompt("chat");
    if (!pending) return;
    let attempts = 0;
    let timer: ReturnType<typeof setTimeout>;
    const attempt = () => {
      if (prefillInputRef.current) {
        handlePrefillComposer(pending);
        return;
      }
      if (attempts++ >= 20) return; // ~2s, then give up quietly
      timer = setTimeout(attempt, 100);
    };
    timer = setTimeout(attempt, 0);
    return () => clearTimeout(timer);
  }, [handlePrefillComposer]);

  // A clickable node inside an inlined visualization SVG (data-prompt) — and the
  // html widget's sendPrompt bridge — dispatch this window event; mirror it into
  // the composer as a prefilled follow-up (user confirms before sending).
  useEffect(
    () => subscribeVisualizePrompt(handlePrefillComposer),
    [handlePrefillComposer],
  );

  const activeCap = useMemo(
    () =>
      capabilities.find(
        (capability) => capability.value === (state.activeCapability || ""),
      ) ?? getChatCapability(state.activeCapability),
    [capabilities, state.activeCapability],
  );
  // Saved conversations can outlive the capability that created them. Once
  // the catalog is available, resume those conversations with ordinary chat.
  useEffect(() => {
    if (
      !sessionIdParam ||
      state.sessionId !== sessionIdParam ||
      state.isStreaming ||
      isCapabilityCatalogLoading ||
      capabilityCatalogError ||
      !state.activeCapability
    ) return;
    if (!capabilities.some((capability) => capability.value === state.activeCapability)) {
      setCapability(null);
    }
  }, [
    capabilities,
    capabilityCatalogError,
    isCapabilityCatalogLoading,
    sessionIdParam,
    setCapability,
    state.activeCapability,
    state.isStreaming,
    state.sessionId,
  ]);
  const isQuizMode = activeCap.value === "deep_question";
  const isVisualizeMode = activeCap.value === "visualize";
  useEffect(() => {
    if (sessionIdParam && state.sessionId === sessionIdParam && state.activeCapability === "immersive_watching") {
      router.replace(watchingRoute(sessionIdParam, state.workspaceId || ""), { scroll: false });
    }
  }, [state.activeCapability, state.sessionId, state.workspaceId, sessionIdParam, router]);
  const capabilityNeedsConfig = isQuizMode || isVisualizeMode;
  const returnedResearchTurnRef = useRef<string | null>(null);

  // Deep Research is a one-shot workflow: once its confirmed-outline turn
  // reaches a terminal event, ordinary composer messages should discuss the
  // report in chat context. Keeping the mode selected caused follow-ups such
  // as "why did this stop?" to become brand-new research outlines. The Retry
  // button still submits the preserved outline explicitly as deep_research.
  useEffect(() => {
    if (state.isStreaming || state.activeCapability !== "deep_research") return;
    const latestAssistant = [...state.messages]
      .reverse()
      .find((message) => message.role === "assistant");
    if (
      !latestAssistant ||
      !shouldReturnToChatAfterResearch(latestAssistant.events)
    ) {
      return;
    }
    const terminal = [...(latestAssistant.events ?? [])]
      .reverse()
      .find((event) => event.type === "done");
    const turnKey = String(terminal?.turn_id || latestAssistant.id || "");
    if (!turnKey || returnedResearchTurnRef.current === turnKey) return;
    returnedResearchTurnRef.current = turnKey;
    setCapability(null);
    setCapabilityConfigConfirmed(false);
  }, [
    setCapability,
    state.activeCapability,
    state.isStreaming,
    state.messages,
  ]);

  // Edit-invalidates-confirm wrappers — flipping any field after the user
  // hit *Confirm* should restore the gate so they re-confirm intentionally.
  // `useCallback` keeps identities stable so the memoized ChatComposer /
  // CapabilityConfigCard don't churn on every keystroke.
  const handleChangeQuizConfig = useCallback((next: DeepQuestionFormConfig) => {
    setQuizConfig(next);
    setQuizValidationErrors([]);
    setCapabilityConfigConfirmed(false);
  }, []);
  const handleUploadQuizPdf = useCallback((file: File | null) => {
    setQuizPdf(file);
    setCapabilityConfigConfirmed(false);
  }, []);
  const handleChangeVisualizeConfig = useCallback(
    (next: VisualizeFormConfig) => {
      setVisualizeConfig(next);
      setCapabilityConfigConfirmed(false);
    },
    [],
  );
  const handleConfirmCapabilityConfig = useCallback(() => {
    setCapabilityConfigConfirmed(true);
  }, []);

  /**
   * Auto-open the right-side Activity panel when the user switches into a
   * capability that requires manual configuration (Quiz / Animator /
   * Visualize / Research). We only fire on the transition from "doesn't
   * need config" → "needs config" so we don't fight the user if they
   * close the panel themselves while still in a config-needing mode.
   *
   * Tracking via a ref (instead of deps) avoids re-firing whenever the
   * panel toggles — the open-state flip should be one-shot per cap
   * transition.
   */
  const lastCapabilityNeedsConfigRef = useRef(capabilityNeedsConfig);
  useEffect(() => {
    const prev = lastCapabilityNeedsConfigRef.current;
    lastCapabilityNeedsConfigRef.current = capabilityNeedsConfig;
    if (!prev && capabilityNeedsConfig) {
      ensureActivityPanelOpen();
    }
  }, [capabilityNeedsConfig, ensureActivityPanelOpen]);
  // Adopt UI preferences the assistant changed mid-conversation: the browser
  // otherwise keeps serving its own cached language/theme and the user is told
  // "done" while nothing visibly changes.
  useSetupSync(state.messages);
  const hasMessages = state.messages.length > 0;
  const composerPetEnabled = useComposerPetEnabled();
  // Isolate composer draft presence outside ChatWorkspace React state so
  // typing never re-renders the 500-turn ChatMessageList tree (#3494).
  const composerDraftSignal = useMemo(() => createComposerDraftSignal(false), []);
  // Opening an offline course is enough to leave first-run mode. Explicit
  // setup and attempts to ask the model still open the full wizard.
  const returningStudent = useHasStudyHistory(requestedWorkspaceId ?? "");
  const wizardDismissed = wizardDismissedSignal === wizardReopenSignal ||
    (returningStudent && wizardReopenSignal === 0);
  const wizardActive = !hasMessages && needsModelSetup && !wizardDismissed;

  const onboarding = !hasMessages && !wizardDismissed && llmOptionsLoading ? null : wizardActive;
  useIsomorphicLayoutEffect(() => {
    setFullscreenOnboarding(onboarding);
    return () => {
      setFullscreenOnboarding(null);
    };
  }, [setFullscreenOnboarding, onboarding]);
  // The stage bar reads the *last assistant turn's* event log. `currentStage`
  // only names the stage being worked on right now (and is cleared on
  // stage_end), so the finished stages and their timings have to come from the
  // events the turn already carries — no parallel reducer state, no timers.
  const { stageSteps, activeTurnEvents } = useMemo(() => {
    const messages = state.messages;
    if (state.isStreaming) {
      // Mid-turn the bar must describe the turn that is running, not the last
      // one that finished. If the assistant placeholder has not landed yet
      // there is nothing honest to show, so show nothing.
      const last = messages[messages.length - 1];
      const events = last && last.role === "assistant" ? last.events : undefined;
      return { stageSteps: buildStageSteps(events), activeTurnEvents: events };
    }
    for (let i = messages.length - 1; i >= 0; i -= 1) {
      const message = messages[i];
      if (message.role !== "assistant") continue;
      return {
        stageSteps: buildStageSteps(message.events),
        activeTurnEvents: message.events,
      };
    }
    return { stageSteps: [], activeTurnEvents: undefined };
  }, [state.messages, state.isStreaming]);
  const hasStepsSnapshot = useMemo(
    () =>
      Boolean(
        activeTurnEvents?.some(
          (ev) =>
            ev.type === "progress" &&
            Boolean(ev.metadata && (ev.metadata as Record<string, unknown>).steps_snapshot),
        ),
      ),
    [activeTurnEvents],
  );
  const hasStreamingContent = useMemo(() => {
    if (!state.isStreaming) return false;
    const last = state.messages[state.messages.length - 1];
    return Boolean(
      last &&
        last.role === "assistant" &&
        typeof last.content === "string" &&
        last.content.trim().length > 0,
    );
  }, [state.isStreaming, state.messages]);
  const petActivityPhase = useMemo(
    () =>
      deriveTurnPetActivity({
        events: activeTurnEvents,
        stageSteps,
        streaming: state.isStreaming,
        failed: state.lastTurnFailed,
      }),
    [activeTurnEvents, stageSteps, state.isStreaming, state.lastTurnFailed],
  );
  const { ref: composerRef, height: composerHeight } =
    useMeasuredHeight<HTMLDivElement>();
  const lastMessage = state.messages[state.messages.length - 1];
  const {
    containerRef: messagesContainerRef,
    endRef: messagesEndRef,
    shouldAutoScrollRef,
    scrollToBottom,
    handleScroll: handleMessagesScroll,
    isScrolledAway,
  } = useChatAutoScroll({
    hasMessages,
    isStreaming: state.isStreaming,
    composerHeight,
    messageCount: state.messages.length,
    lastMessageContent: lastMessage?.content,
    lastEventCount: lastMessage?.events?.length,
    sessionId: state.sessionId,
  });

  // Returning from a citation (`?focus=<messageId>&focusPage=<n>`) lands on the
  // message the citation came from and rings the card that started it. The
  // reader writes these two params when the return bar is clicked; they are
  // consumed once and stripped so a refresh does not re-scroll.
  const searchParams = useSearchParams();
  const focusMessageId = searchParams.get("focus") ?? "";
  const focusPageParam = searchParams.get("focusPage") ?? "";
  // T11 return trip: the question card links to the answer with
  // `from=questions&entry=<id>`; show the way back to that card.
  const returnToQuestionId =
    searchParams.get("from") === "questions" ? searchParams.get("entry") ?? "" : "";
  const focusHandledRef = useRef("");
  // Follow-up scrolls survive removal of the focus query, but not a session change.
  const [focusTimers] = useState(createChatTimers);
  useEffect(() => {
    focusHandledRef.current = "";
    return focusTimers.clear;
  }, [focusTimers, state.sessionId]);
  useEffect(() => {
    if (!focusMessageId && !focusPageParam) return;
    if (!hasMessages) return;
    const key = `${focusMessageId}:${focusPageParam}`;
    if (focusHandledRef.current === key) return;
    // The message list paints a frame or two after the session payload lands,
    // so the first attempt can legitimately find nothing. Retry a few times,
    // then give up *and still strip the params* rather than leaving a URL that
    // silently promises a highlight it never delivered.
    // A quoted turn can be long enough that the transcript paints a couple of
    // seconds after the route changes (the session payload is still in flight).
    // 16 × 300 ms covers that without leaving a promise the UI cannot keep: the
    // give-up branch still strips the params.
    let attempts = 0;
    let timer = 0;
    const settle = () => {
      const url = new URL(window.location.href);
      url.searchParams.delete("focus");
      url.searchParams.delete("focusPage");
      router.replace(`${url.pathname}${url.search}`, { scroll: false });
    };
    const attempt = () => {
      const root = messagesContainerRef.current;
      const messageNode =
        root && focusMessageId
          ? root.querySelector<HTMLElement>(`[data-chat-message-id="${focusMessageId}"]`)
          : null;
      // The card is a second gate: the message paints before its citation
      // sources finish mounting, so waiting only for the message rang nothing
      // (the card lookup ran against six buttons of trace chrome). Retry until
      // BOTH the message and the page's card are in the DOM, then act once.
      const card = messageNode && focusPageParam
        ? citationCardFor(messageNode, focusPageParam)
        : null;
      const ready = Boolean(messageNode) && (!focusPageParam || Boolean(card));
      if (!ready) {
        attempts += 1;
        if (attempts < 16) {
          timer = window.setTimeout(attempt, 300);
          return;
        }
      }
      focusHandledRef.current = key;
      const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      const scrollToMessage = () => {
        messageNode?.scrollIntoView({
          block: "center",
          behavior: reduceMotion ? "auto" : "smooth",
        });
      };
      if (messageNode) {
        // The transcript pins itself to the newest message while it paints, so
        // one scroll right here is undone a beat later. Re-aim after the paint
        // settles instead of trusting the first frame.
        scrollToMessage();
        focusTimers.schedule(scrollToMessage, 700);
        focusTimers.schedule(scrollToMessage, 1500);
      }
      if (card) {
        // Hold the ring long enough to survive the re-scroll above.
        card.classList.add("dt-citation-return");
        const removeRing = () => card.classList.remove("dt-citation-return");
        focusTimers.schedule(removeRing, 3400, removeRing);
      }
      settle();
    };
    timer = window.setTimeout(attempt, 260);
    return () => window.clearTimeout(timer);
  }, [
    focusMessageId,
    focusPageParam,
    focusTimers,
    hasMessages,
    messagesContainerRef,
    state.sessionId,
    state.messages.length,
    router,
  ]);
  const attachmentProcessing = useMemo(
    () => selectAttachmentProcessing(state.messages, state.isStreaming),
    [state.isStreaming, state.messages],
  );
  // A line the user might type next, written by the task model against the
  // conversation's own tail — general prediction, not a question to ask,
  // unlike the mastery/reading composers' hint. Empty conversations already
  // get their own richer suggestions from StarterSuggestions below, so this
  // only ever runs once there is something to continue. Cleared on session
  // switch so a prior chat's guess never lingers as this one's placeholder.
  const [askHint, setAskHint] = useState("");
  useEffect(() => {
    setAskHint("");
  }, [state.sessionId]);
  useEffect(() => {
    if (state.isStreaming || !hasMessages || !state.sessionId) return;
    let cancelled = false;
    void fetchSessionAskHint(state.sessionId).then((hint) => {
      if (!cancelled) setAskHint(hint);
    });
    return () => {
      cancelled = true;
    };
  }, [state.isStreaming, hasMessages, state.sessionId, state.messages.length]);
  const firstUserTitle = useMemo(
    () =>
      state.messages
        .find((msg) => msg.role === "user")
        ?.content.trim()
        .replace(/\s+/g, " ")
        .slice(0, 80) || "",
    [state.messages],
  );
  const persistedSessionTitle = state.sessionTitle.trim();
  const displaySessionTitle = isPlaceholderSessionTitle(persistedSessionTitle)
    ? firstUserTitle || t("New chat")
    : persistedSessionTitle;
  const sessionStoreId = state.workspaceId ?? "";

  // What a side chat opened from the viewer is about: this
  // conversation up to the tip of the branch on screen. Optimistic rows have
  // negative ids and are not on the server yet, so the tip is the last
  // persisted one; none yet means nothing to talk about.
  const viewerConversation = useMemo(() => {
    if (!state.sessionId) return null;
    for (let index = state.messages.length - 1; index >= 0; index -= 1) {
      const id = state.messages[index]?.id;
      if (typeof id === "number" && id > 0) {
        return { title: displaySessionTitle, leafMessageId: id, language: state.language };
      }
    }
    return null;
  }, [displaySessionTitle, state.language, state.messages, state.sessionId]);

  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (!matchesShortcut(event, SHORTCUTS.sideChat)) return;
      event.preventDefault();
      viewerPanelRef.current?.openSideChatTab();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const [btwState, setBtwState] = useState<{
    open: boolean;
    initialQuestion?: string;
    contextExcerpt?: string;
  }>({ open: false });
  const openBtw = useCallback(
    (opts?: { initialQuestion?: string; contextExcerpt?: string }) => {
      setBtwState({
        open: true,
        initialQuestion: opts?.initialQuestion,
        contextExcerpt: opts?.contextExcerpt,
      });
    },
    [],
  );

  useEffect(() => {
    const onAltSlash = (event: globalThis.KeyboardEvent) => {
      if (event.defaultPrevented || isImeComposing(event)) return;
      if (
        event.altKey &&
        !event.ctrlKey &&
        !event.metaKey &&
        !event.shiftKey &&
        (event.code === "Slash" || event.key === "/")
      ) {
        event.preventDefault();
        openBtw();
      }
    };
    window.addEventListener("keydown", onAltSlash);
    return () => window.removeEventListener("keydown", onAltSlash);
  }, [openBtw]);

  // Little Tutor threads filed under this conversation's messages. The hook
  // refreshes on session-list changes, so a thread's first turn shows up under
  // its message without a reload.
  const { threads, byMessageId: threadsByMessageId } = useSessionThreads(
    state.sessionId,
    state.workspaceId,
  );

  const openMessageThread = useCallback((thread: SessionSummary) => {
    viewerPanelRef.current?.openSideChatThread(thread);
  }, []);

  const deleteMessageThread = useCallback(
    async (thread: SessionSummary) => {
      try {
        await deleteSession(thread.session_id, state.workspaceId || undefined);
        viewerPanelRef.current?.closeSideChatThread(thread.session_id);
      } catch (error) {
        notify(
          error instanceof Error
            ? error.message
            : t("The tutor thread could not be deleted."),
          { tone: "error" },
        );
        throw error;
      }
    },
    [state.workspaceId, t],
  );

  /** Remove a thread from this message without deleting the conversation. */
  const detachMessageThread = useCallback(
    async (thread: SessionSummary) => {
      try {
        await updateSessionOrganization(
          thread.session_id,
          { tutor_source_message_id: null },
          state.workspaceId || undefined,
        );
        // The tab showing this thread may still hold the old anchor; left
        // alone, its next send would file the thread back under the message
        // the learner just detached. A tab already moved by a newer selection
        // keeps that anchor.
        viewerPanelRef.current?.clearSideChatSource(
          thread.session_id,
          thread.preferences?.tutor_source_message_id ?? null,
        );
      } catch (error) {
        notify(
          error instanceof Error
            ? error.message
            : t("The tutor thread could not be detached."),
          { tone: "error" },
        );
        throw error;
      }
    },
    [state.workspaceId, t],
  );
  /** Delete a turn and release any side-chat tab the server detached from it. */
  const handleDeleteTurn = useCallback(
    async (messageId: number) => {
      const { detachedThreadIds, deletedMessageIds } = await deleteTurn(messageId);
      for (const threadSessionId of detachedThreadIds) {
        // A turn delete removes a user row and its assistant row. Only forget
        // a tab still filed under one of those rows: a learner may already
        // have selected a newer passage, and that pending anchor must survive.
        for (const deletedMessageId of deletedMessageIds) {
          viewerPanelRef.current?.clearSideChatSource(
            threadSessionId,
            deletedMessageId,
          );
        }
      }
    },
    [deleteTurn],
  );

  const notebookReferenceGroups = useMemo(() => {
    const groups = new Map<string, { notebookName: string; count: number }>();
    selectedNotebookRecords.forEach((record) => {
      const existing = groups.get(record.notebookId);
      if (existing) {
        existing.count += 1;
      } else {
        groups.set(record.notebookId, {
          notebookName: record.notebookName,
          count: 1,
        });
      }
    });
    return Array.from(groups.entries()).map(([notebookId, value]) => ({
      notebookId,
      ...value,
    }));
  }, [selectedNotebookRecords]);
  const notebookReferencesPayload = useMemo(() => {
    const grouped = new Map<string, string[]>();
    selectedNotebookRecords.forEach((record) => {
      const current = grouped.get(record.notebookId) || [];
      current.push(record.id);
      grouped.set(record.notebookId, current);
    });
    return Array.from(grouped.entries()).map(([notebook_id, record_ids]) => ({
      notebook_id,
      record_ids,
    }));
  }, [selectedNotebookRecords]);
  const bookReferencesPayload = useMemo(
    () => selectedBooksToPayload(selectedBookReferences),
    [selectedBookReferences],
  );
  const readingReferencesPayload = useMemo(
    () => selectedReadingsToPayload(selectedReadingReferences),
    [selectedReadingReferences],
  );
  // Chat-history and imported-agent references are both just session ids and
  // share one backend field. Merge + de-dupe them here.
  const historyReferencesPayload = useMemo(
    () =>
      Array.from(
        new Set([
          ...selectedHistorySessions.map((session) => session.sessionId),
          ...selectedAgentSessions.map((session) => session.sessionId),
        ]),
      ),
    [selectedHistorySessions, selectedAgentSessions],
  );
  const questionNotebookReferencesPayload = useMemo(
    () => selectedQuestionEntries.map((entry) => entry.id),
    [selectedQuestionEntries],
  );
  const memoryReferencesPayload = useMemo(
    () => [...selectedMemoryFiles],
    [selectedMemoryFiles],
  );
  const { modalMessages: chatSaveMessages, payload: chatSavePayload } =
    useMemo(
      () =>
        buildConversationNotebookSave(state.messages, {
          source: "chat",
          fallbackTitle: "Chat Session",
          activeCapability: state.activeCapability,
          language: state.language,
          sessionId: state.sessionId,
        }),
      [
        state.activeCapability,
        state.language,
        state.messages,
        state.sessionId,
      ],
    );
  // ─── Turn navigator ───
  // One tick per question the user asked, rendered in the transcript's
  // left gutter (see ``TurnNavigator``). The outline is derived from the
  // same visible-path walk the message list uses, so switching an edit
  // branch reshapes both together.
  const chatOutline = useMemo(
    () => buildChatOutline(state.messages, state.selectedBranches),
    [state.messages, state.selectedBranches],
  );
  /** Bring a question back on screen and mark where the user landed. */
  const jumpToTurn = useCallback(
    (key: string) => {
      const container = messagesContainerRef.current;
      // 56 px clears the scrollport's top fade so the bubble lands fully
      // opaque rather than half-dissolved under the mask.
      if (scrollToChatTurn(container, key, { topOffset: 56, flash: true })) {
        // Release the streaming pin: otherwise the next content delta snaps
        // the reader straight back to the bottom they just left.
        shouldAutoScrollRef.current = false;
      }
    },
    [messagesContainerRef, shouldAutoScrollRef],
  );
  /** Leave history and start following the live end of the turn again. */
  const resumeFollowingLatest = useCallback(() => {
    shouldAutoScrollRef.current = true;
    scrollToBottom("instant");
  }, [scrollToBottom, shouldAutoScrollRef]);

  /* A card waiting on the user is the one thing that MUST be on screen: the
     turn cannot continue until they act on it. Reading the question that
     precedes it normally scrolls up, which releases the streaming pin — so a
     quiz card would appear below the fold, under the composer, and the
     conversation looked stalled. Re-arm the pin and land on the card. */
  /* Two questions, and a mastery card answers them differently. It must be on
     screen — it is the learner's move — but it did not pause its turn, so
     their next message is a new turn, not a reply into a finished one. Hence
     the wider predicate for the pin and the pause-only one for routing. */
  const awaitingUserCard = hasPendingUserCard(lastMessage?.events);
  const awaitingUserReply = hasPendingAskUser(lastMessage?.events);
  const displayedSessionRef = useRef<{
    key: string;
    boundFromKey: string | null;
  } | null>({
    key: state.sessionKey,
    boundFromKey: state.boundFromKey ?? null,
  });
  useIsomorphicLayoutEffect(() => {
    displayedSessionRef.current = {
      key: state.sessionKey,
      boundFromKey: state.boundFromKey ?? null,
    };
    return () => {
      displayedSessionRef.current = null;
    };
  }, [state.sessionKey, state.boundFromKey]);
  const isDisplayedSession = useCallback((targetKey: string) => {
    const current = displayedSessionRef.current;
    return Boolean(
      current && (current.key === targetKey || current.boundFromKey === targetKey),
    );
  }, []);
  useEffect(() => {
    if (!awaitingUserCard) return;
    shouldAutoScrollRef.current = true;
    // One frame later: the card has to be laid out before the bottom it
    // defines exists.
    const frame = requestAnimationFrame(() => scrollToBottom("instant"));
    return () => cancelAnimationFrame(frame);
  }, [awaitingUserCard, scrollToBottom, shouldAutoScrollRef]);

  // Deliberately does not catch. `CopyActionButton` renders 已复制 off this
  // promise resolving, so swallowing the failure here is what made the button
  // announce a success that never happened — to screen readers included.
  const copyAssistantMessage = useCallback(
    (content: string) => copyText(content),
    [],
  );
  // Freeze just the visible answer at click time. A later turn or a hidden
  // reasoning trace must never be swept into this notebook selection.
  const handleSaveReply = useCallback((content: string, messageId: number | undefined, replyKey: string) => {
    if (!content.trim()) return;
    const selection = buildConversationNotebookSave(
      [{ role: "assistant", content }],
      {
        source: "chat",
        fallbackTitle: notebookTitle(content, 64) || t("Assistant"),
        sourceMessageId: messageId,
        activeCapability: state.activeCapability,
        language: state.language,
        sessionId: state.sessionId,
      },
    );
    if (selection.payload) {
      setSaveTarget({ ...selection, replyKey });
    }
  }, [state.activeCapability, state.language, state.sessionId, t]);

  /* ---- URL-driven session loading ---- */

  const navigateToHome = useCallback(() => {
    router.replace(scopedUrl("/chat"), { scroll: false });
  }, [router]);

  /** Abort in-flight load + navigate home. */
  const cancelSessionLoad = useCallback(() => {
    loadAbortRef.current?.abort();
    loadAbortRef.current = null;
    setSessionLoading(false);
    setSessionLoadFailed(false);
    navigateToHome();
  }, [navigateToHome]);

  /**
   * Shared helper: kick off a load. The user can cancel via the ✕ button.
   *
   * A session we already hold in memory is painted right away and refreshed
   * in the background — switching back to a conversation read earlier in this
   * visit costs nothing, and the overlay is reserved for the case where we
   * genuinely have nothing to show.
   *
   * The wait is bounded. A fetch that never settles used to leave the overlay
   * spinning forever with no way out but abandoning the conversation, and a
   * fetch that *failed* used to replace the URL with /chat — dropping the
   * session id, so a transient error read as "my history is gone". Both now
   * end in the same terminal, retryable state with the id still in the URL.
   */
  const startSessionLoad = useCallback(
    (sid: string) => {
      loadAbortRef.current?.abort();
      const ctrl = new AbortController();
      loadAbortRef.current = ctrl;
      const cached = showCachedSession(sid);
      setSessionLoading(!cached);
      setSessionLoadFailed(false);

      // Aborting is how the timeout stops waiting, so it has to be
      // distinguishable from the user's ✕ and from a newer load taking over:
      // those two own the resulting state, a timeout does not.
      let timedOut = false;
      const timeout = setTimeout(() => {
        timedOut = true;
        ctrl.abort();
      }, SESSION_LOAD_TIMEOUT_MS);

      void loadSession(sid, { signal: ctrl.signal, revalidate: cached })
        .then(() => {
          clearTimeout(timeout);
          if (!ctrl.signal.aborted) {
            loadAbortRef.current = null;
            setSessionLoading(false);
            // Settle at the bottom once the transcript is really laid out.
            // The layout-effect pin runs as the messages first render, when
            // lazily-loaded images (ChatMessages `loading="lazy"`) and the
            // `next/dynamic` capability viewers have not contributed their
            // heights yet, so its `scrollHeight` is short and the viewport
            // stops above the true bottom. One frame later those are in.
            //
            // Only on a cold open. A cached session is already painted at
            // the bottom and this resolves after a background revalidate —
            // re-arming there would yank a reader who had scrolled up.
            if (!cached) {
              shouldAutoScrollRef.current = true;
              requestAnimationFrame(() => {
                requestAnimationFrame(() => {
                  // A newer session may have superseded this one while the
                  // two frames elapsed; that load owns the viewport now.
                  if (!ctrl.signal.aborted && shouldAutoScrollRef.current) scrollToBottom("instant");
                });
              });
            }
          }
        })
        .catch(() => {
          clearTimeout(timeout);
          const surface = shouldSurfaceLoadFailure({
            aborted: ctrl.signal.aborted,
            timedOut,
            cached,
          });
          // A newer load (or the user's ✕) owns the state from here, and a
          // failed background refresh leaves the cached copy on screen.
          if (!surface) return;
          loadAbortRef.current = null;
          setSessionLoading(false);
          setSessionLoadFailed(true);
        });
    },
    [loadSession, showCachedSession, scrollToBottom, shouldAutoScrollRef],
  );

  const retrySessionLoad = useCallback(() => {
    if (sessionIdParam) startSessionLoad(sessionIdParam);
  }, [sessionIdParam, startSessionLoad]);

  // Initial mount — load the session from the URL.
  // Uses a ref-based flag so Strict Mode double-mount doesn't break the flow:
  // when React tears down + re-mounts in dev, we reset initialLoadRef in
  // cleanup so the second mount restarts the load cleanly. The abort is
  // deliberately OMITTED from cleanup — cancelSessionLoad handles
  // user-initiated cancellation.
  useEffect(() => {
    if (initialLoadRef.current) return;
    initialLoadRef.current = true;
    if (sessionIdParam) {
      startSessionLoad(sessionIdParam);
    } else {
      newSession({ workspaceId: requestedWorkspaceId });
    }
    return () => {
      initialLoadRef.current = false;
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // When URL param changes (sidebar navigation), load the corresponding session
  const prevWorkspaceParam = useRef(requestedWorkspaceId);
  useEffect(() => {
    if (prevWorkspaceParam.current === requestedWorkspaceId) return;
    prevWorkspaceParam.current = requestedWorkspaceId;
    if (!sessionIdParam && state.workspaceId !== requestedWorkspaceId) {
      newSession({ workspaceId: requestedWorkspaceId });
    }
  }, [requestedWorkspaceId, sessionIdParam, newSession, state.workspaceId]);

  const prevSessionIdParam = useRef(sessionIdParam);
  useEffect(() => {
    if (sessionIdParam === prevSessionIdParam.current) return;
    prevSessionIdParam.current = sessionIdParam;
    // Abort any in-flight session load from the previous param
    loadAbortRef.current?.abort();
    loadAbortRef.current = null;
    if (sessionIdParam) {
      if (sessionIdParam === state.sessionId) {
        setSessionLoading(false);
        setSessionLoadFailed(false);
        return;
      }
      startSessionLoad(sessionIdParam);
    } else {
      newSession({ workspaceId: requestedWorkspaceId });
      setSessionLoading(false);
      setSessionLoadFailed(false);
    }
  }, [sessionIdParam, startSessionLoad, newSession, state.sessionId, requestedWorkspaceId]);

  // When a new session_id is assigned by the server, update the URL
  useEffect(() => {
    if (
      state.sessionId &&
      !sessionIdParam &&
      state.sessionId !== entrySessionId.current
    ) {
      router.replace(scopedUrl(`/chat/${encodeURIComponent(state.sessionId)}`, state.workspaceId || ""), {
        scroll: false,
      });
    }
  }, [state.sessionId, state.workspaceId, sessionIdParam, router]);

  useEffect(() => {
    setActiveSessionId(state.sessionId || sessionIdParam || null);
  }, [state.sessionId, sessionIdParam, setActiveSessionId]);

  const refreshKnowledgeBases = useCallback(
    async (options?: { force?: boolean }) => {
      try {
        const list = await listKnowledgeBases({ force: options?.force });
        setKnowledgeBases(list);
        setKnowledgeBasesLoaded(true);
      } catch {
        setKnowledgeBasesLoaded(false);
        setKnowledgeBases([]);
      }
    },
    [],
  );

  /* Load KBs.
   *
   * Switching sessions remounts this page (the session id is a route
   * segment), so these mount-time loads run again on every switch. They read
   * through the shared client cache rather than forcing a refetch: forcing
   * would put a handful of session-independent requests on the wire in
   * parallel with the session fetch itself, and they'd compete for the same
   * six connections — that, not the conversation's length, is what used to
   * make opening a chat feel slow. The focus/visibility listener below is
   * what keeps these values fresh. */
  useEffect(() => {
    void refreshKnowledgeBases();
  }, [refreshKnowledgeBases]);

  // A physical KB delete does not cascade into persisted session preferences.
  // Reconcile only after a successful fetch: an empty result then means every
  // KB was deleted, while a failed request must keep the existing selection.
  useEffect(() => {
    if (!knowledgeBasesLoaded) return;
    const selected = state.knowledgeBases;
    const pruned = selected.filter((name) => availableKbNames.has(name));
    if (pruned.length !== selected.length) setKBs(pruned);
  }, [availableKbNames, knowledgeBasesLoaded, state.knowledgeBases, setKBs]);

  const refreshUserEnabledTools = useCallback(
    async (options?: { force?: boolean }) => {
      try {
        const list = await getEnabledOptionalTools({ force: options?.force });
        setUserEnabledTools(list);
      } catch {
        setUserEnabledTools([]);
      }
    },
    [],
  );

  /* Load user tool prefs */
  useEffect(() => {
    void refreshUserEnabledTools();
  }, [refreshUserEnabledTools]);

  useEffect(() => {
    if (sessionIdParam || state.llmSelection || !activeLLMDefault) return;
    setLLMSelection(activeLLMDefault);
  }, [activeLLMDefault, setLLMSelection, sessionIdParam, state.llmSelection]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const refresh = () => {
      void refreshKnowledgeBases({ force: true });
      void refreshLLMOptions({ force: true, background: true });
      // Picks up toggles the user changed in another tab (/settings#tools).
      invalidateEnabledOptionalToolsCache();
      void refreshUserEnabledTools({ force: true });
    };
    const refreshWhenVisible = () => {
      if (document.visibilityState === "visible") refresh();
    };
    window.addEventListener("focus", refresh);
    window.addEventListener("pageshow", refresh);
    document.addEventListener("visibilitychange", refreshWhenVisible);
    return () => {
      window.removeEventListener("focus", refresh);
      window.removeEventListener("pageshow", refresh);
      document.removeEventListener("visibilitychange", refreshWhenVisible);
    };
  }, [refreshKnowledgeBases, refreshLLMOptions, refreshUserEnabledTools]);

  /* Composer setup requested by the URL that opened this page. Runs once:
     from here on the composer is the user's to change. */
  useEffect(() => {
    if (typeof window === "undefined" || launchIntentAppliedRef.current) return;
    const intent = readChatLaunchIntent(window.location.search);
    const launchCourse = new URLSearchParams(window.location.search)
      .get("course")
      ?.trim();
    if (launchCourse) {
      setCourseId(launchCourse);
      launchCourseRef.current = launchCourse;
    }
    // Capability identity is backend-owned. Do not resolve a deep link against
    // the temporary chat-only fallback while the catalog request is in flight.
    if (intent.capability !== null && isCapabilityCatalogLoading) return;
    launchIntentAppliedRef.current = true;
    if (intent.capability !== null) handleSelectCapability(intent.capability);
    else if (intent.tools.length) {
      const valid = intent.tools.filter((t): t is ToolName =>
        ALL_TOOLS.some((d) => d.name === t),
      );
      if (valid.length) setTools(Array.from(new Set(valid)));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isCapabilityCatalogLoading]);

  /* What a conversation inherits from the course it opens in: its mode, its
     persona, and its material.

     The server has always been willing to supply these (`_apply_course_defaults`
     in turn_runtime) — but only for a payload that omits the fields, and this
     composer always sends all three, so the branch never ran for anyone using
     the app. Doing it here instead also puts the inheritance where the learner
     can see it: the mode chip and the knowledge-base selection visibly become
     the course's before they type, and stay theirs to override.

     Applied once, and only to a conversation launched into the course with
     nothing said yet: an explicit `?capability=` is the learner being specific
     and outranks the course, and a transcript already underway keeps whatever
     it has been running as. */
  useEffect(() => {
    if (courseDefaultsAppliedRef.current) return;
    const launched = launchCourseRef.current;
    if (!launched || !courses.length || hasMessages) return;
    const course = courses.find((item) => item.id === launched);
    if (!course) return;
    courseDefaultsAppliedRef.current = true;
    const explicitCapability = readChatLaunchIntent(
      window.location.search,
    ).capability;
    if (explicitCapability === null && course.default_capability) {
      handleSelectCapability(course.default_capability);
    }
    if (course.default_persona) setPersonaSelection(course.default_persona);
    // The course's own reading is what a conversation inside it should be able
    // to search. Only seeds an untouched selection — never clears one the
    // learner already made.
    const courseKbs = course.resources
      .filter((resource) => resource.kind === "knowledge_base")
      .map((resource) => resource.ref_id);
    if (courseKbs.length && state.knowledgeBases.length === 0) {
      setKBs(courseKbs);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [courses, hasMessages]);

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      const t = e.target as Node;
      if (
        capMenuRef.current &&
        !capMenuRef.current.contains(t) &&
        capBtnRef.current &&
        !capBtnRef.current.contains(t)
      )
        setCapMenuOpen(false);
      if (
        spaceMenuRef.current &&
        !spaceMenuRef.current.contains(t) &&
        spaceBtnRef.current &&
        !spaceBtnRef.current.contains(t)
      )
        setSpaceMenuOpen(false);
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, []);

  // Keep state.enabledTools = (user's toggleable set) ∩ (capability's allowed
  // set). Re-runs when the user flips a toggle in /settings#tools or when
  // the active capability changes. The composer no longer owns this — the
  // /settings#tools page is the single switchboard.
  useEffect(() => {
    if (userEnabledTools === null) return;
    const allowed = new Set(activeCap.allowedTools);
    const next = userEnabledTools.filter((tool) =>
      allowed.has(tool as ToolName),
    );
    const current = state.enabledTools;
    const same =
      current.length === next.length &&
      current.every((tool, idx) => tool === next[idx]);
    if (!same) setTools(next);
  }, [activeCap.allowedTools, setTools, state.enabledTools, userEnabledTools]);

  /* ---- handlers ---- */

  /* Changing the course from the composer. An existing conversation is moved
     right away rather than at the next turn: the sidebar groups by this, so a
     move the learner made but never "confirmed" by typing would look like it
     did not take. A conversation with no session yet has nothing to write to —
     its binding rides along with the first turn's `_course_id`. */
  const handleSelectCourse = useCallback(
    (nextCourseId: string) => {
      setCourseId(nextCourseId);
      const sid = state.sessionId;
      if (!sid) return;
      void updateSessionOrganization(sid, {
        course_id: nextCourseId,
      }).catch(() => {
        // The turn's own `_course_id` still carries the change, so a failed
        // eager write costs the sidebar an immediate regroup, nothing more.
      });
    },
    [setCourseId, state.sessionId],
  );

  const handleSelectCapability = useCallback(
    (value: string) => {
      const cap =
        capabilities.find((capability) => capability.value === value) ??
        capabilities[0] ??
        getChatCapability("");
      setCapability(cap.value || null);
      // Per-capability tool selection now derives from the user's saved
      // settings (/settings#tools) intersected with the capability's
      // allow-list.
      const baseline =
        userEnabledTools === null ? cap.allowedTools : userEnabledTools;
      const enabledToolsForCap = baseline.filter((tool) =>
        cap.allowedTools.includes(tool as ToolName),
      );
      setTools(enabledToolsForCap);
      // Switching capability invalidates any prior config confirmation —
      // the new capability has its own form that needs explicit confirm.
      setCapabilityConfigConfirmed(false);
      setCapMenuOpen(false);
      // Create mode only makes sense on the plain chat loop (`cap.value`
      // empty); any other mode drops it. Picking Create itself goes through
      // `setCreateTarget` → the tray's `onChange`, which calls back here
      // with `""` — a no-op for this guard.
      if (cap.value) setCreateTarget(null);
    },
    [capabilities, setCapability, setTools, setCreateTarget, userEnabledTools],
  );

  const fileToAttachment = fileToPendingAttachment;

  const showAttachmentError = useCallback((message: string) => {
    setAttachmentError(message);
    if (attachmentErrorTimer.current) {
      clearTimeout(attachmentErrorTimer.current);
    }
    attachmentErrorTimer.current = setTimeout(() => {
      setAttachmentError(null);
      attachmentErrorTimer.current = null;
    }, 4000);
  }, []);

  const filterAndReportFiles = useCallback(
    (files: File[]): File[] => {
      const { accepted, rejected } = selectAttachmentFiles(
        files,
        attachments.reduce((total, item) => total + (item.size ?? 0), 0),
        attachmentLimits,
      );
      if (rejected.length) {
        const remainingByName = new Map<string, File[]>();
        for (const f of files) {
          const bucket = remainingByName.get(f.name) ?? [];
          bucket.push(f);
          remainingByName.set(f.name, bucket);
        }
        const handoffEligible: File[] = [];
        const remainingRejected: Array<{
          name: string;
          reason: (typeof rejected)[number]["reason"];
          file?: File;
        }> = [];
        for (const item of rejected) {
          const matchedFile = remainingByName.get(item.name)?.shift();
          if (
            item.reason === "too_large" &&
            matchedFile &&
            isReadableKbDocument(matchedFile.name) &&
            matchedFile.size <= MAX_STREAMING_MATERIAL_BYTES
          ) {
            handoffEligible.push(matchedFile);
          } else {
            remainingRejected.push({ ...item, file: matchedFile });
          }
        }
        if (handoffEligible.length > 0) {
          setHandoffFiles(handoffEligible);
        }
        if (remainingRejected.length > 0) {
          const first = remainingRejected[0];
          let msg: string;
          if (first.reason === "too_large") {
            msg =
              first.file && first.file.size > MAX_STREAMING_MATERIAL_BYTES
                ? t("File exceeds the 200 MB upload limit: {{name}}", {
                    name: first.name,
                  })
                : t("File too large: {{name}}", { name: first.name });
          } else if (first.reason === "quota") {
            msg = t("Too many files, skipped some");
          } else {
            msg = t("Unsupported file type: {{name}}", { name: first.name });
          }
          showAttachmentError(msg);
        }
      }
      return accepted;
    },
    [attachments, attachmentLimits, showAttachmentError, t],
  );

  const handlePaste = useCallback(
    async (event: React.ClipboardEvent) => {
      const items = Array.from(event.clipboardData.items);
      const files = items
        .filter((item) => item.kind === "file")
        .map((item) => item.getAsFile())
        .filter((f): f is File => f !== null);
      const accepted = filterAndReportFiles(files);
      if (!accepted.length) return;
      event.preventDefault();
      const next = await Promise.all(accepted.map(fileToAttachment));
      setAttachments((prev) => [...prev, ...next]);
    },
    [fileToAttachment, filterAndReportFiles],
  );

  const removeAttachment = useCallback((index: number) => {
    setAttachments((prev) => prev.filter((_, i) => i !== index));
  }, []);

  const handlePreviewPendingAttachment = useCallback(
    (index: number) => {
      const a = attachments[index];
      if (!a) return;
      setPreviewSource({
        filename: a.filename,
        mimeType: a.mimeType,
        type: a.type,
        base64: a.base64,
        size: a.size,
      });
    },
    [attachments],
  );

  // Fold all messages once per state.messages change to power the
  // SessionActivityPanel on the right (tools, KBs, space refs, attachments).
  const sessionActivity = useMemo(
    () =>
      buildSessionActivity(state.messages, {
        availableKbNames: knowledgeBasesLoaded ? availableKbNames : undefined,
      }),
    [state.messages, availableKbNames, knowledgeBasesLoaded],
  );

  // Context-window readout for the composer chip: the newest turn that was
  // actually measured. Walking newest-first is what keeps the number steady
  // while a new turn streams — the in-flight assistant message has no result
  // event yet, so the walk falls through to the last completed turn and the
  // chip flips exactly once, when the new measurement lands.
  const contextBudget = useContextBudget(state.messages);

  /**
   * Capability-config card rendered at the bottom of the Activity panel.
   *
   * Returns null for capabilities that don't need explicit configuration
   * (Chat / Solve) — the Activity panel falls back to its standard
   * sections (tools, KBs, space, attachments) plus the empty-state card.
   *
   * For Quiz / Animator / Visualize / Research, we wrap the matching bare
   * ConfigPanel in a `CapabilityConfigCard` that provides the header,
   * Confirm button, and validation-error display. The Confirm gate is
   * wired through `capabilityConfigConfirmed` / `handleConfirmCapabilityConfig`.
   */
  const capabilityConfigSection = useMemo(() => {
    if (!capabilityNeedsConfig) return null;
    if (isQuizMode) {
      return (
        <CapabilityConfigCard
          capability="deep_question"
          confirmed={capabilityConfigConfirmed}
          canConfirm={quizValidationErrors.length === 0}
          validationErrors={quizValidationErrors}
          onConfirm={handleConfirmCapabilityConfig}
        >
          <QuizConfigPanel
            value={quizConfig}
            onChange={handleChangeQuizConfig}
            uploadedPdf={quizPdf}
            onUploadPdf={handleUploadQuizPdf}
          />
        </CapabilityConfigCard>
      );
    }
    if (isVisualizeMode) {
      return (
        <CapabilityConfigCard
          capability="visualize"
          confirmed={capabilityConfigConfirmed}
          canConfirm
          onConfirm={handleConfirmCapabilityConfig}
        >
          <VisualizeConfigPanel
            value={visualizeConfig}
            onChange={handleChangeVisualizeConfig}
          />
        </CapabilityConfigCard>
      );
    }
    return null;
  }, [
    capabilityNeedsConfig,
    isQuizMode,
    isVisualizeMode,
    capabilityConfigConfirmed,
    handleConfirmCapabilityConfig,
    quizConfig,
    quizValidationErrors,
    quizPdf,
    handleChangeQuizConfig,
    handleUploadQuizPdf,
    visualizeConfig,
    handleChangeVisualizeConfig,
  ]);

  // Clicking an attachment (from the Activity home or from a chat message)
  // routes into the panel as a new file tab. It auto-opens and the
  // preference is persisted so a follow-up click feels instant.
  const handlePreviewMessageAttachment = useCallback((a: MessageAttachment) => {
    viewerPanelRef.current?.openFileTab(a);
  }, []);

  // Event-delegated link interception inside the messages container. When
  // the user clicks an http(s) link in an assistant message, we open it as
  // a Viewer tab instead of letting the browser navigate / open a new tab.
  // Cmd/ctrl/shift + click keep their standard meaning (open in browser).
  const handleMessagesClick = useCallback((event: React.MouseEvent) => {
    if (event.defaultPrevented) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)
      return;
    if (event.button !== 0) return;
    const target = event.target as HTMLElement | null;
    if (!target) return;
    const anchor = target.closest<HTMLAnchorElement>("a[href]");
    if (!anchor) return;
    const href = anchor.getAttribute("href");
    if (!href) return;
    if (!/^https?:\/\//i.test(href)) return;
    event.preventDefault();
    viewerPanelRef.current?.openWebTab(href);
  }, []);

  const handleMessagesSelection = useCallback(() => {
    const container = messagesContainerRef.current;
    const selection = window.getSelection();
    if (
      !container ||
      !selection ||
      selection.isCollapsed ||
      !selection.rangeCount
    ) {
      setSelectedPassage(null);
      return;
    }
    const range = selection.getRangeAt(0);
    if (!container.contains(range.commonAncestorContainer)) {
      setSelectedPassage(null);
      return;
    }
    const text = textFromDomSelection(selection);
    // Only text inside a message: not the trace chrome around it.
    const inMessage = (node: Node | null) =>
      Boolean(
        (node instanceof HTMLElement ? node : node?.parentElement)?.closest(
          "[data-chat-message-id]",
        ),
      );
    if (text.length < 2 || !inMessage(selection.anchorNode) || !inMessage(selection.focusNode)) {
      setSelectedPassage(null);
      return;
    }
    const rects = range.getClientRects();
    const rect =
      rects.length > 0
        ? rects[rects.length - 1]
        : range.getBoundingClientRect();
    // The selection may span messages; the anchor is where the learner
    // started, so that is the message the follow-up is filed under.
    const anchorElement =
      selection.anchorNode instanceof HTMLElement
        ? selection.anchorNode
        : selection.anchorNode?.parentElement;
    const rawMessageId =
      anchorElement
        ?.closest("[data-chat-message-id]")
        ?.getAttribute("data-chat-message-id") ?? "";
    const messageId = /^-?\d+$/.test(rawMessageId)
      ? Number(rawMessageId) > 0
        ? Number(rawMessageId)
        : null
      : rawMessageId || null;
    setSelectedPassage({
      text,
      anchor: { left: rect.left, right: rect.right, top: rect.top, bottom: rect.bottom },
      messageId,
    });
  }, [messagesContainerRef]);

  const dismissSelectedPassage = useCallback(() => {
    setSelectedPassage(null);
    window.getSelection()?.removeAllRanges();
  }, []);

  // The actions follow the selection: they go when it is cleared from
  // anywhere (a click outside the transcript never reaches the handler
  // above), and move with it when the transcript scrolls.
  const passageShown = selectedPassage !== null;
  useEffect(() => {
    if (!passageShown) return;
    const onSelectionChange = () => {
      if (window.getSelection()?.isCollapsed ?? true) setSelectedPassage(null);
    };
    document.addEventListener("selectionchange", onSelectionChange);
    window.addEventListener("scroll", handleMessagesSelection, true);
    return () => {
      document.removeEventListener("selectionchange", onSelectionChange);
      window.removeEventListener("scroll", handleMessagesSelection, true);
    };
  }, [passageShown, handleMessagesSelection]);

  const handleQuoteReply = useCallback(
    (payload: { quote: string; messageId?: number | string; role: "assistant" | "user" }) => {
      const quote = makeQuoteReplyAttachment(payload.quote, {
        sourceMessageId: payload.messageId,
        sourceRole: payload.role,
      });
      if (!quote) return;
      setAttachments((prev) => [
        ...prev.filter((item) => !isQuoteAttachment(item)),
        quote,
      ]);
      focusComposerRef.current?.();
    },
    [],
  );

  // "Add to chat": the passage rides the next message as a quote.
  const addSelectedPassageToChat = useCallback(() => {
    const quote = selectedPassage
      ? makeQuoteReplyAttachment(selectedPassage.text, {
          sourceMessageId: selectedPassage.messageId,
          sourceRole: "assistant",
        })
      : null;
    if (quote) {
      setAttachments((prev) =>
        prev.some((item) => isQuoteAttachment(item) && item.text === quote.text)
          ? prev
          : [...prev, quote],
      );
      focusComposerRef.current?.();
    }
    dismissSelectedPassage();
  }, [dismissSelectedPassage, selectedPassage]);

  const askAboutSelectedPassage = useCallback(
    (responder: SideChatResponder) => {
      if (selectedPassage) {
        viewerPanelRef.current?.openSideChatTab({
          responder,
          quote: selectedPassage.text,
          sourceMessageId: selectedPassage.messageId,
        });
      }
      dismissSelectedPassage();
    },
    [dismissSelectedPassage, selectedPassage],
  );

  const handleMessagesCopy = useCallback(
    (event: React.ClipboardEvent<HTMLDivElement>) => {
      const selection = window.getSelection();
      const container = messagesContainerRef.current;
      if (!selection || !container || selection.isCollapsed) return;
      if (
        !selection.rangeCount ||
        !container.contains(selection.getRangeAt(0).commonAncestorContainer)
      ) {
        return;
      }
      const remapped = textFromDomSelection(selection);
      const raw = normalizeSelectedText(selection.toString());
      if (!remapped || remapped === raw) return;
      event.clipboardData.setData("text/plain", remapped);
      event.preventDefault();
    },
    [messagesContainerRef],
  );

  const handleClosePreview = useCallback(() => {
    setPreviewSource(null);
  }, []);
  const handlePeekCitation = useCallback(
    (
      citation: Citation,
      openInReader: (targetPage?: number) => Promise<void>,
    ) => {
      setPreviewSource(null);
      setCitationPeek({ citation, openInReader });
    },
    [],
  );
  const handleCloseCitationPeek = useCallback(() => {
    setCitationPeek(null);
  }, []);

  // SYN-03: In standalone /chat, clicking any inline `.dt-cite-pill` (`dt:citation-jump`)
  // fuzzy-matches the cited book against the Reading library and slides open CitationPeekDrawer
  // with exact physical-page preview + 1-click FSRS Card Inbox staging.
  const readingMaterialsCacheRef = useRef<MaterialInfo[] | null>(null);
  useEffect(() => {
    const onCiteJump = (ev: Event) => {
      const detail = (ev as CustomEvent<{ source?: string; page?: number }>).detail;
      if (!detail) return;
      const rawSource = String(detail.source || "").trim();
      const targetPage =
        typeof detail.page === "number" && Number.isFinite(detail.page) && detail.page >= 1
          ? Math.floor(detail.page)
          : 1;
      void (async () => {
        let materials = readingMaterialsCacheRef.current;
        if (!materials) {
          try {
            materials = await listMaterials();
            readingMaterialsCacheRef.current = materials;
          } catch {
            materials = [];
          }
        }
        const norm = (s: string) =>
          s
            .toLowerCase()
            .replace(/\.(pdf|epub|md|txt|docx)$/i, "")
            .replace(/[\s_\-·.,，。()（）【】[\]]+/g, "");
        const needle = norm(rawSource);
        let matched: MaterialInfo | undefined;
        if (needle && materials.length > 0) {
          matched =
            materials.find(
              (m) =>
                norm(m.material_id) === needle ||
                norm(m.title || "") === needle ||
                norm(m.filename || "") === needle,
            ) ??
            materials.find((m) => {
              const hay = `${norm(m.title || "")} ${norm(m.filename || "")}`;
              return hay.includes(needle) || (needle.length >= 3 && needle.includes(norm(m.title || m.filename || "")));
            });
        } else if (!needle && materials.length === 1) {
          matched = materials[0];
        }
        const matchedId = matched?.material_id ?? "";
        const displayTitle = matched?.title || matched?.filename || rawSource || "Source";
        const citeObj: Citation = {
          key: `chat-cite:${matchedId || displayTitle}:${targetPage}`,
          materialId: matchedId,
          page: targetPage,
          readerPage: targetPage,
          printedPage: null,
          hasPrintedPage: false,
          title: displayTitle,
          excerpt: "",
          quote: "",
          locatorOnly: !matchedId,
          kbName: "",
          documentKey: "",
          digest: "",
        };
        handlePeekCitation(citeObj, async (p?: number) => {
          const destPage = p && p >= 1 ? Math.floor(p) : targetPage;
          if (!matchedId) {
            window.location.assign(scopedUrl("/learning/reading/materials", sessionStoreId));
            return;
          }
          let workspaceId = "";
          try {
            const workspaces = await listReadingWorkspaces();
            const existing = workspaces.find(
              (ws) =>
                ws.active_material_id === matchedId ||
                ws.tabs?.some((tab) => tab.material?.material_id === matchedId),
            );
            if (existing?.workspace_id) {
              workspaceId = existing.workspace_id;
            } else {
              const created = await createReadingWorkspace({
                title: displayTitle,
                material_ids: [matchedId],
              });
              workspaceId = created.workspace_id;
            }
          } catch {
            window.location.assign(scopedUrl("/learning/reading/materials", sessionStoreId));
            return;
          }
          writeReaderTarget({
            workspaceId,
            materialId: matchedId,
            page: destPage,
            from: "chat",
            ts: Date.now(),
          });
          const baseRoute = readingCollectionRoute(workspaceId, sessionStoreId);
          const sep = baseRoute.includes("?") ? "&" : "?";
          const qs = new URLSearchParams({
            material: matchedId,
            unit: String(destPage),
            from: "chat",
          });
          window.location.assign(`${baseRoute}${sep}${qs.toString()}`);
        });
      })();
    };
    window.addEventListener("dt:citation-jump", onCiteJump);
    return () => window.removeEventListener("dt:citation-jump", onCiteJump);
  }, [handlePeekCitation, sessionStoreId]);

  const handleDragEnter = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    dragCounter.current += 1;
    if (e.dataTransfer.types.includes("Files")) setDragging(true);
  }, []);

  const handleDragLeave = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    dragCounter.current -= 1;
    if (dragCounter.current === 0) setDragging(false);
  }, []);

  const handleDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
  }, []);

  const handleDrop = useCallback(
    async (e: React.DragEvent) => {
      e.preventDefault();
      e.stopPropagation();
      setDragging(false);
      dragCounter.current = 0;
      const accepted = filterAndReportFiles(Array.from(e.dataTransfer.files));
      if (!accepted.length) return;
      const next = await Promise.all(accepted.map(fileToAttachment));
      setAttachments((prev) => [...prev, ...next]);
    },
    [fileToAttachment, filterAndReportFiles],
  );

  const handleAddFiles = useCallback(
    async (files: File[]) => {
      const accepted = filterAndReportFiles(files);
      if (!accepted.length) return;
      const next = await Promise.all(accepted.map(fileToAttachment));
      setAttachments((prev) => [...prev, ...next]);
    },
    [fileToAttachment, filterAndReportFiles],
  );

  // Connected subagents are stored as ``type: subagent`` KBs. Derive the
  // selected one before the send callback so the callback can depend on the
  // current selection instead of capturing an undeclared-later value.
  const agentNameSet = useMemo(
    () =>
      new Set(
        knowledgeBases
          .filter((kb) => kb.metadata?.type === "subagent" && kb.metadata?.agent_kind !== "partner")
          .map((kb) => kb.name),
      ),
    [knowledgeBases],
  );
  const [selectedPartner, setSelectedPartner] = useState<string | null>(null);
  const [selectedPartnerGroup, setSelectedPartnerGroup] = useState<string | null>(null);
  // A finished turn taken back into the composer. What is sent next is a new
  // attempt at that turn — a sibling under the same parent, so the earlier
  // attempt stays as a version to switch back to — sent with whatever the
  // composer holds now, edits and all.
  const [retryingTurn, setRetryingTurn] = useState<{
    sessionKey: string;
    parentMessageId: number | null;
  } | null>(null);
  const retrying =
    retryingTurn?.sessionKey === state.sessionKey ? retryingTurn : null;
  const handleRetryTurn = useCallback(
    (user: {
      content: string;
      parentMessageId?: number | null;
      attachments?: { type?: string; base64?: string; extracted_text?: string }[];
    }) => {
      setRetryingTurn({
        sessionKey: state.sessionKey,
        parentMessageId: user.parentMessageId ?? null,
      });
      // Quotes are text and come back with it; files have to be added again.
      const quotes = (user.attachments ?? [])
        .filter(isQuoteAttachment)
        .map((item) => quoteAttachment(quoteText(item)))
        .filter((item): item is QuotePendingAttachment => item !== null);
      setAttachments((prev) => [
        ...prev.filter((item) => !isQuoteAttachment(item)),
        ...quotes,
      ]);
      prefillInputRef.current?.(user.content);
      focusComposerRef.current?.();
    },
    [state.sessionKey],
  );

  const prepareSend = useCallback(
    async (
      content: string,
      sendOptions?: { pedagogyTurn?: PedagogyTurnClientConfig | null },
    ) => {
      const targetKey = state.sessionKey;
      const targetSessionId = state.sessionId ?? null;
      const restoreDraft = (draft: string) => {
        if (isDisplayedSession(targetKey)) {
          prefillInputRef.current?.(draft);
        }
      };
      const btwMatch = content.trim().match(/^\/btw(?:\s+([\s\S]*))?$/i);
      if (btwMatch) {
        openBtw({ initialQuestion: (btwMatch[1] ?? "").trim() });
        return;
      }
      // An existing session saves its selector before the next turn starts.
      // The composer may be used immediately after changing the dropdown.
      if (!(await waitForReplyLanguageSave(
        replyLanguageSaveRef.current?.key === targetKey
          ? replyLanguageSaveRef.current.pending
          : null,
        content,
        restoreDraft,
      ))) return;
      // A turn paused on a question: what the user typed is their answer, not
      // a new message. Routing it here means the card is one way to answer,
      // not the only one — and a card that never rendered no longer strands
      // the learner with a turn they can only cancel.
      if (awaitingUserReply) {
        if (!content.trim()) return;
        try {
          if (await submitUserReply({ text: content }, targetKey)) return;
        } catch {
          notify(t(COMMAND_CONFIRMATION_FAILED), { tone: "error" });
          restoreDraft(content);
          return;
        }
        // Refused: the turn that asked is gone. Do NOT stop here. The
        // composer has already cleared the box, so returning discarded what
        // they typed — while the error told them to "send a new message",
        // which is exactly what this branch was preventing them from doing.
        // Fall through and send it as one.
        notify(t(REPLY_SENT_AS_NEW_MESSAGE));
      }
      if (
        (!content &&
          !attachments.length &&
          !selectedBookReferences.length &&
          !selectedReadingReferences.length &&
          !selectedNotebookRecords.length &&
          !selectedHistorySessions.length &&
          !selectedAgentSessions.length &&
          !selectedQuestionEntries.length &&
          !selectedMemoryFiles.length)
      )
        return;

      if (needsModelSetup) {
        setWizardReopenSignal((n) => n + 1);
        restoreDraft(content);
        notify(t("wizard.title"), { tone: "info" });
        return;
      }

      const quizPrompt = content.trim().toLowerCase();
      const isPlaceholderQuizPrompt = new Set([
        "开始",
        "开始生成",
        "生成",
        "生成题目",
        "start",
        "generate",
      ]).has(quizPrompt);
      const hasQuizSource = Boolean(content.trim()) && !isPlaceholderQuizPrompt;
      if (
        isQuizMode &&
        quizConfig.mode === "custom" &&
        !hasQuizSource &&
        !attachments.length &&
        !selectedBookReferences.length &&
        !selectedReadingReferences.length &&
        !selectedNotebookRecords.length &&
        !selectedHistorySessions.length &&
        !selectedAgentSessions.length &&
        !selectedQuestionEntries.length &&
        !selectedMemoryFiles.length
      ) {
        setQuizValidationErrors([
          t(
            "Please provide a topic, for example: generate questions about limits.",
          ),
        ]);
        ensureActivityPanelOpen();
        return;
      }

      let extraAttachments = attachments.map(toOutgoingAttachment);
      let config: Record<string, unknown> | undefined;
      if (isQuizMode) {
        config = buildQuizWSConfig(quizConfig);
        if (quizConfig.mode === "mimic" && quizPdf) {
          const b64 = extractBase64FromDataUrl(
            await readFileAsDataUrl(quizPdf),
          );
          extraAttachments = [
            ...extraAttachments,
            {
              type: "pdf",
              filename: quizPdf.name,
              base64: b64,
              mime_type: "application/pdf",
            },
          ];
        }
      }
      if (isVisualizeMode) config = buildVisualizeWSConfig(visualizeConfig);
      // L2: the learner removed the workspace default textbook in this
      // conversation. Carried on the first send only; the backend persists it
      // on the session, so later turns stay ungrounded without the flag.
      if (defaultBookDismissed) {
        config = { ...(config ?? {}), default_kb_dismissed: true };
      }

      if (selectedPartner) config = { ...(config ?? {}), consult_partner_id: selectedPartner };
      if (selectedPartnerGroup) config = { ...(config ?? {}), partner_discussion_group_id: selectedPartnerGroup };
      // What this turn may search travels with the turn, so an old answer keeps
      // the citations it was actually given. Pages are resolved here rather than
      // from state: the citation hand-off is a one-shot read, and "this
      // section" means the section mounted when Send was pressed.
      config = {
        ...(config ?? {}),
        search_scope: buildSearchScopePayload(
          searchScope,
          searchScope === "section"
            ? resolveSectionPageRange({
                readingRange: pageRangeFromReadingReferences(
                  selectedReadingReferences,
                ),
                readerTargetPage: readReaderTargetPage(),
              })
            : null,
        ),
      };
      // Sent on every turn, including empty to mean "not in a course". The
      // server treats the key's presence as explicit and writes it to the
      // session's preferences, so the pill's state and the conversation's real
      // binding can never drift apart — and detaching actually detaches.
      const resolvedGuidancePolicy: GuidancePolicyMode | undefined =
        guidancePolicy?.strict_lock_enabled
          ? "strict_lock"
          : guidancePolicy?.chat_default_mode;
      config = { ...(config ?? {}), _course_id: courseId,
        _resource_reuse: resourceReuse.policy,
        _persistent_knowledge_bases: retainedKnowledgeBases(state.knowledgeBases, agentNameSet, resourceReuse.policy),
        ...(strictAnswerReview ? { strict_answer_review: true } : {}),
        ...(dataSaverMode ? { data_saver_mode: true } : {}),
        ...(resolvedGuidancePolicy ? { guidance_policy: resolvedGuidancePolicy } : {}),
      };

      if (!state.sessionId && draftTaskIds.length) {
        config = { ...(config ?? {}), linked_task_ids: draftTaskIds };
      }
      const memoryPayload = [...memoryReferencesPayload];
      const messageContent =
        content ||
        (selectedNotebookRecords.length ||
        selectedBookReferences.length ||
        selectedReadingReferences.length ||
        selectedHistorySessions.length ||
        selectedAgentSessions.length ||
        selectedQuestionEntries.length ||
        memoryPayload.length
          ? t("Please use the selected context to help with this request.")
          : "") ||
        (attachments.some((a) => a.type === "image")
          ? t("Please analyze the attached image(s).")
          : "");
      const observedVisual = getObservedVisualState(targetSessionId);
      const finalMessageContent = observedVisual
        ? attachObservedVisualStateToPrompt(messageContent, observedVisual)
        : messageContent;
      // Persona is NOT passed per-call here: it is a session-level
      // preference (state.personaSelection) that sendMessage resolves and
      // sends with every turn.
      let resolvedToolsOverride: string[] | undefined;
      if (userEnabledTools === null) {
        try {
          const list = await getEnabledOptionalTools();
          setUserEnabledTools(list);
          const allowed = new Set(activeCap.allowedTools);
          const synced = list.filter((tool) => allowed.has(tool as ToolName));
          if (isDisplayedSession(targetKey)) {
            setTools(synced);
          }
          resolvedToolsOverride = synced;
        } catch {
          // Keep current state.enabledTools if settings endpoint is unavailable.
        }
      }
      const send: Parameters<typeof sendMessage> = [
        finalMessageContent,
        extraAttachments,
        config,
        notebookReferencesPayload,
        historyReferencesPayload,
        {
          targetKey,
          bookReferences: bookReferencesPayload,
          readingReferences: readingReferencesPayload,
          ...(retrying && !state.isStreaming
            ? { parentMessageId: retrying.parentMessageId }
            : {}),
          ...(sendOptions?.pedagogyTurn !== undefined
            ? { pedagogyTurn: sendOptions.pedagogyTurn }
            : {}),
          ...(resolvedToolsOverride !== undefined
            ? { enabledTools: resolvedToolsOverride }
            : {}),
        },
        questionNotebookReferencesPayload,
        undefined,
        memoryPayload,
      ];
      const previousAttachments = attachments;
      const restoreSendFailure = () => {
        restoreDraft(content);
        if (isDisplayedSession(targetKey)) {
          setAttachments(previousAttachments);
          showAttachmentError(t("chatQuote.sendFailedKept"));
        }
      };
      if (state.isStreaming) {
        // Sent while a turn runs: it waits its turn. Plain words can steer
        // the running turn at its next step; anything carrying attachments,
        // references or another mode is a turn of its own.
        const plainWords =
          Boolean(content.trim()) &&
          extraAttachments.length === 0 &&
          !selectedBookReferences.length &&
          !selectedReadingReferences.length &&
          !selectedNotebookRecords.length &&
          !selectedHistorySessions.length &&
          !selectedAgentSessions.length &&
          !selectedQuestionEntries.length &&
          !selectedMemoryFiles.length &&
          !isQuizMode &&
          !isVisualizeMode &&
          !selectedPartner &&
          !selectedPartnerGroup;
        queueMessage(finalMessageContent, send, plainWords, targetKey);
      } else {
        try {
          const dispatchResult: unknown = sendMessage(...send);
          if (dispatchResult === false) {
            restoreSendFailure();
            return false;
          }
          if (
            dispatchResult &&
            typeof (dispatchResult as Promise<unknown>).then === "function"
          ) {
            const resolved = await (dispatchResult as Promise<unknown>);
            if (resolved === false) {
              restoreSendFailure();
              return false;
            }
          }
        } catch {
          restoreSendFailure();
          return false;
        }
        if (isDisplayedSession(targetKey)) setRetryingTurn(null);
      }
      if (
        observedVisual &&
        shouldConsumeObservedVisualState(messageContent, finalMessageContent)
      ) {
        clearObservedVisualState(observedVisual.visualId, targetSessionId);
      }
      // A different conversation may own the composer after an async save.
      if (!isDisplayedSession(targetKey)) return;
      setKBs(retainedKnowledgeBases(state.knowledgeBases, agentNameSet, resourceReuse.policy));
      if (!resourceReuse.policy.persona) setPersonaSelection("");
      setResourceSelection({skills: resourceReuse.policy.skills ? state.resourceSelection.skills : [], mcp: resourceReuse.policy.mcp ? state.resourceSelection.mcp : []});
      shouldAutoScrollRef.current = true;
      if (!resourceReuse.policy.partner) setSelectedPartner(null);
      if (!resourceReuse.policy.partner_group) setSelectedPartnerGroup(null);
      // A quote belongs to the message it was sent with, whatever the policy.
      setAttachments((prev) =>
        resourceReuse.policy.attachments ? prev.filter((a) => !isQuoteAttachment(a)) : [],
      );
      if (!resourceReuse.policy.books) setSelectedBookReferences([]);
      if (!resourceReuse.policy.reading) setSelectedReadingReferences([]);
      if (!resourceReuse.policy.notebooks) setSelectedNotebookRecords([]);
      if (!resourceReuse.policy.chat_history) setSelectedHistorySessions([]);
      if (!resourceReuse.policy.my_agents) setSelectedAgentSessions([]);
      if (!resourceReuse.policy.question_bank) setSelectedQuestionEntries([]);
      if (!resourceReuse.policy.memory) setSelectedMemoryFiles([]);
    },
    [
      awaitingUserReply,
      activeCap.allowedTools,
      draftTaskIds, state.sessionId, resourceReuse, state.knowledgeBases, state.resourceSelection, agentNameSet, setKBs, setPersonaSelection, setResourceSelection, setTools, userEnabledTools,
      attachments,
      bookReferencesPayload,
      courseId,
      defaultBookDismissed,
      readingReferencesPayload,
      historyReferencesPayload,
      isDisplayedSession,
      isQuizMode,
      isVisualizeMode,
      needsModelSetup,
      strictAnswerReview,
      dataSaverMode,
      guidancePolicy,
      memoryReferencesPayload,
      notebookReferencesPayload,
      openBtw,
      questionNotebookReferencesPayload,
      quizConfig,
      quizPdf,
      ensureActivityPanelOpen,
      selectedHistorySessions.length,
      selectedAgentSessions.length,
      selectedMemoryFiles.length,
      selectedBookReferences.length,
      selectedReadingReferences,
      searchScope,
      selectedNotebookRecords.length,
      selectedQuestionEntries.length,
      sendMessage,
      showAttachmentError,
      queueMessage,
      retrying,
      shouldAutoScrollRef,
      state.isStreaming,
      state.sessionKey,
      selectedPartnerGroup,
      selectedPartner,
      submitUserReply,
      t,
      visualizeConfig,
    ],
  );

  const handleSend = useCallback(
    (
      content: string,
      sendOptions?: { pedagogyTurn?: PedagogyTurnClientConfig | null },
    ) => {
      if (sessionLoading || sessionLoadFailed || sendInFlightRef.current) {
        return false;
      }
      sendInFlightRef.current = true;
      setSendPreflight(true);
      return prepareSend(content, sendOptions).finally(() => {
        sendInFlightRef.current = false;
        setSendPreflight(false);
      });
    },
    [prepareSend, sessionLoading, sessionLoadFailed],
  );

  // Answering a mastery card starts the next turn rather than resuming a
  // paused one: posing the question ended its turn. The learner's pick is the
  // message (a bare "C" reads fine directly under the card that offered it),
  // and ``masteryAnswer`` tells the backend which question it settles so the
  // engine has the answer committed before the tutor reads anything.
  const answerMasteryQuestion = useCallback(
    (answer: { questionId: string; text: string; answers?: Array<{ questionId: string; text: string }> }) => {
      const text = answer.text.trim();
      // One live turn per path: submitting into a running one is refused, and
      // ``false`` reopens the card rather than surfacing that refusal.
      if (!text || state.isStreaming) return false;
      sendMessage(
        text,
        undefined,
        undefined,
        undefined,
        undefined,
        {
          masteryAnswer: {
            question_id: answer.questionId,
            text,
            ...(answer.answers ? { answers: Object.fromEntries(answer.answers.map((item) => [item.questionId, item.text])) } : {}),
          },
        },
      );
      shouldAutoScrollRef.current = true;
      return true;
    },
    [sendMessage, shouldAutoScrollRef, state.isStreaming],
  );

  // R83 A3: Safely bind a knowledge base from `/chat?kb=<kbName>` and execute
  // at most one same-origin allowlisted preset action from sessionStorage.
  const kbQueryParam = (searchParams.get("kb") ?? "").trim();
  const kbQueryHandledRef = useRef("");
  const kbQueryRefreshedRef = useRef("");
  const pendingKbPresetRef = useRef<{ kbRef: string; prompt: string } | null>(
    null,
  );
  useEffect(() => {
    if (!kbQueryParam || !knowledgeBasesLoaded) return;
    if (kbQueryHandledRef.current === kbQueryParam) return;
    const normalizedParam = formatKnowledgeBaseDisplayName(kbQueryParam);
    const matched = knowledgeBases.find((item) => {
      const ref = knowledgeBaseRef(item);
      return (
        ref === kbQueryParam ||
        item.name === kbQueryParam ||
        formatKnowledgeBaseDisplayName(ref) === normalizedParam ||
        formatKnowledgeBaseDisplayName(item.name) === normalizedParam
      );
    });
    if (!matched && kbQueryRefreshedRef.current !== kbQueryParam) {
      // Cache may predate a newly uploaded book on /knowledge-bases: force-refresh once
      // before giving up or stripping `?kb=` from the URL.
      kbQueryRefreshedRef.current = kbQueryParam;
      void refreshKnowledgeBases({ force: true });
      return;
    }
    kbQueryHandledRef.current = kbQueryParam;
    const url = new URL(window.location.href);
    url.searchParams.delete("kb");
    router.replace(`${url.pathname}${url.search}`, { scroll: false });
    if (!matched) return;
    const matchedRef = knowledgeBaseRef(matched);
    if (
      state.knowledgeBases.length !== 1 ||
      state.knowledgeBases[0] !== matchedRef
    ) {
      setKBs([matchedRef]);
    }
    const handoff = consumeKbChatHandoff(matchedRef) ?? consumeKbChatHandoff(kbQueryParam);
    if (handoff) {
      const prompt = promptForKbPresetAction(handoff.action, matchedRef, t);
      pendingKbPresetRef.current = { kbRef: matchedRef, prompt };
    } else {
      window.setTimeout(() => focusComposerRef.current?.(), 80);
    }
  }, [
    kbQueryParam,
    knowledgeBases,
    knowledgeBasesLoaded,
    refreshKnowledgeBases,
    router,
    setKBs,
    state.knowledgeBases,
    t,
  ]);

  useEffect(() => {
    const pending = pendingKbPresetRef.current;
    if (!pending) return;
    if (!state.knowledgeBases.includes(pending.kbRef)) return;
    pendingKbPresetRef.current = null;
    if (!state.isStreaming) {
      void handleSend(pending.prompt);
    } else {
      prefillInputRef.current?.(pending.prompt);
      focusComposerRef.current?.();
    }
  }, [handleSend, state.isStreaming, state.knowledgeBases]);

  const handleKnowledgeBaseCreatedFromHandoff = useCallback(
    (kbName: string) => {
      void refreshKnowledgeBases({ force: true }).then(() => {
        setKBs([kbName]);
        window.setTimeout(() => focusComposerRef.current?.(), 80);
      });
    },
    [refreshKnowledgeBases, setKBs],
  );

  // Declining one is the same kind of move, and has to be a turn for the same
  // reason: the engine holds one open question per path, so a question left
  // open is the one the tutor's next ``mastery_quiz`` re-presents. The message
  // says out loud what the learner did, so the transcript still reads.
  const skipMasteryQuestion = useCallback(
    (questionId: string) => {
      if (!questionId || state.isStreaming) return false;
      sendMessage(
        t("Let's skip this question."),
        undefined,
        undefined,
        undefined,
        undefined,
        { masterySkip: { question_id: questionId } },
      );
      shouldAutoScrollRef.current = true;
      return true;
    },
    [sendMessage, shouldAutoScrollRef, state.isStreaming, t],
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
    [regenerateLastMessage, sendMessage, shouldAutoScrollRef, state.isStreaming, state.messages],
  );

  const handleResendMessage = useCallback(() => {
    resendLastMessage();
  }, [resendLastMessage]);

  // Toast actions (dropped connection, dead server, post-login "resend") come
  // through the bridge instead of reaching into this component. Same call as
  // the inline banner's Resend button, so there is one retry path, not two.
  useEffect(() => {
    return registerChatRetry(
      () => {
        if (!state.submissionFailed && !state.lastTurnFailed) return false;
        handleResendMessage();
        return true;
      },
      () => state.submissionFailed || state.lastTurnFailed,
    );
  }, [state.submissionFailed, state.lastTurnFailed, handleResendMessage]);

  const handleDownloadMarkdown = useCallback(() => {
    if (!state.messages.length) return;
    const title =
      state.messages
        .find((msg) => msg.role === "user")
        ?.content.trim()
        .slice(0, 80) || "Chat Session";
    void import("@/lib/chat-export").then(({ downloadChatMarkdown }) => {
      downloadChatMarkdown(state.messages, { title });
    });
  }, [state.messages]);

  const [customizeOpen, setCustomizeOpen] = useState(false);
  const customization = usePageCustomization();

  // R73 P3-1: Register Chat-specific actions into the single unified global ⌘K CommandPalette.
  useEffect(() => {
    const actions: PaletteContextAction[] = [
      {
        id: "action-markdown-note",
        label: t("Markdown note"),
        detail: t("Chat"),
        run: () => viewerPanelRef.current?.openMarkdownNoteTab(),
      },
      {
        id: "action-viewer",
        label: t("Activity"),
        detail: t("Chat"),
        run: toggleViewerPanel,
      },
      ...(customization.loading
        ? []
        : [
            {
              id: "action-customize",
              label: t(customization.error ? "customize.loadError" : "customize.title"),
              detail: t("Chat"),
              run: () =>
                customization.error ? void customization.reload() : setCustomizeOpen(true),
            },
          ]),
      ...(chatSavePayload
        ? [
            {
              id: "action-save-chat",
              label: t("Save to Notebook"),
              detail: t("Chat"),
              run: () => setSaveTarget("conversation"),
            },
          ]
        : []),
      ...(hasMessages
        ? [
            {
              id: "action-export-chat",
              label: t("Download Markdown"),
              detail: t("Chat"),
              run: handleDownloadMarkdown,
            },
          ]
        : []),
    ];
    return registerPaletteContextActions(actions);
  }, [chatSavePayload, customization, handleDownloadMarkdown, hasMessages, t, toggleViewerPanel]);

  const handleToggleKB = useCallback(
    (name: string) => {
      const current = state.knowledgeBases;
      const providerOf = (kbName: string) => {
        const kb = knowledgeBases.find((item) => knowledgeBaseRef(item) === kbName);
        return kb?.metadata?.rag_provider || kb?.statistics?.rag_provider || "";
      };
      const selectingOss = providerOf(name) === "pageindex-oss";
      setKBs(
        current.includes(name)
          ? current.filter((kb) => kb !== name)
          : [
              ...(selectingOss
                ? current.filter((kb) => providerOf(kb) !== "pageindex-oss")
                : current),
              name,
            ],
      );
    },
    [knowledgeBases, setKBs, state.knowledgeBases],
  );

  // Real knowledge bases and connected subagents render as separate composer
  // controls even though both travel through the knowledge_bases request path.
  const kbOptions = useMemo(
    () => knowledgeBases.filter((kb) => kb.metadata?.type !== "subagent"),
    [knowledgeBases],
  );
  const selectedKbOnly = useMemo(
    () => state.knowledgeBases.filter((n) => !agentNameSet.has(n)),
    [state.knowledgeBases, agentNameSet],
  );
  const handleSelectPartnerGroup = useCallback((id: string | null) => {
    setSelectedPartnerGroup(id);
    if (id) { setSelectedPartner(null); }
  }, []);
  const handleSelectPartner = useCallback((id: string | null) => {
    setSelectedPartner(id);
    if (id) { setSelectedPartnerGroup(null); }
  }, []);
  const handleSelectNotebookPicker = useCallback(() => {
    setShowNotebookPicker(true);
  }, []);
  const handleSelectBookPicker = useCallback(() => {
    setShowBookPicker(true);
  }, []);
  const handleSelectReadingPicker = useCallback(() => {
    setShowReadingPicker(true);
  }, []);
  const handleSelectHistoryPicker = useCallback(() => {
    setShowHistoryPicker(true);
  }, []);
  const handleSelectQuestionBankPicker = useCallback(() => {
    setShowQuestionBankPicker(true);
  }, []);
  const handleSelectPersonaPicker = useCallback(() => {
    // The @space "Persona" entry now opens the session persona selector.
    setPersonaSelectorOpen(true);
  }, []);
  const handleSelectMemoryPicker = useCallback(() => {
    setShowMemoryPicker(true);
  }, []);
  const handleRemoveHistory = useCallback((sessionId: string) => {
    setSelectedHistorySessions((prev) =>
      prev.filter((item) => item.sessionId !== sessionId),
    );
  }, []);
  const handleRemoveAgent = useCallback((sessionId: string) => {
    setSelectedAgentSessions((prev) =>
      prev.filter((item) => item.sessionId !== sessionId),
    );
  }, []);
  const handleRemoveNotebook = useCallback((notebookId: string) => {
    setSelectedNotebookRecords((prev) =>
      prev.filter((record) => record.notebookId !== notebookId),
    );
  }, []);
  const handleRemoveBookReference = useCallback((bookId: string) => {
    setSelectedBookReferences((prev) =>
      prev.filter((record) => record.bookId !== bookId),
    );
  }, []);
  const handleRemoveReadingReference = useCallback((materialId: string) => {
    setSelectedReadingReferences((previous) =>
      previous.filter((record) => record.materialId !== materialId),
    );
  }, []);
  const handleRemoveQuestion = useCallback((entryId: number) => {
    setSelectedQuestionEntries((prev) =>
      prev.filter((entry) => entry.id !== entryId),
    );
  }, []);
  const handleClearPersona = useCallback(() => {
    setPersonaSelection("");
  }, [setPersonaSelection]);

  const handleToggleMemoryFile = useCallback((file: SpaceMemoryFile) => {
    setSelectedMemoryFiles((prev) =>
      prev.includes(file)
        ? prev.filter((item) => item !== file)
        : [...prev, file],
    );
  }, []);

  const handleCloseNotebookPicker = useCallback(() => {
    setShowNotebookPicker(false);
    setSpaceMenuOpen(true);
  }, []);
  const handleCloseBookPicker = useCallback(() => {
    setShowBookPicker(false);
    setSpaceMenuOpen(true);
  }, []);
  const handleCloseReadingPicker = useCallback(() => {
    setShowReadingPicker(false);
    setSpaceMenuOpen(true);
  }, []);
  const handleApplyBookReferences = useCallback(
    (references: SelectedBookReference[]) => {
      setSelectedBookReferences(references);
    },
    [],
  );
  const handleApplyReadingReferences = useCallback(
    (references: SelectedReadingReference[]) => {
      setSelectedReadingReferences(references);
    },
    [],
  );
  const handleApplyNotebookRecords = useCallback(
    (records: SelectedRecord[]) => {
      setSelectedNotebookRecords(records);
    },
    [],
  );
  const handleCloseHistoryPicker = useCallback(() => {
    setShowHistoryPicker(false);
    setSpaceMenuOpen(true);
  }, []);
  const handleApplyHistorySessions = useCallback(
    (sessions: SelectedHistorySession[]) => {
      setSelectedHistorySessions(sessions);
    },
    [],
  );
  const handleCloseQuestionBankPicker = useCallback(() => {
    setShowQuestionBankPicker(false);
    setSpaceMenuOpen(true);
  }, []);
  const handleApplyQuestionEntries = useCallback(
    (entries: SelectedQuestionEntry[]) => {
      setSelectedQuestionEntries(entries);
    },
    [],
  );
  const handleCloseMemoryPicker = useCallback(() => {
    setShowMemoryPicker(false);
    setSpaceMenuOpen(true);
  }, []);
  const handleApplyMemoryFiles = useCallback((files: SpaceMemoryFile[]) => {
    setSelectedMemoryFiles(files);
  }, []);
  const handleCloseSaveModal = useCallback(() => {
    setSaveTarget(null);
  }, []);

  // Stable callbacks for memoized <ChatMessageList> & <TurnStageBar> so parent
  // updates never needlessly invalidate a 500-turn conversation tree (#3494).
  const handleOpenConsultation = useCallback(
    (events: StreamEvent[]) => {
      const meta = events[0]?.metadata ?? {};
      const key = String(meta.turn_id || meta.call_id || meta.trace_id || "");
      if (key) {
        viewerPanelRef.current?.openSubagentTab(
          key,
          String(meta.subagent_name || t("Subagent")),
          events,
          true,
        );
      }
    },
    [t],
  );
  const handleRetryUserMessage = useCallback(
    (text: string) => {
      if (!text.trim() || state.isStreaming) return;
      void handleSend(text);
      shouldAutoScrollRef.current = true;
    },
    [handleSend, shouldAutoScrollRef, state.isStreaming],
  );
  const handlePedagogyAction = useCallback(
    (action: { prompt: string; pedagogyTurn?: PedagogyTurnClientConfig }) => {
      if (!action.prompt.trim() || state.isStreaming) return;
      void handleSend(action.prompt, {
        pedagogyTurn: action.pedagogyTurn,
      });
      shouldAutoScrollRef.current = true;
    },
    [handleSend, shouldAutoScrollRef, state.isStreaming],
  );
  const handleChallengeMasteryQuestion = useCallback(
    (questionId: string) =>
      handleSend(
        t(
          "Please review assessment {{questionId}} against its original source evidence. If it is unsupported, invalidate it and recompute learning state. Do not grant mastery merely because I challenged it.",
          { questionId },
        ),
      ),
    [handleSend, t],
  );
  const handleLoadMessageTrace = useCallback(
    (messageId: number) =>
      state.sessionId
        ? loadMessageTrace(state.sessionId, messageId)
        : Promise.resolve(),
    [loadMessageTrace, state.sessionId],
  );
  const handleReleaseMessageTrace = useCallback(
    (messageId: number) => {
      if (state.sessionId) {
        releaseMessageTrace(state.sessionId, messageId);
      }
    },
    [releaseMessageTrace, state.sessionId],
  );
  const handleRetryStageStep = useCallback(() => {
    void handleResendMessage();
  }, [handleResendMessage]);

  return (
    <ResourceReuseContext.Provider value={resourceReuse}>
    <QuizFollowupProvider>
      <GeogebraTabProvider>
        <QuizFollowupBridge viewerPanelRef={viewerPanelRef} />
        <GeogebraTabBridge viewerPanelRef={viewerPanelRef} />
        <SubagentTabWatcher
          messages={state.messages}
          viewerPanelRef={viewerPanelRef}
        />
        <div className="relative h-full overflow-hidden">
          <div
            // When the preview drawer is open AND the viewport is wide enough,
            // push the chat content to the left by the drawer's width so the two
            // panels live side-by-side (matches Claude desktop). On smaller
            // screens the drawer overlays — squeezing a phone-width chat into
            // the remaining ~30 px would be useless. The actual padding +
            // transition lives in `chat-preview-shell` (globals.css) so we can
            // hand-tune it without fighting Tailwind's arbitrary-value parser.
            data-preview-open={previewSource || citationPeek ? "true" : "false"}
            data-viewer-open={viewerPanelOpen ? "true" : "false"}
            data-composer-pet={composerPetEnabled && !wizardActive ? "on" : undefined}
            data-has-messages={hasMessages ? "true" : undefined}
            className="chat-preview-shell flex h-full flex-col overflow-hidden bg-[var(--background)]"
          >
            {hasMessages && <h1 className="sr-only">{displaySessionTitle}</h1>}
            <div
              className="flex w-full flex-1 min-h-0 flex-col"
              data-chat-home={!hasMessages && !sessionLoading && !sessionLoadFailed ? "true" : undefined}
              data-llm-setup-pending={!hasMessages && llmOptionsLoading ? "true" : undefined}
              data-onboarding-chrome-pending={wizardActive && !fullscreenOnboarding ? "true" : undefined}
            >
              {sessionLoading || sessionLoadFailed ? (
                <div className="flex w-full flex-1 min-h-0 justify-center px-6">
                  <div className="h-full w-full max-w-[960px]">
                    <SessionLoadingView
                      onCancel={cancelSessionLoad}
                      failed={sessionLoadFailed}
                      onRetry={retrySessionLoad}
                    />
                  </div>
                </div>
              ) : !hasMessages ? (
                <div className={wizardActive ? "flex h-full min-h-0 w-full flex-1 flex-col overflow-y-auto" : "flex w-full flex-col"}>
                  <ChatWelcomeStage
                    needsModelSetup={needsModelSetup}
                    minimalHome={!needsModelSetup}
                    showReadingHistory
                    llmOptionsReady={!llmOptionsLoading}
                    wizardReopenSignal={wizardReopenSignal}
                    returningStudent={returningStudent}
                    wizardDismissed={wizardDismissed}
                    onDismissWizard={() => {
                      browserStorage.writeRaw("session", "lucern.onboarding.dismissed", "1");
                      setWizardDismissedSignal(wizardReopenSignal);
                    }}
                    onReopenWizard={() => {
                      browserStorage.removeRaw("session", "lucern.onboarding.dismissed");
                      setWizardReopenSignal(n => n + 1);
                    }}
                    onModelReady={() => {
                      setWizardDismissedSignal(wizardReopenSignal);
                      void refreshLLMOptions({ force: true });
                    }}
                  />
                </div>
              ) : (
                <ChatConversationPane
                  messagesContainerRef={messagesContainerRef}
                  messagesEndRef={messagesEndRef}
                  hasMessages={hasMessages}
                  isStreaming={state.isStreaming}
                  isScrolledAway={isScrolledAway}
                  returnToQuestionId={returnToQuestionId}
                  onScroll={handleMessagesScroll}
                  onClick={handleMessagesClick}
                  onCopy={handleMessagesCopy}
                  onMouseUp={handleMessagesSelection}
                  onKeyUp={handleMessagesSelection}
                  selectedPassage={selectedPassage}
                  agents={EMPTY_SELECTION_AGENTS}
                  onAddPassageToChat={addSelectedPassageToChat}
                  onAskPassage={askAboutSelectedPassage}
                  onDismissPassage={dismissSelectedPassage}
                  chatOutline={chatOutline}
                  onJumpToTurn={jumpToTurn}
                  onJumpToBottom={resumeFollowingLatest}
                >
                  <ChatMessageList
                    messages={state.messages}
                    isStreaming={state.isStreaming}
                    sessionId={state.sessionId}
                    language={state.language}
                    onCopyAssistantMessage={copyAssistantMessage}
                    onSaveReply={handleSaveReply}
                    savedReplies={savedReplies}
                    onRegenerateMessage={handleRegenerateMessage}
                    canResendLastTurn={state.lastTurnFailed}
                    onResendLastTurn={handleResendMessage}
                    onRetryTurn={handleRetryTurn}
                    onPreviewAttachment={handlePreviewMessageAttachment}
                    onPeekCitation={handlePeekCitation}
                    onOpenConsultation={handleOpenConsultation}
                    onDeleteTurn={handleDeleteTurn}
                    onDiscardFailedSubmission={discardFailedSubmission}
                    onRetryFailedSubmission={retryFailedSubmission}
                    onRetryUserMessage={handleRetryUserMessage}
                    onPedagogyAction={handlePedagogyAction}
                    onQuoteReply={handleQuoteReply}
                    selectedBranches={state.selectedBranches}
                    onEditMessage={editMessage}
                    onSwitchBranch={switchBranch}
                    onSubmitUserReply={submitUserReply}
                    onAnswerMasteryQuestion={answerMasteryQuestion}
                    onSkipMasteryQuestion={skipMasteryQuestion}
                    onChallengeMasteryQuestion={handleChallengeMasteryQuestion}
                    onLoadMessageTrace={handleLoadMessageTrace}
                    onReleaseMessageTrace={handleReleaseMessageTrace}
                    availableKbNames={knowledgeBasesLoaded ? availableKbNames : undefined}
                    kbDisplayNames={knowledgeBasesLoaded ? kbDisplayNames : undefined}
                    threadsByMessageId={threadsByMessageId}
                    onOpenThread={openMessageThread}
                    onDeleteThread={deleteMessageThread}
                    onDetachThread={detachMessageThread}
                  />
                </ChatConversationPane>
              )}

              {/* Submission failure banner (#1594): the server never received
                 the message, so the error belongs next to the composer — not
                 rendered as an assistant reply — with the message's text kept
                 above, marked unsent, and retryable. */}
              {stageSteps.length || hasStepsSnapshot ? (
                <TurnStageBar
                  steps={stageSteps}
                  events={activeTurnEvents}
                  streaming={state.isStreaming}
                  failed={state.lastTurnFailed}
                  hasStreamingContent={hasStreamingContent}
                  draftSignal={composerDraftSignal}
                  inReadingWorkspace={selectedReadingReferences.length > 0}
                  onRetryStep={handleRetryStageStep}
                />
              ) : null}
              {state.submissionFailed ? (
                <div
                  role="alert"
                  data-submission-error="true"
                  className="mx-auto w-full max-w-[960px] px-6 pb-1"
                >
                  <div className="flex w-full items-center gap-2 rounded-xl border border-destructive/30 bg-destructive/5 px-3 py-2">
                    <AlertCircle
                      className="h-4 w-4 shrink-0 text-[var(--destructive)]"
                      aria-hidden="true"
                    />
                    <span className="min-w-0 flex-1 text-[12px] leading-[1.5] text-[var(--foreground)]">
                      {state.submissionNotSaved
                        ? t("This unsent message could not be saved in your browser. Copy it before leaving this page.")
                        : state.submissionNeedsReview
                        ? t("Message text was saved, but its attachments or settings could not be restored. Copy it and send again.")
                        : t("Couldn't reach the server. Please check your connection and retry.")}
                    </span>
                    {!state.submissionNeedsReview ? (
                      <button
                        type="button"
                        onClick={handleResendMessage}
                        className="shrink-0 rounded-md px-2 py-1 text-[11.5px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                      >
                        {t("Resend")}
                      </button>
                    ) : null}
                  </div>
                </div>
              ) : null}
              {state.isStreaming && (
                <TaskWaitStatus
                  state={state}
                  onCancel={cancelStreamingTurn}
                  onReconnect={reconnectStream}
                  onAbandonAndResend={abandonAndResendStream}
                />
              )}
              {!wizardActive && (
              <ChatComposer
                onOpenCommands={() => triggerStudioPalette("open")}
                customizable
                inputDisabled={sessionLoading || sessionLoadFailed || sendPreflight}
                composerRef={composerRef}
                capMenuRef={capMenuRef}
                capBtnRef={capBtnRef}
                spaceMenuRef={spaceMenuRef}
                spaceBtnRef={spaceBtnRef}
                dragCounter={dragCounter}
                dragging={dragging}
                capMenuOpen={capMenuOpen}
                courses={courses}
                courseId={courseId}
                // onSelectCourse intentionally omitted: hides the CoursePill
                // entry point while courseId keeps flowing to the backend for
                // conversations already bound (e.g. via a course deep link).
                workspaces={workspaces}
                workspaceId={state.workspaceId || ""}
                spaceMenuOpen={spaceMenuOpen}
                hasMessages={hasMessages}
                attachments={attachments}
                attachmentError={attachmentError}
                attachmentProcessing={attachmentProcessing}
                activeCap={activeCap}
                knowledgeBases={kbOptions}
        selectedPartnerGroup={selectedPartnerGroup}
        onSelectPartnerGroup={handleSelectPartnerGroup}
        selectedPartner={selectedPartner}
        onSelectPartner={handleSelectPartner}
                llmOptions={llmOptions}
                activeLLMDefault={activeLLMDefault}
                llmSelection={state.llmSelection}
                llmOptionsLoading={llmOptionsLoading}
                llmOptionsError={llmOptionsError}
                onRefreshLLMOptions={() =>
                  void refreshLLMOptions({ force: true })
                }
                contextBudget={contextBudget}
                selectedBookReferences={selectedBookReferences}
                selectedReadingReferences={selectedReadingReferences}
                selectedNotebookRecords={selectedNotebookRecords}
                selectedHistorySessions={selectedHistorySessions}
                selectedAgentSessions={selectedAgentSessions}
                selectedQuestionEntries={selectedQuestionEntries}
                notebookReferenceGroups={notebookReferenceGroups}
                selectedPersona={null}
                selectedMemoryFiles={selectedMemoryFiles}
                selectedKnowledgeBases={selectedKbOnly}
                isStreaming={state.isStreaming}
                isVisualizeMode={isVisualizeMode}
                capabilityNeedsConfig={capabilityNeedsConfig}
                capabilityConfigConfirmed={capabilityConfigConfirmed}
                onRequestConfigConfirm={ensureActivityPanelOpen}
                capabilities={visibleCapabilities}
                onSetCapMenuOpen={setCapMenuOpen}
                onSetSpaceMenuOpen={setSpaceMenuOpen}
                onToggleKB={handleToggleKB}
                onSelectLLM={setLLMSelection}
                taskSessionId={state.sessionId}
                draftTaskIds={draftTaskIds}
                onDraftTaskIdsChange={ids => setDraftTaskSelections(value => ({ ...value, [state.sessionKey]: ids }))}
                onTasksLinked={ensureActivityPanelOpen}
                onSelectNotebookPicker={handleSelectNotebookPicker}
                onSelectBookPicker={handleSelectBookPicker}
                onSelectReadingPicker={handleSelectReadingPicker}
                onSelectHistoryPicker={handleSelectHistoryPicker}
                onSelectQuestionBankPicker={handleSelectQuestionBankPicker}
                onSelectPersonaPicker={handleSelectPersonaPicker}
                onSelectMemoryPicker={handleSelectMemoryPicker}
                onClearPersona={handleClearPersona}
                personaSelection={state.personaSelection}
                onPersonaSelectionChange={setPersonaSelection}
                personaSelectorOpen={personaSelectorOpen}
                onPersonaSelectorOpenChange={setPersonaSelectorOpen}
                scopeSelector={
                  <ScopeSelector
                    value={searchScope}
                    onChange={handleSearchScopeChange}
                    pageRange={sectionRange}
                    disabled={state.isStreaming}
                  />
                }
                defaultBook={
                  defaultBook &&
                  knowledgeBases.some((kb) => kb.name === defaultBook.name)
                    ? defaultBook
                    : null
                }
                replyLanguageOverride={state.replyLanguageOverride}
                replyLanguageOptions={RESPONSE_LANGUAGE_OPTIONS}
                replyLanguageDefaultLabel={RESPONSE_LANGUAGE_OPTIONS.find(
                  (option) => option.value === readStoredResponseLanguage(),
                )?.label ?? "English"}
                replyLanguageDisabled={replyLanguageSavingKey === state.sessionKey || state.isStreaming}
                onReplyLanguageChange={handleReplyLanguageChange}
                resourceCatalog={resourceCatalog}
                resourceSelection={state.resourceSelection}
                onResourceSelectionChange={setResourceSelection}
                createTarget={state.createTarget}
                onCreateTargetChange={setCreateTarget}
                onToggleMemoryFile={handleToggleMemoryFile}
                onSend={handleSend}
                onOpenSideQuest={() => viewerPanelRef.current?.openSideChatTab()}
                trayEnd={
                  <button
                    type="button"
                    data-testid="chat-composer-btw-btn"
                    onClick={() => openBtw()}
                    className="ml-auto inline-flex min-h-[44px] items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] font-medium text-[var(--foreground-secondary)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] active:scale-[0.97] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] sm:min-h-[28px]"
                  >
                    <Sparkles size={13} aria-hidden="true" />
                    <span>
                      {t("phase4_ui.btw.triggerLabel", {
                        defaultValue: "Side question",
                      })}
                    </span>
                  </button>
                }
                awaitingUserReply={awaitingUserReply}
                onRemoveAttachment={removeAttachment}
                onPreviewAttachment={handlePreviewPendingAttachment}
                onRemoveHistory={handleRemoveHistory}
                onRemoveAgent={handleRemoveAgent}
                onRemoveBookReference={handleRemoveBookReference}
                onRemoveReadingReference={handleRemoveReadingReference}
                onRemoveNotebook={handleRemoveNotebook}
                onRemoveQuestion={handleRemoveQuestion}
                onDragEnter={handleDragEnter}
                onDragLeave={handleDragLeave}
                onDragOver={handleDragOver}
                onDrop={handleDrop}
                onPaste={handlePaste}
                onAddFiles={handleAddFiles}
                onSelectCapability={handleSelectCapability}
                onCancelStreaming={cancelStreamingTurn}
                prefillInputRef={prefillInputRef}
                focusInputRef={focusComposerRef}
                queueWhileStreaming
                inputHeader={
                  <>
                    <ObservedVisualStateChip sessionKey={state.sessionId ?? null} />
                    {retrying ? (
                      <div className="flex items-center gap-2 px-4 pt-3 text-[12.5px]">
                        <RotateCcw
                          size={13}
                          strokeWidth={1.8}
                          aria-hidden="true"
                          className="shrink-0 text-[var(--muted-foreground)]"
                        />
                        <span className="shrink-0 font-medium text-[var(--foreground)]">
                          {t("Retrying this turn")}
                        </span>
                        <span className="min-w-0 flex-1 truncate text-[var(--muted-foreground)]">
                          {t("The earlier attempt stays as a version you can switch back to.")}
                        </span>
                        <button
                          type="button"
                          aria-label={t("Cancel retry")}
                          onClick={() => setRetryingTurn(null)}
                          className="-mr-1 inline-flex size-5 shrink-0 items-center justify-center rounded-md text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                        >
                          <X size={12} />
                        </button>
                      </div>
                    ) : null}
                    {handoffFiles.length > 0 ? (
                      <LargeFileHandoffBanner
                        files={handoffFiles}
                        onDismiss={() => setHandoffFiles([])}
                        onKnowledgeBaseCreated={handleKnowledgeBaseCreatedFromHandoff}
                      />
                    ) : null}
                  </>
                }
                inputFooter={
                  state.queuedMessages.length > 0 ? (
                    <QueuedMessages
                      messages={state.queuedMessages}
                      isStreaming={state.isStreaming}
                      onWithdraw={withdrawQueuedMessage}
                    />
                  ) : undefined
                }
                inputPlaceholder={askHint || undefined}
                inputPlaceholderCompletion={askHint}
                pet={composerPetEnabled}
                petActivityPhase={petActivityPhase}
                draftSignal={composerDraftSignal}
              />
              )}
              {!hasMessages && !sessionLoading && !sessionLoadFailed && !needsModelSetup ? (
                <StarterSuggestions
                  deferLoad={llmOptionsLoading}
                  workspaceId={state.workspaceId || ""}
                  onPick={handlePrefillComposer}
                  disabled={state.isStreaming}
                />
              ) : null}
            </div>
            <ChatCompanionDock
              showNotebookPicker={showNotebookPicker}
              onCloseNotebookPicker={handleCloseNotebookPicker}
              onApplyNotebookRecords={handleApplyNotebookRecords}
              showBookPicker={showBookPicker}
              selectedBookReferences={selectedBookReferences}
              onCloseBookPicker={handleCloseBookPicker}
              onApplyBookReferences={handleApplyBookReferences}
              showReadingPicker={showReadingPicker}
              selectedReadingReferences={selectedReadingReferences}
              onCloseReadingPicker={handleCloseReadingPicker}
              onApplyReadingReferences={handleApplyReadingReferences}
              showHistoryPicker={showHistoryPicker}
              onCloseHistoryPicker={handleCloseHistoryPicker}
              onApplyHistorySessions={handleApplyHistorySessions}
              showQuestionBankPicker={showQuestionBankPicker}
              selectedQuestionEntries={selectedQuestionEntries}
              onCloseQuestionBankPicker={handleCloseQuestionBankPicker}
              onApplyQuestionEntries={handleApplyQuestionEntries}
              showMemoryPicker={showMemoryPicker}
              selectedMemoryFiles={selectedMemoryFiles}
              onCloseMemoryPicker={handleCloseMemoryPicker}
              onApplyMemoryFiles={handleApplyMemoryFiles}
              customizeOpen={customizeOpen}
              customizationValue={customization.value}
              visibleCapabilities={visibleCapabilities}
              onCloseCustomize={() => setCustomizeOpen(false)}
              showSaveModal={showSaveModal}
              chatSavePayload={replyTarget?.payload ?? chatSavePayload}
              chatSaveMessages={replyTarget?.modalMessages ?? chatSaveMessages}
              onNotebookSaved={({ partial }) => {
                if (replyTarget) {
                  const content = replyTarget.modalMessages[0]?.content;
                  if (content) {
                    setSavedReplies((prev) => new Map(prev).set(replyTarget.replyKey, content));
                  }
                }
                if (!partial) notify(t("notebook.saved"), { tone: "success" });
              }}
              onCloseSaveModal={handleCloseSaveModal}
              previewSource={previewSource}
              onClosePreview={handleClosePreview}
              citationPeek={citationPeek}
              onCloseCitationPeek={handleCloseCitationPeek}
              viewerPanelRef={viewerPanelRef}
              viewerProps={{
                taskDraftIds: draftTaskIds,
                onTaskDraftChange: (ids) =>
                  setDraftTaskSelections((value) => ({
                    ...value,
                    [state.sessionKey]: ids,
                  })),
                open: viewerPanelOpen && previewSource === null && citationPeek === null,
                sessionId: state.sessionId,
                sessionKey: state.sessionKey,
                reboundFromKey: state.boundFromKey ?? null,
                conversation: viewerConversation,
                workspaceId: sessionStoreId,
                threads,
                resourceCatalog,
                agents: [],
                activity: sessionActivity,
                configSection: capabilityConfigSection,
                onClose: () => setViewerOpen(false),
                onAutoOpen: () => setViewerOpen(true),
                streaming: state.isStreaming,
                onStop: cancelStreamingTurn,
              }}
            />
          </div>
          {btwState.open ? (
            <BtwOverlay
              open
              onClose={() => setBtwState({ open: false })}
              initialQuestion={btwState.initialQuestion}
              contextExcerpt={btwState.contextExcerpt}
              parentSessionId={state.sessionId || null}
            />
          ) : null}
        </div>
      </GeogebraTabProvider>
    </QuizFollowupProvider>
    </ResourceReuseContext.Provider>
  );
}

/**
 * Bridges the SessionViewerPanel's imperative ``openQuizFollowupTab`` into
 * the QuizFollowupController so descendants (QuizViewer) can call
 * ``controller.openFollowupTab(...)`` without prop-drilling the panel ref
 * through several layers of components.
 */
function QuizFollowupBridge({
  viewerPanelRef,
}: {
  viewerPanelRef: React.MutableRefObject<SessionViewerPanelHandle | null>;
}) {
  const controller = useQuizFollowupController();
  useEffect(() => {
    controller.setOpenTabHandler((ctx) => {
      viewerPanelRef.current?.openQuizFollowupTab(ctx);
    });
    return () => controller.setOpenTabHandler(null);
  }, [controller, viewerPanelRef]);
  return null;
}

/**
 * Same shape as QuizFollowupBridge, for the GeoGebra-tab opener exposed
 * to in-message CTAs (the ``ggbscript`` markdown fence becomes a card
 * that calls ``controller.openTab(...)`` here).
 */
function GeogebraTabBridge({
  viewerPanelRef,
}: {
  viewerPanelRef: React.MutableRefObject<SessionViewerPanelHandle | null>;
}) {
  const controller = useGeogebraTabOpener();
  useEffect(() => {
    if (!controller) return;
    controller.setOpenHandler((payload) => {
      viewerPanelRef.current?.openGeogebraTab(payload);
    });
    return () => controller.setOpenHandler(null);
  }, [controller, viewerPanelRef]);
  useEffect(() => {
    return subscribeOpenVisualArtifactTab((payload) => {
      viewerPanelRef.current?.openVisualArtifactTab?.(payload);
    });
  }, [viewerPanelRef]);
  return null;
}

/**
 * Watches the turn's messages for connected-subagent runs and mirrors each
 * (grouped by the consult's call id) into its own side-viewer tab — opening +
 * focusing the panel when a consult starts, then live-refreshing as the
 * agent's native events stream in. Keeps the chat trace compact while the full
 * run shows in the sidebar.
 */
function SubagentTabWatcher({
  messages,
  viewerPanelRef,
}: {
  messages: { events?: StreamEvent[] }[];
  viewerPanelRef: React.MutableRefObject<SessionViewerPanelHandle | null>;
}) {
  useEffect(() => {
    // Group by turn so all of one turn's consults (DeepTutor may ask the agent
    // several questions in a row, each its own tool call) land in one tab as a
    // single running dialogue; fall back to the call id when no turn is set.
    const groups = new Map<string, { label: string; events: StreamEvent[] }>();
    for (const msg of messages) {
      for (const ev of msg.events ?? []) {
        const meta = (ev.metadata ?? {}) as Record<string, unknown>;
        if (meta.trace_kind !== "subagent_event") continue;
        const key = String(meta.turn_id || meta.call_id || meta.trace_id || "");
        if (!key) continue;
        const existing = groups.get(key);
        const label = String(
          meta.subagent_name || existing?.label || "Subagent",
        );
        if (existing) {
          existing.label = label;
          existing.events.push(ev);
        } else {
          groups.set(key, { label, events: [ev] });
        }
      }
    }
    for (const [key, group] of groups) {
      viewerPanelRef.current?.openSubagentTab(key, group.label, group.events);
    }
  }, [messages, viewerPanelRef]);
  return null;
}
