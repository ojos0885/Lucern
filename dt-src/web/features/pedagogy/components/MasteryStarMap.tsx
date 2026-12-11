"use client";

import dynamic from "next/dynamic";
import { useEffect, useMemo, useState } from "react";
import {
  BookOpen,
  Compass,
  FlaskConical,
  GitBranch,
  Layers,
  Sparkles,
  Trophy,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import InlineMarkdown from "@/components/common/InlineMarkdown";
import type {
  KnowledgeMapCrossBridge,
  KnowledgeMapResponse,
  KnowledgeMapUnitNode,
} from "@/features/pedagogy/transport/knowledge-map-api";
import {
  fetchBridgeEnrichment,
  fetchUnitEnrichment,
  type MasteryBridgeEnrichmentResponse,
  type MasteryUnitEnrichmentResponse,
} from "@/features/whiteboard/transport/enrichment-api";
import {
  fetchExamHeatmapOverlay,
  type ExamKcHeatSummary,
  type ExamOverlayMode,
  type ExamOverlayResponse,
  type KaoyanTrack,
} from "@/features/exam-heatmap/transport/exam-heatmap-api";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import Tooltip from "@/shared/ui/Tooltip";

const LazyExamHeatmapToggle = dynamic(
  () =>
    import("@/features/exam-heatmap/components/ExamHeatmapToggle").then(
      (m) => m.ExamHeatmapToggle,
    ),
  { ssr: false },
);

const LazyExamProvenancePopover = dynamic(
  () =>
    import("@/features/exam-heatmap/components/ExamProvenancePopover").then(
      (m) => m.ExamProvenancePopover,
    ),
  { ssr: false },
);

const LazyMappingInboxModal = dynamic(
  () =>
    import("@/features/exam-heatmap/components/MappingInboxModal").then(
      (m) => m.MappingInboxModal,
    ),
  { ssr: false },
);

const LazyM0MicroPatchDrawer = dynamic(
  () =>
    import("@/features/exam-heatmap/components/M0MicroPatchDrawer").then(
      (m) => m.M0MicroPatchDrawer,
    ),
  { ssr: false },
);

const LazyExamSetManagerDrawer = dynamic(
  () =>
    import("@/features/exam-heatmap/components/ExamSetManagerDrawer").then(
      (m) => m.ExamSetManagerDrawer,
    ),
  { ssr: false },
);

function starMapHeatTone(level: number): {
  bg: string;
  fg: string;
  border: string;
} {
  switch (level) {
    case 4:
      return {
        bg: "var(--primary)",
        fg: "var(--primary-foreground)",
        border: "var(--primary)",
      };
    case 3:
      return {
        bg: "var(--accent)",
        fg: "var(--accent-foreground)",
        border: "var(--primary)",
      };
    case 2:
      return {
        bg: "var(--warning-surface)",
        fg: "var(--warning-foreground)",
        border: "var(--warning)",
      };
    case 1:
      return {
        bg: "var(--secondary)",
        fg: "var(--foreground-secondary)",
        border: "var(--border)",
      };
    case 0:
    default:
      return {
        bg: "var(--muted)",
        fg: "var(--muted-foreground)",
        border: "var(--border)",
      };
  }
}

export interface MasteryStarMapProps {
  data: KnowledgeMapResponse;
  activeView?: "tree" | "starmap";
  onViewChange?: (view: "tree" | "starmap") => void;
  onInspectUnitInTree?: (unitId: string) => void;
}

interface PlacedUnit {
  unit: KnowledgeMapUnitNode;
  x: number;
  y: number;
  w: number;
  h: number;
  pct: number;
  statusColor: string;
  statusWash: string;
}

const NODE_W = 196;
const NODE_H = 68;
const COL_GAP = 36;
const ROW_GAP = 54;
const PAD_X = 24;
const PAD_Y = 24;
const MIN_ZOOM = 0.65;
const MAX_ZOOM = 1.6;

function cleanExperimentLabel(raw: string): string {
  return String(raw || "")
    .replace(/\s*[（(]\s*`?[a-z0-9_]+\.[a-z0-9_.]+`?\s*[）)]\s*$/i, "")
    .trim();
}

function stripInternalStarMapMeta(raw: string): string {
  return String(raw || "")
    .replace(
      /\s*[（(]\s*(?:科内并行起点\s*#?\d*|I\d+|L[0-2]|Tier\s*[A-C])\s*[）)]/gi,
      "",
    )
    .replace(/\s{2,}/g, " ")
    .trim();
}

function buildAvoidantEdgePath(
  fromNode: PlacedUnit,
  toNode: PlacedUnit,
  allPlaced: PlacedUnit[],
): string {
  const x1 = fromNode.x + fromNode.w / 2;
  const y1 = fromNode.y + fromNode.h;
  const x2 = toNode.x + toNode.w / 2;
  const y2 = toNode.y;

  // Same-row dependency: gentle arc below both cards
  if (Math.abs(fromNode.y - toNode.y) < 10) {
    const arcY = fromNode.y + fromNode.h + 24;
    const midX = (x1 + x2) / 2;
    return `M ${x1} ${y1} Q ${midX} ${arcY}, ${x2} ${toNode.y + toNode.h + 2}`;
  }

  // Upward reverse reference: smooth side curve
  if (y2 < fromNode.y) {
    const sideOffset = x1 <= x2 ? -NODE_W * 0.6 : NODE_W * 0.6;
    const cx = (x1 + x2) / 2 + sideOffset;
    return `M ${x1} ${fromNode.y} C ${cx} ${fromNode.y - 24}, ${cx} ${y2 + toNode.h + 24}, ${x2} ${y2 + toNode.h + 2}`;
  }

  // Check for intermediate unit obstacles between rows
  const minY = y1 + 4;
  const maxY = y2 - 4;
  const minX = Math.min(x1, x2) - 18;
  const maxX = Math.max(x1, x2) + 18;
  const obstacles = allPlaced.filter(
    (node) =>
      node.unit.unit_id !== fromNode.unit.unit_id &&
      node.unit.unit_id !== toNode.unit.unit_id &&
      node.y + node.h > minY &&
      node.y < maxY &&
      node.x + node.w > minX &&
      node.x < maxX,
  );

  if (obstacles.length > 0) {
    const obsMinX = Math.min(...obstacles.map((o) => o.x));
    const obsMaxX = Math.max(...obstacles.map((o) => o.x + o.w));
    const avgX = (x1 + x2) / 2;
    const goLeft = Math.abs(avgX - obsMinX) <= Math.abs(obsMaxX - avgX);
    const laneX = goLeft ? obsMinX - 22 : obsMaxX + 22;
    const midY1 = y1 + 18;
    const midY2 = y2 - 18;
    return `M ${x1} ${y1} C ${x1} ${midY1}, ${laneX} ${midY1}, ${laneX} ${(y1 + y2) / 2} S ${x2} ${midY2}, ${x2} ${y2 - 2}`;
  }

  const midY = (y1 + y2) / 2;
  return `M ${x1} ${y1} C ${x1} ${midY}, ${x2} ${midY}, ${x2} ${y2 - 2}`;
}

function unitMasteryMetrics(unit: KnowledgeMapUnitNode) {
  const c = unit.segment_counts || {
    verified: 0,
    learning: 0,
    review_due: 0,
    unseen: 0,
  };
  const total = Math.max(1, c.verified + c.learning + c.review_due + c.unseen);
  const pct = Math.round((c.verified / total) * 100);
  if (c.review_due > 0) {
    return {
      pct,
      color: "var(--dt-state-decaying)",
      wash: "var(--dt-state-decaying-wash)",
    };
  }
  if (pct === 100 && c.verified > 0) {
    return {
      pct,
      color: "var(--dt-state-verified)",
      wash: "var(--dt-state-verified-wash)",
    };
  }
  if (c.learning > 0 || c.verified > 0) {
    return {
      pct,
      color: "var(--dt-state-practicing)",
      wash: "var(--dt-state-practicing-wash)",
    };
  }
  return {
    pct,
    color: "var(--dt-state-unseen)",
    wash: "var(--dt-state-unseen-wash)",
  };
}

export function MasteryStarMap({
  data,
  activeView = "starmap",
  onViewChange,
  onInspectUnitInTree,
}: MasteryStarMapProps) {
  const { t } = useTranslation();
  const [showBridges, setShowBridges] = useState(
    data.cross_subject_bridges.length > 0,
  );
  const [zoom, setZoom] = useState<number>(1);
  const [hoveredUnitId, setHoveredUnitId] = useState<string | null>(null);
  const [selectedUnitId, setSelectedUnitId] = useState<string>(
    () => data.current_focus?.unit_id || data.units[0]?.unit_id || "",
  );
  const [unitEnrichmentMap, setUnitEnrichmentMap] = useState<
    Record<string, MasteryUnitEnrichmentResponse | null>
  >({});
  const [activeBridgeState, setActiveBridgeState] = useState<{
    bridge: KnowledgeMapCrossBridge;
    loading: boolean;
    detail: MasteryBridgeEnrichmentResponse | null;
  } | null>(null);
  const [heatmapEnabled, setHeatmapEnabled] = useState(false);
  const [heatmapMode, setHeatmapMode] = useState<ExamOverlayMode>("blended");
  const [heatmapTrack, setHeatmapTrack] = useState<KaoyanTrack>("M1");
  const [heatmapSetId, setHeatmapSetId] = useState<string | null>(null);
  const [heatmapOverlay, setHeatmapOverlay] =
    useState<ExamOverlayResponse | null>(null);
  const [resolvedHeatmapKey, setResolvedHeatmapKey] = useState("");
  const [heatmapRefreshSeq, setHeatmapRefreshSeq] = useState(0);
  const [provenanceTarget, setProvenanceTarget] = useState<{
    kcName: string;
    kcHeat: ExamKcHeatSummary;
  } | null>(null);
  const [m0DrawerOpen, setM0DrawerOpen] = useState(false);
  const [inboxModalState, setInboxModalState] = useState<{
    setId: string;
    setName?: string;
  } | null>(null);
  const [setManagerOpen, setSetManagerOpen] = useState(false);

  const heatmapRequestKey = `${data.subject_id || data.path_id}:${data.path_id}:${heatmapTrack}:${heatmapMode}:${heatmapSetId ?? ""}:${heatmapRefreshSeq}`;
  const heatmapLoading = heatmapEnabled && resolvedHeatmapKey !== heatmapRequestKey;

  useEffect(() => {
    if (!heatmapEnabled) return;
    let alive = true;
    void fetchExamHeatmapOverlay({
      scope_kind:
        data.source_kind === "custom_pdf_path"
          ? "custom_path"
          : "atlas_subject",
      scope_id: data.subject_id || data.path_id,
      path_id: data.path_id,
      track: heatmapTrack,
      mode: heatmapMode,
      set_id: heatmapSetId,
    })
      .then((res) => {
        if (!alive) return;
        setHeatmapOverlay(res);
        setResolvedHeatmapKey(heatmapRequestKey);
      })
      .catch(() => {
        if (!alive) return;
        setHeatmapOverlay(null);
        setResolvedHeatmapKey(heatmapRequestKey);
      });
    return () => {
      alive = false;
    };
  }, [
    data.path_id,
    data.source_kind,
    data.subject_id,
    heatmapEnabled,
    heatmapMode,
    heatmapRequestKey,
    heatmapSetId,
    heatmapTrack,
  ]);

  // Compute ancestor chain for hovered or selected unit
  const unitById = useMemo(() => {
    const map = new Map<string, KnowledgeMapUnitNode>();
    for (const u of data.units) map.set(u.unit_id, u);
    return map;
  }, [data.units]);

  const highlightedChain = useMemo(() => {
    const seed = hoveredUnitId || selectedUnitId;
    const set = new Set<string>();
    if (!seed) return set;
    const queue = [seed];
    while (queue.length > 0) {
      const curr = queue.shift()!;
      if (set.has(curr)) continue;
      set.add(curr);
      const u = unitById.get(curr);
      if (u) {
        for (const p of u.prereq_units || []) {
          if (!set.has(p)) queue.push(p);
        }
      }
      for (const edge of data.star_map_edges) {
        if (edge.to_unit_id === curr && !set.has(edge.from_unit_id)) {
          queue.push(edge.from_unit_id);
        }
      }
    }
    return set;
  }, [data.star_map_edges, hoveredUnitId, selectedUnitId, unitById]);

  // Sugiyama layered SVG layout
  const layout = useMemo(() => {
    const byLayer = new Map<number, KnowledgeMapUnitNode[]>();
    for (const unit of data.units) {
      const layerIdx = Math.max(0, Number(unit.layer ?? 0));
      const list = byLayer.get(layerIdx) ?? [];
      list.push(unit);
      byLayer.set(layerIdx, list);
    }
    const sortedLayers = [...byLayer.keys()].sort((a, b) => a - b);
    const maxCols = Math.max(
      1,
      ...sortedLayers.map((l) => (byLayer.get(l) ?? []).length),
    );
    const canvasWidth = Math.max(
      560,
      PAD_X * 2 + maxCols * NODE_W + (maxCols - 1) * COL_GAP,
    );

    const placed: PlacedUnit[] = [];
    const placedById = new Map<string, PlacedUnit>();

    sortedLayers.forEach((layerNum, rowIdx) => {
      const rowUnits = [...(byLayer.get(layerNum) ?? [])].sort(
        (a, b) =>
          (a.column_hint ?? 0) - (b.column_hint ?? 0) || a.order - b.order,
      );
      const rowWidth =
        rowUnits.length * NODE_W + Math.max(0, rowUnits.length - 1) * COL_GAP;
      const startX = (canvasWidth - rowWidth) / 2;
      const y = PAD_Y + rowIdx * (NODE_H + ROW_GAP);

      rowUnits.forEach((unit, colIdx) => {
        const x = startX + colIdx * (NODE_W + COL_GAP);
        const metrics = unitMasteryMetrics(unit);
        const item: PlacedUnit = {
          unit,
          x,
          y,
          w: NODE_W,
          h: NODE_H,
          pct: metrics.pct,
          statusColor: metrics.color,
          statusWash: metrics.wash,
        };
        placed.push(item);
        placedById.set(unit.unit_id, item);
      });
    });

    const unitRowsHeight =
      PAD_Y * 2 +
      Math.max(1, sortedLayers.length) * NODE_H +
      Math.max(0, sortedLayers.length - 1) * ROW_GAP;

    return {
      placed,
      placedById,
      width: canvasWidth,
      height: Math.max(220, unitRowsHeight),
    };
  }, [data.units]);

  const activeUnit =
    unitById.get(hoveredUnitId || selectedUnitId) ?? data.units[0] ?? null;

  const activeUnitKey =
    data.subject_id && activeUnit?.unit_id
      ? `${data.subject_id}:${activeUnit.unit_id}`
      : "";
  const activeUnitEnrichment = activeUnitKey
    ? unitEnrichmentMap[activeUnitKey] ?? null
    : null;

  useEffect(() => {
    if (!data.subject_id || !activeUnit?.unit_id) return;
    if (Object.hasOwn(unitEnrichmentMap, activeUnitKey)) return;
    let alive = true;
    void Promise.resolve(fetchUnitEnrichment(data.subject_id, activeUnit.unit_id))
      .then((res) => {
        if (!alive) return;
        setUnitEnrichmentMap((prev) => ({
          ...prev,
          [activeUnitKey]: res ?? null,
        }));
      })
      .catch(() => {
        if (!alive) return;
        setUnitEnrichmentMap((prev) => ({
          ...prev,
          [activeUnitKey]: null,
        }));
      });
    return () => {
      alive = false;
    };
  }, [activeUnit?.unit_id, activeUnitKey, data.subject_id, unitEnrichmentMap]);

  const handleOpenBridge = (bridge: KnowledgeMapCrossBridge) => {
    setActiveBridgeState({ bridge, loading: true, detail: null });
    void Promise.resolve(
      fetchBridgeEnrichment(bridge.source_kc_id, bridge.target_kc_id),
    )
      .then((detail) => {
        setActiveBridgeState((prev) =>
          prev?.bridge.bridge_id === bridge.bridge_id
            ? { bridge, loading: false, detail: detail ?? null }
            : prev,
        );
      })
      .catch(() => {
        setActiveBridgeState((prev) =>
          prev?.bridge.bridge_id === bridge.bridge_id
            ? { bridge, loading: false, detail: null }
            : prev,
        );
      });
  };

  const activeUnitKcIds = useMemo(() => {
    if (!activeUnit) return new Set<string>();
    return new Set(
      activeUnit.topics.flatMap((tp) => tp.sub_kcs.map((k) => k.sub_kc_id)),
    );
  }, [activeUnit]);

  const activeUnitBridges = useMemo(() => {
    if (!activeUnit) return data.cross_subject_bridges.slice(0, 6);
    const matched = data.cross_subject_bridges.filter((b) =>
      activeUnitKcIds.has(b.source_kc_id),
    );
    return matched.length > 0 ? matched : data.cross_subject_bridges.slice(0, 4);
  }, [activeUnit, activeUnitKcIds, data.cross_subject_bridges]);

  return (
    <section
      data-testid="mastery-star-map"
      aria-label={t("Course mastery star map", {
        defaultValue: "掌握星图与跨科桥",
      })}
      className="flex flex-col gap-4 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4 sm:p-5"
    >
      {/* Top Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] pb-3.5">
        <div className="flex items-center gap-2.5">
          <Layers
            size={16}
            className="text-[var(--primary)]"
            aria-hidden="true"
          />
          <div>
            <h3 className="font-serif text-[15px] font-semibold text-[var(--foreground)]">
              <InlineMathText text={stripInternalStarMapMeta(data.title_zh)} />
            </h3>
            <p className="text-[12.5px] text-[var(--muted-foreground)]">
              {t("{{units}} units · {{bridges}} cross-subject bridges", {
                units: data.units.length,
                bridges: data.cross_subject_bridges.length,
                defaultValue:
                  "拓扑单元网络（{{units}} 单元 · {{bridges}} 条跨科桥）",
              })}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div
            data-testid="starmap-zoom-toolbar"
            role="group"
            aria-label={t("pedagogy.map.canvasZoomLabel", {
              defaultValue: "画布缩放",
            })}
            className="inline-flex items-center rounded-xl border border-[var(--border)] bg-[var(--secondary)] p-0.5"
          >
            <Tooltip
              label={t("pedagogy.map.zoomOut", { defaultValue: "缩小画布" })}
            >
              <button
                type="button"
                data-testid="starmap-zoom-out-btn"
                onClick={() =>
                  setZoom((z) =>
                    Math.max(MIN_ZOOM, Math.round((z - 0.15) * 100) / 100),
                  )
                }
                disabled={zoom <= MIN_ZOOM}
                aria-label={t("pedagogy.map.zoomOut", {
                  defaultValue: "缩小画布",
                })}
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--foreground)] transition-colors hover:bg-[var(--card)] disabled:opacity-40"
              >
                <ZoomOut size={14} aria-hidden="true" />
              </button>
            </Tooltip>
            <Tooltip
              label={t("pedagogy.map.zoomReset", {
                defaultValue: "重置缩放到 100%",
              })}
            >
              <button
                type="button"
                data-testid="starmap-zoom-reset-btn"
                onClick={() => setZoom(1)}
                aria-label={t("pedagogy.map.zoomReset", {
                  defaultValue: "重置缩放到 100%",
                })}
                className="min-w-[52px] px-1.5 text-center text-[12.5px] font-medium tabular-nums text-[var(--foreground)]"
              >
                {`${Math.round(zoom * 100)}%`}
              </button>
            </Tooltip>
            <Tooltip
              label={t("pedagogy.map.zoomIn", { defaultValue: "放大画布" })}
            >
              <button
                type="button"
                data-testid="starmap-zoom-in-btn"
                onClick={() =>
                  setZoom((z) =>
                    Math.min(MAX_ZOOM, Math.round((z + 0.15) * 100) / 100),
                  )
                }
                disabled={zoom >= MAX_ZOOM}
                aria-label={t("pedagogy.map.zoomIn", {
                  defaultValue: "放大画布",
                })}
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--foreground)] transition-colors hover:bg-[var(--card)] disabled:opacity-40"
              >
                <ZoomIn size={14} aria-hidden="true" />
              </button>
            </Tooltip>
          </div>

          <button
            type="button"
            data-testid="starmap-toggle-bridges-btn"
            aria-pressed={showBridges}
            onClick={() => setShowBridges((v) => !v)}
            className="inline-flex min-h-9 items-center gap-1.5 rounded-xl border px-3 py-1.5 text-[12.5px] font-medium transition-colors"
            style={{
              borderColor: showBridges
                ? "var(--dt-bridge-ochre)"
                : "var(--border)",
              backgroundColor: showBridges
                ? "var(--dt-bridge-ochre-wash)"
                : "var(--background)",
              color: showBridges
                ? "var(--dt-bridge-ochre)"
                : "var(--foreground-secondary)",
            }}
          >
            <span>
              {t("Cross Bridges ({{count}})", {
                count: data.cross_subject_bridges.length,
                defaultValue: "跨科桥 ({{count}})",
              })}
            </span>
          </button>

          {onViewChange ? (
            <div
              role="radiogroup"
              aria-label={t("Knowledge map view", {
                defaultValue: "知识地图视图切换",
              })}
              className="lk-seg"
            >
              <button
                type="button"
                role="radio"
                data-testid="knowledge-map-view-tree"
                aria-checked={activeView === "tree"}
                onClick={() => onViewChange("tree")}
              >
                <GitBranch size={13} aria-hidden="true" />
                <span>
                  {t("Prerequisite Tree", { defaultValue: "先修树" })}
                </span>
              </button>
              <button
                type="button"
                role="radio"
                data-testid="knowledge-map-view-starmap"
                aria-checked={activeView === "starmap"}
                onClick={() => onViewChange("starmap")}
              >
                <Compass size={13} aria-hidden="true" />
                <span>
                  {t("Star Map", { defaultValue: "掌握星图" })}
                </span>
              </button>
            </div>
          ) : null}

          <LazyExamHeatmapToggle
            enabled={heatmapEnabled}
            onToggle={setHeatmapEnabled}
            mode={heatmapMode}
            onModeChange={setHeatmapMode}
            track={heatmapTrack}
            onTrackChange={setHeatmapTrack}
            subjectId={data.subject_id || data.path_id}
            selectedSetId={heatmapSetId}
            onSetChange={setHeatmapSetId}
            overlay={heatmapOverlay}
            loading={heatmapLoading}
            onOpenM0Drawer={
              data.subject_id === "u_calc"
                ? () => setM0DrawerOpen(true)
                : undefined
            }
            onOpenInbox={(setId, setName) =>
              setInboxModalState({ setId, setName })
            }
            onOpenSetManager={() => setSetManagerOpen(true)}
          />
        </div>
      </div>

      {/* Main Split: Sugiyama SVG Canvas (Left) + Fixed Goal Drawer (Right) */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="flex min-w-0 flex-col gap-2.5 overflow-x-auto rounded-xl border border-[var(--border)] bg-[var(--background)] p-3">
          {showBridges && data.cross_subject_bridges.length > 0 ? (
            <div
              data-testid="starmap-cross-subject-ribbon"
              className="flex flex-wrap items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-2"
            >
              <span
                className="shrink-0 text-[12.5px] font-semibold"
                style={{ color: "var(--dt-bridge-ochre)" }}
              >
                {t("pedagogy.map.crossSubjectRibbon", {
                  defaultValue: "前置跨学科支撑",
                })}
              </span>
              <div className="flex flex-wrap items-center gap-1.5">
                {activeUnitBridges.slice(0, 5).map((bridge) => {
                  const isLinkedToActive = activeUnitKcIds.has(
                    bridge.source_kc_id,
                  );
                  return (
                    <span
                      key={bridge.bridge_id}
                      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[12px] font-medium ${
                        isLinkedToActive ? "opacity-100" : "opacity-75"
                      }`}
                      style={{
                        borderColor: "var(--dt-bridge-ochre)",
                        backgroundColor: "var(--dt-bridge-ochre-wash)",
                        color: "var(--dt-bridge-ochre)",
                      }}
                    >
                      <span>{bridge.target_subject_name_zh}</span>
                      <span>·</span>
                      <InlineMathText
                        text={bridge.target_kc_name_zh}
                        inlineDisplayMath
                      />
                    </span>
                  );
                })}
              </div>
            </div>
          ) : null}

          <svg
            data-testid="sugiyama-starmap-svg"
            viewBox={`0 0 ${layout.width} ${layout.height}`}
            style={
              zoom === 1
                ? undefined
                : {
                    width: `${Math.round(zoom * 100)}%`,
                    maxWidth: "none",
                  }
            }
            className="mx-auto block h-auto w-full max-w-full"
            role="img"
            aria-label={t("Unit prerequisite directed graph", {
              defaultValue: "单元先修拓扑星图",
            })}
          >
            <defs>
              <marker
                id="starmap-arrow"
                viewBox="0 0 8 8"
                refX="7"
                refY="4"
                markerWidth="6"
                markerHeight="6"
                orient="auto"
              >
                <path d="M 0 1 L 7 4 L 0 7 z" fill="var(--muted-foreground)" />
              </marker>
              <marker
                id="starmap-arrow-active"
                viewBox="0 0 8 8"
                refX="7"
                refY="4"
                markerWidth="6"
                markerHeight="6"
                orient="auto"
              >
                <path d="M 0 1 L 7 4 L 0 7 z" fill="var(--primary)" />
              </marker>
            </defs>

            {/* Prerequisite Edges (obstacle-aware smooth Bezier curves) */}
            {data.star_map_edges.map((edge) => {
              const fromNode = layout.placedById.get(edge.from_unit_id);
              const toNode = layout.placedById.get(edge.to_unit_id);
              if (!fromNode || !toNode) return null;
              const isHighlighted =
                highlightedChain.has(edge.from_unit_id) &&
                highlightedChain.has(edge.to_unit_id);
              return (
                <path
                  key={`${edge.from_unit_id}->${edge.to_unit_id}`}
                  d={buildAvoidantEdgePath(fromNode, toNode, layout.placed)}
                  fill="none"
                  stroke={
                    isHighlighted ? "var(--primary)" : "var(--border)"
                  }
                  strokeWidth={isHighlighted ? 2.2 : 1.4}
                  strokeDasharray={
                    edge.edge_kind === "soft_ref" ? "4 3" : undefined
                  }
                  markerEnd={
                    isHighlighted
                      ? "url(#starmap-arrow-active)"
                      : "url(#starmap-arrow)"
                  }
                />
              );
            })}

            {/* Unit Nodes (196x68 with 2-line wrapping) */}
            {layout.placed.map((item) => {
              const isSelected = item.unit.unit_id === selectedUnitId;
              const isChain = highlightedChain.has(item.unit.unit_id);
              const unitHeat = heatmapEnabled
                ? heatmapOverlay?.unit_heat?.[
                    `${data.subject_id}.${item.unit.unit_id}`
                  ] ?? heatmapOverlay?.unit_heat?.[item.unit.unit_id]
                : undefined;
              const heatTone =
                unitHeat && unitHeat.heat_level > 0
                  ? starMapHeatTone(unitHeat.heat_level)
                  : null;
              const pctText = t("{{pct}}%", {
                pct: item.pct,
                defaultValue: "{{pct}}%",
              });
              return (
                <g
                  key={item.unit.unit_id}
                  data-testid={`starmap-unit-${item.unit.unit_id}`}
                  onMouseEnter={() => setHoveredUnitId(item.unit.unit_id)}
                  onMouseLeave={() => setHoveredUnitId(null)}
                  onClick={() => setSelectedUnitId(item.unit.unit_id)}
                  style={{ cursor: "pointer" }}
                >
                  <rect
                    x={item.x}
                    y={item.y}
                    width={item.w}
                    height={item.h}
                    rx="12"
                    fill={
                      isSelected
                        ? "var(--accent)"
                        : heatTone && unitHeat && unitHeat.heat_level >= 3
                          ? "var(--accent)"
                          : "var(--card)"
                    }
                    stroke={
                      isSelected || isChain
                        ? "var(--primary)"
                        : heatTone
                          ? heatTone.border
                          : "var(--border)"
                    }
                    strokeWidth={isSelected ? 2 : 1.3}
                  />
                  <foreignObject
                    x={item.x + 10}
                    y={item.y + 7}
                    width={item.w - 20}
                    height={item.h - 14}
                  >
                    <div className="flex h-full flex-col justify-between overflow-hidden text-left">
                      <div className="flex items-start gap-1.5">
                        <span
                          aria-hidden="true"
                          className="mt-1.5 h-2 w-2 shrink-0 rounded-full"
                          style={{ backgroundColor: item.statusColor }}
                        />
                        <span
                          className={`line-clamp-2 text-[12.5px] font-semibold leading-[1.3] ${
                            isSelected
                              ? "text-[var(--accent-foreground)]"
                              : "text-[var(--foreground)]"
                          }`}
                        >
                          <InlineMathText
                            text={stripInternalStarMapMeta(item.unit.name_zh)}
                            inlineDisplayMath
                          />
                        </span>
                      </div>
                      <div className="flex items-center justify-between gap-1 pl-3.5">
                        <span
                          className={`text-[12px] font-medium tabular-nums leading-none ${
                            isSelected
                              ? "text-[var(--accent-foreground)]"
                              : "text-[var(--muted-foreground)]"
                          }`}
                        >
                          {pctText}
                        </span>
                        {unitHeat && unitHeat.heat_level > 0 && heatTone ? (
                          <span
                            data-testid={`starmap-unit-heat-${item.unit.unit_id}`}
                            className="rounded px-1 text-[12px] font-medium tabular-nums leading-none"
                            style={{
                              backgroundColor: heatTone.bg,
                              color: heatTone.fg,
                            }}
                          >
                            {t("examHeatmap.matrix.heatChip", {
                              level: unitHeat.heat_level,
                              defaultValue: "H{{level}}",
                            })}
                          </span>
                        ) : null}
                      </div>
                    </div>
                  </foreignObject>
                </g>
              );
            })}
          </svg>
        </div>

        {/* Fixed Right-Hand Drawer: Core Literacy Goals & Mandatory Experiments */}
        <aside
          data-testid="starmap-goal-drawer"
          aria-label={t("Unit core literacy goals and experiments", {
            defaultValue: "单元核心素养与必做实验",
          })}
          className="flex flex-col gap-3 rounded-xl border border-[var(--border)] bg-[var(--background)] p-4"
        >
          {activeUnit ? (
            <>
              <div className="flex items-start justify-between gap-2 border-b border-[var(--border)] pb-2.5">
                <div>
                  <span className="text-[12.5px] font-medium text-[var(--muted-foreground)]">
                    {t("Unit Goals Profile", {
                      defaultValue: "本章学习目标",
                    })}
                  </span>
                  <h4 className="mt-0.5 font-serif text-[15px] font-semibold text-[var(--foreground)]">
                    <InlineMathText text={stripInternalStarMapMeta(activeUnit.name_zh)} />
                  </h4>
                </div>
                {onInspectUnitInTree ? (
                  <button
                    type="button"
                    data-testid="starmap-open-in-tree-btn"
                    onClick={() => onInspectUnitInTree(activeUnit.unit_id)}
                    className="shrink-0 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-[12.5px] font-medium text-[var(--primary)] hover:border-[var(--primary)]"
                  >
                    {t("Locate unit in Prerequisite Tree", {
                      defaultValue: "在树中展开",
                    })}
                  </button>
                ) : null}
              </div>

              <div className="space-y-1.5">
                <div className="flex items-center gap-1.5 text-[12.5px] font-semibold text-[var(--foreground)]">
                  <Sparkles
                    size={13}
                    className="text-[var(--primary)]"
                    aria-hidden="true"
                  />
                  <span>
                    {t("Core Literacy Goals", {
                      defaultValue: "核心素养目标",
                    })}
                  </span>
                </div>
                {activeUnit.core_literacy_goals_zh.length > 0 ? (
                  <ul className="space-y-1.5 pl-4 text-[13px] leading-relaxed text-[var(--foreground-secondary)] list-disc">
                    {activeUnit.core_literacy_goals_zh.map((goal, idx) => (
                      <li key={idx}>
                        <InlineMathText text={goal} />
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-[13px] text-[var(--muted-foreground)]">
                    {t("No core literacy items recorded yet.", {
                      defaultValue: "随章节学习自动积累核心素养目标。",
                    })}
                  </p>
                )}
              </div>

              {activeUnit.mandatory_experiments.length > 0 ? (
                <div className="space-y-1.5 border-t border-[var(--border)] pt-2.5">
                  <div className="flex items-center gap-1.5 text-[12.5px] font-semibold text-[var(--foreground)]">
                    <FlaskConical
                      size={13}
                      className="text-[var(--primary)]"
                      aria-hidden="true"
                    />
                    <span>
                      {t("Mandatory Experiments", {
                        defaultValue: "必做实验与探究",
                      })}
                    </span>
                  </div>
                  <ul className="space-y-1 pl-4 text-[13px] text-[var(--foreground-secondary)] list-disc">
                    {activeUnit.mandatory_experiments.map((exp, idx) => (
                      <li key={idx}>
                        <InlineMarkdown content={cleanExperimentLabel(exp)} />
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {activeUnitEnrichment &&
              (activeUnitEnrichment.boss_count > 0 ||
                activeUnitEnrichment.source_slice_refs.length > 0) ? (
                <div className="space-y-1.5 border-t border-[var(--border)] pt-2.5 text-[12.5px]">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {activeUnitEnrichment.boss_count > 0 ? (
                      <span className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-0.5 font-medium text-[var(--foreground)]">
                        <Trophy size={11} className="text-[var(--primary)]" aria-hidden="true" />
                        <span>
                          {t("pedagogy.tree.unitBossCount", {
                            count: activeUnitEnrichment.boss_count,
                            defaultValue: "Boss capstones: {{count}}",
                          })}
                        </span>
                      </span>
                    ) : null}
                    {activeUnitEnrichment.source_slice_refs.length > 0 ? (
                      <span className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-0.5 font-medium text-[var(--foreground)]">
                        <BookOpen size={11} className="text-[var(--primary)]" aria-hidden="true" />
                        <span>
                          {t("pedagogy.tree.unitSlicesCount", {
                            count: activeUnitEnrichment.source_slice_refs.length,
                            defaultValue: "Textbook refs: {{count}}",
                          })}
                        </span>
                      </span>
                    ) : null}
                  </div>
                </div>
              ) : null}

              {heatmapEnabled && heatmapOverlay ? (
                (() => {
                  const unitKcs = activeUnit.topics
                    .flatMap((tp) => tp.sub_kcs)
                    .map((kc) => ({
                      kc,
                      heat: heatmapOverlay.kc_heat?.[kc.sub_kc_id],
                    }))
                    .filter(
                      (entry): entry is { kc: typeof entry.kc; heat: ExamKcHeatSummary } =>
                        Boolean(entry.heat && entry.heat.heat_level > 0),
                    )
                    .sort((a, b) => b.heat.roi - a.heat.roi)
                    .slice(0, 4);
                  if (unitKcs.length === 0) return null;
                  return (
                    <div className="space-y-1.5 border-t border-[var(--border)] pt-2.5">
                      <div className="text-[12.5px] font-semibold text-[var(--foreground)]">
                        {t("examHeatmap.starmap.unitHotspotsTitle", {
                          defaultValue: "Exam Hotspots in Unit",
                        })}
                      </div>
                      <div className="flex flex-col gap-1.5">
                        {unitKcs.map(({ kc, heat }) => {
                          const tone = starMapHeatTone(heat.heat_level);
                          return (
                            <button
                              key={kc.sub_kc_id}
                              type="button"
                              data-testid={`starmap-kc-provenance-${kc.sub_kc_id}`}
                              onClick={() =>
                                setProvenanceTarget({
                                  kcName: kc.name_zh,
                                  kcHeat: heat,
                                })
                              }
                              className="flex items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1.5 text-left text-[12px] hover:border-[var(--primary)]"
                            >
                              <span className="min-w-0 flex-1 truncate font-medium text-[var(--foreground)]">
                                <InlineMathText
                                  text={kc.name_zh}
                                  inlineDisplayMath
                                />
                              </span>
                              <span
                                className="shrink-0 rounded px-1.5 py-0.5 font-medium tabular-nums"
                                style={{
                                  backgroundColor: tone.bg,
                                  color: tone.fg,
                                }}
                              >
                                {t("examHeatmap.matrix.heatChip", {
                                  level: heat.heat_level,
                                  defaultValue: "H{{level}}",
                                })}
                              </span>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  );
                })()
              ) : null}

              {showBridges && activeUnitBridges.length > 0 ? (
                <div className="space-y-1.5 border-t border-[var(--border)] pt-2.5">
                  <div
                    className="text-[12.5px] font-semibold"
                    style={{ color: "var(--dt-bridge-ochre)" }}
                  >
                    {t("Cross-Subject Bridges", {
                      defaultValue: "关联跨科桥",
                    })}
                  </div>
                  <div className="flex flex-col gap-1.5">
                    {activeUnitBridges.map((bridge) => (
                      <button
                        key={bridge.bridge_id}
                        type="button"
                        onClick={() => handleOpenBridge(bridge)}
                        className="rounded-lg px-2.5 py-1.5 text-left text-[12.5px] transition-opacity hover:opacity-85"
                        style={{
                          backgroundColor: "var(--dt-bridge-ochre-wash)",
                          color: "var(--dt-bridge-ochre)",
                        }}
                      >
                        <div className="font-medium">
                          {bridge.target_subject_name_zh} ·{" "}
                          <InlineMathText text={bridge.target_kc_name_zh} />
                        </div>
                        <div className="opacity-90">
                          <InlineMathText text={bridge.relation_zh} />
                        </div>
                      </button>
                    ))}
                  </div>
                  {activeBridgeState ? (
                    <div
                      data-testid="starmap-bridge-popover"
                      className="rounded-lg border border-[var(--dt-bridge-ochre)] bg-[var(--card)] p-2.5 text-[12.5px]"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold" style={{ color: "var(--dt-bridge-ochre)" }}>
                          {activeBridgeState.bridge.target_subject_name_zh}
                        </span>
                        <button
                          type="button"
                          aria-label={t("Close", { defaultValue: "Close" })}
                          onClick={() => setActiveBridgeState(null)}
                          className="text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                        >
                          <X size={12} aria-hidden="true" />
                        </button>
                      </div>
                      {activeBridgeState.detail?.bridge_hook_zh ? (
                        <p className="mt-1 text-[var(--foreground)]">
                          <InlineMathText text={activeBridgeState.detail.bridge_hook_zh} />
                        </p>
                      ) : null}
                      {activeBridgeState.detail?.common_transfer_trap_zh ? (
                        <p className="mt-1 rounded bg-[var(--warning-surface)] px-2 py-1 text-[var(--warning-foreground)]">
                          <InlineMathText text={activeBridgeState.detail.common_transfer_trap_zh} />
                        </p>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              ) : null}
            </>
          ) : (
            <p className="py-8 text-center text-[13px] text-[var(--muted-foreground)]">
              {t("Click any star-map unit to inspect goals and experiments.", {
                defaultValue: "点击星图中的单元查看学习目标",
              })}
            </p>
          )}
        </aside>
      </div>

      {provenanceTarget ? (
        <LazyExamProvenancePopover
          kcName={provenanceTarget.kcName}
          kcHeat={provenanceTarget.kcHeat}
          onClose={() => setProvenanceTarget(null)}
        />
      ) : null}

      {m0DrawerOpen ? (
        <LazyM0MicroPatchDrawer
          open={m0DrawerOpen}
          subjectId={data.subject_id || "u_calc"}
          onClose={() => setM0DrawerOpen(false)}
        />
      ) : null}

      {inboxModalState ? (
        <LazyMappingInboxModal
          open={Boolean(inboxModalState)}
          setId={inboxModalState.setId}
          setName={inboxModalState.setName}
          onClose={() => setInboxModalState(null)}
          onResolved={() => setHeatmapRefreshSeq((n) => n + 1)}
        />
      ) : null}

      {setManagerOpen ? (
        <LazyExamSetManagerDrawer
          open={setManagerOpen}
          defaultScopeId={data.subject_id || "u_calc"}
          defaultTrack={heatmapTrack}
          onClose={() => setSetManagerOpen(false)}
          onSelectSet={(s) => {
            setHeatmapSetId(s.set_id);
            setHeatmapRefreshSeq((n) => n + 1);
          }}
          onSetsChanged={() => setHeatmapRefreshSeq((n) => n + 1)}
        />
      ) : null}
    </section>
  );
}
