"use client";

import { PageBarSlot } from "@/components/layout/PageChrome";
import { PageContainer, PAGE_DESCRIPTION_CLASS } from '@/components/layout/FeaturePage'
import { rememberWorkspaceId, scopedUrl } from "@/lib/workspace-scope";
import { MASTERY_HOME, masterySessionRoute as existingMasterySessionRoute, masterySessionsRoute } from "@/lib/learning-routes";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useTranslation } from "react-i18next";
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  CalendarDays,
  Compass,
  FileText,
  Flame,
  GitBranch,
  LayoutGrid,
  List,
  Loader2,
  MoreHorizontal,
  PencilRuler,
  RotateCcw,
  Sparkles,
  Trash2,
  UserRound,
  Zap,
} from "lucide-react";
import { CalculusShortcuts } from "@/components/learning/CalculusShortcuts";
import type { KaoyanTrack } from "@/features/exam-heatmap/transport/exam-heatmap-api";
import { AnchoredMenu } from "@/shared/ui/AnchoredMenu";

import {
  MASTERY_OPENING_SCOPE,
  masteryOpeningMessage,
  masterySessionRoute,
} from "@/lib/mastery-mode";
import { LearnerProfileCard } from "@/components/space/learning/LearnerProfileCard";
import { Dialog } from "@/shared/ui/Dialog";
import { ModuleOutline } from "@/components/space/learning/ModuleOutline";
import { ConfirmDialog } from "@/components/space/learning/ConfirmDialog";
import { EditTopicRouteDialog } from "@/components/space/learning/EditTopicRouteDialog";
import { FastTrackPlacementModal } from "@/components/space/learning/FastTrackPlacementModal";
import { LearningBoard } from "@/components/space/learning/LearningBoard";
import { WorkedExampleLadderCard } from "@/components/learning/practice/WorkedExampleLadderCard";
import {
  topicDisplayName,
  type Translate,
} from "@/components/space/learning/format";
import { PathTitle } from "@/components/space/learning/PathTitle";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { MasteryPathCrumb } from "@/components/layout/instance-crumbs";
import { ReviewTrail } from "@/components/space/learning/ReviewTrail";
import { SessionCamp } from "@/components/space/learning/SessionCamp";
import { useMasteryPathActivity } from "@/hooks/useMasteryPathActivity";
import { setSubjectFocusScope } from "@/hooks/useSubjectFocusScope";
import {
  deleteProgress,
  fetchMasteryTopic,
  fetchMasteryTopicSessions,
  fetchLearningBoard,
  fetchMasteryReviewStrategies,
  redoProgress,
  renameProgress,
  setMasteryObjectiveOverride,
  updateMasteryLearnerProfile,
  updateMasteryReviewSettings,
  bindMasteryReviewStrategy,
  createMasteryReviewStrategy,
  deleteMasteryReviewStrategy,
  duplicateMasteryReviewStrategy,
  updateMasteryReviewStrategy,
  type MasteryTopic,
  type BoardResult,
  type ReviewStrategyInput,
  type TopicSession,
  type UpdateLearnerProfileInput,
} from "@/lib/learning-api";
import { setPendingPrompt } from "@/lib/pending-prompt";
import { NEXT_CTA_LABELS, NEXT_LABELS } from "@/components/space/learning/next-step-copy";
import {
  fetchTopicKnowledgeMap,
  fetchWeeklyPacingPlanV2,
  type KnowledgeMapResponse,
  type KnowledgeMapUnitNode,
  type RawMasteryState,
  type UiMasteryBucket,
  type WeeklyPacingPlanV2Response,
} from "@/features/pedagogy/transport/knowledge-map-api";
import {
  fetchStemSubjectOutline,
  type AtlasEditionOutlineResponse,
  type AtlasEditionSummary,
} from "@/features/pedagogy/transport/stem-atlas-api";
import {
  readTextbookEditionPreference,
  sanitizeEditionSlug,
  writeTextbookEditionPreference,
} from "@/features/pedagogy/model/edition-preference";
import {
  recoveryPrincipal,
  recoveryPrincipalVersion,
  subscribeRecoveryPrincipal,
} from "@/lib/recovery-principal";
import { ThreeColPrerequisiteTree } from "@/features/pedagogy/components/ThreeColPrerequisiteTree";

const serverPrincipalVersion = () => 0;

const TextbookEditionOutlinePanel = dynamic(
  () =>
    import("@/features/pedagogy/components/TextbookEditionOutlinePanel").then(
      (mod) => mod.TextbookEditionOutlinePanel,
    ),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="flex h-[240px] flex-col gap-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4"
      >
        <div className="h-5 w-44 animate-pulse rounded bg-[var(--secondary)] motion-reduce:animate-none" />
        <div className="flex-1 animate-pulse rounded-xl bg-[var(--muted)] motion-reduce:animate-none" />
      </div>
    ),
  },
);

const MasteryStarMap = dynamic(
  () =>
    import("@/features/pedagogy/components/MasteryStarMap").then(
      (mod) => mod.MasteryStarMap,
    ),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="flex h-[420px] flex-col gap-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4"
      >
        <div className="h-5 w-44 animate-pulse rounded bg-[var(--secondary)] motion-reduce:animate-none" />
        <div className="flex-1 animate-pulse rounded-xl bg-[var(--muted)] motion-reduce:animate-none" />
      </div>
    ),
  },
);

const LearningCenterSchedulePanel = dynamic(
  () =>
    import("@/features/pedagogy/components/LearningCenterSchedulePanel").then(
      (mod) => mod.LearningCenterSchedulePanel,
    ),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="flex h-[180px] flex-col gap-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4"
      >
        <div className="h-4 w-40 animate-pulse rounded bg-[var(--secondary)] motion-reduce:animate-none" />
        <div className="h-12 w-full animate-pulse rounded-xl bg-[var(--muted)] motion-reduce:animate-none" />
        <div className="h-12 w-5/6 animate-pulse rounded-xl bg-[var(--muted)] motion-reduce:animate-none" />
      </div>
    ),
  },
);

const ExamCheatsheetModal = dynamic(
  () =>
    import("@/components/learning/ExamCheatsheetModal").then(
      (mod) => mod.ExamCheatsheetModal,
    ),
  { ssr: false },
);

function buildFallbackKnowledgeMap(topic: MasteryTopic): KnowledgeMapResponse {
  const units: KnowledgeMapUnitNode[] = topic.map.modules.map((mod, idx) => {
    const counts: Record<UiMasteryBucket, number> = {
      verified: 0,
      learning: 0,
      review_due: 0,
      unseen: 0,
    };
    const subKcs = mod.knowledge_points.map((kp) => {
      const ret = kp.retention_state;
      let rawState: RawMasteryState = "unseen";
      let uiState: UiMasteryBucket = "unseen";
      if (ret === "verified" || kp.status === "mastered") {
        rawState = "verified";
        uiState = "verified";
      } else if (ret === "decaying" || ret === "decay_warning" || kp.decay_warning) {
        rawState = "decaying";
        uiState = "review_due";
      } else if (ret === "familiar") {
        rawState = "familiar";
        uiState = "learning";
      } else if (kp.status === "learning") {
        rawState = "practicing";
        uiState = "learning";
      }
      counts[uiState] += 1;
      return {
        sub_kc_id: kp.id,
        name_zh: kp.name,
        kp_type:
          kp.type === "procedure" || kp.type === "memory" || kp.type === "design"
            ? (kp.type as "procedure" | "memory" | "design")
            : ("concept" as const),
        tier: "A" as const,
        est_minutes: 10,
        raw_state: rawState,
        ui_state: uiState,
        familiar_progress: rawState === "verified" ? 1 : rawState === "familiar" ? 0.8 : 0,
        prerequisite_ids: kp.prerequisite_ids ?? [],
        priority_consolidate: uiState === "review_due",
        fire_implicitly_refreshed: false,
        whiteboard_ready: true,
        cross_subject_bridges: [],
      };
    });

    return {
      unit_id: mod.id,
      order: mod.order ?? idx + 1,
      layer: idx,
      column_hint: 0,
      name_zh: mod.name,
      core_literacy_goals_zh: mod.objective ? [mod.objective] : [],
      mandatory_experiments: [],
      prereq_units: idx > 0 ? [topic.map.modules[idx - 1].id] : [],
      successor_units:
        idx + 1 < topic.map.modules.length
          ? [topic.map.modules[idx + 1].id]
          : [],
      segment_counts: counts,
      topics: [
        {
          topic_id: `${mod.id}_t1`,
          unit_id: mod.id,
          title_zh: mod.name,
          textbook_section: "",
          est_minutes: Math.max(10, subKcs.length * 10),
          prereq_topic_ids: [],
          prereq_badge:
            counts.verified === subKcs.length && subKcs.length > 0
              ? "completed"
              : "current_focus",
          sub_kcs: subKcs,
        },
      ],
    };
  });

  const stateSummary: Record<UiMasteryBucket, number> = {
    verified: 0,
    learning: 0,
    review_due: 0,
    unseen: 0,
  };
  for (const u of units) {
    stateSummary.verified += u.segment_counts.verified;
    stateSummary.learning += u.segment_counts.learning;
    stateSummary.review_due += u.segment_counts.review_due;
    stateSummary.unseen += u.segment_counts.unseen;
  }
  const total = Math.max(
    1,
    stateSummary.verified +
      stateSummary.learning +
      stateSummary.review_due +
      stateSummary.unseen,
  );
  const firstFocusMod = units[0];
  const focusKpId = topic.next.knowledge_point_id || firstFocusMod?.topics[0]?.sub_kcs[0]?.sub_kc_id || "";
  const focusUnit =
    units.find((u) =>
      u.topics.some((tp) => tp.sub_kcs.some((k) => k.sub_kc_id === focusKpId)),
    ) ?? firstFocusMod;

  return {
    path_id: topic.path_id,
    source_kind: topic.atlas_subject_id ? "stem_atlas_v2" : "custom_pdf_path",
    subject_id: topic.atlas_subject_id || "general",
    title_zh: topic.name,
    overall_mastery_pct: Math.round((stateSummary.verified / total) * 100),
    state_summary: stateSummary,
    current_focus: focusUnit
      ? {
          unit_id: focusUnit.unit_id,
          topic_id: focusUnit.topics[0]?.topic_id ?? "",
          sub_kc_id: focusKpId,
          reason_zh: topic.next.reason || topic.next.knowledge_point_name || "",
        }
      : null,
    units,
    star_map_edges: units.slice(1).map((u, idx) => ({
      from_unit_id: units[idx].unit_id,
      to_unit_id: u.unit_id,
      edge_kind: "hard_prereq" as const,
    })),
    cross_subject_bridges: [],
  };
}

