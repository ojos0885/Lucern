"use client";

import type { SheetSourceJump } from "./types";

import { useOverlayFocus } from "@/shared/ui/useOverlayFocus";

import "./knowledge-sheet.css";
import { getStoredKbSubject, SUBJECT_META } from "@/lib/material-subjects";
import type { SubjectId } from "./types";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  AlertTriangle,
  BookmarkPlus,
  Eye,
  History,
  Image as ImageIcon,
  Layers,
  Loader2,
  Maximize2,
  Minimize2,
  Play,
  Printer,
  Redo2,
  RefreshCw,
  RotateCcw,
  SlidersHorizontal,
  Sparkles,
  Undo2,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { InfographicExportModal } from "@/components/learning/InfographicExportModal";
import {
  getMaterial,
  listMaterials,
  type AnnotationItem,
  type MaterialInfo,
  type OutlineRow,
} from "@/lib/reading-api";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";
import { Tooltip } from "@/shared/ui/Tooltip";
import { AtlasOverviewBar } from "./AtlasOverviewBar";
import { BranchExpandPopover } from "./BranchExpandPopover";
import { CramLensBar, computeCramStats } from "./CramLensBar";
import { KnowledgeSheetPageRenderer } from "./KnowledgeSheetPageRenderer";
import { ManualCropModal } from "./ManualCropModal";
import { ScopeSelectorPanel } from "./ScopeSelectorPanel";
import {
  classifyOutlineForScope,
  findCurrentBodyChapter,
  getSelectableChapters,
  resolveDefaultScopeMode,
} from "./scopeUtils";
import {
  exportKnowledgeSheetPdfViaDesktop,
  getMaterialKnowledgeSheet,
  hasDesktopSheetPdfExporter,
  listMaterialKnowledgeSheets,
  saveKnowledgeSheetOutcome,
  stageKnowledgeSheetCards,
  streamKnowledgeSheet,
} from "./transport/knowledge-sheet-client";
import { useSheetOverrides } from "./useSheetOverrides";
import type {
  ArchetypeId,
  ClozeMode,
  ExtraSheetSource,
  FigureCropRef,
  KnowledgeSheetDeck,
  KnowledgeSheetHeatmapSummary,
  KnowledgeSheetPage,
  KnowledgeSheetScope,
  KnowledgeSheetScopeMode,
  NodePatch,
  SaveSheetOutcomeResponse,
  SheetBudgetWarning,
  SheetNode,
  SourceRole,
  StageSheetCardItem,
  StageSheetCardsResponse,
  UserOverridesLayer,
  ZoomLevel,
} from "./types";

export interface KnowledgeSheetWorkbenchProps {
  materialId: string;
  materialTitle?: string;
  initialDeck?: KnowledgeSheetDeck | null;
  initialDeckId?: string;
  currentLocator?: number;
  outline?: OutlineRow[];
  unitCount?: number;
  annotations?: readonly AnnotationItem[];
  examDate?: string | null;
  onJumpToLocator?: SheetSourceJump;
  isFullscreen?: boolean;
  onToggleFullscreen?: () => void;
  onDeckLoaded?: (deck: KnowledgeSheetDeck) => void;
}

function escapeSelectorAttr(value: string): string {
  if (typeof CSS !== "undefined" && typeof CSS.escape === "function") {
    return CSS.escape(value);
  }
  return value.replace(/[^A-Za-z0-9_-]/g, "\\$&");
}

const ZOOM_RANK: Record<ZoomLevel, number> = { L1: 1, L2: 2, L3: 3 };

function isVisibleUnderZoom(
  el: Element,
  activeZoom: ZoomLevel,
  rootBoundary: Element | null,
): boolean {
  const activeRank = ZOOM_RANK[activeZoom];
  let cur: Element | null = el;
  while (cur && cur !== rootBoundary) {
    if (cur instanceof HTMLElement) {
      if (cur.style.display === "none") return false;
      if (window.getComputedStyle(cur).display === "none") return false;
      const minZoom = cur.getAttribute("data-min-zoom");
      if (minZoom === "L1" || minZoom === "L2" || minZoom === "L3") {
        if (ZOOM_RANK[minZoom] > activeRank) return false;
      }
    }
    cur = cur.parentElement;
  }
  return true;
}

function countAvailableClozeTargets(
  page: KnowledgeSheetPage | null,
  zoomLevel: ZoomLevel,
  cramActive: boolean,
  expandedMasteredIds: ReadonlySet<string>,
  userOverrides?: UserOverridesLayer,
): { formulas: number; redlines: number; all: number } {
  if (!page) return { formulas: 0, redlines: 0, all: 0 };
  const activeRank = ZOOM_RANK[zoomLevel];
  const hiddenMap = userOverrides?.nodes;
  let formulas = 0;
  let redlines = 0;

  const isNodeVisible = (node: SheetNode, skipCram = false): boolean => {
    if (hiddenMap?.[node.id]?.hidden) return false;
    if (ZOOM_RANK[node.zoomLevel] > activeRank) return false;
    if (
      !skipCram &&
      cramActive &&
      node.fsrsMetrics?.heatTier === "mastered" &&
      !expandedMasteredIds.has(node.id)
    ) {
      return false;
    }
    return true;
  };

  const countNodeFormulas = (node: SheetNode): number => {
    let n = 0;
    for (const f of node.formulas ?? []) {
      if (f.clozeable !== false) n += 1;
    }
    return n;
  };

  const hasClozeableCondition = (node: SheetNode): boolean =>
    Boolean(
      node.conditionBadge &&
        node.conditionBadge.clozeable !== false &&
        ((node.conditionBadge.lines?.length ?? 0) > 0 || Boolean(node.conditionBadge.latex)),
    );

  const hasClozeableRedline = (node: SheetNode, minZoom: ZoomLevel = "L2"): boolean =>
    Boolean(
      node.redline?.text &&
        node.redline.clozeable !== false &&
        ZOOM_RANK[minZoom] <= activeRank,
    );

  const arch = page.primaryArchetype;

  // 1. Contrast Matrix: only contrastMatrix.groups rows are rendered (never page.nodes/page.edges directly)
  if (arch === "contrast_matrix") {
    const nodeById = new Map(page.nodes.map((n) => [n.id, n]));
    for (const grp of page.contrastMatrix?.groups ?? []) {
      for (const row of grp.rows) {
        if (row.nodeId && hiddenMap?.[row.nodeId]?.hidden) continue;
        const rowZoom = row.zoomLevel ?? "L1";
        if (ZOOM_RANK[rowZoom] > activeRank) continue;
        const linked = row.nodeId ? nodeById.get(row.nodeId) : undefined;
        const heat = linked?.fsrsMetrics?.heatTier ?? row.heatTier;
        const cramKey = row.nodeId || row.rowId;
        if (cramActive && heat === "mastered" && !expandedMasteredIds.has(cramKey)) continue;
        for (const col of grp.columns) {
          const cellText =
            col.isRedlineColumn && linked?.redline?.text
              ? linked.redline.text
              : row.cells[col.key] ?? "";
          const isFormulaCol = col.key === "formula" || /formula|expr/i.test(col.key);
          if (
            isFormulaCol &&
            linked?.formulas?.length &&
            linked.formulas.every((f) => cellText.includes(f.latex))
          ) {
            formulas += countNodeFormulas(linked);
            continue;
          }
          // ContrastMatrixView requires truthy col.isClozeTarget and uses "formula" only for formula columns
          if (!col.isClozeTarget || !cellText.trim()) continue;
          if (isFormulaCol) formulas += 1;
          else redlines += 1;
        }
      }
    }
    return { formulas, redlines, all: formulas + redlines };
  }

  // 2. Brace Taxonomy (incl. Page 0 Atlas Overview): mirrors BraceTaxonomyView tree traversal; never counts page.edges
  if (arch === "brace_taxonomy") {
    const childrenMap = new Map<string, SheetNode[]>();
    for (const n of page.nodes) {
      if (n.parentId) {
        const list = childrenMap.get(n.parentId) ?? [];
        list.push(n);
        childrenMap.set(n.parentId, list);
      }
    }
    const root = page.nodes.find((n) => n.tier === "root") ?? null;
    const nodeIds = new Set(page.nodes.map((n) => n.id));
    let rawPillars = root
      ? childrenMap.get(root.id) ?? []
      : page.nodes.filter((n) => n.tier === "pillar" || !n.parentId);
    if (rawPillars.length === 0) {
      const orphanPillars = page.nodes.filter(
        (n) =>
          n.id !== root?.id &&
          (n.tier === "pillar" || (n.parentId != null && !nodeIds.has(n.parentId))),
      );
      if (orphanPillars.length > 0) {
        const directPillars = orphanPillars.filter((n) => n.tier === "pillar");
        rawPillars = directPillars.length > 0 ? directPillars : orphanPillars;
      }
    }
    const pillars = rawPillars.filter((n) => n.id !== root?.id);
    const visited = new Set<string>();
    if (root) visited.add(root.id);

    const visitNested = (node: SheetNode) => {
      if (visited.has(node.id)) return;
      visited.add(node.id);
      if (!isNodeVisible(node)) return;
      formulas += countNodeFormulas(node);
      if (hasClozeableRedline(node, node.zoomLevel)) redlines += 1;
      for (const ch of childrenMap.get(node.id) ?? []) {
        visitNested(ch);
      }
    };

    for (const pillar of pillars) {
      visited.add(pillar.id);
      if (hiddenMap?.[pillar.id]?.hidden || ZOOM_RANK[pillar.zoomLevel] > activeRank) continue;
      const concepts = childrenMap.get(pillar.id) ?? [];
      if (concepts.length === 0) {
        // Overview jump pillars render only pillar.formulas (if clozeable !== false)
        formulas += countNodeFormulas(pillar);
        continue;
      }
      for (const concept of concepts) {
        visited.add(concept.id);
        if (!isNodeVisible(concept)) continue;
        formulas += countNodeFormulas(concept);
        if (hasClozeableCondition(concept)) redlines += 1;
        if (hasClozeableRedline(concept, "L2")) redlines += 1;
        for (const ch of childrenMap.get(concept.id) ?? []) {
          visitNested(ch);
        }
      }
    }

    // Supplement section (only at L3 when not in cram mode) renders FormulaFlow only
    if (zoomLevel === "L3" && !cramActive) {
      for (const node of page.nodes) {
        if (node.tier === "root" || visited.has(node.id) || hiddenMap?.[node.id]?.hidden) continue;
        formulas += countNodeFormulas(node);
      }
    }
    return { formulas, redlines, all: formulas + redlines };
  }

  // 3. Axiom Derivation: center axiom is never cram-collapsed; conditionBadge is not rendered; derives_* edges are clozed
  if (arch === "axiom_derivation") {
    for (const node of page.nodes) {
      if (node.tier === "root") continue;
      const isCenter =
        node.axisPosition === "center" || node.id === page.layoutConfig?.centerAxiomNodeId;
      if (!isNodeVisible(node, isCenter)) continue;
      formulas += countNodeFormulas(node);
      if (hasClozeableRedline(node, "L2")) redlines += 1;
    }
    for (const edge of page.edges ?? []) {
      if (edge.clozeable === false) continue;
      if (
        (edge.kind === "derives_up" || edge.kind === "derives_down") &&
        (edge.conditionLabel || edge.conditionLatex)
      ) {
        redlines += 1;
      }
    }
    return { formulas, redlines, all: formulas + redlines };
  }

  // 4. Decision Router: renders conditionBadge + formulas + redline + decision_* edge capsules
  if (arch === "decision_router") {
    const visibleIds = new Set<string>();
    for (const node of page.nodes) {
      if (node.tier === "root" || !isNodeVisible(node)) continue;
      visibleIds.add(node.id);
      formulas += countNodeFormulas(node);
      if (hasClozeableCondition(node)) redlines += 1;
      if (hasClozeableRedline(node, "L2")) redlines += 1;
    }
    for (const edge of page.edges ?? []) {
      if (edge.clozeable === false) continue;
      if (
        (edge.kind === "decision_yes" ||
          edge.kind === "decision_no" ||
          edge.kind === "decision_branch") &&
        visibleIds.has(edge.source) &&
        visibleIds.has(edge.target)
      ) {
        redlines += 1;
      }
    }
    return { formulas, redlines, all: formulas + redlines };
  }

  // 5. Pathway Web & Chrono-Causal Lane: formulas + redline + labeled edge capsules (no conditionBadge)
  for (const node of page.nodes) {
    if (node.tier === "root" || !isNodeVisible(node)) continue;
    formulas += countNodeFormulas(node);
    if (hasClozeableRedline(node, "L2")) redlines += 1;
  }
  for (const edge of page.edges ?? []) {
    if (edge.clozeable === false) continue;
    if (edge.conditionLabel || edge.conditionLatex) {
      redlines += 1;
    }
  }
  return { formulas, redlines, all: formulas + redlines };
}

