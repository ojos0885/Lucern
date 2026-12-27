"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  Compass,
  Download,
  GitBranch,
  Loader2,
  Pencil,
  Play,
  Sparkles,
  Target,
  Trophy,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { ProgressRing } from "@/components/space/learning/ProgressRing";
import type {
  KnowledgeMapCrossBridge,
  KnowledgeMapResponse,
  KnowledgeMapSubKcNode,
  KnowledgeMapTopicNode,
  KnowledgeMapUnitNode,
  RawMasteryState,
} from "@/features/pedagogy/transport/knowledge-map-api";
import {
  fetchBridgeEnrichment,
  fetchUnitEnrichment,
  type MasteryBridgeEnrichmentResponse,
  type MasteryUnitEnrichmentResponse,
} from "@/features/whiteboard/transport/enrichment-api";
import { useAtlasPackInstaller } from "@/features/pedagogy/hooks/useAtlasPackInstaller";
import {
  formatPackSizeMb,
  isAtlasPackTaskTerminal,
} from "@/features/pedagogy/transport/atlas-packs-api";
import { scopedUrl } from "@/lib/workspace-scope";
import { notify } from "@/lib/notifications";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  fetchExamHeatmapOverlay,
  type ExamKcHeatSummary,
  type ExamOverlayMode,
  type ExamOverlayResponse,
  type KaoyanTrack,
} from "@/features/exam-heatmap/transport/exam-heatmap-api";

const LazyWikiPageDrawerView = dynamic(
  () =>
    import("@/features/wiki/components/WikiPageDrawerView").then(
      (m) => m.WikiPageDrawerView,
    ),
  { ssr: false },
);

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

