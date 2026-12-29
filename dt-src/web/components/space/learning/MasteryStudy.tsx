"use client";

import { activeWorkspaceId, scopedUrl, selectWorkspace } from "@/lib/workspace-scope";
import { MASTERY_HOME, masterySessionsRoute, masteryTopicRoute } from "@/lib/learning-routes";

import { browserStorage } from "@/shared/storage";
import Tooltip from "@/shared/ui/Tooltip";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  BookmarkPlus,
  BookOpen,
  ChevronDown,
  Compass,
  Flag,
  Flame,
  Loader2,
  Map as MapIcon,
  MessageCircle,
  PanelRight,
  Sparkles,
  Upload,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { buildSessionActivity } from "@/lib/session-activity";
import SessionViewerPanel, {
  type SessionViewerPanelHandle,
} from "@/components/chat/home/LazySessionViewerPanel";
import {
  type MessageAttachment,
  useChatStateAdapter,
} from "@/features/chat/ChatStateAdapter";
import { useChatAutoScroll } from "@/hooks/useChatAutoScroll";
import { useMasteryOpening } from "@/hooks/useMasteryOpening";
import { scaffoldFollowup } from "./scaffold-follow-up";
import { useMasteryStudySession } from "@/hooks/useMasteryStudySession";
import { useMeasuredHeight } from "@/hooks/useMeasuredHeight";
import { useResearchOutlineContinuation } from "@/hooks/useResearchOutlineContinuation";
import { setSubjectFocusScope } from "@/hooks/useSubjectFocusScope";
import {
  fetchMasteryAskHint,
  fetchWeeklyPacingPlan,
  setMasterySessionMode as setMasterySessionMode_api,
  startStepScaffoldSession,
  type MapKnowledgePoint,
  type MapModule,
  type MasteryTopic,
  type StepScaffoldSessionResponse,
  type StepSubmitRequest,
  type WeeklyPacingPlanResponse,
} from "@/lib/learning-api";
import { isImeComposing } from "@/lib/ime";
import { isTopLayerOverlayActive } from "@/lib/practice-keyboard";
import type { PracticeRef, PracticeSummary } from "@/lib/practice-api";
import { EMPTY_REVIEW_SCOPE } from "@/features/review/model/review-scope";
import {
  getScopedPracticeSummary,
  prepareScopedDailySession,
} from "@/features/review/transport/review-workbench-api";
import {
  commitStemPlacement,
  fetchStemSubjectOutline,
  type StemPlacementSummary,
} from "@/features/pedagogy/transport/stem-atlas-api";
import { fetchTopicKnowledgeMap } from "@/features/pedagogy/transport/knowledge-map-api";
import { findStemAtlasSubject } from "@/features/pedagogy/data/stem-atlas-catalog";
import { notify } from "@/lib/notifications";
import { copyText } from "@/lib/clipboard";
import { consumePendingPrompt } from "@/lib/pending-prompt";
import { stripMathDelimitersToPlainText } from "@/lib/math-plain-text";
import { textFromDomSelection } from "@/lib/selection-text";
import type { SideChatResponder } from "@/lib/side-chat";
import type { SelectionAnchor } from "@/features/chat/components/SelectionActions";

const SelectionActions = dynamic(
  () => import("@/features/chat/components/SelectionActions"),
  { ssr: false },
);
import { buildChatOutline, scrollToChatTurn } from "@/lib/chat-outline";
import { buildConversationNotebookSave } from "@/lib/conversation-notebook-save";
import { toolResultPayload } from "@/lib/tool-event";
import type { ScratchpadAuditStepVerdict } from "@/features/pedagogy/components/ScratchpadStepAuditCard";
import {
  masterySessionRoute,
  type MasteryMode,
} from "@/lib/mastery-mode";
import { workspaceActionNeedsConfiguration } from "@/lib/workspace-mode";

import { ActivityHeader } from "@/components/activity";

import { ModeSwitch } from "./ModeSwitch";
import { MasteryPathCrumb } from "@/components/layout/instance-crumbs";
import { PageBarSlot, usePageBarOffers } from "@/components/layout/PageChrome";
import { topicDisplayName, type Translate } from "./format";
import { FeynmanTriggerButton } from "@/features/feynman/FeynmanTriggerButton";


import { ProgressRing } from "./ProgressRing";
import type {
  DirectorItemPayload,
  SessionRecap30sPayload,
} from "@/features/director/transport/director-api";
import type { CockpitPane } from "./SubjectCockpitBar";

const DirectorSessionBar = dynamic(
  () =>
    import("@/features/director/components/DirectorSessionBar").then(
      (module) => module.DirectorSessionBar,
    ),
  { ssr: false },
);

const SessionRecap30sModal = dynamic(
  () =>
    import("@/features/director/components/SessionRecap30sModal").then(
      (module) => module.SessionRecap30sModal,
    ),
  { ssr: false },
);

const InlineMathText = dynamic(
  () => import("@/shared/ui/InlineMathText").then((module) => module.InlineMathText),
  { ssr: false },
);

const StudyOutline = dynamic(
  () => import("./StudyOutline").then((module) => module.StudyOutline),
  { ssr: false },
);

const SubjectCockpitBar = dynamic(
  () => import("./SubjectCockpitBar").then((module) => module.SubjectCockpitBar),
  { ssr: false },
);

const SelectionSpeechToolbar = dynamic(
  () =>
    import("@/components/voice/SelectionSpeechToolbar").then(
      (module) => module.SelectionSpeechToolbar,
    ),
  { ssr: false },
);

const ChatViewerBridges = dynamic(
  () =>
    import("@/components/chat/home/ChatViewerBridges").then(
      (module) => module.ChatViewerBridges,
    ),
  { ssr: false },
);

const TurnNavigator = dynamic(
  () =>
    import("@/components/chat/home/TurnNavigator").then(
      (module) => module.TurnNavigator,
    ),
  { ssr: false },
);

const OUTLINE_STORAGE_KEY = "dt.mastery.outline";

/**
 * How each kind of session presents itself, and what it opens with.
 *
 * ``autoOpen`` is the message the screen sends on the learner's behalf. Only
 * the outline session has one, and it has one for a reason: arriving there is
 * not a choice the learner made from a menu — they pressed "design the outline
 * with the tutor" and were moved to a screen that, left alone, would sit empty
 * waiting for them to work out what to type. The work is already agreed; the
 * session should be doing it.
 */
const MODE_PRESENTATION: Record<
  MasteryMode,
  {
    /** One line under the header: what this mode is and is not. */
    noteKey: string;
    /** The empty conversation's heading and the line under it. */
    emptyTitleKey: string;
    emptyBodyKey: string;
  }
> = {
  outline: {
    noteKey: "Nothing is being taught yet — this mode agrees on what you will learn.",
    emptyTitleKey: "Design your outline",
    emptyBodyKey:
      "The tutor reads the materials you chose, asks what you already know, and proposes a route you can change.",
  },
  study: {
    noteKey: "",
    // Study's heading is the waypoint itself; these are only its body and
    // are never read for the title.
    emptyTitleKey: "",
    emptyBodyKey:
      "Your tutor adapts to your answers. Begin with a quick check, an intuitive explanation, or a challenge.",
  },
  review: {
    noteKey:
      "This mode re-tests what you have already learned. It will not teach anything new.",
    emptyTitleKey: "Go back over what you know",
    emptyBodyKey:
      "Review re-tests what you have already mastered. Due items come first, but you can revisit anything.",
  },
};

const MasteryComposer = dynamic(
  () => import("./MasteryComposer").then(module => module.MasteryComposer),
);

const ChatMessageList = dynamic(
  () => import("@/features/chat/messages").then(module => module.ChatMessageList),
);

const SaveToNotebookModal = dynamic(
  () => import("@/components/notebook/SaveToNotebookModal"),
  { ssr: false },
);

const AdaptivePlacementDialog = dynamic(
  () =>
    import("@/features/pedagogy/components/AdaptivePlacementDialog").then(
      (module) => module.AdaptivePlacementDialog,
    ),
  { ssr: false },
);

const DetourPatchBanner = dynamic(
  () =>
    import("@/features/pedagogy/components/DetourPatchBanner").then(
      (module) => module.DetourPatchBanner,
    ),
  { ssr: false },
);

const ScratchpadStepAuditCard = dynamic(
  () =>
    import("@/features/pedagogy/components/ScratchpadStepAuditCard").then(
      (module) => module.ScratchpadStepAuditCard,
    ),
  { ssr: false },
);

const StepScaffoldCard = dynamic(
  () => import("./StepScaffoldCard").then((module) => module.StepScaffoldCard),
  { ssr: false },
);

const CurriculumPacingDrawer = dynamic(
  () =>
    import("./CurriculumPacingDrawer").then(
      (module) => module.CurriculumPacingDrawer,
    ),
  { ssr: false },
);

const ReviewSubjectDiagnosisPanel = dynamic(
  () =>
    import("@/features/review/components/ReviewSubjectDiagnosisPanel").then(
      (module) => module.ReviewSubjectDiagnosisPanel,
    ),
  { ssr: false },
);

const PracticeHistoryTimeline = dynamic(
  () =>
    import("@/features/review/components/PracticeHistoryTimeline").then(
      (module) => module.PracticeHistoryTimeline,
    ),
  { ssr: false },
);

const QuestionAttemptDrawer = dynamic(
  () =>
    import("@/features/review/components/QuestionAttemptDrawer").then(
      (module) => module.QuestionAttemptDrawer,
    ),
  { ssr: false },
);

const PracticeSession = dynamic(
  () =>
    import("@/components/learning/practice/PracticeSession").then(
      (module) => module.PracticeSession,
    ),
  { ssr: false },
);

const BtwOverlay = dynamic(
  () =>
    import("@/components/shared/BtwOverlay").then(
      (module) => module.BtwOverlay,
    ),
  { ssr: false },
);

const WhiteboardLectureStage = dynamic(
  () =>
    import("@/features/whiteboard/components/WhiteboardLectureStage").then(
      (module) => module.WhiteboardLectureStage,
    ),
  { ssr: false },
);

const QuadrantRoiMatrix = dynamic(
  () =>
    import("@/features/exam-heatmap/components/QuadrantRoiMatrix").then(
      (module) => module.QuadrantRoiMatrix,
    ),
  { ssr: false },
);

const ExamSetManagerDrawer = dynamic(
  () =>
    import("@/features/exam-heatmap/components/ExamSetManagerDrawer").then(
      (module) => module.ExamSetManagerDrawer,
    ),
  { ssr: false },
);

const M0MicroPatchDrawer = dynamic(
  () =>
    import("@/features/exam-heatmap/components/M0MicroPatchDrawer").then(
      (module) => module.M0MicroPatchDrawer,
    ),
  { ssr: false },
);

type StemDetourFrame = {
  detour_id: string;
  target_atlas_kc_id: string;
  target_name_zh?: string;
  parent_kp_id?: string;
  trigger_misconception_code?: string;
  depth?: number;
};

type StemAwareTopic = MasteryTopic & {
  atlas_subject_id?: string;
  placement_completed?: boolean;
  detour_stack?: StemDetourFrame[];
  next: MasteryTopic["next"] & {
    detour_depth?: number;
    detour_parent_kp_id?: string;
    detour_reason?: string;
  };
};

interface ExtractedScratchpadAudit {
  stepVerdicts: ScratchpadAuditStepVerdict[];
  earliestErrorStep: number | null;
  bridgeZh: string;
}

function asMetadataRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function extractLatestScratchpadStepAudit(
  messages: ReturnType<typeof useChatStateAdapter>["state"]["messages"],
): ExtractedScratchpadAudit | null {
  for (let m = messages.length - 1; m >= 0; m -= 1) {
    const events = messages[m]?.events;
    if (!events?.length) continue;
    for (let e = events.length - 1; e >= 0; e -= 1) {
      const event = events[e];
      if (event.type !== "tool_result") continue;
      const auditBlock =
        asMetadataRecord(toolResultPayload(event.metadata, "scratchpad_step_audit")) ??
        asMetadataRecord(toolResultPayload(event.metadata, "stem_step_audit")) ??
        asMetadataRecord(toolResultPayload(event.metadata, "mastery_grade")) ??
        asMetadataRecord(event.metadata);
      const rawVerdicts =
        (Array.isArray(auditBlock?.step_verdicts) ? auditBlock.step_verdicts : null) ??
        (Array.isArray(toolResultPayload(event.metadata, "step_verdicts"))
          ? (toolResultPayload(event.metadata, "step_verdicts") as unknown[])
          : null);
      if (!rawVerdicts || rawVerdicts.length === 0) continue;

      const stepVerdicts: ScratchpadAuditStepVerdict[] = rawVerdicts
        .map((entry, idx) => {
          const rec = asMetadataRecord(entry);
          if (!rec) return null;
          const text = typeof rec.text === "string" ? rec.text : "";
          if (!text) return null;
          const status = typeof rec.status === "string" ? rec.status : "unverified";
          const hint = typeof rec.hint === "string" ? rec.hint : undefined;
          const index =
            typeof rec.index === "number" && Number.isFinite(rec.index)
              ? rec.index
              : idx + 1;
          return { index, text, status, ...(hint ? { hint } : {}) };
        })
        .filter((item): item is ScratchpadAuditStepVerdict => item !== null);
      if (stepVerdicts.length === 0) continue;

      const rawEarliest = auditBlock?.earliest_error_step;
      const earliestErrorStep =
        typeof rawEarliest === "number" && Number.isFinite(rawEarliest)
          ? rawEarliest
          : null;
      const bridgeZh =
        typeof auditBlock?.bridge_zh === "string" ? auditBlock.bridge_zh : "";
      return { stepVerdicts, earliestErrorStep, bridgeZh };
    }
  }
  return null;
}