function mergeBranchNodes(
  existing: SheetNode[],
  incoming: SheetNode[],
): SheetNode[] {
  const byId = new Map(existing.map((n) => [n.id, n]));
  // If the page currently only holds a synthetic `skel_*` root while incoming streamed
  // pillars reference the backend's real deterministic root_id, re-key the synthetic root
  // so streamed branches attach cleanly inside the brace tree instead of falling into supplement.
  const incomingPillarParent = incoming.find(
    (n) => n.tier === "pillar" && typeof n.parentId === "string" && n.parentId.length > 0,
  )?.parentId;
  if (incomingPillarParent && !byId.has(incomingPillarParent)) {
    const syntheticRoot = Array.from(byId.values()).find(
      (n) => n.tier === "root" && n.id.startsWith("skel_"),
    );
    if (syntheticRoot) {
      byId.delete(syntheticRoot.id);
      byId.set(incomingPillarParent, { ...syntheticRoot, id: incomingPillarParent });
    }
  }
  for (const node of incoming) {
    byId.set(node.id, node);
  }
  return Array.from(byId.values());
}

function mergeBranchEdges(
  existing: KnowledgeSheetPage["edges"],
  incoming: KnowledgeSheetPage["edges"] | undefined,
): KnowledgeSheetPage["edges"] {
  if (!incoming?.length) return existing;
  const byId = new Map(existing.map((e) => [e.id, e]));
  for (const edge of incoming) {
    byId.set(edge.id, edge);
  }
  return Array.from(byId.values());
}

function countDeckHeatmap(deck: KnowledgeSheetDeck | null): KnowledgeSheetHeatmapSummary | null {
  if (!deck) return null;
  let critical = 0;
  let warning = 0;
  let mastered = 0;
  let unreviewed = 0;
  let hasAny = false;

  for (const page of deck.pages) {
    for (const node of page.nodes) {
      const tier = node.fsrsMetrics?.heatTier;
      if (!tier) continue;
      hasAny = true;
      if (tier === "critical") critical += 1;
      else if (tier === "warning") warning += 1;
      else if (tier === "mastered") mastered += 1;
      else unreviewed += 1;
    }
    for (const grp of page.contrastMatrix?.groups ?? []) {
      for (const row of grp.rows) {
        if (!row.heatTier) continue;
        hasAny = true;
        if (row.heatTier === "critical") critical += 1;
        else if (row.heatTier === "warning") warning += 1;
        else if (row.heatTier === "mastered") mastered += 1;
        else unreviewed += 1;
      }
    }
  }

  return hasAny
    ? {
        critical_nodes: critical,
        warning_nodes: warning,
        mastered_nodes: mastered,
        unreviewed_nodes: unreviewed,
      }
    : null;
}

function buildCriticalCardItems(deck: KnowledgeSheetDeck): StageSheetCardItem[] {
  const items: StageSheetCardItem[] = [];
  const seenNodeIds = new Set<string>();

  for (const page of deck.pages) {
    const fallbackLoc = page.pageSpan?.[0] ?? 0;
    for (const node of page.nodes) {
      if (node.tier === "root" || node.fsrsMetrics?.heatTier !== "critical") continue;
      if (seenNodeIds.has(node.id)) continue;
      seenNodeIds.add(node.id);

      const anchor = node.sourceAnchors?.find(
        (a) => typeof a.locator === "number" && a.locator >= 1,
      );
      const locator = anchor?.locator ?? fallbackLoc;
      const excerpt = anchor?.quote || node.subtitle || node.title;

      if (node.redline?.text) {
        items.push({
          node_id: node.id,
          item_kind: "redline",
          question: `${node.title}: ${node.redline.label || "前提红线"}`,
          correct_answer: node.redline.text,
          explanation: node.formulas?.[0]?.latex || node.subtitle || node.title,
          source_excerpt: excerpt,
          locator,
        });
      } else if (node.formulas?.[0]?.latex) {
        const f = node.formulas[0];
        items.push({
          node_id: node.id,
          item_kind: "formula",
          question: `${node.title}: ${f.label || "核心公式"}`,
          correct_answer: f.latex,
          explanation: node.subtitle || node.title,
          source_excerpt: excerpt,
          locator,
        });
      } else {
        const answer =
          node.slots?.laws?.[0] ||
          node.slots?.features?.[0] ||
          node.slots?.corollaries?.[0] ||
          node.subtitle ||
          node.title;
        items.push({
          node_id: node.id,
          item_kind: "node",
          question: node.title,
          correct_answer: answer,
          explanation: node.subtitle || "",
          source_excerpt: excerpt,
          locator,
        });
      }

      if (items.length >= 30) return items;
    }

    for (const grp of page.contrastMatrix?.groups ?? []) {
      for (const row of grp.rows) {
        if (row.heatTier !== "critical") continue;
        const nid = row.nodeId || row.rowId;
        if (seenNodeIds.has(nid)) continue;
        seenNodeIds.add(nid);
        const firstCell = Object.values(row.cells)[0] || row.itemLabel;
        items.push({
          node_id: nid,
          item_kind: "node",
          question: row.itemLabel,
          correct_answer: firstCell,
          explanation: grp.title,
          source_excerpt: row.itemLabel,
          locator: row.sourceLocator ?? fallbackLoc,
        });
        if (items.length >= 30) return items;
      }
    }
  }

  return items;
}

const ARCHETYPE_OPTIONS: Array<"auto" | ArchetypeId> = [
  "auto",
  "brace_taxonomy",
  "axiom_derivation",
  "contrast_matrix",
  "decision_router",
  "pathway_web",
  "chrono_causal_lane",
];

const SOURCE_ROLE_WEIGHTS: Record<SourceRole, string> = {
  textbook: "1.0",
  slides: "0.8",
  mistakes: "0.75",
  notes: "0.6",
};

function wrapInlineLatex(raw: string): string {
  const trimmed = raw.trim().replace(/\r?\n/g, " ");
  if (!trimmed) return "";
  if (trimmed.startsWith("$") || trimmed.startsWith("\\(") || trimmed.startsWith("\\[")) {
    return trimmed;
  }
  return `$${trimmed}$`;
}

function buildInfographicPrefill(
  deck: KnowledgeSheetDeck,
  activePage: KnowledgeSheetPage | null,
  heatmap: KnowledgeSheetHeatmapSummary | null,
): {
  defaultTitle: string;
  defaultSubjectId: string;
  defaultFormulas: string[];
  defaultTraps: string[];
  defaultMasteryPct: number | null;
} {
  const isOverview =
    activePage &&
    (activePage.pageId === deck.atlasOverviewPageId ||
      activePage.pageId === "pg_atlas_overview" ||
      (Boolean(deck.atlasOverviewPageId) && activePage.pageOrder === 0));
  const scanPages =
    !activePage || isOverview ? deck.pages : [activePage, ...deck.pages.filter((p) => p.pageId !== activePage.pageId)];

  const coreFormulas: string[] = [];
  const secondaryFormulas: string[] = [];
  const seenFormulas = new Set<string>();

  const targetFormulaPages = !activePage || isOverview ? deck.pages : [activePage];
  for (const p of targetFormulaPages) {
    for (const n of p.nodes) {
      for (const f of n.formulas ?? []) {
        const formatted = wrapInlineLatex(f.latex);
        if (!formatted || seenFormulas.has(formatted)) continue;
        seenFormulas.add(formatted);
        if (f.isCoreLaw) coreFormulas.push(formatted);
        else secondaryFormulas.push(formatted);
      }
    }
  }
  const defaultFormulas = [...coreFormulas, ...secondaryFormulas].slice(0, 4);

  const traps: string[] = [];
  const seenTraps = new Set<string>();
  const addTrap = (txt?: string | null) => {
    const clean = (txt ?? "").trim();
    if (!clean || seenTraps.has(clean)) return;
    seenTraps.add(clean);
    traps.push(clean);
  };

  for (const p of targetFormulaPages) {
    for (const n of p.nodes) {
      if (n.redline?.text) addTrap(n.redline.text);
      if (traps.length >= 4) break;
    }
    if (traps.length < 4 && p.contrastMatrix?.groups) {
      for (const grp of p.contrastMatrix.groups) {
        const redCols = grp.columns.filter((c) => c.isRedlineColumn);
        for (const row of grp.rows) {
          for (const col of redCols) {
            addTrap(row.cells[col.key]);
            if (traps.length >= 4) break;
          }
          if (traps.length >= 4) break;
        }
        if (traps.length >= 4) break;
      }
    }
    if (traps.length < 4 && p.footerModule?.kind === "cram_redlines") {
      for (const item of p.footerModule.items) {
        addTrap(item.text);
        if (traps.length >= 4) break;
      }
    }
    if (traps.length >= 4) break;
  }

  // Fallback across all deck pages ONLY when active page is overview and had 0 traps
  if (traps.length === 0 && isOverview) {
    for (const p of scanPages) {
      for (const n of p.nodes) {
        if (n.redline?.text) addTrap(n.redline.text);
        if (traps.length >= 4) break;
      }
      if (traps.length >= 4) break;
    }
  }

  let defaultMasteryPct: number | null = null;
  if (heatmap) {
    const denom =
      (heatmap.mastered_nodes ?? 0) +
      (heatmap.warning_nodes ?? 0) +
      (heatmap.critical_nodes ?? 0);
    if (denom > 0) {
      defaultMasteryPct = Math.round(((heatmap.mastered_nodes ?? 0) / denom) * 100);
    }
  }

  return {
    defaultTitle: activePage?.title || deck.title,
    defaultSubjectId: deck.subjectId,
    defaultFormulas,
    defaultTraps: traps.slice(0, 4),
    defaultMasteryPct,
  };
}