function treeHeatChipTone(level: number): {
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

export interface ThreeColPrerequisiteTreeProps {
  data: KnowledgeMapResponse;
  pathId: string;
  sessionId?: string;
  workspaceId?: string;
  activeView?: "tree" | "starmap";
  onViewChange?: (view: "tree" | "starmap") => void;
  initialUnitId?: string | null;
  onSelectKc?: (kc: KnowledgeMapSubKcNode) => void;
  embeddedInDetailHeader?: boolean;
  heatmapEnabled?: boolean;
  heatmapTrack?: KaoyanTrack;
  onHeatmapTrackChange?: (track: KaoyanTrack) => void;
  onHeatmapToggle?: (enabled: boolean) => void;
  m0DrawerOpen?: boolean;
  onM0DrawerOpenChange?: (open: boolean) => void;
}

const RAW_STATE_STYLES: Record<
  RawMasteryState,
  { ink: string; wash: string; labelKey: string; defaultLabel: string }
> = {
  verified: {
    ink: "var(--dt-state-verified)",
    wash: "var(--dt-state-verified-wash)",
    labelKey: "Verified mastered",
    defaultLabel: "已掌握",
  },
  familiar: {
    ink: "var(--dt-state-familiar)",
    wash: "var(--dt-state-familiar-wash)",
    labelKey: "Familiar",
    defaultLabel: "白板已听",
  },
  practicing: {
    ink: "var(--dt-state-practicing)",
    wash: "var(--dt-state-practicing-wash)",
    labelKey: "Studying",
    defaultLabel: "学习中",
  },
  decaying: {
    ink: "var(--dt-state-decaying)",
    wash: "var(--dt-state-decaying-wash)",
    labelKey: "Review Due",
    defaultLabel: "待复习",
  },
  unseen: {
    ink: "var(--dt-state-unseen)",
    wash: "var(--dt-state-unseen-wash)",
    labelKey: "Upcoming",
    defaultLabel: "未开始",
  },
};

const GENERIC_FOCUS_REASONS = new Set([
  "当前正在学习的课题节点",
  "当前学习节点",
  "当前学习焦点",
  "继续学习",
  "current focus",
  "current learning node",
  "continue learning",
  "next up",
]);

function isGenericFocusReason(reason?: string | null): boolean {
  const trimmed = (reason ?? "").trim();
  if (!trimmed) return true;
  return GENERIC_FOCUS_REASONS.has(trimmed.toLowerCase());
}

function stripInternalTreeMeta(raw: string): string {
  return String(raw || "")
    .replace(
      /\s*[（(]\s*(?:科内并行起点\s*#?\d*|I\d+|L[0-2]|Tier\s*[A-C])\s*[）)]/gi,
      "",
    )
    .replace(/\s{2,}/g, " ")
    .trim();
}

function dedupeCrossSubjectBridges(
  bridges: KnowledgeMapCrossBridge[] | undefined | null,
): KnowledgeMapCrossBridge[] {
  if (!Array.isArray(bridges) || bridges.length === 0) return [];
  const seen = new Set<string>();
  const out: KnowledgeMapCrossBridge[] = [];
  for (const bridge of bridges) {
    const key = `${(bridge.target_subject_name_zh || "").trim()}::${(bridge.relation_zh || "").trim()}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(bridge);
  }
  return out;
}

function badgeStyle(
  badge: KnowledgeMapTopicNode["prereq_badge"],
): { ink: string; wash: string; key: string; def: string } {
  switch (badge) {
    case "completed":
      return {
        ink: "var(--dt-state-verified)",
        wash: "var(--dt-state-verified-wash)",
        key: "Completed",
        def: "已完成",
      };
    case "current_focus":
      return {
        ink: "var(--primary)",
        wash: "var(--accent)",
        key: "Current focus",
        def: "当前聚焦",
      };
    case "prereq_first":
      return {
        ink: "var(--dt-state-decaying)",
        wash: "var(--dt-state-decaying-wash)",
        key: "Prereq First",
        def: "先修前置",
      };
    case "next_unlock":
    default:
      return {
        ink: "var(--dt-state-unseen)",
        wash: "var(--dt-state-unseen-wash)",
        key: "Next Unlock",
        def: "待解锁",
      };
  }
}

export function ThreeColPrerequisiteTree({
  data,
  pathId,
  sessionId = "new",
  workspaceId,
  activeView = "tree",
  onViewChange,
  initialUnitId = null,
  onSelectKc,
  embeddedInDetailHeader = false,
  heatmapEnabled: controlledHeatmapEnabled,
  heatmapTrack: selectedTrack,
  onHeatmapTrackChange,
  onHeatmapToggle,
  m0DrawerOpen: controlledM0DrawerOpen,
  onM0DrawerOpenChange,
}: ThreeColPrerequisiteTreeProps) {
  const { t } = useTranslation();
  const focus = data.current_focus;

  const [selectedUnitId, setSelectedUnitId] = useState<string>(() => {
    if (initialUnitId && data.units.some((u) => u.unit_id === initialUnitId)) {
      return initialUnitId;
    }
    if (focus?.unit_id && data.units.some((u) => u.unit_id === focus.unit_id)) {
      return focus.unit_id;
    }
    return data.units[0]?.unit_id ?? "";
  });

  const [selectedTopicId, setSelectedTopicId] = useState<string>(() => {
    if (focus?.topic_id) return focus.topic_id;
    const firstUnit = data.units[0];
    return firstUnit?.topics[0]?.topic_id ?? "";
  });

  const [selectedSubKcId, setSelectedSubKcId] = useState<string>(
    () => focus?.sub_kc_id ?? "",
  );
  const [wikiDrawerKcId, setWikiDrawerKcId] = useState<string | null>(null);
  const [showAllUnits, setShowAllUnits] = useState(false);
  const [prevInitialUnitId, setPrevInitialUnitId] = useState<string | null | undefined>(
    initialUnitId,
  );
  const [unitEnrichmentMap, setUnitEnrichmentMap] = useState<
    Record<string, MasteryUnitEnrichmentResponse | null>
  >({});
  const [unitPanelState, setUnitPanelState] = useState<{
    unitKey: string;
    panel: "boss" | "slices";
  } | null>(null);
  const [activeBridgeState, setActiveBridgeState] = useState<{
    bridge: KnowledgeMapCrossBridge;
    loading: boolean;
    detail: MasteryBridgeEnrichmentResponse | null;
  } | null>(null);
  const [newlyMountedSubjects, setNewlyMountedSubjects] = useState<
    Record<string, boolean>
  >({});
  const {
    tasksBySubject: bridgePackTasks,
    startInstall: startBridgePackInstall,
  } = useAtlasPackInstaller({
    onTaskTerminal: (task) => {
      if (task.status === "completed") {
        setNewlyMountedSubjects((prev) => ({
          ...prev,
          [task.subject_id]: true,
        }));
      }
    },
  });
  const [uncontrolledHeatmapEnabled, setUncontrolledHeatmapEnabled] = useState(false);
  const heatmapEnabled =
    typeof controlledHeatmapEnabled === "boolean"
      ? controlledHeatmapEnabled
      : uncontrolledHeatmapEnabled;
  const setHeatmapEnabled = (next: boolean) => {
    setUncontrolledHeatmapEnabled(next);
    onHeatmapToggle?.(next);
  };
  const [heatmapMode, setHeatmapMode] = useState<ExamOverlayMode>("blended");
  const [localTrack, setLocalTrack] = useState<KaoyanTrack>("M1");
  const heatmapTrack = selectedTrack ?? localTrack;
  const setHeatmapTrack = onHeatmapTrackChange ?? setLocalTrack;
  const [heatmapSetId, setHeatmapSetId] = useState<string | null>(null);
  const [heatmapOverlay, setHeatmapOverlay] =
    useState<ExamOverlayResponse | null>(null);
  const [resolvedHeatmapKey, setResolvedHeatmapKey] = useState("");
  const [heatmapRefreshSeq, setHeatmapRefreshSeq] = useState(0);
  const [provenanceTarget, setProvenanceTarget] = useState<{
    kcName: string;
    kcHeat: ExamKcHeatSummary;
  } | null>(null);
  const [uncontrolledM0DrawerOpen, setUncontrolledM0DrawerOpen] = useState(false);
  const m0DrawerOpen =
    typeof controlledM0DrawerOpen === "boolean"
      ? controlledM0DrawerOpen
      : uncontrolledM0DrawerOpen;
  const setM0DrawerOpen = (next: boolean) => {
    setUncontrolledM0DrawerOpen(next);
    onM0DrawerOpenChange?.(next);
  };
  const [inboxModalState, setInboxModalState] = useState<{
    setId: string;
    setName?: string;
  } | null>(null);
  const [setManagerOpen, setSetManagerOpen] = useState(false);

  const heatmapRequestKey = `${data.subject_id || pathId}:${pathId}:${heatmapTrack}:${heatmapMode}:${heatmapSetId ?? ""}:${heatmapRefreshSeq}:${workspaceId ?? ""}`;
  const heatmapLoading = heatmapEnabled && resolvedHeatmapKey !== heatmapRequestKey;

  useEffect(() => {
    if (!heatmapEnabled) return;
    let alive = true;
    void fetchExamHeatmapOverlay(
      {
        scope_kind:
          data.source_kind === "custom_pdf_path"
            ? "custom_path"
            : "atlas_subject",
        scope_id: data.subject_id || pathId,
        path_id: pathId,
        track: heatmapTrack,
        mode: heatmapMode,
        set_id: heatmapSetId,
      },
      workspaceId,
    )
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
    data.source_kind,
    data.subject_id,
    heatmapEnabled,
    heatmapMode,
    heatmapRequestKey,
    heatmapSetId,
    heatmapTrack,
    pathId,
    workspaceId,
  ]);

  const capsuleRefs = useRef<Record<string, HTMLDivElement | null>>({});
  const unitRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const topicRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const locatePulseTimerRef = useRef<number | null>(null);
  const [locatePulseId, setLocatePulseId] = useState<string | null>(null);

  useEffect(() => {
    return () => {
      if (locatePulseTimerRef.current !== null) {
        window.clearTimeout(locatePulseTimerRef.current);
      }
    };
  }, []);
  const segRef = useRef<HTMLDivElement>(null);
  const treeSectionRef = useRef<HTMLElement | null>(null);
  const [containerWidth, setContainerWidth] = useState<number>(0);

  useEffect(() => {
    const node = treeSectionRef.current;
    if (!node) return;
    const measure = () => {
      const w = node.clientWidth || node.getBoundingClientRect().width;
      if (w > 0) setContainerWidth(Math.round(w));
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => measure());
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  const isNarrowTree = containerWidth > 0 && containerWidth < 900;

  if (initialUnitId !== prevInitialUnitId) {
    setPrevInitialUnitId(initialUnitId);
    if (initialUnitId) {
      const unit = data.units.find((u) => u.unit_id === initialUnitId);
      if (unit) {
        setSelectedUnitId(unit.unit_id);
        setSelectedTopicId(unit.topics[0]?.topic_id ?? "");
        setSelectedSubKcId(unit.topics[0]?.sub_kcs[0]?.sub_kc_id ?? "");
      }
    }
  }

  const activeUnit: KnowledgeMapUnitNode | undefined = useMemo(
    () =>
      data.units.find((u) => u.unit_id === selectedUnitId) ?? data.units[0],
    [data.units, selectedUnitId],
  );

  const activeUnitKey =
    data.subject_id && activeUnit?.unit_id
      ? `${data.subject_id}:${activeUnit.unit_id}`
      : "";
  const activeUnitEnrichment = activeUnitKey
    ? unitEnrichmentMap[activeUnitKey] ?? null
    : null;
  const unitPanelOpen =
    unitPanelState && unitPanelState.unitKey === activeUnitKey
      ? unitPanelState.panel
      : null;

  useEffect(() => {
    if (!data.subject_id || !activeUnit?.unit_id) return;
    if (Object.hasOwn(unitEnrichmentMap, activeUnitKey)) return;
    let alive = true;
    void Promise.resolve(
      fetchUnitEnrichment(data.subject_id, activeUnit.unit_id, workspaceId),
    )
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
  }, [activeUnit?.unit_id, activeUnitKey, data.subject_id, unitEnrichmentMap, workspaceId]);

  const handleOpenBridgeMicroLesson = (bridge: KnowledgeMapCrossBridge) => {
    setActiveBridgeState({ bridge, loading: true, detail: null });
    void Promise.resolve(
      fetchBridgeEnrichment(bridge.source_kc_id, bridge.target_kc_id, workspaceId),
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

  const visibleUnits = useMemo(() => {
    if (showAllUnits || data.units.length <= 28) return data.units;
    const idx = Math.max(
      0,
      data.units.findIndex((u) => u.unit_id === activeUnit?.unit_id),
    );
    const start = Math.max(0, idx - 12);
    return data.units.slice(start, start + 26);
  }, [activeUnit?.unit_id, data.units, showAllUnits]);

  const activeTopics = useMemo(
    () => activeUnit?.topics ?? [],
    [activeUnit],
  );

  const activeTopic: KnowledgeMapTopicNode | undefined = useMemo(
    () =>
      activeTopics.find((tp) => tp.topic_id === selectedTopicId) ??
      activeTopics[0],
    [activeTopics, selectedTopicId],
  );

  const activeSubKcs = useMemo(
    () => activeTopic?.sub_kcs ?? [],
    [activeTopic],
  );

  // Build soft Bezier vertical prerequisite edges between topics in the active unit
  const topicBezierEdges = useMemo(() => {
    const indexById = new Map<string, number>();
    activeTopics.forEach((tp, idx) => indexById.set(tp.topic_id, idx));
    const edges: Array<{ fromIdx: number; toIdx: number; key: string }> = [];
    activeTopics.forEach((tp, toIdx) => {
      for (const pid of tp.prereq_topic_ids || []) {
        const fromIdx = indexById.get(pid);
        if (fromIdx !== undefined && fromIdx !== toIdx) {
          edges.push({ fromIdx, toIdx, key: `${pid}->${tp.topic_id}` });
        }
      }
    });
    return edges;
  }, [activeTopics]);

  const handleSelectUnit = (unit: KnowledgeMapUnitNode) => {
    setSelectedUnitId(unit.unit_id);
    const firstTopic =
      focus && unit.unit_id === focus.unit_id
        ? unit.topics.find((tp) => tp.topic_id === focus.topic_id) ??
          unit.topics[0]
        : unit.topics[0];
    setSelectedTopicId(firstTopic?.topic_id ?? "");
    setSelectedSubKcId(firstTopic?.sub_kcs[0]?.sub_kc_id ?? "");
  };

  const handleSelectTopic = (topic: KnowledgeMapTopicNode) => {
    setSelectedTopicId(topic.topic_id);
    setSelectedSubKcId(topic.sub_kcs[0]?.sub_kc_id ?? "");
  };

  const handleLocateCurrent = () => {
    const targetUnit =
      (focus?.unit_id
        ? data.units.find((u) => u.unit_id === focus.unit_id)
        : undefined) ?? data.units[0];
    if (!targetUnit) return;
    const unitIndex = data.units.findIndex((u) => u.unit_id === targetUnit.unit_id);
    if (unitIndex >= 28 && !showAllUnits) {
      setShowAllUnits(true);
    }
    const targetTopic =
      (focus?.topic_id
        ? targetUnit.topics.find((tp) => tp.topic_id === focus.topic_id)
        : undefined) ?? targetUnit.topics[0];
    const targetKc =
      (focus?.sub_kc_id
        ? targetTopic?.sub_kcs.find((k) => k.sub_kc_id === focus.sub_kc_id)
        : undefined) ?? targetTopic?.sub_kcs[0];
    const targetKcId = targetKc?.sub_kc_id || focus?.sub_kc_id || "";
    const alreadyThere =
      selectedUnitId === targetUnit.unit_id &&
      (!targetTopic || selectedTopicId === targetTopic.topic_id) &&
      (!targetKcId || selectedSubKcId === targetKcId);

    setSelectedUnitId(targetUnit.unit_id);
    if (targetTopic) {
      setSelectedTopicId(targetTopic.topic_id);
      setSelectedSubKcId(targetKcId);
    }

    if (targetKcId) {
      setLocatePulseId(targetKcId);
      if (locatePulseTimerRef.current !== null) {
        window.clearTimeout(locatePulseTimerRef.current);
      }
      locatePulseTimerRef.current = window.setTimeout(() => {
        setLocatePulseId(null);
        locatePulseTimerRef.current = null;
      }, 1800);
    }

    const label = stripInternalTreeMeta(
      targetKc?.name_zh || targetTopic?.title_zh || targetUnit.name_zh || "",
    );
    notify(
      alreadyThere
        ? t("pedagogy.tree.alreadyAtCurrentNode", {
            name: label,
            defaultValue: "当前已在学习节点：{{name}}",
          })
        : t("pedagogy.tree.locatedCurrentNode", {
            name: label,
            defaultValue: "已定位到当前学习节点：{{name}}",
          }),
      { tone: "info" },
    );

    const scrollAllColumns = () => {
      const reduced =
        typeof window !== "undefined" &&
        window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      const behavior: ScrollBehavior = reduced ? "auto" : "smooth";
      unitRefs.current[targetUnit.unit_id]?.scrollIntoView({
        block: "center",
        behavior,
      });
      if (targetTopic) {
        topicRefs.current[targetTopic.topic_id]?.scrollIntoView({
          block: "center",
          behavior,
        });
      }
      if (targetKcId) {
        capsuleRefs.current[targetKcId]?.scrollIntoView({
          block: "center",
          behavior,
        });
      }
    };

    requestAnimationFrame(() => {
      requestAnimationFrame(scrollAllColumns);
    });
  };

  const buildSessionHref = (subKcId: string, stage: "learn" | "practice") => {
    const safeSession = sessionId?.trim() || "new";
    const base = `/learning/mastery/${encodeURIComponent(pathId)}/sessions/${encodeURIComponent(safeSession)}?kc=${encodeURIComponent(subKcId)}&stage=${stage}`;
    return scopedUrl(base, workspaceId);
  };

  const summary = data.state_summary || {
    verified: 0,
    learning: 0,
    review_due: 0,
    unseen: 0,
  };
  const pct = Math.max(0, Math.min(100, Math.round(data.overall_mastery_pct || 0)));
  const showFocusReason = Boolean(
    focus?.reason_zh && !isGenericFocusReason(focus.reason_zh),
  );

  return (
    <section
      ref={treeSectionRef}
      data-testid="three-col-prereq-tree"
      aria-label={t("Three-column horizontal prerequisite tree", {
        defaultValue: "三列先修知识地图",
      })}
      className="flex flex-col pb-10"
    >
      <div className="flex flex-col overflow-hidden rounded-[12px] border border-[var(--border)] bg-[var(--card)]">
      {embeddedInDetailHeader ? (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] px-4 py-2 text-[12px] text-[var(--muted-foreground)]">
          <div
            data-testid="knowledge-map-status-strip"
            className="flex flex-wrap items-center gap-x-3 gap-y-1 tabular-nums"
          >
            <span style={{ color: "var(--dt-state-verified)" }}>
              {t("Mastered {{count}}", { count: summary.verified, defaultValue: "已掌握 {{count}}" })}
            </span>
            <span style={{ color: "var(--dt-state-practicing)" }}>
              {t("Learning {{count}}", { count: summary.learning, defaultValue: "学习中 {{count}}" })}
            </span>
            <span style={{ color: "var(--dt-state-decaying)" }}>
              {t("Review Due {{count}}", { count: summary.review_due, defaultValue: "待复习 {{count}}" })}
            </span>
            <span>
              {t("Upcoming {{count}}", { count: summary.unseen, defaultValue: "未开始 {{count}}" })}
            </span>
          </div>
          <button
            type="button"
            data-testid="tree-locate-current-btn"
            onClick={handleLocateCurrent}
            className="inline-flex min-h-7 items-center gap-1 rounded-lg px-2 py-0.5 text-[12px] font-medium text-[var(--primary)] transition-colors hover:bg-[var(--accent)]"
          >
            <Target size={13} aria-hidden="true" />
            <span>{t("Locate Current", { defaultValue: "定位当前学习" })}</span>
          </button>
        </div>
      ) : (
      /* Standalone Top Control & 4-Bucket Summary Strip */
      <div className="flex flex-wrap items-center justify-between gap-2.5 border-b border-[var(--border)] px-4 py-3 sm:px-5">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2.5">
            <ProgressRing value={pct / 100} size={40} stroke={2.25} />
            <div>
              <div className="text-[12.5px] font-medium text-[var(--muted-foreground)]">
                {t("Verified Mastery", {
                  defaultValue: "已掌握",
                })}
              </div>
              <div className="font-serif text-[15px] font-semibold tabular-nums text-[var(--foreground)]">
                <InlineMathText text={stripInternalTreeMeta(data.title_zh)} />
              </div>
            </div>
          </div>

          <div
            data-testid="knowledge-map-status-strip"
            className="flex flex-wrap items-center gap-1.5"
          >
            <span
              className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[12.5px] font-medium tabular-nums"
              style={{
                backgroundColor: "var(--dt-state-verified-wash)",
                color: "var(--dt-state-verified)",
              }}
            >
              {t("Mastered {{count}}", {
                count: summary.verified,
                defaultValue: "已掌握 {{count}}",
              })}
            </span>
            <span
              className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[12.5px] font-medium tabular-nums"
              style={{
                backgroundColor: "var(--dt-state-practicing-wash)",
                color: "var(--dt-state-practicing)",
              }}
            >
              {t("Learning {{count}}", {
                count: summary.learning,
                defaultValue: "学习中 {{count}}",
              })}
            </span>
            <span
              className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[12.5px] font-medium tabular-nums"
              style={{
                backgroundColor: "var(--dt-state-decaying-wash)",
                color: "var(--dt-state-decaying)",
              }}
            >
              {t("Review Due {{count}}", {
                count: summary.review_due,
                defaultValue: "待复习 {{count}}",
              })}
            </span>
            <span
              className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[12.5px] font-medium tabular-nums"
              style={{
                backgroundColor: "var(--dt-state-unseen-wash)",
                color: "var(--dt-state-unseen)",
              }}
            >
              {t("Upcoming {{count}}", {
                count: summary.unseen,
                defaultValue: "未开始 {{count}}",
              })}
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            data-testid="tree-locate-current-btn"
            onClick={handleLocateCurrent}
            className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--primary)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)]"
          >
            <Target size={14} aria-hidden="true" />
            <span>
              {t("Locate Current", {
                defaultValue: "定位当前学习",
              })}
            </span>
          </button>

          {onViewChange ? (
            <div
              ref={segRef}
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
            subjectId={data.subject_id || pathId}
            workspaceId={workspaceId}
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
      )}

      {embeddedInDetailHeader && heatmapEnabled ? (
        <div className="border-b border-[var(--border)] px-4 py-2.5">
          <LazyExamHeatmapToggle
            controlsOnly
            hideTrack={selectedTrack !== undefined}
            enabled={heatmapEnabled}
            onToggle={setHeatmapEnabled}
            mode={heatmapMode}
            onModeChange={setHeatmapMode}
            track={heatmapTrack}
            onTrackChange={setHeatmapTrack}
            subjectId={data.subject_id || pathId}
            workspaceId={workspaceId}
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
      ) : null}

      {!embeddedInDetailHeader && showFocusReason && focus?.reason_zh ? (
        <div
          data-testid="tree-focus-reason-banner"
          className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-background/60 px-4 py-2 text-[12.5px] text-[var(--foreground-secondary)]"
        >
          <span className="inline-flex items-center gap-1.5">
            <Sparkles
              size={13}
              className="shrink-0 text-[var(--primary)]"
              aria-hidden="true"
            />
            <span>
              {t("Recommended focus: ", {
                defaultValue: "当前建议焦点：",
              })}
            </span>
            <InlineMathText text={stripInternalTreeMeta(focus.reason_zh)} />
          </span>
        </div>
      ) : null}

      {activeUnitEnrichment &&
      (activeUnitEnrichment.boss_count > 0 ||
        activeUnitEnrichment.source_slice_refs.length > 0) ? (
        <div
          data-testid="tree-unit-enrichment-strip"
          className="flex flex-col gap-2 border-b border-[var(--border)] bg-background/40 px-4 py-2"
        >
          <div className="flex flex-wrap items-center gap-3 text-[12px]">
            {activeUnitEnrichment.boss_count > 0 ? (
              <button
                type="button"
                data-testid="tree-unit-boss-toggle"
                aria-expanded={unitPanelOpen === "boss"}
                onClick={() =>
                  setUnitPanelState((prev) =>
                    prev?.unitKey === activeUnitKey && prev.panel === "boss"
                      ? null
                      : { unitKey: activeUnitKey, panel: "boss" },
                  )
                }
                className="inline-flex items-center gap-1.5 font-medium text-[var(--foreground-secondary)] transition-colors hover:text-[var(--primary)]"
              >
                <Trophy size={12} className="text-[var(--primary)]" aria-hidden="true" />
                <span>
                  {t("pedagogy.tree.unitBossCount", {
                    count: activeUnitEnrichment.boss_count,
                    defaultValue: "综合题 {{count}}",
                  })}
                </span>
                <ChevronDown
                  size={12}
                  aria-hidden="true"
                  className={unitPanelOpen === "boss" ? "rotate-180 transition-transform" : "transition-transform"}
                />
              </button>
            ) : null}
            {activeUnitEnrichment.source_slice_refs.length > 0 ? (
              <button
                type="button"
                data-testid="tree-unit-slices-toggle"
                aria-expanded={unitPanelOpen === "slices"}
                onClick={() =>
                  setUnitPanelState((prev) =>
                    prev?.unitKey === activeUnitKey && prev.panel === "slices"
                      ? null
                      : { unitKey: activeUnitKey, panel: "slices" },
                  )
                }
                className="inline-flex items-center gap-1.5 font-medium text-[var(--foreground-secondary)] transition-colors hover:text-[var(--primary)]"
              >
                <BookOpen size={12} className="text-[var(--primary)]" aria-hidden="true" />
                <span>
                  {t("pedagogy.tree.unitSlicesCount", {
                    count: activeUnitEnrichment.source_slice_refs.length,
                    defaultValue: "参考教材 {{count}}",
                  })}
                </span>
                <ChevronDown
                  size={12}
                  aria-hidden="true"
                  className={unitPanelOpen === "slices" ? "rotate-180 transition-transform" : "transition-transform"}
                />
              </button>
            ) : null}
          </div>

          {unitPanelOpen === "boss" && activeUnitEnrichment.unit_boss_problems.length > 0 ? (
            <ul
              data-testid="tree-unit-boss-list"
              className="space-y-1.5 border-t border-[var(--border)] pt-2 text-[12.5px]"
            >
              {activeUnitEnrichment.unit_boss_problems.slice(0, 6).map((boss) => (
                <li
                  key={boss.boss_id}
                  className="rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-2"
                >
                  <div className="font-medium text-[var(--foreground)]">
                    <InlineMathText text={boss.title_zh || boss.stem_zh} />
                  </div>
                  {boss.title_zh && boss.stem_zh ? (
                    <p className="mt-0.5 line-clamp-2 text-[var(--muted-foreground)]">
                      <InlineMathText text={boss.stem_zh} />
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : null}

          {unitPanelOpen === "slices" && activeUnitEnrichment.source_slice_refs.length > 0 ? (
            <ul
              data-testid="tree-unit-slices-list"
              className="flex flex-wrap gap-1.5 border-t border-[var(--border)] pt-2 text-[12px]"
            >
              {activeUnitEnrichment.source_slice_refs.slice(0, 8).map((slice) => (
                <li
                  key={`${slice.book_id}:${slice.page_num}:${slice.chunk_id}`}
                  className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-[var(--foreground-secondary)]"
                >
                  <BookOpen size={11} aria-hidden="true" />
                  <span>{slice.book_title || slice.book_id}</span>
                  <span className="tabular-nums text-[var(--muted-foreground)]">
                    {t("pedagogy.tree.slicePage", {
                      page: slice.page_num,
                      defaultValue: "p.{{page}}",
                    })}
                  </span>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      {activeBridgeState ? (
        <div
          role="region"
          aria-label={t("pedagogy.tree.bridgeMicroLessonTitle", {
            defaultValue: "Cross-subject bridge micro-lesson",
          })}
          data-testid="tree-bridge-popover"
          className="rounded-xl border border-[var(--dt-bridge-ochre)] bg-[var(--background)] p-3.5 text-[13px]"
        >
          <div className="flex items-start justify-between gap-2">
            <div className="font-semibold" style={{ color: "var(--dt-bridge-ochre)" }}>
              <span>{activeBridgeState.bridge.target_subject_name_zh}</span>
              <span> · </span>
              <InlineMathText text={activeBridgeState.bridge.target_kc_name_zh} />
            </div>
            <button
              type="button"
              data-testid="tree-bridge-popover-close"
              aria-label={t("Close", { defaultValue: "Close" })}
              onClick={() => setActiveBridgeState(null)}
              className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-[var(--muted-foreground)] hover:bg-[var(--card)] hover:text-[var(--foreground)]"
            >
              <X size={14} aria-hidden="true" />
            </button>
          </div>
          {activeBridgeState.loading ? (
            <p className="mt-1.5 text-[12.5px] text-[var(--muted-foreground)]">
              {t("Loading…", { defaultValue: "Loading…" })}
            </p>
          ) : activeBridgeState.detail ? (
            <div className="mt-2 space-y-1.5">
              {activeBridgeState.detail.bridge_hook_zh ? (
                <p className="text-[var(--foreground)]">
                  <InlineMathText text={activeBridgeState.detail.bridge_hook_zh} />
                </p>
              ) : null}
              {activeBridgeState.detail.common_transfer_trap_zh ? (
                <p className="rounded-lg bg-[var(--warning-surface)] px-2.5 py-1.5 text-[12.5px] text-[var(--warning-foreground)]">
                  <InlineMathText text={activeBridgeState.detail.common_transfer_trap_zh} />
                </p>
              ) : null}
            </div>
          ) : (
            <p className="mt-1.5 text-[12.5px] text-[var(--foreground-secondary)]">
              <InlineMathText text={activeBridgeState.bridge.relation_zh} />
            </p>
          )}

          {(() => {
            const targetSid =
              activeBridgeState.detail?.target_subject_id ||
              activeBridgeState.bridge.target_subject_id;
            const packInstalled =
              newlyMountedSubjects[targetSid] === true ||
              (activeBridgeState.detail?.target_pack_installed ??
                activeBridgeState.bridge.target_pack_installed ??
                true);
            const sizeBytes =
              activeBridgeState.detail?.target_pack_size_bytes ??
              activeBridgeState.bridge.target_pack_size_bytes ??
              0;
            const task = bridgePackTasks[targetSid];
            const inFlight = Boolean(
              task && !isAtlasPackTaskTerminal(task.status),
            );
            const pct = Math.min(
              100,
              Math.max(0, Math.round(task?.progress_pct ?? 0)),
            );
            const subjectName =
              activeBridgeState.bridge.target_subject_name_zh || targetSid;

            if (newlyMountedSubjects[targetSid]) {
              return (
                <div
                  role="status"
                  data-testid={`tree-bridge-pack-ready-${targetSid}`}
                  className="mt-2.5 flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1.5 text-[12px] text-[var(--foreground)]"
                >
                  <Check
                    size={13}
                    aria-hidden="true"
                    className="shrink-0 text-[var(--primary)]"
                  />
                  <span>
                    {t("atlasPacks.bridge.prereqReady", {
                      subject: subjectName,
                    })}
                  </span>
                </div>
              );
            }
            if (packInstalled) return null;

            return (
              <div
                data-testid={`tree-bridge-pack-missing-${targetSid}`}
                className="mt-2.5 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-[12px]"
              >
                <span className="text-[var(--foreground-secondary)]">
                  {sizeBytes > 0
                    ? t("atlasPacks.bridge.missingHint", {
                        subject: subjectName,
                        size: formatPackSizeMb(sizeBytes),
                      })
                    : t("atlasPacks.bridge.missingHintNoSize", {
                        subject: subjectName,
                      })}
                </span>
                {inFlight && task ? (
                  <span
                    data-testid={`tree-bridge-pack-progress-${targetSid}`}
                    className="inline-flex items-center gap-1.5 tabular-nums font-medium text-[var(--primary)]"
                  >
                    <Loader2
                      size={12}
                      aria-hidden="true"
                      className="animate-spin motion-reduce:animate-none"
                    />
                    <span>
                      {task.status === "downloading"
                        ? t("atlasPacks.stage.downloading", { pct })
                        : t(`atlasPacks.stage.${task.status}`)}
                    </span>
                  </span>
                ) : (
                  <button
                    type="button"
                    data-testid={`tree-bridge-download-pack-${targetSid}`}
                    onClick={() => {
                      void startBridgePackInstall(targetSid, false).catch(
                        (err) => {
                          notify(
                            t("atlasPacks.installFailed", {
                              subject: subjectName,
                              reason:
                                err instanceof Error
                                  ? err.message
                                  : t("atlasPacks.stage.failed"),
                            }),
                            { tone: "error" },
                          );
                        },
                      );
                    }}
                    className="inline-flex min-h-8 shrink-0 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-2.5 py-1 text-[12px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
                  >
                    <Download size={12} aria-hidden="true" />
                    <span>
                      {t("atlasPacks.bridge.downloadPrereqBtn", {
                        subject: subjectName,
                      })}
                    </span>
                  </button>
                )}
              </div>
            );
          })()}
        </div>
      ) : null}

      {/* 3-Column Hairline-Divided Prerequisite Tree (zero nested box borders) */}
      <div
        data-testid="tree-columns-grid"
        data-tree-columns={isNarrowTree ? "2" : "3"}
        className={
          isNarrowTree
            ? "grid grid-cols-1 divide-y divide-[var(--border)] md:grid-cols-2 md:divide-x md:divide-y-0"
            : "grid grid-cols-1 divide-y divide-[var(--border)] md:grid-cols-2 min-[900px]:grid-cols-[minmax(240px,1.05fr)_minmax(280px,1.25fr)_minmax(320px,1.45fr)] min-[900px]:divide-x min-[900px]:divide-y-0"
        }
      >
        {/* Column 1: Chapters */}
        <div
          data-testid="tree-col-units"
          className="flex flex-col gap-1.5 p-3.5"
        >
          <div className="flex items-center justify-between px-1 pb-1.5">
            <h3 className="text-[12.5px] font-semibold text-[var(--foreground)]">
              {t("Course Units", { defaultValue: "章节" })}
            </h3>
            <span className="text-[12px] tabular-nums text-[var(--muted-foreground)]">
              {data.units.length}
            </span>
          </div>
          <div className="flex max-h-[min(60vh,560px)] flex-col gap-1 overflow-y-auto pb-4 pr-0.5 pt-0.5">
            {visibleUnits.map((unit) => {
              const isSelected = unit.unit_id === activeUnit?.unit_id;
              const counts = unit.segment_counts || {
                verified: 0,
                learning: 0,
                review_due: 0,
                unseen: 0,
              };
              const total = Math.max(
                1,
                counts.verified +
                  counts.learning +
                  counts.review_due +
                  counts.unseen,
              );
              const unitPct = Math.round((counts.verified / total) * 100);
              return (
                <button
                  key={unit.unit_id}
                  ref={(el) => {
                    unitRefs.current[unit.unit_id] = el;
                  }}
                  type="button"
                  data-testid={`tree-unit-${unit.unit_id}`}
                  aria-expanded={isSelected}
                  onClick={() => handleSelectUnit(unit)}
                  className={`flex flex-col gap-1.5 rounded-lg px-2.5 py-2 text-left transition-colors ${
                    isSelected
                      ? "bg-[var(--accent)] text-[var(--foreground)]"
                      : "bg-transparent hover:bg-secondary/70"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="min-w-0 flex-1 truncate text-[13px] font-medium text-[var(--foreground)]">
                      <InlineMathText text={stripInternalTreeMeta(unit.name_zh)} />
                    </span>
                    <span className="inline-flex shrink-0 items-center gap-1 text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                      {heatmapEnabled &&
                      (() => {
                        const uh =
                          heatmapOverlay?.unit_heat?.[
                            `${data.subject_id}.${unit.unit_id}`
                          ] ?? heatmapOverlay?.unit_heat?.[unit.unit_id];
                        if (!uh || uh.heat_level <= 0) return null;
                        const tone = treeHeatChipTone(uh.heat_level);
                        return (
                          <span
                            data-testid={`tree-unit-heat-${unit.unit_id}`}
                            className="inline-flex items-center rounded border px-1.5 py-0.5 text-[12px] font-medium tabular-nums"
                            style={{
                              backgroundColor: tone.bg,
                              color: tone.fg,
                              borderColor: tone.border,
                            }}
                          >
                            {t("examHeatmap.matrix.heatChip", {
                              level: uh.heat_level,
                              defaultValue: "H{{level}}",
                            })}
                          </span>
                        );
                      })()}
                      <span>{unitPct}%</span>
                      <ChevronRight
                        size={14}
                        className={`transition-transform ${isSelected ? "rotate-90 text-[var(--primary)]" : ""}`}
                        aria-hidden="true"
                      />
                    </span>
                  </div>
                  {/* Multi-segment mastery bar */}
                  <div
                    className="flex h-1.5 w-full overflow-hidden rounded-full bg-[var(--muted)]"
                    aria-hidden="true"
                  >
                    {counts.verified > 0 ? (
                      <div
                        style={{
                          width: `${(counts.verified / total) * 100}%`,
                          backgroundColor: "var(--dt-state-verified)",
                        }}
                      />
                    ) : null}
                    {counts.learning > 0 ? (
                      <div
                        style={{
                          width: `${(counts.learning / total) * 100}%`,
                          backgroundColor: "var(--dt-state-practicing)",
                        }}
                      />
                    ) : null}
                    {counts.review_due > 0 ? (
                      <div
                        style={{
                          width: `${(counts.review_due / total) * 100}%`,
                          backgroundColor: "var(--dt-state-decaying)",
                        }}
                      />
                    ) : null}
                    {counts.unseen > 0 ? (
                      <div
                        style={{
                          width: `${(counts.unseen / total) * 100}%`,
                          backgroundColor: "var(--dt-state-unseen)",
                        }}
                      />
                    ) : null}
                  </div>
                </button>
              );
            })}
            {!showAllUnits && data.units.length > 28 ? (
              <button
                type="button"
                onClick={() => setShowAllUnits(true)}
                className="mt-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1.5 text-[12.5px] font-medium text-[var(--primary)]"
              >
                {t("Show {{count}} more units", {
                  count: data.units.length,
                  defaultValue: "展开全部 {{count}} 个单元",
                })}
              </button>
            ) : null}
          </div>
        </div>

        {/* Column 2: Sections (with soft Bezier prerequisite lines) */}
        <div
          data-testid="tree-col-topics"
          className="flex flex-col gap-1.5 p-3.5"
        >
          <div className="flex items-center justify-between px-1 pb-1.5">
            <h3 className="text-[12.5px] font-semibold text-[var(--foreground)]">
              {t("Topic Modules", {
                defaultValue: "小节",
              })}
            </h3>
            <span className="text-[12px] tabular-nums text-[var(--muted-foreground)]">
              {activeTopics.length}
            </span>
          </div>
          <div className="relative flex max-h-[min(60vh,560px)] flex-col gap-1.5 overflow-y-auto pb-4 pr-0.5 pt-0.5">
            {activeTopics.length > 1 && topicBezierEdges.length > 0 ? (
              <svg
                aria-hidden="true"
                className="pointer-events-none absolute left-1 top-3 w-4"
                height={Math.max(60, activeTopics.length * 68)}
                viewBox={`0 0 16 ${Math.max(60, activeTopics.length * 68)}`}
                fill="none"
              >
                {topicBezierEdges.map((edge) => {
                  const y1 = edge.fromIdx * 68 + 22;
                  const y2 = edge.toIdx * 68 + 22;
                  const ctrlX = edge.toIdx - edge.fromIdx > 1 ? 2 : 10;
                  return (
                    <path
                      key={edge.key}
                      d={`M 14 ${y1} C ${ctrlX} ${y1}, ${ctrlX} ${y2}, 14 ${y2}`}
                      stroke="var(--border)"
                      strokeWidth="1.5"
                      strokeDasharray="3 2"
                    />
                  );
                })}
              </svg>
            ) : null}

            {activeTopics.map((topic) => {
              const isSelected = topic.topic_id === activeTopic?.topic_id;
              const badge = badgeStyle(topic.prereq_badge);
              return (
                <button
                  key={topic.topic_id}
                  ref={(el) => {
                    topicRefs.current[topic.topic_id] = el;
                  }}
                  type="button"
                  data-testid={`tree-topic-${topic.topic_id}`}
                  aria-current={isSelected ? "true" : undefined}
                  onClick={() => handleSelectTopic(topic)}
                  className={`relative ml-4 flex flex-col gap-1 rounded-lg px-2.5 py-2 text-left transition-colors ${
                    isSelected
                      ? "bg-[var(--accent)] text-[var(--foreground)]"
                      : "bg-transparent hover:bg-secondary/70"
                  }`}
                >
                  <div
                    data-testid={`tree-topic-meta-${topic.topic_id}`}
                    className="flex items-center justify-between gap-2 text-[12px]"
                  >
                    <span
                      className="shrink-0 rounded-full px-2 py-0.5 font-medium"
                      style={{
                        backgroundColor: badge.wash,
                        color: badge.ink,
                      }}
                    >
                      {t(badge.key, { defaultValue: badge.def })}
                    </span>
                    <span className="tabular-nums text-[var(--muted-foreground)]">
                      {t("~{{minutes}} min", {
                        minutes: topic.est_minutes,
                        defaultValue: "约 {{minutes}} 分钟",
                      })}
                    </span>
                  </div>
                  <div className="min-w-0 text-[13px] font-medium leading-snug text-[var(--foreground)]">
                    {topic.textbook_section ? (
                      <span className="mr-1.5 font-mono text-[12.5px] text-[var(--muted-foreground)]">
                        {topic.textbook_section}
                      </span>
                    ) : null}
                    <InlineMathText text={stripInternalTreeMeta(topic.title_zh)} />
                  </div>
                  <div className="text-[12px] tabular-nums text-[var(--muted-foreground)]">
                    {t("{{count}} items", {
                      count: topic.sub_kcs.length,
                      defaultValue: "{{count}} 项技能",
                    })}
                  </div>
                </button>
              );
            })}
            {activeTopics.length === 0 ? (
              <p className="py-8 text-center text-[13px] text-[var(--muted-foreground)]">
                {t("Select a unit on the left to inspect topics.", {
                  defaultValue: "该单元暂无课题节点",
                })}
              </p>
            ) : null}
          </div>
        </div>

        {/* Column 3: Section Knowledge Points */}
        <div
          data-testid="tree-col-subkcs"
          className={`flex flex-col gap-1.5 p-3.5 ${
            isNarrowTree ? "md:col-span-2" : "md:col-span-2 min-[900px]:col-span-1"
          }`}
        >
          <div className="flex items-center justify-between px-1 pb-1.5">
            <h3 className="text-[12.5px] font-semibold text-[var(--foreground)]">
              {t("Sub-Knowledge Capsules", {
                defaultValue: "本节知识点",
              })}
            </h3>
            <span className="text-[12px] tabular-nums text-[var(--muted-foreground)]">
              {activeSubKcs.length}
            </span>
          </div>

          <div className="flex max-h-[min(60vh,560px)] flex-col divide-y divide-border/60 overflow-y-auto pb-4 pr-0.5 pt-0.5">
            {activeSubKcs.map((kc) => {
              const stateStyle =
                RAW_STATE_STYLES[kc.raw_state] ?? RAW_STATE_STYLES.unseen;
              const isSelected = kc.sub_kc_id === selectedSubKcId;
              const isFocusKc = focus?.sub_kc_id === kc.sub_kc_id;
              const dedupedBridges = dedupeCrossSubjectBridges(
                kc.cross_subject_bridges,
              );
              return (
                <div
                  key={kc.sub_kc_id}
                  ref={(el) => {
                    capsuleRefs.current[kc.sub_kc_id] = el;
                  }}
                  data-testid={`tree-subkc-${kc.sub_kc_id}`}
                  data-raw-state={kc.raw_state}
                  data-located={locatePulseId === kc.sub_kc_id ? "true" : undefined}
                  className={`rounded-lg px-3 py-2.5 transition-[background-color,box-shadow] duration-150 motion-reduce:transition-none ${
                    locatePulseId === kc.sub_kc_id
                      ? "bg-[var(--accent)] ring-2 ring-[var(--primary)]"
                      : isSelected
                        ? "bg-secondary/85"
                        : "bg-transparent hover:bg-secondary/55"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedSubKcId(kc.sub_kc_id);
                      onSelectKc?.(kc);
                    }}
                    aria-expanded={isSelected}
                    className="flex w-full flex-col gap-1.5 text-left"
                  >
                    <div
                      data-testid={`tree-subkc-meta-${kc.sub_kc_id}`}
                      className="flex w-full items-center justify-between gap-2 text-[12px]"
                    >
                      <span
                        className="inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-0.5 font-medium"
                        style={{
                          backgroundColor: stateStyle.wash,
                          color: stateStyle.ink,
                        }}
                      >
                        <span
                          aria-hidden="true"
                          className="h-2 w-2 shrink-0 rounded-full"
                          style={{ backgroundColor: stateStyle.ink }}
                        />
                        <span>
                          {t(stateStyle.labelKey, {
                            defaultValue: stateStyle.defaultLabel,
                          })}
                        </span>
                      </span>
                      <span className="tabular-nums text-[var(--muted-foreground)]">
                        {t("~{{minutes}} min", {
                          minutes: kc.est_minutes,
                          defaultValue: "约 {{minutes}} 分钟",
                        })}
                      </span>
                    </div>

                    <div className="min-w-0 text-[14px] font-medium leading-snug text-[var(--foreground)]">
                      <InlineMathText text={stripInternalTreeMeta(kc.name_zh)} />
                    </div>
                  </button>

                  {isFocusKc ||
                  kc.fire_implicitly_refreshed ||
                  kc.priority_consolidate ||
                  dedupedBridges.length > 0 ? (
                    <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                      {isFocusKc ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-[var(--accent)] px-2 py-0.5 text-[12px] font-medium text-[var(--accent-foreground)]">
                          {t("Current focus", {
                            defaultValue: "当前聚焦",
                          })}
                        </span>
                      ) : null}
                      {kc.fire_implicitly_refreshed ? (
                        <span
                          data-testid={`tree-badge-fire-${kc.sub_kc_id}`}
                          className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[12px] font-medium"
                          style={{
                            backgroundColor: "var(--dt-state-verified-wash)",
                            color: "var(--dt-state-verified)",
                          }}
                        >
                          {t("Implicitly Consolidated", {
                            defaultValue: "隐式巩固",
                          })}
                        </span>
                      ) : null}
                      {kc.priority_consolidate ? (
                        <span
                          data-testid={`tree-badge-priority-${kc.sub_kc_id}`}
                          className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[12px] font-medium"
                          style={{
                            backgroundColor: "var(--dt-state-decaying-wash)",
                            color: "var(--dt-state-decaying)",
                          }}
                        >
                          {t("Priority Review", {
                            defaultValue: "优先巩固",
                          })}
                        </span>
                      ) : null}
                      {dedupedBridges.length > 0 ? (
                        <button
                          type="button"
                          data-testid={`tree-badge-bridge-${kc.sub_kc_id}`}
                          onClick={() =>
                            handleOpenBridgeMicroLesson(dedupedBridges[0])
                          }
                          className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[12px] font-medium transition-opacity hover:opacity-85"
                          style={{
                            backgroundColor: "var(--dt-bridge-ochre-wash)",
                            color: "var(--dt-bridge-ochre)",
                          }}
                        >
                          {t("Bridge · {{subject}}", {
                            subject: dedupedBridges[0].target_subject_name_zh,
                            defaultValue: "关联 · {{subject}}",
                          })}
                        </button>
                      ) : null}
                      {heatmapEnabled &&
                      heatmapOverlay?.kc_heat?.[kc.sub_kc_id] ? (
                        (() => {
                          const kcHeat = heatmapOverlay.kc_heat![kc.sub_kc_id];
                          const tone = treeHeatChipTone(kcHeat.heat_level);
                          return (
                            <button
                              type="button"
                              data-testid={`tree-kc-provenance-${kc.sub_kc_id}`}
                              onClick={() =>
                                setProvenanceTarget({
                                  kcName: kc.name_zh,
                                  kcHeat,
                                })
                              }
                              className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[12px] font-medium tabular-nums transition-opacity hover:opacity-90"
                              style={{
                                backgroundColor: tone.bg,
                                color: tone.fg,
                                borderColor: tone.border,
                              }}
                            >
                              {t("examHeatmap.tree.kcHeatProvenanceBtn", {
                                level: kcHeat.heat_level,
                                roi: kcHeat.roi.toFixed(2),
                                defaultValue: "H{{level}} · ROI {{roi}}",
                              })}
                            </button>
                          );
                        })()
                      ) : null}
                    </div>
                  ) : heatmapEnabled &&
                    heatmapOverlay?.kc_heat?.[kc.sub_kc_id] ? (
                    <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                      {(() => {
                        const kcHeat = heatmapOverlay.kc_heat![kc.sub_kc_id];
                        const tone = treeHeatChipTone(kcHeat.heat_level);
                        return (
                          <button
                            type="button"
                            data-testid={`tree-kc-provenance-${kc.sub_kc_id}`}
                            onClick={() =>
                              setProvenanceTarget({
                                kcName: kc.name_zh,
                                kcHeat,
                              })
                            }
                            className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[12px] font-medium tabular-nums transition-opacity hover:opacity-90"
                            style={{
                              backgroundColor: tone.bg,
                              color: tone.fg,
                              borderColor: tone.border,
                            }}
                          >
                            {t("examHeatmap.tree.kcHeatProvenanceBtn", {
                              level: kcHeat.heat_level,
                              roi: kcHeat.roi.toFixed(2),
                              defaultValue: "H{{level}} · ROI {{roi}}",
                            })}
                          </button>
                        );
                      })()}
                    </div>
                  ) : null}

                  {isSelected ? (
                    <div
                      data-testid={`tree-capsule-actions-${kc.sub_kc_id}`}
                      className="mt-3 flex flex-col gap-2.5 border-t border-[var(--border)] pt-3"
                    >
                      {dedupedBridges.length > 0 ? (
                        <div className="flex flex-wrap gap-1.5">
                          {dedupedBridges.map((bridge) => (
                            <button
                              key={bridge.bridge_id}
                              type="button"
                              data-testid={`tree-bridge-pill-${bridge.bridge_id}`}
                              onClick={() => handleOpenBridgeMicroLesson(bridge)}
                              className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[12.5px] transition-opacity hover:opacity-85"
                              style={{
                                backgroundColor: "var(--dt-bridge-ochre-wash)",
                                color: "var(--dt-bridge-ochre)",
                              }}
                            >
                              <span>{bridge.target_subject_name_zh}</span>
                              <span>·</span>
                              <InlineMathText text={bridge.relation_zh} />
                            </button>
                          ))}
                        </div>
                      ) : null}

                      <div className="flex flex-wrap items-center gap-2">
                        <Link
                          href={buildSessionHref(kc.sub_kc_id, "learn")}
                          data-testid={`tree-learn-btn-${kc.sub_kc_id}`}
                          className="inline-flex min-h-9 items-center gap-1.5 rounded-xl bg-[var(--primary)] px-3.5 py-1.5 text-[13px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
                        >
                          <Play size={13} aria-hidden="true" />
                          <span>
                            {t("Whiteboard Lesson", {
                              defaultValue: "听白板课",
                            })}
                          </span>
                        </Link>
                        <Link
                          href={buildSessionHref(kc.sub_kc_id, "practice")}
                          data-testid={`tree-practice-btn-${kc.sub_kc_id}`}
                          className="inline-flex min-h-9 items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 py-1.5 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                        >
                          <Pencil size={13} aria-hidden="true" />
                          <span>
                            {t("Direct Practice", {
                              defaultValue: "直接闯关",
                            })}
                          </span>
                        </Link>
                        <button
                          type="button"
                          data-testid={`tree-wiki-btn-${kc.sub_kc_id}`}
                          aria-expanded={wikiDrawerKcId === kc.sub_kc_id}
                          onClick={() =>
                            setWikiDrawerKcId((prev) =>
                              prev === kc.sub_kc_id ? null : kc.sub_kc_id,
                            )
                          }
                          className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 py-1.5 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                        >
                          <BookOpen size={13} aria-hidden="true" />
                          <span>
                            {t("v1_1_wiki.tree.personalWikiBtn", {
                              defaultValue: "Personal Wiki",
                            })}
                          </span>
                        </button>
                      </div>

                      {wikiDrawerKcId === kc.sub_kc_id ? (
                        <LazyWikiPageDrawerView
                          subjectId={data.subject_id}
                          kcId={kc.sub_kc_id}
                          kcName={kc.name_zh}
                          workspaceId={workspaceId}
                          onClose={() => setWikiDrawerKcId(null)}
                        />
                      ) : null}
                    </div>
                  ) : null}
                </div>
              );
            })}
            {activeSubKcs.length === 0 ? (
              <p className="py-8 text-center text-[13px] text-[var(--muted-foreground)]">
                {t("No sub-knowledge items under this topic yet.", {
                  defaultValue: "选择左侧课题查看原子技能",
                })}
              </p>
            ) : null}
          </div>
        </div>
      </div>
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
          workspaceId={workspaceId}
          onClose={() => setM0DrawerOpen(false)}
        />
      ) : null}

      {inboxModalState ? (
        <LazyMappingInboxModal
          open={Boolean(inboxModalState)}
          setId={inboxModalState.setId}
          setName={inboxModalState.setName}
          workspaceId={workspaceId}
          onClose={() => setInboxModalState(null)}
          onResolved={() => setHeatmapRefreshSeq((n) => n + 1)}
        />
      ) : null}

      {setManagerOpen ? (
        <LazyExamSetManagerDrawer
          open={setManagerOpen}
          workspaceId={workspaceId}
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