/** Ways in, per mode. What "start" means is not the same in all three. */
const STARTERS: Record<
  MasteryMode,
  readonly { icon: typeof Compass; key: string }[]
> = {
  outline: [
    { icon: Compass, key: "Draft an outline from the materials I chose" },
    { icon: Sparkles, key: "Ask me a few things first, then propose an outline" },
    { icon: Flag, key: "I want to talk about how far I need to get" },
  ],
  study: [
    { icon: Compass, key: "Start with a quick check of what I already know" },
    { icon: Sparkles, key: "Teach me from intuition and one concrete example" },
    { icon: Flag, key: "Give me a challenging question right away" },
  ],
  review: [
    { icon: Compass, key: "Review what is due today" },
    { icon: Sparkles, key: "Go back over what I found hardest" },
    { icon: Flag, key: "Test me on everything I have mastered" },
  ],
};

function cleanOutlineTitleNoise(raw: string): string {
  const input = String(raw || "");
  if (!input) return "";
  // Clean stray escaped delimiters/quotes outside or inside broken title strings
  // e.g. "算术平方根与\|x"|化简" -> "算术平方根与|x|化简"
  // Normalize \(...\) delimiters and √(x²)/√(x^2) into KaTeX-ready $...$ spans.
  const parts = input.split(
    /(\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)|\$[^$\n]+?\$)/g,
  );
  return parts
    .map((part, idx) => {
      if (idx % 2 === 1) {
        const cleanedMath = part
          .replace(/\\"/g, '"')
          .replace(/([A-Za-z0-9_])"\|/g, "$1|")
          .replace(/\|"([A-Za-z0-9_])/g, "|$1")
          .replace(
            /√\(((?:[^()]|\([^()]*\))+)\)/g,
            (_m, inner: string) =>
              `\\sqrt{${inner.replace(/²/g, "^2").replace(/³/g, "^3").trim()}}`,
          );
        if (cleanedMath.startsWith("\\(") && cleanedMath.endsWith("\\)")) {
          const inner = cleanedMath.slice(2, -2).trim();
          return inner ? `$${inner}$` : "";
        }
        return cleanedMath;
      }
      return part
        .replace(/\\\\\|/g, "|")
        .replace(/\\\|/g, "|")
        .replace(/\\"/g, '"')
        .replace(/\|([A-Za-z0-9_]+)"\|/g, "|$1|")
        .replace(/([A-Za-z0-9_])"\|/g, "$1|")
        .replace(/\\(?=[|"'.,:;!?]|$)/g, "")
        .replace(
          /√\(((?:[^()]|\([^()]*\))+)\)/g,
          (_m, inner: string) =>
            `$\\sqrt{${inner.replace(/²/g, "^2").replace(/³/g, "^3").trim()}}$`,
        )
        .replace(/\s+/g, " ");
    })
    .join("")
    .trim();
}

/**
 * Where the tutor is. The id matters as much as the name: the outline
 * highlights by id, so two knowledge points that happen to share a name
 * can no longer both light up.
 */
function currentWaypoint(topic: MasteryTopic, fallback: string, t: Translate) {
  if (topic.next.knowledge_point_name) {
    return {
      id: topic.next.knowledge_point_id,
      name: topic.next.knowledge_point_name,
    };
  }
  for (const region of topic.map.modules) {
    const point = region.knowledge_points.find(
      (item) => item.status !== "mastered",
    );
    if (point) return { id: point.id, name: point.name };
  }
  return {
    id: "",
    name: topic.map.complete ? t("All complete") : fallback,
  };
}

export function MasteryStudy({
  pathId,
  routeSessionId,
  courseId = "",
  requestedMode = "study",
  initialKcId,
  initialStage,
  directorSessionId,
  directorItemId,
}: {
  pathId: string;
  routeSessionId?: string;
  courseId?: string;
  /** What a conversation opened here is for; ignored for an existing one. */
  requestedMode?: MasteryMode;
  initialKcId?: string;
  initialStage?: "learn" | "practice";
  directorSessionId?: string;
  directorItemId?: string;
  bossId?: string;
  step0?: string;
}) {
  const { t, i18n } = useTranslation();
  const router = useRouter();
  const {
    state,
    sendMessage,
    submitUserReply,
    regenerateLastMessage,
    resendLastMessage,
    deleteTurn,
    discardFailedSubmission,
    retryFailedSubmission,
    editMessage,
    switchBranch,
    loadMessageTrace,
    releaseMessageTrace,
    setMasterySessionMode,
  } = useChatStateAdapter();
  const confirmResearchOutline = useResearchOutlineContinuation();
  const {
    topic,
    topicError,
    knowledgeBases,
    sessionError,
    sessionLoading,
    sessionMode,
    refreshTopic,
  } = useMasteryStudySession(
    pathId,
    routeSessionId,
    courseId,
    requestedMode,
  );
  const hasMessages = state.messages.length > 0;
  const prefillInputRef = useRef<((text: string) => void) | null>(null);
  const focusComposerRef = useRef<(() => void) | null>(null);
  const openTextbookRef = useRef<(() => void) | null>(null);
  const pendingFocusComposerRef = useRef(false);
  const pendingOpenTextbookRef = useRef(false);
  const viewerPanelRef = useRef<SessionViewerPanelHandle | null>(null);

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
  const [viewerOpen, setViewerOpen] = useState(false);
  const [hydrated, setHydrated] = useState(false);
  useEffect(() => {
    setHydrated(true);
  }, []);
  const [showSaveModal, setShowSaveModal] = useState(false);
  const [showPlacementDialog, setShowPlacementDialog] = useState(false);
  const [activePane, setActivePane] = useState<CockpitPane>("classroom");
  const [pacingOpen, setPacingOpen] = useState(false);
  const [pacingPlanState, setPacingPlanState] = useState<{
    pathId: string;
    plan: WeeklyPacingPlanResponse | null;
  }>({ pathId, plan: null });
  const [knowledgeMapCountsState, setKnowledgeMapCountsState] = useState<{
    pathId: string;
    verified: number;
    total: number;
  } | null>(null);
  const pacingPlan =
    pacingPlanState.pathId === pathId ? pacingPlanState.plan : null;
  const handlePacingPlanChange = useCallback(
    (next: WeeklyPacingPlanResponse) => {
      setPacingPlanState({ pathId, plan: next });
    },
    [pathId],
  );
  const [switchingSubject, setSwitchingSubject] = useState(false);
  const [stepScaffoldSession, setStepScaffoldSession] =
    useState<StepScaffoldSessionResponse | null>(null);
  const [lastStepMistake, setLastStepMistake] = useState<StepSubmitRequest | null>(null);
  const [stepScaffoldLoading, setStepScaffoldLoading] = useState(false);
  const [stepScaffoldError, setStepScaffoldError] = useState<string | null>(null);
  const [selectedKcId, setSelectedKcId] = useState<string | null>(
    initialKcId ?? null,
  );
  const [learningStage, setLearningStage] = useState<"learn" | "practice">(
    initialStage === "learn" ? "learn" : "practice",
  );
  const [directorItemOverride, setDirectorItemOverride] = useState<{
    base: string | undefined;
    itemId: string;
  } | null>(null);
  const activeDirectorItemId =
    directorItemOverride && directorItemOverride.base === directorItemId
      ? directorItemOverride.itemId
      : directorItemId;
  const [directorRecap, setDirectorRecap] = useState<SessionRecap30sPayload | null>(
    null,
  );
  const [directorRecapOpen, setDirectorRecapOpen] = useState(false);
  const autoLaunchedDirectorRef = useRef<string>("");
  const directorAutoLaunchInFlightRef = useRef<string | null>(null);
  const stepScaffoldSessionRef = useRef<StepScaffoldSessionResponse | null>(
    stepScaffoldSession,
  );
  useEffect(() => {
    stepScaffoldSessionRef.current = stepScaffoldSession;
  }, [stepScaffoldSession]);
  const launchSeqRef = useRef(0);
  const launchAbortRef = useRef<AbortController | null>(null);
  const mountedRef = useRef(true);
  const stageModeRef = useRef({ initialStage, sessionMode });
  stageModeRef.current = { initialStage, sessionMode };
  const prevPathIdRef = useRef(pathId);
  const prevInitialKcIdRef = useRef(initialKcId);

  const syncStudyUrl = useCallback(
    (kcId?: string, stage?: "learn" | "practice") => {
      if (typeof window === "undefined") return;
      try {
        const url = new URL(window.location.href);
        if (kcId) url.searchParams.set("kc", kcId);
        if (stage) url.searchParams.set("stage", stage);
        const nextUrl = `${url.pathname}${url.search}${url.hash}`;
        if (nextUrl !== `${window.location.pathname}${window.location.search}${window.location.hash}`) {
          window.history.replaceState(window.history.state, "", nextUrl);
        }
      } catch {
        /* ignore URL sync error in restricted environments */
      }
    },
    [],
  );
  useEffect(() => {
    const pathChanged = prevPathIdRef.current !== pathId;
    const initialKcChanged = prevInitialKcIdRef.current !== initialKcId;
    if (!pathChanged && !initialKcChanged) return;
    prevPathIdRef.current = pathId;
    prevInitialKcIdRef.current = initialKcId;

    launchSeqRef.current += 1;
    launchAbortRef.current?.abort();
    launchAbortRef.current = null;
    setStepScaffoldLoading(false);
    setStepScaffoldError(null);
    setSelectedKcId(initialKcId ?? null);
    const keepExistingSession = Boolean(
      !pathChanged &&
        initialKcId &&
        stepScaffoldSessionRef.current &&
        stepScaffoldSessionRef.current.path_id === pathId &&
        stepScaffoldSessionRef.current.atlas_kc_id === initialKcId,
    );
    if (!keepExistingSession) {
      autoLaunchedDirectorRef.current = "";
      directorAutoLaunchInFlightRef.current = null;
    }
    setStepScaffoldSession((prev) => {
      if (pathChanged || !initialKcId) {
        stepScaffoldSessionRef.current = null;
        return null;
      }
      if (prev && prev.atlas_kc_id === initialKcId && prev.path_id === pathId) {
        return prev;
      }
      stepScaffoldSessionRef.current = null;
      return null;
    });
  }, [pathId, initialKcId]);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      launchAbortRef.current?.abort();
    };
  }, []);
  useEffect(() => {
    if (initialStage === "learn" || initialStage === "practice") {
      setLearningStage(initialStage);
    }
  }, [initialKcId, initialStage, pathId]);
  useEffect(() => {
    const currentStepSession = stepScaffoldSessionRef.current;
    const alreadyMatchesTarget = Boolean(
      currentStepSession &&
        currentStepSession.path_id === pathId &&
        currentStepSession.atlas_kc_id === initialKcId,
    );
    if (
      !initialKcId ||
      initialStage !== "practice" ||
      topic?.path_id !== pathId ||
      sessionMode !== "study" ||
      alreadyMatchesTarget
    ) {
      return;
    }
    const launchKey = `${pathId}:${directorSessionId || "direct"}:${initialKcId}`;
    if (
      autoLaunchedDirectorRef.current === launchKey ||
      directorAutoLaunchInFlightRef.current === launchKey
    ) {
      return;
    }
    directorAutoLaunchInFlightRef.current = launchKey;
    const seq = ++launchSeqRef.current;
    let active = true;
    let started = false;
    const wsId = topic.content_workspace_id || state.workspaceId || undefined;
    const uiLang = String(i18n?.language ?? "zh")
      .toLowerCase()
      .startsWith("en")
      ? "en"
      : "zh";
    void Promise.resolve()
      .then(() => {
        if (!active || !mountedRef.current || seq !== launchSeqRef.current) return null;
        started = true;
        autoLaunchedDirectorRef.current = launchKey;
        setStepScaffoldLoading(true);
        setStepScaffoldError(null);
        return startStepScaffoldSession(
          pathId,
          {
            atlas_kc_id: initialKcId,
            mode: "L1",
            language: uiLang,
          },
          wsId,
        );
      })
      .then((nextSession) => {
        if (
          !started ||
          !mountedRef.current ||
          seq !== launchSeqRef.current ||
          stageModeRef.current.initialStage !== "practice" ||
          stageModeRef.current.sessionMode !== "study"
        ) {
          if (autoLaunchedDirectorRef.current === launchKey) {
            autoLaunchedDirectorRef.current = "";
          }
          return;
        }
        if (!nextSession || !nextSession.session_id) {
          autoLaunchedDirectorRef.current = "";
          setStepScaffoldError(
            t("masteryStudy.directorRetryError", {
              defaultValue: "Failed to load practice session. Please retry.",
            }),
          );
          return;
        }
        stepScaffoldSessionRef.current = nextSession;
        setStepScaffoldSession(nextSession);
      })
      .catch((err) => {
        if (
          !started ||
          !mountedRef.current ||
          seq !== launchSeqRef.current ||
          stageModeRef.current.initialStage !== "practice" ||
          stageModeRef.current.sessionMode !== "study"
        ) {
          if (autoLaunchedDirectorRef.current === launchKey) {
            autoLaunchedDirectorRef.current = "";
          }
          return;
        }
        autoLaunchedDirectorRef.current = "";
        setStepScaffoldError(
          err instanceof Error
            ? err.message
            : t("masteryStudy.directorRetryError", {
                defaultValue: "Failed to load practice session. Please retry.",
              }),
        );
      })
      .finally(() => {
        if (directorAutoLaunchInFlightRef.current === launchKey) {
          directorAutoLaunchInFlightRef.current = null;
        }
        if (mountedRef.current && seq === launchSeqRef.current) {
          setStepScaffoldLoading(false);
        }
      });
    return () => {
      active = false;
      if (directorAutoLaunchInFlightRef.current === launchKey) {
        directorAutoLaunchInFlightRef.current = null;
      }
      if (!started && autoLaunchedDirectorRef.current === launchKey) {
        autoLaunchedDirectorRef.current = "";
      }
    };
  }, [
    directorSessionId,
    i18n?.language,
    initialKcId,
    initialStage,
    pathId,
    sessionMode,
    state.workspaceId,
    t,
    topic?.content_workspace_id,
    topic?.path_id,
  ]);
  const [dismissedPrereqKcId, setDismissedPrereqKcId] = useState<string | null>(null);
  const [composerExpanded, setComposerExpanded] = useState(false);
  const [composerReadyTick, setComposerReadyTick] = useState(0);
  const [diagnosisRefreshNonce, setDiagnosisRefreshNonce] = useState(0);
  const [todaySummary, setTodaySummary] = useState<PracticeSummary | null>(null);
  const [todayQuestions, setTodayQuestions] = useState<PracticeRef[] | null>(null);
  const [todayIds, setTodayIds] = useState<number[] | null>(null);
  const [todayLoading, setTodayLoading] = useState(false);
  const [drawerEntry, setDrawerEntry] = useState<{
    entryId: number;
    workspaceId?: string;
  } | null>(null);
  const [selectedPassage, setSelectedPassage] = useState<{
    text: string;
    anchor: SelectionAnchor;
    messageId: number | string | null;
  } | null>(null);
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
  const sessionActivity = buildSessionActivity(state.messages);
  /* ── Transcript scrolling ────────────────────────────────────────────
     Was a bare `scrollIntoView` keyed on message count — no notion of the
     user having scrolled away, so it yanked the view back to the bottom
     on every delta regardless. See ReadingCompanion for the same wiring. */
  const { ref: composerBoxRef, height: composerHeight } =
    useMeasuredHeight<HTMLDivElement>();
  const lastMessage = state.messages[state.messages.length - 1];
  const {
    containerRef: messagesContainerRef,
    endRef: messagesEndRef,
    shouldAutoScrollRef,
    scrollToBottom,
    handleScroll: handleMessagesScroll,
  } = useChatAutoScroll({
    hasMessages,
    isStreaming: state.isStreaming,
    composerHeight,
    messageCount: state.messages.length,
    lastMessageContent: lastMessage?.content,
    lastEventCount: lastMessage?.events?.length,
  });
  const chatOutline = useMemo(
    () => buildChatOutline(state.messages, state.selectedBranches),
    [state.messages, state.selectedBranches],
  );
  // The study composer lists KB sources by label, but the stored request
  // snapshot keeps the qualified ref — resolve it so sent-message reference
  // chips read the same way.
  const kbDisplayNames = useMemo(
    () =>
      Object.fromEntries(
        (topic?.sources ?? [])
          .filter(
            (source) =>
              source.kind === "knowledge_base" && source.source_id && source.label,
          )
          .map((source) => [source.source_id as string, source.label]),
      ),
    [topic],
  );
  const normalizedTopic = useMemo(() => {
    if (!topic) return null;
    const prunedSet = new Set(pacingPlan?.kaoyan_pruned_kc_ids ?? []);
    const cleanedModules = (topic.map?.modules ?? []).map((mod) => ({
      ...mod,
      name: cleanOutlineTitleNoise(mod.name),
      knowledge_points: (mod.knowledge_points ?? []).map((kp) => ({
        ...kp,
        name: cleanOutlineTitleNoise(kp.name),
      })),
    }));
    const allKps = cleanedModules.flatMap((m) => m.knowledge_points);
    const activeTrackKps =
      prunedSet.size > 0
        ? allKps.filter((kp) => !prunedSet.has(kp.id))
        : allKps;
    const effectiveKps = activeTrackKps.length > 0 ? activeTrackKps : allKps;
    const counts =
      allKps.length > 0
        ? {
            ...topic.map.counts,
            mastered: effectiveKps.filter((kp) => kp.status === "mastered").length,
            total: effectiveKps.length,
          }
        : topic.map.counts;
    return {
      ...topic,
      next: {
        ...topic.next,
        knowledge_point_name: cleanOutlineTitleNoise(
          topic.next.knowledge_point_name,
        ),
      },
      map: {
        ...topic.map,
        counts,
        modules: cleanedModules,
      },
    };
  }, [pacingPlan?.kaoyan_pruned_kc_ids, topic]);

  const kcLabelMap = useMemo(() => {
    const map: Record<string, string> = {};
    for (const mod of normalizedTopic?.map?.modules ?? []) {
      for (const kp of mod.knowledge_points ?? []) {
        if (kp.id && kp.name) {
          map[kp.id] = kp.name;
        }
      }
    }
    if (
      normalizedTopic?.next?.knowledge_point_id &&
      normalizedTopic?.next?.knowledge_point_name
    ) {
      map[normalizedTopic.next.knowledge_point_id] =
        normalizedTopic.next.knowledge_point_name;
    }
    return map;
  }, [normalizedTopic]);
  const jumpToTurn = useCallback(
    (key: string) => {
      if (
        scrollToChatTurn(messagesContainerRef.current, key, {
          topOffset: 56,
          flash: true,
        })
      ) {
        shouldAutoScrollRef.current = false;
      }
    },
    [messagesContainerRef, shouldAutoScrollRef],
  );
  const resumeFollowingLatest = useCallback(() => {
    shouldAutoScrollRef.current = true;
    scrollToBottom("instant");
  }, [scrollToBottom, shouldAutoScrollRef]);

  const notebookFallbackTitle = topic
    ? topicDisplayName(topic, t)
    : t("Mastery Path");
  const { modalMessages: notebookSaveMessages, payload: notebookSavePayload } =
    useMemo(
      () =>
        buildConversationNotebookSave(state.messages, {
          source: "mastery_path",
          fallbackTitle: notebookFallbackTitle,
          activeCapability: state.activeCapability,
          language: state.language,
          sessionId: state.sessionId,
        }),
      [
        notebookFallbackTitle,
        state.activeCapability,
        state.language,
        state.messages,
        state.sessionId,
      ],
    );
  // A new turn is the clearest possible "show me the answer" — re-arm the
  // pin even if a previous turn's browsing had released it.
  useEffect(() => {
    if (!state.isStreaming) return;
    shouldAutoScrollRef.current = true;
    const container = messagesContainerRef.current;
    if (container) container.scrollTop = container.scrollHeight;
  }, [messagesContainerRef, shouldAutoScrollRef, state.isStreaming]);
  const [pendingPrompt, setPendingPrompt] = useState<string | null>(null);
  // Reading a conversation and consulting the map are different moments, so
  // the rail is dismissible — and the choice sticks, since a learner who
  // wants the width wants it on every session, not just this one.
  const [outlineOpen, setOutlineOpen] = useState(true);
  const [learnOutlineOverride, setLearnOutlineOverride] = useState<{
    pathId: string;
    open: boolean;
  } | null>(null);
  const [heatmapSetManagerOpen, setHeatmapSetManagerOpen] = useState(false);
  const [heatmapM0Open, setHeatmapM0Open] = useState(false);
  const [heatmapRefreshToken, setHeatmapRefreshToken] = useState(0);
  const [heatmapSelectedSetState, setHeatmapSelectedSetState] = useState<{
    pathId: string;
    setId: string | null;
  }>({ pathId, setId: null });
  const [heatmapPreviewState, setHeatmapPreviewState] = useState<{
    pathId: string;
    subjectId: string | null;
  }>({ pathId, subjectId: null });
  const learnOutlineUserToggled =
    learnOutlineOverride?.pathId === pathId ? learnOutlineOverride.open : null;
  const heatmapSelectedSetId =
    heatmapSelectedSetState.pathId === pathId
      ? heatmapSelectedSetState.setId
      : null;
  const heatmapPreviewSubjectId =
    heatmapPreviewState.pathId === pathId
      ? heatmapPreviewState.subjectId
      : null;
  useEffect(() => {
    try {
      setOutlineOpen(
        browserStorage.readRaw("local", OUTLINE_STORAGE_KEY) !== "0",
      );
    } catch {
      // Private mode / blocked storage: the default (open) stands.
    }
  }, []);
  const toggleOutline = useCallback(() => {
    setOutlineOpen((open) => {
      const next = !open;
      try {
        browserStorage.writeRaw("local", OUTLINE_STORAGE_KEY, next ? "1" : "0");
      } catch {
        // Preference is best-effort; the session still honours the toggle.
      }
      return next;
    });
  }, []);
  const isLearnClassroomStage =
    activePane === "classroom" &&
    sessionMode === "study" &&
    learningStage === "learn";
  const effectiveOutlineOpen = isLearnClassroomStage
    ? (learnOutlineUserToggled ?? false)
    : outlineOpen;
  const handleToggleOutline = useCallback(() => {
    if (isLearnClassroomStage) {
      setLearnOutlineOverride((prev) => {
        const current = prev?.pathId === pathId ? prev.open : false;
        return { pathId, open: !current };
      });
      return;
    }
    toggleOutline();
  }, [isLearnClassroomStage, pathId, toggleOutline]);

  // A Mastery hand-off may have written the opening line before sending
  // the learner here. Consumed once, so a refresh does not retype it — but
  // held until the composer exists: on the first render this screen is still
  // waiting on the topic and has nothing to type into.
  useEffect(() => {
    const pending = consumePendingPrompt("mastery_path");
    if (pending) setPendingPrompt(pending);
  }, []);

  const isFoldableStemStudy = Boolean(
    topic &&
      (topic as StemAwareTopic).atlas_subject_id &&
      sessionMode === "study" &&
      Boolean(stepScaffoldSession),
  );
  const composerVisible = !isFoldableStemStudy || composerExpanded;

  const prevHasMessagesRef = useRef(false);
  const prevStreamingRef = useRef(false);
  useEffect(() => {
    const messagesRose = !prevHasMessagesRef.current && hasMessages;
    const streamingRose = !prevStreamingRef.current && state.isStreaming;
    prevHasMessagesRef.current = hasMessages;
    prevStreamingRef.current = state.isStreaming;
    if (messagesRose || streamingRose) {
      setComposerExpanded(true);
    }
  }, [hasMessages, state.isStreaming]);

  useEffect(() => {
    if (!isFoldableStemStudy || activePane !== "classroom" || composerVisible) {
      return;
    }
    if (pacingOpen || showPlacementDialog || showSaveModal || Boolean(drawerEntry)) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented || isImeComposing(event)) return;
      if (isTopLayerOverlayActive(event.target)) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key !== "/") return;
      const target = event.target as HTMLElement | null;
      if (target) {
        const tag = target.tagName;
        if (
          tag === "INPUT" ||
          tag === "TEXTAREA" ||
          tag === "SELECT" ||
          target.isContentEditable
        ) {
          return;
        }
      }
      event.preventDefault();
      pendingFocusComposerRef.current = true;
      setComposerExpanded(true);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    activePane,
    composerVisible,
    drawerEntry,
    isFoldableStemStudy,
    pacingOpen,
    showPlacementDialog,
    showSaveModal,
  ]);

  useEffect(() => {
    const onAltSlash = (event: KeyboardEvent) => {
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

  const handleComposerReady = useCallback(() => {
    setComposerReadyTick((tick) => tick + 1);
  }, []);

  useEffect(() => {
    if (pendingPrompt && isFoldableStemStudy && !composerExpanded) {
      setComposerExpanded(true);
      return;
    }
    if (!composerVisible) return;
    if (pendingPrompt && prefillInputRef.current) {
      prefillInputRef.current(pendingPrompt);
      setPendingPrompt(null);
    }
    if (pendingFocusComposerRef.current && focusComposerRef.current) {
      pendingFocusComposerRef.current = false;
      if (isFoldableStemStudy && !hasMessages) {
        // Only on explicit expansion. Reveal the last choice without moving
        // the prompt above this scrollport, or disturbing a reader below it.
        const root = messagesContainerRef.current;
        const step = root?.querySelector("[data-active-step]");
        const choices = step?.querySelector('[role="radiogroup"]');
        if (root && step && choices) {
          const view = root.getBoundingClientRect();
          const overflow = choices.getBoundingClientRect().bottom - view.bottom + 12;
          const room = step.getBoundingClientRect().top - view.top - 12;
          if (overflow > 0 && room > 0) root.scrollTop += Math.min(overflow, room);
        }
      }
      focusComposerRef.current();
    }
    if (pendingOpenTextbookRef.current && openTextbookRef.current) {
      pendingOpenTextbookRef.current = false;
      openTextbookRef.current();
    }
  }, [
    composerExpanded,
    composerReadyTick,
    composerVisible,
    hasMessages,
    isFoldableStemStudy,
    messagesContainerRef,
    pendingPrompt,
    sessionError,
    sessionLoading,
    topic,
  ]);

  const pointById = useMemo(() => {
    const map = new Map<string, MapKnowledgePoint>();
    for (const mod of normalizedTopic?.map?.modules ?? []) {
      for (const kp of mod.knowledge_points ?? []) {
        if (kp.id) map.set(kp.id, kp);
      }
    }
    return map;
  }, [normalizedTopic]);

  const sessionMatchesPath = Boolean(
    stepScaffoldSession && stepScaffoldSession.path_id === pathId,
  );
  // The course tree includes optional topics that map_summary omits from
  // the scheduled path. Validate an explicit lesson against the full outline
  // before mounting a board. Never substitute the next scheduled topic.
  const lectureSubject = (topic as StemAwareTopic | null)?.atlas_subject_id;
  const lectureWorkspace = topic?.content_workspace_id || state.workspaceId || undefined;
  const previewId =
    topic?.path_id === pathId && lectureSubject && learningStage === "learn" &&
    selectedKcId && selectedKcId === initialKcId && !pointById.has(selectedKcId)
      ? selectedKcId
      : null;
  const previewKey = previewId
    ? JSON.stringify([lectureWorkspace, pathId, lectureSubject, previewId])
    : "";
  const [preview, setPreview] = useState<{ key: string; name: string } | null>(null);
  useEffect(() => {
    if (!previewId || !lectureSubject) return;
    const controller = new AbortController();
    void fetchStemSubjectOutline(lectureSubject, {
      pathId,
      includeUnits: true,
      workspaceId: lectureWorkspace,
      signal: controller.signal,
    }).then((outline) => {
      if (controller.signal.aborted) return;
      const point = outline.subject_id === lectureSubject
        ? outline.units.flatMap((unit) => unit.topics)
            .flatMap((node) => node.sub_kcs)
            .find((item) => item.sub_kc_id === previewId)
        : undefined;
      setPreview({ key: previewKey, name: point?.name_zh || "" });
    }).catch(() => {
      if (!controller.signal.aborted) setPreview({ key: previewKey, name: "" });
    });
    return () => controller.abort();
  }, [lectureSubject, lectureWorkspace, pathId, previewId, previewKey]);

  const validSelectedKcId =
    selectedKcId && (previewId || pointById.size === 0 || pointById.has(selectedKcId))
      ? selectedKcId
      : null;
  const activeKcId =
    validSelectedKcId ||
    (sessionMatchesPath ? stepScaffoldSession?.atlas_kc_id : null) ||
    (normalizedTopic ? currentWaypoint(normalizedTopic, "", t).id : "");

  const unmetPrerequisites = useMemo(() => {
    if (!activeKcId) return [];
    const activeKp = pointById.get(activeKcId);
    if (!activeKp?.prerequisite_ids?.length) return [];
    return activeKp.prerequisite_ids
      .map((id) => pointById.get(id))
      .filter(
        (kp): kp is MapKnowledgePoint =>
          Boolean(kp && kp.status !== "mastered"),
      );
  }, [activeKcId, pointById]);

  const nextRecommendedPoint = useMemo(() => {
    const modules = topic?.map?.modules ?? [];
    const flat: Array<{ point: MapKnowledgePoint; module: MapModule }> = [];
    for (const mod of modules) {
      for (const kp of mod.knowledge_points ?? []) {
        flat.push({ point: kp, module: mod });
      }
    }
    if (flat.length === 0) return null;
    const curIdx = flat.findIndex((item) => item.point.id === activeKcId);
    const currentModId = curIdx >= 0 ? flat[curIdx].module.id : "";
    for (let i = curIdx + 1; i < flat.length; i += 1) {
      const cand = flat[i];
      if (cand.point.status !== "mastered" && cand.point.id !== activeKcId) {
        return {
          id: cand.point.id,
          name: cand.point.name,
          moduleName: cand.module.name,
          isNextModule: Boolean(currentModId && cand.module.id !== currentModId),
        };
      }
    }
    for (let i = 0; i < Math.max(0, curIdx); i += 1) {
      const cand = flat[i];
      if (cand.point.status !== "mastered" && cand.point.id !== activeKcId) {
        return {
          id: cand.point.id,
          name: cand.point.name,
          moduleName: cand.module.name,
          isNextModule: Boolean(currentModId && cand.module.id !== currentModId),
        };
      }
    }
    return null;
  }, [activeKcId, topic]);

  // A question worth asking here, written by the task model. Fetched when the
  // turn settles rather than as it streams: what is worth asking next depends
  // on what the tutor just finished saying. The composer is fully usable
  // meanwhile — this only ever replaces a placeholder, so a slow or failed
  // call costs nothing but the offer.
  const inPractice = sessionMode === "study" && learningStage === "practice" && !!lectureSubject;
  const [askHint, setAskHint] = useState("");
  useEffect(() => {
    if (inPractice || state.isStreaming || sessionLoading || sessionError) return;
    let cancelled = false;
    void fetchMasteryAskHint(
      pathId,
      state.sessionId ?? "",
      undefined,
      topic?.content_workspace_id || undefined,
    )
      .then((hint) => {
        if (!cancelled) setAskHint(hint);
      })
      .catch(() => {
        // Keep whatever is showing; the static placeholder is a fine floor.
      });
    return () => {
      cancelled = true;
    };
  }, [
    inPractice,
    pathId,
    sessionError,
    sessionLoading,
    state.isStreaming,
    state.messages.length,
    state.sessionId,
    topic?.content_workspace_id,
  ]);

  const atlasSubjectId = (topic as StemAwareTopic | undefined)?.atlas_subject_id ?? "";
  const normalizedAtlasSubjectId = atlasSubjectId.trim();
  const subjectSyncWorkspaceId =
    topic?.content_workspace_id || state.workspaceId || undefined;
  useEffect(() => {
    if (!normalizedAtlasSubjectId || normalizedAtlasSubjectId === "general") return;
    setSubjectFocusScope(normalizedAtlasSubjectId, {
      workspaceId: subjectSyncWorkspaceId,
    });
  }, [normalizedAtlasSubjectId, subjectSyncWorkspaceId]);
  useEffect(() => {
    if (!pathId || !normalizedAtlasSubjectId || sessionLoading || sessionError) {
      return;
    }
    let cancelled = false;
    void fetchTopicKnowledgeMap(
      pathId,
      topic?.content_workspace_id || state.workspaceId || undefined,
    )
      .then((km) => {
        if (cancelled) return;
        const summary = km?.state_summary;
        if (!summary) return;
        const total =
          summary.verified +
          summary.learning +
          summary.review_due +
          summary.unseen;
        if (total > 0) {
          setKnowledgeMapCountsState({
            pathId,
            verified: summary.verified,
            total,
          });
        }
      })
      .catch(() => {
        // Catalog fallback keeps the topbar KC total accurate if map fetch fails.
      });
    return () => {
      cancelled = true;
    };
  }, [
    normalizedAtlasSubjectId,
    pathId,
    sessionError,
    sessionLoading,
    state.workspaceId,
    topic?.content_workspace_id,
    topic?.map?.counts?.mastered,
  ]);
  const isUniversityMathSubject =
    atlasSubjectId === "u_calc" ||
    atlasSubjectId === "u_linalg" ||
    atlasSubjectId === "u_prob";
  useEffect(() => {
    if (!pathId || !isUniversityMathSubject || sessionLoading || sessionError) {
      return;
    }
    let cancelled = false;
    void fetchWeeklyPacingPlan(
      pathId,
      topic?.content_workspace_id || state.workspaceId || undefined,
    )
      .then((next) => {
        if (!cancelled) {
          setPacingPlanState({ pathId, plan: next });
        }
      })
      .catch(() => {
        // Drawer still allows manual retry if initial background load fails.
      });
    return () => {
      cancelled = true;
    };
  }, [
    isUniversityMathSubject,
    pathId,
    sessionError,
    sessionLoading,
    state.workspaceId,
    topic?.content_workspace_id,
  ]);

  // A point crossing into "mastered" is the one real payoff this screen
  // offers, and the backend does not emit a "just mastered" event to key
  // off — every mastery write lands as the same generic revision bump.
  // Diffing status transitions on each refetch catches it regardless of
  // *why* the map changed: the tutor's grade tool, a learner's own
  // override, a stale poll finally catching up.
  const priorPointStatusRef = useRef<Map<string, string> | null>(null);
  const celebrationCounterRef = useRef(0);
  const [celebration, setCelebration] = useState<{
    key: number;
    pointId: string;
  } | null>(null);
  useEffect(() => {
    if (!topic) return;
    const nextStatus = new Map<string, string>();
    for (const region of topic.map.modules) {
      for (const point of region.knowledge_points) {
        nextStatus.set(point.id, point.status);
      }
    }
    const priorStatus = priorPointStatusRef.current;
    priorPointStatusRef.current = nextStatus;
    if (!priorStatus) return;
    for (const region of topic.map.modules) {
      for (const point of region.knowledge_points) {
        const before = priorStatus.get(point.id);
        if (before && before !== "mastered" && point.status === "mastered") {
          celebrationCounterRef.current += 1;
          setCelebration({
            key: celebrationCounterRef.current,
            pointId: point.id,
          });
          return;
        }
      }
    }
  }, [topic]);

  useEffect(() => {
    if (!celebration) return;
    const timer = window.setTimeout(() => setCelebration(null), 3000);
    return () => window.clearTimeout(timer);
  }, [celebration]);

  const submit = useCallback(
    (value: string) => {
      const content = value.trim();
      if (!content || state.isStreaming || sessionLoading || sessionError)
        return false;
      sendMessage(content);
      return true;
    },
    [sendMessage, sessionError, sessionLoading, state.isStreaming],
  );

  // Answering a question card starts the next turn: posing the question ended
  // the one that asked. Gated exactly like the composer, because a path admits
  // one live turn at a time — submitting into a running one is refused by the
  // backend, and returning ``false`` here reopens the card instead of showing
  // the learner that refusal.
  const answerMasteryQuestion = useCallback(
    (answer: { questionId: string; text: string; answers?: Array<{ questionId: string; text: string }> }) => {
      const text = answer.text.trim();
      if (!text || state.isStreaming || sessionLoading || sessionError) {
        return false;
      }
      sendMessage(text, undefined, undefined, undefined, undefined, {
        masteryAnswer: {
          question_id: answer.questionId,
          text,
          ...(answer.answers ? { answers: Object.fromEntries(answer.answers.map((item) => [item.questionId, item.text])) } : {}),
        },
      });
      shouldAutoScrollRef.current = true;
      return true;
    },
    [
      sendMessage,
      sessionError,
      sessionLoading,
      shouldAutoScrollRef,
      state.isStreaming,
    ],
  );

  // Declining a question is a turn too: the engine holds one open question per
  // path, so a question left open is the one the tutor poses again next round.
  const skipMasteryQuestion = useCallback(
    (questionId: string) => {
      if (!questionId || state.isStreaming || sessionLoading || sessionError) {
        return false;
      }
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
    [
      sendMessage,
      sessionError,
      sessionLoading,
      shouldAutoScrollRef,
      state.isStreaming,
      t,
    ],
  );

  const startFromPrompt = useCallback(
    (prompt: string) => {
      if (workspaceActionNeedsConfiguration(state.activeCapability)) {
        if (prefillInputRef.current) {
          prefillInputRef.current(prompt);
        } else {
          pendingFocusComposerRef.current = true;
          setPendingPrompt(prompt);
          setComposerExpanded(true);
        }
        return;
      }
      submit(prompt);
    },
    [state.activeCapability, submit],
  );

  useMasteryOpening({
    pathId,
    topicReady: Boolean(topic),
    hasMessages,
    sessionLoading,
    sessionError,
    sessionMode,
    isStreaming: state.isStreaming,
    submit,
  });

  // The learner pressing one of the three modes above the transcript. The same
  // move the tutor makes with ``mastery_mode``, through the same admission
  // rule — so a refusal reads the same whoever asked for it.
  const [modeBusy, setModeBusy] = useState(false);
  const changeMode = useCallback(
    (next: MasteryMode) => {
      const sessionId = state.sessionId;
      if (!sessionId) {
        // Nothing has been said yet, so there is no conversation to record it
        // on. Keeping it locally is enough: the first turn carries it.
        setMasterySessionMode(next);
        return;
      }
      setModeBusy(true);
      void setMasterySessionMode_api(
        pathId,
        sessionId,
        next,
        topic?.content_workspace_id || undefined,
      )
        .then(() => setMasterySessionMode(next))
        .catch((reason: unknown) => {
          notify(
            reason instanceof Error
              ? reason.message
              : t("The mode could not be changed"),
            { tone: "error" },
          );
        })
        .finally(() => setModeBusy(false));
    },
    [pathId, setMasterySessionMode, state.sessionId, t, topic?.content_workspace_id],
  );

  const copyAssistantMessage = useCallback(
    (content: string) => copyText(content),
    [],
  );

  const handleMessagesSelection = useCallback(() => {
    const container = messagesContainerRef.current;
    const selection = window.getSelection();
    if (!container || !selection || selection.isCollapsed || !selection.rangeCount) {
      setSelectedPassage(null);
      return;
    }
    const range = selection.getRangeAt(0);
    if (!container.contains(range.commonAncestorContainer)) {
      setSelectedPassage(null);
      return;
    }
    const text = textFromDomSelection(selection);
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
      rects.length > 0 ? rects[rects.length - 1] : range.getBoundingClientRect();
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

  const addSelectedPassageToChat = useCallback(() => {
    if (selectedPassage) {
      const quoted = `> ${selectedPassage.text}\n\n`;
      if (prefillInputRef.current) {
        prefillInputRef.current(quoted);
      } else {
        pendingFocusComposerRef.current = true;
        setPendingPrompt(quoted);
        setComposerExpanded(true);
      }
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

  const openSideQuest = useCallback(() => {
    viewerPanelRef.current?.openSideChatTab();
  }, []);

  const locationInBar = usePageBarOffers("instance");

  if ((!topic && !topicError) || (previewId && preview?.key !== previewKey)) {
    return (
      <div className="mastery-shell flex h-full items-center justify-center text-[var(--muted-foreground)]">
        <Loader2 className="h-5 w-5 animate-spin" />
      </div>
    );
  }

  if (!topic || (previewId && !preview?.name)) {
    return (
      <div className="mastery-shell flex h-full flex-col items-center justify-center px-6 text-center">
        <MapIcon className="h-10 w-10 text-[var(--muted-foreground)] opacity-40" />
        <h1 className="mt-4 text-lg font-semibold">
          {previewId ? t("learning.lessonMissing") : t("This learning map could not be found")}
        </h1>
        <p className="mt-2 text-sm text-[var(--muted-foreground)]">
          {topicError}
        </p>
        <Link
          href={scopedUrl(MASTERY_HOME)}
          className="mt-5 text-sm font-medium text-[var(--primary)] hover:underline"
        >
          {t("Back to topics")}
        </Link>
      </div>
    );
  }

  const displayTopic = normalizedTopic ?? topic;
  const displayName = topicDisplayName(displayTopic, t);
  const stemTopic = displayTopic as StemAwareTopic;
  const activeDetour =
    stemTopic.detour_stack && stemTopic.detour_stack.length > 0
      ? stemTopic.detour_stack[stemTopic.detour_stack.length - 1]
      : null;
  const isDetourActive =
    Boolean(activeDetour) || stemTopic.next.action === "detour_patch";
  const detourTargetName =
    activeDetour?.target_name_zh || stemTopic.next.knowledge_point_name;
  const detourDepth =
    activeDetour?.depth ?? stemTopic.next.detour_depth ?? 1;
  const detourReason =
    stemTopic.next.detour_reason || stemTopic.next.reason;
  const isStemSubject = Boolean(stemTopic.atlas_subject_id);
  const needsStemPlacement = isStemSubject && !stemTopic.placement_completed;
  const latestScratchpadAudit = extractLatestScratchpadStepAudit(state.messages);
  const waypoint = currentWaypoint(displayTopic, displayName, t);
  const subjectCatalogMeta = findStemAtlasSubject(stemTopic.atlas_subject_id);
  const kmCounts =
    knowledgeMapCountsState?.pathId === pathId ? knowledgeMapCountsState : null;
  const hasKaoyanPruning = Boolean(pacingPlan?.kaoyan_pruned_kc_ids?.length);
  const completed = kmCounts
    ? kmCounts.verified
    : displayTopic.map.counts.mastered;
  const total = kmCounts
    ? kmCounts.total
    : !hasKaoyanPruning && subjectCatalogMeta?.kcCount
      ? Math.max(displayTopic.map.counts.total, subjectCatalogMeta.kcCount)
      : displayTopic.map.counts.total;
  const uiLang: "zh" | "en" = String(i18n?.language ?? "zh")
    .toLowerCase()
    .startsWith("en")
    ? "en"
    : "zh";
  const cockpitSubjectLabel = subjectCatalogMeta
    ? uiLang === "zh"
      ? subjectCatalogMeta.nameZh
      : subjectCatalogMeta.nameEn
    : displayName;
  const effectiveWorkspaceId =
    topic.content_workspace_id || state.workspaceId || undefined;
  const stepQuestion = inPractice && !stepScaffoldLoading && !stepScaffoldError
    ? scaffoldFollowup(stepScaffoldSession, pathId, activeKcId || "", uiLang, lastStepMistake)
    : undefined;
  const activePointName =
    (previewId && preview?.name) ||
    (uiLang === "zh" && stepQuestion && stepScaffoldSession?.kc_name_zh) ||
    (activeKcId && kcLabelMap[activeKcId]) ||
    (sessionMatchesPath && stepScaffoldSession?.atlas_kc_id === activeKcId
      ? stepScaffoldSession?.kc_name_zh
      : "") ||
    waypoint.name;
  const stemStudyStageActive =
    isStemSubject &&
    sessionMode === "study" &&
    (Boolean(stepScaffoldSession) || Boolean(activeKcId) || Boolean(waypoint.id) || Boolean(stepScaffoldError));
  const linkedTextbookName = (state.knowledgeBases ?? [])
    .map((id) => kbDisplayNames[id] || id)
    .filter(Boolean)
    .join("、");

  const handleLaunchStepScaffold = async (
    targetKcId?: string,
    mode: "L0" | "L1" | "L2" = "L1",
  ) => {
    const atlasKcId = targetKcId || activeKcId || waypoint.id;
    if (!atlasKcId) return;
    const seq = ++launchSeqRef.current;
    launchAbortRef.current?.abort();
    const controller = new AbortController();
    launchAbortRef.current = controller;

    setSelectedKcId(atlasKcId);
    syncStudyUrl(atlasKcId, learningStage);
    setDismissedPrereqKcId(null);
    setStepScaffoldSession((prev) =>
      prev && prev.atlas_kc_id === atlasKcId ? prev : null,
    );
    setStepScaffoldLoading(true);
    setStepScaffoldError(null);
    try {
      const nextSession = await startStepScaffoldSession(
        pathId,
        {
          atlas_kc_id: atlasKcId,
          mode,
          language: uiLang,
        },
        effectiveWorkspaceId,
      );
      if (seq !== launchSeqRef.current || controller.signal.aborted) {
        return;
      }
      if (!nextSession || !nextSession.session_id) {
        setStepScaffoldError(
          t("masteryStudy.directorRetryError", {
            defaultValue: "Failed to load practice session. Please retry.",
          }),
        );
        return;
      }
      if (nextSession.atlas_kc_id && nextSession.atlas_kc_id !== atlasKcId) {
        return;
      }
      stepScaffoldSessionRef.current = nextSession;
      setStepScaffoldSession(nextSession);
    } catch (err) {
      if (seq !== launchSeqRef.current || controller.signal.aborted) {
        return;
      }
      setStepScaffoldError(
        err instanceof Error ? err.message : t("phase1_ui.stepCard.loadError"),
      );
    } finally {
      if (seq === launchSeqRef.current) {
        setStepScaffoldLoading(false);
      }
    }
  };

  const handleCockpitPaneChange = (nextPane: CockpitPane) => {
    setActivePane(nextPane);
    if (nextPane === "today" && !todaySummary && !todayLoading) {
      setTodayLoading(true);
      void getScopedPracticeSummary(
        stemTopic.atlas_subject_id
          ? { subject_id: stemTopic.atlas_subject_id }
          : {},
        effectiveWorkspaceId || "*",
      )
        .then((res) => setTodaySummary(res))
        .catch(() => {})
        .finally(() => setTodayLoading(false));
    }
  };

  const handleStartTodayRound = async () => {
    if (todayLoading) return;
    setTodayLoading(true);
    try {
      const prepared = await prepareScopedDailySession(
        {
          ...(stemTopic.atlas_subject_id
            ? { subject_id: stemTopic.atlas_subject_id }
            : {}),
          mode: "daily",
          language: uiLang,
        },
        effectiveWorkspaceId || "*",
      );
      if (prepared.questions?.length) {
        setTodayIds(null);
        setTodayQuestions(
          prepared.questions.map((row) => ({
            id: row.entry.id,
            content_workspace_id: row.content_workspace_id,
            content_workspace_name: row.content_workspace_name,
          })),
        );
      }
    } catch {
      // Leave summary visible so learner can retry.
    } finally {
      setTodayLoading(false);
    }
  };

  const handleStartTargetedPractice = async (params: {
    subjectId?: string;
    moduleId?: string;
    kcId?: string;
    misconceptionCode?: string;
  }) => {
    if (todayLoading) return;
    setTodayLoading(true);
    try {
      const targetSubject = params.subjectId || stemTopic.atlas_subject_id || "";
      const prepared = await prepareScopedDailySession(
        {
          ...(targetSubject ? { subject_id: targetSubject } : {}),
          ...(params.moduleId ? { module_id: params.moduleId } : {}),
          ...(params.kcId ? { kc_id: params.kcId } : {}),
          ...(params.misconceptionCode
            ? { misconception_code: params.misconceptionCode }
            : {}),
          mode: "targeted",
          allow_manual_review_override: true,
          language: uiLang,
        },
        effectiveWorkspaceId || "*",
      );
      if (prepared.questions?.length) {
        setTodayIds(null);
        setTodayQuestions(
          prepared.questions.map((row) => ({
            id: row.entry.id,
            content_workspace_id: row.content_workspace_id,
            content_workspace_name: row.content_workspace_name,
          })),
        );
        setActivePane("today");
        return;
      }

      // Fresh user or module without notebook entries yet: jump straight into
      // the matching module/KC in the Classroom Zen Practice arena so clicking
      // "练习该模块" always starts real targeted practice immediately.
      const modules = normalizedTopic?.map?.modules ?? [];
      let matchedKcId: string | undefined;
      if (params.kcId && pointById.has(params.kcId)) {
        matchedKcId = params.kcId;
      } else if (params.moduleId) {
        const modMatch = modules.find(
          (m) =>
            m.id === params.moduleId ||
            m.id.endsWith(`.${params.moduleId}`) ||
            m.knowledge_points.some(
              (kp) =>
                kp.id === params.moduleId ||
                kp.id.startsWith(`${params.moduleId}.`),
            ),
        );
        const firstUnmastered =
          modMatch?.knowledge_points.find((kp) => kp.status !== "mastered") ??
          modMatch?.knowledge_points[0];
        matchedKcId = firstUnmastered?.id;
      }
      if (matchedKcId) {
        setActivePane("classroom");
        setLearningStage("practice");
        void handleLaunchStepScaffold(matchedKcId);
        notify(
          t("reviewWorkbench.diagnosis.targetedFallbackToClassroom", {
            defaultValue: "该模块暂无错题待复习，已直接为你打开本章节闯关练习。",
          }),
          { tone: "info" },
        );
        return;
      }

      setActivePane("today");
      notify(
        t("reviewWorkbench.diagnosis.targetedEmptyHint", {
          defaultValue: "当前模块暂无待复习题目，可先完成 3 分钟摸底或进入课程学习。",
        }),
        { tone: "info" },
      );
    } catch {
      setActivePane("today");
    } finally {
      setTodayLoading(false);
    }
  };

  const handleSwitchSubject = async (nextSubjectId: string) => {
    if (!nextSubjectId || nextSubjectId === stemTopic.atlas_subject_id || switchingSubject) {
      return;
    }
    setSwitchingSubject(true);
    try {
      const summary = (await commitStemPlacement(
        {
          path_id: "",
          subject_id: nextSubjectId,
          zero_base_fast_start: true,
          language: uiLang,
        },
        effectiveWorkspaceId,
      )) as StemPlacementSummary & { content_workspace_id?: string };
      if (summary.path_id) {
        const targetWsId =
          summary.content_workspace_id ?? effectiveWorkspaceId ?? activeWorkspaceId();
        setSubjectFocusScope(nextSubjectId, { workspaceId: targetWsId });
        const dest = `${MASTERY_HOME}/${encodeURIComponent(summary.path_id.trim())}`;
        if (targetWsId !== activeWorkspaceId()) {
          await selectWorkspace(targetWsId, dest);
        } else {
          router.push(scopedUrl(dest, targetWsId));
        }
      }
    } catch (err) {
      notify(
        err instanceof Error
          ? err.message
          : t("phase1_ui.cockpit.switchSubjectError"),
        { tone: "error" },
      );
    } finally {
      setSwitchingSubject(false);
    }
  };

  return (
    <div className="mastery-shell flex h-full min-h-0 flex-col overflow-hidden">
      {/* One line, not two: the topic and the waypoint the tutor is on read
          as a single "where am I" statement, and the ring + count are one
          unit rather than a ring on the left and its own number on the
          right saying the same thing twice. */}
      {/* 「精通之路 / the path / the waypoint」 and the session's controls go
          up into the page bar; without one this row keeps them, with its own
          way back to the path. */}
      <header className="dt-study-head flex h-[56px] shrink-0 items-center gap-1 bg-[var(--background)] px-3 sm:px-4">
        {locationInBar ? (
          <PageBarSlot name="instance">
            {isStemSubject ? (
              sessionMode === "study" && activePointName ? (
                <span className="dt-crumb-tail">
                  <InlineMathText text={activePointName} inlineDisplayMath />
                </span>
              ) : null
            ) : (
              <>
                <MasteryPathCrumb id={pathId} label={displayName} bare />
                {sessionMode === "study" ? (
                  <>
                    <span aria-hidden className="dt-crumb-sep">
                      /
                    </span>
                    <span className="dt-crumb-tail">
                      <InlineMathText text={waypoint.name} inlineDisplayMath />
                    </span>
                  </>
                ) : null}
              </>
            )}
          </PageBarSlot>
        ) : (
          <>
            <Tooltip label={t("Learning topics")} side="bottom">
              <Link
                href={masteryTopicRoute(pathId)}
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-[var(--muted-foreground)] transition-colors hover:bg-muted/60 hover:text-[var(--foreground)]"
                aria-label={t("Learning topics")}
              >
                <ArrowLeft className="h-4 w-4" />
              </Link>
            </Tooltip>

            {isStemSubject ? (
              <div className="ml-1.5 flex min-w-0 flex-1 items-baseline gap-2">
                <h1 className="min-w-0 truncate text-[14.5px] font-semibold tracking-[-0.01em] text-[var(--foreground)]">
                  <InlineMathText
                    text={activePointName || displayName}
                    inlineDisplayMath
                  />
                </h1>
              </div>
            ) : (
              <div className="ml-1.5 flex min-w-0 flex-1 items-baseline gap-2">
                <h1 className="shrink-0 truncate text-[14.5px] font-semibold tracking-[-0.01em] text-[var(--foreground)]">
                  <InlineMathText text={displayName} inlineDisplayMath />
                </h1>
                <span
                  aria-hidden="true"
                  className="hidden shrink-0 text-muted-foreground/40 sm:inline"
                >
                  /
                </span>
                {sessionMode === "study" ? (
                  <span className="hidden min-w-0 truncate text-[12.5px] text-[var(--muted-foreground)] sm:inline">
                    <InlineMathText text={waypoint.name} inlineDisplayMath />
                  </span>
                ) : null}
              </div>
            )}
          </>
        )}

        {/* All three modes, with the live one marked. The mode decides which
            tools the tutor may use, so it is the answer to "why can't it just
            fix that for me" — and that question can only be asked by someone
            who can see the other two exist. */}
        <PageBarSlot name="actions" className="contents">
        {!isStemSubject ? (
          <ModeSwitch
            mode={sessionMode}
            onSelect={changeMode}
            disabled={state.isStreaming || modeBusy || sessionLoading}
            className="hidden shrink-0 sm:flex"
          />
        ) : null}

        <div className="flex shrink-0 items-center gap-1.5 pl-2">
          <FeynmanTriggerButton testId="mastery-feynman-rubric-btn" compact detail={{ conceptTitle: activePointName || displayName, pathId, kcId: activeKcId || waypoint.id || undefined, workspaceId: effectiveWorkspaceId, entrySource: "mastery_kc", onPromoted: () => { void refreshTopic(); } }} />
          <Tooltip label={t("pedagogy.sideQuest.label")}>
            <button
              type="button"
              data-testid="mastery-side-quest-btn"
              onClick={openSideQuest}
              className="flex h-8 w-8 items-center justify-center rounded-lg text-[var(--muted-foreground)] transition-colors hover:bg-muted/60 hover:text-[var(--foreground)]"
              aria-label={t("pedagogy.sideQuest.label")}
            >
              <MessageCircle className="h-4 w-4" />
            </button>
          </Tooltip>
          <Tooltip label={t("Save to Notebook")}>
            <button
              type="button"
              onClick={() => setShowSaveModal(true)}
              disabled={!notebookSavePayload}
              className="flex h-8 w-8 items-center justify-center rounded-lg text-[var(--muted-foreground)] transition-colors hover:bg-muted/60 hover:text-[var(--foreground)] disabled:cursor-not-allowed disabled:opacity-40"
              aria-label={t("Save to Notebook")}
            >
              <BookmarkPlus className="h-4 w-4" />
            </button>
          </Tooltip>
          <button
            type="button"
            onClick={() => setViewerOpen((open) => !open)}
            className="flex h-8 w-8 items-center justify-center rounded-lg text-[var(--muted-foreground)] transition-colors hover:bg-muted/60 hover:text-[var(--foreground)]"
            aria-label={t("Activity")}
            aria-pressed={viewerOpen}
          >
            <PanelRight className="h-4 w-4" />
          </button>
          <ProgressRing
            value={total ? completed / total : 0}
            size={18}
            stroke={2}
            showLabel={false}
          />
          <span className="text-[12px] tabular-nums text-[var(--muted-foreground)]">
            {completed}/{total}
          </span>
        </div>
        </PageBarSlot>
      </header>

      <SubjectCockpitBar
        activePane={activePane}
        onPaneChange={handleCockpitPaneChange}
        currentSubjectId={stemTopic.atlas_subject_id}
        subjectLabel={cockpitSubjectLabel}
        kaoyanTrack={pacingPlan?.kaoyan_track}
        onOpenPacingDrawer={() => setPacingOpen(true)}
        onSwitchSubject={(nextSubjectId) => void handleSwitchSubject(nextSubjectId)}
        switchingSubject={switchingSubject}
        learningStage={learningStage}
        onLearningStageChange={(nextStage) => {
          if (nextStage === "learn") {
            setLearningStage("learn");
            syncStudyUrl(activeKcId || undefined, "learn");
            return;
          }
          setLearningStage("practice");
          const targetKc = activeKcId || waypoint.id;
          syncStudyUrl(targetKc || undefined, "practice");
          if (
            targetKc &&
            (!stepScaffoldSession ||
              stepScaffoldSession.atlas_kc_id !== targetKc)
          ) {
            void handleLaunchStepScaffold(targetKc, "L1");
          }
        }}
        showStageSwitch={
          sessionMode === "study" && (isStemSubject || Boolean(waypoint.id))
        }
      />

      {directorSessionId ? (
        <DirectorSessionBar
          pathId={pathId}
          directorSessionId={directorSessionId}
          directorItemId={activeDirectorItemId}
          workspaceId={effectiveWorkspaceId}
          onAdvanceToItem={(nextItem: DirectorItemPayload) => {
            setDirectorItemOverride({
              base: directorItemId,
              itemId: nextItem.item_id,
            });
            const nextStage = nextItem.stage === "learn" ? "learn" : "practice";
            setLearningStage(nextStage);
            setSelectedKcId(nextItem.kc_id);
            syncStudyUrl(nextItem.kc_id, nextStage);
            if (typeof window !== "undefined") {
              try {
                const url = new URL(window.location.href);
                url.searchParams.set("item", nextItem.item_id);
                window.history.replaceState(
                  window.history.state,
                  "",
                  `${url.pathname}${url.search}${url.hash}`,
                );
              } catch {
                /* ignore */
              }
            }
            if (nextStage === "practice" && nextItem.kc_id) {
              void handleLaunchStepScaffold(nextItem.kc_id, "L1");
            }
          }}
          onRecapReady={(recap) => {
            setDirectorRecap(recap);
            setDirectorRecapOpen(true);
          }}
        />
      ) : null}

      {activePane !== "classroom" ? (
        <div className="min-h-0 flex-1 overflow-y-auto bg-[var(--background)] px-4 py-6 sm:px-7">
          <div
            className={`mx-auto w-full ${activePane === "heatmap" ? "max-w-[1360px]" : "max-w-5xl"}`}
          >
            {activePane === "heatmap" ? (
              <div
                data-testid="cockpit-heatmap-workbench"
                className="space-y-3"
              >
                {!isUniversityMathSubject ? (
                  <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] px-4 py-2.5">
                    <div className="flex min-w-0 flex-1 items-center gap-2">
                      <Flame
                        size={15}
                        className="shrink-0 text-[var(--primary)]"
                        aria-hidden="true"
                      />
                      <span className="truncate text-[13px] font-medium text-[var(--foreground)]">
                        {heatmapPreviewSubjectId === "u_calc"
                          ? t("examHeatmap.workbench.previewBanner", {
                              defaultValue:
                                "Previewing built-in 15-paper University Calculus heatmap (your current course progress is untouched).",
                            })
                          : t("examHeatmap.workbench.customEmptyTitle", {
                              defaultValue:
                                "Upload Past Papers or Mock Exams for This Subject",
                            })}
                      </span>
                    </div>
                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                      <button
                        type="button"
                        data-testid="heatmap-upload-papers-btn"
                        onClick={() => setHeatmapSetManagerOpen(true)}
                        className="inline-flex h-8 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                      >
                        <Upload size={13} aria-hidden="true" />
                        <span>
                          {t("examHeatmap.workbench.uploadEntryBtn", {
                            defaultValue: "Upload Papers to Build Heatmap",
                          })}
                        </span>
                      </button>
                      <button
                        type="button"
                        data-testid="heatmap-preview-kaoyan-btn"
                        onClick={() =>
                          setHeatmapPreviewState((prev) => ({
                            pathId,
                            subjectId:
                              prev.pathId === pathId &&
                              prev.subjectId === "u_calc"
                                ? null
                                : "u_calc",
                          }))
                        }
                        className="inline-flex h-8 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                      >
                        <span>
                          {heatmapPreviewSubjectId === "u_calc"
                            ? t("examHeatmap.workbench.exitPreviewBtn", {
                                defaultValue: "Back to Current Subject",
                              })
                            : t("examHeatmap.workbench.previewKaoyanBtn", {
                                defaultValue:
                                  "Preview 15-Paper Grad Math Demo",
                              })}
                        </span>
                      </button>
                    </div>
                  </div>
                ) : null}

                <QuadrantRoiMatrix
                  subjectId={
                    heatmapPreviewSubjectId || stemTopic.atlas_subject_id || ""
                  }
                  workspaceId={effectiveWorkspaceId}
                  selectedSetId={heatmapSelectedSetId}
                  refreshToken={heatmapRefreshToken}
                  hideToolbarUpload={!isUniversityMathSubject}
                  onOpenSetManager={() => setHeatmapSetManagerOpen(true)}
                  onOpenM0={() => setHeatmapM0Open(true)}
                  onStartTargeted={(params) =>
                    void handleStartTargetedPractice(params)
                  }
                />
              </div>
            ) : activePane === "diagnosis" ? (
              stemTopic.atlas_subject_id ? (
                <ReviewSubjectDiagnosisPanel
                  key={`${stemTopic.atlas_subject_id}:${diagnosisRefreshNonce}`}
                  subjectId={stemTopic.atlas_subject_id}
                  workspaceId={effectiveWorkspaceId || "*"}
                  overview={null}
                  onStartTargeted={(params) =>
                    void handleStartTargetedPractice(params)
                  }
                  onInspectEntry={(entryId, ws) =>
                    setDrawerEntry({ entryId, workspaceId: ws })
                  }
                  onOpenExport={() =>
                    router.push(
                      scopedUrl("/learning/practice?tab=diagnosis", effectiveWorkspaceId),
                    )
                  }
                  onLaunchPlacement={() => setShowPlacementDialog(true)}
                />
              ) : (
                <p className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-6 text-center text-[13px] text-[var(--muted-foreground)]">
                  {t("phase1_ui.cockpit.diagnosisEmptySubject")}
                </p>
              )
            ) : activePane === "today" ? (
              todayQuestions || todayIds ? (
                <div className="space-y-4">
                  <button
                    type="button"
                    onClick={() => {
                      setTodayQuestions(null);
                      setTodayIds(null);
                    }}
                    className="inline-flex min-h-[44px] items-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3 text-[13px] font-medium text-[var(--foreground)]"
                  >
                    {t("phase1_ui.cockpit.todayCloseBtn")}
                  </button>
                  <PracticeSession
                    questions={todayQuestions ?? undefined}
                    ids={todayIds ?? undefined}
                    onClose={() => {
                      setTodayQuestions(null);
                      setTodayIds(null);
                    }}
                  />
                </div>
              ) : (
                <section
                  data-testid="cockpit-today-pane"
                  className="space-y-4 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-6"
                >
                  <h2 className="text-[16px] font-semibold text-[var(--foreground)]">
                    {t("phase1_ui.cockpit.todayTitle")}
                  </h2>
                  {todayLoading ? (
                    <p className="text-[13px] text-[var(--muted-foreground)]">
                      {t("Loading…")}
                    </p>
                  ) : todaySummary ? (
                    <p className="text-[14px] tabular-nums text-[var(--foreground-secondary)]">
                      {t("phase1_ui.cockpit.todayDueSummary", {
                        due: todaySummary.due ?? 0,
                        newCount: todaySummary.new_available ?? 0,
                      })}
                    </p>
                  ) : (
                    <p className="text-[13px] text-[var(--muted-foreground)]">
                      {t("phase1_ui.cockpit.todayEmpty")}
                    </p>
                  )}
                  <button
                    type="button"
                    data-testid="cockpit-today-start-btn"
                    disabled={todayLoading}
                    onClick={() => void handleStartTodayRound()}
                    className="inline-flex min-h-[44px] items-center gap-2 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 text-[13px] font-semibold text-[var(--primary-foreground)] disabled:opacity-50"
                  >
                    <span>{t("phase1_ui.cockpit.todayStartBtn")}</span>
                    <ArrowRight size={14} aria-hidden="true" />
                  </button>
                </section>
              )
            ) : (
              <PracticeHistoryTimeline
                scope={{
                  ...EMPTY_REVIEW_SCOPE,
                  tab: "history",
                  subjectId: stemTopic.atlas_subject_id || "",
                  workspace: effectiveWorkspaceId || "*",
                }}
                onOpenEntry={(entryId, ws) =>
                  setDrawerEntry({ entryId, workspaceId: ws })
                }
                onRetryMistakes={(ids) => {
                  setTodayQuestions(null);
                  setTodayIds(ids);
                  setActivePane("today");
                }}
              />
            )}
          </div>
        </div>
      ) : (
      <div className="flex min-h-0 flex-1">
        <aside
          className={`hidden shrink-0 overflow-y-auto transition-[width] duration-200 xl:block ${
            effectiveOutlineOpen ? "w-[252px] px-5 py-5" : "w-9"
          }`}
        >
          <StudyOutline
            topic={displayTopic}
            bookId={pathId}
            currentPointId={waypoint.id}
            activePointId={activeKcId}
            justMasteredId={celebration?.pointId ?? null}
            prunedKcIds={pacingPlan?.kaoyan_pruned_kc_ids}
            masteredOverride={completed}
            totalOverride={total}
            collapsed={!effectiveOutlineOpen}
            onToggleCollapsed={handleToggleOutline}
            onTopicRefresh={refreshTopic}
            onSelectPoint={(point) => {
              setSelectedKcId(point.id);
              syncStudyUrl(point.id, learningStage);
              if (learningStage === "learn") {
                launchSeqRef.current += 1;
                launchAbortRef.current?.abort();
                launchAbortRef.current = null;
                setStepScaffoldLoading(false);
                if (stepScaffoldSession && stepScaffoldSession.atlas_kc_id !== point.id) {
                  setStepScaffoldSession(null);
                }
              } else {
                void handleLaunchStepScaffold(point.id, "L1");
              }
            }}
          />
        </aside>

        <section className="flex min-w-0 flex-1 flex-col bg-[var(--background)]">
          {sessionMode === "study" &&
          learningStage === "learn" &&
          (activeKcId || waypoint.id) ? (
            <div className="flex min-h-0 flex-1 flex-col overflow-hidden px-2 py-1">
              <WhiteboardLectureStage
                outlineOpen={effectiveOutlineOpen}
                onFocusBoard={() => setLearnOutlineOverride({ pathId, open: false })}
                key={JSON.stringify([effectiveWorkspaceId, pathId, activeKcId || waypoint.id])}
                pathId={pathId}
                kpId={activeKcId || waypoint.id}
                kpTitle={activePointName || displayName}
                subjectId={stemTopic.atlas_subject_id}
                language={uiLang}
                workspaceId={effectiveWorkspaceId}
                onEnterPractice={() => {
                  setLearningStage("practice");
                  const targetKc = activeKcId || waypoint.id;
                  syncStudyUrl(targetKc || undefined, "practice");
                  if (
                    targetKc &&
                    (!stepScaffoldSession ||
                      stepScaffoldSession.atlas_kc_id !== targetKc)
                  ) {
                    void handleLaunchStepScaffold(targetKc, "L1");
                  }
                }}
              />
            </div>
          ) : (
          <>
          <div className="relative min-h-0 flex-1">
            <div
              ref={messagesContainerRef}
              onMouseUp={handleMessagesSelection}
              onKeyUp={handleMessagesSelection}
              // Opts this scrollport into the global `overflow-anchor: none`
              // rule; without it the browser's own scroll anchoring fights
              // the pin every time a code block or KaTeX span reflows.
              data-chat-scroll-root="true"
              onScroll={() => {
                const container = messagesContainerRef.current;
                if (!container) return;
                const distanceFromBottom =
                  container.scrollHeight -
                  container.scrollTop -
                  container.clientHeight;
                // Arm-only while streaming: position alone should never
                // RELEASE the pin mid-turn (a gesture already does that,
                // unconditionally, inside the hook) — only ever confirm the
                // user scrolled back down to resume following.
                if (distanceFromBottom < 80) {
                  shouldAutoScrollRef.current = true;
                } else if (!state.isStreaming) {
                  handleMessagesScroll();
                }
              }}
              className="h-full overflow-y-auto [scrollbar-gutter:stable]"
            >
              <div
                data-chat-column="true"
                className="mx-auto w-full max-w-[780px] px-4 pb-12 pt-6 sm:px-7"
              >
                {/* What this sitting is not. It stays visible for the whole
                    conversation rather than only on the empty state: the
                    question "have we started learning yet?" is asked by
                    someone scrolled halfway down, not by someone looking at a
                    blank screen. */}
                {MODE_PRESENTATION[sessionMode].noteKey && (
                  <p className="mb-6 rounded-xl bg-muted/40 px-3.5 py-2.5 text-[12px] leading-5 text-[var(--muted-foreground)]">
                    {t(MODE_PRESENTATION[sessionMode].noteKey)}
                  </p>
                )}
                {isDetourActive && detourTargetName ? (
                  <DetourPatchBanner
                    pathId={pathId}
                    targetName={detourTargetName}
                    depth={detourDepth}
                    reason={detourReason}
                    workspaceId={state.workspaceId ?? undefined}
                    onPopped={refreshTopic}
                  />
                ) : null}
                {isStemSubject && sessionMode === "study" ? (
                  <div className="mb-6 space-y-3">
                    {unmetPrerequisites.length > 0 &&
                    dismissedPrereqKcId !== activeKcId ? (
                      <div
                        role="status"
                        data-testid="stem-prereq-callout"
                        className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--dt-radius-lg)] border border-[var(--warning)] bg-[var(--warning-surface)] px-3.5 py-2 text-[13px] text-[var(--warning-foreground)]"
                      >
                        <div className="min-w-0 flex-1 leading-5">
                          <span>{t("phase3_ui.prereqCallout.prefix")}</span>
                          <span className="font-semibold">
                            <InlineMathText
                              text={unmetPrerequisites[0].name}
                              inlineDisplayMath
                            />
                          </span>
                          {unmetPrerequisites.length > 1 ? (
                            <span>
                              {t("phase3_ui.prereqCallout.moreCount", {
                                count: unmetPrerequisites.length - 1,
                              })}
                            </span>
                          ) : null}
                          <span>{t("phase3_ui.prereqCallout.suffix")}</span>
                        </div>
                        <div className="flex shrink-0 items-center gap-1.5">
                          <button
                            type="button"
                            data-testid="stem-prereq-jump-btn"
                            onClick={() =>
                              void handleLaunchStepScaffold(
                                unmetPrerequisites[0].id,
                                "L1",
                              )
                            }
                            className="inline-flex min-h-[44px] items-center rounded-[var(--dt-radius-md)] border border-[var(--warning)] bg-[var(--card)] px-3 text-[12.5px] font-semibold text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                          >
                            {t("phase3_ui.prereqCallout.jumpBtn")}
                          </button>
                          <button
                            type="button"
                            data-testid="stem-prereq-dismiss-btn"
                            aria-label={t(
                              "phase3_ui.prereqCallout.dismissAria",
                            )}
                            onClick={() => setDismissedPrereqKcId(activeKcId)}
                            className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-[var(--dt-radius-md)] text-[var(--warning-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--card)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                          >
                            <X size={15} aria-hidden="true" />
                          </button>
                        </div>
                      </div>
                    ) : null}
                    {stepScaffoldSession ? (
                      <>
                        {needsStemPlacement ? (
                          <div className="flex justify-end">
                            <button
                              type="button"
                              data-testid="stem-placement-launch-btn"
                              onClick={() => setShowPlacementDialog(true)}
                              disabled={!hydrated || state.isStreaming || sessionLoading}
                              className="inline-flex min-h-[44px] items-center gap-2 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3.5 text-[13px] font-medium text-[var(--foreground)] transition-[border-color,background-color] duration-150 motion-reduce:transition-none hover:border-[var(--primary)] disabled:opacity-50"
                            >
                              {!hydrated ? (
                                <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none text-[var(--primary)]" aria-hidden="true" />
                              ) : (
                                <Compass
                                  className="h-4 w-4 text-[var(--primary)]"
                                  aria-hidden="true"
                                />
                              )}
                              <span>
                                {t("pedagogy.stem.placement.launchBtn")}
                              </span>
                            </button>
                          </div>
                        ) : null}
                        <StepScaffoldCard
                          pathId={pathId}
                          session={stepScaffoldSession}
                          activeKcId={activeKcId}
                          key={stepScaffoldSession.session_id}
                          onSessionChange={setStepScaffoldSession}
                          onStepSubmitted={(result, request) => {
                            if (stepScaffoldSessionRef.current?.session_id !== request.session_id) return;
                            setLastStepMistake(result.is_correct ? null : request);
                          }}
                          onCompleted={() => {
                            setDiagnosisRefreshNonce((n) => n + 1);
                            void refreshTopic();
                          }}
                          onStartMode={(nextMode) => {
                            void handleLaunchStepScaffold(
                              stepScaffoldSession.atlas_kc_id || waypoint.id,
                              nextMode,
                            );
                          }}
                          onStartPracticeMode={() => {
                            void handleLaunchStepScaffold(
                              stepScaffoldSession.atlas_kc_id || waypoint.id,
                              "L1",
                            );
                          }}
                          nextRecommendedPoint={nextRecommendedPoint}
                          onContinueNextPoint={(kcId) => {
                            void handleLaunchStepScaffold(kcId, "L1");
                          }}
                          onGoToTodayReview={() => {
                            handleCockpitPaneChange("today");
                          }}
                          onAskTutorDeepDive={(prompt) => {
                            if (prefillInputRef.current) {
                              prefillInputRef.current(prompt);
                              focusComposerRef.current?.();
                            } else {
                              pendingFocusComposerRef.current = true;
                              setPendingPrompt(prompt);
                              setComposerExpanded(true);
                            }
                          }}
                          workspaceId={effectiveWorkspaceId}
                        />
                      </>
                    ) : stepScaffoldError ? (
                      <div
                        data-testid="director-practice-error-banner"
                        className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] px-4 py-3"
                      >
                        <div className="min-w-0">
                          {activePointName ? (
                            <h2 className="text-[15px] font-semibold text-[var(--foreground)]">
                              <InlineMathText
                                text={activePointName}
                                inlineDisplayMath
                              />
                            </h2>
                          ) : null}
                          <p className="text-[12.5px] text-[var(--danger-text)]">
                            {stepScaffoldError}
                          </p>
                        </div>
                        <button
                          type="button"
                          data-testid="director-practice-retry-btn"
                          disabled={stepScaffoldLoading}
                          onClick={() => {
                            autoLaunchedDirectorRef.current = "";
                            void handleLaunchStepScaffold(
                              activeKcId || initialKcId || waypoint.id,
                              "L1",
                            );
                          }}
                          className="inline-flex min-h-[44px] items-center gap-2 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3.5 text-[13px] font-semibold text-[var(--primary-foreground)] disabled:opacity-50"
                        >
                          {stepScaffoldLoading ? (
                            <Loader2
                              size={14}
                              className="animate-spin motion-reduce:animate-none"
                              aria-hidden="true"
                            />
                          ) : (
                            <Sparkles size={14} aria-hidden="true" />
                          )}
                          <span>
                            {t("masteryStudy.directorRetryBtn", {
                              defaultValue: "Retry practice",
                            })}
                          </span>
                        </button>
                      </div>
                    ) : waypoint.id ? (
                      <div className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] px-4 py-3">
                        <div className="min-w-0">
                          <h2 className="text-[15px] font-semibold text-[var(--foreground)]">
                            <InlineMathText
                              text={activePointName}
                              inlineDisplayMath
                            />
                          </h2>
                          {stepScaffoldError ? (
                            <p className="text-[12.5px] text-[var(--destructive)]">
                              {stepScaffoldError}
                            </p>
                          ) : null}
                        </div>
                        <div className="flex flex-wrap items-center gap-2">
                          {needsStemPlacement ? (
                            <button
                              type="button"
                              data-testid="stem-placement-launch-btn"
                              onClick={() => setShowPlacementDialog(true)}
                              disabled={!hydrated || state.isStreaming || sessionLoading}
                              className="inline-flex min-h-[44px] items-center gap-2 rounded-[var(--dt-radius-md)] border border-primary/35 bg-[var(--accent)] px-3.5 text-[13px] font-medium text-[var(--accent-foreground)] transition-[border-color,background-color] duration-150 motion-reduce:transition-none hover:border-[var(--primary)] disabled:opacity-50"
                            >
                              {!hydrated ? (
                                <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none text-[var(--primary)]" aria-hidden="true" />
                              ) : (
                                <Compass
                                  className="h-4 w-4 text-[var(--primary)]"
                                  aria-hidden="true"
                                />
                              )}
                              <span>
                                {t("pedagogy.stem.placement.launchBtn")}
                              </span>
                            </button>
                          ) : null}
                          <button
                            type="button"
                            data-testid="launch-step-scaffold-btn"
                            disabled={!hydrated || stepScaffoldLoading}
                            onClick={() =>
                              void handleLaunchStepScaffold(activeKcId, "L1")
                            }
                            className="inline-flex min-h-[44px] items-center gap-2 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3.5 text-[13px] font-semibold text-[var(--primary-foreground)] disabled:opacity-50"
                          >
                            {!hydrated || stepScaffoldLoading ? (
                              <Loader2
                                size={14}
                                className="animate-spin motion-reduce:animate-none"
                                aria-hidden="true"
                              />
                            ) : (
                              <Sparkles size={14} aria-hidden="true" />
                            )}
                            <span>{t("phase1_ui.stepCard.launchBtn")}</span>
                          </button>
                        </div>
                      </div>
                    ) : null}
                  </div>
                ) : null}
                {sessionLoading ? (
                  <div className="flex min-h-[45vh] flex-col items-center justify-center text-sm text-[var(--muted-foreground)]">
                    <Loader2 className="mb-3 h-5 w-5 animate-spin" />
                    {t("Reopening this session…")}
                  </div>
                ) : sessionError ? (
                  <div className="mx-auto mt-20 max-w-md rounded-xl border border-destructive/20 bg-destructive/5 p-6 text-center">
                    <MessageCircle className="mx-auto h-8 w-8 text-destructive/60" />
                    <h2 className="mt-3 text-sm font-semibold">
                      {t("The session did not open")}
                    </h2>
                    <p className="mt-2 text-xs leading-5 text-[var(--muted-foreground)]">
                      {sessionError}
                    </p>
                    <Link
                      href={masterySessionsRoute(
                        pathId,
                        undefined,
                        topic?.content_workspace_id || undefined,
                      )}
                      className="mt-4 inline-flex rounded-xl bg-[var(--primary)] px-3 py-2 text-xs font-medium text-[var(--primary-foreground)]"
                    >
                      {t("Start a new session")}
                    </Link>
                  </div>
                ) : !hasMessages && !stemStudyStageActive ? (
                  // Reached only when nothing was sent for the learner — a
                  // study conversation, or an opening the send refused. It
                  // therefore has to offer a way in rather than describing
                  // work that is not happening: a screen that claims the tutor
                  // is reading while nothing runs is the one state this
                  // surface must never reach, and it reached it twice.
                  <div className="mx-auto flex min-h-[54vh] max-w-2xl flex-col items-center justify-center text-center">
                    <div className="text-[12px] text-[var(--muted-foreground)]">
                      {sessionMode === "study" ? t("Next up") : t("Start here")}
                    </div>
                    <h2 className="mt-1.5 font-sans text-[21px] font-semibold tracking-[-0.015em] text-[var(--foreground)]">
                      {sessionMode === "study" ? (
                        <InlineMathText text={waypoint.name} inlineDisplayMath />
                      ) : (
                        t(MODE_PRESENTATION[sessionMode].emptyTitleKey)
                      )}
                    </h2>
                    <p className="mt-2 max-w-xl text-sm leading-6 text-[var(--muted-foreground)]">
                      {t(MODE_PRESENTATION[sessionMode].emptyBodyKey)}
                    </p>
                    {needsStemPlacement ? (
                      <div className="mt-5 flex flex-wrap items-center justify-center gap-3">
                        <button
                          type="button"
                          data-testid="stem-placement-launch-btn"
                          onClick={() => setShowPlacementDialog(true)}
                          disabled={!hydrated || state.isStreaming || sessionLoading}
                          className="inline-flex min-h-[44px] items-center gap-2 rounded-[var(--dt-radius-lg)] border border-primary/35 bg-[var(--accent)] px-4 py-2 text-[13px] font-medium text-[var(--accent-foreground)] transition-[border-color,background-color] duration-150 motion-reduce:transition-none hover:border-[var(--primary)] disabled:opacity-50"
                        >
                          {!hydrated ? (
                            <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none text-[var(--primary)]" aria-hidden="true" />
                          ) : (
                            <Compass className="h-4 w-4 text-[var(--primary)]" aria-hidden="true" />
                          )}
                          <span>{t("pedagogy.stem.placement.launchBtn")}</span>
                        </button>
                      </div>
                    ) : null}
                    <div className="mt-7 grid w-full gap-2 sm:grid-cols-3">
                      {STARTERS[sessionMode].map((starter) => {
                        const Icon = starter.icon;
                        const label = t(starter.key);
                        return (
                          <button
                            key={starter.key}
                            type="button"
                            onClick={() => startFromPrompt(label)}
                            disabled={state.isStreaming || sessionLoading}
                            className="group rounded-2xl border border-border/75 bg-card/85 p-4 text-left shadow-2xs transition hover:-translate-y-0.5 hover:border-primary/40 hover:bg-muted/55 disabled:opacity-50"
                          >
                            <Icon className="h-4 w-4 text-[var(--primary)]" />
                            <span className="mt-3 block text-xs font-medium leading-5 text-[var(--foreground)]">
                              {label}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                ) : (
                  <div className="space-y-9">
                    {sessionMode === "outline" && total > 0 && (
                      // The outline exists, so this sitting has produced what
                      // it was opened for. Learning happens in a different
                      // kind of session, and nothing on this screen would
                      // otherwise tell the learner that — they would keep
                      // typing here and wonder why they were never taught.
                      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-primary/25 bg-primary/[0.06] px-4 py-3">
                        <div className="min-w-0">
                          <p className="text-[13px] font-medium text-[var(--foreground)]">
                            {t("Your outline is ready — {{count}} knowledge points", {
                              count: total,
                            })}
                          </p>
                          <p className="mt-0.5 text-[12px] leading-5 text-[var(--muted-foreground)]">
                            {t(
                              "Keep refining it here, or open a learning session to start working through it.",
                            )}
                          </p>
                        </div>
                        <Link
                          href={masterySessionRoute(pathId, "study", courseId)}
                          className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 text-[13px] font-medium text-[var(--primary-foreground)] transition hover:opacity-90"
                        >
                          {t("Start learning")}
                          <ArrowRight className="h-3.5 w-3.5" />
                        </Link>
                      </div>
                    )}
                    <ChatMessageList
                      messages={state.messages}
                      isStreaming={state.isStreaming}
                      sessionId={state.sessionId}
                      language={state.language}
                      onCopyAssistantMessage={copyAssistantMessage}
                      onRegenerateMessage={regenerateLastMessage}
                      canResendLastTurn={state.lastTurnFailed}
                      onResendLastTurn={resendLastMessage}
                      onDeleteTurn={deleteTurn}
                      onDiscardFailedSubmission={discardFailedSubmission}
                      onRetryFailedSubmission={retryFailedSubmission}
                      selectedBranches={state.selectedBranches}
                      onEditMessage={editMessage}
                      onSwitchBranch={switchBranch}
                      onSubmitUserReply={submitUserReply}
                      onAnswerMasteryQuestion={answerMasteryQuestion}
                      onSkipMasteryQuestion={skipMasteryQuestion}
                      onChallengeMasteryQuestion={(questionId) => {
                        if (state.isStreaming || sessionLoading || sessionError) return false;
                        sendMessage(t('Please review assessment {{questionId}} against its original source evidence. If it is unsupported, invalidate it and recompute learning state. Do not grant mastery merely because I challenged it.', { questionId }));
                        return true;
                      }}
                      onPreviewAttachment={handlePreviewMessageAttachment}
                      onConfirmOutline={confirmResearchOutline}
                      onPedagogyAction={(action) => {
                        if (!action.prompt.trim() || state.isStreaming || sessionLoading || sessionError) return;
                        sendMessage(action.prompt, undefined, undefined, undefined, undefined, {
                          pedagogyTurn: action.pedagogyTurn,
                        });
                        shouldAutoScrollRef.current = true;
                      }}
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
                      availableKbNames={new Set(knowledgeBases)}
                      kbDisplayNames={kbDisplayNames}
                      showModeBadge={false}
                    />
                    {latestScratchpadAudit ? (
                      <ScratchpadStepAuditCard
                        stepVerdicts={latestScratchpadAudit.stepVerdicts}
                        earliestErrorStep={latestScratchpadAudit.earliestErrorStep}
                        bridgeZh={latestScratchpadAudit.bridgeZh}
                        onCorrectTranscript={(editedSteps) => {
                          submit(
                            t("pedagogy.stem.stepAudit.recheckPrompt", {
                              steps: editedSteps.join("\n"),
                            }),
                          );
                        }}
                        onRetakeStep={(stepIdx) => {
                          const retakeText = t(
                            "pedagogy.stem.stepAudit.retakePrompt",
                            {
                              step: stepIdx,
                            },
                          );
                          if (prefillInputRef.current) {
                            prefillInputRef.current(retakeText);
                            focusComposerRef.current?.();
                          } else {
                            pendingFocusComposerRef.current = true;
                            setPendingPrompt(retakeText);
                            setComposerExpanded(true);
                          }
                        }}
                      />
                    ) : null}
                  </div>
                )}
                <div ref={messagesEndRef} className="h-px" />
              </div>
            </div>
            <TurnNavigator
              entries={chatOutline}
              scrollRootRef={messagesContainerRef}
              onJump={jumpToTurn}
              onJumpToBottom={resumeFollowingLatest}
            />
            <SelectionSpeechToolbar rootRef={messagesContainerRef} />
            {selectedPassage && (
              <SelectionActions
                anchor={selectedPassage.anchor}
                text={selectedPassage.text}
                agents={[]}
                onAddToChat={addSelectedPassageToChat}
                onAsk={askAboutSelectedPassage}
                onAskBtw={(text) => {
                  openBtw({ contextExcerpt: text });
                  dismissSelectedPassage();
                }}
                onDismiss={dismissSelectedPassage}
              />
            )}
          </div>

          {!sessionError && (
            <div
              ref={composerBoxRef}
              className="shrink-0 bg-[var(--background)]"
            >
              {composerVisible ? (
                <div
                  data-testid="mastery-composer-panel"
                  className="mx-auto max-h-[min(52dvh,460px)] w-full max-w-[780px] overflow-y-auto overscroll-contain pb-3"
                >
                  {isFoldableStemStudy ? (
                    <div className="flex justify-end px-4 pt-1.5 sm:px-7">
                      <button
                        type="button"
                        data-testid="mastery-composer-collapse-btn"
                        onClick={() => setComposerExpanded(false)}
                        className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] px-2.5 text-[12.5px] font-medium text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-muted/60 hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] sm:min-h-[36px]"
                      >
                        <ChevronDown size={14} aria-hidden="true" />
                        <span>{t("phase3_ui.composer.collapseBtn")}</span>
                      </button>
                    </div>
                  ) : null}
                  <MasteryComposer
                    compact={isStemSubject}
                    placeholder={t("Ask your tutor about “{{waypoint}}”…", {
                      waypoint: stripMathDelimitersToPlainText(activePointName),
                    })}
                    askHint={inPractice ? "" : askHint}
                    stepQuestion={stepQuestion}
                    activePointId={activeKcId || waypoint.id}
                    disabled={sessionLoading || Boolean(sessionError)}
                    prefillInputRef={prefillInputRef}
                    focusInputRef={focusComposerRef}
                    openTextbookRef={openTextbookRef}
                    onReady={handleComposerReady}
                    onOpenSideQuest={openSideQuest}
                    onTriggerBtw={(question) => openBtw({ initialQuestion: question })}
                    subjectId={stemTopic.atlas_subject_id}
                  />
                </div>
              ) : (
                <div
                  data-testid="mastery-composer-capsule"
                  className="mx-auto flex w-full max-w-[780px] items-center justify-center px-4 py-2 sm:px-7"
                >
                  <div className="flex min-h-[44px] w-full max-w-[68ch] items-center justify-between gap-2 rounded-full border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 shadow-2xs transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--ring)] sm:h-10 sm:min-h-[40px]">
                    <button
                      type="button"
                      data-testid="mastery-composer-expand-pill"
                      aria-label={t("phase3_ui.composer.expandAria")}
                      onClick={() => {
                        pendingFocusComposerRef.current = true;
                        setComposerExpanded(true);
                      }}
                      className="inline-flex min-h-[44px] min-w-0 flex-1 items-center gap-2 rounded-full px-2.5 text-left text-[13px] text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] sm:min-h-[36px]"
                    >
                      <MessageCircle
                        size={15}
                        className="shrink-0 text-[var(--primary)]"
                        aria-hidden="true"
                      />
                      <span className="truncate">
                        {t("phase3_ui.composer.collapsedPrompt")}
                      </span>
                    </button>
                    <button
                      type="button"
                      data-testid="mastery-composer-textbook-pill"
                      onClick={() => {
                        pendingOpenTextbookRef.current = true;
                        setComposerExpanded(true);
                      }}
                      className="inline-flex min-h-[44px] shrink-0 items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--background)] px-3 text-[12.5px] font-medium text-[var(--foreground-secondary)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] sm:min-h-[32px]"
                    >
                      <BookOpen size={14} aria-hidden="true" />
                      <span className="max-w-[140px] truncate">
                        {linkedTextbookName ||
                          t("phase3_ui.composer.linkTextbook")}
                      </span>
                    </button>
                    <button
                      type="button"
                      data-testid="mastery-composer-btw-pill"
                      onClick={() => openBtw()}
                      className="inline-flex min-h-[44px] shrink-0 items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] font-medium text-[var(--foreground-secondary)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] active:scale-[0.97] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] sm:min-h-[32px]"
                    >
                      <Sparkles size={13} aria-hidden="true" />
                      <span>
                        {t("phase4_ui.btw.triggerLabel", {
                          defaultValue: "Side question",
                        })}
                      </span>
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
          </>
          )}
        </section>
      </div>
      )}

      {pacingOpen ? (
        <CurriculumPacingDrawer
          open={pacingOpen}
          onClose={() => setPacingOpen(false)}
          pathId={pathId}
          subjectId={stemTopic.atlas_subject_id}
          plan={pacingPlan}
          onPlanChange={handlePacingPlanChange}
          onSwitchSubject={(nextSubjectId) => void handleSwitchSubject(nextSubjectId)}
          switchingSubject={switchingSubject}
          workspaceId={effectiveWorkspaceId}
          kcLabelMap={kcLabelMap}
          modules={topic.map?.modules ?? []}
          onNavigateToDiagnosis={() => {
            setPacingOpen(false);
            setActivePane("diagnosis");
          }}
          onSelectKc={(kcId) => {
            setPacingOpen(false);
            setActivePane("classroom");
            void handleLaunchStepScaffold(kcId, "L1");
          }}
        />
      ) : null}
      {heatmapSetManagerOpen ? (
        <ExamSetManagerDrawer
          open={heatmapSetManagerOpen}
          workspaceId={effectiveWorkspaceId}
          defaultScopeId={
            heatmapPreviewSubjectId || stemTopic.atlas_subject_id || "u_calc"
          }
          defaultTrack={
            pacingPlan?.kaoyan_track && pacingPlan.kaoyan_track !== "all"
              ? pacingPlan.kaoyan_track
              : "M1"
          }
          onClose={() => setHeatmapSetManagerOpen(false)}
          onSetsChanged={() => setHeatmapRefreshToken((n) => n + 1)}
          onSelectSet={(set) => {
            setHeatmapSelectedSetState({ pathId, setId: set.set_id });
            setHeatmapRefreshToken((n) => n + 1);
          }}
        />
      ) : null}
      {heatmapM0Open ? (
        <M0MicroPatchDrawer
          open={heatmapM0Open}
          subjectId="u_calc"
          workspaceId={effectiveWorkspaceId}
          onClose={() => setHeatmapM0Open(false)}
          onSelectAnchorKc={(kcId) => {
            setActivePane("classroom");
            setSelectedKcId(kcId);
            syncStudyUrl(kcId, learningStage);
          }}
        />
      ) : null}
      {drawerEntry ? (
        <QuestionAttemptDrawer
          entryId={drawerEntry.entryId}
          workspaceId={drawerEntry.workspaceId ?? effectiveWorkspaceId}
          onClose={() => setDrawerEntry(null)}
        />
      ) : null}

      {showSaveModal && <SaveToNotebookModal
        open={showSaveModal}
        payload={notebookSavePayload}
        messages={notebookSaveMessages}
        onClose={() => setShowSaveModal(false)}
      />}
      {showPlacementDialog ? (
        <AdaptivePlacementDialog
          open={showPlacementDialog}
          pathId={pathId}
          subjectId={stemTopic.atlas_subject_id}
          workspaceId={
            topic?.content_workspace_id ?? state.workspaceId ?? undefined
          }
          onClose={() => setShowPlacementDialog(false)}
          onApplied={() => {
            void refreshTopic();
          }}
        />
      ) : null}
      <SessionViewerPanel
        ref={viewerPanelRef}
        open={viewerOpen}
        sessionId={state.sessionId}
        activity={sessionActivity}
        onClose={() => setViewerOpen(false)}
        onAutoOpen={() => setViewerOpen(true)}
      />
      <ChatViewerBridges viewerPanelRef={viewerPanelRef} />
      {directorRecapOpen && directorRecap ? (
        <SessionRecap30sModal
          open={directorRecapOpen}
          recap={directorRecap}
          workspaceId={effectiveWorkspaceId}
          onClose={() => setDirectorRecapOpen(false)}
        />
      ) : null}
      {btwState.open ? (
        <BtwOverlay
          open
          onClose={() => setBtwState({ open: false })}
          initialQuestion={btwState.initialQuestion}
          contextExcerpt={btwState.contextExcerpt}
          parentSessionId={state.sessionId}
          stepScaffoldSessionId={
            stepScaffoldSession && !stepScaffoldSession.completed
              ? stepScaffoldSession.session_id
              : undefined
          }
        />
      ) : null}
    </div>
  );
}
