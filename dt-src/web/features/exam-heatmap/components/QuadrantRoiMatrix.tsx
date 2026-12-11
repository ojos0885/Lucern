"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Flame,
  Inbox,
  Loader2,
  ShieldAlert,
  Sparkles,
  Target,
  Upload,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  fetchExamHeatmapOverlay,
  listExamPaperSets,
  type ExamKcHeatSummary,
  type ExamOverlayMode,
  type ExamOverlayResponse,
  type ExamPaperSetSummary,
  type ExamQuadrant,
  type KaoyanTrack,
} from "@/features/exam-heatmap/transport/exam-heatmap-api";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  ChapterYearHeatmapMatrix,
  fallbackUnitIdFromKc,
  heatBucketStyle,
  type HeatScoreBucket,
} from "./ChapterYearHeatmapMatrix";
import { QuadrantScatterChart } from "./QuadrantScatterChart";

const LazyExamProvenancePopover = dynamic(
  () =>
    import("./ExamProvenancePopover").then((m) => m.ExamProvenancePopover),
  { ssr: false },
);

const LazyMappingInboxModal = dynamic(
  () => import("./MappingInboxModal").then((m) => m.MappingInboxModal),
  { ssr: false },
);

const LazyM0MicroPatchDrawer = dynamic(
  () => import("./M0MicroPatchDrawer").then((m) => m.M0MicroPatchDrawer),
  { ssr: false },
);

const LazyExamSetManagerDrawer = dynamic(
  () =>
    import("./ExamSetManagerDrawer").then((m) => m.ExamSetManagerDrawer),
  { ssr: false },
);

export interface QuadrantRoiMatrixProps {
  subjectId: string;
  workspaceId?: string;
  selectedSetId?: string | null;
  refreshToken?: number;
  hideToolbarUpload?: boolean;
  onOpenSetManager?: () => void;
  onOpenM0?: () => void;
  onStartTargeted?: (params: {
    subjectId?: string;
    moduleId?: string;
    misconceptionCode?: string;
  }) => void;
}

const LEGEND_BUCKETS: readonly { bucket: HeatScoreBucket; key: string; fallback: string }[] = [
  { bucket: 0, key: "examHeatmap.matrix.legendBucket0", fallback: "0" },
  { bucket: 1, key: "examHeatmap.matrix.legendBucket1", fallback: "1–5" },
  { bucket: 2, key: "examHeatmap.matrix.legendBucket2", fallback: "6–11" },
  { bucket: 3, key: "examHeatmap.matrix.legendBucket3", fallback: "12–19" },
  { bucket: 4, key: "examHeatmap.matrix.legendBucket4", fallback: "20+ pts" },
];

function heatBarColor(heatLevel: number): string {
  switch (heatLevel) {
    case 4:
      return "var(--primary)";
    case 3:
      return "color-mix(in srgb, var(--primary) 65%, var(--card))";
    case 2:
      return "color-mix(in srgb, var(--primary) 40%, var(--card))";
    case 1:
      return "color-mix(in srgb, var(--primary) 20%, var(--card))";
    case 0:
    default:
      return "var(--border)";
  }
}

function summarizeKcEvidence(kc: ExamKcHeatSummary): {
  totalPoints: number;
  years: number[];
  totalEvCount: number;
} {
  let pts = 0;
  const yearSet = new Set<number>();
  const off = kc.official_evidence ?? [];
  const usr = kc.user_evidence ?? [];
  for (const ev of off) {
    pts += Number(ev.points || 0);
    const y = Math.trunc(Number(ev.exam_year));
    if (Number.isInteger(y) && y > 0) yearSet.add(y);
  }
  for (const ev of usr) {
    pts += Number(ev.points || 0);
    const y = Math.trunc(Number(ev.exam_year));
    if (Number.isInteger(y) && y > 0) yearSet.add(y);
  }
  return {
    totalPoints: Math.round(pts * 10) / 10,
    years: [...yearSet].sort((a, b) => a - b),
    totalEvCount: off.length + usr.length,
  };
}

