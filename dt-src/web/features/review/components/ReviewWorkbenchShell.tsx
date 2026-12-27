"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useTranslation } from "react-i18next";
import {
  Camera,
  Check,
  Download,
  FileUp,
  Headphones,
  MoreHorizontal,
  PanelLeftOpen,
  X,
} from "lucide-react";
import { useChatWorkspaces } from "@/hooks/useChatWorkspaces";
import {
  setSubjectFocusScope,
  SUBJECT_FOCUS_ALL,
} from "@/hooks/useSubjectFocusScope";
import { findStemAtlasSubject } from "@/features/pedagogy/data/stem-atlas-catalog";
import { formatReadableKcLabel } from "@/lib/kc-labels";
import {
  invalidateDedupedFetch,
  subscribeFocusRevalidate,
} from "@/lib/focus-revalidate";
import {
  activeWorkspaceId,
  navigateTask,
  scopedUrl,
  workspaceIdOf,
} from "@/lib/workspace-scope";
import {
  getPracticeQueue,
  getPracticeSummary,
  getUnifiedTodayQueue,
  prepareDailySession,
  updatePracticeStudyTarget,
  type DailySessionPrepareResponse,
  type Phase2LessonInfo,
  type PracticeRef,
  type PracticeSummary,
  type UnifiedTodayQueue,
} from "@/lib/practice-api";
import {
  batchDecideStagedCards,
  decideStagedCard,
  fetchReviewReminderPrefs,
  fetchStagedCards,
  syncReviewReminderCalendar,
  undoAutoEnqueuedCard,
  updateReviewReminderPrefs,
  type ReviewReminderPrefs,
  type StagedCardListResponse,
} from "@/lib/closed-loop-api";
import { LearningErrorState, LearningShell } from "@/components/learning/LearningShell";
import { useLearningCreation } from "@/components/learning/LibraryWorkspace";
import { useCreateRequest } from "@/components/learning/create-request";
import { PracticeSession } from "@/components/learning/practice/PracticeSession";
import { useCognitiveProfile } from "@/features/pedagogy/store/cognitive-profile-store";
import Tooltip from "@/shared/ui/Tooltip";
import { AnchoredMenu } from "@/shared/ui/AnchoredMenu";
import { ReviewScopeTree } from "./ReviewScopeTree";
import { TodayReviewTab } from "./TodayReviewTab";
import {
  encodeReviewScopeToSearchParams,
  hasNarrowReviewScope,
  parseReviewScopeFromSearchParams,
  toApiScopeFilterParams,
  VALID_REVIEW_TABS,
  type ReviewPracticeMode,
  type ReviewScope,
  type ReviewTab,
} from "../model/review-scope";
import {
  getScopedPracticeQueue,
  getScopedPracticeSummary,
  getSubjectsOverview,
  getWorkbenchBootstrap,
  invalidateReviewOverviewCache,
  prepareScopedDailySession,
  readCachedScopedPracticeSummary,
  readCachedSubjectsOverview,
  scopedPracticeSummaryCacheKey,
  type PreReviewPitfallCardPayload,
  type SubjectOverviewNode,
  type SubjectsOverviewResponse,
} from "../transport/review-workbench-api";
import { withClientCache } from "@/lib/client-cache";

const PracticeImport = dynamic(
  () =>
    import("@/components/learning/practice/PracticeImport").then(
      (m) => m.PracticeImport,
    ),
  { ssr: false },
);
const PracticeExportModal = dynamic(
  () =>
    import("@/components/learning/practice/PracticeExportModal").then(
      (m) => m.PracticeExportModal,
    ),
  { ssr: false },
);
const ActivePauseAudioModal = dynamic(
  () => import("@/components/learning/practice/ActivePauseAudioModal"),
  { ssr: false },
);
const ReviewSubjectDiagnosisPanel = dynamic(
  () =>
    import("./ReviewSubjectDiagnosisPanel").then(
      (m) => m.ReviewSubjectDiagnosisPanel,
    ),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="min-h-[520px] space-y-5"
      >
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-5">
          {[0, 1, 2, 3, 4].map((idx) => (
            <div
              key={idx}
              className={`h-[88px] rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-3.5 ${
                idx === 4 ? "col-span-2 sm:col-span-1" : ""
              }`}
            >
              <div className="h-3.5 w-20 animate-pulse rounded bg-[var(--secondary)] motion-reduce:animate-none" />
              <div className="mt-2.5 h-6 w-14 animate-pulse rounded bg-[var(--muted)] motion-reduce:animate-none" />
            </div>
          ))}
        </div>
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {[0, 1].map((idx) => (
            <div
              key={idx}
              className="h-[280px] rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4"
            >
              <div className="h-4 w-36 animate-pulse rounded bg-[var(--secondary)] motion-reduce:animate-none" />
              <div className="mt-4 h-[200px] w-full animate-pulse rounded-lg bg-[var(--muted)] motion-reduce:animate-none" />
            </div>
          ))}
        </div>
      </div>
    ),
  },
);
const PracticeHistoryTimeline = dynamic(
  () =>
    import("./PracticeHistoryTimeline").then(
      (m) => m.PracticeHistoryTimeline,
    ),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="min-h-[360px] space-y-3"
      >
        <div className="h-10 w-64 animate-pulse rounded-[var(--dt-radius-md)] bg-[var(--secondary)] motion-reduce:animate-none" />
        {[0, 1, 2, 3].map((idx) => (
          <div
            key={idx}
            className="h-[72px] rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-3.5"
          >
            <div className="h-4 w-48 animate-pulse rounded bg-[var(--secondary)] motion-reduce:animate-none" />
            <div className="mt-2 h-3.5 w-3/4 animate-pulse rounded bg-[var(--muted)] motion-reduce:animate-none" />
          </div>
        ))}
      </div>
    ),
  },
);
const QuestionAttemptDrawer = dynamic(
  () =>
    import("./QuestionAttemptDrawer").then((m) => m.QuestionAttemptDrawer),
  { ssr: false },
);
const QuestionBankSection = dynamic(
  () => import("@/components/space/question-bank/QuestionBankSection"),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="min-h-[360px] space-y-4"
      >
        <div className="h-10 w-full animate-pulse rounded-[var(--dt-radius-md)] bg-[var(--secondary)] motion-reduce:animate-none" />
        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          {[0, 1, 2].map((idx) => (
            <div
              key={idx}
              className="h-[180px] rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-4"
            >
              <div className="h-4 w-32 animate-pulse rounded bg-[var(--secondary)] motion-reduce:animate-none" />
              <div className="mt-3 h-20 w-full animate-pulse rounded-lg bg-[var(--muted)] motion-reduce:animate-none" />
            </div>
          ))}
        </div>
      </div>
    ),
  },
);
const AdaptivePlacementDialog = dynamic(
  () =>
    import("@/features/pedagogy/components/AdaptivePlacementDialog").then(
      (m) => m.AdaptivePlacementDialog,
    ),
  { ssr: false },
);
const LazyPreReviewPitfallCard = dynamic(
  () =>
    import("@/features/mistake-triage/components/PreReviewPitfallCard").then(
      (m) => m.PreReviewPitfallCard,
    ),
  { ssr: false },
);
const Calc300Arena = dynamic(
  () =>
    import("@/features/calc-drill/components/Calc300Arena").then(
      (m) => m.Calc300Arena,
    ),
  {
    ssr: false,
    loading: () => (
      <div aria-hidden="true" className="min-h-[360px] space-y-4">
        <div className="h-12 w-full animate-pulse rounded-[var(--dt-radius-lg)] bg-[var(--secondary)] motion-reduce:animate-none" />
        <div className="h-[240px] w-full animate-pulse rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] motion-reduce:animate-none" />
      </div>
    ),
  },
);
const CalcWeaknessRadar = dynamic(
  () =>
    import("@/features/calc-drill/components/CalcWeaknessRadar").then(
      (m) => m.CalcWeaknessRadar,
    ),
  { ssr: false },
);
const FsrsMemoryBentoSection = dynamic(
  () =>
    import("./FsrsMemoryBentoSection").then(
      (m) => m.FsrsMemoryBentoSection,
    ),
  {
    ssr: false,
    loading: () => (
      <div aria-hidden="true" className="min-h-[240px] space-y-4">
        <div className="h-[180px] w-full animate-pulse rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] motion-reduce:animate-none" />
      </div>
    ),
  },
);

