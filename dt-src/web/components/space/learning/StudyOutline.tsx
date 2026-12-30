"use client";

/**
 * The study screen's outline rail.
 *
 * Same information as ``ModuleOutline`` on the topic page, at a tenth of the
 * weight: this one sits beside a conversation, so it has to read as
 * peripheral. It borrows that page's state language — fill → ring → outline,
 * never hue alone — and drops everything else: no card, no tinted number
 * chips, no dashed rules. What structure remains is one hairline rail per
 * module, which is enough to say "these belong together" without drawing a
 * second box inside a column that is already bounded.
 */

import dynamic from "next/dynamic";
import { useMemo, useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  Search,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";
import { InlineMathText } from "@/shared/ui/InlineMathText";

import type { MapKnowledgePoint, MapModule, MasteryTopic } from "@/lib/learning-api";
import { stripMathDelimitersToPlainText } from "@/lib/math-plain-text";
import { plainMathLabel } from "@/lib/session-title";
import type { StopLineSpec } from "@/features/pedagogy/model/stop-line";
import { toggleStopLineCriterion } from "@/features/pedagogy/transport/stop-line-api";

const StopLineVerifyDialog = dynamic(
  () =>
    import("@/features/pedagogy/components/StopLineVerifyDialog").then(
      (mod) => mod.StopLineVerifyDialog,
    ),
  { ssr: false },
);

function stripInternalOutlineMeta(raw: string): string {
  return String(raw || "")
    .replace(
      /\s*[（(]\s*(?:\*\*)?\s*(?:科内并行起点(?:\s*[#＃]?\d+)?|[MI]\d+[a-z]?|L[0-2]|Tier\s*[A-C])\s*(?:\*\*)?\s*[）)]/gi,
      "",
    )
    .replace(/\s{2,}/g, " ")
    .trim();
}

/** 6px dot on the rail: filled = mastered, ring = current, hollow = ahead. */
function PointMark({
  point,
  current,
  justMastered,
}: {
  point: MapKnowledgePoint;
  current: boolean;
  /** Crossed into mastered moments ago — replay the transition. */
  justMastered: boolean;
}) {
  if (point.status === "mastered") {
    return (
      <span
        className={`h-[7px] w-[7px] rounded-full bg-[var(--primary)] ${
          justMastered ? "mastery-just-mastered-dot" : ""
        }`}
      />
    );
  }
  if (current) {
    return (
      <span className="h-[7px] w-[7px] rounded-full bg-[var(--background)] ring-2 ring-[var(--primary)]" />
    );
  }
  return (
    <span
      className={`h-[7px] w-[7px] rounded-full border ${
        point.status === "learning"
          ? "border-primary/60"
          : "border-muted-foreground/35"
      }`}
    />
  );
}

export function StudyOutline({
  topic,
  bookId,
  currentPointId,
  activePointId,
  justMasteredId,
  prunedKcIds,
  masteredOverride,
  totalOverride,
  collapsed,
  onToggleCollapsed,
  onTopicRefresh,
  onSelectPoint,
}: {
  topic: MasteryTopic;
  bookId?: string;
  /** The waypoint the tutor is on — highlighted when activePointId is unset. */
  currentPointId: string;
  /** Active knowledge point currently loaded on the classroom stage. */
  activePointId?: string;
  /** Knowledge point that just cleared its gate, for the arrival animation. */
  justMasteredId?: string | null;
  /** Optional KC IDs outside the active exam track, softly tucked into an expandable section. */
  prunedKcIds?: readonly string[];
  /** Optional subject-level counts synced with top header bar (avoids 0/207 vs 0/469 mismatch). */
  masteredOverride?: number;
  totalOverride?: number;
  collapsed: boolean;
  onToggleCollapsed: () => void;
  onTopicRefresh?: () => void;
  onSelectPoint?: (point: MapKnowledgePoint, module: MapModule) => void;
}) {
  const { t } = useTranslation();
  const mastered = masteredOverride ?? topic.map.counts.mastered;
  const total = totalOverride ?? topic.map.counts.total;
  const autoCollapseLargeOutline = topic.map.counts.total > 40;
  const effectiveCurrentId = activePointId || currentPointId;
  const stemTopic = topic as MasteryTopic & {
    detour_stack?: Array<{
      detour_id: string;
      target_atlas_kc_id: string;
      target_name_zh?: string;
      depth?: number;
    }>;
    next: MasteryTopic["next"] & {
      detour_depth?: number;
    };
  };
  const activeDetour =
    stemTopic.detour_stack && stemTopic.detour_stack.length > 0
      ? stemTopic.detour_stack[stemTopic.detour_stack.length - 1]
      : null;
  const detourActive =
    Boolean(activeDetour) || stemTopic.next.action === "detour_patch";
  const detourTargetLabel = stripInternalOutlineMeta(
    activeDetour?.target_name_zh || stemTopic.next.knowledge_point_name || "",
  );
  const detourDepth =
    activeDetour?.depth ?? stemTopic.next.detour_depth ?? 1;
  const hasM0Module = topic.map.modules.some(
    (mod) => mod.order === 0 || mod.id === "M0" || mod.id.endsWith(".m0"),
  );
  const resolvedBookId = bookId || topic.path_id;
  const [checkedOverrides, setCheckedOverrides] = useState<
    Record<string, Record<string, boolean>>
  >({});
  const [togglingId, setTogglingId] = useState<string | null>(null);
  const [verifyModule, setVerifyModule] = useState<MapModule | null>(null);
  const [filterQuery, setFilterQuery] = useState("");
  const [collapsedModules, setCollapsedModules] = useState<
    Record<string, boolean>
  >({});
  const [expandedOutOfTrackModules, setExpandedOutOfTrackModules] = useState<
    Record<string, boolean>
  >({});
  const prunedSet = useMemo(() => new Set(prunedKcIds ?? []), [prunedKcIds]);

  const normalizedQuery = filterQuery.trim().toLowerCase();
  const stripMathDelimiters = (text: string) =>
    stripMathDelimitersToPlainText(text, { asciiScripts: true }).toLowerCase();

  const handleToggleCriterion = async (
    mod: MapModule,
    criterionId: string,
    nextChecked: boolean,
  ) => {
    setCheckedOverrides((prev) => ({
      ...prev,
      [mod.id]: {
        ...(prev[mod.id] ?? {}),
        [criterionId]: nextChecked,
      },
    }));
    setTogglingId(`${mod.id}:${criterionId}`);
    try {
      await toggleStopLineCriterion(resolvedBookId, mod.id, {
        criterion_id: criterionId,
        checked: nextChecked,
      });
      onTopicRefresh?.();
    } catch {
      setCheckedOverrides((prev) => ({
        ...prev,
        [mod.id]: {
          ...(prev[mod.id] ?? {}),
          [criterionId]: !nextChecked,
        },
      }));
    } finally {
      setTogglingId(null);
    }
  };

  // Collapsed state keeps the toggle in the same real estate rather than
  // moving it up into the header, where a lone icon among several others
  // read as decoration, not a control — the outline's own edge is where a
  // learner already looks to bring it back.
  if (collapsed) {
    return (
      <button
        type="button"
        onClick={onToggleCollapsed}
        aria-label={t("Show outline")}
        className={`flex h-full w-full flex-col items-center gap-2.5 pt-4 text-[var(--muted-foreground)] transition-colors hover:bg-muted/50 hover:text-[var(--foreground)] ${
          justMasteredId ? "mastery-just-mastered-strip" : ""
        }`}
      >
        <ChevronsRight className="h-4 w-4" />
        <span
          className="text-xs font-medium"
          style={{ writingMode: "vertical-rl" }}
        >
          {t("Outline")}
        </span>
      </button>
    );
  }

  return (
    <nav aria-label={t("Outline")} className="pb-10">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-[var(--muted-foreground)]">
          {t("Outline")}
        </span>
        <div className="flex items-center gap-2">
          <span className="text-xs tabular-nums text-[var(--muted-foreground)]">
            {mastered}/{total}
          </span>
          <Tooltip label={t("Hide outline")}>
            <button
              type="button"
              onClick={onToggleCollapsed}
              aria-label={t("Hide outline")}
              className="flex h-5 w-5 items-center justify-center rounded text-[var(--muted-foreground)] transition-colors hover:bg-muted/60 hover:text-[var(--foreground)]"
            >
              <ChevronsLeft className="h-3.5 w-3.5" />
            </button>
          </Tooltip>
        </div>
      </div>

      <div className="relative mt-3">
        <Search
          size={14}
          aria-hidden="true"
          className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--muted-foreground)]"
        />
        <input
          type="text"
          data-testid="study-outline-filter-input"
          value={filterQuery}
          onChange={(event) => setFilterQuery(event.target.value)}
          placeholder={t("phase3_ui.outline.filterPlaceholder")}
          aria-label={t("phase3_ui.outline.filterPlaceholder")}
          className="min-h-[44px] w-full rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] pl-8 pr-10 text-[12.5px] text-[var(--foreground)] placeholder:text-[var(--muted-foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
        />
        {filterQuery ? (
          <button
            type="button"
            data-testid="study-outline-filter-clear"
            onClick={() => setFilterQuery("")}
            aria-label={t("phase3_ui.outline.filterClear")}
            className="absolute right-0 top-1/2 flex h-[44px] w-[44px] -translate-y-1/2 items-center justify-center rounded text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
          >
            <X size={14} aria-hidden="true" />
          </button>
        ) : null}
      </div>

      {detourActive && detourTargetLabel ? (
        <div
          data-testid="study-outline-detour-indicator"
          className="mt-3 rounded-[var(--dt-radius-md)] border border-dashed border-info/45 bg-[var(--info-surface)] px-2.5 py-2 text-[12px] leading-4 text-[var(--info-foreground)]"
        >
          <p className="font-medium tabular-nums">
            {t("pedagogy.stem.detour.outlineBadge", {
              depth: Math.max(1, detourDepth),
              maxDepth: 2,
            })}
          </p>
          <p className="mt-0.5 truncate opacity-90">
            <InlineMathText text={detourTargetLabel} inlineDisplayMath />
          </p>
        </div>
      ) : null}

      <div className="mt-5 space-y-6">
        {(() => {
          const renderedModules = topic.map.modules
            .map((module, index) => {
              const isM0 =
                module.order === 0 ||
                module.id === "M0" ||
                module.id.endsWith(".m0");
              const displayNumber = isM0
                ? "M0"
                : String(hasM0Module ? index : index + 1).padStart(2, "0");
              const modTotal = module.knowledge_points.length;
              const modMastered = module.knowledge_points.filter(
                (kp) => kp.status === "mastered",
              ).length;
              const cleanModuleName = stripInternalOutlineMeta(module.name) || module.name;
              const moduleNameMatches =
                !normalizedQuery ||
                cleanModuleName.toLowerCase().includes(normalizedQuery) ||
                stripMathDelimiters(cleanModuleName).includes(normalizedQuery);
              const matchingPoints = !normalizedQuery
                ? module.knowledge_points
                : module.knowledge_points.filter((kp) => {
                    const cleanPointName = stripInternalOutlineMeta(kp.name) || kp.name;
                    return (
                      cleanPointName.toLowerCase().includes(normalizedQuery) ||
                      stripMathDelimiters(cleanPointName).includes(normalizedQuery)
                    );
                  });
              if (
                normalizedQuery &&
                matchingPoints.length === 0 &&
                !moduleNameMatches
              ) {
                return null;
              }
              const pointsToRender =
                normalizedQuery && matchingPoints.length > 0
                  ? matchingPoints
                  : module.knowledge_points;
              const inTrackPoints =
                prunedSet.size > 0
                  ? pointsToRender.filter((kp) => !prunedSet.has(kp.id))
                  : pointsToRender;
              const outOfTrackPoints =
                prunedSet.size > 0
                  ? pointsToRender.filter((kp) => prunedSet.has(kp.id))
                  : [];
              const hasCurrentInPruned = outOfTrackPoints.some(
                (kp) => kp.id === effectiveCurrentId,
              );
              const outOfTrackExpanded =
                normalizedQuery.length > 0 ||
                (expandedOutOfTrackModules[module.id] ?? hasCurrentInPruned);
              const containsActivePoint = module.knowledge_points.some(
                (kp) => kp.id === effectiveCurrentId,
              );
              const defaultCollapsed =
                autoCollapseLargeOutline &&
                !containsActivePoint &&
                !(index === 0 && !effectiveCurrentId);
              const isModuleCollapsed =
                !normalizedQuery &&
                (collapsedModules[module.id] ?? defaultCollapsed);
              const moduleHasM0Hint =
                cleanModuleName.includes("地基快补") ||
                cleanModuleName.includes("前置补齐") ||
                cleanModuleName.toLowerCase().includes("foundation bridge");

              const renderPointRow = (
                point: MapKnowledgePoint,
                muted = false,
              ) => {
                const current = point.id === effectiveCurrentId;
                const justMastered = point.id === justMasteredId;
                const cleanPointName = stripInternalOutlineMeta(point.name) || point.name;
                return (
                  <li key={point.id} className="relative">
                    <button
                      type="button"
                      data-testid={`study-outline-point-${point.id}`}
                      aria-current={current ? "location" : undefined}
                      aria-label={t("phase3_ui.outline.selectPointAria", {
                        name: plainMathLabel(cleanPointName),
                      })}
                      onClick={() => onSelectPoint?.(point, module)}
                      className={`flex min-h-[44px] w-full cursor-pointer items-center gap-2 rounded-md py-2 pl-[18px] pr-2 text-left transition-colors duration-150 motion-reduce:transition-none hover:bg-muted/60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--ring)] ${
                        justMastered
                          ? "mastery-just-mastered-row"
                          : current
                            ? "bg-[color-mix(in_srgb,var(--primary)_7%,transparent)]"
                            : ""
                      }`}
                    >
                      <span
                        className={`relative z-raised flex h-[18px] w-[7px] shrink-0 items-center justify-center ${
                          justMastered ? "mastery-just-mastered-halo" : ""
                        }`}
                      >
                        <PointMark
                          point={point}
                          current={current}
                          justMastered={justMastered}
                        />
                      </span>
                      <span
                        className={`min-w-0 flex-1 text-xs leading-[18px] transition-colors duration-200 ${
                          justMastered || current
                            ? "font-medium text-[var(--foreground)]"
                            : muted
                              ? "text-[var(--muted-foreground)] opacity-85"
                              : "text-[var(--muted-foreground)]"
                        }`}
                      >
                        <InlineMathText
                          text={cleanPointName}
                          inlineDisplayMath
                        />
                      </span>
                    </button>
                  </li>
                );
              };

              return (
                <section
                  key={module.id}
                  data-module-group={isM0 ? "m0" : "mainline"}
                  className={
                    isM0
                      ? "rounded-[var(--dt-radius-md)] border border-dashed border-[var(--border)] bg-secondary/45 p-2.5"
                      : undefined
                  }
                >
                  <div>
                    <button
                      type="button"
                      data-testid={`study-outline-module-toggle-${module.id}`}
                      aria-expanded={!isModuleCollapsed}
                      aria-label={t("phase3_ui.outline.toggleUnitAria", {
                        unit: plainMathLabel(cleanModuleName),
                      })}
                      onClick={() =>
                        setCollapsedModules((prev) => ({
                          ...prev,
                          [module.id]: !isModuleCollapsed,
                        }))
                      }
                      className="flex min-h-[44px] w-full cursor-pointer items-center gap-2 rounded-[var(--dt-radius-md)] px-1 py-1.5 text-left transition-colors duration-150 motion-reduce:transition-none hover:bg-muted/50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                    >
                      <span
                        className={`w-[22px] shrink-0 text-[12px] font-medium tabular-nums ${
                          isM0
                            ? "text-[var(--primary)]"
                            : "text-[var(--muted-foreground)]"
                        }`}
                      >
                        {displayNumber}
                      </span>
                      <span className="min-w-0 flex-1 text-[12.5px] font-semibold leading-5 text-[var(--foreground)]">
                        <InlineMathText text={cleanModuleName} inlineDisplayMath />
                      </span>
                      <span
                        data-testid={`study-outline-module-count-${module.id}`}
                        className="shrink-0 text-[12px] tabular-nums text-[var(--muted-foreground)]"
                      >
                        {modMastered}/{modTotal}
                      </span>
                      {isModuleCollapsed ? (
                        <ChevronRight
                          size={14}
                          className="shrink-0 text-[var(--muted-foreground)]"
                          aria-hidden="true"
                        />
                      ) : (
                        <ChevronDown
                          size={14}
                          className="shrink-0 text-[var(--muted-foreground)]"
                          aria-hidden="true"
                        />
                      )}
                    </button>
                    {isM0 && !moduleHasM0Hint ? (
                      <p className="pl-[30px] text-[12.5px] leading-4 text-[var(--muted-foreground)]">
                        {t("pedagogy.stem.m0GroupLabel")}
                      </p>
                    ) : null}
                    {module.source_slices && module.source_slices.length > 0 ? (
                      <p
                        data-testid={`study-outline-slices-${module.id}`}
                        className="pl-[30px] text-[12.5px] leading-4 tabular-nums text-[var(--muted-foreground)]"
                      >
                        {t("phase1_ui.outline.sourceSlicesBadge", {
                          count: module.source_slices.length,
                        })}
                      </p>
                    ) : null}
                  </div>

                  {!isModuleCollapsed ? (
                    <>
                      {/* The rail is the module's spine — one continuous hairline
                          behind the dots, rather than a border on every row. */}
                      {inTrackPoints.length > 0 ? (
                        <ul className="relative mt-1.5 before:absolute before:bottom-[22px] before:left-[21px] before:top-[22px] before:w-px before:bg-[var(--border)]">
                          {inTrackPoints.map((point) => renderPointRow(point))}
                        </ul>
                      ) : null}
                      {outOfTrackPoints.length > 0 ? (
                        <div className="mt-2 pl-[10px]">
                          <button
                            type="button"
                            data-testid={`study-outline-pruned-toggle-${module.id}`}
                            aria-expanded={outOfTrackExpanded}
                            onClick={() =>
                              setExpandedOutOfTrackModules((prev) => ({
                                ...prev,
                                [module.id]: !outOfTrackExpanded,
                              }))
                            }
                            className="flex min-h-[44px] w-full cursor-pointer items-center justify-between gap-2 rounded-[var(--dt-radius-md)] border border-dashed border-[var(--border)] bg-[var(--secondary)] px-2.5 py-1.5 text-left text-[12.5px] font-medium text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                          >
                            <span className="min-w-0 truncate tabular-nums">
                              {t("phase4_ui.kaoyan.outOfTrackDisclosure", {
                                count: outOfTrackPoints.length,
                                defaultValue:
                                  "Outside current track · {{count}}",
                              })}
                            </span>
                            {outOfTrackExpanded ? (
                              <ChevronDown
                                size={14}
                                className="shrink-0"
                                aria-hidden="true"
                              />
                            ) : (
                              <ChevronRight
                                size={14}
                                className="shrink-0"
                                aria-hidden="true"
                              />
                            )}
                          </button>
                          {outOfTrackExpanded ? (
                            <div
                              data-testid={`study-outline-pruned-list-${module.id}`}
                              className="mt-1.5 space-y-1"
                            >
                              <p className="px-1 text-[12px] leading-4 text-[var(--muted-foreground)]">
                                {t("phase4_ui.kaoyan.outOfTrackHint", {
                                  defaultValue:
                                    "Not required by the active exam track, still open for exploration",
                                })}
                              </p>
                              <ul className="space-y-0.5">
                                {outOfTrackPoints.map((point) =>
                                  renderPointRow(point, true),
                                )}
                              </ul>
                            </div>
                          ) : null}
                        </div>
                      ) : null}
                      {module.stop_line &&
                        (module.stop_line.criteria.length > 0 ||
                          Boolean(module.stop_line.anti_rabbit_hole_note)) && (
                          <div
                            data-testid={`study-outline-stop-line-${module.id}`}
                            className="mt-2.5 ml-[18px] border-l border-[var(--border)] pl-2.5 text-xs"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-medium text-[var(--foreground)]">
                                {t("pedagogy.stopLine.title")}
                              </span>
                              <button
                                type="button"
                                data-testid={`stop-line-verify-btn-${module.id}`}
                                onClick={() => setVerifyModule(module)}
                                className="inline-flex min-h-[44px] items-center gap-1 rounded border border-[var(--border)] px-2 py-1 text-xs font-medium text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--secondary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                              >
                                <CheckCircle2 size={12} aria-hidden="true" />
                                <span>{t("pedagogy.stopLine.verifyBtn")}</span>
                              </button>
                            </div>
                            {module.stop_line.criteria.length > 0 && (
                              <ul className="mt-1.5 space-y-1">
                                {module.stop_line.criteria.map((criterion) => {
                                  const checked =
                                    checkedOverrides[module.id]?.[
                                      criterion.criterion_id
                                    ] ?? Boolean(criterion.checked);
                                  const busyKey = `${module.id}:${criterion.criterion_id}`;
                                  return (
                                    <li key={criterion.criterion_id}>
                                      <label className="flex cursor-pointer items-start gap-1.5 text-xs leading-4 text-[var(--muted-foreground)]">
                                        <input
                                          type="checkbox"
                                          checked={checked}
                                          disabled={togglingId === busyKey}
                                          onChange={(event) =>
                                            void handleToggleCriterion(
                                              module,
                                              criterion.criterion_id,
                                              event.target.checked,
                                            )
                                          }
                                          className="mt-0.5 shrink-0 accent-[var(--primary)]"
                                        />
                                        <span
                                          className={
                                            checked
                                              ? "line-through opacity-75"
                                              : "text-[var(--foreground)]"
                                          }
                                        >
                                          <InlineMathText
                                            text={criterion.text}
                                            inlineDisplayMath
                                          />
                                        </span>
                                      </label>
                                    </li>
                                  );
                                })}
                              </ul>
                            )}
                            {module.stop_line.anti_rabbit_hole_note && (
                              <p className="mt-1.5 text-xs leading-4 text-[var(--muted-foreground)]">
                                <InlineMathText
                                  text={module.stop_line.anti_rabbit_hole_note}
                                  inlineDisplayMath
                                />
                              </p>
                            )}
                          </div>
                        )}
                    </>
                  ) : null}
                </section>
              );
            })
            .filter(Boolean);

          if (normalizedQuery && renderedModules.length === 0) {
            return (
              <p
                data-testid="study-outline-filter-empty"
                className="py-4 text-center text-[12.5px] text-[var(--muted-foreground)]"
              >
                {t("phase3_ui.outline.noFilterMatches")}
              </p>
            );
          }
          return renderedModules;
        })()}
      </div>
      {verifyModule?.stop_line && (
        <StopLineVerifyDialog
          open
          bookId={resolvedBookId}
          moduleId={verifyModule.id}
          moduleName={stripInternalOutlineMeta(verifyModule.name) || verifyModule.name}
          stopLine={verifyModule.stop_line as StopLineSpec}
          onClose={() => setVerifyModule(null)}
          onVerified={() => {
            setVerifyModule(null);
            onTopicRefresh?.();
          }}
        />
      )}
    </nav>
  );
}
