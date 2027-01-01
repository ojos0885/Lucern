"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  ArrowRight,
  ChevronDown,
  ChevronRight,
  Compass,
  Download,
  GitBranch,
  Loader2,
  Target,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { scopedUrl } from "@/lib/workspace-scope";
import { formatReadableKcLabel } from "@/lib/kc-labels";
import { stripMathDelimitersToPlainText } from "@/lib/math-plain-text";
import { findStemAtlasSubject } from "@/features/pedagogy/data/stem-atlas-catalog";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { SemanticCallout } from "@/shared/ui/SemanticCallout";
import Tooltip from "@/shared/ui/Tooltip";
import {
  getPracticeHistory,
  getSubjectDiagnosis,
  launchPrereqDetour,
  readCachedSubjectDiagnosis,
  type EpistemicTier,
  type LaunchPrereqDetourResponse,
  type ModuleMasteryRow,
  type PracticeHistoryAttemptItem,
  type PrereqRootCauseChain,
  type SubjectDiagnosisResponse,
  type SubjectOverviewNode,
  type SubjectsOverviewResponse,
} from "../transport/review-workbench-api";
import { historyVerdictLabel } from "../model/history-verdict";
import { STEM_GRADE_BAND_ORDER } from "../model/review-scope";
import {
  deriveKcConfidence,
  finiteNonNegInt,
  groupHistoryByKc,
  normalizeKcId,
  selectPrimaryNextAction,
  type ConfidenceLevel,
  type ConfidenceReasonCode,
  type KcConfidenceResult,
} from "../model/diagnosis-confidence";
import { DiagnosisRadarChart } from "./DiagnosisRadarChart";
import {
  classifyKcTier,
  DiagnosisMasteryTrendCard,
  type KcTierBucket,
} from "./DiagnosisMasteryTrendCard";
import type { OverconfidentKcItem } from "./OverconfidentBlindSpotsCard";

const PracticeInsights = dynamic(
  () =>
    import("@/components/learning/practice/PracticeInsights").then(
      (m) => m.PracticeInsights,
    ),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="h-[260px] rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4"
      >
        <div className="h-4 w-40 animate-pulse rounded bg-[var(--secondary)] motion-reduce:animate-none" />
        <div className="mt-4 h-[184px] w-full animate-pulse rounded-lg bg-[var(--muted)] motion-reduce:animate-none" />
      </div>
    ),
  },
);

const OverconfidentBlindSpotsCard = dynamic(
  () =>
    import("./OverconfidentBlindSpotsCard").then(
      (m) => m.OverconfidentBlindSpotsCard,
    ),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="h-[140px] rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4"
      >
        <div className="h-4 w-48 animate-pulse rounded bg-[var(--secondary)] motion-reduce:animate-none" />
        <div className="mt-3 space-y-2">
          <div className="h-7 w-full animate-pulse rounded-lg bg-[var(--muted)] motion-reduce:animate-none" />
          <div className="h-7 w-5/6 animate-pulse rounded-lg bg-[var(--muted)] motion-reduce:animate-none" />
        </div>
      </div>
    ),
  },
);

const QuadrantRoiMatrix = dynamic(
  () =>
    import("@/features/exam-heatmap/components/QuadrantRoiMatrix").then(
      (m) => m.QuadrantRoiMatrix,
    ),
  { ssr: false },
);

export interface ReviewSubjectDiagnosisPanelProps {
  subjectId: string;
  moduleId?: string;
  workspaceId?: string;
  overview: SubjectsOverviewResponse | null;
  onSelectSubject?: (subject: SubjectOverviewNode) => void;
  onStartTargeted: (params: {
    subjectId?: string;
    moduleId?: string;
    kcId?: string;
    misconceptionCode?: string;
  }) => void;
  onInspectEntry: (entryId: number, contentWorkspaceId?: string) => void;
  onOpenExport: (params: { subjectId: string; moduleId?: string }) => void;
  onLaunchPlacement?: (subject: SubjectOverviewNode) => void;
  hideExamHeatmap?: boolean;
}

function pctLabel(value: number | null | undefined): string {
  return typeof value === "number" && Number.isFinite(value)
    ? `${Math.round(value)}%`
    : "—";
}

function tierBarClass(bucket: KcTierBucket): string {
  switch (bucket) {
    case "mastered":
      return "bg-[var(--success)]";
    case "consolidating":
      return "bg-[var(--primary)]";
    case "weak":
      return "bg-[var(--warning)]";
    case "unstarted":
      return "bg-[var(--muted)]";
  }
}

function epistemicBadgeClass(tier: EpistemicTier): string {
  switch (tier) {
    case "mastered_fresh":
    case "provisional_mastered":
      return "bg-[var(--success-surface)] text-[var(--success-foreground)]";
    case "misconception_active":
      return "bg-[var(--warning-surface)] text-[var(--warning-foreground)]";
    case "learning":
    case "mastered_decaying":
    case "self_claimed":
      return "bg-[var(--accent)] text-[var(--accent-foreground)]";
    case "unseen":
      return "bg-[var(--muted)] text-[var(--muted-foreground)]";
  }
}

function confidenceBadgeClass(level: ConfidenceLevel): string {
  switch (level) {
    case "high":
      return "bg-[var(--success-surface)] text-[var(--success-foreground)]";
    case "medium":
      return "bg-[var(--info-surface)] text-[var(--info-foreground)]";
    case "low":
      return "bg-[var(--warning-surface)] text-[var(--warning-foreground)]";
  }
}

const CONFIDENCE_LEVEL_DEFAULTS: Record<ConfidenceLevel, string> = {
  high: "High confidence",
  medium: "Medium confidence",
  low: "Low confidence",
};

const EVIDENCE_REASON_DEFAULTS: Record<ConfidenceReasonCode, string> = {
  verified_fresh_multi:
    "Backed by >=3 recent independent attempts with stable retention.",
  pending_confirmation:
    "Provisional mastery — complete an independent closed-book check to raise confidence.",
  moderate_evidence:
    "Supported by moderate independent evidence; one more fresh attempt will solidify it.",
  single_question:
    "Only 1 independent question on record — practice 1-2 more items to confirm.",
  active_misconception:
    "Active misconception or unresolved mistakes reduce mastery confidence.",
  stale_or_decaying:
    "Evidence is older than 30 days or retention has decayed below 60%.",
  self_claimed:
    "Self-claimed mastery without enough independent verified attempts.",
  guided_only:
    "Previous attempts used hints or revealed answers; independent verification needed.",
  no_independent_evidence:
    "No independent graded attempts recorded for this knowledge component yet.",
};