export function QuadrantRoiMatrix({
  subjectId,
  workspaceId,
  selectedSetId: selectedSetIdProp,
  refreshToken = 0,
  hideToolbarUpload = false,
  onOpenSetManager,
  onOpenM0,
  onStartTargeted,
}: QuadrantRoiMatrixProps) {
  const { t } = useTranslation();
  const [track, setTrack] = useState<KaoyanTrack>("M1");
  const [mode, setMode] = useState<ExamOverlayMode>("blended");
  const [sets, setSets] = useState<ExamPaperSetSummary[]>([]);
  const [internalSetState, setInternalSetState] = useState<{
    subjectId: string;
    setId: string | null;
  }>({ subjectId, setId: null });
  const [overlayState, setOverlayState] = useState<{
    subjectId: string;
    data: ExamOverlayResponse | null;
  }>({ subjectId: "", data: null });
  const [loadedKey, setLoadedKey] = useState("");
  const [refreshSeq, setRefreshSeq] = useState(0);
  const [activeQuadrant, setActiveQuadrant] = useState<ExamQuadrant | null>(
    null,
  );
  const [selectedUnitId, setSelectedUnitId] = useState<string | null>(null);
  const [selectedYear, setSelectedYear] = useState<number | null>(null);
  const [provenanceKc, setProvenanceKc] = useState<ExamKcHeatSummary | null>(
    null,
  );
  const [inboxOpen, setInboxOpen] = useState(false);
  const [m0Open, setM0Open] = useState(false);
  const [localSetManagerOpen, setLocalSetManagerOpen] = useState(false);

  const internalSelectedSetId =
    internalSetState.subjectId === subjectId ? internalSetState.setId : null;
  const rawSelectedSetId = selectedSetIdProp ?? internalSelectedSetId;
  const selectedSetId =
    rawSelectedSetId &&
    (loadedKey === "" || sets.some((s) => s.set_id === rawSelectedSetId))
      ? rawSelectedSetId
      : sets[0]?.set_id ?? null;
  const overlay =
    overlayState.subjectId === subjectId ? overlayState.data : null;

  const isKaoyanSubject =
    subjectId === "u_calc" ||
    subjectId === "u_linalg" ||
    subjectId === "u_prob";

  const requestKey = subjectId
    ? `${subjectId}:${workspaceId ?? ""}:${track}:${mode}:${selectedSetId ?? ""}:${refreshSeq}:${refreshToken}`
    : "";

  const fetchMatrixData = useCallback(async () => {
    if (!subjectId) return;
    try {
      const setsRes = await listExamPaperSets(
        { scope_kind: "atlas_subject", scope_id: subjectId },
        workspaceId,
      ).catch(() => ({ sets: [] as ExamPaperSetSummary[] }));
      const loadedSets = setsRes.sets ?? [];
      setSets(loadedSets);
      const candidateSetId = selectedSetIdProp ?? internalSelectedSetId;
      const validCandidateSetId =
        candidateSetId && loadedSets.some((s) => s.set_id === candidateSetId)
          ? candidateSetId
          : null;
      const effectiveSetId =
        validCandidateSetId ??
        (loadedSets[0]?.set_id ? loadedSets[0].set_id : null);
      if (effectiveSetId !== internalSelectedSetId) {
        setInternalSetState({ subjectId, setId: effectiveSetId });
      }
      const res = await fetchExamHeatmapOverlay(
        {
          scope_kind: "atlas_subject",
          scope_id: subjectId,
          track,
          mode: effectiveSetId ? mode : "official_only",
          set_id: effectiveSetId,
        },
        workspaceId,
      );
      setOverlayState({ subjectId, data: res });
    } catch {
      setOverlayState({ subjectId, data: null });
    } finally {
      setLoadedKey(requestKey);
    }
  }, [
    internalSelectedSetId,
    mode,
    requestKey,
    selectedSetIdProp,
    subjectId,
    track,
    workspaceId,
  ]);

  useEffect(() => {
    if (!subjectId) return;
    let alive = true;
    void Promise.resolve().then(() => {
      if (alive) return fetchMatrixData();
    });
    return () => {
      alive = false;
    };
  }, [fetchMatrixData, subjectId]);

  const loading = Boolean(subjectId) && loadedKey !== requestKey;

  const allKcs = useMemo(
    () => (overlay?.kc_heat ? Object.values(overlay.kc_heat) : []),
    [overlay],
  );

  const topRoiKcs = useMemo(() => {
    if (allKcs.length === 0) return [];
    const filtered = allKcs.filter((item) => {
      if (activeQuadrant && item.quadrant !== activeQuadrant) return false;
      const itemUnit = item.unit_id || fallbackUnitIdFromKc(item.kc_id);
      if (selectedUnitId && itemUnit !== selectedUnitId) return false;
      if (selectedYear !== null) {
        const hasYear =
          (item.official_evidence ?? []).some(
            (ev) => Math.trunc(Number(ev.exam_year)) === selectedYear,
          ) ||
          (item.user_evidence ?? []).some(
            (ev) => Math.trunc(Number(ev.exam_year)) === selectedYear,
          );
        if (!hasYear) return false;
      }
      return true;
    });
    const limit = selectedUnitId ? 20 : 8;
    return [...filtered]
      .sort((a, b) => {
        if (b.roi !== a.roi) return b.roi - a.roi;
        return b.exam_weight - a.exam_weight;
      })
      .slice(0, limit);
  }, [activeQuadrant, allKcs, selectedUnitId, selectedYear]);

  const isEmpty =
    !loading &&
    (!overlay || !overlay.kc_heat || Object.keys(overlay.kc_heat).length === 0);

  const hasActiveFilter = Boolean(
    activeQuadrant || selectedUnitId || selectedYear !== null,
  );

  const handleSelectUnit = useCallback((unitId: string) => {
    setSelectedUnitId((prev) => (prev === unitId ? null : unitId));
    setSelectedYear(null);
  }, []);

  const handleSelectCell = useCallback(
    (unitId: string, year: number) => {
      if (selectedUnitId === unitId && selectedYear === year) {
        setSelectedUnitId(null);
        setSelectedYear(null);
      } else {
        setSelectedUnitId(unitId);
        setSelectedYear(year);
      }
    },
    [selectedUnitId, selectedYear],
  );

  const handleToggleQuadrant = useCallback((q: ExamQuadrant) => {
    setActiveQuadrant((prev) => (prev === q ? null : q));
  }, []);

  const clearAllFilters = useCallback(() => {
    setActiveQuadrant(null);
    setSelectedUnitId(null);
    setSelectedYear(null);
  }, []);

  const handleOpenSetManager = useCallback(() => {
    if (onOpenSetManager) {
      onOpenSetManager();
    } else {
      setLocalSetManagerOpen(true);
    }
  }, [onOpenSetManager]);

  const handleOpenM0 = useCallback(() => {
    if (onOpenM0) {
      onOpenM0();
    } else {
      setM0Open(true);
    }
  }, [onOpenM0]);

  const readinessPct = overlay
    ? Math.round((overlay.quadrant_summary.weighted_readiness || 0) * 100)
    : 0;
  const activeSet = sets.find((s) => s.set_id === selectedSetId) ?? null;
  const inboxCount =
    overlay?.user_set_meta?.unmapped_inbox_count ??
    activeSet?.unmapped_inbox_count ??
    0;

  const selectedUnitLabel = selectedUnitId
    ? overlay?.unit_heat?.[selectedUnitId]?.unit_name_zh || selectedUnitId
    : "";

  return (
    <>
      <section
        data-testid="quadrant-roi-matrix"
        aria-label={t("examHeatmap.matrix.sectionAria", {
          defaultValue: "Exam Frequency ROI Quadrant Matrix",
        })}
        className="min-w-0 space-y-4 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4 sm:p-5"
      >
        {/* Unified 1-Row Control Bar */}
        <div className="flex flex-wrap items-center justify-between gap-2.5 border-b border-[var(--border)] pb-3">
          <div className="flex min-w-0 items-center gap-2.5">
            <Flame
              size={17}
              className="shrink-0 text-[var(--primary)]"
              aria-hidden="true"
            />
            <div className="min-w-0">
              <h3 className="font-serif text-[15px] font-semibold text-[var(--foreground)]">
                {t("examHeatmap.matrix.title", {
                  defaultValue: "Exam Frequency & ROI Quadrant Matrix",
                })}
              </h3>
              <p className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                {t("examHeatmap.matrix.readinessLine", {
                  pct: readinessPct,
                  defaultValue: "Weighted exam readiness: {{pct}}%",
                })}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {isKaoyanSubject ? (
              <div className="inline-flex rounded-lg border border-[var(--border)] bg-[var(--background)] p-0.5">
                {(["M1", "M2", "M3"] as const).map((tr) => (
                  <button
                    key={tr}
                    type="button"
                    aria-pressed={track === tr}
                    onClick={() => {
                      setTrack(tr);
                      clearAllFilters();
                    }}
                    className={`rounded-md px-2 py-1 text-[12px] font-medium tabular-nums transition-colors ${
                      track === tr
                        ? "border border-primary/35 bg-[var(--accent)] text-[var(--accent-foreground)]"
                        : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                    }`}
                  >
                    {tr}
                  </button>
                ))}
              </div>
            ) : null}

            <div className="inline-flex rounded-lg border border-[var(--border)] bg-[var(--background)] p-0.5">
              {(["official_only", "user_set_only", "blended"] as const).map(
                (m) => (
                  <button
                    key={m}
                    type="button"
                    aria-pressed={mode === m}
                    onClick={() => {
                      setMode(m);
                      clearAllFilters();
                    }}
                    className={`rounded-md px-2 py-1 text-[12px] font-medium transition-colors ${
                      mode === m
                        ? "bg-[var(--accent)] text-[var(--accent-foreground)]"
                        : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                    }`}
                  >
                    {m === "official_only"
                      ? t("examHeatmap.mode.official_only", {
                          defaultValue: "5-Yr Official",
                        })
                      : m === "user_set_only"
                        ? t("examHeatmap.mode.user_set_only", {
                            defaultValue: "My Papers",
                          })
                        : t("examHeatmap.mode.blended", {
                            defaultValue: "Blended",
                          })}
                  </button>
                ),
              )}
            </div>

            {/* 5-tier Warm Terracotta Score Legend */}
            <div
              data-testid="heatmap-score-legend"
              className="hidden items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-[12px] sm:inline-flex"
            >
              <span className="mr-0.5 text-[var(--muted-foreground)]">
                {t("examHeatmap.matrix.legendLabel", {
                  defaultValue: "Score (5-yr)",
                })}
              </span>
              {LEGEND_BUCKETS.map((item) => {
                const style = heatBucketStyle(item.bucket);
                return (
                  <span
                    key={item.bucket}
                    style={{
                      backgroundColor: style.backgroundColor,
                      color: style.color,
                    }}
                    className="inline-flex h-5 items-center rounded border border-[var(--border)] px-1.5 text-[12px] font-medium tabular-nums"
                  >
                    {t(item.key, { defaultValue: item.fallback })}
                  </span>
                );
              })}
            </div>

            {subjectId === "u_calc" ? (
              <button
                type="button"
                data-testid="heatmap-open-m0-btn"
                onClick={handleOpenM0}
                className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12px] font-medium text-[var(--foreground)] transition-[border-color,color,transform] hover:border-[var(--primary)] hover:text-[var(--primary)] active:scale-[0.97]"
              >
                <Sparkles
                  size={12}
                  className="text-[var(--primary)]"
                  aria-hidden="true"
                />
                <span>
                  {t("examHeatmap.m0.quickBtn", {
                    defaultValue: "M0 Bridge Pack",
                  })}
                </span>
              </button>
            ) : null}

            {!isEmpty && !hideToolbarUpload ? (
              <button
                type="button"
                data-testid="heatmap-manage-sets-btn"
                onClick={handleOpenSetManager}
                className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12px] font-medium text-[var(--foreground)] transition-[border-color,color,transform] hover:border-[var(--primary)] hover:text-[var(--primary)] active:scale-[0.97]"
              >
                <Upload size={12} aria-hidden="true" />
                <span>
                  {t("examHeatmap.matrix.uploadPapersBtn", {
                    defaultValue: "Upload Papers",
                  })}
                </span>
              </button>
            ) : null}

            {selectedSetId && inboxCount > 0 ? (
              <button
                type="button"
                data-testid="matrix-open-inbox-btn"
                onClick={() => setInboxOpen(true)}
                className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--warning)] bg-[var(--warning-surface)] px-2.5 text-[12px] font-medium text-[var(--warning-foreground)]"
              >
                <Inbox size={12} aria-hidden="true" />
                <span>
                  {t("examHeatmap.sets.inboxBtn", {
                    count: inboxCount,
                    defaultValue: "Inbox ({{count}})",
                  })}
                </span>
              </button>
            ) : null}
          </div>
        </div>

        {loading && !overlay ? (
          <div className="flex items-center justify-center gap-2 py-10 text-[13px] text-[var(--muted-foreground)]">
            <Loader2 size={15} className="animate-spin" aria-hidden="true" />
            <span>
              {t("examHeatmap.matrix.loading", {
                defaultValue: "Computing exam ROI quadrants...",
              })}
            </span>
          </div>
        ) : isEmpty ? (
          <div
            data-testid="quadrant-roi-empty-card"
            className="flex flex-col items-start gap-3 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-5"
          >
            <div className="flex items-start gap-3">
              <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] text-[var(--primary)]">
                <Flame size={17} aria-hidden="true" />
              </span>
              <div className="space-y-1">
                <h4 className="font-serif text-[14.5px] font-semibold text-[var(--foreground)]">
                  {t("examHeatmap.matrix.emptyTitle", {
                    defaultValue: "No Exam Heatmap Data Yet for This Subject",
                  })}
                </h4>
                <p className="text-[13px] leading-5 text-[var(--muted-foreground)]">
                  {t("examHeatmap.matrix.emptyDesc", {
                    defaultValue:
                      "Upload past exams or mock papers to compute your personal exam frequency and ROI matrix.",
                  })}
                </p>
              </div>
            </div>
            <button
              type="button"
              data-testid="quadrant-empty-upload-btn"
              onClick={handleOpenSetManager}
              className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3.5 text-[13px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 active:scale-[0.97] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] sm:min-h-[36px]"
            >
              <Upload size={14} aria-hidden="true" />
              <span>
                {t("examHeatmap.matrix.emptyUploadBtn", {
                  defaultValue: "Upload Papers to Build Heatmap",
                })}
              </span>
            </button>
          </div>
        ) : overlay ? (
          <>
            {/* 2-Column Analytics Stage */}
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
              <div className="min-w-0 lg:col-span-7">
                <ChapterYearHeatmapMatrix
                  overlay={overlay}
                  selectedUnitId={selectedUnitId}
                  selectedYear={selectedYear}
                  onSelectUnit={handleSelectUnit}
                  onSelectCell={handleSelectCell}
                />
              </div>
              <div className="min-w-0 lg:col-span-5">
                <QuadrantScatterChart
                  kcs={allKcs}
                  quadrantSummary={overlay.quadrant_summary}
                  activeQuadrant={activeQuadrant}
                  selectedUnitId={selectedUnitId}
                  onToggleQuadrant={handleToggleQuadrant}
                  onSelectKc={(kc) => setProvenanceKc(kc)}
                />
              </div>
            </div>

            {/* Editorial Bottom Action List */}
            <div className="space-y-2.5 pt-1">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[12.5px]">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-serif text-[14px] font-semibold text-[var(--foreground)]">
                    {t("examHeatmap.matrix.topRoiHeading", {
                      defaultValue: "Top ROI Focus Concepts",
                    })}
                  </span>
                  {selectedUnitId ? (
                    <span className="inline-flex items-center rounded-full border border-[var(--border)] bg-[var(--background)] px-2.5 py-0.5 text-[12px] text-[var(--foreground-secondary)]">
                      {selectedYear !== null
                        ? t("examHeatmap.matrix.activeFilterYear", {
                            unit: selectedUnitLabel,
                            year: selectedYear,
                            defaultValue: "Filtered: {{unit}} · {{year}}",
                          })
                        : t("examHeatmap.matrix.activeFilterUnit", {
                            unit: selectedUnitLabel,
                            defaultValue: "Filtered: {{unit}}",
                          })}
                    </span>
                  ) : null}
                </div>

                {hasActiveFilter ? (
                  <button
                    type="button"
                    data-testid="heatmap-clear-filters-btn"
                    onClick={clearAllFilters}
                    className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-[12px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                  >
                    <X size={12} aria-hidden="true" />
                    <span>
                      {t("examHeatmap.matrix.clearAllFiltersBtn", {
                        defaultValue: "Clear filter",
                      })}
                    </span>
                  </button>
                ) : null}
              </div>

              {topRoiKcs.length > 0 ? (
                <ul className="divide-y divide-[var(--border)] rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)]">
                  {topRoiKcs.map((kc, idx) => {
                    const stats = summarizeKcEvidence(kc);
                    const masteryPct = Math.round(kc.honest_mastery * 100);
                    const yearsText = stats.years.join("/");
                    const ptsText = Number.isInteger(stats.totalPoints)
                      ? String(stats.totalPoints)
                      : stats.totalPoints.toFixed(1);
                    const isTopFocus = idx === 0;

                    return (
                      <li
                        key={kc.kc_id}
                        data-testid={`roi-kc-row-${kc.kc_id}`}
                        className="flex flex-wrap items-center justify-between gap-3 px-3.5 py-2.5 text-[12.5px]"
                      >
                        <div className="flex min-w-0 flex-1 items-stretch gap-3">
                          <span
                            aria-label={t("examHeatmap.matrix.heatBarAria", {
                              level: kc.heat_level,
                              defaultValue: "Heat level {{level}} of 4",
                            })}
                            className="w-[3px] shrink-0 self-stretch rounded-full"
                            style={{
                              backgroundColor: heatBarColor(kc.heat_level),
                            }}
                          />
                          <div className="min-w-0 flex-1 space-y-0.5">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="font-medium text-[var(--foreground)]">
                                <InlineMathText
                                  text={kc.kc_name || kc.kc_id}
                                  inlineDisplayMath
                                />
                              </span>
                              {kc.is_overconfident_cbm ? (
                                <span className="inline-flex items-center gap-1 rounded bg-[var(--warning-surface)] px-1.5 py-0.5 text-[12px] text-[var(--warning-foreground)]">
                                  <ShieldAlert
                                    size={11}
                                    aria-hidden="true"
                                  />
                                  {t("examHeatmap.matrix.cbmFlag", {
                                    defaultValue: "CBM Risk",
                                  })}
                                </span>
                              ) : null}
                            </div>
                            <div className="text-[12px] tabular-nums text-[var(--muted-foreground)]">
                              {stats.years.length > 0
                                ? t("examHeatmap.matrix.studentMetricsLine", {
                                    pts: ptsText,
                                    years: yearsText,
                                    mastery: masteryPct,
                                    defaultValue:
                                      "5-yr {{pts}} pts · Tested {{years}} · Mastery {{mastery}}%",
                                  })
                                : stats.totalPoints > 0
                                  ? t(
                                      "examHeatmap.matrix.studentMetricsNoYearLine",
                                      {
                                        pts: ptsText,
                                        mastery: masteryPct,
                                        evidence: stats.totalEvCount,
                                        defaultValue:
                                          "5-yr {{pts}} pts · Mastery {{mastery}}% · {{evidence}} sources",
                                      },
                                    )
                                  : t(
                                      "examHeatmap.matrix.fallbackMetricsLine",
                                      {
                                        weight: kc.exam_weight.toFixed(2),
                                        mastery: masteryPct,
                                        evidence: stats.totalEvCount,
                                        defaultValue:
                                          "Weight {{weight}} · Mastery {{mastery}}% · {{evidence}} sources",
                                      },
                                    )}
                            </div>
                          </div>
                        </div>

                        <div className="flex shrink-0 items-center gap-1.5">
                          <button
                            type="button"
                            data-testid={`roi-provenance-btn-${kc.kc_id}`}
                            title={t("examHeatmap.matrix.provenanceTooltip", {
                              defaultValue:
                                "View original exam paper appearances and jump to source pages",
                            })}
                            onClick={() => setProvenanceKc(kc)}
                            className={`inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-[12px] font-medium transition-[border-color,color,transform] hover:border-[var(--primary)] hover:text-[var(--primary)] active:scale-[0.97] ${
                              stats.totalEvCount > 0
                                ? "text-[var(--foreground)]"
                                : "text-[var(--muted-foreground)]"
                            }`}
                          >
                            <span>
                              {t("examHeatmap.matrix.provenanceBtn", {
                                defaultValue: "Provenance",
                              })}
                            </span>
                            {stats.totalEvCount > 0 ? (
                              <span className="tabular-nums text-[var(--primary)]">
                                {stats.totalEvCount}
                              </span>
                            ) : null}
                          </button>
                          {onStartTargeted ? (
                            <button
                              type="button"
                              data-testid={`roi-practice-btn-${kc.kc_id}`}
                              onClick={() =>
                                onStartTargeted({
                                  subjectId,
                                  ...(kc.unit_id
                                    ? { moduleId: kc.unit_id }
                                    : {}),
                                })
                              }
                              className={
                                isTopFocus
                                  ? "inline-flex h-8 items-center gap-1 rounded-lg bg-[var(--primary)] px-3 text-[12px] font-medium text-[var(--primary-foreground)] transition-[opacity,transform] hover:opacity-90 active:scale-[0.97]"
                                  : "inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-[12px] font-medium text-[var(--foreground)] transition-[border-color,color,transform] hover:border-[var(--primary)] hover:text-[var(--primary)] active:scale-[0.97]"
                              }
                            >
                              {isTopFocus ? (
                                <Target size={12} aria-hidden="true" />
                              ) : null}
                              <span>
                                {isTopFocus
                                  ? t("examHeatmap.matrix.startFocusBtn", {
                                      defaultValue: "Start Focus",
                                    })
                                  : t("examHeatmap.matrix.practiceShortBtn", {
                                      defaultValue: "Practice",
                                    })}
                              </span>
                            </button>
                          ) : null}
                        </div>
                      </li>
                    );
                  })}
                </ul>
              ) : (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] px-3.5 py-4 text-[12.5px] text-[var(--muted-foreground)]">
                  <span>
                    {t("examHeatmap.matrix.noFilteredConcepts", {
                      defaultValue:
                        "No concepts match the current chapter/quadrant filter.",
                    })}
                  </span>
                  {hasActiveFilter ? (
                    <button
                      type="button"
                      onClick={clearAllFilters}
                      className="text-[12px] font-medium text-[var(--primary)] hover:underline"
                    >
                      {t("examHeatmap.matrix.clearAllFiltersBtn", {
                        defaultValue: "Clear filter",
                      })}
                    </button>
                  ) : null}
                </div>
              )}
            </div>

            {provenanceKc ? (
              <LazyExamProvenancePopover
                modal
                kcName={provenanceKc.kc_name || provenanceKc.kc_id}
                kcHeat={provenanceKc}
                onClose={() => setProvenanceKc(null)}
                onOpenSetManager={() => {
                  setProvenanceKc(null);
                  handleOpenSetManager();
                }}
              />
            ) : null}
          </>
        ) : null}
      </section>

      {inboxOpen && selectedSetId ? (
        <LazyMappingInboxModal
          open={inboxOpen}
          setId={selectedSetId}
          setName={overlay?.user_set_meta?.name ?? activeSet?.name}
          workspaceId={workspaceId}
          onClose={() => setInboxOpen(false)}
          onResolved={() => setRefreshSeq((n) => n + 1)}
        />
      ) : null}

      {!onOpenM0 && m0Open ? (
        <LazyM0MicroPatchDrawer
          open={m0Open}
          subjectId={subjectId}
          workspaceId={workspaceId}
          onClose={() => setM0Open(false)}
        />
      ) : null}

      {!onOpenSetManager && localSetManagerOpen ? (
        <LazyExamSetManagerDrawer
          open={localSetManagerOpen}
          workspaceId={workspaceId}
          defaultScopeId={subjectId || "u_calc"}
          defaultTrack={track}
          onClose={() => setLocalSetManagerOpen(false)}
          onSetsChanged={() => setRefreshSeq((n) => n + 1)}
          onSelectSet={(set) => {
            setInternalSetState({ subjectId, setId: set.set_id });
            setRefreshSeq((n) => n + 1);
          }}
        />
      ) : null}
    </>
  );
}