export default function KnowledgeSheetWorkbench({
  materialId,
  materialTitle,
  initialDeck = null,
  initialDeckId,
  currentLocator,
  outline,
  unitCount,
  annotations,
  examDate,
  onJumpToLocator,
  isFullscreen,
  onToggleFullscreen,
  onDeckLoaded,
}: KnowledgeSheetWorkbenchProps) {
  const { t, i18n } = useTranslation();
  const lang = (i18n.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";

  const [heatmapSummary, setHeatmapSummary] = useState<KnowledgeSheetHeatmapSummary | null>(
    () => countDeckHeatmap(initialDeck),
  );
  const [activePageIndex, setActivePageIndex] = useState(0);
  const [zoomLevel, setZoomLevel] = useState<ZoomLevel>("L3");
  const [clozeMode, setClozeMode] = useState<ClozeMode>("none");
  const [revealedClozeIds, setRevealedClozeIds] = useState<Set<string>>(() => new Set());
  const [loading, setLoading] = useState(!initialDeck && Boolean(materialId));
  const [streaming, setStreaming] = useState(false);
  const [streamProgress, setStreamProgress] = useState<{ done: number; total: number } | null>(null);
  const [streamStageLabel, setStreamStageLabel] = useState<string>("");
  const [exportingPdf, setExportingPdf] = useState(false);
  const [statusNotice, setStatusNotice] = useState<string>("");
  const [error, setError] = useState<string>("");

  // Wave 2 states
  const [cramActive, setCramActive] = useState(false);
  const [expandedMasteredIds, setExpandedMasteredIds] = useState<Set<string>>(() => new Set());
  const [stagingBusy, setStagingBusy] = useState(false);
  const [lastStagedResult, setLastStagedResult] = useState<StageSheetCardsResponse | null>(null);
  const [savingOutcome, setSavingOutcome] = useState(false);
  const [lastOutcomeResult, setLastOutcomeResult] = useState<SaveSheetOutcomeResponse | null>(null);
  const [cropTarget, setCropTarget] = useState<{ nodeId: string; locator: number } | null>(null);
  const [expandTarget, setExpandTarget] = useState<{ pageId: string; node: SheetNode } | null>(null);
  const [lastBudgetWarning, setLastBudgetWarning] = useState<SheetBudgetWarning | null>(null);
  const [restoreTargetByOrigId, setRestoreTargetByOrigId] = useState<Record<string, string>>({});

  // Wave 3 states: Atlas jump highlight, Multi-source drawer, Archetype picker, Infographic modal
  const [atlasHighlightedPageId, setAtlasHighlightedPageId] = useState<string | null>(null);
  const highlightTimerRef = useRef<number | null>(null);
  const [multiSourceOpen, setMultiSourceOpen] = useState(false);
  const sourcePanel = useOverlayFocus<HTMLElement>(multiSourceOpen, () => setMultiSourceOpen(false));
  const [availableMaterials, setAvailableMaterials] = useState<MaterialInfo[]>([]);
  const [materialsLoading, setMaterialsLoading] = useState(false);
  const [selectedExtraSources, setSelectedExtraSources] = useState<Record<string, SourceRole>>({});
  const [subject, setSubject] = useState<SubjectId | "">(() => {
    const stored = getStoredKbSubject(materialId);
    return ({ math_general: "h_math", physics_general: "h_phys", chemistry_general: "h_chem",
      biology_general: "h_bio" } as Record<string, SubjectId>)[stored ?? ""] ?? (stored as SubjectId | null) ?? "";
  });
  const [preferredArchetype, setPreferredArchetype] = useState<"auto" | ArchetypeId>("auto");
  const [infographicOpen, setInfographicOpen] = useState(false);

  // Scope selector & partial-deck resume states
  const [deckStatus, setDeckStatus] = useState<"ready" | "partial">("ready");
  const [persistedDeckId, setPersistedDeckId] = useState<string>(() => initialDeck?.deckId ?? "");
  const [pendingBranches, setPendingBranches] = useState<number>(0);
  const [fetchedOutline, setFetchedOutline] = useState<OutlineRow[]>([]);
  const [fetchedUnitCount, setFetchedUnitCount] = useState<number>(0);
  const [outlineLoadedFor, setOutlineLoadedFor] = useState<string>("");
  const [scopeOpen, setScopeOpen] = useState(false);
  const scopePanel = useOverlayFocus<HTMLDivElement>(scopeOpen, () => setScopeOpen(false));
  const [includeFrontMatter, setIncludeFrontMatter] = useState(false);
  const [selectedChapterIds, setSelectedChapterIds] = useState<string[]>([]);
  const [pageRangeStart, setPageRangeStart] = useState<number>(1);
  const [pageRangeEnd, setPageRangeEnd] = useState<number>(() =>
    Math.min(Math.max(1, unitCount ?? 20), 20),
  );
  const scopeTouchedRef = useRef(false);

  const effectiveOutline = useMemo(
    () => (Array.isArray(outline) ? outline : fetchedOutline),
    [outline, fetchedOutline],
  );
  const effectiveUnitCount = useMemo(() => {
    if (typeof unitCount === "number" && Number.isFinite(unitCount) && unitCount > 0) {
      return Math.floor(unitCount);
    }
    if (fetchedUnitCount > 0) return fetchedUnitCount;
    const maxOutlineLoc = effectiveOutline.reduce(
      (acc, row) => Math.max(acc, Number(row?.locator) || 0),
      0,
    );
    return Math.max(1, maxOutlineLoc);
  }, [unitCount, fetchedUnitCount, effectiveOutline]);

  const classifiedOutline = useMemo(
    () => classifyOutlineForScope(effectiveOutline, effectiveUnitCount),
    [effectiveOutline, effectiveUnitCount],
  );
  const bodyChapters = useMemo(
    () => getSelectableChapters(classifiedOutline, false),
    [classifiedOutline],
  );
  const allTopChapters = useMemo(
    () => getSelectableChapters(classifiedOutline, true),
    [classifiedOutline],
  );
  const selectableChapters = useMemo(
    () => getSelectableChapters(classifiedOutline, includeFrontMatter),
    [classifiedOutline, includeFrontMatter],
  );
  const frontMatterCount = useMemo(
    () => allTopChapters.filter((ch) => ch.isFrontMatter).length,
    [allTopChapters],
  );
  const currentChapter = useMemo(
    () => findCurrentBodyChapter(classifiedOutline, currentLocator),
    [classifiedOutline, currentLocator],
  );

  const [scopeMode, setScopeMode] = useState<KnowledgeSheetScopeMode>(() =>
    resolveDefaultScopeMode(
      effectiveUnitCount,
      currentLocator,
      bodyChapters.length,
    ),
  );

  const overrides = useSheetOverrides({
    materialId,
    initialDeck,
    examDate,
    onHeatmapSummary: (sum) => setHeatmapSummary(sum),
    onError: (msg) => setError(msg),
    onNotice: (snapId) =>
      setStatusNotice(
        t("knowledgeSheet.rollbackSuccessNotice", {
          snapshotId: snapId,
          defaultValue: `已回滚至快照 ${snapId}`,
        }),
      ),
  });

  const {
    deck,
    snapshots,
    detachedOverrides,
    canUndo,
    canRedo,
    saving,
    conflict,
    protectedSuggestions,
    syncFromServer,
    updateStreamedBase,
    applyNodePatch,
    undo,
    redo,
    rollbackToSnapshot,
    restoreDetached,
    clearDetached,
    clearAllDetached,
    expandBranch,
    clearConflict,
    adoptProtectedSuggestion,
    dismissProtectedSuggestion,
  } = overrides;

  const stageWrapRef = useRef<HTMLDivElement>(null);
  const anchorRef = useRef<{ nodeId: string; prevTop: number } | null>(null);
  const generation = useRef(0);
  const [retryDeckId, setRetryDeckId] = useState("");
  const streamAbortRef = useRef<AbortController | null>(null);

  const [clozeCounts, setClozeCounts] = useState({ revealed: 0, total: 0 });

  const recomputeClozeCounts = useCallback(() => {
    const wrap = stageWrapRef.current;
    if (!wrap || clozeMode === "none") {
      setClozeCounts({ revealed: 0, total: 0 });
      return;
    }
    const targets = Array.from(wrap.querySelectorAll<HTMLElement>(".ks-cloze-target")).filter(
      (el) => isVisibleUnderZoom(el, zoomLevel, wrap),
    );
    const revealed = targets.filter((el) => el.classList.contains("is-revealed")).length;
    setClozeCounts({ revealed, total: targets.length });
  }, [clozeMode, zoomLevel]);

  useLayoutEffect(() => {
    recomputeClozeCounts();
  }, [recomputeClozeCounts, deck, activePageIndex, zoomLevel, revealedClozeIds, cramActive, expandedMasteredIds]);

  useEffect(() => {
    if (initialDeck) {
      syncFromServer(initialDeck, undefined, { preserveHistory: false });
      setHeatmapSummary(countDeckHeatmap(initialDeck));
      setDeckStatus("ready");
      setPersistedDeckId(initialDeck.deckId);
      setPendingBranches(0);
      setLoading(false);
      return;
    }
    if (!materialId) {
      setPersistedDeckId("");
      setLoading(false);
      return;
    }

    let alive = true;
    const ctrl = new AbortController();
    setLoading(true);
    setError("");
    setDeckStatus("ready");
    setPersistedDeckId("");
    setPendingBranches(0);

    async function loadExisting() {
      try {
        const wsId = activeWorkspaceId();
        let targetDeckId = initialDeckId;
        if (!targetDeckId) {
          const listed = await listMaterialKnowledgeSheets(materialId, {
            signal: ctrl.signal,
            workspaceId: wsId,
          });
          targetDeckId = listed.items?.[0]?.deck_id;
        }
        if (!alive) return;
        if (!targetDeckId) {
          syncFromServer(null, []);
          setDeckStatus("ready");
          setPersistedDeckId("");
          setPendingBranches(0);
          setLoading(false);
          return;
        }
        const res = await getMaterialKnowledgeSheet(materialId, targetDeckId, {
          examDate,
          signal: ctrl.signal,
          workspaceId: wsId,
        });
        if (!alive) return;
        syncFromServer(res.deck, res.snapshots ?? []);
        setHeatmapSummary(res.heatmap_summary ?? countDeckHeatmap(res.deck));
        setDeckStatus(res.status === "partial" ? "partial" : "ready");
        setPersistedDeckId(res.deck.deckId);
        setPendingBranches(0);
        setActivePageIndex(0);
        onDeckLoaded?.(res.deck);
      } catch (err) {
        if (!alive || ctrl.signal.aborted) return;
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (alive) setLoading(false);
      }
    }

    void loadExisting();
    return () => {
      alive = false;
      ctrl.abort();
    };
  }, [initialDeck, initialDeckId, materialId, examDate, onDeckLoaded, syncFromServer]);

  const prevMaterialIdRef = useRef(materialId);

  useEffect(() => {
    setStreaming(false);
    setStreamStageLabel("");
    setRetryDeckId("");
    if (prevMaterialIdRef.current !== materialId) {
      prevMaterialIdRef.current = materialId;
      setScopeOpen(false);
      setFetchedOutline([]);
      setFetchedUnitCount(0);
      setOutlineLoadedFor("");
      setSelectedChapterIds([]);
      setIncludeFrontMatter(false);
      scopeTouchedRef.current = false;
    }
    return () => {
      generation.current++;
      streamAbortRef.current?.abort();
      if (highlightTimerRef.current !== null) {
        window.clearTimeout(highlightTimerRef.current);
      }
    };
  }, [materialId, initialDeckId]);

  // Hydrate TOC outline & page count lazily (never fires extra GET on mount when initialDeck is supplied)
  useEffect(() => {
    if (Array.isArray(outline) || !materialId) return;
    if (initialDeck && !scopeOpen) return;
    if (outlineLoadedFor === materialId) return;

    let alive = true;
    void getMaterial(materialId)
      .then((detail) => {
        if (!alive || !detail || typeof detail !== "object") return;
        setOutlineLoadedFor(materialId);
        if (Array.isArray(detail.outline)) {
          setFetchedOutline(detail.outline);
        }
        if (typeof detail.unit_count === "number" && detail.unit_count > 0) {
          setFetchedUnitCount(Math.floor(detail.unit_count));
        }
      })
      .catch(() => {
        if (alive) setOutlineLoadedFor(materialId);
      });

    return () => {
      alive = false;
    };
  }, [outline, materialId, initialDeck, scopeOpen, outlineLoadedFor]);

  useEffect(() => {
    if (scopeTouchedRef.current) return;
    setScopeMode(
      resolveDefaultScopeMode(
        effectiveUnitCount,
        currentLocator,
        bodyChapters.length,
      ),
    );
    if (currentChapter) {
      setSelectedChapterIds([currentChapter.nodeId]);
      setPageRangeStart(currentChapter.locator);
      setPageRangeEnd(currentChapter.endLocator);
    } else if (bodyChapters.length > 0) {
      setSelectedChapterIds([bodyChapters[0].nodeId]);
      setPageRangeStart(bodyChapters[0].locator);
      setPageRangeEnd(bodyChapters[0].endLocator);
    } else {
      setPageRangeStart(1);
      setPageRangeEnd(Math.min(effectiveUnitCount, 20));
    }
  }, [effectiveUnitCount, currentLocator, bodyChapters, currentChapter]);

  const handleToggleMultiSourceDrawer = useCallback(async () => {
    const nextOpen = !multiSourceOpen;
    setMultiSourceOpen(nextOpen);
    if (nextOpen && availableMaterials.length === 0 && !materialsLoading) {
      setMaterialsLoading(true);
      try {
        const list = await listMaterials();
        setAvailableMaterials(
          (list ?? []).filter((m) => m.material_id !== materialId),
        );
      } catch {
        // Keep drawer usable for archetype selection even if materials list fails
      } finally {
        setMaterialsLoading(false);
      }
    }
  }, [multiSourceOpen, availableMaterials.length, materialsLoading, materialId]);

  const loadFinalDraft = useCallback(async (id: string, task: number, ctrl: AbortController) => {
    const active = () => generation.current === task && !ctrl.signal.aborted;
    try {
      const res = await getMaterialKnowledgeSheet(materialId, id, {
        examDate, workspaceId: activeWorkspaceId(), signal: ctrl.signal,
      });
      if (!active()) return;
      if (!res.deck || res.deck.deckId !== id) throw new Error("Invalid draft");
      syncFromServer(res.deck, res.snapshots ?? []);
      setRetryDeckId("");
      setPersistedDeckId(res.deck.deckId);
      setHeatmapSummary(res.heatmap_summary ?? countDeckHeatmap(res.deck));
      const isPartial = res.status === "partial";
      setDeckStatus(isPartial ? "partial" : "ready");
      if (!isPartial) {
        setPendingBranches(0);
        setError("");
      }
      onDeckLoaded?.(res.deck);
    } catch {
      if (!active()) return;
      setRetryDeckId(id);
      setError(t("knowledgeSheet.fetchFailed", { defaultValue: "生成已结束，但未能读取最终稿。" }));
    }
  }, [materialId, examDate, syncFromServer, onDeckLoaded, t]);

  const retryFinalDraft = async () => {
    if (!retryDeckId || streaming) return;
    const ctrl = new AbortController();
    streamAbortRef.current?.abort();
    streamAbortRef.current = ctrl;
    const task = ++generation.current;
    setStreaming(true);
    setError("");
    try {
      await loadFinalDraft(retryDeckId, task, ctrl);
    } finally {
      if (generation.current === task) setStreaming(false);
    }
  };

  const handleScopeModeChange = useCallback(
    (nextMode: KnowledgeSheetScopeMode) => {
      scopeTouchedRef.current = true;
      setScopeMode(nextMode);
      if (nextMode === "chapters" && selectedChapterIds.length === 0) {
        const firstId = currentChapter?.nodeId ?? selectableChapters[0]?.nodeId;
        if (firstId) setSelectedChapterIds([firstId]);
      }
    },
    [selectedChapterIds.length, currentChapter, selectableChapters],
  );

  const handleToggleChapter = useCallback((nodeId: string) => {
    scopeTouchedRef.current = true;
    setSelectedChapterIds((prev) =>
      prev.includes(nodeId) ? prev.filter((id) => id !== nodeId) : [...prev, nodeId],
    );
  }, []);

  const handleIncludeFrontMatterChange = useCallback(
    (checked: boolean) => {
      scopeTouchedRef.current = true;
      setIncludeFrontMatter(checked);
      if (!checked) {
        const fmIds = new Set(
          classifiedOutline.filter((ch) => ch.isFrontMatter).map((ch) => ch.nodeId),
        );
        setSelectedChapterIds((prev) => prev.filter((id) => !fmIds.has(id)));
      }
    },
    [classifiedOutline],
  );

  const buildScopePayload = useCallback((): {
    scope?: KnowledgeSheetScope;
    currentLocatorPayload?: number;
  } => {
    const validLocator =
      typeof currentLocator === "number" &&
      Number.isFinite(currentLocator) &&
      currentLocator >= 1
        ? Math.floor(currentLocator)
        : undefined;

    const hasKnownMetadata =
      effectiveOutline.length > 0 ||
      (typeof unitCount === "number" && unitCount > 0) ||
      fetchedUnitCount > 0;

    if (
      !scopeTouchedRef.current &&
      scopeMode === "full" &&
      !includeFrontMatter &&
      !hasKnownMetadata
    ) {
      return {
        scope: subject ? { subject_id: subject } : undefined,
        currentLocatorPayload: validLocator,
      };
    }

    const base: KnowledgeSheetScope = {
      mode: scopeMode,
      ...(subject ? { subject_id: subject } : {}),
    };

    if (scopeMode === "current_chapter") {
      base.include_front_matter = false;
      if (validLocator !== undefined) {
        base.current_locator = validLocator;
      } else if (currentChapter) {
        base.current_locator = currentChapter.locator;
      }
    } else if (scopeMode === "chapters") {
      base.toc_node_ids = selectedChapterIds;
      base.include_front_matter = includeFrontMatter;
    } else if (scopeMode === "pages") {
      const start = Math.max(1, Math.min(pageRangeStart, pageRangeEnd));
      const end = Math.max(start, Math.max(pageRangeStart, pageRangeEnd));
      base.page_range = [start, end];
      base.include_front_matter = true;
    } else {
      base.include_front_matter = includeFrontMatter;
    }

    return {
      scope: base,
      currentLocatorPayload: validLocator,
    };
  }, [
    currentLocator,
    effectiveOutline.length,
    unitCount,
    fetchedUnitCount,
    scopeMode,
    includeFrontMatter,
    subject,
    currentChapter,
    selectedChapterIds,
    pageRangeStart,
    pageRangeEnd,
  ]);

  const handleGenerateStream = useCallback(
    async (
      optionsOrForceRebuild:
        | boolean
        | {
            forceRebuild?: boolean;
            resumePartial?: boolean;
            rebuildDeckId?: string | null;
          } = false,
    ) => {
      if (!materialId || streaming) return;
      const forceRebuild =
        typeof optionsOrForceRebuild === "boolean"
          ? optionsOrForceRebuild
          : Boolean(optionsOrForceRebuild.forceRebuild);
      const resumePartial =
        typeof optionsOrForceRebuild === "object" &&
        Boolean(optionsOrForceRebuild.resumePartial);
      const explicitRebuildDeckId =
        typeof optionsOrForceRebuild === "object" &&
        "rebuildDeckId" in optionsOrForceRebuild
          ? optionsOrForceRebuild.rebuildDeckId ?? null
          : (forceRebuild || resumePartial) && (persistedDeckId || retryDeckId)
            ? (persistedDeckId || retryDeckId)
            : null;

      streamAbortRef.current?.abort();
      const ctrl = new AbortController();
      streamAbortRef.current = ctrl;

      const task = ++generation.current;
      const active = () => task === generation.current && !ctrl.signal.aborted;
      setRetryDeckId("");
      setStreaming(true);
      setError("");
      setStatusNotice("");
      setStreamProgress(null);
      setStreamStageLabel(
        resumePartial
          ? t("knowledgeSheet.streamingResuming", {
              defaultValue: "正在续补未完成分支…",
            })
          : t("knowledgeSheet.streamingSkeleton", { defaultValue: "正在构建骨架…" }),
      );

      const wsId = activeWorkspaceId();
      let latestDeckId = explicitRebuildDeckId || deck?.deckId || "";
      const hasExistingPages = Boolean(deck?.pages?.length);

      const extraSourcesPayload: ExtraSheetSource[] = Object.entries(selectedExtraSources).map(
        ([mid, role]) => ({
          material_id: mid,
          role,
        }),
      );

      const { scope: scopePayload, currentLocatorPayload } = buildScopePayload();

      try {
        await streamKnowledgeSheet(
          materialId,
          {
            language: lang,
            exam_date: examDate ?? null,
            force_rebuild: resumePartial ? false : forceRebuild,
            resume_partial: resumePartial ? true : undefined,
            rebuild_deck_id: explicitRebuildDeckId,
            aspect_target: "a4_landscape",
            preferred_archetype: preferredArchetype,
            scope: resumePartial ? undefined : scopePayload,
            current_locator: currentLocatorPayload,
            extra_sources: extraSourcesPayload.length > 0 ? extraSourcesPayload : undefined,
            enable_figures: true,
          },
          {
            onSkeleton: (skel) => {
              if (!active()) return;
              latestDeckId = skel.deck_id;
              setStreamStageLabel(
                resumePartial
                  ? t("knowledgeSheet.streamingResuming", {
                      defaultValue: "正在续补未完成分支…",
                    })
                  : t("knowledgeSheet.streamingPlanning", {
                      defaultValue: "骨架已就绪，正在规划分页…",
                    }),
              );
              if (skel.fsrs_heatmap) setHeatmapSummary(skel.fsrs_heatmap);
              if (resumePartial && hasExistingPages) {
                return;
              }
              if (!resumePartial && skel.deck_id !== persistedDeckId) {
                setPersistedDeckId("");
              }
              setDeckStatus("ready");
              setPendingBranches(0);
              syncFromServer(
                {
                  schemaVersion: "1.0.0",
                  deckId: skel.deck_id,
                  title: materialTitle || skel.pages[0]?.title || "",
                  subjectId: "general",
                  language: lang,
                  aiBaseRev: skel.revision,
                  sources: [{ materialId, role: "textbook", title: materialTitle }],
                  pages: skel.pages,
                  userOverrides: { version: 1, nodes: {} },
                },
                [],
              );
              setActivePageIndex(0);
            },
            onStage: (stageEvt) => {
              if (!active()) return;
              if (stageEvt.label) {
                setStreamStageLabel(stageEvt.label);
              }
              if (
                typeof stageEvt.done_branches === "number" &&
                typeof stageEvt.total_branches === "number" &&
                stageEvt.total_branches > 0
              ) {
                setStreamProgress({
                  done: stageEvt.done_branches,
                  total: stageEvt.total_branches,
                });
              }
            },
            onBudgetPlan: (plan) => {
              if (!active()) return;
              const plannedBranches = plan.pages.reduce(
                (acc, bp) => acc + (Array.isArray(bp.branch_plan) ? bp.branch_plan.length : 0),
                0,
              );
              if (plannedBranches > 0) {
                setStreamProgress({ done: 0, total: plannedBranches });
              }
              setStreamStageLabel(
                t("knowledgeSheet.streamingPlanned", {
                  pages: plan.pages.length,
                  defaultValue: `已规划 ${plan.pages.length} 页，正在生成内容…`,
                }),
              );
              updateStreamedBase((prev) => {
                if (!prev) return prev;
                const byId = new Map(prev.pages.map((p) => [p.pageId, p]));
                const updatedPages: KnowledgeSheetPage[] = plan.pages.map((bp, idx) => {
                  const existing = byId.get(bp.page_id);
                  if (existing) {
                    return {
                      ...existing,
                      title: bp.title || existing.title,
                      primaryArchetype: bp.primaryArchetype || existing.primaryArchetype,
                      pageSpan: bp.page_span ?? existing.pageSpan,
                    };
                  }
                  return {
                    pageId: bp.page_id,
                    pageOrder: idx,
                    title: bp.title,
                    primaryArchetype: bp.primaryArchetype,
                    aspectTarget: "a4_landscape",
                    pageSpan: bp.page_span,
                    nodes: [
                      {
                        id: bp.root_id || `skel_${bp.page_id}`,
                        parentId: null,
                        orderIndex: 0,
                        tier: "root",
                        zoomLevel: "L1",
                        title: bp.title,
                      },
                    ],
                    edges: [],
                  };
                });
                return { ...prev, pages: updatedPages };
              });
            },
            onBranchDelta: (delta) => {
              if (!active()) return;
              setStreamProgress(delta.progress);
              if (delta.progress && delta.progress.total > 0 && delta.progress.done > 0) {
                setStreamStageLabel(
                  t("knowledgeSheet.streamingProgress", {
                    done: delta.progress.done,
                    total: delta.progress.total,
                    defaultValue: `生成中 (${delta.progress.done}/${delta.progress.total})…`,
                  }),
                );
              }
              updateStreamedBase((prev) => {
                if (!prev) return prev;
                const pages = prev.pages.map((page) => {
                  if (page.pageId !== delta.page_id) return page;
                  const mergedNodes = mergeBranchNodes(page.nodes, delta.nodes);
                  const mergedEdges = mergeBranchEdges(page.edges, delta.edges);
                  return {
                    ...page,
                    nodes: mergedNodes,
                    edges: mergedEdges,
                  };
                });
                return { ...prev, pages };
              });
            },
            onFigureCandidates: (figEvt) => {
              if (!active()) return;
              updateStreamedBase((prev) => {
                if (!prev) return prev;
                const byNode = new Map(
                  figEvt.attachments.map((a) => [a.node_id, a.figureCrop]),
                );
                const pages = prev.pages.map((page) => {
                  if (page.pageId !== figEvt.page_id) return page;
                  return {
                    ...page,
                    nodes: page.nodes.map((node) => {
                      const fig = byNode.get(node.id);
                      return fig ? { ...node, figureCrop: fig } : node;
                    }),
                  };
                });
                return { ...prev, pages };
              });
            },
            onVerificationReport: report => {
              if (!active()) return;
              // Record pending count for informational display only; never mark deckStatus="partial"
              // until the backend confirms persistence via onError(partial_deck_saved=true) or GET.
              const pendingCount =
                typeof report.pending_branches === "number"
                  ? report.pending_branches
                  : typeof report.empty_branches === "number"
                    ? report.empty_branches
                    : 0;
              if (pendingCount > 0) {
                setPendingBranches(pendingCount);
              }
              setStreamStageLabel(
                t("knowledgeSheet.streamingVerifying", {
                  defaultValue: "正在读取最终稿…",
                }),
              );
              setStatusNotice(t("knowledgeSheet.verificationResults", {
                formulas: report.sympy_verified_count ?? 0,
                sources: report.downgraded_anchors ?? 0,
                empty: report.empty_branches ?? 0,
                defaultValue: "验算 {{formulas}} 条，未匹配原文 {{sources}} 处，空分支 {{empty}} 个",
              }));
            },
            onDone: async doneEvt => {
              if (!active()) return;
              const finalId = doneEvt.deck_id || latestDeckId;
              if (finalId) setPersistedDeckId(finalId);
              await loadFinalDraft(finalId, task, ctrl);
            },
            onError: errEvt => {
              if (!active()) return;
              setError(
                errEvt.message?.trim() ||
                  t("knowledgeSheet.streamFailedFallback", {
                    defaultValue: "知识挂图生成中断，请稍后重试。",
                  }),
              );
              const savedId = errEvt.deck_id || latestDeckId;
              const isSavedPartial = Boolean(errEvt.partial_deck_saved && savedId);
              if (isSavedPartial) {
                setPersistedDeckId(savedId);
                setDeckStatus("partial");
                if (typeof errEvt.pending_branches === "number" && errEvt.pending_branches > 0) {
                  setPendingBranches(errEvt.pending_branches);
                }
                setRetryDeckId(savedId);
                void loadFinalDraft(savedId, task, ctrl);
              } else {
                // Unsaved failure (partial_deck_saved === false): never expose a stale resume button
                // carrying an unpersisted deck_id that would 404 on click.
                setDeckStatus("ready");
                setPendingBranches(0);
                setRetryDeckId("");
              }
            },
          },
          { signal: ctrl.signal, workspaceId: wsId },
        );
      } catch (err) {
        if (active()) {
          setError(err instanceof Error ? err.message : String(err));
        }
      } finally {
        if (active()) {
          setStreaming(false);
          setStreamProgress(null);
          setStreamStageLabel("");
        }
      }
    },
    [
      materialId,
      materialTitle,
      streaming,
      deck?.deckId,
      deck?.pages?.length,
      persistedDeckId,
      retryDeckId,
      lang,
      examDate,
      preferredArchetype,
      buildScopePayload,
      loadFinalDraft,
      t,
      selectedExtraSources,
      syncFromServer,
      updateStreamedBase,
    ],
  );

  const handleSelectZoom = useCallback((nextZoom: ZoomLevel) => {
    const scroller = stageWrapRef.current;
    if (scroller) {
      const vpCenter = scroller.getBoundingClientRect().top + scroller.clientHeight / 2;
      const nodes = Array.from(scroller.querySelectorAll<HTMLElement>("[data-node-id]"));
      let bestId: string | null = null;
      let bestTop = 0;
      let bestDist = Infinity;
      for (const el of nodes) {
        const rect = el.getBoundingClientRect();
        if (rect.height <= 0) continue;
        const dist = Math.abs(rect.top + rect.height / 2 - vpCenter);
        if (dist >= bestDist) continue;
        let candidate: HTMLElement | null = el;
        while (candidate && !isVisibleUnderZoom(candidate, nextZoom, scroller)) {
          candidate = candidate.parentElement?.closest<HTMLElement>("[data-node-id]") ?? null;
        }
        if (candidate && candidate.dataset.nodeId) {
          const candRect = candidate === el ? rect : candidate.getBoundingClientRect();
          if (candRect.height > 0) {
            bestDist = dist;
            bestId = candidate.dataset.nodeId;
            bestTop = candRect.top;
          }
        }
      }
      anchorRef.current = bestId ? { nodeId: bestId, prevTop: bestTop } : null;
    }
    setZoomLevel(nextZoom);
  }, []);

  useLayoutEffect(() => {
    const anchor = anchorRef.current;
    const scroller = stageWrapRef.current;
    if (!anchor || !scroller) return;
    anchorRef.current = null;
    const target = scroller.querySelector<HTMLElement>(
      `[data-node-id="${escapeSelectorAttr(anchor.nodeId)}"]`,
    );
    if (target) {
      const rect = target.getBoundingClientRect();
      if (rect.height > 0) {
        scroller.scrollTop += rect.top - anchor.prevTop;
      }
    }
  }, [zoomLevel]);

  const handleToggleCloze = useCallback((id: string) => {
    setRevealedClozeIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }, []);

  const handleResetCloze = useCallback(() => {
    setRevealedClozeIds(new Set());
  }, []);

  const handleRevealAllCloze = useCallback(() => {
    const wrap = stageWrapRef.current;
    if (!wrap) return;
    const ids = new Set<string>();
    wrap.querySelectorAll<HTMLElement>(".ks-cloze-target").forEach((el) => {
      if (isVisibleUnderZoom(el, zoomLevel, wrap) && el.dataset.clozeId) {
        ids.add(el.dataset.clozeId);
      }
    });
    setRevealedClozeIds(ids);
  }, [zoomLevel]);

  const handleToggleMasteredNode = useCallback((nodeId: string) => {
    setExpandedMasteredIds((prev) => {
      const next = new Set(prev);
      if (next.has(nodeId)) next.delete(nodeId);
      else next.add(nodeId);
      return next;
    });
  }, []);

  const handleInlineEdit = useCallback(
    (nodeId: string, patch: Partial<NodePatch>) => {
      void applyNodePatch(nodeId, patch, "inline_edit");
    },
    [applyNodePatch],
  );

  const handleSelectFigure = useCallback(
    (nodeId: string, fig: FigureCropRef) => {
      void applyNodePatch(nodeId, { figureOverride: fig }, "figure_attach");
    },
    [applyNodePatch],
  );

  const handlePinMistake = useCallback(
    (nodeId: string, pinnedIds: number[]) => {
      void applyNodePatch(nodeId, { pinnedMistakeIds: pinnedIds }, "pin_mistake");
    },
    [applyNodePatch],
  );

  const handleStageCriticalCards = useCallback(async () => {
    if (!deck || !materialId || stagingBusy) return;
    const items = buildCriticalCardItems(deck);
    if (items.length === 0) return;
    setStagingBusy(true);
    setError("");
    try {
      const res = await stageKnowledgeSheetCards(materialId, deck.deckId, {
        items,
        language: lang,
      });
      setLastStagedResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setStagingBusy(false);
    }
  }, [deck, materialId, stagingBusy, lang]);

  const handleSaveToOutcomes = useCallback(async () => {
    if (!deck || !materialId || savingOutcome) return;
    setSavingOutcome(true);
    setError("");
    try {
      const res = await saveKnowledgeSheetOutcome(materialId, deck.deckId, {
        title: deck.title,
        include_clozes: true,
      });
      setLastOutcomeResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSavingOutcome(false);
    }
  }, [deck, materialId, savingOutcome]);

  const handleReloadLatest = useCallback(async () => {
    if (!deck || !materialId) return;
    try {
      const res = await getMaterialKnowledgeSheet(materialId, deck.deckId, {
        examDate,
        workspaceId: activeWorkspaceId(),
      });
      syncFromServer(res.deck, res.snapshots ?? []);
      setPersistedDeckId(res.deck.deckId);
      setHeatmapSummary(res.heatmap_summary ?? countDeckHeatmap(res.deck));
      const isPartial = res.status === "partial";
      setDeckStatus(isPartial ? "partial" : "ready");
      if (!isPartial) setPendingBranches(0);
      clearConflict();
      setLastBudgetWarning(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [deck, materialId, examDate, syncFromServer, clearConflict]);

  const pages = useMemo(() => deck?.pages ?? [], [deck?.pages]);
  const safePageIndex =
    pages.length > 0 ? Math.min(activePageIndex, pages.length - 1) : 0;
  const activePage = pages[safePageIndex] ?? null;
  const knownPageIds = useMemo(() => new Set(pages.map((p) => p.pageId)), [pages]);

  useLayoutEffect(() => {
    const wrap = stageWrapRef.current;
    if (!wrap) return;
    anchorRef.current = null;
    wrap.scrollTop = 0;
    const frame = requestAnimationFrame(() => { wrap.scrollTop = 0; });
    return () => cancelAnimationFrame(frame);
  }, [activePage?.pageId, deck?.deckId]);

  const handleJumpToPage = useCallback(
    (targetPageId: string) => {
      const idx = pages.findIndex((p) => p.pageId === targetPageId);
      if (idx < 0) return;
      setActivePageIndex(idx);
      setAtlasHighlightedPageId(targetPageId);
      if (highlightTimerRef.current !== null) {
        window.clearTimeout(highlightTimerRef.current);
      }
      highlightTimerRef.current = window.setTimeout(() => {
        setAtlasHighlightedPageId(null);
      }, 1500);
    },
    [pages],
  );

  const nonRootNodes = useMemo(() => {
    const out: Array<{ id: string; title: string }> = [];
    for (const p of pages) {
      for (const n of p.nodes) {
        if (n.tier !== "root") {
          out.push({ id: n.id, title: n.title });
        }
      }
    }
    return out;
  }, [pages]);

  const handleExportPdf = useCallback(async () => {
    if (!deck || exportingPdf) return;
    const wsId = activeWorkspaceId();
    const expandedList = Array.from(expandedMasteredIds).slice(0, 64);
    const exportPageSize: "A4" | "A3" = pages.some((p) => p.aspectTarget === "a3_poster")
      ? "A3"
      : "A4";

    if (hasDesktopSheetPdfExporter()) {
      setExportingPdf(true);
      setStatusNotice("");
      try {
        const res = await exportKnowledgeSheetPdfViaDesktop({
          deckId: deck.deckId,
          materialId,
          workspaceId: wsId,
          pageIds: pages.map((p) => p.pageId),
          pageSize: exportPageSize,
          landscape: true,
          zoomLevel,
          clozeMode,
          cram: cramActive,
          expandedIds: expandedList,
          suggestedFilename: deck.title,
        });
        if (res?.ok && !res.canceled) {
          setStatusNotice(
            t("knowledgeSheet.exportPdfSuccess", {
              defaultValue: "已导出矢量 PDF",
            }),
          );
        } else if (res && !res.ok && res.error) {
          setError(
            String(res.error).replace(/^Error invoking remote method '[^']+':\s*(?:Error:\s*)?/i, ""),
          );
        }
      } catch (err) {
        const raw = err instanceof Error ? err.message : String(err);
        setError(raw.replace(/^Error invoking remote method '[^']+':\s*(?:Error:\s*)?/i, ""));
      } finally {
        setExportingPdf(false);
      }
      return;
    }

    const params = new URLSearchParams({
      materialId,
      zoom: zoomLevel,
      cloze: clozeMode,
      paper: exportPageSize,
      landscape: "1",
    });
    if (cramActive) {
      params.set("cram", "1");
    }
    if (expandedList.length > 0) {
      params.set("expanded", expandedList.join(","));
    }
    const printUrl = scopedUrl(
      `/sheet-print/${encodeURIComponent(deck.deckId)}?${params.toString()}`,
      wsId,
    );
    const opened = typeof window !== "undefined" ? window.open(printUrl, "_blank", "noopener") : null;
    if (!opened && typeof window !== "undefined" && typeof window.print === "function") {
      window.print();
    }
  }, [deck, exportingPdf, materialId, pages, zoomLevel, clozeMode, cramActive, expandedMasteredIds, t]);

  const effectiveHeatmap = useMemo(
    () => heatmapSummary ?? countDeckHeatmap(deck),
    [heatmapSummary, deck],
  );

  const cramStats = useMemo(
    () => (deck ? computeCramStats(deck, effectiveHeatmap) : { criticalCount: 0, masteredIds: [] }),
    [deck, effectiveHeatmap],
  );
  const cramCollapsedCount = cramActive
    ? cramStats.masteredIds.filter((id) => !expandedMasteredIds.has(id)).length
    : 0;

  const infographicPrefill = useMemo(
    () => (deck ? buildInfographicPrefill(deck, activePage, effectiveHeatmap) : null),
    [deck, activePage, effectiveHeatmap],
  );

  const archetypeOptionLabel = (arch: "auto" | ArchetypeId): string => {
    switch (arch) {
      case "auto":
        return t("knowledgeSheet.archetypeAuto", { defaultValue: "智能识别原型" });
      case "brace_taxonomy":
        return t("knowledgeSheet.archetypeBrace", { defaultValue: "弹性大括号全景" });
      case "axiom_derivation":
        return t("knowledgeSheet.archetypeAxiom", { defaultValue: "双向推导体系" });
      case "contrast_matrix":
        return t("knowledgeSheet.archetypeMatrix", { defaultValue: "易混对照矩阵" });
      case "decision_router":
        return t("knowledgeSheet.archetypeDecision", { defaultValue: "审题决策路由" });
      case "pathway_web":
        return t("knowledgeSheet.archetypePathway", { defaultValue: "转化路径网" });
      case "chrono_causal_lane":
        return t("knowledgeSheet.archetypeChrono", { defaultValue: "时空因果泳道" });
    }
  };

  const availableCloze = useMemo(
    () =>
      countAvailableClozeTargets(
        activePage,
        zoomLevel,
        cramActive,
        expandedMasteredIds,
        deck?.userOverrides,
      ),
    [activePage, zoomLevel, cramActive, expandedMasteredIds, deck?.userOverrides],
  );
  // Gate status badge and reset/reveal buttons strictly on live rendered DOM targets so "0 / 0" can never appear
  const hasLiveClozeTargets = clozeCounts.total > 0;

  const resumeTargetDeckId = deckStatus === "partial" ? (persistedDeckId || retryDeckId) : "";
  const canResumePartial = Boolean(
    materialId && deckStatus === "partial" && resumeTargetDeckId,
  );

  const scopeButtonLabel = useMemo(() => {
    if (scopeMode === "current_chapter") {
      return t("knowledgeSheet.scopeBtnCurrentChapter", {
        defaultValue: "范围：当前章",
      });
    }
    if (scopeMode === "chapters") {
      return t("knowledgeSheet.scopeBtnChapters", {
        count: selectedChapterIds.length,
        defaultValue: `范围：已选 ${selectedChapterIds.length} 章`,
      });
    }
    if (scopeMode === "pages") {
      const start = Math.max(1, Math.min(pageRangeStart, pageRangeEnd));
      const end = Math.max(start, Math.max(pageRangeStart, pageRangeEnd));
      return t("knowledgeSheet.scopeBtnPages", {
        start,
        end,
        defaultValue: `范围：p.${start}–${end}`,
      });
    }
    return includeFrontMatter
      ? t("knowledgeSheet.scopeBtnFullAll", { defaultValue: "范围：全书含前言" })
      : t("knowledgeSheet.scopeBtnFullBody", { defaultValue: "范围：全书正文" });
  }, [
    scopeMode,
    selectedChapterIds.length,
    pageRangeStart,
    pageRangeEnd,
    includeFrontMatter,
    t,
  ]);

  const roleOptionLabel = (role: SourceRole): string => {
    switch (role) {
      case "textbook":
        return t("knowledgeSheet.sourceRoleTextbook", { defaultValue: "教材" });
      case "slides":
        return t("knowledgeSheet.sourceRoleSlides", { defaultValue: "课件 PPT" });
      case "mistakes":
        return t("knowledgeSheet.sourceRoleMistakes", { defaultValue: "错题" });
      case "notes":
        return t("knowledgeSheet.sourceRoleNotes", { defaultValue: "笔记" });
    }
  };

  return (
    <div
      className={`ks-workbench${isFullscreen ? " is-fullscreen" : ""}`}
      data-testid="knowledge-sheet-workbench"
      data-fullscreen={isFullscreen ? "true" : undefined}
    >
      <div
        className="ks-toolbar"
        role="toolbar"
        aria-label={t("knowledgeSheet.toolbarAria", {
          defaultValue: "全景知识挂图控制台",
        })}
      >
        <div className="ks-controls">
          <div
            className="ks-seg-group"
            role="group"
            aria-label={t("knowledgeSheet.zoomAria", {
              defaultValue: "三级语义缩放",
            })}
          >
            {(["L1", "L2", "L3"] as const).map((lvl) => (
              <button
                key={lvl}
                type="button"
                data-testid={`ks-zoom-${lvl}`}
                className="ks-seg-btn"
                aria-pressed={zoomLevel === lvl}
                onClick={() => handleSelectZoom(lvl)}
              >
                {lvl === "L1"
                  ? t("knowledgeSheet.level1", { defaultValue: "骨架" })
                  : lvl === "L2"
                    ? t("knowledgeSheet.level2", { defaultValue: "复习" })
                    : t("knowledgeSheet.level3", { defaultValue: "完整" })}
              </button>
            ))}
          </div>

          <select
            data-testid="ks-cloze-select"
            className={`ks-select ${clozeMode !== "none" ? "is-active" : ""}`}
            aria-label={t("knowledgeSheet.clozeSelectAria", {
              defaultValue: "一键挖空自测模式",
            })}
            title={
              deck && availableCloze.all === 0
                ? t("knowledgeSheet.clozeEmptyNotice", {
                    defaultValue: "当前页暂无可挖空条目（公式或前提红线），已保留完整原文展示。",
                  })
                : undefined
            }
            value={clozeMode}
            onChange={(e) => {
              const nextMode = e.target.value as ClozeMode;
              if (nextMode !== "none") {
                const countForNext =
                  nextMode === "formulas"
                    ? availableCloze.formulas
                    : nextMode === "redlines"
                      ? availableCloze.redlines
                      : availableCloze.all;
                if (countForNext === 0) {
                  setClozeMode("none");
                  setRevealedClozeIds(new Set());
                  setStatusNotice(
                    t("knowledgeSheet.clozeEmptyNotice", {
                      defaultValue: "当前页暂无可挖空条目（公式或前提红线），已保留完整原文展示。",
                    }),
                  );
                  return;
                }
              }
              setClozeMode(nextMode);
              setRevealedClozeIds(new Set());
            }}
          >
            <option value="none">
              {t("knowledgeSheet.clozeNone", { defaultValue: "挖空自测：关闭" })}
            </option>
            <option value="formulas" disabled={Boolean(deck && availableCloze.formulas === 0)}>
              {t("knowledgeSheet.clozeFormulas", { defaultValue: "挖空：遮核心公式" })}
            </option>
            <option value="redlines" disabled={Boolean(deck && availableCloze.redlines === 0)}>
              {t("knowledgeSheet.clozeRedlines", { defaultValue: "挖空：遮前提/判据" })}
            </option>
            <option value="all" disabled={Boolean(deck && availableCloze.all === 0)}>
              {t("knowledgeSheet.clozeAll", { defaultValue: "挖空：全自测模式" })}
            </option>
          </select>

          {effectiveHeatmap ? (
            <div
              className="ks-heatmap-pill"
              data-testid="ks-fsrs-summary-chip"
              title={t("knowledgeSheet.fsrsSummaryTitle", {
                defaultValue: "基于当前学习记录的记忆掌握度分布",
              })}
            >
              <span className="ks-dot ks-dot-critical" aria-hidden="true" />
              <span>
                {t("knowledgeSheet.fsrsSummaryBadge", {
                  critical: effectiveHeatmap.critical_nodes,
                  warning: effectiveHeatmap.warning_nodes,
                  mastered: effectiveHeatmap.mastered_nodes,
                  defaultValue: `高危 ${effectiveHeatmap.critical_nodes} · 巩固 ${effectiveHeatmap.warning_nodes} · 稳固 ${effectiveHeatmap.mastered_nodes}`,
                })}
              </span>
            </div>
          ) : null}
        </div>

        <div className="ks-controls">
          {deck ? (
            <div className="ks-seg-group">
              <Tooltip
                label={t("knowledgeSheet.undoTooltip", { defaultValue: "撤销上一次编辑" })}
              >
                <button
                  type="button"
                  className="ks-seg-btn"
                  data-testid="ks-undo-btn"
                  disabled={!canUndo || saving}
                  aria-label={t("knowledgeSheet.undoTooltip", { defaultValue: "撤销上一次编辑" })}
                  onClick={() => void undo()}
                >
                  <Undo2 size={13} aria-hidden="true" />
                  <span>{t("knowledgeSheet.undoLabel", { defaultValue: "撤销" })}</span>
                </button>
              </Tooltip>
              <Tooltip
                label={t("knowledgeSheet.redoTooltip", { defaultValue: "重做编辑" })}
              >
                <button
                  type="button"
                  className="ks-seg-btn"
                  data-testid="ks-redo-btn"
                  disabled={!canRedo || saving}
                  aria-label={t("knowledgeSheet.redoTooltip", { defaultValue: "重做编辑" })}
                  onClick={() => void redo()}
                >
                  <Redo2 size={13} aria-hidden="true" />
                  <span>{t("knowledgeSheet.redoLabel", { defaultValue: "重做" })}</span>
                </button>
              </Tooltip>
            </div>
          ) : null}

          {deck && snapshots.length > 0 ? (
            <div className="ks-snapshot-wrap">
              <History size={13} aria-hidden="true" />
              <select
                className="ks-select"
                data-testid="ks-snapshot-select"
                aria-label={t("knowledgeSheet.snapshotSelectAria", {
                  defaultValue: "从 10 槽快照回滚",
                })}
                value=""
                disabled={saving}
                onChange={(e) => {
                  const sid = e.target.value;
                  if (sid) void rollbackToSnapshot(sid);
                }}
              >
                <option value="">
                  {t("knowledgeSheet.snapshotPlaceholder", {
                    count: snapshots.length,
                    defaultValue: `快照回滚 (${snapshots.length})`,
                  })}
                </option>
                {snapshots.map((snap) => (
                  <option key={snap.seq} value={snap.snapshot_id}>
                    {`${snap.snapshot_id} · ${snap.label} (${snap.override_count})`}
                  </option>
                ))}
              </select>
            </div>
          ) : null}

          {materialId ? (
            <button
              type="button"
              data-testid="ks-scope-toggle-btn"
              className={`ks-pill-btn ${scopeOpen ? "is-active" : ""}`}
              aria-expanded={scopeOpen}
              onClick={() => setScopeOpen((prev) => !prev)}
            >
              <SlidersHorizontal size={13} aria-hidden="true" />
              <span>{scopeButtonLabel}</span>
            </button>
          ) : null}

          {materialId ? (
            <button
              type="button"
              data-testid="ks-multisource-toggle-btn"
              className={`ks-pill-btn ${multiSourceOpen ? "is-active" : ""}`}
              aria-expanded={multiSourceOpen}
              onClick={() => void handleToggleMultiSourceDrawer()}
            >
              <Layers size={13} aria-hidden="true" />
              <span>
                {t("knowledgeSheet.multiSourceBtn", { defaultValue: "多源融合" })}
              </span>
              {Object.keys(selectedExtraSources).length > 0 ? (
                <span className="ks-multisource-count">
                  {Object.keys(selectedExtraSources).length}
                </span>
              ) : null}
            </button>
          ) : null}

          {materialId ? (
            <button
              type="button"
              data-testid="ks-generate-btn"
              className="ks-pill-btn"
              disabled={
                streaming ||
                (scopeMode === "chapters" &&
                  selectedChapterIds.length === 0 &&
                  selectableChapters.length > 0)
              }
              onClick={() =>
                void handleGenerateStream({
                  forceRebuild: Boolean(deck),
                  rebuildDeckId:
                    persistedDeckId && !scopeTouchedRef.current ? persistedDeckId : null,
                })
              }
            >
              {streaming ? (
                <Loader2
                  size={13}
                  className="animate-spin motion-reduce:animate-none"
                  aria-hidden="true"
                />
              ) : deck ? (
                <RefreshCw size={13} aria-hidden="true" />
              ) : (
                <Sparkles size={13} aria-hidden="true" />
              )}
              <span>
                {streaming && streamProgress && streamProgress.done > 0
                  ? t("knowledgeSheet.streamingProgress", {
                      done: streamProgress.done,
                      total: streamProgress.total,
                      defaultValue: `生成中 (${streamProgress.done}/${streamProgress.total})…`,
                    })
                  : streaming
                    ? (streamStageLabel ||
                        t("knowledgeSheet.streamingSkeleton", { defaultValue: "正在构建骨架…" }))
                    : deck
                      ? t("knowledgeSheet.rebuildBtn", { defaultValue: "重新生成" })
                      : t("knowledgeSheet.generateBtn", { defaultValue: "生成全景知识挂图" })}
              </span>
            </button>
          ) : null}

          {deck ? (
            <button
              type="button"
              data-testid="ks-export-infographic-btn"
              className="ks-pill-btn"
              onClick={() => setInfographicOpen(true)}
            >
              <ImageIcon size={13} aria-hidden="true" />
              <span>
                {t("knowledgeSheet.exportInfographicBtn", {
                  defaultValue: "导出信息图海报",
                })}
              </span>
            </button>
          ) : null}

          {deck ? (
            <button
              type="button"
              data-testid="ks-export-pdf-btn"
              className="ks-pill-btn is-print"
              disabled={exportingPdf || streaming || Boolean(retryDeckId)}
              onClick={() => void handleExportPdf()}
            >
              {exportingPdf ? (
                <Loader2
                  size={13}
                  className="animate-spin motion-reduce:animate-none"
                  aria-hidden="true"
                />
              ) : (
                <Printer size={13} aria-hidden="true" />
              )}
              <span>
                {t("knowledgeSheet.exportPdfBtn", { defaultValue: "打印 / 导出矢量 PDF" })}
              </span>
            </button>
          ) : null}

          {onToggleFullscreen ? (
            <Tooltip
              label={
                isFullscreen
                  ? t("knowledgeSheet.exitFullscreen", { defaultValue: "退出全屏" })
                  : t("knowledgeSheet.enterFullscreen", { defaultValue: "全屏工作台" })
              }
            >
              <button
                type="button"
                data-testid="ks-fullscreen-btn"
                className="ks-pill-btn ks-fullscreen-btn"
                aria-label={
                  isFullscreen
                    ? t("knowledgeSheet.exitFullscreen", { defaultValue: "退出全屏" })
                    : t("knowledgeSheet.enterFullscreen", { defaultValue: "全屏工作台" })
                }
                onClick={onToggleFullscreen}
              >
                {isFullscreen ? (
                  <Minimize2 size={13} aria-hidden="true" />
                ) : (
                  <Maximize2 size={13} aria-hidden="true" />
                )}
                <span className="ks-fullscreen-label">
                  {isFullscreen
                    ? t("knowledgeSheet.exitFullscreen", { defaultValue: "退出全屏" })
                    : t("knowledgeSheet.enterFullscreen", { defaultValue: "全屏工作台" })}
                </span>
              </button>
            </Tooltip>
          ) : null}
        </div>
      </div>

      {deck ? (
        <div className="ks-nav-cram-rail">
          <AtlasOverviewBar
            deck={deck}
            activePageIndex={safePageIndex}
            onSelectPage={setActivePageIndex}
          />
          <CramLensBar
            deck={deck}
            cramActive={cramActive}
            onToggleCram={() => setCramActive((prev) => !prev)}
            expandedMasteredIds={expandedMasteredIds}
            onToggleMasteredNode={handleToggleMasteredNode}
            onStageCriticalCards={handleStageCriticalCards}
            stagingBusy={stagingBusy}
            onSaveToOutcomes={handleSaveToOutcomes}
            savingOutcome={savingOutcome}
            heatmapSummary={effectiveHeatmap}
            lastStagedResult={lastStagedResult}
            lastOutcomeResult={lastOutcomeResult}
            compactRail
          />
        </div>
      ) : null}

      {scopeOpen ? (
        <div ref={scopePanel.root}>
          <ScopeSelectorPanel
            mode={scopeMode}
            onModeChange={handleScopeModeChange}
            chapters={allTopChapters}
            selectableChapters={selectableChapters}
            currentChapter={currentChapter}
            currentLocator={currentLocator}
            unitCount={effectiveUnitCount}
            selectedChapterIds={selectedChapterIds}
            onToggleChapter={handleToggleChapter}
            pageStart={pageRangeStart}
            pageEnd={pageRangeEnd}
            onPageStartChange={(val) => {
              scopeTouchedRef.current = true;
              setPageRangeStart(val);
            }}
            onPageEndChange={(val) => {
              scopeTouchedRef.current = true;
              setPageRangeEnd(val);
            }}
            includeFrontMatter={includeFrontMatter}
            onIncludeFrontMatterChange={handleIncludeFrontMatterChange}
            frontMatterCount={frontMatterCount}
            streaming={streaming}
            hasDeck={Boolean(deck)}
            onApplyGenerate={() => {
              setScopeOpen(false);
              void handleGenerateStream({
                forceRebuild: true,
                rebuildDeckId: scopeTouchedRef.current ? null : persistedDeckId || null,
              });
            }}
          />
        </div>
      ) : null}

      {multiSourceOpen ? (
        <section
          ref={sourcePanel.root}
          className="ks-multisource-panel"
          data-testid="ks-multisource-panel"
          aria-label={t("knowledgeSheet.multiSourcePanelAria", {
            defaultValue: "多源权威融合与认知原型配置",
          })}
        >
          <div className="ks-multisource-row">
            <label className="ks-multisource-field">
              {t("knowledgeSheet.subject", { defaultValue: "学科" })}
              <select className="ks-select" data-testid="ks-subject-select" value={subject}
                onChange={event => setSubject(event.target.value as SubjectId | "")}>
                <option value="">{archetypeOptionLabel("auto")}</option>
                {Object.entries(SUBJECT_META).filter(([id]) => !id.endsWith("_general")).map(([id, info]) => (
                  <option key={id} value={id}>{t(info.labelKey, { defaultValue: info.defaultLabel })}</option>
                ))}
                {(["cs", "econ", "history", "law", "med"] as const).map(id =>
                  <option key={id} value={id}>{t(`knowledgeSheet.subject.${id}`)}</option>)}
              </select>
            </label>
            <label className="ks-multisource-field">
              <span>
                {t("knowledgeSheet.preferredArchetypeLabel", {
                  defaultValue: "认知原型：",
                })}
              </span>
              <select
                data-testid="ks-archetype-select"
                className="ks-select"
                value={preferredArchetype}
                onChange={(e) =>
                  setPreferredArchetype(e.target.value as "auto" | ArchetypeId)
                }
              >
                {ARCHETYPE_OPTIONS.map((arch) => (
                  <option key={arch} value={arch}>
                    {archetypeOptionLabel(arch)}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="ks-multisource-list">
            <div className="ks-multisource-list-title">
              {t("knowledgeSheet.extraSourcesHeading", {
                defaultValue: "勾选工作区辅助资料（按权威权重融合：教材 1.0 > 课件 0.8 > 错题 0.75 > 笔记 0.6）",
              })}
            </div>
            {materialsLoading ? (
              <div className="ks-multisource-empty">
                <Loader2
                  size={13}
                  className="animate-spin motion-reduce:animate-none"
                  aria-hidden="true"
                />
                <span>
                  {t("knowledgeSheet.loadingMaterials", {
                    defaultValue: "正在加载工作区资料…",
                  })}
                </span>
              </div>
            ) : availableMaterials.length === 0 ? (
              <div className="ks-multisource-empty">
                {t("knowledgeSheet.noExtraMaterials", {
                  defaultValue: "当前工作区暂无其他可选资料",
                })}
              </div>
            ) : (
              <div className="ks-multisource-items">
                {availableMaterials.map((mat) => {
                  const activeRole = selectedExtraSources[mat.material_id];
                  const checked = Boolean(activeRole);
                  return (
                    <div
                      key={mat.material_id}
                      className="ks-multisource-item"
                      data-testid={`ks-extra-source-${mat.material_id}`}
                    >
                      <label className="ks-multisource-check">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) => {
                            const isOn = e.target.checked;
                            setSelectedExtraSources((prev) => {
                              const next = { ...prev };
                              if (isOn) next[mat.material_id] = "slides";
                              else delete next[mat.material_id];
                              return next;
                            });
                          }}
                        />
                        <span>{mat.title || mat.filename || mat.material_id}</span>
                      </label>
                      {checked ? (
                        <select
                          className="ks-select"
                          aria-label={t("knowledgeSheet.sourceRoleSelectAria", {
                            defaultValue: "选择来源角色",
                          })}
                          value={activeRole}
                          onChange={(e) => {
                            const role = e.target.value as SourceRole;
                            setSelectedExtraSources((prev) => ({
                              ...prev,
                              [mat.material_id]: role,
                            }));
                          }}
                        >
                          <option value="slides">{roleOptionLabel("slides")}</option>
                          <option value="notes">{roleOptionLabel("notes")}</option>
                          <option value="mistakes">{roleOptionLabel("mistakes")}</option>
                          <option value="textbook">{roleOptionLabel("textbook")}</option>
                        </select>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </section>
      ) : null}

      {detachedOverrides.length > 0 && nonRootNodes.length > 0 ? (
        <div
          className="ks-detached-banner"
          data-testid="ks-detached-banner"
          role="region"
          aria-label={t("knowledgeSheet.detachedBannerAria", {
            defaultValue: "未匹配手工编辑恢复区",
          })}
        >
          <div className="ks-detached-header">
            <span>
              {t("knowledgeSheet.detachedBannerTitle", {
                count: detachedOverrides.length,
                defaultValue: `有 ${detachedOverrides.length} 条历史手工批注未匹配到新版骨架，可恢复或清除`,
              })}
            </span>
            <button
              type="button"
              className="ks-mini-action"
              data-testid="ks-detached-clear-all"
              onClick={() => void clearAllDetached()}
            >
              {t("knowledgeSheet.detachedClearAll", { defaultValue: "全部清除" })}
            </button>
          </div>
          <div className="ks-detached-list">
            {detachedOverrides.map((det) => {
              const chosenTarget =
                restoreTargetByOrigId[det.originalNodeId] || nonRootNodes[0]?.id || "";
              return (
                <div
                  key={det.originalNodeId}
                  className="ks-detached-item"
                  data-testid={`ks-detached-item-${det.originalNodeId}`}
                >
                  <span className="ks-detached-orig">
                    {det.originalTitle || det.originalNodeId}
                  </span>
                  <select
                    className="ks-select"
                    aria-label={t("knowledgeSheet.detachedTargetSelectAria", {
                      defaultValue: "选择恢复目标分支",
                    })}
                    value={chosenTarget}
                    onChange={(e) =>
                      setRestoreTargetByOrigId((prev) => ({
                        ...prev,
                        [det.originalNodeId]: e.target.value,
                      }))
                    }
                  >
                    {nonRootNodes.map((n) => (
                      <option key={n.id} value={n.id}>
                        {n.title}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className="ks-mini-action"
                    data-testid={`ks-detached-restore-${det.originalNodeId}`}
                    disabled={!chosenTarget}
                    onClick={() =>
                      void restoreDetached(det.originalNodeId, chosenTarget)
                    }
                  >
                    {t("knowledgeSheet.detachedRestoreBtn", { defaultValue: "钉回该支" })}
                  </button>
                  <Tooltip
                    label={t("knowledgeSheet.detachedDismissTooltip", {
                      defaultValue: "忽略此条历史批注",
                    })}
                  >
                    <button
                      type="button"
                      className="ks-fig-icon-btn"
                      data-testid={`ks-detached-clear-${det.originalNodeId}`}
                      aria-label={t("knowledgeSheet.detachedDismissTooltip", {
                        defaultValue: "忽略此条历史批注",
                      })}
                      onClick={() => void clearDetached(det.originalNodeId)}
                    >
                      <X size={11} aria-hidden="true" />
                    </button>
                  </Tooltip>
                </div>
              );
            })}
          </div>
        </div>
      ) : null}

      {cramActive ||
      clozeMode !== "none" ||
      lastStagedResult ||
      lastOutcomeResult ||
      statusNotice ||
      (streaming && streamStageLabel) ||
      (canResumePartial && !error) ? (
        <div
          className={`ks-status-strip is-visible${cramActive ? " is-cram-active" : ""}`}
          aria-live="polite"
        >
          <div className="ks-status-left">
            {streaming && streamStageLabel ? (
              <span className="ks-status-badge" data-testid="ks-stream-stage-badge">
                <Loader2
                  size={12}
                  className="animate-spin motion-reduce:animate-none"
                  aria-hidden="true"
                />
                <span>{streamStageLabel}</span>
              </span>
            ) : null}
            {cramActive ? (
              <span className="ks-cram-summary" data-testid="ks-cram-summary">
                {t("knowledgeSheet.cramSummaryText", {
                  critical: cramStats.criticalCount,
                  collapsed: cramCollapsedCount,
                  defaultValue: `聚焦 ${cramStats.criticalCount} 个高危枝 · 已折叠 ${cramCollapsedCount} 个稳固枝`,
                })}
              </span>
            ) : null}
            {clozeMode !== "none" ? (
              hasLiveClozeTargets ? (
                <span className="ks-status-badge" data-testid="ks-cloze-status">
                  {t("knowledgeSheet.clozeStatusText", {
                    revealed: clozeCounts.revealed,
                    total: clozeCounts.total,
                    defaultValue: `挖空自测进行中：已揭晓 ${clozeCounts.revealed} / ${clozeCounts.total}`,
                  })}
                </span>
              ) : (
                <span className="ks-status-badge" data-testid="ks-cloze-empty-notice">
                  {t("knowledgeSheet.clozeEmptyNotice", {
                    defaultValue: "当前页暂无可挖空条目（公式或前提红线），已保留完整原文展示。",
                  })}
                </span>
              )
            ) : null}
            {canResumePartial && !error ? (
              <span className="ks-status-badge" data-testid="ks-partial-status-badge">
                {pendingBranches > 0
                  ? t("knowledgeSheet.partialDeckNoticeWithCount", {
                      count: pendingBranches,
                      defaultValue: `当前挂图尚有 ${pendingBranches} 个未完成分支，可增量补全。`,
                    })
                  : t("knowledgeSheet.partialDeckNotice", {
                      defaultValue:
                        "当前为阶段性挂图（存在未完成分支），可增量补全而无需重跑已完成内容。",
                    })}
              </span>
            ) : null}
            {lastStagedResult ? (
              <span
                className="ks-cram-feedback-inline"
                data-testid="ks-staged-feedback"
                role="status"
              >
                <Layers size={12} aria-hidden="true" />
                <span>
                  {t("knowledgeSheet.stagedCardsResult", {
                    created: lastStagedResult.created_count,
                    dedup: lastStagedResult.deduplicated_count,
                    defaultValue: `已推送 ${lastStagedResult.created_count} 张闪卡至复习收件箱（去重 ${lastStagedResult.deduplicated_count}）`,
                  })}
                </span>
                {lastStagedResult.over_daily_soft_cap && lastStagedResult.advisory ? (
                  <span className="ks-cram-advisory">{lastStagedResult.advisory}</span>
                ) : null}
              </span>
            ) : null}
            {lastOutcomeResult ? (
              <span
                className="ks-cram-feedback-inline is-outcome"
                data-testid="ks-outcome-feedback"
                role="status"
              >
                <BookmarkPlus size={12} aria-hidden="true" />
                <span>
                  {t("knowledgeSheet.savedOutcomeResult", {
                    title: lastOutcomeResult.title,
                    links: lastOutcomeResult.links_indexed,
                    defaultValue: `已保存到学习成果「${lastOutcomeResult.title}」并索引 ${lastOutcomeResult.links_indexed} 条双向链接`,
                  })}
                </span>
              </span>
            ) : null}
            {statusNotice ? <span className="ks-status-badge">{statusNotice}</span> : null}
          </div>
          {(cramActive && expandedMasteredIds.size > 0) ||
          clozeMode !== "none" ||
          (canResumePartial && !error) ? (
            <div className="ks-controls">
              {cramActive && expandedMasteredIds.size > 0 ? (
                <button
                  type="button"
                  className="ks-mini-action"
                  data-testid="ks-cram-collapse-all-btn"
                  onClick={() => {
                    for (const id of Array.from(expandedMasteredIds)) {
                      handleToggleMasteredNode(id);
                    }
                  }}
                >
                  {t("knowledgeSheet.cramCollapseExpanded", {
                    defaultValue: "收起已展开稳固枝",
                  })}
                </button>
              ) : null}
              {canResumePartial && !error ? (
                <button
                  type="button"
                  data-testid="ks-resume-partial-btn"
                  className="ks-pill-btn is-print"
                  disabled={streaming}
                  onClick={() =>
                    void handleGenerateStream({
                      forceRebuild: false,
                      resumePartial: true,
                      rebuildDeckId: resumeTargetDeckId,
                    })
                  }
                >
                  <Play size={12} aria-hidden="true" />
                  <span>
                    {pendingBranches > 0
                      ? t("knowledgeSheet.resumePartialWithCount", {
                          count: pendingBranches,
                          defaultValue: `继续补全未完成分支（剩 ${pendingBranches} 支）`,
                        })
                      : t("knowledgeSheet.resumePartialBtn", {
                          defaultValue: "继续补全未完成分支",
                        })}
                  </span>
                </button>
              ) : null}
              {clozeMode !== "none" && hasLiveClozeTargets ? (
                <>
                  <button
                    type="button"
                    data-testid="ks-cloze-reset-btn"
                    className="ks-mini-action"
                    onClick={handleResetCloze}
                  >
                    <RotateCcw size={11} aria-hidden="true" />
                    <span>
                      {t("knowledgeSheet.clozeResetBtn", { defaultValue: "全部重新遮蔽" })}
                    </span>
                  </button>
                  <button
                    type="button"
                    data-testid="ks-cloze-reveal-all-btn"
                    className="ks-mini-action"
                    onClick={handleRevealAllCloze}
                  >
                    <Eye size={11} aria-hidden="true" />
                    <span>
                      {t("knowledgeSheet.clozeRevealAllBtn", { defaultValue: "全部揭晓核对" })}
                    </span>
                  </button>
                </>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}

      {error ? (
        <div role="alert" className="ks-error-banner" data-testid="ks-error-banner">
          <div className="ks-error-banner-main">
            <AlertTriangle size={15} aria-hidden="true" />
            <span>{error}</span>
          </div>
          {canResumePartial || retryDeckId || materialId ? (
            <div className="ks-error-banner-actions">
              {canResumePartial ? (
                <button
                  type="button"
                  className="ks-pill-btn is-print"
                  disabled={streaming}
                  data-testid="ks-resume-partial-btn"
                  onClick={() =>
                    void handleGenerateStream({
                      forceRebuild: false,
                      resumePartial: true,
                      rebuildDeckId: resumeTargetDeckId,
                    })
                  }
                >
                  <Play size={12} aria-hidden="true" />
                  <span>
                    {pendingBranches > 0
                      ? t("knowledgeSheet.resumePartialWithCount", {
                          count: pendingBranches,
                          defaultValue: `继续补全未完成分支（剩 ${pendingBranches} 支）`,
                        })
                      : t("knowledgeSheet.resumePartialBtn", {
                          defaultValue: "继续补全未完成分支",
                        })}
                  </span>
                </button>
              ) : null}
              {retryDeckId ? (
                <button
                  type="button"
                  className="ks-pill-btn"
                  disabled={streaming}
                  data-testid="ks-retry-draft"
                  onClick={() => void retryFinalDraft()}
                >
                  {t("knowledgeSheet.retryDraft", { defaultValue: "重新取稿" })}
                </button>
              ) : null}
              {!canResumePartial && !retryDeckId && materialId ? (
                <button
                  type="button"
                  className="ks-pill-btn is-print"
                  disabled={streaming}
                  data-testid="ks-error-rebuild-btn"
                  onClick={() =>
                    void handleGenerateStream({
                      forceRebuild: true,
                      rebuildDeckId:
                        persistedDeckId && !scopeTouchedRef.current ? persistedDeckId : null,
                    })
                  }
                >
                  <RefreshCw size={12} aria-hidden="true" />
                  <span>
                    {t("knowledgeSheet.rebuildBtn", { defaultValue: "重新生成" })}
                  </span>
                </button>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}

      <div ref={stageWrapRef} className="ks-stage-wrap">
        {loading ? (
          <div className="ks-empty-state" role="status">
            <Loader2
              size={18}
              className="animate-spin motion-reduce:animate-none"
              aria-hidden="true"
            />
            <span>
              {t("knowledgeSheet.loadingDeck", { defaultValue: "正在加载全景知识挂图…" })}
            </span>
          </div>
        ) : activePage && deck ? (
          <div className="ks-stage-center-frame">
            <section
              className={`ks-sheet-stage ${
                atlasHighlightedPageId === activePage.pageId ? "is-atlas-highlighted" : ""
              }${isFullscreen ? " is-fullscreen" : ""}`}
              data-zoom={zoomLevel}
              data-active-page={activePage.pageId}
              data-atlas-highlighted={
                atlasHighlightedPageId === activePage.pageId ? "true" : undefined
              }
              data-cram-active={cramActive ? "true" : undefined}
            >
              <KnowledgeSheetPageRenderer
                deck={deck}
                page={activePage}
                pageIndex={safePageIndex}
                totalPages={pages.length}
                zoomLevel={zoomLevel}
                clozeMode={clozeMode}
                isStreaming={streaming}
                revealedClozeIds={revealedClozeIds}
                onToggleCloze={handleToggleCloze}
                onJumpToLocator={onJumpToLocator}
                onJumpToPage={handleJumpToPage}
                knownPageIds={knownPageIds}
                materialId={materialId}
                annotations={annotations}
                cramActive={cramActive}
                expandedMasteredIds={expandedMasteredIds}
                onToggleMasteredNode={handleToggleMasteredNode}
                onInlineEdit={handleInlineEdit}
                onOpenBranchExpand={(pageId, node) => {
                  clearConflict();
                  setLastBudgetWarning(null);
                  setExpandTarget({ pageId, node });
                }}
                onSelectFigure={handleSelectFigure}
                onOpenManualCrop={(nodeId, loc) =>
                  setCropTarget({ nodeId, locator: loc })
                }
                onPinMistake={handlePinMistake}
                protectedSuggestions={protectedSuggestions}
                onAdoptAiSuggestion={(nid) => void adoptProtectedSuggestion(nid)}
                onDismissAiSuggestion={dismissProtectedSuggestion}
              />
            </section>
            {deck.sources.length > 0 ? (
              <div
                className="ks-source-roles-strip"
                data-testid="ks-source-role-badges"
              >
                <span className="ks-source-roles-label">
                  {t("knowledgeSheet.sourceRolesLabel", { defaultValue: "权威来源：" })}
                </span>
                {deck.sources.map((src, sIdx) => (
                  <span
                    key={`${src.materialId}-${src.role}-${sIdx}`}
                    className={`ks-role-pill is-${src.role}`}
                    data-source-role={src.role}
                  >
                    <span>{roleOptionLabel(src.role)}</span>
                    <span>{src.title || src.materialId}</span>
                    <span className="ks-role-weight">
                      {typeof src.authorityWeight === "number"
                        ? src.authorityWeight.toFixed(2).replace(/\.00$/, ".0")
                        : SOURCE_ROLE_WEIGHTS[src.role]}
                    </span>
                  </span>
                ))}
              </div>
            ) : null}
          </div>
        ) : (
          <div className="ks-empty-state" data-testid="ks-empty-state">
            <p className="ks-empty-title">
              {t("knowledgeSheet.emptyTitle", {
                defaultValue: "尚未生成全景知识挂图",
              })}
            </p>
            <p className="ks-empty-desc">
              {t("knowledgeSheet.emptyDesc", {
                defaultValue:
                  "一键将当前资料提炼为弹性大括号分类图、公理双向推导图或易混对照矩阵，支持挖空自测与 A4 矢量 PDF 打印。",
              })}
            </p>
            {materialId && !scopeOpen ? (
              <div className="ks-empty-scope-box">
                <ScopeSelectorPanel
                  mode={scopeMode}
                  onModeChange={handleScopeModeChange}
                  chapters={allTopChapters}
                  selectableChapters={selectableChapters}
                  currentChapter={currentChapter}
                  currentLocator={currentLocator}
                  unitCount={effectiveUnitCount}
                  selectedChapterIds={selectedChapterIds}
                  onToggleChapter={handleToggleChapter}
                  pageStart={pageRangeStart}
                  pageEnd={pageRangeEnd}
                  onPageStartChange={(val) => {
                    scopeTouchedRef.current = true;
                    setPageRangeStart(val);
                  }}
                  onPageEndChange={(val) => {
                    scopeTouchedRef.current = true;
                    setPageRangeEnd(val);
                  }}
                  includeFrontMatter={includeFrontMatter}
                  onIncludeFrontMatterChange={handleIncludeFrontMatterChange}
                  frontMatterCount={frontMatterCount}
                  streaming={streaming}
                  hasDeck={false}
                  showApplyButton={false}
                  testId="ks-empty-scope-panel"
                />
              </div>
            ) : null}
            {materialId ? (
              <button
                type="button"
                data-testid="ks-empty-generate-btn"
                className="ks-pill-btn is-print"
                disabled={
                  streaming ||
                  (scopeMode === "chapters" &&
                    selectedChapterIds.length === 0 &&
                    selectableChapters.length > 0)
                }
                onClick={() => void handleGenerateStream(false)}
              >
                <Sparkles size={14} aria-hidden="true" />
                <span>
                  {t("knowledgeSheet.generateBtn", { defaultValue: "生成全景知识挂图" })}
                </span>
              </button>
            ) : null}
          </div>
        )}
      </div>

      <ManualCropModal
        open={Boolean(cropTarget)}
        materialId={materialId}
        initialLocator={cropTarget?.locator ?? 1}
        onConfirm={(fig) => {
          if (cropTarget) {
            handleSelectFigure(cropTarget.nodeId, fig);
          }
          setCropTarget(null);
        }}
        onClose={() => setCropTarget(null)}
      />

      {deck && expandTarget ? (
        <BranchExpandPopover
          open={Boolean(expandTarget)}
          deck={deck}
          pageId={expandTarget.pageId}
          node={expandTarget.node}
          clientAiRev={deck.aiBaseRev ?? 1}
          conflictRev={conflict?.current_ai_rev ?? null}
          budgetWarning={lastBudgetWarning}
          busy={saving}
          onExpand={async (req) => {
            const res = await expandBranch(req);
            if (res.ok) {
              if (res.envelope.budget_warning?.suggestion === "split_subpage") {
                setLastBudgetWarning(res.envelope.budget_warning);
              } else {
                setExpandTarget(null);
              }
            }
          }}
          onReloadLatest={handleReloadLatest}
          onClose={() => {
            clearConflict();
            setLastBudgetWarning(null);
            setExpandTarget(null);
          }}
        />
      ) : null}

      {deck && infographicOpen && infographicPrefill ? (
        <InfographicExportModal
          open={infographicOpen}
          onClose={() => setInfographicOpen(false)}
          disableAutoHydrate
          defaultTitle={infographicPrefill.defaultTitle}
          defaultSubjectId={infographicPrefill.defaultSubjectId}
          defaultFormulas={infographicPrefill.defaultFormulas}
          defaultTraps={infographicPrefill.defaultTraps}
          defaultMasteryPct={infographicPrefill.defaultMasteryPct}
        />
      ) : null}
    </div>
  );
}