export function ReviewSubjectDiagnosisPanel({
  subjectId,
  moduleId = "",
  workspaceId = "",
  overview,
  onSelectSubject,
  onStartTargeted,
  onInspectEntry,
  onOpenExport,
  onLaunchPlacement,
  hideExamHeatmap,
}: ReviewSubjectDiagnosisPanelProps) {
  const { t, i18n } = useTranslation();
  const zh = String(i18n?.language ?? "zh").toLowerCase().startsWith("zh");
  const router = useRouter();
  const [days, setDays] = useState<7 | 30>(30);
  const [data, setData] = useState<SubjectDiagnosisResponse | null>(
    () =>
      readCachedSubjectDiagnosis?.(subjectId, {
        moduleId: moduleId || undefined,
        days: 30,
        workspaceId,
      }) ?? null,
  );
  const [historyItems, setHistoryItems] = useState<PracticeHistoryAttemptItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [error, setError] = useState("");
  const [expandedModules, setExpandedModules] = useState<Record<string, boolean>>({});
  const [expandedKcEvidence, setExpandedKcEvidence] = useState<Record<string, boolean>>({});
  const [selectedModuleId, setSelectedModuleId] = useState<string | null>(
    moduleId || null,
  );
  const [detourBusyKey, setDetourBusyKey] = useState<string | null>(null);
  const [detourNotice, setDetourNotice] = useState<{
    tone: "info" | "warning" | "success";
    text: string;
    href?: string;
    actionLabel?: string;
  } | null>(null);
  const [insightsOpen, setInsightsOpen] = useState(false);
  const requestSeqRef = useRef(0);
  const moduleRowRefs = useRef<Record<string, HTMLDivElement | null>>({});

  useEffect(() => {
    setSelectedModuleId(moduleId || null);
    setExpandedKcEvidence({});
  }, [moduleId, subjectId]);

  const loadDiagnosis = useCallback(async () => {
    if (!subjectId) {
      setData(null);
      setHistoryItems([]);
      setLoading(false);
      setHistoryLoading(false);
      return;
    }
    const seq = (requestSeqRef.current += 1);
    const cached = readCachedSubjectDiagnosis?.(subjectId, {
      moduleId: moduleId || undefined,
      days,
      workspaceId,
    });
    if (cached) {
      setData(cached);
      setLoading(false);
    } else {
      setLoading(true);
    }
    setError("");
    setHistoryLoading(true);

    const startDay = new Date();
    startDay.setHours(0, 0, 0, 0);
    startDay.setDate(startDay.getDate() - days);
    const dateFrom = Math.min(
      Math.floor(Date.now() / 1000) - days * 86400,
      Math.floor(startDay.getTime() / 1000),
    );

    const diagPromise = Promise.resolve(
      getSubjectDiagnosis(subjectId, {
        moduleId: moduleId || undefined,
        days,
        workspaceId,
      }),
    );

    // Non-blocking background history fetch so diagnosis KPIs/charts render immediately
    void Promise.resolve(
      getPracticeHistory(
        {
          subject_id: subjectId,
          module_id: moduleId || undefined,
          date_from: dateFrom,
          limit: 100,
        },
        workspaceId,
      ),
    )
      .then((historyRes) => {
        if (requestSeqRef.current !== seq) return;
        setHistoryItems(historyRes?.items ?? []);
      })
      .catch(() => {
        if (requestSeqRef.current !== seq) return;
        setHistoryItems([]);
      })
      .finally(() => {
        if (requestSeqRef.current === seq) {
          setHistoryLoading(false);
        }
      });

    try {
      const diagRes = await diagPromise;
      if (requestSeqRef.current !== seq) return;
      setData(diagRes);
    } catch (err) {
      if (requestSeqRef.current !== seq) return;
      if (!cached) {
        setError(err instanceof Error ? err.message : String(err));
      }
    } finally {
      if (requestSeqRef.current === seq) {
        setLoading(false);
      }
    }
  }, [days, moduleId, subjectId, workspaceId]);

  useEffect(() => {
    setDetourNotice(null);
    void loadDiagnosis();
  }, [loadDiagnosis]);

  const selectableSubjects = useMemo(() => {
    if (!overview) return [] as SubjectOverviewNode[];
    const stem = STEM_GRADE_BAND_ORDER.flatMap(
      (band) => overview.stem_groups?.[band] ?? [],
    );
    return [...stem, ...(overview.custom_subjects ?? [])];
  }, [overview]);

  const currentSubjectNode = useMemo(() => {
    if (!subjectId) return null;
    return (
      selectableSubjects.find(
        (s) =>
          s.subject_id === subjectId &&
          (!workspaceId ||
            workspaceId === "*" ||
            s.content_workspace_id === workspaceId),
      ) ??
      selectableSubjects.find((s) => s.subject_id === subjectId) ??
      null
    );
  }, [selectableSubjects, subjectId, workspaceId]);

  const historyByKc = useMemo(
    () => groupHistoryByKc(historyItems),
    [historyItems],
  );

  const kcConfidenceMap = useMemo(() => {
    const map = new Map<string, KcConfidenceResult>();
    if (!data) return map;
    const nowSec = Math.floor(Date.now() / 1000);
    for (const mod of data.modules) {
      for (const kc of mod.kcs) {
        const kcHist = historyByKc.get(normalizeKcId(kc.kc_id)) ?? [];
        map.set(
          kc.kc_id,
          deriveKcConfidence(kc, kcHist, mod.evidence_counts, nowSec),
        );
      }
    }
    return map;
  }, [data, historyByKc]);

  const confidenceSummary = useMemo(() => {
    if (!data) return null;
    const allKcs = data.modules.flatMap((m) => m.kcs);
    const masteredKcs = allKcs.filter((kc) => classifyKcTier(kc) === "mastered");
    const masteredCount = masteredKcs.length;
    const lowConfMastered = masteredKcs.filter(
      (kc) => kcConfidenceMap.get(kc.kc_id)?.level === "low",
    );
    const singleEvidenceLow = lowConfMastered.filter(
      (kc) => (kcConfidenceMap.get(kc.kc_id)?.independentEvidence ?? 0) <= 1,
    );
    return {
      masteredCount,
      lowConfMasteredCount: lowConfMastered.length,
      singleEvidenceLowCount: singleEvidenceLow.length,
      coveredKcs: finiteNonNegInt(data.kpis.covered_kcs),
    };
  }, [data, kcConfidenceMap]);

  const primaryNextAction = useMemo(
    () => (data ? selectPrimaryNextAction(data, moduleId) : null),
    [data, moduleId],
  );

  const toggleKcEvidence = useCallback((kcId: string) => {
    setExpandedKcEvidence((prev) => ({
      ...prev,
      [kcId]: !prev[kcId],
    }));
  }, []);

  const handlePrimaryCtaClick = useCallback(() => {
    if (!primaryNextAction || !subjectId) return;
    if (primaryNextAction.kind === "cold_start") {
      if (onLaunchPlacement && currentSubjectNode) {
        onLaunchPlacement(currentSubjectNode);
        return;
      }
      onStartTargeted(
        primaryNextAction.moduleId
          ? { subjectId, moduleId: primaryNextAction.moduleId }
          : { subjectId },
      );
      return;
    }
    const params: {
      subjectId?: string;
      moduleId?: string;
      misconceptionCode?: string;
    } = { subjectId };
    if (primaryNextAction.moduleId) {
      params.moduleId = primaryNextAction.moduleId;
    }
    if (
      (primaryNextAction.kind === "prereq" ||
        primaryNextAction.kind === "misconception") &&
      primaryNextAction.misconceptionCode
    ) {
      params.misconceptionCode = primaryNextAction.misconceptionCode;
    }
    onStartTargeted(params);
  }, [
    currentSubjectNode,
    onLaunchPlacement,
    onStartTargeted,
    primaryNextAction,
    subjectId,
  ]);

  const handleSelectModuleFromChart = useCallback((targetModuleId: string) => {
    setSelectedModuleId(targetModuleId);
    setExpandedModules((prev) => ({
      ...prev,
      [targetModuleId]: true,
    }));
    const row = moduleRowRefs.current[targetModuleId];
    const reducedMotion =
      typeof window !== "undefined" &&
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    row?.scrollIntoView?.({
      behavior: reducedMotion ? "auto" : "smooth",
      block: "nearest",
    });
  }, []);

  const handleLaunchDetour = async (chain: PrereqRootCauseChain) => {
    const key = `${chain.weak_kc_id}:${chain.prereq_kc_id}`;
    if (detourBusyKey) return;
    setDetourBusyKey(key);
    setDetourNotice(null);
    try {
      const res: LaunchPrereqDetourResponse = await launchPrereqDetour(
        subjectId,
        {
          weak_kc_id: chain.weak_kc_id,
          prereq_kc_id: chain.prereq_kc_id,
          prereq_subject_id: chain.prereq_subject_id,
          recommended_detour_path_id: chain.recommended_detour_path_id,
        },
        workspaceId,
      );
      if (res.status === "pushed") {
        const targetHref =
          workspaceId && workspaceId !== "*"
            ? scopedUrl(res.href, workspaceId)
            : res.href;
        router.push(targetHref);
        return;
      }
      if (res.status === "create_required" || res.status === "needs_path") {
        setDetourNotice({
          tone: "info",
          text:
            res.message ||
            t("reviewWorkbench.diagnosis.detourCreateRequired"),
          href: res.href,
          actionLabel: t("reviewWorkbench.diagnosis.createDetourPath"),
        });
        return;
      }
      setDetourNotice({
        tone: res.status === "stack_full" ? "warning" : "info",
        text:
          res.message ||
          (res.status === "already_active"
            ? t("reviewWorkbench.diagnosis.detourAlreadyActive")
            : res.status === "stack_full"
              ? t("reviewWorkbench.diagnosis.detourStackFull")
              : t("reviewWorkbench.diagnosis.detourUnavailable")),
        href: res.href,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setDetourBusyKey(null);
    }
  };

  if (!subjectId) {
    const activatedSubjects = selectableSubjects.filter((s) => s.activated);
    return (
      <section
        data-testid="subject-diagnosis-panel"
        className="min-w-0 space-y-4 overflow-x-hidden"
      >
        <div
          data-testid="diagnosis-select-subject-guide"
          className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] px-3.5 py-2.5"
        >
          <div className="text-[13.5px] font-semibold text-[var(--foreground)]">
            {t("reviewWorkbench.diagnosis.selectSubjectTitle")}
          </div>
          <p className="mt-0.5 text-[13px] text-[var(--muted-foreground)]">
            {t("reviewWorkbench.diagnosis.selectSubjectHint")}
          </p>
        </div>

        {activatedSubjects.length > 0 ? (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {activatedSubjects.map((subj) => (
              <button
                key={`${subj.content_workspace_id}:${subj.subject_id}`}
                type="button"
                onClick={() => onSelectSubject?.(subj)}
                className="flex flex-col justify-between gap-2 rounded-[var(--dt-radius-lg)] border border-border/70 bg-[var(--card)] p-4 text-left transition-colors duration-[var(--dt-duration-short)] ease-[var(--dt-ease-standard)] hover:border-[var(--primary)]"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[14px] font-semibold text-[var(--foreground)]">
                    {formatReadableKcLabel(
                      subj.name && subj.name !== subj.subject_id ? subj.name : subj.subject_id,
                      t,
                    )}
                  </span>
                  <span className="text-[12.5px] font-medium tabular-nums text-[var(--primary)]">
                    {pctLabel(subj.avg_mastery_pct)}
                  </span>
                </div>
                <div className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                  {t("reviewWorkbench.diagnosis.subjectCardStats", {
                    due: subj.due_count,
                    mistakes: subj.unresolved_mistakes,
                  })}
                </div>
              </button>
            ))}
          </div>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {selectableSubjects.slice(0, 6).map((subj) => (
              <div
                key={`seed:${subj.subject_id}`}
                className="flex items-center justify-between gap-2 rounded-[var(--dt-radius-lg)] border border-border/70 bg-[var(--card)] p-3.5 text-[13px]"
              >
                <span className="font-medium text-[var(--foreground)]">
                  {formatReadableKcLabel(
                    subj.name && subj.name !== subj.subject_id ? subj.name : subj.subject_id,
                    t,
                  )}
                </span>
                {onLaunchPlacement && (
                  <button
                    type="button"
                    onClick={() => onLaunchPlacement(subj)}
                    className="inline-flex items-center gap-1 text-[12.5px] font-medium text-[var(--primary)] hover:underline"
                  >
                    <Compass size={13} aria-hidden="true" />
                    <span>{t("reviewWorkbench.scopeTree.placementStart")}</span>
                  </button>
                )}
              </div>
            ))}
          </div>
        )}

        <details
          className="rounded-[var(--dt-radius-lg)] border border-border/70 bg-[var(--card)]"
          onToggle={(event) => setInsightsOpen(event.currentTarget.open)}
        >
          <summary className="cursor-pointer px-4 py-3 text-[13px] font-medium text-[var(--foreground)]">
            {t("Practice analytics")}
          </summary>
          <div className="border-t border-border/60 p-4">
            {insightsOpen ? (
              <PracticeInsights
                courseId=""
                revision={0}
                workspaceId={workspaceId}
              />
            ) : null}
          </div>
        </details>
      </section>
    );
  }

  const coveragePct =
    data &&
    Number.isFinite(data.kpis.total_kcs) &&
    data.kpis.total_kcs > 0 &&
    Number.isFinite(data.kpis.covered_kcs)
      ? Math.round((data.kpis.covered_kcs / data.kpis.total_kcs) * 100)
      : 0;
  const maxMisconceptionHits = data
    ? Math.max(
        1,
        ...data.top_misconceptions.map((mc) =>
          Number.isFinite(mc.hit_count) ? mc.hit_count : 0,
        ),
      )
    : 1;
  const hasBothDiagnostics = Boolean(
    data &&
      data.prereq_root_causes.length > 0 &&
      data.top_misconceptions.length > 0,
  );
  const overconfidentTop5 =
    (
      data as
        | (SubjectDiagnosisResponse & {
            overconfident_top5?: OverconfidentKcItem[];
          })
        | null
    )?.overconfident_top5 ?? [];

  return (
    <section
      data-testid="subject-diagnosis-panel"
      className="min-w-0 space-y-5 overflow-x-hidden"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border/70 pb-3">
        <div className="min-w-0">
          <h2 className="truncate text-[18px] font-semibold text-[var(--foreground)]">
            {(() => {
              const catalogMeta = findStemAtlasSubject(subjectId);
              const rawName =
                data?.subject_name && data.subject_name !== subjectId
                  ? data.subject_name
                  : "";
              return (
                rawName ||
                (zh ? catalogMeta?.nameZh : catalogMeta?.nameEn) ||
                catalogMeta?.nameZh ||
                catalogMeta?.nameEn ||
                subjectId
              );
            })()}
          </h2>
          <p className="text-[12.5px] text-[var(--muted-foreground)]">
            {t("reviewWorkbench.diagnosis.subtitle")}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div
            role="group"
            aria-label={t("reviewWorkbench.diagnosis.windowLabel")}
            className="inline-flex rounded-[var(--dt-radius-md)] border border-border/70 bg-[var(--card)] p-0.5 text-[12.5px]"
          >
            {([7, 30] as const).map((d) => (
              <button
                key={d}
                type="button"
                aria-pressed={days === d}
                onClick={() => setDays(d)}
                className={`rounded-[var(--dt-radius-sm)] px-2.5 py-1 font-medium tabular-nums transition-colors duration-[var(--dt-duration-short)] ease-[var(--dt-ease-standard)] ${
                  days === d
                    ? "bg-[var(--accent)] font-semibold text-[var(--accent-foreground)]"
                    : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                }`}
              >
                {t("reviewWorkbench.diagnosis.daysWindow", { days: d })}
              </button>
            ))}
          </div>

          <button
            type="button"
            data-testid="diagnosis-export-btn"
            onClick={() =>
              onOpenExport({ subjectId, moduleId: moduleId || undefined })
            }
            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-border/70 bg-[var(--card)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors duration-[var(--dt-duration-short)] ease-[var(--dt-ease-standard)] hover:border-[var(--primary)] hover:bg-muted/40"
          >
            <Download
              size={13}
              className="text-[var(--primary)]"
              aria-hidden="true"
            />
            <span>{t("reviewWorkbench.diagnosis.exportSubjectBtn")}</span>
          </button>
        </div>
      </div>

      {loading && !data ? (
        <div
          data-testid="subject-diagnosis-skeleton"
          role="status"
          aria-busy="true"
          aria-label={t("reviewWorkbench.diagnosis.loadingSkeletonAria", {
            defaultValue: "Loading subject diagnosis",
          })}
          className="min-h-[520px] space-y-5"
        >
          <div className="flex h-[68px] items-center justify-between gap-4 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] px-4 py-3">
            <div className="min-w-0 flex-1 space-y-2">
              <div className="h-3.5 w-32 animate-pulse rounded bg-[var(--secondary)] motion-reduce:animate-none" />
              <div className="h-3.5 w-3/4 animate-pulse rounded bg-[var(--muted)] motion-reduce:animate-none" />
            </div>
            <div className="h-9 w-36 shrink-0 animate-pulse rounded-[var(--dt-radius-md)] bg-[var(--secondary)] motion-reduce:animate-none" />
          </div>

          <div
            data-testid="diagnosis-skeleton-kpi-strip"
            className="grid grid-cols-2 gap-2.5 sm:grid-cols-5"
          >
            {[0, 1, 2, 3, 4].map((idx) => (
              <div
                key={idx}
                className={`h-[88px] min-w-0 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] px-3.5 py-3 ${
                  idx === 4 ? "col-span-2 sm:col-span-1" : ""
                }`}
              >
                <div className="h-3.5 w-20 animate-pulse rounded bg-[var(--secondary)] motion-reduce:animate-none" />
                <div className="mt-2.5 h-6 w-14 animate-pulse rounded bg-[var(--muted)] motion-reduce:animate-none" />
              </div>
            ))}
          </div>

          <div
            data-testid="diagnosis-skeleton-2x2-grid"
            className="grid grid-cols-1 gap-4 lg:grid-cols-2"
          >
            {[280, 280, 200, 200].map((heightPx, idx) => (
              <div
                key={idx}
                style={{ minHeight: `${heightPx}px` }}
                className="flex flex-col justify-between rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4"
              >
                <div className="space-y-2">
                  <div className="h-4 w-36 animate-pulse rounded bg-[var(--secondary)] motion-reduce:animate-none" />
                  <div className="h-3 w-52 animate-pulse rounded bg-[var(--muted)] motion-reduce:animate-none" />
                </div>
                <div className="mt-4 flex-1 animate-pulse rounded-[var(--dt-radius-lg)] bg-[var(--muted)] motion-reduce:animate-none" />
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {error ? <SemanticCallout tone="danger">{error}</SemanticCallout> : null}

      {detourNotice ? (
        <SemanticCallout
          tone={detourNotice.tone}
          action={
            detourNotice.href ? (
              <button
                type="button"
                onClick={() =>
                  router.push(
                    workspaceId && workspaceId !== "*"
                      ? scopedUrl(detourNotice.href!, workspaceId)
                      : detourNotice.href!,
                  )
                }
                className="inline-flex items-center gap-1 text-[12.5px] font-semibold underline"
              >
                <span>
                  {detourNotice.actionLabel ||
                    t("reviewWorkbench.diagnosis.openDetourPath")}
                </span>
                <ArrowRight size={12} />
              </button>
            ) : undefined
          }
        >
          <InlineMathText text={detourNotice.text} inlineDisplayMath />
        </SemanticCallout>
      ) : null}

      {data && (
        <>
          {/* Single Primary Next-Action CTA (P1-8) */}
          {primaryNextAction && (
            <div
              data-testid="diagnosis-primary-cta-card"
              className="flex flex-col gap-3 rounded-[var(--dt-radius-xl)] border border-primary/35 bg-accent/55 px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
            >
              <div className="min-w-0 flex-1 space-y-0.5">
                <div className="text-[12.5px] font-semibold text-[var(--accent-foreground)]">
                  {t("reviewWorkbench.diagnosis.nextActionLabel", {
                    defaultValue: "Recommended next action",
                  })}
                </div>
                <p className="text-[13px] text-[var(--foreground)]">
                  <InlineMathText
                    text={
                      primaryNextAction.kind === "cold_start"
                        ? t("reviewWorkbench.diagnosis.nextActionColdStartDesc", {
                            defaultValue:
                              "No diagnostic records in {{subject}} yet — take a 3-minute placement check to map your starting point.",
                            subject: primaryNextAction.subjectName,
                          })
                        : primaryNextAction.kind === "prereq"
                          ? t("reviewWorkbench.diagnosis.nextActionPrereqDesc", {
                              defaultValue:
                                'Prioritize prerequisite "{{prereq}}" ({{mastery}}) — it is blocking "{{weak}}".',
                              prereq: primaryNextAction.prereqKcName,
                              mastery: pctLabel(primaryNextAction.prereqMasteryPct),
                              weak: primaryNextAction.weakKcName,
                            })
                          : primaryNextAction.kind === "misconception"
                            ? t(
                                "reviewWorkbench.diagnosis.nextActionMisconceptionDesc",
                                {
                                  defaultValue:
                                    'Fix recurring misconception "{{tag}}" ({{hits}} hits) to stop repeat errors.',
                                  tag: primaryNextAction.tag,
                                  hits: primaryNextAction.hits,
                                },
                              )
                            : primaryNextAction.kind === "weak_kc"
                              ? t("reviewWorkbench.diagnosis.nextActionWeakKcDesc", {
                                  defaultValue:
                                    'Focus on "{{kc}}" in {{module}} ({{pct}}% mastery) for the highest gain next.',
                                  kc: primaryNextAction.kcName,
                                  module: primaryNextAction.moduleName,
                                  pct: primaryNextAction.masteryPct,
                                })
                              : primaryNextAction.kind === "advance_module"
                                ? t(
                                    "reviewWorkbench.diagnosis.nextActionAdvanceModDesc",
                                    {
                                      defaultValue:
                                        'Covered skills look steady — continue with "{{module}}" to expand coverage.',
                                      module: primaryNextAction.moduleName,
                                    },
                                  )
                                : t(
                                    "reviewWorkbench.diagnosis.nextActionMaintainDesc",
                                    {
                                      defaultValue:
                                        "Mastery looks steady — run a quick consolidation round in {{subject}}.",
                                      subject: primaryNextAction.subjectName,
                                    },
                                  )
                    }
                    inlineDisplayMath
                  />
                </p>
              </div>
              <button
                type="button"
                data-testid="diagnosis-primary-cta-btn"
                onClick={handlePrimaryCtaClick}
                className="inline-flex min-h-[38px] shrink-0 items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3.5 py-2 text-[13px] font-semibold text-[var(--primary-foreground)] transition-opacity duration-[var(--dt-duration-short)] ease-[var(--dt-ease-standard)] hover:opacity-90"
              >
                <InlineMathText
                  text={
                    primaryNextAction.kind === "cold_start"
                      ? t("reviewWorkbench.diagnosis.nextActionColdStartBtn", {
                          defaultValue: "Start 3-min placement",
                        })
                      : primaryNextAction.kind === "prereq"
                        ? t("reviewWorkbench.diagnosis.nextActionPrereqBtn", {
                            defaultValue: 'Practice "{{target}}" now',
                            target: primaryNextAction.prereqKcName,
                          })
                        : primaryNextAction.kind === "weak_kc"
                          ? t("reviewWorkbench.diagnosis.nextActionPracticeKcBtn", {
                              defaultValue: 'Practice "{{target}}"',
                              target: primaryNextAction.kcName,
                            })
                          : t("reviewWorkbench.diagnosis.nextActionPracticeBtn", {
                              defaultValue: "Start targeted practice",
                            })
                  }
                  inlineDisplayMath
                />
                <ArrowRight size={14} aria-hidden="true" />
              </button>
            </div>
          )}

          {/* Refined KPI Summary Cards */}
          <div
            data-testid="diagnosis-kpi-strip"
            className="grid grid-cols-2 gap-2.5 sm:grid-cols-5"
          >
            <div className="min-w-0 rounded-[var(--dt-radius-lg)] border border-border/70 bg-[var(--card)] px-3.5 py-3">
              <div className="truncate text-[12.5px] text-[var(--muted-foreground)]">
                {t("reviewWorkbench.diagnosis.kpiCovered")}
              </div>
              <div className="mt-1 text-[20px] font-semibold leading-7 tracking-tight tabular-nums text-[var(--foreground)]">
                {`${data.kpis.covered_kcs} / ${data.kpis.total_kcs}`}
              </div>
              <div className="mt-0.5 truncate text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                {t("reviewWorkbench.diagnosis.kpiCoverageRatio", {
                  defaultValue: "{{pct}}% of subject",
                  pct: coveragePct,
                })}
              </div>
            </div>

            <div className="min-w-0 rounded-[var(--dt-radius-lg)] border border-border/70 bg-[var(--card)] px-3.5 py-3">
              <div className="truncate text-[12.5px] text-[var(--muted-foreground)]">
                {t("reviewWorkbench.diagnosis.kpiMastery")}
              </div>
              <div
                data-testid="diagnosis-kpi-mastery-value"
                className="mt-1 text-[20px] font-semibold leading-7 tracking-tight tabular-nums text-[var(--foreground)]"
              >
                {pctLabel(data.kpis.avg_mastery_pct)}
              </div>
              {data.kpis.covered_kcs > 0 &&
              typeof data.kpis.covered_avg_mastery_pct === "number" &&
              Number.isFinite(data.kpis.covered_avg_mastery_pct) &&
              data.kpis.covered_avg_mastery_pct !== data.kpis.avg_mastery_pct ? (
                <Tooltip
                  label={t("reviewWorkbench.diagnosis.coveredAvgTooltip", {
                    defaultValue:
                      "Mastery averages across all subject concepts (unpracticed = 0%); parenthetical figure shows practiced concepts only.",
                  })}
                >
                  <div
                    data-testid="diagnosis-covered-avg-annotation"
                    className="mt-0.5 text-[12px] leading-4 tabular-nums text-[var(--muted-foreground)]"
                  >
                    {t("reviewWorkbench.diagnosis.coveredAvgAnnotation", {
                      covered: data.kpis.covered_kcs,
                      pct: Math.round(data.kpis.covered_avg_mastery_pct),
                      defaultValue:
                        "Practiced {{covered}} avg {{pct}}% (small sample)",
                    })}
                  </div>
                </Tooltip>
              ) : (
                <div className="mt-0.5 truncate text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                  {t("reviewWorkbench.diagnosis.radarHintCount", {
                    defaultValue: "{{count}} modules",
                    count: data.modules.length,
                  })}
                </div>
              )}
            </div>

            <div className="min-w-0 rounded-[var(--dt-radius-lg)] border border-border/70 bg-[var(--card)] px-3.5 py-3">
              <div className="truncate text-[12.5px] text-[var(--muted-foreground)]">
                {t("reviewWorkbench.diagnosis.kpiRetrievability")}
              </div>
              <div className="mt-1 text-[20px] font-semibold leading-7 tracking-tight tabular-nums text-[var(--foreground)]">
                {pctLabel(data.kpis.avg_r_pct)}
              </div>
              <div className="mt-0.5 truncate text-[12.5px] text-[var(--muted-foreground)]">
                {t("reviewWorkbench.diagnosis.kpiRecallHint", {
                  defaultValue: "Memory retention",
                })}
              </div>
            </div>

            <div className="min-w-0 rounded-[var(--dt-radius-lg)] border border-border/70 bg-[var(--card)] px-3.5 py-3">
              <div className="truncate text-[12.5px] text-[var(--muted-foreground)]">
                {t("reviewWorkbench.diagnosis.kpiIndependentAcc")}
              </div>
              <div className="mt-1 text-[20px] font-semibold leading-7 tracking-tight tabular-nums text-[var(--foreground)]">
                {pctLabel(data.kpis.independent_accuracy_pct)}
              </div>
              <div className="mt-0.5 truncate text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                {t("reviewWorkbench.diagnosis.kpiGradedSample", {
                  defaultValue: "{{count}} graded",
                  count: data.kpis.independent_graded,
                })}
              </div>
            </div>

            <div className="col-span-2 min-w-0 rounded-[var(--dt-radius-lg)] border border-border/70 bg-[var(--card)] px-3.5 py-3 sm:col-span-1">
              <div className="truncate text-[12.5px] text-[var(--muted-foreground)]">
                {t("reviewWorkbench.diagnosis.kpiDueMistakes")}
              </div>
              <div
                className={`mt-1 whitespace-nowrap text-[20px] font-semibold leading-7 tracking-tight tabular-nums ${
                  data.kpis.unresolved_mistakes > 0
                    ? "text-[var(--warning)]"
                    : "text-[var(--foreground)]"
                }`}
              >
                {`${data.kpis.due_count} / ${data.kpis.unresolved_mistakes}`}
              </div>
              <div className="mt-0.5 truncate whitespace-nowrap text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                {data.kpis.leech_count > 0
                  ? t("reviewWorkbench.diagnosis.kpiLeechCount", {
                      defaultValue: "{{count}} recurring",
                      count: data.kpis.leech_count,
                    })
                  : t("reviewWorkbench.diagnosis.kpiDueMistakesSubline", {
                      defaultValue: "Due · To fix",
                    })}
              </div>
            </div>
          </div>

          {/* Mastery Confidence Summary Strip (P1-6) */}
          {confidenceSummary && (
            <div
              data-testid="diagnosis-confidence-summary"
              className="rounded-[var(--dt-radius-lg)] border border-border/70 bg-[var(--card)] px-3.5 py-2 text-[12.5px] tabular-nums text-[var(--foreground-secondary)]"
            >
              {confidenceSummary.masteredCount > 0 &&
              confidenceSummary.singleEvidenceLowCount > 0 &&
              confidenceSummary.lowConfMasteredCount >
                confidenceSummary.singleEvidenceLowCount
                ? t("reviewWorkbench.diagnosis.confidenceSummaryMixedLow", {
                    defaultValue:
                      "{{mastered}} mastered, {{low}} with low confidence ({{single}} with <=1 evidence item)",
                    mastered: confidenceSummary.masteredCount,
                    low: confidenceSummary.lowConfMasteredCount,
                    single: confidenceSummary.singleEvidenceLowCount,
                  })
                : confidenceSummary.masteredCount > 0 &&
                    confidenceSummary.singleEvidenceLowCount > 0
                  ? t(
                      "reviewWorkbench.diagnosis.confidenceSummarySingleEvidence",
                      {
                        defaultValue:
                          "{{mastered}} mastered, {{low}} with <=1 evidence item (low confidence)",
                        mastered: confidenceSummary.masteredCount,
                        low: confidenceSummary.singleEvidenceLowCount,
                      },
                    )
                  : confidenceSummary.masteredCount > 0 &&
                      confidenceSummary.lowConfMasteredCount > 0
                    ? t("reviewWorkbench.diagnosis.confidenceSummaryLow", {
                        defaultValue:
                          "{{mastered}} mastered, {{low}} with low confidence (decayed or needs re-check)",
                        mastered: confidenceSummary.masteredCount,
                        low: confidenceSummary.lowConfMasteredCount,
                      })
                  : confidenceSummary.masteredCount > 0
                    ? t("reviewWorkbench.diagnosis.confidenceSummarySolid", {
                        defaultValue:
                          "{{mastered}} mastered — all backed by multi-item independent evidence",
                        mastered: confidenceSummary.masteredCount,
                      })
                    : confidenceSummary.coveredKcs > 0
                      ? t(
                          "reviewWorkbench.diagnosis.confidenceSummaryInProgress",
                          {
                            defaultValue:
                              "No mastered concepts yet ({{covered}} in progress — build independent evidence)",
                            covered: confidenceSummary.coveredKcs,
                          },
                        )
                      : t(
                          "reviewWorkbench.diagnosis.confidenceSummaryUnstarted",
                          {
                            defaultValue:
                              "No graded evidence yet — take the 3-min placement to establish confidence",
                          },
                        )}
            </div>
          )}

          {/* 2-Column Responsive SVG Visualization Zone */}
          <div
            data-testid="diagnosis-charts-grid"
            className="grid grid-cols-1 gap-4 lg:grid-cols-2"
          >
            <DiagnosisRadarChart
              modules={data.modules}
              selectedModuleId={selectedModuleId}
              onSelectModule={handleSelectModuleFromChart}
            />
            <DiagnosisMasteryTrendCard
              modules={data.modules}
              totalKcsFallback={data.kpis.total_kcs}
              days={days}
              historyItems={historyItems}
              dailyTrend={data.daily_trend}
              historyLoading={historyLoading}
            />
          </div>

          {/* Misconceptions & Prerequisite Gaps */}
          {(data.prereq_root_causes.length > 0 ||
            data.top_misconceptions.length > 0) && (
            <div
              className={
                hasBothDiagnostics
                  ? "grid grid-cols-1 gap-4 lg:grid-cols-2"
                  : "space-y-4"
              }
            >
              {data.prereq_root_causes.length > 0 && (
                <section
                  data-testid="prereq-root-cause-card"
                  className="min-w-0 space-y-3 rounded-[var(--dt-radius-xl)] border border-border/70 bg-[var(--card)] p-4"
                >
                  <div className="flex items-center gap-2 text-[14px] font-semibold text-[var(--foreground)]">
                    <GitBranch
                      size={15}
                      className="text-[var(--primary)]"
                      aria-hidden="true"
                    />
                    <span>{t("reviewWorkbench.diagnosis.prereqTitle")}</span>
                  </div>
                  <ul className="divide-y divide-border/60">
                    {data.prereq_root_causes.map((chain, idx) => {
                      const key = `${chain.weak_kc_id}:${chain.prereq_kc_id}`;
                      const hasPrereqMastery =
                        typeof chain.prereq_mastery_pct === "number" &&
                        Number.isFinite(chain.prereq_mastery_pct);
                      const masteryVal = hasPrereqMastery
                        ? Math.max(
                            0,
                            Math.min(100, chain.prereq_mastery_pct as number),
                          )
                        : 0;
                      return (
                        <li
                          key={key}
                          className="space-y-2 py-2.5 first:pt-0 last:pb-0 text-[13px]"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-3">
                            <div className="min-w-0 flex-1 space-y-0.5">
                              <div className="font-medium text-[var(--foreground)]">
                                <InlineMathText
                                  text={`${chain.weak_kc_name} ← ${chain.prereq_kc_name}`}
                                  inlineDisplayMath
                                />
                              </div>
                              <div className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                                {`${chain.prereq_subject_name} · ${t("reviewWorkbench.diagnosis.hopDepth", {
                                  hop: chain.hop_depth,
                                })} · ${t("reviewWorkbench.diagnosis.masteryLabel", {
                                  pct: pctLabel(chain.prereq_mastery_pct),
                                })}`}
                              </div>
                            </div>
                            <button
                              type="button"
                              data-testid={`diagnosis-launch-detour-${idx}`}
                              disabled={Boolean(detourBusyKey)}
                              onClick={() => void handleLaunchDetour(chain)}
                              className="inline-flex min-h-[34px] shrink-0 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-primary/45 bg-[var(--background)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--primary)] transition-colors duration-[var(--dt-duration-short)] ease-[var(--dt-ease-standard)] hover:bg-[var(--accent)] disabled:opacity-45"
                            >
                              {detourBusyKey === key ? (
                                <Loader2 size={13} className="animate-spin" />
                              ) : (
                                <ArrowRight size={13} />
                              )}
                              <span>
                                {t("reviewWorkbench.diagnosis.launchDetourBtn")}
                              </span>
                            </button>
                          </div>
                          <div
                            data-testid={`prereq-mastery-bar-${idx}`}
                            className="h-1.5 w-full overflow-hidden rounded-[var(--dt-radius-full)] bg-[var(--muted)]"
                          >
                            <div
                              className="h-full rounded-[var(--dt-radius-full)] bg-[var(--primary)]"
                              style={{
                                width: `${hasPrereqMastery ? Math.max(4, masteryVal) : 0}%`,
                              }}
                            />
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                </section>
              )}

              {data.top_misconceptions.length > 0 && (
                <section className="min-w-0 space-y-3 rounded-[var(--dt-radius-xl)] border border-border/70 bg-[var(--card)] p-4">
                  <div className="flex items-center gap-2 text-[14px] font-semibold text-[var(--foreground)]">
                    <AlertTriangle
                      size={15}
                      className="text-[var(--warning)]"
                      aria-hidden="true"
                    />
                    <span>
                      {t("reviewWorkbench.diagnosis.misconceptionsTitle")}
                    </span>
                  </div>
                  <ul className="divide-y divide-border/60">
                    {data.top_misconceptions.map((mc) => {
                      const hits = Number.isFinite(mc.hit_count)
                        ? Math.max(0, mc.hit_count)
                        : 0;
                      const ratio = Math.max(
                        8,
                        Math.min(
                          100,
                          Math.round((hits / maxMisconceptionHits) * 100),
                        ),
                      );
                      return (
                        <li
                          key={mc.code}
                          data-testid={`misconception-rank-item-${mc.code}`}
                          className="space-y-2 py-2.5 first:pt-0 last:pb-0 text-[13px]"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex min-w-0 flex-wrap items-baseline gap-2">
                              <span className="font-semibold text-[var(--foreground)]">
                                {mc.tag}
                              </span>
                              <span className="text-[12.5px] font-medium tabular-nums text-[var(--warning)]">
                                {t("reviewWorkbench.diagnosis.hitCount", {
                                  count: hits,
                                })}
                              </span>
                            </div>
                            <button
                              type="button"
                              data-testid={`diagnosis-focus-misconception-${mc.code}`}
                              onClick={() =>
                                onStartTargeted({
                                  subjectId,
                                  misconceptionCode: mc.code,
                                })
                              }
                              className="inline-flex min-h-[34px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-border/70 bg-[var(--background)] px-2.5 py-1 text-[12.5px] font-medium text-[var(--foreground)] transition-colors duration-[var(--dt-duration-short)] ease-[var(--dt-ease-standard)] hover:border-[var(--primary)] hover:text-[var(--primary)]"
                            >
                              <Target size={13} aria-hidden="true" />
                              <span>
                                {t(
                                  "reviewWorkbench.diagnosis.focusMisconceptionBtn",
                                )}
                              </span>
                            </button>
                          </div>

                          <div
                            data-testid={`misconception-proportion-bar-${mc.code}`}
                            className="h-1.5 w-full overflow-hidden rounded-[var(--dt-radius-full)] bg-[var(--muted)]"
                          >
                            <div
                              className="h-full rounded-[var(--dt-radius-full)] bg-[var(--warning)]"
                              style={{ width: `${ratio}%` }}
                            />
                          </div>

                          {mc.bridge && (
                            <p className="text-[12.5px] leading-5 text-[var(--foreground-secondary)]">
                              <InlineMathText text={mc.bridge} inlineDisplayMath />
                            </p>
                          )}
                          {(mc.sample_entries?.length || mc.sample_entry_ids.length) > 0 && (
                            <div className="flex flex-wrap items-center gap-2 text-[12.5px] text-[var(--muted-foreground)]">
                              <span>
                                {t("reviewWorkbench.diagnosis.sampleEntries")}
                              </span>
                              {(mc.sample_entries && mc.sample_entries.length > 0
                                ? mc.sample_entries.slice(0, 5)
                                : mc.sample_entry_ids.slice(0, 5).map((entry_id) => ({
                                    entry_id,
                                    content_workspace_id: "",
                                  }))
                              ).map((se) => (
                                <button
                                  key={`${se.content_workspace_id}:${se.entry_id}`}
                                  type="button"
                                  onClick={() =>
                                    se.content_workspace_id
                                      ? onInspectEntry(
                                          se.entry_id,
                                          se.content_workspace_id,
                                        )
                                      : onInspectEntry(se.entry_id)
                                  }
                                  className="font-medium tabular-nums text-[var(--primary)] hover:underline"
                                >
                                  {`#${se.entry_id}`}
                                </button>
                              ))}
                            </div>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </section>
              )}
            </div>
          )}

          {overconfidentTop5.length > 0 && (
            <OverconfidentBlindSpotsCard
              items={overconfidentTop5}
              subjectId={subjectId}
              onInspectEntry={onInspectEntry}
              onStartTargeted={onStartTargeted}
            />
          )}

          {!(hideExamHeatmap ?? (overview === null && !onSelectSubject)) && (
            <QuadrantRoiMatrix
              subjectId={subjectId}
              workspaceId={workspaceId}
              onStartTargeted={onStartTargeted}
            />
          )}

          {/* Module & KC Matrix with Micro-Visualizations */}
          <section className="space-y-3">
            <h3 className="text-[14px] font-semibold text-[var(--foreground)]">
              {t("reviewWorkbench.diagnosis.modulesMatrixTitle")}
            </h3>
            {data.modules.length === 0 ? (
              <p className="rounded-[var(--dt-radius-lg)] border border-dashed border-[var(--border)] px-4 py-6 text-center text-[13px] text-[var(--muted-foreground)]">
                {t("reviewWorkbench.diagnosis.noModulesYet")}
              </p>
            ) : (
              <div className="space-y-2.5">
                {data.modules.map((mod: ModuleMasteryRow) => {
                  const isOpen =
                    expandedModules[mod.module_id] ??
                    moduleId === mod.module_id;
                  const isSelected = selectedModuleId === mod.module_id;
                  const totalEv =
                    mod.evidence_counts.independent +
                    mod.evidence_counts.pending +
                    mod.evidence_counts.hinted +
                    mod.evidence_counts.revealed +
                    mod.evidence_counts.unmastered;

                  const stripSegments: Array<{
                    id: string;
                    label: string;
                    bucket: KcTierBucket;
                  }> =
                    mod.kcs.length > 0
                      ? mod.kcs.map((kc) => ({
                          id: kc.kc_id,
                          label: stripMathDelimitersToPlainText(kc.name),
                          bucket: classifyKcTier(kc),
                        }))
                      : Array.from(
                          { length: Math.min(12, Math.max(0, mod.total_kcs)) },
                          (_, i) => ({
                            id: `${mod.module_id}:slot:${i}`,
                            label: stripMathDelimitersToPlainText(mod.name),
                            bucket: "unstarted" as const,
                          }),
                        );

                  return (
                    <div
                      key={mod.module_id}
                      ref={(el) => {
                        moduleRowRefs.current[mod.module_id] = el;
                      }}
                      data-testid={`module-mastery-row-${mod.module_id}`}
                      className={`rounded-[var(--dt-radius-lg)] border bg-[var(--card)] p-3.5 transition-colors duration-[var(--dt-duration-short)] ease-[var(--dt-ease-standard)] ${
                        isSelected
                          ? "border-[var(--primary)]"
                          : "border-border/70"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <button
                          type="button"
                          aria-expanded={isOpen}
                          onClick={() =>
                            setExpandedModules((prev) => ({
                              ...prev,
                              [mod.module_id]: !isOpen,
                            }))
                          }
                          className="flex min-w-0 flex-1 items-center gap-2 text-left"
                        >
                          {isOpen ? (
                            <ChevronDown
                              size={15}
                              className="shrink-0 text-[var(--muted-foreground)]"
                            />
                          ) : (
                            <ChevronRight
                              size={15}
                              className="shrink-0 text-[var(--muted-foreground)]"
                            />
                          )}
                          <div className="min-w-0 flex-1">
                            <div className="truncate text-[14px] font-semibold text-[var(--foreground)]">
                              <InlineMathText text={mod.name} inlineDisplayMath />
                            </div>
                            <div className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                              {`${t("reviewWorkbench.diagnosis.moduleCoverageSummary", {
                                covered: mod.covered_kcs,
                                total: mod.total_kcs,
                                defaultValue: "{{covered}}/{{total}} concepts",
                              })} · ${pctLabel(mod.avg_mastery_pct)}${
                                mod.covered_kcs > 0 &&
                                typeof mod.covered_avg_mastery_pct === "number" &&
                                Number.isFinite(mod.covered_avg_mastery_pct) &&
                                mod.covered_avg_mastery_pct !== mod.avg_mastery_pct
                                  ? ` (${t("reviewWorkbench.diagnosis.coveredAvgAnnotation", {
                                      covered: mod.covered_kcs,
                                      pct: Math.round(mod.covered_avg_mastery_pct),
                                      defaultValue:
                                        "Practiced {{covered}} avg {{pct}}% (small sample)",
                                    })})`
                                  : ""
                              } · ${t(
                                "reviewWorkbench.diagnosis.moduleDueMistakes",
                                {
                                  due: mod.due_count,
                                  mistakes: mod.unresolved_mistakes,
                                },
                              )}`}
                            </div>
                          </div>
                        </button>

                        <button
                          type="button"
                          data-testid={`diagnosis-focus-module-${mod.module_id}`}
                          onClick={() =>
                            onStartTargeted({
                              subjectId,
                              moduleId: mod.module_id,
                            })
                          }
                          className="inline-flex min-h-[34px] shrink-0 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-border/70 bg-[var(--background)] px-2.5 py-1 text-[12.5px] font-medium text-[var(--foreground)] transition-colors duration-[var(--dt-duration-short)] ease-[var(--dt-ease-standard)] hover:border-[var(--primary)] hover:text-[var(--primary)]"
                        >
                          <Target size={13} aria-hidden="true" />
                          <span>
                            {t("reviewWorkbench.diagnosis.focusModuleBtn")}
                          </span>
                        </button>
                      </div>

                      {/* Segmented KC Status Strip (always shown when KCs exist, including cold start) */}
                      {stripSegments.length > 0 && (
                        <div className="mt-2.5 flex items-center gap-2.5">
                          <div
                            data-testid={`module-kc-strip-${mod.module_id}`}
                            role="img"
                            aria-label={t("reviewWorkbench.diagnosis.kcStripAria", {
                              defaultValue:
                                "{{name}} knowledge component mastery strip",
                              name: stripMathDelimitersToPlainText(mod.name),
                            })}
                            className="flex min-w-0 flex-1 items-center gap-1"
                          >
                            {stripSegments.map((seg) => (
                              <span
                                key={seg.id}
                                title={seg.label}
                                className={`h-1.5 min-w-[4px] flex-1 rounded-[2px] ${tierBarClass(seg.bucket)}`}
                              />
                            ))}
                          </div>
                          <span className="shrink-0 text-[12.5px] font-medium tabular-nums text-[var(--muted-foreground)]">
                            {pctLabel(mod.avg_mastery_pct)}
                          </span>
                        </div>
                      )}

                      {totalEv > 0 && (
                        <div
                          role="group"
                          aria-label={t("reviewWorkbench.diagnosis.evidenceBarLabel")}
                          className="mt-2 flex h-1.5 w-full overflow-hidden rounded-[var(--dt-radius-sm)] bg-[var(--muted)]"
                        >
                          {mod.evidence_counts.independent > 0 && (
                            <div
                              style={{
                                width: `${(mod.evidence_counts.independent / totalEv) * 100}%`,
                              }}
                              className="bg-[var(--success)]"
                              title={t("Independent")}
                            />
                          )}
                          {mod.evidence_counts.pending > 0 && (
                            <div
                              style={{
                                width: `${(mod.evidence_counts.pending / totalEv) * 100}%`,
                              }}
                              className="bg-[var(--info)]"
                              title={t("reviewWorkbench.diagnosis.pendingEvidence")}
                            />
                          )}
                          {mod.evidence_counts.hinted > 0 && (
                            <div
                              style={{
                                width: `${(mod.evidence_counts.hinted / totalEv) * 100}%`,
                              }}
                              className="bg-[var(--warning)]"
                              title={t("Used hints")}
                            />
                          )}
                          {mod.evidence_counts.revealed > 0 && (
                            <div
                              style={{
                                width: `${(mod.evidence_counts.revealed / totalEv) * 100}%`,
                              }}
                              className="bg-[var(--muted-foreground)]"
                              title={t("Answer revealed")}
                            />
                          )}
                          {mod.evidence_counts.unmastered > 0 && (
                            <div
                              style={{
                                width: `${(mod.evidence_counts.unmastered / totalEv) * 100}%`,
                              }}
                              className="bg-[var(--destructive)]"
                              title={t("Unmastered")}
                            />
                          )}
                        </div>
                      )}

                      {isOpen && mod.kcs.length > 0 && (
                        <ul className="mt-3 divide-y divide-border/60 border-t border-border/60">
                          {mod.kcs.map((kc) => {
                            const bucket = classifyKcTier(kc);
                            const rawKnown = Number.isFinite(kc.bkt_p_known)
                              ? kc.bkt_p_known
                              : 0;
                            const masteryPct = Math.max(
                              0,
                              Math.min(100, Math.round(rawKnown * 100)),
                            );
                            const conf =
                              kcConfidenceMap.get(kc.kc_id) ??
                              deriveKcConfidence(
                                kc,
                                historyByKc.get(normalizeKcId(kc.kc_id)) ?? [],
                                mod.evidence_counts,
                              );
                            const isEvidenceOpen = Boolean(
                              expandedKcEvidence[kc.kc_id],
                            );
                            const recencyText =
                              conf.recencyDays !== null
                                ? conf.recencyDays === 0
                                  ? t(
                                      "reviewWorkbench.diagnosis.evidenceRecencyToday",
                                      { defaultValue: "Recent: today" },
                                    )
                                  : t(
                                      "reviewWorkbench.diagnosis.evidenceRecencyDays",
                                      {
                                        defaultValue: "Recent: {{days}}d ago",
                                        days: conf.recencyDays,
                                      },
                                    )
                                : conf.retrievability !== null
                                  ? t(
                                      "reviewWorkbench.diagnosis.evidenceRecencyRecall",
                                      {
                                        defaultValue: "Retention {{pct}}%",
                                        pct: Math.round(conf.retrievability * 100),
                                      },
                                    )
                                  : t(
                                      "reviewWorkbench.diagnosis.evidenceRecencyNone",
                                      { defaultValue: "No recency timestamp" },
                                    );
                            return (
                              <li
                                key={kc.kc_id}
                                className="py-2 text-[12.5px]"
                              >
                                <div className="flex flex-wrap items-center justify-between gap-3">
                                  <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
                                    <span className="font-medium text-[var(--foreground)]">
                                      <InlineMathText text={kc.name} inlineDisplayMath />
                                    </span>
                                    <span
                                      className={`inline-flex items-center rounded-[var(--dt-radius-sm)] px-1.5 py-0.5 text-[12.5px] font-medium ${epistemicBadgeClass(
                                        kc.epistemic_tier,
                                      )}`}
                                    >
                                      {t(
                                        `reviewWorkbench.epistemic.${kc.epistemic_tier}`,
                                      )}
                                    </span>
                                    <button
                                      type="button"
                                      data-testid={`kc-confidence-badge-${kc.kc_id}`}
                                      aria-expanded={isEvidenceOpen}
                                      onClick={() => toggleKcEvidence(kc.kc_id)}
                                      className={`inline-flex items-center gap-1 rounded-[var(--dt-radius-sm)] px-1.5 py-0.5 text-[12.5px] font-medium transition-opacity duration-[var(--dt-duration-short)] ease-[var(--dt-ease-standard)] hover:opacity-85 ${confidenceBadgeClass(
                                        conf.level,
                                      )}`}
                                    >
                                      <span>
                                        {t(
                                          `reviewWorkbench.diagnosis.confidence.${conf.level}`,
                                          {
                                            defaultValue:
                                              CONFIDENCE_LEVEL_DEFAULTS[
                                                conf.level
                                              ],
                                          },
                                        )}
                                      </span>
                                      {isEvidenceOpen ? (
                                        <ChevronDown
                                          size={12}
                                          aria-hidden="true"
                                        />
                                      ) : (
                                        <ChevronRight
                                          size={12}
                                          aria-hidden="true"
                                        />
                                      )}
                                    </button>
                                    {kc.fire_implicit_credited && (
                                      <span className="text-[var(--info)]">
                                        {t("reviewWorkbench.diagnosis.fireCredited")}
                                      </span>
                                    )}
                                  </div>

                                  <div className="flex shrink-0 items-center gap-2.5 tabular-nums text-[var(--muted-foreground)]">
                                    <div
                                      data-testid={`kc-mastery-bar-${kc.kc_id}`}
                                      role="img"
                                      aria-label={
                                        bucket === "unstarted"
                                          ? t(
                                              "reviewWorkbench.diagnosis.kcRowMetricsUnstarted",
                                              {
                                                retention: "—",
                                                defaultValue:
                                                  "Mastery — · Retention {{retention}}",
                                              },
                                            )
                                          : t(
                                              "reviewWorkbench.diagnosis.kcMasteryShort",
                                              {
                                                defaultValue: "Mastery {{pct}}%",
                                                pct: masteryPct,
                                              },
                                            )
                                      }
                                      className="h-1.5 w-20 overflow-hidden rounded-[var(--dt-radius-full)] bg-[var(--muted)] sm:w-24"
                                    >
                                      <div
                                        className={`h-full rounded-[var(--dt-radius-full)] ${
                                          bucket === "unstarted"
                                            ? "bg-[var(--muted-foreground)]"
                                            : tierBarClass(bucket)
                                        }`}
                                        style={{
                                          width: `${
                                            bucket === "unstarted"
                                              ? 0
                                              : Math.max(6, masteryPct)
                                          }%`,
                                        }}
                                      />
                                    </div>
                                    <span>
                                      {(() => {
                                        const retentionStr =
                                          conf.retrievability !== null
                                            ? `${Math.round(conf.retrievability * 100)}%`
                                            : "—";
                                        const dueStr = t(
                                          "reviewWorkbench.diagnosis.kcDueCount",
                                          {
                                            count: finiteNonNegInt(kc.due_count),
                                          },
                                        );
                                        const metricsStr =
                                          bucket === "unstarted"
                                            ? t(
                                                "reviewWorkbench.diagnosis.kcRowMetricsUnstarted",
                                                {
                                                  retention: retentionStr,
                                                  defaultValue:
                                                    "Mastery — · Retention {{retention}}",
                                                },
                                              )
                                            : t(
                                                "reviewWorkbench.diagnosis.kcRowMetrics",
                                                {
                                                  mastery: masteryPct,
                                                  retention: retentionStr,
                                                  defaultValue:
                                                    "Mastery {{mastery}}% · Retention {{retention}}",
                                                },
                                              );
                                        return `${metricsStr} · ${dueStr}`;
                                      })()}
                                    </span>
                                    <button
                                      type="button"
                                      data-testid={`kc-focus-btn-${kc.kc_id}`}
                                      onClick={() =>
                                        onStartTargeted({
                                          subjectId: data.subject_id,
                                          moduleId: mod.module_id,
                                          kcId: kc.kc_id,
                                        })
                                      }
                                      className="inline-flex min-h-[28px] shrink-0 items-center gap-1 rounded-[var(--dt-radius-sm)] border border-border/70 bg-[var(--background)] px-2 py-0.5 text-[12px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                                    >
                                      <Target size={12} aria-hidden="true" />
                                      <span>
                                        {t("reviewWorkbench.diagnosis.focusKcBtn", {
                                          defaultValue: "练习",
                                        })}
                                      </span>
                                    </button>
                                  </div>
                                </div>

                                {isEvidenceOpen && (
                                  <div
                                    data-testid={`kc-evidence-chain-${kc.kc_id}`}
                                    className="mt-2 space-y-1.5 rounded-[var(--dt-radius-md)] border border-border/60 bg-[var(--background)] p-2.5 text-[12.5px] text-[var(--foreground-secondary)]"
                                  >
                                    <p className="text-[var(--foreground)]">
                                      {t(
                                        `reviewWorkbench.diagnosis.evidenceChainReason.${conf.reasonCode}`,
                                        {
                                          defaultValue:
                                            EVIDENCE_REASON_DEFAULTS[
                                              conf.reasonCode
                                            ],
                                        },
                                      )}
                                    </p>
                                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 tabular-nums text-[var(--muted-foreground)]">
                                      <span>
                                        {t(
                                          "reviewWorkbench.diagnosis.evidenceChainMetrics",
                                          {
                                            defaultValue:
                                              "{{verified}} independent verified · {{cards}} cards · {{recency}}",
                                            verified: conf.independentEvidence,
                                            cards: conf.cardCount,
                                            recency: recencyText,
                                          },
                                        )}
                                      </span>
                                      {kc.fire_implicit_credited && (
                                        <span className="text-[var(--info)]">
                                          {t(
                                            "reviewWorkbench.diagnosis.evidenceFireNote",
                                            {
                                              defaultValue:
                                                "FIRe implicit credits: {{count}}",
                                              count: finiteNonNegInt(
                                                kc.fire_consecutive_implicit,
                                              ),
                                            },
                                          )}
                                        </span>
                                      )}
                                      {conf.kcHistory.length === 0 &&
                                        totalEv > 0 && (
                                          <span>
                                            {t(
                                              "reviewWorkbench.diagnosis.evidenceModuleFallback",
                                              {
                                                defaultValue:
                                                  "Module evidence: {{independent}} independent, {{guided}} hinted/revealed",
                                                independent:
                                                  mod.evidence_counts.independent,
                                                guided:
                                                  mod.evidence_counts.hinted +
                                                  mod.evidence_counts.revealed,
                                              },
                                            )}
                                          </span>
                                        )}
                                    </div>
                                    {(() => {
                                      const inspectableHistory = conf.kcHistory
                                        .filter(
                                          (item): item is typeof item & { entry_id: number } =>
                                            item.entry_id != null,
                                        )
                                        .slice(0, 3);
                                      if (inspectableHistory.length === 0) return null;
                                      return (
                                        <div className="flex flex-wrap items-center gap-2">
                                          <span className="text-[var(--muted-foreground)]">
                                            {t(
                                              "reviewWorkbench.diagnosis.evidenceRecentAttempts",
                                              { defaultValue: "Recent attempts:" },
                                            )}
                                          </span>
                                          {inspectableHistory.map((item) => (
                                            <button
                                              key={item.attempt_key}
                                              type="button"
                                              onClick={() =>
                                                item.content_workspace_id
                                                  ? onInspectEntry(
                                                      item.entry_id,
                                                      item.content_workspace_id,
                                                    )
                                                  : onInspectEntry(item.entry_id)
                                              }
                                              className="inline-flex items-center gap-1 rounded-[var(--dt-radius-sm)] border border-border/60 bg-[var(--card)] px-1.5 py-0.5 font-medium tabular-nums text-[var(--primary)] hover:border-primary/45 hover:underline"
                                            >
                                              <span>{`#${item.entry_id}`}</span>
                                              {item.verdict_badge ? (
                                                <span className="text-[var(--foreground-secondary)]">
                                                  {historyVerdictLabel(item.verdict_badge, t)}
                                                </span>
                                              ) : null}
                                            </button>
                                          ))}
                                        </div>
                                      );
                                    })()}
                                  </div>
                                )}
                              </li>
                            );
                          })}
                        </ul>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          <details
            className="rounded-[var(--dt-radius-lg)] border border-border/70 bg-[var(--card)]"
            onToggle={(event) => setInsightsOpen(event.currentTarget.open)}
          >
            <summary className="cursor-pointer px-4 py-3 text-[13px] font-medium text-[var(--foreground)]">
              {t("Practice analytics")}
            </summary>
            <div className="border-t border-border/60 p-4">
              {insightsOpen ? (
                <PracticeInsights
                  courseId=""
                  revision={0}
                  workspaceId={workspaceId}
                />
              ) : null}
            </div>
          </details>
        </>
      )}
    </section>
  );
}