export function ReviewWorkbenchShell() {
  const { t, i18n } = useTranslation();
  const { effectiveUiPreset } = useCognitiveProfile();
  const isFocusedStudySurface = effectiveUiPreset === "focused_study";
  const router = useRouter();
  const search = useSearchParams();

  const parsedLimit = Number(search.get("limit"));
  const roundLimit =
    Number.isInteger(parsedLimit) && parsedLimit > 0 ? parsedLimit : undefined;
  const autostartDaily = search.get("autostart") === "daily";
  const autostartWorkspace = autostartDaily ? workspaceIdOf(search) : null;
  const { workspaces } = useChatWorkspaces();

  const [reviewScope, setReviewScope] = useState<ReviewScope>(() => {
    const initial = parseReviewScopeFromSearchParams(search);
    if (autostartWorkspace !== null) {
      return { ...initial, workspace: autostartWorkspace };
    }
    if (search.has("view") && !search.has("tab")) {
      return { ...initial, workspace: "*" };
    }
    if (!search.has("workspace")) {
      const explicitWs = workspaceIdOf(search);
      if (explicitWs !== null) {
        return { ...initial, workspace: explicitWs || "*" };
      }
      return { ...initial, workspace: "*" };
    }
    return initial;
  });
  const [practiceMode, setPracticeMode] = useState<ReviewPracticeMode>("interleaved");
  const calcTrack = reviewScope.calcTrack ?? "M1";
  const [calcRadarRefreshKey, setCalcRadarRefreshKey] = useState(0);

  const workspaceScope = reviewScope.workspace ?? "*";
  const selectedScope = useRef(workspaceScope);
  const reminderWorkspace =
    workspaceScope === "*" ? activeWorkspaceId() : workspaceScope;

  const [overview, setOverview] = useState<SubjectsOverviewResponse | null>(
    () => readCachedSubjectsOverview({ workspaceId: workspaceScope }) ?? null,
  );
  const [overviewLoading, setOverviewLoading] = useState(false);
  const [mobileTreeOpen, setMobileTreeOpen] = useState(false);

  const [summary, setSummary] = useState<PracticeSummary | null>(() => {
    const initialNarrow = hasNarrowReviewScope(reviewScope);
    return (
      readCachedScopedPracticeSummary(
        initialNarrow ? toApiScopeFilterParams(reviewScope) : {},
        workspaceScope,
      ) ?? null
    );
  });
  const [targetOpen, setTargetOpen] = useState(false);
  const [examDateDraft, setExamDateDraft] = useState("");
  const [budgetDraft, setBudgetDraft] = useState(20);
  const [newPerDayDraft, setNewPerDayDraft] = useState(15);
  const [savingTarget, setSavingTarget] = useState(false);
  const [boostingNew, setBoostingNew] = useState(false);
  const [stagedInbox, setStagedInbox] = useState<StagedCardListResponse | null>(
    null,
  );
  const [stagedBusy, setStagedBusy] = useState<string | null>(null);
  const [reminderState, setReminderState] = useState<{
    workspaceId: string;
    prefs: ReviewReminderPrefs;
  } | null>(null);
  const reminderPrefs =
    reminderState?.workspaceId === reminderWorkspace ? reminderState.prefs : null;
  const [reminderOpen, setReminderOpen] = useState(false);
  const [reminderTimeDraft, setReminderTimeDraft] = useState("20:00");
  const [reminderBusy, setReminderBusy] = useState(false);
  const [unifiedQueue, setUnifiedQueue] = useState<UnifiedTodayQueue | null>(
    null,
  );
  const [preReviewPitfall, setPreReviewPitfall] =
    useState<PreReviewPitfallCardPayload | null>(null);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const [session, setSession] = useState<PracticeRef[] | null>(null);
  const [sessionCramOnly, setSessionCramOnly] = useState(false);
  const [sessionPhase2, setSessionPhase2] = useState<Phase2LessonInfo | null>(
    null,
  );
  const [sessionCounts, setSessionCounts] = useState<
    DailySessionPrepareResponse["counts"] | null
  >(null);
  const [starting, setStarting] = useState(false);
  const [importing, setImporting] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [exportDefaultScope, setExportDefaultScope] = useState<
    "mistakes" | "due" | "all"
  >("mistakes");
  const [exportScopeOverride, setExportScopeOverride] = useState<{
    subjectId?: string;
    moduleId?: string;
  } | null>(null);
  const [exportInitialReturn, setExportInitialReturn] = useState(false);
  const [audioBriefOpen, setAudioBriefOpen] = useState(false);
  const [moreToolsOpen, setMoreToolsOpen] = useState(false);
  const [drawerEntryId, setDrawerEntryId] = useState<number | null>(() => {
    const initial = parseReviewScopeFromSearchParams(search);
    return initial.tab === "history" ? initial.questionId : null;
  });
  const [drawerWorkspaceId, setDrawerWorkspaceId] = useState<string | undefined>(
    undefined,
  );
  const [placementTarget, setPlacementTarget] = useState<SubjectOverviewNode | null>(
    null,
  );
  const [scrolledHeader, setScrolledHeader] = useState(false);

  const moreToolsBtnRef = useRef<HTMLButtonElement>(null);
  useCreateRequest(() => setImporting(true));
  const [notice, setNotice] = useState("");
  const sequence = useRef(0);
  const todayLoadedScopeRef = useRef<string | null>(null);
  const activeTabRef = useRef(reviewScope.tab);
  useEffect(() => {
    activeTabRef.current = reviewScope.tab;
  }, [reviewScope.tab]);
  const creation = useLearningCreation(() => setImporting(true));

  const narrowScope = hasNarrowReviewScope(reviewScope);

  const updateUrlFromScope = useCallback(
    (next: ReviewScope) => {
      setReviewScope(next);
      const encoded = encodeReviewScopeToSearchParams(next);
      const qs = encoded.toString();
      router.replace?.(`/learning/practice${qs ? `?${qs}` : ""}`, {
        scroll: false,
      });
    },
    [router],
  );

  const loadTodayTabData = useCallback(
    async (requestSeq?: number) => {
      const seq = requestSeq ?? sequence.current;
      todayLoadedScopeRef.current = workspaceScope;
      void fetchStagedCards(12)
        .then((staged) => {
          if (seq === sequence.current) setStagedInbox(staged);
        })
        .catch(() => {});
      void Promise.resolve(getUnifiedTodayQueue?.(workspaceScope))
        .then((uq) => {
          if (seq === sequence.current && uq) {
            setUnifiedQueue(uq);
          }
        })
        .catch(() => {});
      void Promise.resolve(fetchReviewReminderPrefs?.(reminderWorkspace))
        .then((prefs) => {
          if (seq === sequence.current && prefs) {
            setReminderState({ workspaceId: reminderWorkspace, prefs });
            setReminderTimeDraft(prefs.reminder_time || "20:00");
          }
        })
        .catch(() => {});
    },
    [reminderWorkspace, workspaceScope],
  );

  const refreshLegacy = useCallback(
    async (request: number, force: boolean, summaryForce: boolean) => {
      void Promise.resolve(
        getSubjectsOverview?.({ workspaceId: workspaceScope, force }),
      )
        .then((ov) => {
          if (request === sequence.current && ov && Array.isArray(ov.custom_subjects)) {
            setOverview(ov);
          }
        })
        .catch(() => {})
        .finally(() => {
          if (request === sequence.current) setOverviewLoading(false);
        });

      if ((force || todayLoadedScopeRef.current !== workspaceScope) && activeTabRef.current === "today") {
        void loadTodayTabData(request);
      }

      try {
        const next = narrowScope
          ? await getScopedPracticeSummary(
              toApiScopeFilterParams(reviewScope),
              workspaceScope,
              { force: summaryForce },
            )
          : await withClientCache(
              scopedPracticeSummaryCacheKey({}, workspaceScope),
              () => getPracticeSummary("", workspaceScope),
              { force: summaryForce, ttlMs: 15_000, scope: "account" },
            );
        if (request !== sequence.current) return;
        setSummary(next);
        setError(
          next.unavailable_workspaces?.length
            ? t("Some workspaces could not be loaded. Available content is shown.")
            : "",
        );
      } catch (err) {
        if (request === sequence.current) {
          setError(err instanceof Error ? err.message : String(err));
        }
      }
    },
    [loadTodayTabData, narrowScope, reviewScope, t, workspaceScope],
  );

  const refresh = useCallback(
    async ({
      force = false,
      summaryForce = force,
    }: { force?: boolean; summaryForce?: boolean } = {}) => {
      const request = ++sequence.current;
      if (force) {
        invalidateReviewOverviewCache?.();
        invalidateDedupedFetch?.("unified-today-queue:");
        todayLoadedScopeRef.current = null;
      }
      const cachedOv = force
        ? undefined
        : readCachedSubjectsOverview?.({ workspaceId: workspaceScope });
      if (!cachedOv) {
        setOverviewLoading(true);
      } else {
        setOverview(cachedOv);
      }

      const includeToday = activeTabRef.current === "today";
      if (typeof getWorkbenchBootstrap === "function") {
        if (includeToday) {
          todayLoadedScopeRef.current = workspaceScope;
        }
        try {
          const boot = await getWorkbenchBootstrap(
            narrowScope ? toApiScopeFilterParams(reviewScope) : {},
            {
              workspaceId: workspaceScope,
              allWorkspaces: workspaceScope === "*",
              stagedLimit: 12,
              includeToday,
              force,
              useFallback: false,
            },
          );
          if (request !== sequence.current) return;
          if (
            boot.subjects_overview &&
            Array.isArray(boot.subjects_overview.custom_subjects)
          ) {
            setOverview(boot.subjects_overview);
          }
          setOverviewLoading(false);
          setSummary(boot.practice_summary);
          setError(
            boot.practice_summary?.unavailable_workspaces?.length
              ? t("Some workspaces could not be loaded. Available content is shown.")
              : "",
          );
          if (includeToday) {
            todayLoadedScopeRef.current = workspaceScope;
            if (boot.staged_cards) setStagedInbox(boot.staged_cards);
            if (boot.today_queue) setUnifiedQueue(boot.today_queue);
            setPreReviewPitfall(boot.pre_review_pitfall ?? null);
            if (boot.reminder_prefs) {
              setReminderState({
                workspaceId: reminderWorkspace,
                prefs: boot.reminder_prefs,
              });
              setReminderTimeDraft(boot.reminder_prefs.reminder_time || "20:00");
            }
          }
          return;
        } catch (err) {
          if (request !== sequence.current) return;
          if (includeToday) {
            todayLoadedScopeRef.current = null;
          }
          const status =
            err && typeof err === "object" && "status" in err
              ? (err as { status?: unknown }).status
              : undefined;
          if (status === 401 || status === 403) {
            setOverviewLoading(false);
            setError(err instanceof Error ? err.message : String(err));
            return;
          }
        }
      }

      await refreshLegacy(request, force, summaryForce);
    },
    [narrowScope, refreshLegacy, reminderWorkspace, reviewScope, t, workspaceScope],
  );

  useEffect(() => {
    if (session) return;
    void refresh({ force: false, summaryForce: true });
    const timer = window.setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      void refresh({ force: false, summaryForce: false });
    }, 60000);
    const unsubFocus = subscribeFocusRevalidate(
      `review-home:${workspaceScope}`,
      () => refresh({ force: false, summaryForce: true }),
      { cooldownMs: 60_000 },
    );
    return () => {
      // eslint-disable-next-line react-hooks/exhaustive-deps
      sequence.current++;
      window.clearInterval(timer);
      unsubFocus();
    };
  }, [refresh, session, workspaceScope]);

  useEffect(() => {
    if (session || reviewScope.tab !== "today") return;
    if (todayLoadedScopeRef.current === workspaceScope) return;
    void loadTodayTabData();
  }, [loadTodayTabData, reviewScope.tab, session, workspaceScope]);

  const effectiveLimit = roundLimit ?? (summary?.daily_budget || undefined);
  const isOverviewNoDebt = Boolean(summary?.overview_only_no_debt);
  const isPaperQueueRef = (kcId?: string | null, kcLabel?: string | null) =>
    /^paper:/i.test(String(kcId || "")) || /^paper:/i.test(String(kcLabel || ""));

  const visibleAutoEnqueuedItems = (stagedInbox?.auto_enqueued_items ?? []).filter(
    (card) => !isPaperQueueRef(card.knowledge_point_id),
  );
  const visibleStagedItems = (stagedInbox?.items ?? []).filter(
    (card) => !isPaperQueueRef(card.knowledge_point_id),
  );

  const start = async (
    requestScope = workspaceScope,
    overrideLimit?: number,
    allowManualOverride = false,
    targetedOverride?: {
      subjectId?: string;
      moduleId?: string;
      misconceptionCode?: string;
    },
  ) => {
    if (starting) return;
    setStarting(true);
    const runLimit =
      overrideLimit && overrideLimit > 0 ? overrideLimit : effectiveLimit;
    const useScoped = Boolean(
      targetedOverride || (narrowScope && practiceMode === "targeted"),
    );
    const scopeParams = targetedOverride
      ? {
          subject_id: targetedOverride.subjectId,
          module_id: targetedOverride.moduleId,
          misconception_code: targetedOverride.misconceptionCode,
        }
      : toApiScopeFilterParams(reviewScope);

    try {
      let prepared: DailySessionPrepareResponse | null = null;
      if (
        useScoped ||
        ((autostartDaily || (!roundLimit && !overrideLimit)) &&
          typeof prepareDailySession === "function")
      ) {
        try {
          if (useScoped) {
            prepared =
              (await prepareScopedDailySession(
                {
                  ...scopeParams,
                  mode: "targeted",
                  limit: runLimit,
                  language: i18n.language || "zh",
                  all_workspaces: requestScope === "*",
                  allow_manual_review_override: allowManualOverride,
                },
                requestScope,
              )) ?? null;
          } else {
            prepared =
              (await (allowManualOverride
                ? prepareDailySession(
                    requestScope,
                    runLimit,
                    i18n.language || "zh",
                    true,
                  )
                : prepareDailySession(
                    requestScope,
                    runLimit,
                    i18n.language || "zh",
                  ))) ?? null;
          }
        } catch {
          prepared = null;
        }
      }

      if (prepared && Array.isArray(prepared.questions) && prepared.questions.length > 0) {
        setSessionPhase2(prepared.phase2_new_lesson ?? null);
        setSessionCounts(prepared.counts ?? null);
        setSession(
          (runLimit ? prepared.questions.slice(0, runLimit) : prepared.questions).map(
            (row) => ({
              id: row.entry.id,
              content_workspace_id: row.content_workspace_id,
              content_workspace_name: row.content_workspace_name,
            }),
          ),
        );
        return;
      }

      if (prepared?.overview_only_no_debt && !allowManualOverride) {
        setNotice(t("goalPlan.l0ZeroDebtPracticeNotice"));
        return;
      }

      if (prepared?.phase2_new_lesson) {
        const requestWorkspace = requestScope === "*" ? "" : requestScope;
        navigateTask(
          scopedUrl(prepared.phase2_new_lesson.href, requestWorkspace),
          router.push,
        );
        return;
      }

      const rows = useScoped
        ? await getScopedPracticeQueue(scopeParams, {
            workspaceId: requestScope,
            limit: runLimit,
            allowManualOverride,
            mode: "targeted",
          })
        : allowManualOverride
          ? await getPracticeQueue("", requestScope, runLimit, true)
          : await getPracticeQueue("", requestScope, runLimit);

      if (rows.length) {
        setSessionPhase2(prepared?.phase2_new_lesson ?? null);
        setSessionCounts(null);
        setSession(
          (runLimit ? rows.slice(0, runLimit) : rows).map((row) => ({
            id: row.entry.id,
            content_workspace_id: row.content_workspace_id,
            content_workspace_name: row.content_workspace_name,
          })),
        );
      } else if (isOverviewNoDebt && !allowManualOverride) {
        setNotice(t("goalPlan.l0ZeroDebtPracticeNotice"));
        void refresh();
      } else if (
        summary?.vacation_active &&
        (summary?.vacation_daily_cap ?? 0) === 0 &&
        !allowManualOverride
      ) {
        setNotice(
          t("reviewWorkbench.vacation.pausedStartNotice", {
            defaultValue:
              "当前处于休假全休保护中；如需热身可点「轻量 5 分钟」或提前复工。",
          }),
        );
        void refresh();
      } else {
        setNotice(
          t("You are caught up. Come back when your next reviews are due."),
        );
        void refresh();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setStarting(false);
    }
  };

  const autostartTriggeredRef = useRef(false);
  useEffect(() => {
    if (!autostartDaily || autostartTriggeredRef.current || session || starting) {
      return;
    }
    autostartTriggeredRef.current = true;
    if (autostartWorkspace !== null) {
      selectedScope.current = autostartWorkspace;
      setReviewScope((prev) => ({ ...prev, workspace: autostartWorkspace }));
    }
    void start(autostartWorkspace ?? workspaceScope);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autostartDaily]);

  const handleDecideStaged = async (
    draftId: string,
    action: "accept" | "discard",
  ) => {
    if (stagedBusy) return;
    setStagedBusy(draftId);
    try {
      await decideStagedCard(draftId, action);
      setRevision((v) => v + 1);
      await refresh({ force: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setStagedBusy(null);
    }
  };

  const handleBatchStaged = async (action: "accept" | "discard") => {
    const ids = visibleStagedItems.map((i) => i.draft_id);
    if (!ids.length || stagedBusy) return;
    setStagedBusy(`batch:${action}`);
    try {
      await batchDecideStagedCards(ids, action);
      setRevision((v) => v + 1);
      await refresh({ force: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setStagedBusy(null);
    }
  };

  const handleUndoAutoEnqueued = async (draftId: string) => {
    if (stagedBusy) return;
    setStagedBusy(draftId);
    try {
      await undoAutoEnqueuedCard(draftId);
      setNotice(t("closedLoop.autoEnqueuedRemovedNotice"));
      setRevision((v) => v + 1);
      await refresh({ force: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setStagedBusy(null);
    }
  };

  const handleSaveReminder = async (nextEnabled: boolean) => {
    if (reminderBusy) return;
    setReminderBusy(true);
    try {
      if (
        nextEnabled &&
        typeof window !== "undefined" &&
        "Notification" in window &&
        window.Notification.permission === "default"
      ) {
        try {
          await window.Notification.requestPermission();
        } catch {
          /* optional */
        }
      }
      const tz =
        typeof Intl !== "undefined"
          ? Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Shanghai"
          : "Asia/Shanghai";
      const saved = await updateReviewReminderPrefs(
        {
          enabled: nextEnabled,
          reminder_time: reminderTimeDraft || "20:00",
          asked_once: true,
          timezone: tz,
        },
        reminderWorkspace,
      );
      setReminderState({ workspaceId: reminderWorkspace, prefs: saved });
      setReminderOpen(false);
      setNotice(
        nextEnabled
          ? t("closedLoop.reminderEnabledNotice", { time: saved.reminder_time })
          : t("closedLoop.reminderDismissedNotice"),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setReminderBusy(false);
    }
  };

  const handleSyncReminderCalendar = async () => {
    if (reminderBusy) return;
    setReminderBusy(true);
    try {
      const tz =
        typeof Intl !== "undefined"
          ? Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Shanghai"
          : "Asia/Shanghai";
      const res = await syncReviewReminderCalendar(
        {
          reminder_time: reminderTimeDraft || "20:00",
          timezone: tz,
          language: i18n.language || "zh",
        },
        reminderWorkspace,
      );
      setReminderState({ workspaceId: reminderWorkspace, prefs: res.prefs });
      setReminderOpen(false);
      setNotice(
        t("closedLoop.reminderCalendarSyncedNotice", {
          time: res.reminder_time,
        }),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setReminderBusy(false);
    }
  };

  const saveStudyTarget = async () => {
    if (savingTarget || boostingNew) return;
    setSavingTarget(true);
    try {
      await updatePracticeStudyTarget(
        {
          exam_date: examDateDraft.trim() || "",
          daily_budget: budgetDraft,
          new_cards_per_day: newPerDayDraft,
        },
        workspaceScope,
      );
      if (selectedScope.current === workspaceScope) {
        setTargetOpen(false);
        await refresh({ force: true });
      }
    } catch (err) {
      if (selectedScope.current === workspaceScope) {
        setError(err instanceof Error ? err.message : String(err));
      }
    } finally {
      setSavingTarget(false);
    }
  };

  const boostExtraNewToday = async () => {
    if (boostingNew || savingTarget) return;
    setBoostingNew(true);
    try {
      await updatePracticeStudyTarget(
        { add_extra_new_today: 15 },
        workspaceScope,
      );
      if (selectedScope.current === workspaceScope) {
        setNotice(t("closedLoop.extraNewAddedNotice", { count: 15 }));
        await refresh({ force: true });
      }
    } catch (err) {
      if (selectedScope.current === workspaceScope) {
        setError(err instanceof Error ? err.message : String(err));
      }
    } finally {
      setBoostingNew(false);
    }
  };

  const completed = () => {
    setSession(null);
    setSessionPhase2(null);
    setSessionCounts(null);
    setRevision((value) => value + 1);
    void refresh({ force: true });
  };

  const activeScopeBreadcrumb = useMemo(() => {
    if (reviewScope.uncategorized) {
      return t("reviewWorkbench.scopeTree.uncategorized");
    }
    if (!overview) {
      return [reviewScope.subjectId, reviewScope.moduleId]
        .filter(Boolean)
        .map((tok) => formatReadableKcLabel(tok, t))
        .join(" · ");
    }
    const allSubjects = [
      ...Object.values(overview.stem_groups ?? {}).flat(),
      ...(overview.custom_subjects ?? []),
    ];
    const subj = allSubjects.find((s) => s.subject_id === reviewScope.subjectId);
    const mod = subj?.modules.find((m) => m.module_id === reviewScope.moduleId);
    const subjLabel =
      subj?.name && subj.name !== subj.subject_id
        ? subj.name
        : formatReadableKcLabel(reviewScope.subjectId, t);
    const modLabel =
      mod?.name && mod.name !== mod.module_id
        ? mod.name
        : formatReadableKcLabel(reviewScope.moduleId, t);
    return [subjLabel, modLabel]
      .filter(Boolean)
      .join(" · ");
  }, [overview, reviewScope.moduleId, reviewScope.subjectId, reviewScope.uncategorized, t]);

  const switchTab = (tab: ReviewTab) => {
    updateUrlFromScope({ ...reviewScope, tab });
  };

  const syncGlobalSubjectFocus = useCallback(
    (nextSubjectId: string) => {
      const wsOpt =
        workspaceScope && workspaceScope !== "*"
          ? { workspaceId: workspaceScope }
          : undefined;
      setSubjectFocusScope(nextSubjectId, wsOpt);
    },
    [workspaceScope],
  );

  useEffect(() => {
    const sid = reviewScope.subjectId.trim();
    if (sid && findStemAtlasSubject(sid)) {
      syncGlobalSubjectFocus(sid);
    }
  }, [reviewScope.subjectId, syncGlobalSubjectFocus]);

  const handleSelectOverview = () => {
    syncGlobalSubjectFocus(SUBJECT_FOCUS_ALL);
    updateUrlFromScope({
      ...reviewScope,
      gradeBand: "",
      subjectId: "",
      moduleId: "",
      kcId: "",
      misconceptionCode: "",
      courseId: "",
      materialId: "",
      uncategorized: false,
    });
  };

  const handleSelectSubject = (subject: SubjectOverviewNode) => {
    syncGlobalSubjectFocus(
      subject.track === "stem" ? subject.subject_id : SUBJECT_FOCUS_ALL,
    );
    updateUrlFromScope({
      ...reviewScope,
      gradeBand: subject.grade_band,
      subjectId: subject.subject_id,
      moduleId: "",
      kcId: "",
      misconceptionCode: "",
      uncategorized: false,
    });
  };

  const handleSelectModule = (subject: SubjectOverviewNode, moduleId: string) => {
    syncGlobalSubjectFocus(
      subject.track === "stem" ? subject.subject_id : SUBJECT_FOCUS_ALL,
    );
    updateUrlFromScope({
      ...reviewScope,
      gradeBand: subject.grade_band,
      subjectId: subject.subject_id,
      moduleId,
      kcId: "",
      misconceptionCode: "",
      uncategorized: false,
    });
  };

  const handleSelectUncategorized = () => {
    syncGlobalSubjectFocus(SUBJECT_FOCUS_ALL);
    updateUrlFromScope({
      ...reviewScope,
      gradeBand: "custom",
      subjectId: "",
      moduleId: "",
      kcId: "",
      misconceptionCode: "",
      uncategorized: true,
    });
  };

  const startIds = useCallback(
    (ids: number[], cramOnly = false) => {
      if (!ids.length) return;
      setSessionCramOnly(cramOnly);
      const wsId =
        workspaceScope === "*" ? activeWorkspaceId() || undefined : workspaceScope || undefined;
      setSession(ids.map((id) => ({ id, content_workspace_id: wsId })));
    },
    [workspaceScope],
  );

  const handleBankChanged = useCallback(() => {
    void refresh({ force: true });
  }, [refresh]);

  const handleInspectEntry = useCallback(
    (eid: number, contentWorkspaceId?: string) => {
      setDrawerWorkspaceId(contentWorkspaceId);
      setDrawerEntryId(eid);
    },
    [],
  );

  const handleClearCourse = useCallback(() => {
    updateUrlFromScope({
      ...reviewScope,
      tab: "bank",
      courseId: "",
    });
  }, [reviewScope, updateUrlFromScope]);

  const handleBankPractice = useCallback(
    (ids: number[]) => {
      startIds(ids, false);
      setNotice("");
    },
    [startIds],
  );

  const handleCloseDrawer = useCallback(() => {
    setDrawerEntryId(null);
    setDrawerWorkspaceId(undefined);
    if (reviewScope.questionId !== null) {
      updateUrlFromScope({ ...reviewScope, questionId: null });
    }
  }, [reviewScope, updateUrlFromScope]);

  const handleRedoFromDrawer = useCallback(
    (eid: number, cramOnly?: boolean) => {
      const targetWs = drawerWorkspaceId;
      setDrawerEntryId(null);
      setDrawerWorkspaceId(undefined);
      if (targetWs !== undefined) {
        setNotice("");
        setSessionCramOnly(Boolean(cramOnly));
        setSession([{ id: eid, content_workspace_id: targetWs || undefined }]);
        return;
      }
      startIds([eid], Boolean(cramOnly));
    },
    [drawerWorkspaceId, startIds],
  );

  const handleDrawerChanged = useCallback(() => {
    setRevision((v) => v + 1);
    void refresh({ force: true });
  }, [refresh]);

  const visibleUnifiedQueueItems = (unifiedQueue?.items ?? []).filter(
    (item) => !isPaperQueueRef(item.kc_id, item.kc_label),
  );

  return (
    <LearningShell
      hideSubbar
      title={t("Practice")}
      subtitle={t("A little recall today. Remember more tomorrow.")}
      onScroll={(e) => setScrolledHeader(e.currentTarget.scrollTop > 0)}
      action={
        !session && (
          <div className="flex items-center gap-1.5">
            <Tooltip
              label={t("export_toolbar_btn", { defaultValue: "导出 / 重做卷" })}
              description={t("export_modal_subtitle")}
            >
              <button
                type="button"
                data-testid="review-open-export-btn"
                aria-label={t("export_toolbar_btn", { defaultValue: "导出 / 重做卷" })}
                onClick={() => {
                  setExportScopeOverride(null);
                  setExportDefaultScope(
                    (summary?.mistakes ?? 0) > 0 ? "mistakes" : "all",
                  );
                  setExportInitialReturn(false);
                  setExportOpen(true);
                }}
                className="inline-flex h-8 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-2.5 text-[12.5px] text-[var(--muted-foreground)] transition-colors motion-reduce:transition-none hover:bg-muted hover:text-[var(--foreground)]"
              >
                <Download size={14} className="shrink-0 text-[var(--primary)]" />
                <span className="hidden md:inline">
                  {t("export_toolbar_btn", { defaultValue: "导出 / 重做卷" })}
                </span>
              </button>
            </Tooltip>
            <button
              type="button"
              onClick={creation.begin}
              className="inline-flex h-8 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-2.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:bg-muted"
            >
              <FileUp size={14} />
              <span>{t("Import questions")}</span>
            </button>
            <div className="relative">
              <Tooltip
                label={t("More tools", { defaultValue: "更多工具" })}
                suppressed={moreToolsOpen}
              >
                <button
                  ref={moreToolsBtnRef}
                  type="button"
                  data-testid="review-more-tools-btn"
                  aria-label={t("More tools", { defaultValue: "更多工具" })}
                  aria-haspopup="menu"
                  aria-expanded={moreToolsOpen}
                  onClick={() => setMoreToolsOpen((open) => !open)}
                  className="inline-flex h-8 w-8 items-center justify-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] transition-colors hover:bg-muted hover:text-[var(--foreground)]"
                >
                  <MoreHorizontal size={15} />
                </button>
              </Tooltip>
              {moreToolsOpen && (
                <AnchoredMenu
                  anchor={moreToolsBtnRef}
                  setOpen={setMoreToolsOpen}
                  label={t("More tools", { defaultValue: "更多工具" })}
                  testId="review-more-tools-menu"
                  side="bottom"
                  align="end"
                  className="min-w-[13.5rem] w-max max-w-[18rem] text-[12.5px]"
                >
                  <button
                    type="button"
                    role="menuitem"
                    data-testid="review-open-scratchpad-btn"
                    onClick={() => {
                      setMoreToolsOpen(false);
                      setExportScopeOverride(null);
                      setExportDefaultScope(
                        (summary?.mistakes ?? 0) > 0 ? "mistakes" : "all",
                      );
                      setExportInitialReturn(true);
                      setExportOpen(true);
                    }}
                    className="flex w-full items-center gap-2 rounded-[var(--dt-radius-md)] px-2.5 py-2 text-left hover:bg-muted"
                  >
                    <Camera size={14} className="shrink-0 text-[var(--primary)]" />
                    <span>{t("synergy.worksheet.toolbarScratchBtn")}</span>
                  </button>
                  <button
                    type="button"
                    role="menuitem"
                    data-testid="review-open-audio-brief-btn"
                    onClick={() => {
                      setMoreToolsOpen(false);
                      setAudioBriefOpen(true);
                    }}
                    className="flex w-full items-center gap-2 rounded-[var(--dt-radius-md)] px-2.5 py-2 text-left hover:bg-muted"
                  >
                    <Headphones size={14} className="shrink-0 text-[var(--primary)]" />
                    <span>{t("r83.audio.toolbarBtn")}</span>
                  </button>
                </AnchoredMenu>
              )}
            </div>
          </div>
        )
      }
    >
      {creation.dialog}
      {session ? (
        <div className="mt-6">
          <PracticeSession
            questions={session}
            fixedRound={Boolean(roundLimit)}
            cramOnly={sessionCramOnly}
            phase2NewLesson={sessionPhase2}
            sessionSourceCounts={sessionCounts}
            onClose={() => {
              setSessionCramOnly(false);
              completed();
            }}
          />
        </div>
      ) : (
        <div className="mt-4 space-y-4">
          {workspaceScope !== "*" && workspaceScope !== activeWorkspaceId() && (
            <p
              data-testid="autopilot-active-workspace-note"
              className="text-[12.5px] text-[var(--muted-foreground)]"
            >
              {t("closedLoop.autopilotActiveWorkspaceNote")}
            </p>
          )}
          {error && <LearningErrorState message={error} onRetry={() => void refresh({ force: true })} />}
          {notice && (
            <p role="status" className="flex items-center gap-2 text-[14px] text-[var(--success)]">
              <Check size={16} />
              {notice}
            </p>
          )}
          {importing && (
            <PracticeImport
              initialTarget="bank"
              courseId=""
              onClose={() => setImporting(false)}
              onImported={(message) => {
                setNotice(message);
                setImporting(false);
                setRevision((value) => value + 1);
                void refresh({ force: true });
              }}
            />
          )}

          <div className="flex min-h-[420px] overflow-x-clip rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)]">
            <ReviewScopeTree
              overview={overview}
              loading={overviewLoading}
              scope={reviewScope}
              mobileOpen={mobileTreeOpen}
              onCloseMobile={() => setMobileTreeOpen(false)}
              onSelectOverview={handleSelectOverview}
              onSelectSubject={handleSelectSubject}
              onSelectModule={handleSelectModule}
              onSelectUncategorized={handleSelectUncategorized}
              onLaunchPlacement={(subj) => setPlacementTarget(subj)}
            />

            <div className="min-w-0 flex-1">
              <div
                className={`flex min-h-[44px] min-w-0 flex-wrap items-center justify-between gap-2 px-4 py-2 ${
                  scrolledHeader ? "border-b border-[var(--border)]" : ""
                }`}
              >
                <div className="flex min-w-0 items-center gap-2">
                  <button
                    type="button"
                    data-testid="review-mobile-tree-trigger"
                    onClick={() => setMobileTreeOpen(true)}
                    aria-label={t("reviewWorkbench.scopeTree.openMobileAria")}
                    className="inline-flex h-8 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] text-[var(--foreground)] md:hidden"
                  >
                    <PanelLeftOpen size={14} aria-hidden="true" />
                    <span>{t("reviewWorkbench.scopeTree.title")}</span>
                  </button>

                  {activeScopeBreadcrumb && (
                    <div className="flex min-w-0 items-center gap-1.5 text-[12.5px] text-[var(--muted-foreground)]">
                      <span className="truncate font-medium text-[var(--foreground)]">
                        {activeScopeBreadcrumb}
                      </span>
                      <button
                        type="button"
                        data-testid="review-scope-clear-btn"
                        onClick={handleSelectOverview}
                        aria-label={t("reviewWorkbench.scopeTree.clearScope")}
                        className="rounded-[var(--dt-radius-sm)] p-0.5 text-[var(--muted-foreground)] hover:bg-muted hover:text-[var(--foreground)]"
                      >
                        <X size={13} />
                      </button>
                    </div>
                  )}
                </div>

                <div
                  role="tablist"
                  aria-label={t("reviewWorkbench.tabs.ariaLabel")}
                  className="inline-flex min-w-0 max-w-full flex-wrap items-center gap-0.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] p-0.5 text-[12.5px]"
                >
                  {VALID_REVIEW_TABS.map((tabId, tabIdx) => {
                    const active = reviewScope.tab === tabId;
                    return (
                      <button
                        key={tabId}
                        id={`review-tab-${tabId}`}
                        type="button"
                        role="tab"
                        aria-selected={active}
                        data-active={active ? "true" : "false"}
                        tabIndex={active ? 0 : -1}
                        data-testid={`review-tab-${tabId}`}
                        onClick={() => switchTab(tabId)}
                        onKeyDown={(event) => {
                          if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
                          event.preventDefault();
                          const delta = event.key === "ArrowRight" ? 1 : -1;
                          const nextTab =
                            VALID_REVIEW_TABS[
                              (tabIdx + delta + VALID_REVIEW_TABS.length) %
                                VALID_REVIEW_TABS.length
                            ];
                          switchTab(nextTab);
                          document.getElementById(`review-tab-${nextTab}`)?.focus();
                        }}
                        className={`shrink-0 whitespace-nowrap rounded-[var(--dt-radius-sm)] px-3 py-1 font-medium transition-[color,opacity] duration-[var(--dt-duration-short)] ${
                          active
                            ? "bg-[var(--primary)] text-[var(--primary-foreground)] shadow-xs"
                            : "bg-transparent text-[var(--muted-foreground)] hover:bg-muted/60 hover:text-[var(--foreground)]"
                        }`}
                      >
                        {tabId === "calc300"
                          ? t("reviewWorkbench.tabs.calc300", {
                              defaultValue: "Calc-300 Drill",
                            })
                          : t(`reviewWorkbench.tabs.${tabId}`)}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div
                role="tabpanel"
                aria-labelledby={`review-tab-${reviewScope.tab}`}
                className="p-4 pb-8 sm:p-5 sm:pb-10"
              >
                {reviewScope.tab === "today" && (
                  <>
                    {preReviewPitfall ? (
                      <div className="mb-4">
                        <LazyPreReviewPitfallCard
                          pitfall={preReviewPitfall}
                          workspaceId={workspaceScope}
                          onDismissed={() => setPreReviewPitfall(null)}
                        />
                      </div>
                    ) : null}
                    <TodayReviewTab
                    scope={workspaceScope}
                    workspaces={workspaces}
                    summary={summary}
                    unifiedQueue={unifiedQueue}
                    stagedInbox={stagedInbox}
                    visibleStagedItems={visibleStagedItems}
                    visibleAutoEnqueuedItems={visibleAutoEnqueuedItems}
                    stagedBusy={stagedBusy}
                    reminderPrefs={reminderPrefs}
                    reminderTimeDraft={reminderTimeDraft}
                    setReminderTimeDraft={setReminderTimeDraft}
                    reminderOpen={reminderOpen}
                    setReminderOpen={setReminderOpen}
                    reminderBusy={reminderBusy}
                    onSaveReminder={(enabled) => void handleSaveReminder(enabled)}
                    onSyncReminderCalendar={() => void handleSyncReminderCalendar()}
                    targetOpen={targetOpen}
                    onToggleTarget={() => {
                      if (!targetOpen && summary) {
                        setExamDateDraft(summary.exam_date || "");
                        setBudgetDraft(summary.daily_budget || 20);
                        setNewPerDayDraft(summary.new_cards_per_day ?? 15);
                      }
                      setTargetOpen((v) => !v);
                    }}
                    examDateDraft={examDateDraft}
                    setExamDateDraft={setExamDateDraft}
                    budgetDraft={budgetDraft}
                    setBudgetDraft={setBudgetDraft}
                    newPerDayDraft={newPerDayDraft}
                    setNewPerDayDraft={setNewPerDayDraft}
                    savingTarget={savingTarget}
                    boostingNew={boostingNew}
                    onSaveStudyTarget={() => void saveStudyTarget()}
                    onBoostExtraNew={() => void boostExtraNewToday()}
                    onDecideStaged={(id, act) => void handleDecideStaged(id, act)}
                    onBatchStaged={(act) => void handleBatchStaged(act)}
                    onUndoAutoEnqueued={(id) => void handleUndoAutoEnqueued(id)}
                    onChangeWorkspaceScope={(nextScope) => {
                      selectedScope.current = nextScope;
                      sequence.current++;
                      todayLoadedScopeRef.current = null;
                      setReminderOpen(false);
                      setTargetOpen(false);
                      setSummary(null);
                      setUnifiedQueue(null);
                      setPreReviewPitfall(null);
                      setNotice("");
                      updateUrlFromScope({ ...reviewScope, workspace: nextScope });
                    }}
                    onStart={(reqScope, lim, manual) =>
                      void start(reqScope, lim, manual)
                    }
                    onStartIds={(ids, cramOnly) => startIds(ids, cramOnly)}
                    onOpenImport={() => setImporting(true)}
                    onOpenExport={() => {
                      setExportScopeOverride(null);
                      setExportDefaultScope("all");
                      setExportInitialReturn(false);
                      setExportOpen(true);
                    }}
                    onRefresh={() => {
                      setRevision((v) => v + 1);
                      void refresh({ force: true });
                    }}
                    onSetNotice={(msg) => setNotice(msg)}
                    starting={starting}
                    roundLimit={roundLimit}
                    revision={revision}
                    isFocusedStudySurface={isFocusedStudySurface}
                    isResearchStudioSurface={false}
                    hasNarrowTaxonomyScope={narrowScope}
                    practiceMode={practiceMode}
                    onChangePracticeMode={setPracticeMode}
                    activeSubjectId={reviewScope.subjectId || undefined}
                    activeModuleId={reviewScope.moduleId || undefined}
                  />
                  </>
                )}

                {reviewScope.tab === "diagnosis" && (
                  <ReviewSubjectDiagnosisPanel
                    subjectId={reviewScope.subjectId}
                    moduleId={reviewScope.moduleId}
                    workspaceId={workspaceScope}
                    overview={overview}
                    onSelectSubject={handleSelectSubject}
                    onStartTargeted={(params) =>
                      void start(workspaceScope, undefined, false, params)
                    }
                    onInspectEntry={handleInspectEntry}
                    onOpenExport={(params) => {
                      setExportScopeOverride(params);
                      setExportDefaultScope("mistakes");
                      setExportInitialReturn(false);
                      setExportOpen(true);
                    }}
                    onLaunchPlacement={(subj) => setPlacementTarget(subj)}
                  />
                )}

                {reviewScope.tab === "history" && (
                  <div className="space-y-6">
                    <FsrsMemoryBentoSection
                      workspaceId={workspaceScope}
                      subjectId={reviewScope.subjectId || undefined}
                      onOpenExport={() => {
                        setExportScopeOverride(null);
                        setExportDefaultScope("all");
                        setExportInitialReturn(false);
                        setExportOpen(true);
                      }}
                    />
                    <PracticeHistoryTimeline
                      scope={reviewScope}
                      onOpenEntry={handleInspectEntry}
                      onRetryMistakes={(ids) => startIds(ids, false)}
                      onClearRunFilter={() =>
                        updateUrlFromScope({ ...reviewScope, sessionRunId: "" })
                      }
                    />
                  </div>
                )}

                {reviewScope.tab === "calc300" && (
                  <div data-testid="review-calc300-tab-panel" className="space-y-5">
                    <Calc300Arena
                      initialLevel={reviewScope.calcLevel}
                      initialTrack={calcTrack}
                      onTrackChange={(next) => updateUrlFromScope({
                        ...reviewScope, calcTrack: next,
                      })}
                      onAttemptGraded={() => setCalcRadarRefreshKey((n) => n + 1)}
                      directorSessionId={reviewScope.directorSessionId || undefined}
                      directorItemId={reviewScope.directorItemId || undefined}
                      workspaceId={workspaceScope}
                    />
                    <CalcWeaknessRadar
                      track={calcTrack}
                      refreshKey={calcRadarRefreshKey}
                      onSelectLevel={(lv) =>
                        updateUrlFromScope({
                          ...reviewScope,
                          tab: "calc300",
                          calcLevel: lv,
                        })
                      }
                      workspaceId={workspaceScope}
                    />
                  </div>
                )}

                {reviewScope.tab === "bank" && (
                  <QuestionBankSection
                    key={`bank:${reviewScope.subjectId}:${reviewScope.moduleId}:${reviewScope.courseId}:${revision}`}
                    embedded
                    taxonomyScope={{
                      gradeBand: reviewScope.gradeBand || undefined,
                      subjectId: reviewScope.subjectId || undefined,
                      moduleId: reviewScope.moduleId || undefined,
                      kcId: reviewScope.kcId || undefined,
                      uncategorized: reviewScope.uncategorized || undefined,
                    }}
                    onClearCourse={handleClearCourse}
                    onInspectEntry={handleInspectEntry}
                    onChanged={handleBankChanged}
                    onPractice={handleBankPractice}
                  />
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {drawerEntryId !== null && (
        <QuestionAttemptDrawer
          entryId={drawerEntryId}
          workspaceId={
            drawerWorkspaceId !== undefined ? drawerWorkspaceId : workspaceScope
          }
          onClose={handleCloseDrawer}
          onRedoQuestion={handleRedoFromDrawer}
          onChanged={handleDrawerChanged}
        />
      )}

      {exportOpen && (
        <PracticeExportModal
          open={exportOpen}
          onClose={() => {
            setExportOpen(false);
            setExportInitialReturn(false);
            setExportScopeOverride(null);
          }}
          workspaceId={workspaceScope}
          defaultScope={exportDefaultScope}
          subjectId={exportScopeOverride?.subjectId ?? (reviewScope.subjectId || undefined)}
          moduleId={exportScopeOverride?.moduleId ?? (reviewScope.moduleId || undefined)}
          initialOpenReturn={exportInitialReturn}
          scratchpadCandidateIds={(() => {
            const ids = visibleUnifiedQueueItems
              .filter((it) => it.kind === "practice")
              .map((it) => Number.parseInt(String(it.id).replace(/^\D+/, ""), 10))
              .filter((n) => Number.isFinite(n) && n > 0);
            return ids.length > 0 ? ids : undefined;
          })()}
        />
      )}

      {audioBriefOpen && (
        <ActivePauseAudioModal
          open={audioBriefOpen}
          mode="daily_mistakes"
          onClose={() => setAudioBriefOpen(false)}
        />
      )}

      {placementTarget && (
        <AdaptivePlacementDialog
          open={Boolean(placementTarget)}
          pathId={placementTarget.linked_path_id || `stem_${placementTarget.subject_id}`}
          subjectId={placementTarget.subject_id}
          workspaceId={workspaceScope === "*" ? "" : workspaceScope}
          onClose={() => setPlacementTarget(null)}
          onApplied={() => {
            setPlacementTarget(null);
            setRevision((v) => v + 1);
            void refresh({ force: true });
          }}
        />
      )}
    </LearningShell>
  );
}