export default function MasteryTopicPage() {
  const params = useParams<{ pathId: string }>();
  const pathId = String(params.pathId || "");
  const router = useRouter();
  const searchParams = useSearchParams();
  const { t, i18n } = useTranslation();
  const zh = Boolean(i18n.language?.toLowerCase().startsWith("zh"));
  const principalVersion = useSyncExternalStore(
    subscribeRecoveryPrincipal,
    recoveryPrincipalVersion,
    serverPrincipalVersion,
  );
  const urlEditionRaw = (searchParams?.get("edition") ?? "").trim();
  const urlViewRaw = (searchParams?.get("view") ?? "").trim();
  const [hydrated, setHydrated] = useState(false);
  useEffect(() => {
    setHydrated(true);
  }, []);
  const [topic, setTopic] = useState<MasteryTopic | null>(null);
  const [sessions, setSessions] = useState<TopicSession[]>([]);
  const [loading, setLoading] = useState(true);
  const [sessionsLoading, setSessionsLoading] = useState(true);
  const [sessionsError, setSessionsError] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [editorOpen, setEditorOpen] = useState(false);
  const [placementOpen, setPlacementOpen] = useState(false);
  const [ladderOpen, setLadderOpen] = useState(false);
  const [confirmAction, setConfirmAction] = useState<"reset" | "delete" | null>(
    null,
  );
  const [topicView, setTopicView] = useState<"edition" | "outline" | "board">(
    "outline",
  );
  const [mainTab, setMainTab] = useState<"map" | "schedule" | "outline">("map");
  const [availableEditions, setAvailableEditions] = useState<
    AtlasEditionSummary[]
  >([]);
  const [editionSelection, setEditionSelection] = useState<{
    scope: string;
    editionId: string;
  }>({ scope: "", editionId: "" });
  const [editionOutline, setEditionOutline] =
    useState<AtlasEditionOutlineResponse | null>(null);
  const [editionLoading, setEditionLoading] = useState(false);
  const [editionError, setEditionError] = useState<string | null>(null);
  const [editionReloadNonce, setEditionReloadNonce] = useState(0);
  const tRef = useRef(t);
  useEffect(() => {
    tRef.current = t;
  }, [t]);
  const editionReqSeqRef = useRef(0);
  const prevBaseScopeRef = useRef<string>("");
  const prevPrincipalRef = useRef<string | null>(recoveryPrincipal());
  const prevPrincipalVersionRef = useRef<number>(principalVersion);
  const appliedUrlEditionRef = useRef<string>("");
  const pendingManualEditionRef = useRef<{
    scope: string;
    editionId: string;
  } | null>(null);
  const pendingUrlPersistRef = useRef<{
    scope: string;
    editionId: string;
    verified: boolean;
  } | null>(null);
  const lastLoadedEditionKeyRef = useRef<string>("");
  const editionFallbackTriedRef = useRef<string>("");
  const [mapSubView, setMapSubView] = useState<"tree" | "starmap">("tree");
  const [selectedTreeUnitId, setSelectedTreeUnitId] = useState<string | null>(
    null,
  );
  const [moreToolsOpen, setMoreToolsOpen] = useState(false);
  const moreToolsAnchorRef = useRef<HTMLButtonElement | null>(null);
  const [heatmapEnabled, setHeatmapEnabled] = useState(false);
  const [examTrack, setExamTrack] = useState<KaoyanTrack>("M1");
  const [m0DrawerOpen, setM0DrawerOpen] = useState(false);
  const [knowledgeMap, setKnowledgeMap] = useState<KnowledgeMapResponse | null>(
    null,
  );
  const [knowledgeMapLoading, setKnowledgeMapLoading] = useState(false);
  const [weeklyPlanV2, setWeeklyPlanV2] =
    useState<WeeklyPacingPlanV2Response | null>(null);
  const [weeklyPlanLoading, setWeeklyPlanLoading] = useState(false);
  const [weeklyPlanError, setWeeklyPlanError] = useState<string | null>(null);
  const [cheatsheetOpen, setCheatsheetOpen] = useState(false);
  const [profileDialogOpen, setProfileDialogOpen] = useState(false);
  const [board, setBoard] = useState<BoardResult | null>(null);
  const [boardError, setBoardError] = useState(false);
  const [boardRequestNonce, setBoardRequestNonce] = useState(0);
  const [mutationBusy, setMutationBusy] = useState(false);
  const [retentionBusy, setRetentionBusy] = useState(false);
  const [retentionError, setRetentionError] = useState<string | null>(null);
  const [strategies, setStrategies] = useState<
    Awaited<ReturnType<typeof fetchMasteryReviewStrategies>>["strategies"]
  >([]);
  const [strategiesLoading, setStrategiesLoading] = useState(true);
  const [strategiesError, setStrategiesError] = useState<string | null>(null);
  const [strategyBusy, setStrategyBusy] = useState(false);
  const [strategyError, setStrategyError] = useState<string | null>(null);
  const editorTriggerRef = useRef<HTMLElement | null>(null);
  const confirmTriggerRef = useRef<HTMLElement | null>(null);
  const activity = useMasteryPathActivity(pathId || null);

  const openEditor = (trigger: HTMLButtonElement) => {
    editorTriggerRef.current = trigger;
    setEditorOpen(true);
  };

  const openConfirmation = (
    action: "reset" | "delete",
    trigger: HTMLButtonElement,
  ) => {
    confirmTriggerRef.current = trigger;
    setConfirmAction(action);
  };

  const loadTopic = useCallback(async () => {
    try {
      const next = await fetchMasteryTopic(pathId, { cache: "no-store" });
      if (next.content_workspace_id) {
        rememberWorkspaceId(next.content_workspace_id);
      }
      setTopic(next);
      setError(null);
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : t("The map could not be loaded"),
      );
    } finally {
      setLoading(false);
    }
  }, [pathId, t]);

  const topicWorkspaceId = topic?.content_workspace_id || undefined;
  const hasRunnableOutline = Boolean(topic && topic.map.counts.total > 0);
  const editionRevision = Math.max(topic?.path_revision ?? 0, activity.revision);
  const atlasSubjectId = useMemo(() => {
    const raw = (topic?.atlas_subject_id || "").trim();
    return raw && raw !== "general" ? raw : "";
  }, [topic?.atlas_subject_id]);

  // Keep the global header subject selector aligned with the active mastery path.
  useEffect(() => {
    if (!atlasSubjectId) return;
    setSubjectFocusScope(atlasSubjectId, { workspaceId: topicWorkspaceId });
  }, [atlasSubjectId, topicWorkspaceId]);
  const editionBaseScope = atlasSubjectId
    ? `${pathId}:${atlasSubjectId}:${topicWorkspaceId ?? ""}`
    : "";
  const selectedEditionId =
    editionBaseScope && editionSelection.scope === editionBaseScope
      ? editionSelection.editionId
      : "";

  // Restore persisted textbook edition, react to cold-boot/family principal changes,
  // and honor explicit ?edition= deep links (including client-side navigation).
  useEffect(() => {
    const baseScope = editionBaseScope;
    const baseScopeChanged = prevBaseScopeRef.current !== baseScope;
    const prevPrincipal = prevPrincipalRef.current;
    const curPrincipal = recoveryPrincipal();
    const principalChanged =
      prevPrincipalVersionRef.current !== principalVersion;
    const urlEditionKey = urlEditionRaw
      ? `${pathId}:${atlasSubjectId}:${urlEditionRaw}`
      : "";
    const freshUrlEdition = Boolean(
      atlasSubjectId &&
        urlEditionKey &&
        appliedUrlEditionRef.current !== urlEditionKey,
    );

    if (!baseScopeChanged && !principalChanged && !freshUrlEdition) return;

    prevBaseScopeRef.current = baseScope;
    prevPrincipalRef.current = curPrincipal;
    prevPrincipalVersionRef.current = principalVersion;

    if (!atlasSubjectId) {
      lastLoadedEditionKeyRef.current = "";
      editionFallbackTriedRef.current = "";
      pendingManualEditionRef.current = null;
      pendingUrlPersistRef.current = null;
      setAvailableEditions([]);
      setEditionSelection({ scope: "", editionId: "" });
      setEditionOutline(null);
      setEditionError(null);
      setEditionLoading(false);
      setTopicView((prev) => (prev === "edition" ? "outline" : prev));
      return;
    }

    if (baseScopeChanged) {
      lastLoadedEditionKeyRef.current = "";
      editionFallbackTriedRef.current = "";
      setEditionOutline(null);
      setEditionError(null);
    }

    // 1. Fresh ?edition= deep link takes priority (handles both concrete slugs and "default").
    if (freshUrlEdition) {
      appliedUrlEditionRef.current = urlEditionKey;
      const sanitizedQuery = sanitizeEditionSlug(urlEditionRaw);
      const isDefaultQuery = urlEditionRaw.toLowerCase() === "default";
      if (sanitizedQuery || isDefaultQuery) {
        pendingManualEditionRef.current = null;
        pendingUrlPersistRef.current = sanitizedQuery
          ? { scope: baseScope, editionId: sanitizedQuery, verified: false }
          : null;
        setEditionSelection({ scope: baseScope, editionId: sanitizedQuery });
        if (urlViewRaw !== "map" && urlViewRaw !== "schedule") {
          setMainTab("outline");
          setTopicView("edition");
        }
        return;
      }
    }

    // 2. Principal update on the same path/subject/workspace (cold auth hydration or family switch).
    if (!baseScopeChanged && principalChanged) {
      const wasHydratingPrincipal = !prevPrincipal && Boolean(curPrincipal);
      if (wasHydratingPrincipal) {
        if (pendingManualEditionRef.current?.scope === baseScope) {
          const picked = pendingManualEditionRef.current.editionId;
          pendingManualEditionRef.current = null;
          writeTextbookEditionPreference({
            pathId,
            subjectId: atlasSubjectId,
            editionId: picked,
          });
          return;
        }
        if (pendingUrlPersistRef.current?.scope === baseScope) {
          if (pendingUrlPersistRef.current.verified) {
            const deepLinked = pendingUrlPersistRef.current.editionId;
            pendingUrlPersistRef.current = null;
            writeTextbookEditionPreference({
              pathId,
              subjectId: atlasSubjectId,
              editionId: deepLinked,
            });
          }
          return;
        }
        const saved = readTextbookEditionPreference({
          pathId,
          subjectId: atlasSubjectId,
        });
        if (saved) {
          setEditionSelection({ scope: baseScope, editionId: saved });
        }
        return;
      }

      // Real family/account switch or sign-out: isolate state and re-read for the new principal.
      pendingManualEditionRef.current = null;
      pendingUrlPersistRef.current = null;
      lastLoadedEditionKeyRef.current = "";
      editionFallbackTriedRef.current = "";
      const saved = readTextbookEditionPreference({
        pathId,
        subjectId: atlasSubjectId,
      });
      setEditionSelection({ scope: baseScope, editionId: saved });
      return;
    }

    // 3. Initial load or scope change without a fresh URL deep link.
    const saved = readTextbookEditionPreference({
      pathId,
      subjectId: atlasSubjectId,
    });
    setEditionSelection({ scope: baseScope, editionId: saved });
  }, [
    atlasSubjectId,
    editionBaseScope,
    pathId,
    principalVersion,
    topicWorkspaceId,
    urlEditionRaw,
    urlViewRaw,
  ]);

  useEffect(() => {
    // Wait until the restore/deep-link effect has bound editionSelection to this scope
    // so we never fire a wasted "default" fetch ahead of a saved preference or ?edition=.
    if (
      !atlasSubjectId ||
      !hasRunnableOutline ||
      !editionBaseScope ||
      editionSelection.scope !== editionBaseScope
    ) {
      return;
    }
    const requestedEdition = selectedEditionId || "default";
    const fetchKey = `${pathId}:${atlasSubjectId}:${requestedEdition}:${editionRevision}:${editionReloadNonce}`;
    if (lastLoadedEditionKeyRef.current === fetchKey) {
      editionReqSeqRef.current += 1;
      setEditionLoading(false);
      setEditionError(null);
      return;
    }

    const reqSeq = ++editionReqSeqRef.current;
    const controller = new AbortController();
    setEditionLoading(true);
    setEditionError(null);

    void fetchStemSubjectOutline(atlasSubjectId, {
      pathId,
      editionId: requestedEdition,
      includeUnits: false,
      workspaceId: topicWorkspaceId,
      signal: controller.signal,
    })
      .then((res) => {
        if (controller.signal.aborted || reqSeq !== editionReqSeqRef.current) {
          return;
        }
        const nextEditions = Array.isArray(res.editions) ? res.editions : [];
        setAvailableEditions(nextEditions);
        setEditionOutline(res.active_edition ?? null);
        const resolvedId =
          res.active_edition?.edition_id || res.default_edition_id || "";
        // Mark the resolved edition key as already loaded so syncing ""/"default" -> resolvedId
        // does not fire a redundant second HTTP request.
        const resolvedKey = `${pathId}:${atlasSubjectId}:${resolvedId || requestedEdition}:${editionRevision}:${editionReloadNonce}`;
        lastLoadedEditionKeyRef.current = resolvedKey;
        if (resolvedId && selectedEditionId !== resolvedId) {
          setEditionSelection({
            scope: editionBaseScope,
            editionId: resolvedId,
          });
        }
        if (
          resolvedId &&
          pendingUrlPersistRef.current?.scope === editionBaseScope
        ) {
          if (recoveryPrincipal()) {
            pendingUrlPersistRef.current = null;
            writeTextbookEditionPreference({
              pathId,
              subjectId: atlasSubjectId,
              editionId: resolvedId,
            });
          } else {
            pendingUrlPersistRef.current = {
              scope: editionBaseScope,
              editionId: resolvedId,
              verified: true,
            };
          }
        }
      })
      .catch((err) => {
        if (controller.signal.aborted || reqSeq !== editionReqSeqRef.current) {
          return;
        }
        const statusCode =
          typeof err === "object" && err !== null && "status" in err
            ? Number((err as { status?: unknown }).status)
            : 0;
        const msg = err instanceof Error ? err.message : "";
        const isNotFound =
          statusCode === 404 || /unknown edition|not found/i.test(msg);
        // Only clear a saved preference when the server explicitly rejects the edition as unknown/404,
        // never on transient network or 5xx errors.
        const fallbackKey = `${pathId}:${atlasSubjectId}:${selectedEditionId}`;
        if (
          selectedEditionId &&
          isNotFound &&
          editionFallbackTriedRef.current !== fallbackKey
        ) {
          editionFallbackTriedRef.current = fallbackKey;
          pendingUrlPersistRef.current = null;
          writeTextbookEditionPreference({
            pathId,
            subjectId: atlasSubjectId,
            editionId: "",
          });
          setEditionSelection({ scope: editionBaseScope, editionId: "" });
          return;
        }
        setEditionError(msg || tRef.current("The map could not be loaded"));
      })
      .finally(() => {
        if (!controller.signal.aborted && reqSeq === editionReqSeqRef.current) {
          setEditionLoading(false);
        }
      });

    return () => {
      controller.abort();
    };
  }, [
    atlasSubjectId,
    editionBaseScope,
    editionReloadNonce,
    editionRevision,
    editionSelection.scope,
    hasRunnableOutline,
    pathId,
    selectedEditionId,
    topicWorkspaceId,
  ]);

  const handleSelectEdition = useCallback(
    (nextEditionId: string, options?: { openOutline?: boolean }) => {
      const cleanId = sanitizeEditionSlug(nextEditionId);
      if (!cleanId || !atlasSubjectId || !editionBaseScope) return;
      pendingUrlPersistRef.current = null;
      if (recoveryPrincipal()) {
        pendingManualEditionRef.current = null;
        writeTextbookEditionPreference({
          pathId,
          subjectId: atlasSubjectId,
          editionId: cleanId,
        });
      } else {
        pendingManualEditionRef.current = {
          scope: editionBaseScope,
          editionId: cleanId,
        };
      }
      setEditionSelection({ scope: editionBaseScope, editionId: cleanId });
      setEditionError(null);
      if (typeof window !== "undefined") {
        try {
          const url = new URL(window.location.href);
          if (url.searchParams.has("edition")) {
            url.searchParams.delete("edition");
            window.history.replaceState(
              window.history.state,
              "",
              `${url.pathname}${url.search}${url.hash}`,
            );
          }
        } catch {
          /* ignore history sync errors in restricted environments */
        }
      }
      if (options?.openOutline) {
        setMainTab("outline");
        setTopicView("edition");
      }
    },
    [atlasSubjectId, editionBaseScope, pathId],
  );

  const loadSessions = useCallback(async () => {
    try {
      setSessions(
        await fetchMasteryTopicSessions(
          pathId,
          { cache: "no-store" },
          topicWorkspaceId,
        ),
      );
      setSessionsError(false);
    } catch {
      // Keep whatever we last showed. Blanking the list turns a network blip
      // into "you have no sessions", which is a different and alarming claim.
      setSessionsError(true);
    } finally {
      setSessionsLoading(false);
    }
  }, [pathId, topicWorkspaceId]);

  const loadStrategies = useCallback(async () => {
    setStrategiesLoading(true);
    try {
      const result = await fetchMasteryReviewStrategies({
        cache: "no-store",
      });
      setStrategies(result.strategies);
      setStrategiesError(null);
    } catch {
      setStrategiesError(t("Could not load review strategies. Try again."));
    } finally {
      setStrategiesLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void loadStrategies();
  }, [loadStrategies]);

  useEffect(() => {
    void loadTopic();
  }, [activity.revision, loadTopic]);

  useEffect(() => {
    void loadSessions();
  }, [activity.revision, activity.signal, loadSessions]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const viewParam = new URLSearchParams(window.location.search).get("view");
    if (
      viewParam === "map" ||
      viewParam === "schedule" ||
      viewParam === "outline"
    ) {
      setMainTab(viewParam);
    }
  }, []);

  useEffect(() => {
    if (!topic || topic.map.counts.total === 0) return;
    let cancelled = false;
    setKnowledgeMapLoading(true);
    void fetchTopicKnowledgeMap(pathId, topicWorkspaceId)
      .then((res) => {
        if (cancelled) return;
        if (res && Array.isArray(res.units) && res.units.length > 0) {
          setKnowledgeMap(res);
        } else {
          setKnowledgeMap(buildFallbackKnowledgeMap(topic));
        }
      })
      .catch(() => {
        if (!cancelled) {
          setKnowledgeMap(buildFallbackKnowledgeMap(topic));
        }
      })
      .finally(() => {
        if (!cancelled) setKnowledgeMapLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activity.revision, pathId, topic, topicWorkspaceId]);

  useEffect(() => {
    if (!topic || topic.map.counts.total === 0) return;
    if (mainTab !== "schedule") return;
    let cancelled = false;
    setWeeklyPlanLoading(true);
    setWeeklyPlanError(null);
    void fetchWeeklyPacingPlanV2(pathId, topicWorkspaceId)
      .then((res) => {
        if (!cancelled) setWeeklyPlanV2(res);
      })
      .catch((err) => {
        if (!cancelled) {
          setWeeklyPlanError(
            err instanceof Error
              ? err.message
              : t("phase1_ui.pacing.loadError", {
                  defaultValue: "无法载入学习计划",
                }),
          );
        }
      })
      .finally(() => {
        if (!cancelled) setWeeklyPlanLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activity.revision, mainTab, pathId, t, topic, topicWorkspaceId]);

  useEffect(() => {
    if (topicView !== "board" || mainTab !== "outline") return;
    const controller = new AbortController();
    setBoardError(false);
    fetchLearningBoard(pathId, {
      cache: "no-store",
      signal: controller.signal,
    })
      .then((result) => setBoard(result))
      .catch(() => {
        if (controller.signal.aborted) return;
        setBoard(null);
        setBoardError(true);
      });
    return () => controller.abort();
  }, [activity.revision, boardRequestNonce, mainTab, pathId, topicView]);

  useEffect(() => {
    if (!selectedId || !topic) return;
    const stillThere = topic.map.modules.some((module) =>
      module.knowledge_points.some((point) => point.id === selectedId),
    );
    if (!stillThere) setSelectedId(null);
  }, [selectedId, topic]);

  const sourceLabels = useMemo(
    () =>
      topic?.sources.filter((source) => source.kind !== "goal").slice(0, 5) ??
      [],
    [topic],
  );
  const displayName = topic ? topicDisplayName(topic, t) : "";

  const refresh = async () => {
    await Promise.all([loadTopic(), loadSessions()]);
    activity.refresh();
  };

  const handleOverride = async (
    objectiveId: string,
    mastered: boolean,
    note: string,
  ) => {
    const result = await setMasteryObjectiveOverride(
      pathId,
      objectiveId,
      mastered,
      note,
    );
    setTopic((previous) =>
      previous
        ? { ...previous, map: result.map, path_revision: result.path_revision }
        : previous,
    );
    await loadTopic();
  };

  /**
   * The rest of this page rediscovers changes through the activity feed's
   * revision counter, which lands a poll interval later. Waiting that long to
   * see the edit you just made reads as a failed save, so the new name is
   * applied locally the moment the write returns.
   */
  const handleRename = async (name: string) => {
    const saved = await renameProgress(pathId, name);
    setTopic((previous) =>
      previous ? { ...previous, name: saved.name } : previous,
    );
    activity.refresh();
  };

  const handleSaveProfile = async (patch: UpdateLearnerProfileInput) => {
    const saved = await updateMasteryLearnerProfile(
      pathId,
      patch,
      topicWorkspaceId,
    );
    setTopic(saved);
    activity.refresh();
  };

  const handleRetentionChange = async (desiredRetention: number) => {
    setRetentionBusy(true);
    setRetentionError(null);
    try {
      const saved = await updateMasteryReviewSettings(pathId, desiredRetention);
      setTopic(saved);
      activity.refresh();
    } catch {
      setRetentionError(t("Could not save review target. Try again."));
    } finally {
      setRetentionBusy(false);
    }
  };

  const handleStrategyChange = async (templateId: string) => {
    setStrategyBusy(true);
    setStrategyError(null);
    try {
      const saved = await bindMasteryReviewStrategy(pathId, templateId);
      setTopic(saved);
      activity.refresh();
    } catch {
      setStrategyError(t("Could not save review strategy. Try again."));
    } finally {
      setStrategyBusy(false);
    }
  };

  const handleStrategySave = async (
    input: ReviewStrategyInput,
    templateId?: string,
  ) => {
    setStrategyBusy(true);
    setStrategyError(null);
    try {
      const savedStrategy = templateId
        ? await updateMasteryReviewStrategy(templateId, input)
        : await createMasteryReviewStrategy(input);
      const savedTopic = await bindMasteryReviewStrategy(
        pathId,
        savedStrategy.template_id,
      );
      setTopic(savedTopic);
      await loadStrategies();
      activity.refresh();
    } catch (error) {
      setStrategyError(
        error instanceof Error
          ? error.message
          : t("Could not save review strategy. Try again."),
      );
    } finally {
      setStrategyBusy(false);
    }
  };

  const handleStrategyDuplicate = async (
    templateId: string,
    name: string,
  ) => {
    setStrategyBusy(true);
    setStrategyError(null);
    try {
      const copy = await duplicateMasteryReviewStrategy(templateId, name);
      const savedTopic = await bindMasteryReviewStrategy(
        pathId,
        copy.template_id,
      );
      setTopic(savedTopic);
      await loadStrategies();
      activity.refresh();
    } catch {
      setStrategyError(t("Could not duplicate review strategy. Try again."));
    } finally {
      setStrategyBusy(false);
    }
  };

  const handleStrategyDelete = async (templateId: string) => {
    setStrategyBusy(true);
    setStrategyError(null);
    try {
      const savedTopic = await bindMasteryReviewStrategy(pathId, "");
      await deleteMasteryReviewStrategy(templateId);
      setTopic(savedTopic);
      await loadStrategies();
      activity.refresh();
    } catch {
      setStrategyError(t("Could not delete review strategy. Try again."));
    } finally {
      setStrategyBusy(false);
    }
  };

  const handleReset = async () => {
    setMutationBusy(true);
    try {
      await redoProgress(pathId);
      setSelectedId(null);
      setEditionReloadNonce((n) => n + 1);
      await refresh();
      setConfirmAction(null);
    } finally {
      setMutationBusy(false);
    }
  };

  const handleDelete = async () => {
    setMutationBusy(true);
    try {
      await deleteProgress(pathId);
      writeTextbookEditionPreference({ pathId, editionId: "" });
      router.replace(scopedUrl(MASTERY_HOME));
    } finally {
      setMutationBusy(false);
    }
  };

  const startBoardTutoring = (knowledgePointName: string) => {
    setPendingPrompt(
      t(
        "Please tutor me on: {{topic}}. Start with a quick check of what I already know, then guide me step by step.",
        { topic: knowledgePointName },
      ),
      "mastery_path",
    );
    router.push(
      continuationSessionId
        ? existingMasterySessionRoute(
            pathId,
            continuationSessionId,
            topicWorkspaceId,
          )
        : masterySessionsRoute(pathId, undefined, topicWorkspaceId),
    );
  };

  const startReview = (objectiveId: string, knowledgePointName: string) => {
    setPendingPrompt(
      masteryOpeningMessage("review", t as Translate, {
        dueTitles: [knowledgePointName],
      }),
      MASTERY_OPENING_SCOPE,
    );
    setSelectedId(objectiveId);
    router.push(
      scopedUrl(masterySessionRoute(pathId, "review"), topicWorkspaceId),
    );
  };

  if (loading && !topic) {
    return (
      <div className="mastery-shell flex h-full items-center justify-center text-[var(--muted-foreground)]">
        <Loader2 className="h-5 w-5 animate-spin" />
      </div>
    );
  }

  if (!topic) {
    return (
      <div className="mastery-shell flex h-full flex-col items-center justify-center px-6 text-center">
        <Compass className="h-10 w-10 text-[var(--muted-foreground)] opacity-40" />
        <h1 className="mt-4 text-lg font-semibold">
          {t("This map could not be found")}
        </h1>
        <p className="mt-2 text-sm text-[var(--muted-foreground)]">{error}</p>
        <Link
          href={scopedUrl(MASTERY_HOME)}
          className="mt-5 text-sm font-medium text-[var(--primary)] hover:underline"
        >
          {t("Back to topics")}
        </Link>
      </div>
    );
  }

  const nextLabel = NEXT_LABELS[topic.next.action];
  // The reason comes from the server as-is; only the known labels are catalog copy.
  const nextCopy = nextLabel
    ? zh
      ? nextLabel.zh
      : t(nextLabel.en)
    : topic.next.reason;
  const kmSummary = knowledgeMap?.state_summary;
  const headerMastered = kmSummary
    ? kmSummary.verified
    : topic.map.counts.mastered;
  const headerTotal = kmSummary
    ? kmSummary.verified +
      kmSummary.learning +
      kmSummary.review_due +
      kmSummary.unseen
    : topic.map.counts.total;
  const progress = headerTotal
    ? Math.round((headerMastered / headerTotal) * 100)
    : 0;
  const needsRouteRepair = topic.map.counts.total === 0;
  const nextCta = NEXT_CTA_LABELS[topic.next.action];
  const pendingSessionId =
    topic.next.session_id ||
    sessions.find((session) => session.has_pending_question)?.session_id;
  const continuationSessionId =
    topic.next.action === "answer_pending"
      ? pendingSessionId
      : (sessions[0]?.session_id || topic.next.session_id || undefined);
  const activeLadderKcId = topic.next.knowledge_point_id || "";
  const activeLadderModule = topic.map.modules.find((mod) =>
    mod.knowledge_points.some(
      (kp) =>
        (activeLadderKcId && kp.id === activeLadderKcId) ||
        (topic.next.knowledge_point_name && kp.name === topic.next.knowledge_point_name),
    ),
  );
  const activeLadderKc = activeLadderModule?.knowledge_points.find(
    (kp) =>
      (activeLadderKcId && kp.id === activeLadderKcId) ||
      (topic.next.knowledge_point_name && kp.name === topic.next.knowledge_point_name),
  );
  const activeLadderSourceIds = new Set(activeLadderKc?.topic_source_ids || []);
  const activeLadderSource =
    topic.sources.find((src) => activeLadderSourceIds.has(src.id)) || topic.sources[0];
  const activeLadderAnswer =
    [
      activeLadderModule?.objective,
      activeLadderSource?.excerpt,
      topic.metadata.description,
    ]
      .map((value) => String(value || "").trim())
      .find(
        (value) =>
          value.length > 0 && value !== topic.next.knowledge_point_name.trim(),
      ) || "";
  const activeLadderModality =
    activeLadderKc?.type === "concept" ||
    activeLadderKc?.type === "design" ||
    topic.next.knowledge_point_type === "concept" ||
    topic.next.knowledge_point_type === "design"
      ? "concept_written"
      : "stem_symbolic";

  const activeEditionId =
    selectedEditionId || availableEditions[0]?.edition_id || "";
  const activeEdition = availableEditions.find(
    (ed) => ed.edition_id === activeEditionId,
  );
  const activeEditionTitle = activeEdition
    ? zh
      ? activeEdition.edition_name_zh
      : activeEdition.edition_name_en || activeEdition.edition_name_zh
    : undefined;

  return (
    // One screen, not a scroll. A goal's dashboard answers "where am I and
    // what is next", and that answer stops being an answer the moment it is
    // below the fold — the review plan used to sit under a full outline, and a
    // goal with many sessions pushed everything else off balance as its list
    // grew. So the page itself never scrolls: identity and next step are
    // pinned, and each panel below scrolls inside its own frame.
    //
    // Under `lg` the columns stack and the page scrolls normally — a phone has
    // no second column to balance, and a fixed-height stack there would just
    // be three tiny scrollers.
    <div className="mastery-shell flex h-full flex-col overflow-y-auto [scrollbar-gutter:stable]">
      <PageContainer className="flex flex-col pb-10 lg:min-h-0 lg:flex-1">
        <MasteryPathCrumb
          id={pathId}
          label={<InlineMathText text={displayName} />}
        />

        {/* Layer 1: Unified Header (Title + Progress + View Tabs + More Tools Menu) */}
        <header className="dt-page-header mt-1 mb-3 flex flex-col gap-2">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-1">
              <Link
                href={scopedUrl(MASTERY_HOME)}
                aria-label={t("Learning topics")}
                className="dt-section-back inline-flex shrink-0 items-center gap-1 text-xs font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              >
                <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{t("b2b.nav.courses", { defaultValue: "课程" })}</span>
              </Link>
              <div className="min-w-0">
                <PathTitle
                  displayName={displayName}
                  storedName={topic.name}
                  onRename={handleRename}
                />
              </div>
              <div className="flex shrink-0 items-center gap-2 text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                <span>
                  {headerMastered}/{headerTotal} {t("knowledge points")}
                </span>
                <div className="h-1 w-20 overflow-hidden rounded-full bg-[var(--muted)]">
                  <div
                    className="h-full rounded-full bg-[var(--primary)] transition-[width] duration-300"
                    style={{ width: `${progress}%` }}
                  />
                </div>
                <span className="font-medium text-[var(--foreground)]">
                  {progress}%
                </span>
              </div>
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2">
              {!needsRouteRepair ? (
                <div
                  role="radiogroup"
                  aria-label={t("Learning path view switch", {
                    defaultValue: "课程视图切换",
                  })}
                  className="lk-seg"
                >
                  <button
                    type="button"
                    role="radio"
                    data-testid="path-tab-map"
                    aria-checked={mainTab === "map"}
                    onClick={() => setMainTab("map")}
                  >
                    <GitBranch size={13} aria-hidden="true" />
                    <span>
                      {t("Knowledge Map", {
                        defaultValue: "先修地图",
                      })}
                    </span>
                  </button>
                  <button
                    type="button"
                    role="radio"
                    data-testid="path-tab-schedule"
                    aria-checked={mainTab === "schedule"}
                    onClick={() => setMainTab("schedule")}
                  >
                    <CalendarDays size={13} aria-hidden="true" />
                    <span>
                      {t("Study Plan", {
                        defaultValue: "学习计划",
                      })}
                    </span>
                  </button>
                  <button
                    type="button"
                    role="radio"
                    data-testid="path-tab-outline"
                    aria-checked={mainTab === "outline"}
                    onClick={() => setMainTab("outline")}
                  >
                    <List size={13} aria-hidden="true" />
                    <span>
                      {t("Chapter Outline", {
                        defaultValue: "章节大纲",
                      })}
                    </span>
                  </button>
                </div>
              ) : null}

              <PageBarSlot name="actions" className="flex items-center gap-1.5">
                {!needsRouteRepair && mainTab !== "outline" && atlasSubjectId && editionError && availableEditions.length === 0 ? (
                  <button
                    type="button"
                    data-testid="mastery-edition-toolbar-retry"
                    onClick={() => setEditionReloadNonce((n) => n + 1)}
                    className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1.5 text-[12.5px] font-medium text-[var(--primary)] transition-colors hover:border-[var(--primary)]"
                  >
                    <BookOpen size={14} aria-hidden="true" />
                    <span>{t("Try again")}</span>
                  </button>
                ) : null}
                <button
                  ref={moreToolsAnchorRef}
                  type="button"
                  data-testid="mastery-more-tools-btn"
                  aria-haspopup="menu"
                  aria-expanded={moreToolsOpen}
                  onClick={() => setMoreToolsOpen((prev) => !prev)}
                  className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                >
                  <MoreHorizontal className="h-4 w-4" aria-hidden="true" />
                  <span>{t("mastery.moreTools", { defaultValue: "更多工具" })}</span>
                </button>
              </PageBarSlot>
            </div>
          </div>

          {moreToolsOpen ? (
            <AnchoredMenu
              anchor={moreToolsAnchorRef}
              setOpen={setMoreToolsOpen}
              label={t("mastery.moreTools", { defaultValue: "更多工具" })}
              testId="mastery-more-tools-menu"
              side="bottom"
              align="end"
              className="min-w-[230px]"
            >
              {!needsRouteRepair && headerMastered < headerTotal ? (
                <button
                  type="button"
                  role="menuitem"
                  data-testid="mastery-fast-track-btn"
                  disabled={!hydrated}
                  onClick={() => {
                    setMoreToolsOpen(false);
                    setPlacementOpen(true);
                  }}
                  className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[13px] text-[var(--foreground)] transition-colors hover:bg-[var(--accent)] disabled:opacity-50"
                >
                  <Zap className="h-3.5 w-3.5 text-[var(--primary)]" aria-hidden="true" />
                  <span>{t("closedLoop.placementBtn")}</span>
                </button>
              ) : null}
              <button
                type="button"
                role="menuitem"
                data-testid="path-open-cheatsheet-btn"
                onClick={() => {
                  setMoreToolsOpen(false);
                  setCheatsheetOpen(true);
                }}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[13px] text-[var(--foreground)] transition-colors hover:bg-[var(--accent)]"
              >
                <FileText className="h-3.5 w-3.5 text-[var(--primary)]" aria-hidden="true" />
                <span>{t("closedLoop.cheatsheetBtn")}</span>
              </button>
              {!needsRouteRepair && topic.next.knowledge_point_name ? (
                <button
                  type="button"
                  role="menuitem"
                  data-testid="mastery-ladder-trigger"
                  onClick={() => {
                    setMoreToolsOpen(false);
                    setLadderOpen((v) => !v);
                  }}
                  className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[13px] text-[var(--foreground)] transition-colors hover:bg-[var(--accent)]"
                >
                  <Sparkles className="h-3.5 w-3.5 text-[var(--primary)]" aria-hidden="true" />
                  <span>{t("closedLoop.ladderTriggerBtn")}</span>
                </button>
              ) : null}
              <button
                type="button"
                role="menuitem"
                data-testid="open-learner-profile-btn"
                onClick={() => {
                  setMoreToolsOpen(false);
                  setProfileDialogOpen(true);
                }}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[13px] text-[var(--foreground)] transition-colors hover:bg-[var(--accent)]"
              >
                <UserRound className="h-3.5 w-3.5 text-[var(--primary)]" aria-hidden="true" />
                <span>
                  {t("pedagogy.map.openLearnerProfile", {
                    defaultValue: "学习档案与目标",
                  })}
                </span>
              </button>
              {!needsRouteRepair && mainTab === "map" ? (
                <>
                  <div className="my-1 border-t border-[var(--border)]" />
                  <button
                    type="button"
                    role="menuitem"
                    data-testid={
                      mapSubView === "tree"
                        ? "knowledge-map-view-starmap"
                        : "knowledge-map-view-tree"
                    }
                    onClick={() => {
                      setMoreToolsOpen(false);
                      setMapSubView((prev) => (prev === "tree" ? "starmap" : "tree"));
                    }}
                    className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[13px] text-[var(--foreground)] transition-colors hover:bg-[var(--accent)]"
                  >
                    <Compass className="h-3.5 w-3.5 text-[var(--primary)]" aria-hidden="true" />
                    <span>
                      {mapSubView === "tree"
                        ? t("Star Map", { defaultValue: "掌握星图" })
                        : t("Prerequisite Tree", { defaultValue: "先修树" })}
                    </span>
                  </button>
                  <button
                    type="button"
                    role="menuitemcheckbox"
                    data-testid="exam-heatmap-toggle-btn"
                    aria-checked={heatmapEnabled}
                    onClick={() => {
                      setMoreToolsOpen(false);
                      setHeatmapEnabled((prev) => !prev);
                    }}
                    className="flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-[13px] text-[var(--foreground)] transition-colors hover:bg-[var(--accent)]"
                  >
                    <span className="inline-flex items-center gap-2">
                      <Flame className="h-3.5 w-3.5 text-[var(--primary)]" aria-hidden="true" />
                      <span>{t("examHeatmap.toggle.label", { defaultValue: "考情热力图" })}</span>
                    </span>
                    {heatmapEnabled ? (
                      <span className="text-xs font-medium text-[var(--primary)]">
                        {t("On", { defaultValue: "已开" })}
                      </span>
                    ) : null}
                  </button>
                  {atlasSubjectId === "u_calc" ? (
                    <button
                      type="button"
                      role="menuitem"
                      data-testid="exam-heatmap-m0-btn"
                      onClick={() => {
                        setMoreToolsOpen(false);
                        setM0DrawerOpen(true);
                      }}
                      className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[13px] text-[var(--foreground)] transition-colors hover:bg-[var(--accent)]"
                    >
                      <Sparkles className="h-3.5 w-3.5 text-[var(--primary)]" aria-hidden="true" />
                      <span>{t("examHeatmap.m0.quickBtn", { defaultValue: "基础补漏" })}</span>
                    </button>
                  ) : null}
                </>
              ) : null}
              {!needsRouteRepair && availableEditions.length > 0 && mainTab !== "outline" ? (
                <>
                  <div className="my-1 border-t border-[var(--border)]" />
                  <div className="px-2.5 py-1.5">
                    <div className="mb-1 flex items-center justify-between gap-2">
                      <label
                        htmlFor="mastery-more-edition-select"
                        className="flex items-center gap-1.5 text-[11.5px] font-medium text-[var(--muted-foreground)]"
                      >
                        <BookOpen className="h-3.5 w-3.5 text-[var(--primary)]" aria-hidden="true" />
                        <span>{t("Choose textbook")}</span>
                      </label>
                      <button
                        type="button"
                        data-testid="mastery-edition-open-btn"
                        aria-label={t("Textbook")}
                        onClick={() => {
                          setMainTab("outline");
                          setTopicView("edition");
                          setMoreToolsOpen(false);
                        }}
                        className="text-[11.5px] font-medium text-[var(--primary)] hover:underline"
                      >
                        {t("Chapter Outline", { defaultValue: "章节大纲" })}
                      </button>
                    </div>
                    <select
                      id="mastery-more-edition-select"
                      data-testid="mastery-edition-switcher"
                      aria-label={t("Choose textbook")}
                      value={selectedEditionId || availableEditions[0]?.edition_id || ""}
                      onChange={(event) => {
                        handleSelectEdition(event.target.value, {
                          openOutline: true,
                        });
                        setMoreToolsOpen(false);
                      }}
                      className="h-8 w-full cursor-pointer rounded-lg border border-[var(--border)] bg-[var(--background)] px-2 text-[12.5px] font-medium text-[var(--foreground)] focus:border-[var(--primary)] focus:outline-none"
                    >
                      {availableEditions.map((ed) => (
                        <option
                          key={ed.edition_id}
                          value={ed.edition_id}
                          className="bg-[var(--popover)] text-[var(--popover-foreground)]"
                        >
                          {zh
                            ? ed.edition_name_zh
                            : ed.edition_name_en || ed.edition_name_zh}
                        </option>
                      ))}
                    </select>
                  </div>
                </>
              ) : null}
              <div className="my-1 border-t border-[var(--border)]" />
              <button
                type="button"
                role="menuitem"
                onClick={(event) => {
                  setMoreToolsOpen(false);
                  openEditor(event.currentTarget);
                }}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[13px] text-[var(--foreground)] transition-colors hover:bg-[var(--accent)]"
              >
                <PencilRuler className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{t("Edit modules")}</span>
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={(event) => {
                  setMoreToolsOpen(false);
                  openConfirmation("reset", event.currentTarget);
                }}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[13px] text-[var(--foreground)] transition-colors hover:bg-[var(--accent)]"
              >
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{t("Reset progress")}</span>
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={(event) => {
                  setMoreToolsOpen(false);
                  openConfirmation("delete", event.currentTarget);
                }}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[13px] text-[var(--danger-text)] transition-colors hover:bg-destructive/10"
              >
                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{t("Delete topic")}</span>
              </button>
            </AnchoredMenu>
          ) : null}
        </header>

        {!needsRouteRepair && atlasSubjectId === "u_calc" && (
          <CalculusShortcuts
            workspaceId={topicWorkspaceId}
            editions={availableEditions}
            showingEdition={mainTab === "outline" && topicView === "edition"}
            selectedEdition={selectedEditionId}
            onSelectEdition={(id) => handleSelectEdition(id, { openOutline: true })}
            track={examTrack}
            onTrackChange={(track) => {
              setExamTrack(track);
              setMainTab("map");
              setMapSubView("tree");
              setHeatmapEnabled(true);
            }}
            heatmap={mainTab === "map" && mapSubView === "tree" && heatmapEnabled}
            onToggleHeatmap={() => {
              setHeatmapEnabled(mainTab !== "map" || mapSubView !== "tree" || !heatmapEnabled);
              setMainTab("map");
              setMapSubView("tree");
            }}
            onOpenSheet={() => setCheatsheetOpen(true)}
          />
        )}

        {/* Layer 2: Single Authoritative Continue Learning Bar */}
        <section className="dt-next-up mt-1">
          <div className="flex min-w-0 items-baseline gap-3">
            <span className="shrink-0 text-[12px] text-[var(--muted-foreground)]">
              {t("Next up")}
            </span>
            <div className="min-w-0">
              <div className="truncate text-[14px] font-medium text-[var(--foreground)]">
                {needsRouteRepair ? (
                  t("Design the outline")
                ) : topic.next.knowledge_point_name ? (
                  <InlineMathText text={topic.next.knowledge_point_name} />
                ) : (
                  t("Celebrate completion")
                )}
              </div>
              <p className="mt-0.5 truncate text-[12px] text-[var(--muted-foreground)]">
                {needsRouteRepair
                  ? t(
                      "This goal has no outline yet. Open a session and the tutor will design one with you.",
                    )
                  : nextCopy}
              </p>
            </div>
          </div>
          {needsRouteRepair ? (
            <button
              type="button"
              onClick={(event) => openEditor(event.currentTarget)}
              className="inline-flex h-9 shrink-0 items-center justify-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 text-[13px] font-medium text-[var(--primary-foreground)] transition hover:opacity-90"
            >
              <PencilRuler className="h-4 w-4" />
              {t("Add modules")}
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          ) : (
            <Link
              onClick={() => {
                if (topic.next.action === "review") {
                  setPendingPrompt(
                    masteryOpeningMessage("review", t as Translate, {
                      dueTitles: topic.next.knowledge_point_name
                        ? [topic.next.knowledge_point_name]
                        : [],
                    }),
                    MASTERY_OPENING_SCOPE,
                  );
                }
              }}
              href={
                continuationSessionId
                  ? existingMasterySessionRoute(
                      pathId,
                      continuationSessionId,
                      topicWorkspaceId,
                    )
                  : topic.next.action === "review"
                    ? scopedUrl(
                        masterySessionRoute(pathId, "review"),
                        topicWorkspaceId,
                      )
                    : masterySessionsRoute(pathId, undefined, topicWorkspaceId)
              }
              className="inline-flex h-9 shrink-0 items-center justify-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 text-[13px] font-medium text-[var(--primary-foreground)] transition hover:opacity-90"
            >
              {nextCta
                ? zh
                  ? nextCta.zh
                  : t(nextCta.en)
                : topic.session_count > 0
                  ? t("Continue learning")
                  : t("Begin first waypoint")}
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          )}
        </section>

        {ladderOpen && !needsRouteRepair && topic.next.knowledge_point_name && (
          <div data-testid="mastery-worked-example-ladder-section" className="mt-3">
            <WorkedExampleLadderCard
              kcId={topic.next.knowledge_point_id || ""}
              kcLabel={topic.next.knowledge_point_name}
              userPrompt={topic.next.knowledge_point_name}
              assistantAnswer={activeLadderAnswer}
              assessmentModality={activeLadderModality}
              pathId={pathId}
              materialId={
                activeLadderSource?.kind === "file" ||
                activeLadderSource?.kind === "book"
                  ? activeLadderSource.source_id
                  : undefined
              }
              onClose={() => setLadderOpen(false)}
              onCompleted={() => {
                void loadTopic();
                activity.refresh();
              }}
            />
          </div>
        )}

        {!needsRouteRepair && mainTab === "map" ? (
          <div className="mt-3 flex flex-col gap-4">
            {knowledgeMapLoading && !knowledgeMap ? (
              <div className="dt-panel min-h-48 items-center justify-center">
                <Loader2 className="h-5 w-5 animate-spin text-[var(--muted-foreground)]" />
              </div>
            ) : (
              (() => {
                const activeMap =
                  knowledgeMap ?? buildFallbackKnowledgeMap(topic);
                return mapSubView === "starmap" ? (
                  <MasteryStarMap
                    data={activeMap}
                    activeView={mapSubView}
                    onViewChange={setMapSubView}
                    onInspectUnitInTree={(unitId) => {
                      setSelectedTreeUnitId(unitId);
                      setMapSubView("tree");
                    }}
                  />
                ) : (
                  <ThreeColPrerequisiteTree
                    data={activeMap}
                    pathId={pathId}
                    sessionId={continuationSessionId || "new"}
                    workspaceId={topicWorkspaceId}
                    activeView={mapSubView}
                    onViewChange={setMapSubView}
                    initialUnitId={selectedTreeUnitId}
                    embeddedInDetailHeader
                    heatmapEnabled={heatmapEnabled}
                    heatmapTrack={atlasSubjectId === "u_calc" ? examTrack : undefined}
                    onHeatmapTrackChange={atlasSubjectId === "u_calc" ? setExamTrack : undefined}
                    onHeatmapToggle={setHeatmapEnabled}
                    m0DrawerOpen={m0DrawerOpen}
                    onM0DrawerOpenChange={setM0DrawerOpen}
                  />
                );
              })()
            )}
          </div>
        ) : !needsRouteRepair && mainTab === "schedule" ? (
          <div className="mt-4 flex flex-col gap-6">
            {weeklyPlanLoading && !weeklyPlanV2 ? (
              <div className="dt-panel min-h-48 items-center justify-center">
                <Loader2 className="h-5 w-5 animate-spin text-[var(--muted-foreground)]" />
              </div>
            ) : weeklyPlanV2 ? (
              <LearningCenterSchedulePanel
                pathId={pathId}
                initialPlan={weeklyPlanV2}
                workspaceId={topicWorkspaceId}
                onPlanChange={(nextPlan) => setWeeklyPlanV2(nextPlan)}
              />
            ) : (
              <div className="dt-panel flex flex-col items-center justify-center gap-3 p-6 text-center">
                <p className="text-[13px] text-[var(--muted-foreground)]">
                  {weeklyPlanError ||
                    t("phase1_ui.pacing.loadError", {
                      defaultValue: "无法载入学习计划",
                    })}
                </p>
                <button
                  type="button"
                  onClick={() => {
                    setWeeklyPlanLoading(true);
                    void fetchWeeklyPacingPlanV2(pathId, topicWorkspaceId)
                      .then((res) => {
                        setWeeklyPlanV2(res);
                        setWeeklyPlanError(null);
                      })
                      .catch(() => {})
                      .finally(() => setWeeklyPlanLoading(false));
                  }}
                  className="rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--primary)]"
                >
                  {t("Try again")}
                </button>
              </div>
            )}
          </div>
        ) : (
        <div className="mt-6 grid grid-cols-1 items-start gap-7 lg:mt-4 lg:min-h-0 lg:flex-1 lg:grid-cols-[minmax(0,1fr)_340px] lg:items-stretch">
          {needsRouteRepair ? (
            // A goal starts without an outline: the first session is where the
            // tutor asks about the learner and designs one with them. Writing
            // modules by hand is still possible, but it is the fallback now,
            // not the instruction.
            <section className="dt-panel min-h-72 items-center justify-center p-8 text-center">
              <PencilRuler className="h-9 w-9 text-[var(--mastery-route)]" />
              <h2 className="mt-4 text-lg font-semibold">
                {t("No outline yet")}
              </h2>
              <p className="mt-2 max-w-md text-sm leading-6 text-[var(--muted-foreground)]">
                {t(
                  "Open a session and the tutor will read your materials, ask what you already know and how much time you have, then design the outline with you.",
                )}
              </p>
              <Link
                onClick={() =>
                  setPendingPrompt(
                    masteryOpeningMessage("outline", t),
                    MASTERY_OPENING_SCOPE,
                  )
                }
                href={scopedUrl(
                  masterySessionRoute(pathId, "outline"),
                  topicWorkspaceId,
                )}
                className="mt-5 inline-flex h-10 items-center gap-2 rounded-xl bg-[var(--primary)] px-4 text-sm font-medium text-[var(--primary-foreground)] transition hover:opacity-90"
              >
                {t("Design the outline with the tutor")}
                <ArrowRight className="h-4 w-4" />
              </Link>
              <button
                type="button"
                onClick={(event) => openEditor(event.currentTarget)}
                className="mt-3 inline-flex h-9 items-center gap-2 rounded-xl px-3 text-[13px] text-[var(--muted-foreground)] transition hover:bg-[var(--accent)] hover:text-[var(--foreground)]"
              >
                <PencilRuler className="h-3.5 w-3.5" />
                {t("Write the modules myself")}
              </button>
            </section>
          ) : (
            <div className="flex min-w-0 flex-col gap-5 lg:h-full lg:min-h-0 lg:gap-3">
              {/* The three things a mastery goal owns — outline, review plan,
                  sessions — are named the same way and sit at the same level,
                  so the page reads as one goal's assets rather than a map with
                  two widgets hanging off it. */}
              <div
                role="group"
                aria-label={t("Mastery outline")}
                className="flex flex-wrap items-center justify-between gap-3"
              >
                <h2 className="shrink-0 px-2.5 text-[13px] font-semibold text-[var(--foreground)]">
                  {t("Mastery outline")}
                </h2>
                {mainTab === "outline" && (
                  availableEditions.length > 0 ? atlasSubjectId !== "u_calc" : atlasSubjectId && editionError
                ) ? (
                  <div className="ml-auto flex min-w-36 flex-1 justify-end">
                    {availableEditions.length > 0 ? (
                      <div className="inline-flex h-9 min-w-0 max-w-full items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] pl-2 pr-1 text-[12.5px] font-medium text-[var(--foreground)] transition-colors focus-within:border-[var(--primary)]">
                        <button
                          type="button"
                          data-testid="mastery-edition-open-btn"
                          aria-label={t("Textbook")}
                          onClick={() => {
                            setMainTab("outline");
                            setTopicView("edition");
                          }}
                          className="inline-flex h-6 w-6 shrink-0 cursor-pointer items-center justify-center rounded-md text-[var(--primary)] transition-colors hover:bg-[var(--accent)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                        >
                          <BookOpen size={14} aria-hidden="true" />
                        </button>
                        <select
                          data-testid="mastery-edition-switcher"
                          aria-label={t("Choose textbook")}
                          title={activeEditionTitle}
                          value={activeEditionId}
                          onChange={(event) =>
                            handleSelectEdition(event.target.value, {
                              openOutline: true,
                            })
                          }
                          className="h-full min-w-0 max-w-[260px] cursor-pointer truncate whitespace-nowrap bg-transparent pl-0.5 pr-7 text-[12.5px] font-medium text-[var(--foreground)] focus:outline-none sm:max-w-[320px]"
                        >
                          {availableEditions.map((ed) => (
                            <option
                              key={ed.edition_id}
                              value={ed.edition_id}
                              className="bg-[var(--popover)] text-[var(--popover-foreground)]"
                            >
                              {zh
                                ? ed.edition_name_zh
                                : ed.edition_name_en || ed.edition_name_zh}
                            </option>
                          ))}
                        </select>
                      </div>
                    ) : (
                      <button
                        type="button"
                        data-testid="mastery-edition-toolbar-retry"
                        onClick={() => setEditionReloadNonce((n) => n + 1)}
                        className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--primary)] transition-colors hover:border-[var(--primary)]"
                      >
                        <BookOpen size={14} aria-hidden="true" />
                        <span>{t("Try again")}</span>
                      </button>
                    )}
                  </div>
                ) : null}
                <div className="flex flex-wrap items-center gap-0.5 rounded-lg bg-[var(--muted)] p-0.5">
                  {(
                    [
                      ...(availableEditions.length > 0
                        ? ([["edition", BookOpen, t("Textbook")]] as const)
                        : []),
                      ["outline", List, t("Outline")],
                      ["board", LayoutGrid, t("Board")],
                    ] as const
                  ).map(([value, Icon, label]) => (
                    <button
                      key={value}
                      type="button"
                      data-testid={`mastery-outline-mode-${value}`}
                      onClick={() => setTopicView(value)}
                      aria-pressed={topicView === value}
                      className={`flex h-8 items-center gap-1.5 rounded-md px-2.5 text-xs font-medium transition ${
                        topicView === value
                          ? "bg-[var(--background)] text-[var(--foreground)] shadow-sm"
                          : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                      }`}
                    >
                      <Icon className="h-3.5 w-3.5" />
                      {label}
                    </button>
                  ))}
                </div>
                {topicView === "board" && boardError && (
                  <button
                    type="button"
                    onClick={() => setBoardRequestNonce((nonce) => nonce + 1)}
                    className="text-xs font-medium text-[var(--primary)] hover:underline"
                  >
                    {t("Try again")}
                  </button>
                )}
              </div>
              {/* The outline is the tall thing on this page, so it is the one
                  that scrolls. Everything else keeps its place. */}
              <div
                data-testid="mastery-outline-scroll"
                className={`min-h-0 min-w-0 lg:flex-1 ${
                  topicView === "board"
                    ? "flex flex-col lg:min-h-[260px]"
                    : "lg:overflow-y-auto lg:scroll-pb-28 lg:pr-1 lg:pb-28"
                }`}
              >
                {topicView === "edition" && availableEditions.length > 0 ? (
                  <TextbookEditionOutlinePanel
                    pathId={pathId}
                    sessionId={continuationSessionId || "new"}
                    workspaceId={topicWorkspaceId}
                    editions={availableEditions}
                    selectedEditionId={
                      selectedEditionId ||
                      availableEditions[0]?.edition_id ||
                      ""
                    }
                    onSelectEdition={(nextId) => handleSelectEdition(nextId)}
                    editionOutline={editionOutline}
                    loading={editionLoading}
                    error={editionError}
                    onRetry={() => setEditionReloadNonce((n) => n + 1)}
                  />
                ) : topicView === "outline" ? (
                <ModuleOutline
                  key={topic.path_id}
                  topic={topic}
                  revision={Math.max(topic.path_revision, activity.revision)}
                  selectedId={selectedId}
                  zh={zh}
                  onSelect={setSelectedId}
                  onOverride={handleOverride}
                />
              ) : board ? (
                <LearningBoard
                  pathId={pathId}
                  modules={board.modules}
                  revision={Math.max(topic.path_revision, activity.revision)}
                  zh={zh}
                  onStartTutoring={startBoardTutoring}
                />
              ) : boardError ? (
                <p className="dt-panel p-6 text-center text-sm text-[var(--muted-foreground)]">
                  {t("The learning board could not be loaded")}
                </p>
              ) : (
                <div className="dt-panel min-h-40 items-center justify-center">
                  <Loader2 className="h-5 w-5 animate-spin text-[var(--muted-foreground)]" />
                </div>
              )}
              </div>
              <ReviewTrail
                reviews={topic.reviews}
                desiredRetention={
                  topic.review_settings?.desired_retention ??
                  topic.reviews[0]?.desired_retention ??
                  0.9
                }
                retentionBusy={retentionBusy}
                retentionError={retentionError}
                onRetentionChange={(value) => void handleRetentionChange(value)}
                strategies={strategies}
                selectedStrategyId={
                  topic.review_settings?.strategy?.template_id ?? ""
                }
                strategyLoading={strategiesLoading}
                strategyError={strategiesError}
                strategyBusy={strategyBusy}
                onStrategyChange={(value) => void handleStrategyChange(value)}
                onRetryStrategies={() => void loadStrategies()}
                onStrategySave={handleStrategySave}
                onStrategyDuplicate={handleStrategyDuplicate}
                onStrategyDelete={handleStrategyDelete}
                zh={zh}
                onSelect={(objectiveId) => {
                  setSelectedId(objectiveId);
                  if (topicView !== "outline") {
                    setTopicView("outline");
                  }
                  requestAnimationFrame(() => {
                    document
                      .getElementById("mastery-outline-start")
                      ?.scrollIntoView({
                        behavior: window.matchMedia(
                          "(prefers-reduced-motion: reduce)",
                        ).matches
                          ? "auto"
                          : "smooth",
                      });
                  });
                }}
                onStartReview={startReview}
              />
            </div>
          )}
          <div className="flex min-w-0 flex-col gap-5 lg:h-full lg:min-h-0 lg:gap-3">
            <SessionCamp
              pathId={pathId}
              workspaceId={topicWorkspaceId}
              sessions={sessions}
              loading={sessionsLoading}
              stale={sessionsError}
              onRetry={() => void loadSessions()}
              zh={zh}
            />
          </div>
        </div>
        )}
      </PageContainer>
      {cheatsheetOpen ? (
        <ExamCheatsheetModal
          open={cheatsheetOpen}
          pathId={pathId}
          courseFilter={topic.atlas_subject_id || undefined}
          onClose={() => setCheatsheetOpen(false)}
        />
      ) : null}
      {editorOpen && (
        <EditTopicRouteDialog
          topic={topic}
          returnFocusRef={editorTriggerRef}
          onClose={() => setEditorOpen(false)}
          onSaved={(next) => {
            setTopic(next);
            setSelectedId(null);
            setEditorOpen(false);
            activity.refresh();
          }}
        />
      )}
      {confirmAction === "reset" && (
        <ConfirmDialog
          title={t("Reset learning progress?")}
          description={t(
            "Modules and knowledge points stay. Mastery evidence, pending questions, and review schedules will be cleared.",
          )}
          confirmLabel={t("Confirm reset")}
          cancelLabel={t("Cancel")}
          busy={mutationBusy}
          returnFocusRef={confirmTriggerRef}
          onConfirm={() => void handleReset()}
          onClose={() => setConfirmAction(null)}
        />
      )}
      {confirmAction === "delete" && (
        <ConfirmDialog
          title={t("Permanently delete this topic?")}
          description={t(
            "The map, evidence, review schedule, and linked records will be deleted. This cannot be undone.",
          )}
          confirmLabel={t("Delete permanently")}
          cancelLabel={t("Cancel")}
          destructive
          busy={mutationBusy}
          returnFocusRef={confirmTriggerRef}
          onConfirm={() => void handleDelete()}
          onClose={() => setConfirmAction(null)}
        />
      )}
      <FastTrackPlacementModal
        pathId={pathId}
        subjectName={displayName}
        open={placementOpen}
        onClose={() => setPlacementOpen(false)}
        onApplied={() => {
          void loadTopic();
          setBoardRequestNonce((n) => n + 1);
          setEditionReloadNonce((n) => n + 1);
        }}
      />
      <Dialog
        open={profileDialogOpen}
        title={t("masteryProfile.cardTitle", {
          defaultValue: "学习画像与辅导偏好",
        })}
        size="lg"
        closeLabel={t("Close")}
        onClose={() => setProfileDialogOpen(false)}
      >
        <LearnerProfileCard
          profile={topic.learner_profile}
          gradeBand={topic.grade_band}
          atlasSubjectId={topic.atlas_subject_id}
          placementCompleted={topic.placement_completed}
          placementExemptedCount={topic.placement_exempted_count}
          weakPrereqCount={topic.weak_prereq_count}
          onSaveProfile={handleSaveProfile}
          onOpenPlacement={() => {
            setProfileDialogOpen(false);
            setPlacementOpen(true);
          }}
        />
      </Dialog>
    </div>
  );
}
