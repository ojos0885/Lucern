import fs from "node:fs";
import path from "node:path";
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

import {
  BRACE_SPECS,
  buildElasticBracePath,
  buildSingleConnectorPath,
} from "@/features/knowledge-sheet/bracePath";
import KnowledgeSheetWorkbench from "@/features/knowledge-sheet/KnowledgeSheetWorkbench";
import { FigurePickerPopover } from "@/features/knowledge-sheet/FigurePickerPopover";
import { ManualCropModal } from "@/features/knowledge-sheet/ManualCropModal";
import { BranchExpandPopover } from "@/features/knowledge-sheet/BranchExpandPopover";
import { timelineColumns } from "@/features/knowledge-sheet/ChronoCausalLaneView";
import { figureCaption, FigureCropRenderer } from "@/features/knowledge-sheet/Schematics";
import { KnowledgeSheetPageRenderer } from "@/features/knowledge-sheet/KnowledgeSheetPageRenderer";
import { computePathwaySugiyamaLayout } from "@/features/knowledge-sheet/pathwayLayout";
import {
  SourceAnchorChips,
  SympyVerifiedBadge,
  distillRootSpineTitle,
  isLatinDominantText,
  isRedundantRootTitle,
  publicSheetTitle,
} from "@/features/knowledge-sheet/sheet-shared";
import { AtlasOverviewBar } from "@/features/knowledge-sheet/AtlasOverviewBar";
import { partitionPrintPage } from "@/features/knowledge-sheet/printPartition";
import { InfographicExportModal } from "@/components/learning/InfographicExportModal";
import {
  applyOverridesToDeck,
  extractProtectedSuggestions,
  useSheetOverrides,
} from "@/features/knowledge-sheet/useSheetOverrides";
import {
  buildFigureCropUrl,
  buildSheetSourceUrl,
  buildUnitPageRenderUrl,
  expandKnowledgeSheetBranch,
  listMaterialKnowledgeSheets,
  patchKnowledgeSheetOverrides,
  resolveDetachedOverrides,
  rollbackKnowledgeSheetSnapshot,
  saveKnowledgeSheetOutcome,
  stageKnowledgeSheetCards,
  streamKnowledgeSheet,
} from "@/features/knowledge-sheet/transport/knowledge-sheet-client";
import {
  classifyOutlineForScope,
  findCurrentBodyChapter,
  isFrontMatterTitle,
} from "@/features/knowledge-sheet/scopeUtils";
import type { KnowledgeSheetDeck } from "@/features/knowledge-sheet/types";
import {
  ExamCheatsheetModal,
  pickBestMaterialForCheatsheet,
} from "@/components/learning/ExamCheatsheetModal";
import { ReadingConceptMapModal } from "@/components/reading/ReadingConceptMapModal";
import * as closedLoopApi from "@/lib/closed-loop-api";
import * as readingApi from "@/lib/reading-api";
import type { MaterialInfo, OutlineRow } from "@/lib/reading-api";
import * as readingWorkspaceApi from "@/lib/reading-workspace-api";
import { clearClientCache } from "@/lib/client-cache";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/learning/reading/ws_test/sessions/sess_1",
  useSearchParams: () => new URLSearchParams("dt_workspace=ws_test"),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      let text =
        opts && typeof opts.defaultValue === "string" ? opts.defaultValue : key;
      if (opts) {
        for (const [k, v] of Object.entries(opts)) {
          if (k === "defaultValue") continue;
          text = text.replaceAll(`{{${k}}}`, String(v));
        }
      }
      return text;
    },
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

const GOLDEN_DECK: KnowledgeSheetDeck = JSON.parse(
  fs.readFileSync(
    path.resolve(
      process.cwd(),
      "../tests/fixtures/knowledge_sheet/golden_deck_v1.json",
    ),
    "utf8",
  ),
) as KnowledgeSheetDeck;

describe("Knowledge Sheet Engine V1", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    clearClientCache();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("generates C1 cubic Bezier brace paths and single-child horizontal connectors", () => {
    const l1Left = buildElasticBracePath(240, 1, "left");
    expect(l1Left).toContain(`M ${Number((BRACE_SPECS[1].width - 1.2).toFixed(2))} 2`);
    expect(l1Left).toContain(" C ");
    expect(l1Left).toContain(" L ");

    const l1Right = buildElasticBracePath(180, 1, "right");
    expect(l1Right).toContain("M 1.2 2");

    // Extreme short height clamps safely without NaN
    const shortPath = buildElasticBracePath(12, 3, "left", 999);
    expect(shortPath).not.toContain("NaN");

    const singlePath = buildSingleConnectorPath(40, 2);
    expect(singlePath).toBe("M 2.0 20.5 L 11.0 20.5");
  });

  it("labels unresolved symbols without a verified or error badge", () => {
    const { container } = render(<SympyVerifiedBadge status="skipped" />);
    expect(container).toHaveTextContent("待核验");
    expect(container.querySelector(".is-verified,.is-flagged")).toBeNull();
  });

  it("keeps each original book and region on a shared page number and navigates with unit", () => {
    const onJump = vi.fn();
    const item = { locator: 8, materialId: "rm_main", groundingType: "verbatim_source" as const, matchScore: 1 };
    const box: [number, number, number, number] = [0.1, 0.2, 0.5, 0.6];
    const second = { ...item, materialId: "rm_extra", bboxNorm: box };
    const { container } = render(
      <SourceAnchorChips
        anchors={[item, second, second, { ...second, bboxNorm: null }, { ...item, locator: 9 }]}
        onJumpToLocator={onJump}
      />,
    );
    const chips = container.querySelectorAll("button[data-jump-page]");
    expect(chips).toHaveLength(4);
    expect(chips[0]).toHaveTextContent("原文位置已匹配");
    expect(chips[1].getAttribute("aria-label")).toContain("原文位置已匹配");
    fireEvent.click(chips[1]);
    expect(onJump).toHaveBeenCalledWith(8, "rm_extra", box);
    const url = new URL(buildSheetSourceUrl("rm_extra", 8, box, "ws_scope"), "http://localhost");
    expect(url.searchParams.get("material")).toBe("rm_extra");
    expect(url.searchParams.get("unit")).toBe("8");
    expect(url.searchParams.get("bbox")).toBe("100,200,500,600");
    expect(url.searchParams.get("bboxSpace")).toBe("normalised");
    expect(url.searchParams.get("dt_workspace")).toBe("ws_scope");
  });
  it("renders all 3 golden archetypes from golden_deck_v1.json with KaTeX and zero raw $ leaks", () => {
    const onJump = vi.fn();
    const { container } = render(
      <KnowledgeSheetWorkbench
        materialId="rm_golden_phys_01"
        initialDeck={GOLDEN_DECK}
        onJumpToLocator={onJump}
      />,
    );

    // 1. BraceTaxonomy page (default page 1)
    expect(screen.getByTestId("ks-archetype-brace-taxonomy")).toBeInTheDocument();
    expect(container.querySelectorAll(".ks-depth-3").length).toBeGreaterThanOrEqual(1);
    expect(container.querySelectorAll(".katex").length).toBeGreaterThan(0);
    expect(container.textContent).not.toMatch(/\$[^$]+\$/);

    // FSRS heat chip rendered from hydrated metrics
    expect(container.textContent).toContain("高危 R=44% · 错3");

    // Source anchor chip jump
    const p12Chip = container.querySelector('[data-jump-page="12"]') as HTMLButtonElement;
    expect(p12Chip).not.toBeNull();
    fireEvent.click(p12Chip);
    expect(onJump.mock.calls[0].slice(0, 2)).toEqual([12, p12Chip.dataset.sourceMaterial]);

    // 2. Switch to AxiomDerivation page (page 2)
    fireEvent.click(screen.getByTestId("ks-page-tab-pg_newton"));
    expect(screen.getByTestId("ks-archetype-axiom-derivation")).toBeInTheDocument();
    expect(container.textContent).toContain("中心公理 · 牛顿第二定律");
    expect(container.textContent).toContain("动量联系");
    expect(container.textContent).toContain("动能联系");
    expect(container.textContent).toContain("水枪连续冲力");
    expect(container.textContent).not.toMatch(/\$[^$]+\$/);

    // 3. Switch to ContrastMatrix page (page 3)
    fireEvent.click(screen.getByTestId("ks-page-tab-pg_matrix"));
    expect(screen.getByTestId("ks-archetype-contrast-matrix")).toBeInTheDocument();
    expect(container.querySelectorAll(".ks-bias-high").length).toBeGreaterThanOrEqual(1);
    expect(container.querySelectorAll(".ks-bias-low").length).toBeGreaterThanOrEqual(2);
    expect(container.querySelectorAll(".ks-bias-neutral").length).toBeGreaterThanOrEqual(1);
    expect(container.textContent).toContain("并联电阻箱示数");
    expect(container.querySelectorAll("svg").length).toBeGreaterThanOrEqual(3);
    expect(container.textContent).not.toMatch(/\$[^$]+\$/);
  });

  it("supports L1/L2/L3 semantic zoom and Cloze self-test reveal/reset/revealAll", () => {
    const { container } = render(
      <KnowledgeSheetWorkbench
        materialId="rm_golden_phys_01"
        initialDeck={GOLDEN_DECK}
      />,
    );

    const stage = container.querySelector(".ks-sheet-stage");
    expect(stage).toHaveAttribute("data-zoom", "L3");

    fireEvent.click(screen.getByTestId("ks-zoom-L1"));
    expect(stage).toHaveAttribute("data-zoom", "L1");

    fireEvent.click(screen.getByTestId("ks-zoom-L2"));
    expect(stage).toHaveAttribute("data-zoom", "L2");

    fireEvent.click(screen.getByTestId("ks-zoom-L3"));
    expect(stage).toHaveAttribute("data-zoom", "L3");

    // Enable Cloze formulas mode
    fireEvent.change(screen.getByTestId("ks-cloze-select"), {
      target: { value: "formulas" },
    });

    const clozeStatus = screen.getByTestId("ks-cloze-status");
    expect(clozeStatus.textContent).toContain("已揭晓 0 /");

    const firstMasked = container.querySelector(".ks-cloze-target.is-masked") as HTMLElement;
    expect(firstMasked).not.toBeNull();
    fireEvent.click(firstMasked);
    expect(firstMasked.classList.contains("is-revealed")).toBe(true);
    expect(clozeStatus.textContent).toContain("已揭晓 1 /");

    fireEvent.click(screen.getByTestId("ks-cloze-reveal-all-btn"));
    expect(container.querySelectorAll(".ks-cloze-target.is-masked")).toHaveLength(0);

    fireEvent.click(screen.getByTestId("ks-cloze-reset-btn"));
    expect(container.querySelectorAll(".ks-cloze-target.is-revealed")).toHaveLength(0);
  });

  it("excludes zoom-hidden L2/L3 cloze targets from clozeCounts and Reveal All at L1", () => {
    const { container } = render(
      <KnowledgeSheetWorkbench
        materialId="rm_golden_phys_01"
        initialDeck={GOLDEN_DECK}
      />,
    );

    fireEvent.change(screen.getByTestId("ks-cloze-select"), {
      target: { value: "all" },
    });

    const parseCounts = () => {
      const text = screen.getByTestId("ks-cloze-status").textContent || "";
      const match = /已揭晓\s+(\d+)\s*\/\s*(\d+)/.exec(text);
      return match ? { revealed: Number(match[1]), total: Number(match[2]) } : { revealed: -1, total: -1 };
    };

    const l3Counts = parseCounts();
    expect(l3Counts.total).toBeGreaterThan(0);

    // Switch to L1: L2 redline cloze targets are hidden by ancestor [data-min-zoom="L2"]
    fireEvent.click(screen.getByTestId("ks-zoom-L1"));
    const l1Counts = parseCounts();
    expect(l1Counts.total).toBeGreaterThan(0);
    expect(l1Counts.total).toBeLessThan(l3Counts.total);

    // Reveal All at L1 only reveals L1-visible targets, leaving L2 targets unrevealed when returning to L3
    fireEvent.click(screen.getByTestId("ks-cloze-reveal-all-btn"));
    const l1AfterReveal = parseCounts();
    expect(l1AfterReveal.revealed).toBe(l1Counts.total);

    fireEvent.click(screen.getByTestId("ks-zoom-L3"));
    const l3AfterReturn = parseCounts();
    expect(l3AfterReturn.revealed).toBe(l1Counts.total);
    expect(l3AfterReturn.revealed).toBeLessThan(l3AfterReturn.total);
    expect(container.querySelectorAll('[data-min-zoom="L2"] .ks-cloze-target.is-masked').length).toBeGreaterThan(0);
  });

  it("preserves scrollTop safely on down-zoom without jumping to 0 when a centered child hides", () => {
    const { container } = render(
      <KnowledgeSheetWorkbench
        materialId="rm_golden_phys_01"
        initialDeck={GOLDEN_DECK}
      />,
    );

    const scroller = container.querySelector(".ks-stage-wrap") as HTMLDivElement;
    expect(scroller).not.toBeNull();
    Object.defineProperty(scroller, "clientHeight", { configurable: true, value: 400 });
    scroller.scrollTop = 260;
    scroller.getBoundingClientRect = () =>
      ({ top: 0, bottom: 400, left: 0, right: 1200, width: 1200, height: 400, x: 0, y: 0, toJSON: () => {} }) as DOMRect;

    const l1Ancestor = container.querySelector('[data-node-id="ks_mot_c_accel"]') as HTMLElement;
    const l2Child = container.querySelector('[data-node-id="ks_mot_l_accel_cor"]') as HTMLElement;
    expect(l1Ancestor).not.toBeNull();
    expect(l2Child).not.toBeNull();

    // Before zoom change: l2Child sits right at viewport center (top=180, height=40 -> center=200),
    // while l1Ancestor wraps it (top=140, height=180).
    l1Ancestor.getBoundingClientRect = () =>
      ({ top: 140, bottom: 320, left: 0, right: 800, width: 800, height: 180, x: 0, y: 140, toJSON: () => {} }) as DOMRect;
    l2Child.getBoundingClientRect = () =>
      ({ top: 180, bottom: 220, left: 0, right: 800, width: 800, height: 40, x: 0, y: 180, toJSON: () => {} }) as DOMRect;

    // Simulate l2Child collapsing to height 0 at L1 while l1Ancestor stays visible (shifts +20px)
    const stage = container.querySelector(".ks-sheet-stage") as HTMLElement;
    l1Ancestor.getBoundingClientRect = () =>
      ({
        top: stage.dataset.zoom === "L1" ? 160 : 140,
        bottom: 320,
        left: 0,
        right: 800,
        width: 800,
        height: 180,
        x: 0,
        y: stage.dataset.zoom === "L1" ? 160 : 140,
        toJSON: () => {},
      }) as DOMRect;
    l2Child.getBoundingClientRect = () =>
      ({
        top: stage.dataset.zoom === "L1" ? 0 : 180,
        bottom: stage.dataset.zoom === "L1" ? 0 : 220,
        left: 0,
        right: 800,
        width: 800,
        height: stage.dataset.zoom === "L1" ? 0 : 40,
        x: 0,
        y: stage.dataset.zoom === "L1" ? 0 : 180,
        toJSON: () => {},
      }) as DOMRect;

    fireEvent.click(screen.getByTestId("ks-zoom-L1"));

    // Anchored to visible l1Ancestor (+20px shift), NOT jumped backwards via hidden l2Child
    expect(scroller.scrollTop).toBe(280);
  });

  it("preserves dt_workspace via scopedUrl in REST and SSE transport calls", async () => {
    const fetchMock = vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/knowledge-sheets/stream")) {
        const sseBody = [
          ": ping\n\n",
          `event: skeleton\ndata: ${JSON.stringify({
            deck_id: "deck_sse_1",
            revision: 1,
            pages: [GOLDEN_DECK.pages[0]],
          })}\n\n`,
          `event: done\ndata: ${JSON.stringify({
            deck_id: "deck_sse_1",
            ai_base_rev: 1,
            elapsed_ms: 120,
          })}\n\n`,
        ].join("");
        return new Response(sseBody, {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        });
      }
      return new Response(JSON.stringify({ items: [] }), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    await listMaterialKnowledgeSheets("rm_a1b2c3d4e5f6", { workspaceId: "ws_42" });
    expect(String(fetchMock.mock.calls[0][0])).toContain(
      "/api/reading/materials/rm_a1b2c3d4e5f6/knowledge-sheets?dt_workspace=ws_42",
    );

    const onSkeleton = vi.fn();
    const onDone = vi.fn();
    await streamKnowledgeSheet(
      "rm_a1b2c3d4e5f6",
      { language: "zh" },
      { onSkeleton, onDone },
      { workspaceId: "ws_42" },
    );

    expect(String(fetchMock.mock.calls[1][0])).toContain(
      "/api/reading/materials/rm_a1b2c3d4e5f6/knowledge-sheets/stream?dt_workspace=ws_42",
    );
    expect(onSkeleton).toHaveBeenCalledTimes(1);
    expect(onDone).toHaveBeenCalledWith(
      expect.objectContaining({ deck_id: "deck_sse_1", ai_base_rev: 1 }),
    );
  });

  it("ExamCheatsheetModal fetches materials ONLY on upgrade button click, never on open", async () => {
    vi.spyOn(closedLoopApi, "generateExamCheatsheet").mockResolvedValue({
      title: "考前急救单",
      markdown: "# 急救单\n换元必换限",
      habits_count: 0,
      stubborn_count: 0,
      illusions_count: 0,
      weak_kps_count: 1,
    });
    const listMatSpy = vi.spyOn(readingApi, "listMaterials").mockResolvedValue([
      {
        material_id: "rm_a1b2c3d4e5f6",
        filename: "physics.pdf",
        unit: "page",
        unit_count: 120,
        mime: "application/pdf",
        title: "高中物理必修",
        byte_size: 1024,
        char_count: 5000,
        created_at: 1000,
        has_raw_view: true,
        render_mode: "pdf",
        extractor: "pdfium",
        annotation_count: 0,
      },
    ]);

    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ items: [] }), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetchMock);

    render(<ExamCheatsheetModal open onClose={vi.fn()} pathId="path_phys" />);

    expect(await screen.findByTestId("exam-cheatsheet-content")).toBeInTheDocument();
    // Zero material or knowledge-sheet requests on open!
    expect(listMatSpy).not.toHaveBeenCalled();
    expect(fetchMock).not.toHaveBeenCalled();

    // Now click upgrade button -> lazily loads Dialog & materials
    fireEvent.click(screen.getByTestId("cheatsheet-upgrade-knowledge-sheet-btn"));
    await waitFor(() => expect(listMatSpy).toHaveBeenCalledTimes(1));
  });

  it("ReadingConceptMapModal keeps tree default and opens lazy sheet tab + fullscreen toggle", async () => {
    vi.spyOn(readingWorkspaceApi, "fetchUnifiedBilinks").mockResolvedValue({
      incoming_notes: [],
      outgoing_notes: [],
      linked_mistakes: [],
    } as unknown as Awaited<ReturnType<typeof readingWorkspaceApi.fetchUnifiedBilinks>>);
    vi.spyOn(readingApi, "getMaterialConceptMap").mockResolvedValue({
      material_id: "rm_a1b2c3d4e5f6",
      title: "Physics",
      unit: "page",
      unit_count: 50,
      mode: "outline",
      has_ai_cache: false,
      generated_at: 1000,
      nodes: [
        {
          id: "n1",
          label: "Chapter 1",
          locator: 1,
          level: 1,
          parent_id: "root",
          annotation_count: 0,
          mistake_count: 0,
          summary: "Kinematics",
          kc_tags: [],
        },
      ],
      edges: [],
    });

    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ items: [] }), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetchMock);

    render(
      <ReadingConceptMapModal
        open
        materialId="rm_a1b2c3d4e5f6"
        materialTitle="Physics"
        currentLocator={1}
        onJumpToLocator={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    expect(await screen.findByTestId("concept-map-auto-tree")).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(([url]) => String(url).includes("knowledge-sheets")),
    ).toBe(false);

    fireEvent.click(screen.getByTestId("concept-map-view-sheet"));
    expect(await screen.findByTestId("knowledge-sheet-workbench")).toBeInTheDocument();

    expect(screen.queryByTestId("concept-map-fullscreen-toggle")).toBeNull();
    expect(screen.queryByTestId("concept-map-search-input")).toBeNull();
    const fsBtn = screen.getByTestId("ks-fullscreen-btn");
    fireEvent.click(fsBtn);
    expect(screen.getByTestId("reading-concept-map-modal").innerHTML).toContain(
      "max-w-[96vw]",
    );
  });
});

describe("Knowledge Sheet Engine V2", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    clearClientCache();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("applyOverridesToDeck synthesizes edits without mutating aiBase and handles empty redline deletion", () => {
    const baseCopy = JSON.parse(JSON.stringify(GOLDEN_DECK)) as KnowledgeSheetDeck;
    const firstNodeId = baseCopy.pages[0].nodes.find((n) => n.tier === "concept")!.id;
    const origTitle = baseCopy.pages[0].nodes.find((n) => n.id === firstNodeId)!.title;

    const synthesized = applyOverridesToDeck(baseCopy, {
      version: 2,
      pageOrder: ["pg_matrix", "pg_motion"],
      nodes: {
        [firstNodeId]: {
          titleOverride: "自定义核心概念",
          redlineOverride: "",
          pinnedMistakeIds: [42],
          figureOverride: {
            track: "user_manual",
            materialId: "rm_golden_phys_01",
            locator: 12,
            bboxNorm: [0.1, 0.2, 0.5, 0.6],
            placement: "right_rail",
            confidence: 1,
          },
        },
      },
    });

    // aiBase remains unmutated
    expect(baseCopy.pages[0].pageId).toBe("pg_motion");
    expect(baseCopy.pages[0].nodes.find((n) => n.id === firstNodeId)!.title).toBe(origTitle);

    // Synthesized reflects pageOrder, titleOverride, redline deletion, pinnedMistakeIds, figureOverride
    expect(synthesized.pages[0].pageId).toBe("pg_matrix");
    expect(synthesized.pages[1].pageId).toBe("pg_motion");
    const updatedNode = synthesized.pages[1].nodes.find((n) => n.id === firstNodeId)!;
    expect(updatedNode.title).toBe("自定义核心概念");
    expect(updatedNode.redline).toBeUndefined();
    expect(updatedNode.pinnedMistakeIds).toEqual([42]);
    expect(updatedNode.figureCrop?.track).toBe("user_manual");
  });

  it("supports inline double-click edit, Undo/Redo, and detachedOverrides recovery", async () => {
    const firstConcept = GOLDEN_DECK.pages[0].nodes.find((n) => n.tier === "concept")!;
    const deckWithDetached: KnowledgeSheetDeck = {
      ...JSON.parse(JSON.stringify(GOLDEN_DECK)),
      userOverrides: {
        version: 1,
        nodes: {},
        detachedOverrides: [
          {
            originalNodeId: "ks_old_deleted_1",
            originalTitle: "旧版手写批注",
            patch: { customNote: "注意边界条件" },
            detachedAt: "2026-12-10T00:00:00Z",
          },
        ],
      },
    };

    let persisted = deckWithDetached.userOverrides;
    const fetchMock = vi.fn().mockImplementation(async (_url: RequestInfo | URL, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : {};
      const nextOv = JSON.parse(JSON.stringify(persisted));
      nextOv.version++;
      if (body.detached_overrides) nextOv.detachedOverrides = body.detached_overrides;
      if (body.page_order) nextOv.pageOrder = body.page_order;
      if (body.detached_action?.action === "restore") {
        nextOv.detachedOverrides = [];
        nextOv.nodes[body.detached_action.target_node_id] = { customNote: "注意边界条件" };
      } else if (body.nodes) {
        for (const [nid, patch] of Object.entries(body.nodes)) {
          if (patch === null) delete nextOv.nodes[nid];
          else nextOv.nodes[nid] = patch;
        }
      }
      persisted = nextOv;
      const nextDeck = applyOverridesToDeck(GOLDEN_DECK, nextOv);
      return new Response(
        JSON.stringify({
          deck: nextDeck,
          user_overrides: nextOv,
          snapshots: [
            { snapshot_id: "snap_001", seq: 1, created_at: 1000, label: "inline_edit", override_count: 1 },
          ],
          heatmap_summary: {
            critical_nodes: 1,
            warning_nodes: 1,
            mastered_nodes: 1,
            unreviewed_nodes: 0,
            occlusion_alert_nodes: 0,
          },
          updated_at: 2000,
        }),
        { status: 200 },
      );
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <KnowledgeSheetWorkbench
        materialId="rm_golden_phys_01"
        initialDeck={deckWithDetached}
      />,
    );

    // Detached recovery banner visible
    expect(screen.getByTestId("ks-detached-banner")).toBeInTheDocument();

    // Double-click title -> edit -> Enter commits
    const titleSpan = screen.getByTestId(`ks-edit-title-${firstConcept.id}`);
    fireEvent.doubleClick(titleSpan);
    const input = screen.getByTestId(`ks-edit-title-${firstConcept.id}-input`) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "新概念标题" } });
    fireEvent.keyDown(input, { key: "Enter" });

    await waitFor(() => {
      expect(screen.getByTestId(`ks-edit-title-${firstConcept.id}`).textContent).toBe("新概念标题");
    });

    // Undo and Redo buttons enabled and functional
    const undoBtn = screen.getByTestId("ks-undo-btn") as HTMLButtonElement;
    expect(undoBtn.disabled).toBe(false);
    fireEvent.click(undoBtn);
    await waitFor(() => {
      expect((screen.getByTestId("ks-redo-btn") as HTMLButtonElement).disabled).toBe(false);
    });

    fireEvent.click(screen.getByTestId("ks-redo-btn"));
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([u]) => String(u).includes("/overrides"))).toBe(true);
    });

    // Restore detached override
    fireEvent.click(screen.getByTestId("ks-detached-restore-ks_old_deleted_1"));
    await waitFor(() => {
      expect(screen.queryByTestId("ks-detached-banner")).toBeNull();
    });
    fireEvent.click(screen.getByTestId("ks-undo-btn"));
    await waitFor(() => expect(screen.getByTestId("ks-detached-banner")).toBeInTheDocument());
    await waitFor(() => expect(persisted.detachedOverrides?.length).toBe(1));
  });

  it("supports Exam Cram Lens collapse/expand + Cloze combined state + stage cards + save outcome", async () => {
    const fetchMock = vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/stage-cards")) {
        return new Response(
          JSON.stringify({
            created_count: 2,
            deduplicated_count: 0,
            total_cards: 2,
            cards: [],
            over_daily_soft_cap: false,
            advisory: "",
          }),
          { status: 200 },
        );
      }
      if (url.includes("/save-outcome")) {
        return new Response(
          JSON.stringify({
            outcome_id: "out_ks_1",
            revision: 1,
            title: GOLDEN_DECK.title,
            links_indexed: 5,
            metadata: { artifact_kind: "knowledge_sheet" },
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ items: [] }), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    const { container } = render(
      <KnowledgeSheetWorkbench
        materialId="rm_golden_phys_01"
        initialDeck={GOLDEN_DECK}
      />,
    );

    const masteredNode = GOLDEN_DECK.pages[0].nodes.find(
      (n) => n.tier === "concept" && n.fsrsMetrics?.heatTier === "mastered",
    );
    const criticalNode = GOLDEN_DECK.pages[0].nodes.find(
      (n) => n.tier === "concept" && n.fsrsMetrics?.heatTier === "critical",
    );
    expect(masteredNode).toBeDefined();
    expect(criticalNode).toBeDefined();

    // Toggle Cram Lens + Cloze combined state
    fireEvent.click(screen.getByTestId("ks-cram-toggle-btn"));
    fireEvent.change(screen.getByTestId("ks-cloze-select"), { target: { value: "all" } });

    expect(container.querySelector(`[data-cram-collapsed="true"][data-node-id="${masteredNode!.id}"]`)).not.toBeNull();
    expect(container.querySelector(`[data-cram-critical="true"][data-node-id="${criticalNode!.id}"]`)).not.toBeNull();
    expect(screen.getByTestId("ks-cloze-status")).toBeInTheDocument();

    // Click collapsed mastered pill to expand
    fireEvent.click(screen.getByTestId(`ks-cram-pill-${masteredNode!.id}`));
    expect(container.querySelector(`[data-cram-collapsed="true"][data-node-id="${masteredNode!.id}"]`)).toBeNull();

    // Stage critical cards + Save to Learning Outcomes
    fireEvent.click(screen.getByTestId("ks-stage-critical-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("ks-staged-feedback")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId("ks-save-outcome-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("ks-outcome-feedback")).toBeInTheDocument();
    });
    expect(screen.getByTestId("ks-outcome-feedback").textContent).toContain("5");
  });

  it("FigurePickerPopover renders high, medium (0.60 scan candidate), and manual-crop tiers correctly", () => {
    const onSelect = vi.fn();
    const onOpenCrop = vi.fn();

    // 1. High confidence real crop
    const { rerender } = render(
      <FigurePickerPopover
        materialId="rm_test_1"
        nodeId="n_high"
        figureCrop={{
          track: "zero_vlm",
          materialId: "rm_test_1",
          locator: 4,
          bboxNorm: [0.1, 0.2, 0.6, 0.7],
          confidence: 0.91,
          caption: "Fig 1.2 Velocity",
          candidateAlternatives: [
            { locator: 4, bboxNorm: [0.2, 0.3, 0.7, 0.8], caption: "Alt fig" },
          ],
        }}
        onSelectFigure={onSelect}
        onOpenManualCrop={onOpenCrop}
      />,
    );

    const img = screen.getByTestId("ks-figure-crop-img") as HTMLImageElement;
    expect(img.getAttribute("src")).toContain("/api/reading/materials/rm_test_1/knowledge-sheets/figure-crop");
    expect(img.getAttribute("src")).toContain("dt_workspace=");
    fireEvent.click(screen.getByTestId("ks-fig-recrop-btn-n_high"));
    expect(onOpenCrop).toHaveBeenCalledWith(4);

    // 2. Medium confidence (0.60 Track A.5 scan candidate) -> 1-click candidate strip
    rerender(
      <FigurePickerPopover
        materialId="rm_test_1"
        nodeId="n_med"
        figureCrop={{
          track: "zero_vlm",
          materialId: "rm_test_1",
          locator: 7,
          bboxNorm: [0.15, 0.2, 0.8, 0.55],
          confidence: 0.6,
          candidateAlternatives: [
            { locator: 7, bboxNorm: [0.15, 0.2, 0.8, 0.55], caption: "Scan fig" },
          ],
        }}
        onSelectFigure={onSelect}
        onOpenManualCrop={onOpenCrop}
      />,
    );
    fireEvent.click(screen.getByTestId("ks-fig-candidates-btn-n_med"));
    const candBtn = screen.getByTestId("ks-fig-cand-n_med");
    fireEvent.click(candBtn);
    expect(onSelect).toHaveBeenCalledWith(
      expect.objectContaining({
        track: "zero_vlm",
        locator: 7,
        placement: "right_rail",
      }),
    );

    // 3. Unmatched / no figureCrop with locator -> manual crop trigger
    rerender(
      <FigurePickerPopover
        materialId="rm_test_1"
        nodeId="n_none"
        defaultLocator={9}
        onSelectFigure={onSelect}
        onOpenManualCrop={onOpenCrop}
      />,
    );
    fireEvent.click(screen.getByTestId("ks-fig-manual-btn-n_none"));
    expect(onOpenCrop).toHaveBeenCalledWith(9);
  });

  it("ManualCropModal clamps drag box to [0..1], supports page stepper, and emits user_manual FigureCropRef", () => {
    const onConfirm = vi.fn();
    const onClose = vi.fn();

    render(
      <ManualCropModal
        open
        materialId="rm_test_1"
        initialLocator={3}
        onConfirm={onConfirm}
        onClose={onClose}
      />,
    );

    expect(screen.getByTestId("ks-crop-page-label").textContent).toContain("3");
    fireEvent.click(screen.getByTestId("ks-crop-next-page"));
    expect(screen.getByTestId("ks-crop-page-label").textContent).toContain("4");

    const stage = screen.getByTestId("ks-crop-stage");
    stage.getBoundingClientRect = () =>
      ({ left: 100, top: 100, width: 200, height: 200, right: 300, bottom: 300, x: 100, y: 100, toJSON: () => {} }) as DOMRect;

    fireEvent.pointerDown(stage, { button: 0, clientX: 120, clientY: 140 });
    fireEvent.pointerMove(stage, { clientX: 260, clientY: 280 });
    fireEvent.pointerUp(stage, { clientX: 260, clientY: 280 });

    const confirmBtn = screen.getByTestId("ks-crop-confirm-btn") as HTMLButtonElement;
    expect(confirmBtn.disabled).toBe(false);
    fireEvent.click(confirmBtn);

    expect(onConfirm).toHaveBeenCalledWith({
      track: "user_manual",
      materialId: "rm_test_1",
      locator: 4,
      bboxNorm: [0.1, 0.2, 0.8, 0.9],
      placement: "right_rail",
      confidence: 1.0,
    });
  });

  it("BranchExpandPopover renders 409 OCC conflict banner with 1-click reload and budget split advisory", () => {
    const targetNode = GOLDEN_DECK.pages[0].nodes.find((n) => n.tier === "concept")!;
    const onExpand = vi.fn();
    const onReloadLatest = vi.fn();
    const onClose = vi.fn();

    render(
      <BranchExpandPopover
        open
        deck={GOLDEN_DECK}
        pageId={GOLDEN_DECK.pages[0].pageId}
        node={targetNode}
        clientAiRev={1}
        conflictRev={3}
        budgetWarning={{ overflow_ratio: 1.24, suggestion: "split_subpage" }}
        onExpand={onExpand}
        onReloadLatest={onReloadLatest}
        onClose={onClose}
      />,
    );

    const occBanner = screen.getByTestId("ks-occ-conflict-banner");
    expect(occBanner.textContent).toContain("3");
    expect(screen.getByTestId("ks-budget-split-advisory")).toBeInTheDocument();
    expect((screen.getByTestId("ks-expand-submit-btn") as HTMLButtonElement).disabled).toBe(true);

    fireEvent.click(screen.getByTestId("ks-occ-reload-btn"));
    expect(onReloadLatest).toHaveBeenCalledTimes(1);
  });

  it("passes dt_workspace via scopedUrl on all Wave 2 transport endpoints", async () => {
    const fetchMock = vi.fn().mockImplementation(async () =>
      new Response(JSON.stringify({ ok: true }), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await patchKnowledgeSheetOverrides(
      "rm_1",
      "deck_1",
      { nodes: { n1: { titleOverride: "T" } } },
      { workspaceId: "ws_v2" },
    );
    await resolveDetachedOverrides(
      "rm_1",
      "deck_1",
      { action: "clear_all" },
      { workspaceId: "ws_v2" },
    );
    await rollbackKnowledgeSheetSnapshot("rm_1", "deck_1",
      { snapshot_id: "snap_001", expected_seq: 1, expected_version: 2 }, { workspaceId: "ws_v2" });
    await expandKnowledgeSheetBranch(
      "rm_1",
      "deck_1",
      {
        page_id: "pg_1",
        target_node_id: "n1",
        instruction: "more examples",
        client_ai_rev: 1,
      },
      { workspaceId: "ws_v2" },
    );
    await stageKnowledgeSheetCards(
      "rm_1",
      "deck_1",
      {
        items: [
          {
            node_id: "n1",
            item_kind: "node",
            question: "Q",
            correct_answer: "A",
          },
        ],
      },
      { workspaceId: "ws_v2" },
    );
    await saveKnowledgeSheetOutcome(
      "rm_1",
      "deck_1",
      { title: "Outcome", include_clozes: true },
      { workspaceId: "ws_v2" },
    );

    const calledUrls = fetchMock.mock.calls.map(([u]) => String(u));
    expect(calledUrls).toHaveLength(6);
    for (const url of calledUrls) {
      expect(url).toContain("dt_workspace=ws_v2");
    }
    expect(calledUrls[0]).toContain("/knowledge-sheets/deck_1/overrides");
    expect(calledUrls[2]).toContain("/knowledge-sheets/deck_1/snapshots/rollback");
    expect(calledUrls[3]).toContain("/knowledge-sheets/deck_1/expand-branch");
    expect(calledUrls[4]).toContain("/knowledge-sheets/deck_1/stage-cards");
    expect(calledUrls[5]).toContain("/knowledge-sheets/deck_1/save-outcome");

    const cropUrl = buildFigureCropUrl(
      "rm_1",
      { track: "zero_vlm", locator: 5, bboxNorm: [0.1, 0.2, 0.3, 0.4] },
      "ws_v2",
    );
    expect(cropUrl).toContain("/api/reading/materials/rm_1/knowledge-sheets/figure-crop");
    expect(cropUrl).toContain("dt_workspace=ws_v2");

    const unitUrl = buildUnitPageRenderUrl("rm_1", 5, "ws_v2");
    expect(unitUrl).toContain("/api/reading/materials/rm_1/units/5/render");
    expect(unitUrl).toContain("dt_workspace=ws_v2");
  });

  it("FigureCropRenderer uses loading=eager in print mode (eager/isPrintMode) and loading=lazy by default", () => {
    const fig = {
      track: "zero_vlm" as const,
      materialId: "rm_test_1",
      locator: 6,
      bboxNorm: [0.1, 0.2, 0.5, 0.6] as [number, number, number, number],
      confidence: 0.9,
      caption: "Fig 6",
    };

    const { rerender } = render(
      <FigureCropRenderer figureCrop={fig} materialId="rm_test_1" />,
    );
    expect(screen.getByTestId("ks-figure-crop-img")).toHaveAttribute("loading", "lazy");

    rerender(<FigureCropRenderer figureCrop={fig} materialId="rm_test_1" eager />);
    expect(screen.getByTestId("ks-figure-crop-img")).toHaveAttribute("loading", "eager");

    rerender(<FigureCropRenderer figureCrop={{ ...fig, confidence: 0.6 }} materialId="rm_test_1" isPrintMode />);
    expect(screen.queryByRole("img")).toBeNull();
    rerender(<FigureCropRenderer figureCrop={fig} materialId="rm_test_1" isPrintMode />);
    expect(screen.getByTestId("ks-figure-crop-img")).toHaveAttribute("loading", "eager");

    const printDeck: KnowledgeSheetDeck = {
      ...JSON.parse(JSON.stringify(GOLDEN_DECK)),
      pages: [
        {
          ...GOLDEN_DECK.pages[0],
          nodes: GOLDEN_DECK.pages[0].nodes.map((n, idx) =>
            idx === 2 ? { ...n, figureCrop: fig } : n,
          ),
        },
      ],
    };
    render(
      <KnowledgeSheetPageRenderer
        deck={printDeck}
        page={printDeck.pages[0]}
        pageIndex={0}
        totalPages={1}
        zoomLevel="L3"
        clozeMode="none"
        revealedClozeIds={new Set()}
        onToggleCloze={vi.fn()}
        materialId="rm_test_1"
        isPrintMode
      />,
    );
    const imgs = screen.getAllByTestId("ks-figure-crop-img");
    expect(imgs.some((el) => el.getAttribute("loading") === "eager")).toBe(true);
  });

  it("adoptProtectedSuggestion merges editedSlots without clobbering existing slots and skips empty suggestions", async () => {
    const targetNode = GOLDEN_DECK.pages[0].nodes.find(
      (n) => n.tier === "concept" && n.slots?.features?.length,
    )!;
    const existingFeatures = [...(targetNode.slots?.features ?? [])];
    expect(existingFeatures.length).toBeGreaterThan(0);

    // Empty slot_patch / empty title should be ignored by extractProtectedSuggestions
    const emptyExtracted = extractProtectedSuggestions({
      patch_id: "pat_empty",
      deck_id: GOLDEN_DECK.deckId,
      base_ai_rev: 1,
      new_ai_rev: 2,
      target_node_id: targetNode.id,
      ops: [
        {
          op: "update_node_slots",
          page_id: GOLDEN_DECK.pages[0].pageId,
          node_id: targetNode.id,
          slot_patch: { slots: { specialCases: [] } },
        },
      ],
      inverse_ops: [],
      protected_override_ids: [targetNode.id],
      budget_warning: { overflow_ratio: 0.9, suggestion: "none" },
      verification: { katex_errors: 0, unverified_anchors: 0, sympy_checked: 0 },
      deck: GOLDEN_DECK,
      heatmap_summary: { critical_nodes: 0, warning_nodes: 0, mastered_nodes: 0, unreviewed_nodes: 0 },
    });
    expect(emptyExtracted[targetNode.id]).toBeUndefined();

    const fetchMock = vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const body = init?.body ? JSON.parse(String(init.body)) : {};
      if (url.includes("/expand-branch")) {
        return new Response(
          JSON.stringify({
            patch_id: "pat_1",
            deck_id: GOLDEN_DECK.deckId,
            base_ai_rev: 1,
            new_ai_rev: 2,
            target_node_id: targetNode.id,
            ops: [
              {
                op: "update_node_slots",
                page_id: GOLDEN_DECK.pages[0].pageId,
                node_id: targetNode.id,
                slot_patch: {
                  slots: { specialCases: ["临界特例：v=0"] },
                },
              },
            ],
            inverse_ops: [],
            protected_override_ids: [targetNode.id],
            budget_warning: { overflow_ratio: 0.95, suggestion: "none" },
            verification: { katex_errors: 0, unverified_anchors: 0, sympy_checked: 0 },
            deck: { ...GOLDEN_DECK, aiBaseRev: 2 },
            heatmap_summary: { critical_nodes: 0, warning_nodes: 0, mastered_nodes: 0, unreviewed_nodes: 0 },
          }),
          { status: 200 },
        );
      }
      if (url.includes("/overrides")) {
        const nextOv = {
          version: 2,
          nodes: { [targetNode.id]: body.nodes[targetNode.id] },
        };
        return new Response(
          JSON.stringify({
            deck: applyOverridesToDeck(GOLDEN_DECK, nextOv),
            user_overrides: nextOv,
            snapshots: [],
            heatmap_summary: { critical_nodes: 0, warning_nodes: 0, mastered_nodes: 0, unreviewed_nodes: 0 },
            updated_at: 3000,
          }),
          { status: 200 },
        );
      }
      return new Response("{}", { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    function Harness() {
      const ov = useSheetOverrides({
        materialId: "rm_golden_phys_01",
        initialDeck: GOLDEN_DECK,
      });
      if (!ov.deck) return null;
      return (
        <div>
          <button
            type="button"
            data-testid="harness-expand"
            onClick={() =>
              void ov.expandBranch({
                page_id: GOLDEN_DECK.pages[0].pageId,
                target_node_id: targetNode.id,
                instruction: "add special case",
                client_ai_rev: 1,
              })
            }
          >
            expand
          </button>
          <KnowledgeSheetPageRenderer
            deck={ov.deck}
            page={ov.deck.pages[0]}
            pageIndex={0}
            totalPages={1}
            zoomLevel="L3"
            clozeMode="none"
            revealedClozeIds={new Set()}
            onToggleCloze={vi.fn()}
            protectedSuggestions={ov.protectedSuggestions}
            onAdoptAiSuggestion={(id) => void ov.adoptProtectedSuggestion(id)}
          />
        </div>
      );
    }

    render(<Harness />);
    fireEvent.click(screen.getByTestId("harness-expand"));
    await waitFor(() => {
      expect(screen.getByTestId(`ks-ai-suggestion-preview-${targetNode.id}`)).toBeInTheDocument();
    });
    expect(screen.getByTestId(`ks-ai-suggestion-preview-${targetNode.id}`).textContent).toContain(
      "临界特例：v=0",
    );

    fireEvent.click(screen.getByTestId(`ks-adopt-ai-${targetNode.id}`));
    await waitFor(() => {
      expect(screen.queryByTestId(`ks-ai-suggestion-${targetNode.id}`)).toBeNull();
    });

    const patchCall = fetchMock.mock.calls.find(([u]) => String(u).includes("/overrides"));
    expect(patchCall).toBeDefined();
    const patchBody = JSON.parse(String(patchCall![1]?.body));
    const adoptedSlots = patchBody.nodes[targetNode.id].editedSlots;
    expect(adoptedSlots.features).toEqual(existingFeatures);
    expect(adoptedSlots.specialCases).toContain("临界特例：v=0");
  });
});

describe("Knowledge Sheet Engine V3", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    clearClientCache();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("computePathwaySugiyamaLayout handles cycles, LR/TB directions, and produces finite SVG paths", () => {
    const empty = computePathwaySugiyamaLayout([], []);
    expect(empty.nodes.size).toBe(0);
    expect(empty.edges).toEqual([]);
    expect(Number.isFinite(empty.width)).toBe(true);

    const nodes = [
      { id: "r", parentId: null, orderIndex: 0, tier: "root" as const, zoomLevel: "L1" as const, title: "Root" },
      { id: "fe", parentId: "r", orderIndex: 1, tier: "species" as const, zoomLevel: "L1" as const, title: "$Fe$" },
      { id: "fe2", parentId: "fe", orderIndex: 2, tier: "species" as const, zoomLevel: "L1" as const, title: "$Fe^{2+}$" },
      { id: "fe3", parentId: "fe2", orderIndex: 3, tier: "species" as const, zoomLevel: "L1" as const, title: "$Fe^{3+}$" },
    ];
    const edges = [
      { id: "e1", source: "fe", target: "fe2", kind: "transforms" as const, conditionLabel: "H+" },
      { id: "e2", source: "fe2", target: "fe3", kind: "transforms" as const, conditionLabel: "Cl2" },
      { id: "e_back", source: "fe3", target: "fe2", kind: "cross_link" as const, conditionLabel: "Fe 还原" },
    ];

    const lr = computePathwaySugiyamaLayout(nodes, edges, { direction: "LR" });
    expect(lr.nodes.has("r")).toBe(false);
    expect(lr.nodes.get("fe")?.layer).toBe(0);
    expect(lr.nodes.get("fe2")?.layer).toBe(1);
    expect(lr.nodes.get("fe3")?.layer).toBe(2);
    expect(lr.edges.find((e) => e.id === "e_back")?.isBackEdge).toBe(true);
    for (const e of lr.edges) {
      expect(e.pathD).not.toContain("NaN");
      expect(e.pathD).toContain(" C ");
      expect(Number.isFinite(e.labelPos.x)).toBe(true);
      expect(Number.isFinite(e.labelPos.y)).toBe(true);
    }

    const tb = computePathwaySugiyamaLayout(nodes, edges, { direction: "TB" });
    expect(tb.nodes.get("fe3")!.y).toBeGreaterThan(tb.nodes.get("fe")!.y);
    for (const e of tb.edges) {
      expect(e.pathD).not.toContain("NaN");
    }
  });

  it("renders DecisionRouterView, PathwayWebView, and ChronoCausalLaneView with Cloze, FSRS, SymPy badges, and zero raw $ leaks", () => {
    const v3Deck: KnowledgeSheetDeck = {
      schemaVersion: "1.0.0",
      deckId: "ksd_v3_test",
      title: "全学科 6 原型测试图集",
      subjectId: "h_chem",
      language: "zh",
      sources: [
        { materialId: "rm_main", title: "主教材", role: "textbook", authorityWeight: 1.0, unitCount: 10 },
        { materialId: "rm_ppt", title: "名师课件", role: "slides", authorityWeight: 0.8, unitCount: 5 },
      ],
      atlasOverviewPageId: "pg_atlas_overview",
      userOverrides: { version: 1, nodes: {} },
      pages: [
        {
          pageId: "pg_atlas_overview",
          pageOrder: 0,
          title: "总纲鸟瞰",
          primaryArchetype: "brace_taxonomy",
          aspectTarget: "a4_landscape",
          nodes: [
            { id: "ov_r", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "总纲" },
            {
              id: "ks_ov_jump_pg_dec",
              parentId: "ov_r",
              orderIndex: 0,
              tier: "pillar",
              zoomLevel: "L1",
              title: "审题决策路由",
              subtitle: "Page 1 -> pg_dec",
              formulas: [{ id: "f_ov1", latex: "F_{net} = ma", isCoreLaw: true }],
            },
            {
              id: "ks_ov_jump_pg_pw",
              parentId: "ov_r",
              orderIndex: 1,
              tier: "pillar",
              zoomLevel: "L1",
              title: "铁三角转化网",
              subtitle: "Page 2 -> pg_pw",
            },
            {
              id: "ks_ov_jump_pg_ch",
              parentId: "ov_r",
              orderIndex: 2,
              tier: "pillar",
              zoomLevel: "L1",
              title: "时空因果泳道",
              subtitle: "Page 3 -> pg_ch",
            },
          ],
          edges: [],
        },
        {
          pageId: "pg_dec",
          pageOrder: 1,
          title: "力学决策路由",
          primaryArchetype: "decision_router",
          aspectTarget: "a4_landscape",
          pageSpan: [1, 4],
          layoutConfig: { direction: "TB", maxDepth: 4 },
          nodes: [
            { id: "d_r", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "力学解题" },
            {
              id: "d_cond",
              parentId: "d_r",
              orderIndex: 1,
              tier: "decision",
              zoomLevel: "L1",
              title: "系统合外力是否为零",
              conditionBadge: { lines: ["$\\Sigma F = 0$ ?"], clozeable: true },
              examTags: ["classroom_emphasis", "high_freq"],
              fsrsMetrics: { heatTier: "critical", examRetrievability: 0.42, mistakeCount: 2 },
            },
            {
              id: "d_yes",
              parentId: "d_cond",
              orderIndex: 2,
              tier: "law",
              zoomLevel: "L1",
              title: "动量守恒",
              formulas: [{ id: "f_dec1", latex: "p_1 + p_2 = p_1' + p_2'", isCoreLaw: true, clozeable: true }],
              redline: { text: "仅合外力为零或内力远大于外力时成立", clozeable: true },
              microExample: {
                title: "碰撞微例题",
                stem: "计算 $2 \\times 3 = 6$",
                solutionSteps: ["$p = 6$"],
                sympyVerified: "verified",
              },
            },
            {
              id: "d_no",
              parentId: "d_cond",
              orderIndex: 3,
              tier: "corollary",
              zoomLevel: "L1",
              title: "动能定理",
              fsrsMetrics: { heatTier: "mastered", examRetrievability: 0.95 },
            },
          ],
          edges: [
            { id: "ed_y", source: "d_cond", target: "d_yes", kind: "decision_yes", conditionLabel: "是 ($\\Sigma F=0$)", clozeable: true },
            { id: "ed_n", source: "d_cond", target: "d_no", kind: "decision_no", conditionLabel: "否 ($\\Sigma F \\neq 0$)", clozeable: true },
          ],
        },
        {
          pageId: "pg_pw",
          pageOrder: 2,
          title: "铁三角转化网",
          primaryArchetype: "pathway_web",
          aspectTarget: "a4_landscape",
          pageSpan: [5, 8],
          layoutConfig: { direction: "LR", elkAlgorithm: "layered" },
          nodes: [
            { id: "p_r", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "铁元素价态" },
            {
              id: "sp_fe",
              parentId: "p_r",
              orderIndex: 1,
              tier: "species",
              zoomLevel: "L1",
              title: "$Fe$",
              sourceAnchors: [{ materialId: "rm_note", locator: 5, quote: "单质铁", groundingType: "user_note" }],
            },
            {
              id: "sp_fe2",
              parentId: "sp_fe",
              orderIndex: 2,
              tier: "species",
              zoomLevel: "L1",
              title: "$Fe^{2+}$",
              microExample: {
                title: "误算示例",
                stem: "2 * 20 = 16",
                solutionSteps: ["检查系数"],
                sympyVerified: "flagged",
              },
            },
            { id: "sp_fe3", parentId: "sp_fe2", orderIndex: 3, tier: "species", zoomLevel: "L1", title: "$Fe^{3+}$" },
          ],
          edges: [
            { id: "ep1", source: "sp_fe", target: "sp_fe2", kind: "transforms", conditionLabel: "$H^+$", clozeable: true },
            { id: "ep2", source: "sp_fe2", target: "sp_fe3", kind: "transforms", conditionLabel: "$Cl_2$", bidirectional: false },
            { id: "ep3", source: "sp_fe3", target: "sp_fe2", kind: "cross_link", conditionLabel: "$Fe$ 还原" },
          ],
        },
        {
          pageId: "pg_ch",
          pageOrder: 3,
          title: "时空观演进泳道",
          primaryArchetype: "chrono_causal_lane",
          aspectTarget: "a4_landscape",
          pageSpan: [9, 12],
          layoutConfig: {
            direction: "LR",
            lanes: [
              { laneId: "lane_c", label: "经典力学", timeMarker: "1687" },
              { laneId: "lane_r", label: "相对论", timeMarker: "1905" },
            ],
          },
          nodes: [
            { id: "c_r", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "时空演进" },
            { id: "m1", parentId: "c_r", orderIndex: 1, tier: "milestone", laneId: "lane_c", zoomLevel: "L1", title: "牛顿三定律" },
            { id: "m2", parentId: "c_r", orderIndex: 2, tier: "milestone", laneId: "lane_c", zoomLevel: "L1", title: "万有引力" },
            { id: "m3", parentId: "c_r", orderIndex: 3, tier: "milestone", laneId: "lane_r", zoomLevel: "L1", title: "狭义相对论" },
          ],
          edges: [
            { id: "ec1", source: "m1", target: "m2", kind: "causal_next", conditionLabel: "向心力推导", clozeable: true },
            { id: "ec2", source: "m2", target: "m3", kind: "cross_link", conditionLabel: "光速不变修正" },
          ],
        },
      ],
    };

    const { container } = render(
      <KnowledgeSheetWorkbench materialId="rm_main" initialDeck={v3Deck} />,
    );

    // AtlasOverviewBar & Source Role Badges rendered
    expect(screen.getByTestId("ks-atlas-overview-bar")).toBeInTheDocument();
    expect(screen.getByTestId("ks-atlas-overview-tab")).toBeInTheDocument();
    expect(screen.getByTestId("ks-source-role-badges")).toBeInTheDocument();

    // Case A Page 0 jump capsule (childless L1 pillar) -> jump to pg_dec
    fireEvent.click(screen.getByTestId("ks-atlas-jump-pg_dec"));
    expect(screen.getByTestId("ks-archetype-decision-router")).toBeInTheDocument();
    expect(container.querySelector('[data-atlas-highlighted="true"][data-active-page="pg_dec"]')).not.toBeNull();
    expect(container.textContent).toContain("课堂强调");
    expect(container.textContent).toContain("SymPy 验算通过");
    expect(screen.getByTestId("ks-sympy-badge-d_yes")).toHaveAttribute("data-sympy-status", "verified");
    expect(container.textContent).not.toMatch(/\$[^$]+\$/);

    // Enable Cloze on DecisionRouter edge & verify cloze masking works
    fireEvent.change(screen.getByTestId("ks-cloze-select"), { target: { value: "redlines" } });
    expect(container.querySelectorAll(".ks-edge-capsule .ks-cloze-target.is-masked").length).toBeGreaterThanOrEqual(2);
    fireEvent.change(screen.getByTestId("ks-cloze-select"), { target: { value: "none" } });

    // Switch to PathwayWebView
    fireEvent.click(screen.getByTestId("ks-page-tab-pg_pw"));
    expect(screen.getByTestId("ks-archetype-pathway-web")).toBeInTheDocument();
    expect(container.querySelectorAll(".ks-pathway-edge-path").length).toBe(3);
    expect(container.querySelectorAll(".ks-pathway-edge-path.is-dashed").length).toBeGreaterThanOrEqual(1);
    // One-way Cl2 oxidation must NEVER render a double-headed arrow (marker-start)
    expect(container.querySelector('[data-route="ep2"]')?.getAttribute("marker-start")).toBeNull();
    expect(container.querySelector('[data-route="ep2"]')?.getAttribute("marker-end")).toBeTruthy();
    expect(screen.getByTestId("ks-sympy-badge-sp_fe2")).toHaveAttribute("data-sympy-status", "flagged");
    expect(container.textContent).toContain("笔记锚点");
    expect(container.textContent).not.toMatch(/\$[^$]+\$/);

    // Switch to ChronoCausalLaneView
    fireEvent.click(screen.getByTestId("ks-page-tab-pg_ch"));
    expect(screen.getByTestId("ks-archetype-chrono-causal-lane")).toBeInTheDocument();
    expect(container.querySelector('[data-lane-id="lane_c"]')).not.toBeNull();
    expect(container.querySelector('[data-lane-id="lane_r"]')).not.toBeNull();
    expect(container.textContent).toContain("1687");
    expect(container.textContent).toContain("向心力推导");
    expect(container.textContent).toContain("光速不变修正");
    expect(container.textContent).not.toMatch(/\$[^$]+\$/);
  });

  it("supports Page 0 Case B grouped L2 jump capsules (>5 topic pages)", () => {
    const topicPages = Array.from({ length: 6 }, (_, i) => ({
      pageId: `pg_t_${i + 1}`,
      pageOrder: i + 1,
      title: `专题 ${i + 1}`,
      primaryArchetype: "brace_taxonomy" as const,
      aspectTarget: "a4_landscape" as const,
      nodes: [
        { id: `r_${i}`, parentId: null, orderIndex: 0, tier: "root" as const, zoomLevel: "L1" as const, title: `专题 ${i + 1}` },
      ],
      edges: [],
    }));

    const caseBDeck: KnowledgeSheetDeck = {
      schemaVersion: "1.0.0",
      deckId: "ksd_case_b",
      title: "长书图集",
      subjectId: "h_phys",
      language: "zh",
      sources: [{ materialId: "rm_long", role: "textbook", unitCount: 210 }],
      atlasOverviewPageId: "pg_atlas_overview",
      userOverrides: { version: 1, nodes: {} },
      pages: [
        {
          pageId: "pg_atlas_overview",
          pageOrder: 0,
          title: "长书总纲",
          primaryArchetype: "brace_taxonomy",
          aspectTarget: "a4_landscape",
          nodes: [
            { id: "b_r", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "长书总纲" },
            { id: "ks_ov_grp_1", parentId: "b_r", orderIndex: 0, tier: "pillar", zoomLevel: "L1", title: "篇1·基础" },
            {
              id: "ks_ov_jump_pg_t_6",
              parentId: "ks_ov_grp_1",
              orderIndex: 0,
              tier: "concept",
              zoomLevel: "L1",
              title: "专题 6",
              subtitle: "p.180-210 -> pg_t_6",
            },
          ],
          edges: [],
        },
        ...topicPages,
      ],
    };

    const onSelect = vi.fn();
    render(<AtlasOverviewBar deck={caseBDeck} activePageIndex={0} onSelectPage={onSelect} />);
    expect(screen.getByTestId("ks-page-tab-pg_t_6")).toBeInTheDocument();

    cleanup();
    const { container } = render(
      <KnowledgeSheetWorkbench materialId="rm_long" initialDeck={caseBDeck} />,
    );
    expect(container.textContent).not.toContain("-> pg_t_6");
    expect(container.textContent).toContain("p.180-210");
    fireEvent.click(screen.getByTestId("ks-atlas-jump-pg_t_6"));
    expect(container.querySelector('[data-active-page="pg_t_6"]')).not.toBeNull();
  });

  it("lazily fetches materials only when multi-source drawer opens and passes extra_sources & preferred_archetype", async () => {
    const listMatSpy = vi.spyOn(readingApi, "listMaterials").mockResolvedValue([
      {
        material_id: "rm_primary",
        filename: "main.pdf",
        unit: "page",
        unit_count: 20,
        mime: "application/pdf",
        title: "主教材",
        byte_size: 100,
        char_count: 500,
        created_at: 1000,
        has_raw_view: true,
        render_mode: "pdf",
        extractor: "pdfium",
        annotation_count: 0,
      },
      {
        material_id: "rm_slides_extra",
        filename: "slides.pdf",
        unit: "slide",
        unit_count: 15,
        mime: "application/pdf",
        title: "课堂 PPT",
        byte_size: 100,
        char_count: 400,
        created_at: 1001,
        has_raw_view: true,
        render_mode: "pdf",
        extractor: "pdfium",
        annotation_count: 0,
      },
    ]);

    const fetchMock = vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/knowledge-sheets/stream")) {
        return new Response(
          `event: done\ndata: ${JSON.stringify({ deck_id: "d1", ai_base_rev: 1, elapsed_ms: 10 })}\n\n`,
          { status: 200, headers: { "Content-Type": "text/event-stream" } },
        );
      }
      return new Response(JSON.stringify({ items: [] }), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<KnowledgeSheetWorkbench materialId="rm_primary" initialDeck={GOLDEN_DECK} />);

    // Must NOT fetch materials on initial mount
    expect(listMatSpy).not.toHaveBeenCalled();

    // Open multi-source panel -> lazily calls listMaterials
    fireEvent.click(screen.getByTestId("ks-multisource-toggle-btn"));
    expect(screen.getByTestId("ks-multisource-panel")).toBeInTheDocument();
    await waitFor(() => expect(listMatSpy).toHaveBeenCalledTimes(1));

    const extraRow = await screen.findByTestId("ks-extra-source-rm_slides_extra");
    const checkbox = extraRow.querySelector('input[type="checkbox"]') as HTMLInputElement;
    fireEvent.click(checkbox);

    fireEvent.change(screen.getByTestId("ks-archetype-select"), {
      target: { value: "pathway_web" },
    });

    fireEvent.click(screen.getByTestId("ks-generate-btn"));
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([u]) => String(u).includes("/stream"))).toBe(true);
    });

    const streamCall = fetchMock.mock.calls.find(([u]) => String(u).includes("/stream"))!;
    const reqBody = JSON.parse(String(streamCall[1]?.body));
    expect(reqBody.preferred_archetype).toBe("pathway_web");
    expect(reqBody.extra_sources).toEqual([
      { material_id: "rm_slides_extra", role: "slides" },
    ]);
  });

  it("keeps edits when the parent supplies equivalent export defaults again", () => {
    const modal = (formula: string) => (
      <InfographicExportModal
        open
        onClose={vi.fn()}
        disableAutoHydrate
        defaultFormulas={[formula]}
        defaultTraps={[]}
      />
    );
    const view = render(modal("v = a t"));
    const input = screen.getByTestId("infographic-formulas-input");
    fireEvent.change(input, { target: { value: "v = v0 + a t" } });
    view.rerender(modal("v = a t"));
    expect(input).toHaveValue("v = v0 + a t");
    view.rerender(modal("p = m v"));
    expect(input).toHaveValue("p = m v");
  });

  it("opens InfographicExportModal prefilled from KnowledgeSheetWorkbench without calling generateExamCheatsheet", async () => {
    const genCheatSpy = vi.spyOn(closedLoopApi, "generateExamCheatsheet");
    const statsSpy = vi.spyOn(closedLoopApi, "fetchClosedLoopStats");

    render(
      <KnowledgeSheetWorkbench materialId="rm_golden_phys_01" initialDeck={GOLDEN_DECK} />,
    );

    fireEvent.click(screen.getByTestId("ks-export-infographic-btn"));
    expect(await screen.findByTestId("infographic-export-modal")).toBeInTheDocument();
    expect(screen.getByTestId("infographic-preview-svg")).toBeInTheDocument();

    const titleInput = screen.getByTestId("infographic-title-input") as HTMLInputElement;
    const formulasInput = screen.getByTestId("infographic-formulas-input") as HTMLTextAreaElement;
    const trapsInput = screen.getByTestId("infographic-traps-input") as HTMLTextAreaElement;

    expect(titleInput.value).toBe(GOLDEN_DECK.pages[0].title);
    expect(formulasInput.value.length).toBeGreaterThan(0);
    expect(trapsInput.value.length).toBeGreaterThan(0);
    expect(genCheatSpy).not.toHaveBeenCalled();
    expect(statsSpy).not.toHaveBeenCalled();

    // Empty defaultTraps with disableAutoHydrate keeps trapsText empty without injecting calculus placeholders
    cleanup();
    render(
      <InfographicExportModal
        open
        onClose={vi.fn()}
        disableAutoHydrate
        defaultTitle="无红线专题"
        defaultFormulas={["$a = b$"]}
        defaultTraps={[]}
        defaultMasteryPct={80}
      />,
    );
    expect((screen.getByTestId("infographic-traps-input") as HTMLTextAreaElement).value).toBe("");
    expect(screen.getByTestId("infographic-preview-svg").innerHTML).not.toContain("Do not drop constant C");
  });

  it("computePathwaySugiyamaLayout handles adversarial cyclic, disconnected, and dense graphs with finite coordinates", () => {
    const mkNode = (id: string, orderIndex = 0, tier: "root" | "species" = "species") => ({
      id,
      parentId: "r0",
      orderIndex,
      tier,
      zoomLevel: "L1" as const,
      title: id,
    });
    const mkEdge = (id: string, source: string, target: string, kind: "transforms" | "cross_link" = "transforms") => ({
      id,
      source,
      target,
      kind,
    });

    const cases = [
      { nodes: [], edges: [], expectedNodes: 0 },
      { nodes: [mkNode("r0", 0, "root")], edges: [], expectedNodes: 1 },
      { nodes: [mkNode("A", 0)], edges: [mkEdge("e_self", "A", "A")], expectedNodes: 1 },
      { nodes: [mkNode("A", 0), mkNode("B", 1)], edges: [mkEdge("e1", "A", "B"), mkEdge("e2", "B", "A")], expectedNodes: 2 },
      {
        nodes: ["A", "B", "C", "D", "E"].map((id, i) => mkNode(id, i)),
        edges: [
          mkEdge("e1", "A", "B"),
          mkEdge("e2", "B", "C"),
          mkEdge("e3", "C", "D"),
          mkEdge("e4", "D", "E"),
          mkEdge("e5", "E", "A"),
        ],
        expectedNodes: 5,
      },
      {
        nodes: ["I1", "I2", "C1", "C2", "C3", "D1", "D2"].map((id, i) => mkNode(id, i)),
        edges: [mkEdge("e1", "C1", "C2"), mkEdge("e2", "C2", "C3"), mkEdge("e3", "C3", "C1"), mkEdge("e4", "D1", "D2")],
        expectedNodes: 7,
      },
      {
        nodes: Array.from({ length: 30 }, (_, i) => mkNode(`S_${i}`, i)),
        edges: Array.from({ length: 120 }, (_, i) => {
          const s = i % 30;
          const t = (s + 1 + (i % 7)) % 30;
          return mkEdge(`ed_${i}`, `S_${s}`, `S_${t}`, i % 3 === 0 ? "cross_link" : "transforms");
        }),
        expectedNodes: 30,
      },
    ];

    for (const c of cases) {
      for (const direction of ["LR", "TB"] as const) {
        const res = computePathwaySugiyamaLayout(c.nodes, c.edges, { direction });
        expect(Number.isFinite(res.width) && res.width > 0).toBe(true);
        expect(Number.isFinite(res.height) && res.height > 0).toBe(true);
        expect(res.nodes.size).toBe(c.expectedNodes);
        for (const n of res.nodes.values()) {
          expect(Number.isFinite(n.x) && n.x >= 0).toBe(true);
          expect(Number.isFinite(n.y) && n.y >= 0).toBe(true);
        }
        for (const e of res.edges) {
          expect(e.pathD).not.toMatch(/NaN|Infinity|undefined/);
          expect(Number.isFinite(e.labelPos.x)).toBe(true);
          expect(Number.isFinite(e.labelPos.y)).toBe(true);
        }
      }
    }
  });

  it("renders KaTeX without raw $ leaks in CramCollapsedPill, Chrono cross-lane badges, and root banners", () => {
    const mathDeck: KnowledgeSheetDeck = {
      schemaVersion: "1.0.0",
      deckId: "ksd_math_leak_guard",
      title: "KaTeX 渲染防泄漏",
      subjectId: "h_chem",
      language: "zh",
      sources: [{ materialId: "rm_m", role: "textbook", unitCount: 3 }],
      atlasOverviewPageId: null,
      userOverrides: { version: 1, nodes: {} },
      pages: [
        {
          pageId: "pg_pw_cram",
          pageOrder: 0,
          title: "离子转化",
          primaryArchetype: "pathway_web",
          aspectTarget: "a4_landscape",
          nodes: [
            { id: "r_pw", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "$Fe^{2+}$ / $Fe^{3+}$ 转化" },
            {
              id: "sp_mastered",
              parentId: "r_pw",
              orderIndex: 1,
              tier: "species",
              zoomLevel: "L1",
              title: "$Fe^{2+}$ 稳固节点",
              fsrsMetrics: { heatTier: "mastered", examRetrievability: 0.96 },
            },
          ],
          edges: [],
        },
        {
          pageId: "pg_dec_root",
          pageOrder: 1,
          title: "决策树",
          primaryArchetype: "decision_router",
          aspectTarget: "a4_landscape",
          nodes: [
            { id: "r_dec", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "判别 $\\Delta > 0$" },
            { id: "d_1", parentId: "r_dec", orderIndex: 1, tier: "decision", zoomLevel: "L1", title: "是否满足 $a > 0$" },
          ],
          edges: [],
        },
        {
          pageId: "pg_ch_root",
          pageOrder: 2,
          title: "泳道",
          primaryArchetype: "chrono_causal_lane",
          aspectTarget: "a4_landscape",
          layoutConfig: {
            direction: "LR",
            lanes: [
              { laneId: "l1", label: "分支 $A$" },
              { laneId: "l2", label: "分支 $B$" },
            ],
          },
          nodes: [
            { id: "r_ch", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "演进 $E = mc^2$" },
            { id: "m_1", parentId: "r_ch", orderIndex: 1, tier: "milestone", laneId: "l1", zoomLevel: "L1", title: "阶段 $t_1$" },
            { id: "m_2", parentId: "r_ch", orderIndex: 2, tier: "milestone", laneId: "l2", zoomLevel: "L1", title: "阶段 $t_2$" },
          ],
          edges: [
            { id: "e_x", source: "m_1", target: "m_2", kind: "cross_link", conditionLabel: "满足 $v < c$" },
          ],
        },
      ],
    };

    const { container } = render(
      <KnowledgeSheetWorkbench materialId="rm_m" initialDeck={mathDeck} />,
    );

    // Enable Cram Lens so CramCollapsedPill renders for $Fe^{2+}$ node
    fireEvent.click(screen.getByTestId("ks-cram-toggle-btn"));
    const pill = screen.getByTestId("ks-cram-pill-sp_mastered");
    expect(pill.querySelector(".katex")).not.toBeNull();
    expect(container.textContent).not.toMatch(/\$[^$]+\$/);

    // DecisionRouter root banner renders KaTeX
    fireEvent.click(screen.getByTestId("ks-page-tab-pg_dec_root"));
    expect(container.querySelector(".ks-decision-root-title .katex")).not.toBeNull();
    expect(container.textContent).not.toMatch(/\$[^$]+\$/);

    // ChronoCausalLane root banner & cross-lane badge render KaTeX without raw $
    fireEvent.click(screen.getByTestId("ks-page-tab-pg_ch_root"));
    expect(container.querySelector(".ks-chrono-root-title .katex")).not.toBeNull();
    expect(container.querySelector(".ks-cross-lane-badge .katex")).not.toBeNull();
    expect(container.textContent).not.toMatch(/\$[^$]+\$/);
  });

  it("does not misclassify pageOrder=0 as overview when atlasOverviewPageId is null and scopes InfographicExportModal prefill to activePage", async () => {
    const nonOverviewDeck: KnowledgeSheetDeck = {
      schemaVersion: "1.0.0",
      deckId: "ksd_non_ov",
      title: "非总纲多页图集",
      subjectId: "h_phys",
      language: "zh",
      sources: [{ materialId: "rm_phys", role: "textbook", unitCount: 10 }],
      atlasOverviewPageId: null,
      userOverrides: { version: 1, nodes: {} },
      pages: [
        {
          pageId: "pg_first_topic",
          pageOrder: 0,
          title: "第一专题 · 运动学",
          primaryArchetype: "brace_taxonomy",
          aspectTarget: "a4_landscape",
          nodes: [
            { id: "r1", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "运动学" },
            {
              id: "c1",
              parentId: "r1",
              orderIndex: 1,
              tier: "concept",
              zoomLevel: "L1",
              title: "匀变速直线运动",
              formulas: [{ id: "f1", latex: "v = v_0 + at", isCoreLaw: true }],
              redline: { text: "仅适用匀变速直线运动" },
            },
          ],
          edges: [],
        },
        {
          pageId: "pg_second_topic",
          pageOrder: 1,
          title: "第二专题 · 动力学",
          primaryArchetype: "brace_taxonomy",
          aspectTarget: "a4_landscape",
          nodes: [
            { id: "r2", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "动力学" },
            {
              id: "c2",
              parentId: "r2",
              orderIndex: 1,
              tier: "concept",
              zoomLevel: "L1",
              title: "牛顿第二定律",
              formulas: [{ id: "f2", latex: "F_{net} = ma", isCoreLaw: true }],
              redline: { text: "仅适用惯性参考系" },
            },
          ],
          edges: [],
        },
      ],
    };

    render(
      <KnowledgeSheetWorkbench materialId="rm_phys" initialDeck={nonOverviewDeck} />,
    );

    // Must NOT mark pg_first_topic as Page 0 Overview
    expect(screen.queryByTestId("ks-atlas-overview-tab")).toBeNull();
    expect(screen.getByTestId("ks-page-tab-pg_first_topic")).toBeInTheDocument();

    // InfographicExportModal prefill must scope ONLY to activePage (pg_first_topic), not pg_second_topic
    fireEvent.click(screen.getByTestId("ks-export-infographic-btn"));
    expect(await screen.findByTestId("infographic-export-modal")).toBeInTheDocument();
    const formulasInput = screen.getByTestId("infographic-formulas-input") as HTMLTextAreaElement;
    const trapsInput = screen.getByTestId("infographic-traps-input") as HTMLTextAreaElement;
    expect(formulasInput.value).toContain("v = v_0 + at");
    fireEvent.change(formulasInput, { target: { value: String.raw`$\vec{v}_0 = \vec{a}t$` } });
    expect(screen.getByTestId("poster-math-preview").querySelector(".katex")).toBeTruthy();
    expect(screen.getByTestId("infographic-preview-svg").textContent).toContain(String.raw`\vec{v}_0`);
    expect(formulasInput.value).not.toContain("F_{net} = ma");
    expect(trapsInput.value).toContain("仅适用匀变速直线运动");
    expect(trapsInput.value).not.toContain("仅适用惯性参考系");
  });
});

describe("L3 content coverage", () => {
  it("renders repeated slots in order on a complete two-way axis", () => {
    const deck = structuredClone(GOLDEN_DECK);
    const page = deck.pages.find((p) => p.primaryArchetype === "axiom_derivation")!;
    const upper = page.nodes.find((node) => node.axisPosition === "up_1")!;
    expect(upper).toBeTruthy();
    page.nodes.unshift({
      ...upper, id: "ks_second_upper", title: "补充前提", orderIndex: 999,
      formulas: [{ id: "f_upper_2", latex: "b=3" }],
    });
    deck.pages = [page];
    const { container } = render(<KnowledgeSheetWorkbench materialId="rm_axis" initialDeck={deck} />);
    const ids = [...container.querySelectorAll(".ks-axiom-main [data-node-id]")].map(el => el.getAttribute("data-node-id"));
    expect(ids).toContain(upper.id);
    expect(ids.indexOf("ks_second_upper")).toBeGreaterThan(ids.indexOf(upper.id));
    expect(container.querySelector('[data-formula-id="f_upper_2"] .katex')).toBeTruthy();
  });
  for (const fixture of ["axis-original", "axis-reordered"]) {
    it(`preserves all four formulas for ${fixture}`, () => {
      const deck: KnowledgeSheetDeck = JSON.parse(fs.readFileSync(
        path.resolve(process.cwd(), "../tests/fixtures/knowledge_sheet/regression", fixture + ".json"), "utf8"));
      const { container } = render(<KnowledgeSheetWorkbench materialId="rm_axis" initialDeck={deck} />);
      const nodes = deck.pages[0].nodes;
      expect(container.querySelector("[data-testid='ks-axis-fallback']")).toBeTruthy();
      expect(new Set(Array.from(container.querySelectorAll("[data-node-id]"), el => el.getAttribute("data-node-id"))))
        .toEqual(new Set(nodes.map(n => n.id)));
      const formulas = Array.from(container.querySelectorAll("[data-formula-id]"));
      expect(formulas).toHaveLength(4);
      expect(formulas.map(f => f.getAttribute("data-formula-id")).sort())
        .toEqual(nodes.flatMap(n => n.formulas?.map(f => f.id) ?? []).sort());
      expect(formulas.every(f => f.querySelector(".katex"))).toBe(true);
    });
  }
});

it("waits for persisted draft after verification and retries only the GET", async () => {
  let rejectDraft!: (error: Error) => void;
  let gets = 0;
  const fetchMock = vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST" || String(input).includes("stream")) {
      return new Response('event: verification_report\ndata: {"sympy_verified_count":5,"downgraded_anchors":2}\n\nevent: done\ndata: ' +
        JSON.stringify({ deck_id: GOLDEN_DECK.deckId, ai_base_rev: 1 }) + '\n\n', { headers: { "Content-Type": "text/event-stream" } });
    }
    if (++gets === 1) return new Promise((_, reject) => { rejectDraft = reject; });
    return new Response(JSON.stringify({ deck: GOLDEN_DECK, snapshots: [] }), { headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<KnowledgeSheetWorkbench materialId="rm_test" initialDeck={GOLDEN_DECK} />);
  fireEvent.click(screen.getByTestId("ks-generate-btn"));
  await waitFor(() => expect(gets).toBe(1));
  expect(screen.getByTestId("ks-generate-btn")).toBeDisabled();
  rejectDraft(new Error("offline"));
  const retry = await screen.findByTestId("ks-retry-draft");
  fireEvent.click(retry);
  await waitFor(() => expect(screen.queryByTestId("ks-retry-draft")).toBeNull());
  await waitFor(() => expect(gets).toBe(2));
  expect(fetchMock.mock.calls.filter(([url]) => String(url).includes("stream"))).toHaveLength(1);
  vi.unstubAllGlobals();
});

describe("Pathway collision and coverage regression", () => {
  type Rect = { x: number; y: number; width: number; height: number };
  type Point = { x: number; y: number };
  const intersects = (a: Rect, b: Rect) =>
    a.x < b.x + b.width && b.x < a.x + a.width &&
    a.y < b.y + b.height && b.y < a.y + a.height;
  const onBorder = (p: Point, r: Rect) => {
    const dx = Math.abs(p.x - r.x - r.width / 2) - r.width / 2;
    const dy = Math.abs(p.y - r.y - r.height / 2) - r.height / 2;
    return Math.abs(Math.max(dx, dy)) < 0.51;
  };

  // Reproduces the baseline's exact intersections, label pairs and canvas sizes.
  const pairs = [
    [0, 1], [1, 2], [1, 4], [0, 4], [2, 3], [3, 4], [4, 5], [5, 6], [6, 7],
    [6, 1], [5, 2], [4, 2], [5, 7], [3, 2], [7, 0], [8, 1], [7, 99],
  ] as const;
  const nodes = Array.from({ length: 10 }, (_, i) => ({
    id: "n" + i, orderIndex: i, tier: "species" as const, zoomLevel: "L1" as const, title: "n" + i,
  }));
  const edges = pairs.map(([s, t], i) => ({
    id: "e" + i, source: "n" + s, target: "n" + t, kind: "transforms" as const,
    conditionLabel: "条件" + i,
  }));
  const fraction = "\\frac{(a_1+b_1)^2+(a_2+b_2)^2+(a_3+b_3)^2}{\\sqrt{x_1^2+x_2^2+x_3^2}}";
  const sentence = "先检查适用条件与取值范围，再比较两端的变化方向和极限情况下的结果。";
  const longEdges = edges.map((edge, i) => i % 2 === 0
    ? { ...edge, conditionLabel: sentence.repeat(3) }
    : { ...edge, conditionLatex: fraction });
  const richNodes = nodes.map((node, i) => i !== 2 ? node : {
    ...node, title: sentence, subtitle: sentence, slots: { laws: [sentence, sentence] },
    formulas: [0, 1].map((j) => ({ id: "f" + j, latex: fraction, hasTallFraction: true })),
    redline: { text: sentence },
    microExample: { stem: sentence, solutionSteps: [sentence] },
  });

  for (const direction of ["LR", "TB"] as const) {
    it(direction + " keeps isolated, cyclic and long-label routes clear at 200 samples per segment", () => {
      const opts = { direction, nodeWidth: 228, nodeHeight: 162, layerGap: 112, nodeGap: 38 };
      const layout = computePathwaySugiyamaLayout;
      const basic = layout(nodes, edges, opts);
      const expanded = layout(nodes, longEdges, opts);
      const rich = layout(richNodes, longEdges, opts);
      const geometry = (r: typeof basic) => [
        r.width, r.height, ...r.nodes.values(),
        ...r.edges.map((e) => [e.points, e.labelX, e.labelY]),
      ];
      expect(geometry(expanded)).not.toEqual(geometry(basic));
      expect(rich.nodes.get("n2")!.height).toBeGreaterThan(expanded.nodes.get("n2")!.height);
      expect(rich).toEqual(layout(richNodes, longEdges, opts));

      for (const result of [basic, expanded, rich]) {
        const cards = [...result.nodes.values()];
        expect(result.nodes.size).toBe(10);
        expect(result.nodes.has("n9")).toBe(true);
        expect(result.brokenEdges).toEqual(["e16"]);
        expect(result.edges.map((e) => e.id).sort()).toEqual(edges.slice(0, 16).map((e) => e.id).sort());
        expect(result.edges.filter((e) => e.isBackEdge).map((e) => e.id).sort())
          .toEqual(["e9", "e10", "e11", "e13", "e14"].sort());
        expect([result.width, result.height].every(Number.isFinite)).toBe(true);
        const inCanvas = (p: Point) =>
          p.x >= 0 && p.x <= result.width && p.y >= 0 && p.y <= result.height;
        const labels: Rect[] = [];
        const crossings = new Set<string>();
        for (const edge of result.edges) {
          const original = edges.find((e) => e.id === edge.id)!;
          expect([edge.source, edge.target]).toEqual([original.source, original.target]);
          expect(edge.pathD).not.toMatch(/NaN|Infinity|undefined/);
          const points = edge.points;
          expect(points.length).toBeGreaterThanOrEqual(2);
          expect(points.every(inCanvas)).toBe(true);
          expect(onBorder(points[0], result.nodes.get(edge.source)!)).toBe(true);
          expect(onBorder(points[points.length - 1], result.nodes.get(edge.target)!)).toBe(true);
          labels.push({
            x: edge.labelX - edge.labelWidth / 2, y: edge.labelY - edge.labelHeight / 2,
            width: edge.labelWidth, height: edge.labelHeight,
          });
          const obstacles = cards.filter((n) => n.id !== edge.source && n.id !== edge.target);
          for (let j = 1; j < points.length; j++) {
            const a = points[j - 1], b = points[j];
            expect([a.x, a.y, b.x, b.y].every(Number.isFinite)).toBe(true);
            for (let k = 0; k <= 200; k++) {
              const x = a.x + (b.x - a.x) * k / 200;
              const y = a.y + (b.y - a.y) * k / 200;
              for (const n of obstacles) {
                if (x > n.x - 9 && x < n.x + n.width + 9 && y > n.y - 9 && y < n.y + n.height + 9) {
                  crossings.add(edge.id + "/" + n.id);
                }
              }
            }
          }
        }
        expect([...crossings]).toEqual([]);
        // Check card/card, label/card, and label/label pairs independently of the router.
        const boxes = [...cards, ...labels];
        const overlaps: number[][] = [];
        for (const [i, r] of boxes.entries()) {
          expect(r.width > 0 && r.height > 0 && inCanvas(r)).toBe(true);
          expect(inCanvas({ x: r.x + r.width, y: r.y + r.height })).toBe(true);
          for (let j = 0; j < i; j++) {
            if (intersects(r, boxes[j])) overlaps.push([j, i]);
          }
        }
        expect(overlaps).toEqual([]);
      }
    });
  }
});

it("prints the caption number once across spacing and punctuation variants", () => {
  const fig = { track: "zero_vlm" as const, confidence: 0.9, locator: 1 };
  for (const [figureLabel, caption, expected] of [
    ["图 4.1", "图４．１　速度图", "图４．１　速度图"],
    ["Fig. 1.1", "Fig 1.1: Force", "Fig 1.1: Force"],
    ["图 4.1", "图 4.10 速度图", "图 4.1 图 4.10 速度图"],
    ["图 4.1", "速度图", "图 4.1 速度图"],
  ]) {
    expect(figureCaption({ ...fig, figureLabel, caption })).toBe(expected);
  }
});

it("aligns equal years across unequal lanes, keeping irregular ticks explicit", () => {
  const entry = (id: string, subtitle?: string) => ({
    id, title: id, subtitle, tier: "milestone" as const, zoomLevel: "L1" as const,
  });
  const axis = timelineColumns(
    [{ laneId: "a", label: "a", timeMarker: "1687–1905" }, { laneId: "b", label: "b", timeMarker: "1865–1905" }],
    new Map([["a", [entry("a1"), entry("a2", "１８６５年"), entry("a3")]], ["b", [entry("b1"), entry("b2")]]]),
  );
  expect(axis.count).toBe(3);
  expect(axis.uneven).toBe(true);
  expect([...axis.positions.values()]).toEqual([1, 2, 3, 2, 3]);
});

describe("Lucern v1.2.6 P0-2A / P0-2B / P0-2C / P0-6 Regression Guards", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    clearClientCache();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("P0-2A: streamKnowledgeSheet triggers recoverable timeout error on hung HTTP 200 stream (first-event & idle)", async () => {
    // 1) Hung stream returning HTTP 200 with zero SSE bytes ever emitted
    const neverEnding = new ReadableStream<Uint8Array>({
      start() {
        // intentionally never enqueues or closes
      },
    });
    const fetchHung = vi.fn().mockResolvedValue(
      new Response(neverEnding, {
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
      }),
    );
    vi.stubGlobal("fetch", fetchHung);

    const onError = vi.fn();
    await expect(
      streamKnowledgeSheet(
        "rm_ca1c30300001",
        { force_rebuild: true, language: "zh" },
        { onError },
        { firstEventTimeoutMs: 50, idleTimeoutMs: 50, workspaceId: "ws_test" },
      ),
    ).rejects.toMatchObject({
      name: "TimeoutError",
      message: expect.stringMatching(/stalled before skeleton/i),
    });

    // 2) Stream emits skeleton quickly, then stalls mid-stream -> idle timeout fires
    const encoder = new TextEncoder();
    const stalledAfterSkeleton = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(
          encoder.encode(
            `event: skeleton\ndata: ${JSON.stringify({
              deck_id: "ksd_303_stall",
              revision: 1,
              pages: [
                {
                  pageId: "pg_skel",
                  pageOrder: 0,
                  title: "高等数学复习讲义",
                  primaryArchetype: "brace_taxonomy",
                  aspectTarget: "a4_landscape",
                  pageSpan: [1, 303],
                  nodes: [{ id: "r1", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "高等数学复习讲义" }],
                  edges: [],
                },
              ],
            })}\n\n`,
          ),
        );
      },
    });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(stalledAfterSkeleton, {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        }),
      ),
    );

    const onSkeleton = vi.fn();
    await expect(
      streamKnowledgeSheet(
        "rm_ca1c30300001",
        { force_rebuild: true, language: "zh" },
        { onSkeleton },
        { firstEventTimeoutMs: 200, idleTimeoutMs: 60, workspaceId: "ws_test" },
      ),
    ).rejects.toMatchObject({
      name: "TimeoutError",
      message: expect.stringMatching(/timed out waiting/i),
    });
    expect(onSkeleton).toHaveBeenCalledTimes(1);

    // 3) Stream closes early without terminal done/error -> explicit unexpected-close error
    const prematureClose = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode(": ping\n\n"));
        controller.close();
      },
    });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(prematureClose, {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        }),
      ),
    );
    await expect(
      streamKnowledgeSheet(
        "rm_ca1c30300001",
        { force_rebuild: true, language: "zh" },
        {},
        { firstEventTimeoutMs: 200, idleTimeoutMs: 200, workspaceId: "ws_test" },
      ),
    ).rejects.toThrow(/closed unexpectedly/i);
  });

  it("P0-2A: KnowledgeSheetWorkbench advances visible stage progress for 303-page textbook and recovers partial deck on timeout error", async () => {
    const encoder = new TextEncoder();
    let streamController!: ReadableStreamDefaultController<Uint8Array>;
    const progressiveStream = new ReadableStream<Uint8Array>({
      start(controller) {
        streamController = controller;
      },
    });

    const partialDeck: KnowledgeSheetDeck = {
      ...GOLDEN_DECK,
      deckId: "ksd_303_partial",
      title: "高等数学复习讲义",
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/knowledge-sheets/stream")) {
        return new Response(progressiveStream, {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        });
      }
      if (url.includes("/knowledge-sheets/ksd_303_partial")) {
        return new Response(
          JSON.stringify({
            deck: partialDeck,
            status: "partial",
            snapshots: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify({ items: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <KnowledgeSheetWorkbench
        materialId="rm_ca1c30300001"
        materialTitle="高等数学复习讲义"
      />,
    );

    const generateBtn = await screen.findByTestId("ks-generate-btn");
    fireEvent.click(generateBtn);

    // 1) Skeleton arrives -> stage advances beyond "正在构建骨架…"
    streamController.enqueue(
      encoder.encode(
        `event: skeleton\ndata: ${JSON.stringify({
          deck_id: "ksd_303_partial",
          revision: 1,
          pages: [
            {
              pageId: "pg_skel_303",
              pageOrder: 0,
              title: "高等数学复习讲义",
              primaryArchetype: "brace_taxonomy",
              aspectTarget: "a4_landscape",
              pageSpan: [1, 303],
              nodes: [
                { id: "r_303", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "高等数学复习讲义" },
                { id: "p_1", parentId: "r_303", orderIndex: 1, tier: "pillar", zoomLevel: "L1", title: "第一章 函数与极限" },
              ],
              edges: [{ id: "e1", source: "r_303", target: "p_1", kind: "brace_child" }],
            },
          ],
        })}\n\n`,
      ),
    );

    await waitFor(() => {
      expect(screen.getByTestId("ks-stream-stage-badge")).toHaveTextContent("骨架已就绪，正在规划分页…");
    });

    // 2) Backend stage event advances label explicitly for 303 pages
    streamController.enqueue(
      encoder.encode(
        `event: stage\ndata: ${JSON.stringify({
          stage: "planning",
          label: "已提取目录结构（共 303 页），正在规划分页…",
          unit_count: 303,
        })}\n\n`,
      ),
    );
    await waitFor(() => {
      expect(screen.getByTestId("ks-stream-stage-badge")).toHaveTextContent(
        "已提取目录结构（共 303 页），正在规划分页…",
      );
    });

    // 2b) Branch delta advances the visible status strip badge past (0/N)
    streamController.enqueue(
      encoder.encode(
        `event: branch_delta\ndata: ${JSON.stringify({
          page_id: "pg_skel_303",
          branch_id: "b1",
          nodes: [],
          edges: [],
          status: "complete",
          progress: { done: 2, total: 12 },
        })}\n\n`,
      ),
    );
    await waitFor(() => {
      expect(screen.getByTestId("ks-stream-stage-badge")).toHaveTextContent("生成中 (2/12)…");
    });

    // 3) Partial timeout error with partial_deck_saved -> shows recoverable error AND loads partial deck
    streamController.enqueue(
      encoder.encode(
        `event: error\ndata: ${JSON.stringify({
          code: "partial_saved",
          message: "部分章节超时，已保存阶段性知识挂图，可继续重试。",
          recoverable: true,
          partial_deck_saved: true,
          deck_id: "ksd_303_partial",
        })}\n\n`,
      ),
    );
    streamController.close();

    expect(await screen.findByText(/部分章节超时，已保存阶段性知识挂图/)).toBeInTheDocument();
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([url]) => String(url).includes("/knowledge-sheets/ksd_303_partial")),
      ).toBe(true);
    });
  });

  it("P0-2C + P0-6: ExamCheatsheetModal links Wiki to /notebooks?tab=wiki and gives nested Knowledge Sheet Dialog full viewport height", async () => {
    vi.spyOn(closedLoopApi, "generateExamCheatsheet").mockResolvedValue({
      title: "高等数学考前急救单",
      markdown: "# 急救单",
      habits_count: 1,
      stubborn_count: 1,
      illusions_count: 0,
      weak_kps_count: 1,
      priority_kps: [{ kp_id: "kp_limit", title: "洛必达法则", tier: "A" }],
      redlines: [{ title: "未定式前提", prescription: "必须先验 0/0 或 ∞/∞", source: "subject_rule" }],
    });
    vi.spyOn(readingApi, "listMaterials").mockResolvedValue([
      {
        material_id: "rm_ca1c30300001",
        filename: "高等数学复习讲义.pdf",
        unit: "page",
        unit_count: 303,
        mime: "application/pdf",
        title: "高等数学复习讲义",
        byte_size: 4096,
        char_count: 120000,
        created_at: 1000,
        has_raw_view: true,
        render_mode: "pdf",
        extractor: "pdfium",
        annotation_count: 0,
      },
    ]);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ items: [] }), { status: 200 })),
    );

    render(<ExamCheatsheetModal open onClose={vi.fn()} pathId="path_calc" />);

    // P0-6: Wiki link points to real /notebooks?tab=wiki route, NEVER dead /learning/wiki
    const wikiLink = await screen.findByTestId("cheatsheet-open-wiki-link");
    const href = wikiLink.getAttribute("href") ?? "";
    expect(href).toContain("/notebooks?tab=wiki");
    expect(href).not.toContain("/learning/wiki");

    // P0-2C: Upgrade nested modal has explicit full-height flex-column chain so workbench cannot collapse to 40px
    fireEvent.click(screen.getByTestId("cheatsheet-upgrade-knowledge-sheet-btn"));
    const upgradeContainer = await screen.findByTestId("cheatsheet-ks-upgrade-container");
    const workbenchHost = await screen.findByTestId("cheatsheet-ks-workbench-host");
    const dialogPanel = upgradeContainer.closest('[role="dialog"]') as HTMLElement;

    expect(dialogPanel).toBeTruthy();
    expect(dialogPanel.className).toContain("h-[88vh]");
    expect(dialogPanel.className).toContain("flex-col");
    expect(upgradeContainer.className).toContain("flex-1");
    expect(upgradeContainer.className).toContain("min-h-0");
    expect(workbenchHost.className).toContain("flex-1");
    expect(workbenchHost.className).toContain("min-h-0");
    expect(await screen.findByTestId("knowledge-sheet-workbench")).toBeInTheDocument();

    // Fullscreen toggle expands dialog to h-[95vh]
    fireEvent.click(screen.getByTestId("ks-fullscreen-btn"));
    expect(dialogPanel.className).toContain("h-[95vh]");
  });

  it("P0-2B: ReadingConceptMapModal opens directly in sheet mode when initialViewMode='sheet' without redundant concept-map fetch", async () => {
    const bilinksSpy = vi.spyOn(readingWorkspaceApi, "fetchUnifiedBilinks");
    const conceptMapSpy = vi.spyOn(readingApi, "getMaterialConceptMap");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ items: [] }), { status: 200 })),
    );

    render(
      <ReadingConceptMapModal
        open
        initialViewMode="sheet"
        materialId="rm_ca1c30300001"
        materialTitle="高等数学复习讲义"
        currentLocator={12}
        onJumpToLocator={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    expect(await screen.findByTestId("knowledge-sheet-workbench")).toBeInTheDocument();
    expect(bilinksSpy).not.toHaveBeenCalled();
    expect(conceptMapSpy).not.toHaveBeenCalled();
  });
});

describe("v1.2.7 Boost 1: Front-matter scope selector, partial resume, layout fixes, and P1-E subject matching", () => {
  const LINALG_140P_OUTLINE: OutlineRow[] = [
    { locator: 1, title: "前言", level: 1, synthesised: false },
    { locator: 2, title: "致谢", level: 1, synthesised: false },
    { locator: 3, title: "目录", level: 1, synthesised: false },
    { locator: 4, title: "使用说明", level: 1, synthesised: false },
    { locator: 5, title: "考研三卷种阅读路线", level: 2, synthesised: false },
    { locator: 8, title: "符号表", level: 1, synthesised: false },
    { locator: 11, title: "第一章 行列式", level: 1, synthesised: false },
    { locator: 27, title: "第二章 矩阵及其运算", level: 1, synthesised: false },
    { locator: 43, title: "第三章 矩阵的秩与线性方程组", level: 1, synthesised: false },
    { locator: 59, title: "第四章 向量组的线性相关性", level: 1, synthesised: false },
    { locator: 75, title: "第五章 相似矩阵与二次型", level: 1, synthesised: false },
  ];

  const makeMaterial = (
    id: string,
    title: string,
    filename: string,
    unitCount = 140,
  ): MaterialInfo => ({
    material_id: id,
    filename,
    unit: "page",
    unit_count: unitCount,
    mime: "application/pdf",
    title,
    byte_size: 4096,
    char_count: 80000,
    created_at: 1000,
    has_raw_view: true,
    render_mode: "pdf",
    extractor: "pdfium",
    annotation_count: 0,
  });

  it("classifies front-matter accurately and defaults reader entry to current body chapter (never Preface)", () => {
    expect(isFrontMatterTitle("前言")).toBe(true);
    expect(isFrontMatterTitle("推荐序")).toBe(true);
    expect(isFrontMatterTitle("第0章 前言")).toBe(true);
    expect(isFrontMatterTitle("Author's Preface")).toBe(true);
    expect(isFrontMatterTitle("考研三卷种阅读路线")).toBe(true);
    expect(isFrontMatterTitle("符号表")).toBe(true);
    expect(isFrontMatterTitle("符号约定")).toBe(true);
    expect(isFrontMatterTitle("Table of Contents")).toBe(true);
    expect(isFrontMatterTitle("线性代数考研与竞赛复习册 · 前言")).toBe(true);
    expect(isFrontMatterTitle("线性代数考研与竞赛复习册 · 致谢")).toBe(true);
    expect(isFrontMatterTitle("线性代数考研与竞赛复习册 · 目录")).toBe(true);
    expect(isFrontMatterTitle("篇1·前言")).toBe(true);
    expect(isFrontMatterTitle("前言与致谢")).toBe(true);
    expect(isFrontMatterTitle("Linear Algebra Review: Preface")).toBe(true);
    expect(isFrontMatterTitle("Linear Algebra - Acknowledgments")).toBe(true);
    expect(isFrontMatterTitle("Preface and Acknowledgments")).toBe(true);
    expect(isFrontMatterTitle("线性代数考研与竞赛复习册 · 前言 · 总纲鸟瞰")).toBe(true);
    expect(isFrontMatterTitle("线性代数考研与竞赛复习册 · 前言：本书结构")).toBe(true);
    expect(isFrontMatterTitle("线性代数考研与竞赛复习册 · 目录 1/2")).toBe(true);
    expect(isFrontMatterTitle("线性代数考研与竞赛复习册 · 前言 1/2")).toBe(true);
    expect(isFrontMatterTitle("目录 1/2")).toBe(true);
    expect(isFrontMatterTitle("0.1 Preface")).toBe(true);
    expect(isFrontMatterTitle("Linear Algebra Review - Preface: Notes to Instructors")).toBe(true);
    expect(isFrontMatterTitle("Linear Algebra / Preface")).toBe(true);
    expect(isFrontMatterTitle("篇1·前言·第1部分")).toBe(true);
    expect(isFrontMatterTitle("前言/致谢")).toBe(true);
    expect(isFrontMatterTitle("第一章 行列式")).toBe(false);
    expect(isFrontMatterTitle("第一章 行列式 · 排列与逆序")).toBe(false);
    expect(isFrontMatterTitle("排列与逆序")).toBe(false);
    expect(isFrontMatterTitle("序列极限")).toBe(false);
    expect(isFrontMatterTitle("File-Contents")).toBe(false);
    expect(isFrontMatterTitle("文件/目录")).toBe(false);
    expect(isFrontMatterTitle("线性代数复习册 · 第一章 行列式 · 序")).toBe(false);
    expect(isFrontMatterTitle("Linear Algebra · Chapter 1: Preface")).toBe(false);
    expect(isFrontMatterTitle("第0章 预备知识")).toBe(false);
    expect(isFrontMatterTitle("时间序列分析")).toBe(false);
    expect(isFrontMatterTitle("符号积分")).toBe(false);

    const classified = classifyOutlineForScope(LINALG_140P_OUTLINE, 140);
    // Page 64 -> Chapter 4 (p.59-74)
    const chAt64 = findCurrentBodyChapter(classified, 64);
    expect(chAt64?.title).toBe("第四章 向量组的线性相关性");
    expect(chAt64?.locator).toBe(59);
    expect(chAt64?.endLocator).toBe(74);

    // Page 3 (inside Preface) -> auto-focuses Chapter 1 (p.11-26), NEVER Preface
    const chAt3 = findCurrentBodyChapter(classified, 3);
    expect(chAt3?.title).toBe("第一章 行列式");
    expect(chAt3?.locator).toBe(11);
    expect(chAt3?.endLocator).toBe(26);

    // Document-root L1 book-title wrapper unwraps cleanly to L2 body chapters
    const wrappedOutline: OutlineRow[] = [
      { locator: 1, title: "线性代数考研与竞赛复习册", level: 1, synthesised: false },
      { locator: 3, title: "前言", level: 2, synthesised: false },
      { locator: 8, title: "符号表", level: 2, synthesised: false },
      { locator: 11, title: "第一章 行列式", level: 2, synthesised: false },
      { locator: 59, title: "第四章 向量组的线性相关性", level: 2, synthesised: false },
      { locator: 75, title: "第五章 特征值与相似", level: 2, synthesised: false },
    ];
    const wrappedClassified = classifyOutlineForScope(wrappedOutline, 140);
    const wrappedChAt64 = findCurrentBodyChapter(wrappedClassified, 64);
    expect(wrappedChAt64?.title).toBe("第四章 向量组的线性相关性");
    expect(wrappedChAt64?.locator).toBe(59);
    expect(wrappedChAt64?.endLocator).toBe(74);

    // L1 front-matter siblings + lone L1 body container ("正文") wrapping L2 chapters unwraps cleanly
    const containerOutline: OutlineRow[] = [
      { locator: 1, title: "前言", level: 1, synthesised: false },
      { locator: 4, title: "目录", level: 1, synthesised: false },
      { locator: 11, title: "正文", level: 1, synthesised: false },
      { locator: 11, title: "第一章 行列式", level: 2, synthesised: false },
      { locator: 31, title: "第二章 矩阵", level: 2, synthesised: false },
      { locator: 61, title: "第三章 向量组", level: 2, synthesised: false },
    ];
    const containerClassified = classifyOutlineForScope(containerOutline, 140);
    const containerChAt64 = findCurrentBodyChapter(containerClassified, 64);
    expect(containerChAt64?.title).toBe("第三章 向量组");
    expect(containerChAt64?.locator).toBe(61);
    expect(containerChAt64?.endLocator).toBe(140);
  });

  it("renders restrained scope selector with 4 modes and sends exact scope payloads to /stream", async () => {
    const streamPayloads: Array<Record<string, unknown>> = [];
    const fetchMock = vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/stream")) {
        streamPayloads.push(JSON.parse(String(init?.body || "{}")));
        return new Response(
          `event: done\ndata: ${JSON.stringify({ deck_id: GOLDEN_DECK.deckId, ai_base_rev: 1 })}\n\n`,
          { status: 200, headers: { "Content-Type": "text/event-stream" } },
        );
      }
      if (url.includes(`/knowledge-sheets/${GOLDEN_DECK.deckId}`)) {
        return new Response(JSON.stringify({ deck: GOLDEN_DECK, status: "ready", snapshots: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ items: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <KnowledgeSheetWorkbench
        materialId="rm_11a191400001"
        materialTitle="线性代数复习讲义"
        currentLocator={64}
        outline={LINALG_140P_OUTLINE}
        unitCount={140}
      />,
    );

    // Empty state defaults to current_chapter focusing Chapter 4
    expect(await screen.findByTestId("ks-empty-scope-panel")).toBeInTheDocument();
    expect(screen.getByTestId("ks-scope-mode-current_chapter")).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("ks-scope-current-chapter-hint")).toHaveTextContent("第四章 向量组的线性相关性");

    // 1) Click Generate in default current_chapter mode
    fireEvent.click(screen.getByTestId("ks-empty-generate-btn"));
    await waitFor(() => expect(streamPayloads).toHaveLength(1));
    expect(streamPayloads[0].current_locator).toBe(64);
    expect(streamPayloads[0].scope).toMatchObject({
      mode: "current_chapter",
      current_locator: 64,
      include_front_matter: false,
    });

    // Wait for deck load to settle so toolbar scope drawer can be opened
    await waitFor(() => expect(screen.queryByTestId("ks-empty-scope-panel")).toBeNull());

    // 2) Open toolbar scope selector -> switch to chapters multi-select (front-matter hidden by default)
    fireEvent.click(screen.getByTestId("ks-scope-toggle-btn"));
    expect(screen.getByTestId("ks-scope-panel")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("ks-scope-mode-chapters"));
    const chapterList = screen.getByTestId("ks-scope-chapter-list");
    expect(chapterList).toHaveTextContent("第一章 行列式");
    expect(chapterList).not.toHaveTextContent("前言");
    expect(chapterList).not.toHaveTextContent("符号表");

    // Toggle include front-matter checkbox -> 前言 becomes selectable
    fireEvent.click(screen.getByTestId("ks-scope-include-fm"));
    expect(screen.getByTestId("ks-scope-chapter-list")).toHaveTextContent("前言");
    fireEvent.click(screen.getByTestId("ks-scope-include-fm")); // uncheck again

    // Select Chapter 1 (toc_7) in addition to default Chapter 4 (toc_10)
    const ch1Checkbox = screen
      .getByTestId("ks-scope-chapter-toc_7")
      .querySelector('input[type="checkbox"]') as HTMLInputElement;
    fireEvent.click(ch1Checkbox);
    fireEvent.click(screen.getByTestId("ks-scope-apply-btn"));
    await waitFor(() => expect(streamPayloads).toHaveLength(2));
    expect(streamPayloads[1].scope).toMatchObject({
      mode: "chapters",
      include_front_matter: false,
    });
    expect(
      ((streamPayloads[1].scope as Record<string, unknown>).toc_node_ids as string[]).includes("toc_7"),
    ).toBe(true);

    // 3) Switch to explicit page range [1, 8] -> sends mode: "pages", page_range: [1, 8], include_front_matter: true
    fireEvent.click(screen.getByTestId("ks-scope-toggle-btn"));
    fireEvent.click(screen.getByTestId("ks-scope-mode-pages"));
    fireEvent.change(screen.getByTestId("ks-scope-page-start"), { target: { value: "1" } });
    fireEvent.change(screen.getByTestId("ks-scope-page-end"), { target: { value: "8" } });
    fireEvent.click(screen.getByTestId("ks-scope-apply-btn"));
    await waitFor(() => expect(streamPayloads).toHaveLength(3));
    expect(streamPayloads[2].scope).toMatchObject({
      mode: "pages",
      page_range: [1, 8],
      include_front_matter: true,
    });

    // 4) Switch to full body -> sends mode: "full", include_front_matter: false
    fireEvent.click(screen.getByTestId("ks-scope-toggle-btn"));
    fireEvent.click(screen.getByTestId("ks-scope-mode-full"));
    expect(screen.getByTestId("ks-scope-full-hint")).toHaveTextContent(/跳过/);
    fireEvent.click(screen.getByTestId("ks-scope-apply-btn"));
    await waitFor(() => expect(streamPayloads).toHaveLength(4));
    expect(streamPayloads[3].scope).toMatchObject({
      mode: "full",
      include_front_matter: false,
    });
  });

  it("shows '继续补全未完成分支' for partial decks (after timeout AND on reopen) and calls resume_partial=true", async () => {
    const partialDeck: KnowledgeSheetDeck = {
      ...GOLDEN_DECK,
      deckId: "ksd_partial_resume_01",
    };
    const streamPayloads: Array<Record<string, unknown>> = [];
    let deckNowReady = false;

    const fetchMock = vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/stream")) {
        const body = JSON.parse(String(init?.body || "{}"));
        streamPayloads.push(body);
        if (body.resume_partial) {
          deckNowReady = true;
          return new Response(
            `event: done\ndata: ${JSON.stringify({ deck_id: partialDeck.deckId, ai_base_rev: 2 })}\n\n`,
            { status: 200, headers: { "Content-Type": "text/event-stream" } },
          );
        }
        return new Response(
          `event: error\ndata: ${JSON.stringify({
            code: "partial_generation",
            message: "部分章节超时，已保存阶段性挂图。",
            recoverable: true,
            partial_deck_saved: true,
            deck_id: partialDeck.deckId,
            pending_branches: 3,
            completed_branches: 1,
          })}\n\n`,
          { status: 200, headers: { "Content-Type": "text/event-stream" } },
        );
      }
      if (url.includes(`/knowledge-sheets/${partialDeck.deckId}`)) {
        return new Response(
          JSON.stringify({
            deck: partialDeck,
            status: deckNowReady ? "ready" : "partial",
            snapshots: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/knowledge-sheets")) {
        return new Response(
          JSON.stringify({
            items: [{ deck_id: partialDeck.deckId, status: deckNowReady ? "ready" : "partial" }],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify({ outline: [], unit_count: 140 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    // Reopen an already-saved partial deck -> status strip exposes resume button
    render(<KnowledgeSheetWorkbench materialId="rm_11a191400001" />);
    const resumeBtnOnReopen = await screen.findByTestId("ks-resume-partial-btn");
    expect(resumeBtnOnReopen).toHaveTextContent("继续补全未完成分支");
    expect(screen.getByTestId("ks-partial-status-badge")).toBeInTheDocument();

    // Clicking resume sends resume_partial: true + rebuild_deck_id without force_rebuild
    fireEvent.click(resumeBtnOnReopen);
    await waitFor(() => expect(streamPayloads).toHaveLength(1));
    expect(streamPayloads[0]).toMatchObject({
      resume_partial: true,
      force_rebuild: false,
      rebuild_deck_id: "ksd_partial_resume_01",
    });

    // Once resumed deck returns status="ready", resume button disappears
    await waitFor(() => expect(screen.queryByTestId("ks-resume-partial-btn")).toBeNull());

    // Simulate a fresh partial_generation error -> error banner wraps icon+text in .ks-error-banner-main and shows count-aware resume button
    deckNowReady = false;
    fireEvent.click(screen.getByTestId("ks-generate-btn"));
    const resumeBtnInBanner = await screen.findByTestId("ks-resume-partial-btn");
    expect(resumeBtnInBanner).toHaveTextContent("剩 3 支");
    const banner = screen.getByTestId("ks-error-banner");
    expect(banner.querySelector(".ks-error-banner-main")).not.toBeNull();

    // Starting a brand-new generation whose skeleton replaces the partial deck and then fails hard (non-partial)
    // must clear stale partial state instead of showing the old deck's "剩 3 支" resume button.
    fetchMock.mockImplementationOnce(async () =>
      new Response(
        `event: skeleton\ndata: ${JSON.stringify({
          deck_id: "ksd_brand_new_02",
          revision: 1,
          pages: [GOLDEN_DECK.pages[0]],
        })}\n\nevent: error\ndata: ${JSON.stringify({
          code: "no_usable_output",
          message: "模型配置不可用",
          recoverable: true,
          partial_deck_saved: false,
        })}\n\n`,
        { status: 200, headers: { "Content-Type": "text/event-stream" } },
      ),
    );
    fireEvent.click(screen.getByTestId("ks-generate-btn"));
    expect(await screen.findByText("模型配置不可用")).toBeInTheDocument();
    expect(screen.queryByTestId("ks-resume-partial-btn")).toBeNull();
  });

  it("P1-E: ExamCheatsheetModal smartly defaults selectedMaterialId to matching subject textbook instead of most recently opened", async () => {
    const materials: MaterialInfo[] = [
      makeMaterial("rm_pumpkin", "南瓜书（机器学习公式详解）", "pumpkin_book_math.pdf", 220),
      makeMaterial("rm_linalg", "线性代数复习讲义", "linalg_notes.pdf", 140),
      makeMaterial("rm_calc", "高等数学复习讲义", "calculus_review.pdf", 303),
      makeMaterial("rm_prob", "概率与统计复习笔记", "prob_stats.pdf", 180),
    ];

    // Pure matcher checks — including real mastery/[pathId]/page.tsx courseFilter="u_calc" subject IDs
    expect(
      pickBestMaterialForCheatsheet(materials, {
        subjectId: "u_calc",
        title: "高等数学考前急救单",
      }),
    ).toBe("rm_calc");
    expect(
      pickBestMaterialForCheatsheet(materials, {
        courseFilter: "u_calc",
        title: "考前 1 页急救单",
      }),
    ).toBe("rm_calc");
    expect(
      pickBestMaterialForCheatsheet(materials, {
        courseFilter: "u_linalg",
        title: "考前急救单",
      }),
    ).toBe("rm_linalg");
    expect(
      pickBestMaterialForCheatsheet(materials, {
        priorityKpIds: ["u_prob.u02.t01.s1"],
        title: "考前急救单",
      }),
    ).toBe("rm_prob");
    expect(
      pickBestMaterialForCheatsheet(materials, {
        courseFilter: "线性代数",
        title: "考前急救单",
      }),
    ).toBe("rm_linalg");
    expect(
      pickBestMaterialForCheatsheet(materials, {
        title: "机器学习考前速查",
      }),
    ).toBe("rm_pumpkin");
    // Unrelated subject falls back to materials[0] (most recently opened)
    expect(
      pickBestMaterialForCheatsheet(materials, {
        subjectId: "history",
        title: "中国近代史考前急救单",
      }),
    ).toBe("rm_pumpkin");

    // School-level & generic 2-char stopwords (高中/大学/考研/基础/综合/核心/专题/必修) must NOT hijack fallback
    const mixedLevelMaterials: MaterialInfo[] = [
      makeMaterial("rm_pumpkin", "南瓜书（机器学习公式详解）", "pumpkin_book.pdf", 220),
      makeMaterial("rm_u_eng", "大学英语四六级核心教程", "college_english.pdf", 180),
      makeMaterial("rm_h_math", "高中数学必修一专题精讲", "high_school_math.pdf", 160),
      makeMaterial("rm_ky_pol", "考研政治综合冲刺笔记", "kaoyan_politics.pdf", 120),
    ];
    expect(
      pickBestMaterialForCheatsheet(mixedLevelMaterials, {
        title: "高中化学考前急救单",
      }),
    ).toBe("rm_pumpkin");
    expect(
      pickBestMaterialForCheatsheet(mixedLevelMaterials, {
        title: "大学化学考前急救单",
      }),
    ).toBe("rm_pumpkin");
    expect(
      pickBestMaterialForCheatsheet(mixedLevelMaterials, {
        courseFilter: "考研化学",
        title: "考前急救单",
      }),
    ).toBe("rm_pumpkin");
    expect(
      pickBestMaterialForCheatsheet(
        [
          makeMaterial("rm_pumpkin", "Pumpkin Book ML", "pumpkin.pdf", 220),
          makeMaterial("rm_hs_math", "High School Math Core", "hs_math.pdf", 160),
          makeMaterial("rm_uni_eng", "University English Guide", "uni_eng.pdf", 180),
        ],
        {
          title: "High School Chemistry Exam Cheatsheet",
        },
      ),
    ).toBe("rm_pumpkin");
    // When a matching chemistry textbook IS uploaded alongside 大学英语 / 高中数学, pick chemistry cleanly
    expect(
      pickBestMaterialForCheatsheet(
        [
          ...mixedLevelMaterials,
          makeMaterial("rm_chem", "无机化学原理", "inorganic_chem.pdf", 240),
        ],
        {
          title: "大学化学考前急救单",
        },
      ),
    ).toBe("rm_chem");

    // Non-STEM grade/curriculum prefixes (高一/初三/必修一/研究生/年级/人教版/新高考) must never misclassify as math or hijack fallback
    expect(
      pickBestMaterialForCheatsheet(
        [
          makeMaterial("rm_pumpkin", "南瓜书（机器学习公式详解）", "pumpkin.pdf", 220),
          makeMaterial("rm_h_math", "高中数学必修一", "hs_math.pdf", 160),
        ],
        { title: "高中历史必修一考前急救单" },
      ),
    ).toBe("rm_pumpkin");
    expect(
      pickBestMaterialForCheatsheet(
        [
          makeMaterial("rm_pumpkin", "南瓜书（机器学习公式详解）", "pumpkin.pdf", 220),
          makeMaterial("rm_h_math", "高中数学", "hs_math.pdf", 160),
        ],
        { title: "高一语文考前急救单" },
      ),
    ).toBe("rm_pumpkin");
    expect(
      pickBestMaterialForCheatsheet(
        [
          makeMaterial("rm_pumpkin", "南瓜书（机器学习公式详解）", "pumpkin.pdf", 220),
          makeMaterial("rm_j_math", "初中数学", "js_math.pdf", 160),
        ],
        { title: "初三语文考前急救单" },
      ),
    ).toBe("rm_pumpkin");
    expect(
      pickBestMaterialForCheatsheet(
        [
          makeMaterial("rm_pumpkin", "南瓜书（机器学习公式详解）", "pumpkin.pdf", 220),
          makeMaterial("rm_h_eng", "高一英语必修一", "hs_eng.pdf", 160),
        ],
        { title: "高中数学考前急救单" },
      ),
    ).toBe("rm_pumpkin");
    expect(
      pickBestMaterialForCheatsheet(
        [
          makeMaterial("rm_pumpkin", "南瓜书（机器学习公式详解）", "pumpkin.pdf", 220),
          makeMaterial("rm_g_math", "研究生数学分析", "grad_math.pdf", 200),
          makeMaterial("rm_8_eng", "八年级英语上册", "g8_eng.pdf", 120),
          makeMaterial("rm_rj_cn", "人教版语文", "rj_cn.pdf", 120),
        ],
        { title: "研究生化学考前急救单" },
      ),
    ).toBe("rm_pumpkin");
    expect(
      pickBestMaterialForCheatsheet(
        [
          makeMaterial("rm_pumpkin", "南瓜书（机器学习公式详解）", "pumpkin.pdf", 220),
          makeMaterial("rm_8_eng", "八年级英语上册", "g8_eng.pdf", 120),
        ],
        { title: "高三年级化学考前急救单" },
      ),
    ).toBe("rm_pumpkin");
    expect(
      pickBestMaterialForCheatsheet(
        [
          makeMaterial("rm_pumpkin", "南瓜书（机器学习公式详解）", "pumpkin.pdf", 220),
          makeMaterial("rm_rj_cn", "人教版语文", "rj_cn.pdf", 120),
        ],
        { title: "人教版化学考前急救单" },
      ),
    ).toBe("rm_pumpkin");
    // Odd-length generic prefix (新高考) must still extract core subject cleanly, and STEM English editions stay STEM
    expect(
      pickBestMaterialForCheatsheet(
        [
          makeMaterial("rm_pumpkin", "南瓜书（机器学习公式详解）", "pumpkin.pdf", 220),
          makeMaterial("rm_hist", "中国历史纲要", "history.pdf", 150),
        ],
        { title: "新高考历史考前急救单" },
      ),
    ).toBe("rm_hist");
    expect(
      pickBestMaterialForCheatsheet(
        [
          makeMaterial("rm_pumpkin", "南瓜书（机器学习公式详解）", "pumpkin.pdf", 220),
          makeMaterial("rm_phys_en", "Physics (English Edition)", "phys_en.pdf", 200),
          makeMaterial("rm_eng", "University English Reading", "uni_eng.pdf", 180),
        ],
        { title: "高中物理考前急救单" },
      ),
    ).toBe("rm_phys_en");
    expect(
      pickBestMaterialForCheatsheet(
        [
          makeMaterial("rm_pumpkin", "南瓜书（机器学习公式详解）", "pumpkin.pdf", 220),
          makeMaterial("rm_phys_en", "Physics (English Edition)", "phys_en.pdf", 200),
          makeMaterial("rm_eng", "University English Reading", "uni_eng.pdf", 180),
        ],
        { title: "University English Exam Cheatsheet" },
      ),
    ).toBe("rm_eng");

    // Full ExamCheatsheetModal integration check + refresh on reopen after new textbook upload
    vi.spyOn(closedLoopApi, "generateExamCheatsheet").mockResolvedValue({
      title: "考前 1 页急救单",
      markdown: "# 高数急救单",
      habits_count: 1,
      stubborn_count: 1,
      illusions_count: 0,
      weak_kps_count: 1,
      priority_kps: [{ kp_id: "u_calc.u03.t03.s1", title: "泰勒展开", tier: "A" }],
      redlines: [{ title: "等价无穷小替换前提", prescription: "仅限乘除因子使用", source: "subject_rule" }],
    });
    const listSpy = vi
      .spyOn(readingApi, "listMaterials")
      .mockResolvedValueOnce([materials[0], materials[1]])
      .mockResolvedValueOnce(materials);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ items: [] }), { status: 200 })),
    );

    const view = render(<ExamCheatsheetModal open onClose={vi.fn()} pathId="path_calc" courseFilter="u_calc" />);
    expect(await screen.findByTestId("exam-cheatsheet-content")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("cheatsheet-upgrade-knowledge-sheet-btn"));
    const select1 = (await screen.findByTestId("ks-upgrade-material-select")) as HTMLSelectElement;
    // Before 高数 is uploaded, falls back to same math family (线代) over ML 南瓜书
    await waitFor(() => expect(select1.value).toBe("rm_linalg"));

    // Close and reopen after user uploads 高等数学复习讲义 -> refreshes materials and selects 高数
    view.rerender(<ExamCheatsheetModal open={false} onClose={vi.fn()} pathId="path_calc" courseFilter="u_calc" />);
    view.rerender(<ExamCheatsheetModal open onClose={vi.fn()} pathId="path_calc" courseFilter="u_calc" />);
    expect(await screen.findByTestId("exam-cheatsheet-content")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("cheatsheet-upgrade-knowledge-sheet-btn"));
    const select2 = (await screen.findByTestId("ks-upgrade-material-select")) as HTMLSelectElement;
    await waitFor(() => expect(select2.value).toBe("rm_calc"));
    expect(listSpy).toHaveBeenCalledTimes(2);
  });

  it("renders narrow depth-2 source anchor as compact single-line badge without text wrapping or mid-sentence truncation", () => {
    const fullSentence =
      "本章涵盖二次型化标准形与正定性判别，数学一还要求 n 维向量空间的基变换与坐标变换公式。";
    const deckWithLongRootAndNarrowBranch: KnowledgeSheetDeck = {
      schemaVersion: "1.0.0",
      deckId: "ksd_layout_fix_01",
      title: "线性代数：第四章 向量组的线性相关性与向量空间基变换全景挂图",
      subjectId: "u_linalg",
      language: "zh",
      sources: [{ materialId: "rm_11a191400001", role: "textbook", title: "线性代数复习讲义" }],
      pages: [
        {
          pageId: "pg_layout_1",
          pageOrder: 0,
          title: "第四章 向量组的线性相关性与基变换全景挂图",
          primaryArchetype: "brace_taxonomy",
          aspectTarget: "a4_landscape",
          pageSpan: [59, 74],
          nodes: [
            {
              id: "n_root",
              parentId: null,
              orderIndex: 0,
              tier: "root",
              zoomLevel: "L1",
              title: "第四章 向量组的线性相关性与基变换全景挂图",
            },
            {
              id: "n_pillar",
              parentId: "n_root",
              orderIndex: 0,
              tier: "pillar",
              zoomLevel: "L1",
              title: "线性表出与基变换",
            },
            {
              id: "n_branch",
              parentId: "n_pillar",
              orderIndex: 0,
              tier: "concept",
              zoomLevel: "L1",
              title: "向量空间基变换",
              sourceAnchors: [
                {
                  materialId: "rm_11a191400001",
                  locator: 3,
                  quote: "向量空间基变换",
                  groundingType: "verbatim_source",
                  matchScore: 0.92,
                },
              ],
            },
            {
              id: "n_leaf",
              parentId: "n_branch",
              orderIndex: 0,
              tier: "corollary",
              zoomLevel: "L1",
              title: "数学一专项要求",
              slots: {
                features: [fullSentence],
              },
            },
          ],
          edges: [
            { id: "e1", source: "n_root", target: "n_pillar", kind: "brace_child" },
            { id: "e2", source: "n_pillar", target: "n_branch", kind: "brace_child" },
            { id: "e3", source: "n_branch", target: "n_leaf", kind: "brace_child" },
          ],
        },
      ],
      userOverrides: { version: 1, nodes: {} },
    };

    const { container } = render(
      <KnowledgeSheetPageRenderer
        deck={deckWithLongRootAndNarrowBranch}
        page={deckWithLongRootAndNarrowBranch.pages[0]}
        pageIndex={0}
        totalPages={1}
        zoomLevel="L3"
        clozeMode="none"
        revealedClozeIds={new Set()}
        onToggleCloze={vi.fn()}
        materialId="rm_11a191400001"
      />,
    );

    // Narrow depth-2 anchor chip must be compact single-line ("p.3") with full match status in aria-label
    const compactChip = container.querySelector('[data-compact-chip="true"]') as HTMLElement | null;
    expect(compactChip).not.toBeNull();
    expect(compactChip?.textContent?.trim()).toBe("p.3");
    expect(compactChip?.getAttribute("aria-label")).toContain("原文位置已匹配");

    // Full sentence renders completely without mid-sentence truncation
    expect(container.textContent).toContain(fullSentence);

    // CSS guard: vertical title wraps cleanly (no clipping) and source chip stays single-line
    const cssText = fs.readFileSync(
      path.resolve(process.cwd(), "features/knowledge-sheet/knowledge-sheet.css"),
      "utf8",
    );
    expect(cssText).toMatch(/\.ks-src-chip\s*\{[^}]*white-space:\s*nowrap/);
    expect(cssText).toMatch(/\.ks-root-title-v\s*\{[^}]*white-space:\s*normal/);
  });

  it("never shows stale resume button after verification_report + partial_deck_saved=false and offers clean rebuild with null deck_id", async () => {
    const streamBodies: Array<Record<string, unknown>> = [];
    const fetchMock = vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/stream")) {
        const body = JSON.parse(String(init?.body || "{}"));
        streamBodies.push(body);
        if (streamBodies.length === 1) {
          // Exact v1.2.7 failure sequence: skeleton(unsaved ID) -> budget_plan -> verification_report(empty=8) -> error(partial_deck_saved=false)
          const sse = [
            `event: skeleton\ndata: ${JSON.stringify({
              deck_id: "ksd_unsaved_temp_01",
              revision: 1,
              pages: [GOLDEN_DECK.pages[0]],
            })}\n\n`,
            `event: budget_plan\ndata: ${JSON.stringify({
              pages: [
                {
                  page_id: "pg_61",
                  root_id: "ks_pg_61_r_realroot",
                  title: "特征值与谱",
                  primaryArchetype: "brace_taxonomy",
                  page_span: [61, 62],
                  branch_plan: [],
                },
              ],
            })}\n\n`,
            `event: verification_report\ndata: ${JSON.stringify({
              empty_branches: 8,
              pending_branches: 8,
              katex_fixed_count: 0,
              katex_failed_ids: [],
              downgraded_anchors: 0,
              sympy_verified_count: 0,
            })}\n\n`,
            `event: error\ndata: ${JSON.stringify({
              code: "generation_timeout",
              message: "生成超时：模型响应过慢或达到时间预算上限。",
              recoverable: true,
              partial_deck_saved: false,
            })}\n\n`,
          ].join("");
          return new Response(sse, { status: 200, headers: { "Content-Type": "text/event-stream" } });
        }
        return new Response(
          `event: done\ndata: ${JSON.stringify({ deck_id: "ksd_recovered_02", ai_base_rev: 1, elapsed_ms: 50 })}\n\n`,
          { status: 200, headers: { "Content-Type": "text/event-stream" } },
        );
      }
      if (url.includes("/knowledge-sheets/ksd_recovered_02")) {
        return new Response(
          JSON.stringify({ deck: { ...GOLDEN_DECK, deckId: "ksd_recovered_02" }, status: "ready", snapshots: [] }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/knowledge-sheets")) {
        return new Response(JSON.stringify({ items: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return new Response(JSON.stringify({ outline: [], unit_count: 140 }), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<KnowledgeSheetWorkbench materialId="rm_linalg_404_guard" />);
    const genBtn = await screen.findByTestId("ks-generate-btn");
    fireEvent.click(genBtn);

    expect(await screen.findByText(/生成超时/)).toBeInTheDocument();
    // Must NEVER display resume-partial button for an unsaved deck_id!
    expect(screen.queryByTestId("ks-resume-partial-btn")).toBeNull();
    // Instead displays a clean "重新生成" recovery button in the error banner
    const errorRebuildBtn = screen.getByTestId("ks-error-rebuild-btn");
    expect(errorRebuildBtn).toHaveTextContent("重新生成");

    fireEvent.click(errorRebuildBtn);
    await waitFor(() => expect(streamBodies).toHaveLength(2));
    expect(streamBodies[1]).toMatchObject({
      force_rebuild: true,
      rebuild_deck_id: null,
    });
    expect(streamBodies[1].resume_partial).toBeUndefined();
  });

  it("disables/degrades cloze self-test gracefully when 0 clozeable targets exist and never blanks the canvas", () => {
    const plainFallbackDeck: KnowledgeSheetDeck = {
      schemaVersion: "1.0.0",
      deckId: "ksd_no_cloze_01",
      title: "纯文本无公式挂图",
      subjectId: "general",
      language: "zh",
      sources: [{ materialId: "rm_plain", role: "textbook", title: "讲义", unitCount: 2 }],
      pages: [
        {
          pageId: "pg_plain",
          pageOrder: 0,
          title: "纯要点页",
          primaryArchetype: "brace_taxonomy",
          aspectTarget: "a4_landscape",
          pageSpan: [1, 2],
          nodes: [
            { id: "n_r", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "纯要点页" },
            { id: "n_p1", parentId: "n_r", orderIndex: 0, tier: "pillar", zoomLevel: "L1", title: "核心概念组" },
            {
              id: "n_c1",
              parentId: "n_p1",
              orderIndex: 0,
              tier: "concept",
              zoomLevel: "L1",
              title: "特征多项式说明",
              slots: { features: ["该节点仅含普通文字说明，不含可挖空公式或红线。"] },
            },
          ],
          edges: [
            { id: "e1", source: "n_r", target: "n_p1", kind: "brace_child" },
            { id: "e2", source: "n_p1", target: "n_c1", kind: "brace_child" },
          ],
        },
      ],
      userOverrides: { version: 1, nodes: {} },
    };

    const { container } = render(
      <KnowledgeSheetWorkbench materialId="rm_plain" initialDeck={plainFallbackDeck} />,
    );

    const select = screen.getByTestId("ks-cloze-select") as HTMLSelectElement;
    const allOption = select.querySelector('option[value="all"]') as HTMLOptionElement;
    const formulaOption = select.querySelector('option[value="formulas"]') as HTMLOptionElement;
    const redlineOption = select.querySelector('option[value="redlines"]') as HTMLOptionElement;
    expect(allOption.disabled).toBe(true);
    expect(formulaOption.disabled).toBe(true);
    expect(redlineOption.disabled).toBe(true);

    // Even if programmatically triggered, refuses broken "0 / 0" state, displays notice, and keeps content visible
    fireEvent.change(select, { target: { value: "all" } });
    expect(select.value).toBe("none");
    expect(screen.queryByTestId("ks-cloze-status")).toBeNull();
    expect(container.textContent).toContain("当前页暂无可挖空条目");
    expect(container.textContent).toContain("该节点仅含普通文字说明，不含可挖空公式或红线。");

    // Single-pillar sheet uses compact horizontal root layout instead of tall vertical spine
    expect(container.querySelector(".ks-depth-0.is-compact-root")).not.toBeNull();
  });

  it("renders clean empty brace state, deduplicates repeated supplement slots, and keeps toolbar wrapping without horizontal clip", () => {
    const emptyBraceDeck: KnowledgeSheetDeck = {
      schemaVersion: "1.0.0",
      deckId: "ksd_empty_brace_01",
      title: "空分支挂图",
      subjectId: "u_linalg",
      language: "zh",
      sources: [{ materialId: "rm_empty", role: "textbook", title: "线代", unitCount: 2 }],
      pages: [
        {
          pageId: "pg_empty",
          pageOrder: 0,
          title: "特征值与谱：多项式、迹行列式与重数关系",
          primaryArchetype: "brace_taxonomy",
          aspectTarget: "a4_landscape",
          pageSpan: [61, 61],
          nodes: [
            { id: "root_only", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "特征值与谱：多项式、迹行列式与重数关系" },
          ],
          edges: [],
        },
      ],
      userOverrides: { version: 1, nodes: {} },
    };

    const { container } = render(
      <KnowledgeSheetPageRenderer
        deck={emptyBraceDeck}
        page={emptyBraceDeck.pages[0]}
        pageIndex={0}
        totalPages={1}
        zoomLevel="L3"
        clozeMode="none"
        revealedClozeIds={new Set()}
        onToggleCloze={vi.fn()}
        materialId="rm_empty"
      />,
    );

    // Empty brace renders clean horizontal empty state instead of vertical spine colliding with bottom,
    // and shows idle empty copy (not active streaming progress) when isStreaming is false
    const emptyState = screen.getByTestId("ks-brace-empty-state");
    expect(emptyState).toBeInTheDocument();
    expect(emptyState.textContent).toContain("暂未生成内容");
    expect(container.querySelector(".ks-root-title-v")).toBeNull();

    // CSS guard for 1440x900 modal: toolbar wraps gracefully with overflow-x: visible (no right-edge clipping of "全屏工作台")
    const cssText = fs.readFileSync(
      path.resolve(process.cwd(), "features/knowledge-sheet/knowledge-sheet.css"),
      "utf8",
    );
    expect(cssText).toMatch(/\.ks-toolbar\s*\{[^}]*flex-wrap:\s*wrap/);
    expect(cssText).toMatch(/\.ks-toolbar\s*\{[^}]*overflow-x:\s*visible/);
    expect(cssText).toMatch(/\.ks-depth-0\.is-compact-root\s+\.ks-root-title-v/);
  });

  it("never shows 0/0 Cloze on Page 0 Overview (with cross_link conditionLabel edges) or formula-less Contrast Matrix, and uses compact root on sparse 2-pillar overview", () => {
    const overviewAndMatrixDeck: KnowledgeSheetDeck = {
      schemaVersion: "1.0.0",
      deckId: "ksd_overview_cloze_01",
      title: "线性代数挂图",
      subjectId: "u_linalg",
      language: "zh",
      sources: [{ materialId: "rm_ov", role: "textbook", title: "线代", unitCount: 140 }],
      atlasOverviewPageId: "pg_atlas_overview",
      pages: [
        {
          pageId: "pg_atlas_overview",
          pageOrder: 0,
          title: "特征值与谱 · 总纲鸟瞰",
          coreThesis: "全篇专题导览总纲",
          primaryArchetype: "brace_taxonomy",
          aspectTarget: "a4_landscape",
          pageSpan: [61, 62],
          nodes: [
            { id: "ov_r", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "特征值与谱 · 总纲鸟瞰" },
            {
              id: "ks_ov_jump_pg_1",
              parentId: "ov_r",
              orderIndex: 0,
              tier: "pillar",
              zoomLevel: "L1",
              title: "特征多项式",
              subtitle: "第 2 页 · p.61-61",
              formulas: [{ id: "ov_f0", latex: "\\det(tI-A)=0", isCoreLaw: true, clozeable: false, katexVerified: true }],
            },
            {
              id: "ks_ov_jump_pg_2",
              parentId: "ov_r",
              orderIndex: 1,
              tier: "pillar",
              zoomLevel: "L1",
              title: "对照矩阵页",
              subtitle: "第 3 页 · p.62-62",
            },
          ],
          edges: [
            { id: "e_ov_0", source: "ov_r", target: "ks_ov_jump_pg_1", kind: "brace_child" },
            { id: "e_ov_1", source: "ov_r", target: "ks_ov_jump_pg_2", kind: "brace_child" },
            // Real synthesize_overview_page emits cross_link edges with conditionLabel — BraceTaxonomyView never renders these!
            { id: "e_ov_link_0", source: "ks_ov_jump_pg_1", target: "ks_ov_jump_pg_2", kind: "cross_link", conditionLabel: "第 3 页" },
          ],
        },
        {
          pageId: "pg_1",
          pageOrder: 1,
          title: "特征多项式页",
          primaryArchetype: "brace_taxonomy",
          aspectTarget: "a4_landscape",
          pageSpan: [61, 61],
          nodes: [
            { id: "r1", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "特征多项式页" },
            { id: "p1", parentId: "r1", orderIndex: 0, tier: "pillar", zoomLevel: "L1", title: "谱恒等式" },
            {
              id: "c1",
              parentId: "p1",
              orderIndex: 0,
              tier: "concept",
              zoomLevel: "L1",
              title: "迹与行列式",
              formulas: [{ id: "f1", latex: "\\operatorname{tr} A = \\sum \\lambda_i", isCoreLaw: true, katexVerified: true }],
            },
          ],
          edges: [
            { id: "e1", source: "r1", target: "p1", kind: "brace_child" },
            { id: "e2", source: "p1", target: "c1", kind: "brace_child" },
          ],
        },
        {
          pageId: "pg_2",
          pageOrder: 2,
          title: "无公式对照矩阵",
          primaryArchetype: "contrast_matrix",
          aspectTarget: "a4_landscape",
          pageSpan: [62, 62],
          nodes: [
            { id: "r2", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "无公式对照矩阵" },
            { id: "cm_n1", parentId: "r2", orderIndex: 0, tier: "concept", zoomLevel: "L1", title: "一般方阵" },
            { id: "cm_n2", parentId: "r2", orderIndex: 1, tier: "concept", zoomLevel: "L1", title: "实对称矩阵" },
          ],
          edges: [],
          contrastMatrix: {
            groups: [
              {
                groupId: "g1",
                title: "性质对比",
                columns: [
                  { key: "diag", label: "可对角化条件", isClozeTarget: true },
                  { key: "note", label: "备注" }, // isClozeTarget omitted => NOT clozeable in ContrastMatrixView
                ],
                rows: [
                  { rowId: "rw1", nodeId: "cm_n1", itemLabel: "一般方阵", cells: { diag: "几何重数等于代数重数", note: "未必正交" } },
                  { rowId: "rw2", nodeId: "cm_n2", itemLabel: "实对称矩阵", cells: { diag: "恒可正交对角化", note: "特征值全实" } },
                ],
              },
            ],
          },
        },
      ],
      userOverrides: { version: 1, nodes: {} },
    };

    const { container } = render(
      <KnowledgeSheetWorkbench materialId="rm_ov" initialDeck={overviewAndMatrixDeck} />,
    );

    // 1) Page 0 Overview: ALL cloze options must be disabled (cross_link edges are NOT rendered by BraceTaxonomyView)
    const select = screen.getByTestId("ks-cloze-select") as HTMLSelectElement;
    expect((select.querySelector('option[value="formulas"]') as HTMLOptionElement).disabled).toBe(true);
    expect((select.querySelector('option[value="redlines"]') as HTMLOptionElement).disabled).toBe(true);
    expect((select.querySelector('option[value="all"]') as HTMLOptionElement).disabled).toBe(true);
    // Sparse 2-pillar overview with 0 nested concept cards uses compact horizontal root
    expect(container.querySelector(".ks-depth-0.is-compact-root")).not.toBeNull();

    // 2) Enable Cloze on Page 1 (has 1 formula) -> shows 0 / 1, then switch back to Page 0 -> degrades to empty notice, NEVER "0 / 0"!
    fireEvent.click(screen.getByTestId("ks-page-tab-pg_1"));
    fireEvent.change(select, { target: { value: "all" } });
    expect(screen.getByTestId("ks-cloze-status").textContent).toContain("0 / 1");

    fireEvent.click(screen.getByTestId("ks-page-tab-pg_atlas_overview"));
    expect(screen.queryByTestId("ks-cloze-status")).toBeNull();
    expect(screen.getByTestId("ks-cloze-empty-notice")).toBeInTheDocument();

    // 3) Switch to Contrast Matrix page (no formula column, 1 clozeable non-formula column with 2 rows):
    //    "formulas" option must be disabled, while "redlines" / "all" work with 2 real cloze targets
    fireEvent.change(select, { target: { value: "none" } });
    fireEvent.click(screen.getByTestId("ks-page-tab-pg_2"));
    expect((select.querySelector('option[value="formulas"]') as HTMLOptionElement).disabled).toBe(true);
    expect((select.querySelector('option[value="redlines"]') as HTMLOptionElement).disabled).toBe(false);
    expect((select.querySelector('option[value="all"]') as HTMLOptionElement).disabled).toBe(false);
    fireEvent.change(select, { target: { value: "all" } });
    expect(screen.getByTestId("ks-cloze-status").textContent).toContain("0 / 2");
  });

  it("sanitizes legacy fallback diagnostic suffixes, distills long vertical root titles, and avoids consecutive duplicate slot tags", () => {
    expect(publicSheetTitle("特征值与谱 · 缺少双向推导依据，按分类树展示")).toBe("特征值与谱");
    expect(publicSheetTitle("矩阵对比 · 缺少可比较字段，按分类树展示")).toBe("矩阵对比");
    expect(distillRootSpineTitle("特征值与谱：特征多项式、重数与谱映射", "特征值与谱：特征多项式、重数与谱映射")).toBe("特征值与谱");
    expect(distillRootSpineTitle("运动的性质分类", "运动的性质分类")).toBe("运动的性质分类");
    expect(isRedundantRootTitle("铁三角转化网", "铁三角价态转化路径网")).toBe(true);
    expect(isRedundantRootTitle("物理学时空与场论演进", "物理学时空与场论演进泳道")).toBe(true);
    expect(isRedundantRootTitle("牛顿定律与能量", "电磁感应综述")).toBe(false);

    // Single-child connector aligns to anchorY
    const alignedPath = buildSingleConnectorPath(100, 1, 24);
    expect(alignedPath).toContain("24.5");

    const linalgDeck: KnowledgeSheetDeck = {
      schemaVersion: "1.0.0",
      deckId: "ksd_title_hygiene",
      title: "线性代数",
      subjectId: "u_linalg",
      language: "zh",
      sources: [{ materialId: "rm_la", title: "线代讲义", role: "textbook" }],
      pages: [
        {
          pageId: "pg_la_1",
          pageOrder: 0,
          title: "特征值与谱：特征多项式与重数 · 缺少双向推导依据，按分类树展示",
          coreThesis: "按代数重数计入全部特征值",
          primaryArchetype: "brace_taxonomy",
          aspectTarget: "a4_landscape",
          pageSpan: [61, 62],
          nodes: [
            { id: "r1", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "特征值与谱：特征多项式与重数 · 缺少双向推导依据，按分类树展示" },
            { id: "p1", parentId: "r1", orderIndex: 0, tier: "pillar", zoomLevel: "L1", title: "特征多项式与重数" },
            {
              id: "c1",
              parentId: "p1",
              orderIndex: 0,
              tier: "concept",
              zoomLevel: "L1",
              title: "特征值与特征空间",
              formulas: [{ id: "f1", latex: "Ax = \\lambda x", isCoreLaw: true, katexVerified: true }],
              slots: { laws: ["三角矩阵直接读对角元"] },
            },
            {
              id: "c2",
              parentId: "p1",
              orderIndex: 1,
              tier: "concept",
              zoomLevel: "L1",
              title: "特征向量线性无关",
              formulas: [{ id: "f2", latex: "\\lambda_1 \\neq \\lambda_2", isCoreLaw: false, katexVerified: true }],
              slots: { laws: ["不同特征值对应特征向量线性无关"] },
            },
          ],
          edges: [],
        },
      ],
      userOverrides: { version: 1, nodes: {} },
    };

    const { container } = render(
      <KnowledgeSheetWorkbench materialId="rm_la" initialDeck={linalgDeck} />,
    );

    // Diagnostic fallback suffix must NOT appear anywhere in visible text
    expect(container.textContent).not.toContain("缺少双向推导依据");
    expect(container.textContent).not.toContain("按分类树展示");
    // Root vertical spine is distilled rather than repeating the full compound title verbatim
    expect(container.querySelector(".ks-root-title-v")?.textContent).toBe("特征值与谱");
    // Horizontal thesis dek renders inside sheet header, NOT cramped vertical box
    expect(container.querySelector(".ks-sheet-thesis")?.textContent).toContain("按代数重数计入全部特征值");
    expect(container.querySelector(".ks-root-thesis-v")).toBeNull();
    // Formulas and laws use distinct labels (never consecutive duplicate "规律：")
    const c1Tags = Array.from(
      container.querySelectorAll('[data-node-id="c1"] .ks-slot-tag'),
    ).map((el) => el.textContent?.trim());
    expect(c1Tags).toEqual(["母式：", "规律："]);
    const c2Tags = Array.from(
      container.querySelectorAll('[data-node-id="c2"] .ks-slot-tag'),
    ).map((el) => el.textContent?.trim());
    expect(c2Tags).toEqual(["公式：", "规律："]);
  });

  it("handles English root spine distillation, latin horizontal root, quiet cloze state, fullscreen class, print Page 0 dedup, and chrono axis ruler", () => {
    // 1. Bilingual root spine distillation
    expect(
      distillRootSpineTitle(
        "Chapter 5: Eigenvalues & Diagonalization",
        "Chapter 5: Eigenvalues & Diagonalization",
      ),
    ).toBe("Eigenvalues & Diagonalization");
    expect(
      distillRootSpineTitle(
        "Eigenvalues & Spectrum: Polynomials, Multiplicities & Mapping",
        "Eigenvalues & Spectrum: Polynomials, Multiplicities & Mapping",
      ),
    ).toBe("Eigenvalues & Spectrum");
    expect(isLatinDominantText("Eigenvalues & Spectrum")).toBe(true);
    expect(isLatinDominantText("特征值与谱")).toBe(false);

    // 2. English deck renders horizontal latin root, suppresses redundant deck.subtitle when coreThesis exists,
    //    marks data-cloze-active in Cloze mode, consolidates Cram+Cloze into a single status strip, and marks fullscreen
    const enDeck: KnowledgeSheetDeck = {
      schemaVersion: "1.0.0",
      deckId: "ksd_en_polish",
      title: "Chapter 5: Eigenvalues",
      subtitle: "Linear Algebra · 5th Edition",
      subjectId: "u_linalg",
      language: "en",
      sources: [{ materialId: "rm_en", title: "LADR", role: "textbook" }],
      atlasOverviewPageId: "pg_en_0",
      pages: [
        {
          pageId: "pg_en_0",
          pageOrder: 0,
          title: "Chapter 5 Overview",
          coreThesis: "Overview of eigenvalues and spectral decomposition.",
          primaryArchetype: "brace_taxonomy",
          aspectTarget: "a4_landscape",
          pageSpan: [61, 74],
          nodes: [
            { id: "r0", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "Chapter 5: Eigenvalues & Diagonalization" },
            {
              id: "ks_ov_jump_pg_en_1",
              parentId: "r0",
              orderIndex: 0,
              tier: "pillar",
              zoomLevel: "L1",
              title: "Eigenvalues & Spectrum",
              formulas: [{ id: "f0", latex: "Ax = \\lambda x", isCoreLaw: true, katexVerified: true }],
              fsrsMetrics: { heatTier: "critical", avgRetrievability: 0.4, mistakeCount: 2 },
            },
          ],
          edges: [],
        },
        {
          pageId: "pg_en_1",
          pageOrder: 1,
          title: "Eigenvalues & Spectrum: Polynomials & Multiplicities",
          coreThesis: "Schur triangularization proves trace and determinant identities.",
          primaryArchetype: "brace_taxonomy",
          aspectTarget: "a4_landscape",
          pageSpan: [61, 64],
          nodes: [
            { id: "r1", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "Eigenvalues & Spectrum: Polynomials & Multiplicities" },
            { id: "p1", parentId: "r1", orderIndex: 0, tier: "pillar", zoomLevel: "L1", title: "Characteristic Polynomial" },
            {
              id: "c1",
              parentId: "p1",
              orderIndex: 0,
              tier: "concept",
              zoomLevel: "L1",
              title: "Eigenspaces",
              formulas: [{ id: "f1", latex: "Ax = \\lambda x", isCoreLaw: true, katexVerified: true }],
              fsrsMetrics: { heatTier: "critical", avgRetrievability: 0.42, mistakeCount: 2 },
            },
            {
              id: "c2",
              parentId: "p1",
              orderIndex: 1,
              tier: "concept",
              zoomLevel: "L1",
              title: "Trace Identity",
              formulas: [{ id: "f2", latex: "\\operatorname{tr}(A) = \\sum \\lambda_i", isCoreLaw: true, katexVerified: true }],
              fsrsMetrics: { heatTier: "mastered", avgRetrievability: 0.95, mistakeCount: 0 },
            },
          ],
          edges: [],
        },
      ],
      userOverrides: { version: 1, nodes: {} },
    };

    const { container } = render(
      <KnowledgeSheetWorkbench
        materialId="rm_en"
        initialDeck={enDeck}
        isFullscreen
        onToggleFullscreen={() => {}}
      />,
    );

    // Fullscreen class on root workbench
    expect(container.querySelector(".ks-workbench.is-fullscreen")).not.toBeNull();
    // Deck subtitle suppressed when page coreThesis is present
    expect(container.querySelector(".ks-sheet-subtitle")).toBeNull();
    // Latin root marker & distilled chapter title
    const depth0 = container.querySelector(".ks-depth-0");
    expect(depth0?.getAttribute("data-root-script")).toBe("latin");
    expect(container.querySelector(".ks-root-title-v")?.textContent).toBe("Eigenvalues & Diagonalization");

    // Switch to Page 1 and enable BOTH Cram + Cloze: single status strip holds both without duplicating bars
    fireEvent.click(screen.getByTestId("ks-page-tab-pg_en_1"));
    fireEvent.click(screen.getByTestId("ks-cram-toggle-btn"));
    fireEvent.change(screen.getByTestId("ks-cloze-select"), { target: { value: "all" } });
    expect(container.querySelector(".ks-sheet-inner")?.getAttribute("data-cloze-active")).toBe("true");
    const statusStrips = container.querySelectorAll(".ks-status-strip.is-visible");
    expect(statusStrips.length).toBe(1);
    expect(statusStrips[0].querySelector('[data-testid="ks-cram-summary"]')).not.toBeNull();
    expect(statusStrips[0].querySelector('[data-testid="ks-cloze-status"]')).not.toBeNull();

    cleanup();

    // 3. Print mode Page 0 does NOT duplicate coreThesis in ks-print-index
    const { container: printContainer } = render(
      <KnowledgeSheetPageRenderer
        deck={enDeck}
        page={enDeck.pages[0]}
        pageIndex={0}
        totalPages={2}
        zoomLevel="L3"
        clozeMode="none"
        revealedClozeIds={new Set()}
        onToggleCloze={() => {}}
        isPrintMode
      />,
    );
    const thesisMatches = (printContainer.textContent ?? "").match(
      /Overview of eigenvalues and spectral decomposition\./g,
    );
    expect(thesisMatches?.length).toBe(1);

    cleanup();

    // 4. ChronoCausalLaneView renders global axis ruler and deduplicates shared same-year epoch header
    const v3Deck = JSON.parse(
      fs.readFileSync(
        path.resolve(
          process.cwd(),
          "../tests/fixtures/knowledge_sheet/golden_deck_v3.json",
        ),
        "utf8",
      ),
    ) as KnowledgeSheetDeck;
    const chronoPage = v3Deck.pages.find((p) => p.primaryArchetype === "chrono_causal_lane")!;
    const { container: chronoContainer } = render(
      <KnowledgeSheetPageRenderer
        deck={v3Deck}
        page={chronoPage}
        pageIndex={6}
        totalPages={7}
        zoomLevel="L3"
        clozeMode="none"
        revealedClozeIds={new Set()}
        onToggleCloze={() => {}}
      />,
    );
    const axisTicks = Array.from(chronoContainer.querySelectorAll(".ks-chrono-axis-year")).map(
      (el) => el.textContent?.trim(),
    );
    expect(axisTicks).toEqual(["1687", "1865", "1905"]);
    // Lane 1 has two 1687 events sharing ONE epoch header (so "1687" appears once in lane 1 track, not twice)
    const lane1 = chronoContainer.querySelector('[data-lane-id="lane_classic"]')!;
    const lane1Headers = Array.from(lane1.querySelectorAll(".ks-event-time")).map((el) =>
      el.textContent?.trim(),
    );
    expect(lane1Headers).toEqual(["1687"]);
  });
});

describe("v1.2.8 real-machine fixes: Atlas scroll, sole-pillar collapse, Undo/Redo labels, A3 & contrast_matrix PDF print", () => {
  it("AtlasOverviewBar exposes horizontal scroll buttons and translates vertical wheel to horizontal scroll", () => {
    const manyPages = Array.from({ length: 12 }, (_, idx) => ({
      ...GOLDEN_DECK.pages[0],
      pageId: `pg_scroll_${idx + 1}`,
      pageOrder: idx,
      title: `第${idx + 1}章 概率论专题 ${idx + 1}`,
      pageSpan: [idx * 10 + 1, (idx + 1) * 10] as [number, number],
    }));
    const onSelect = vi.fn();
    const { container } = render(
      <AtlasOverviewBar
        deck={{ ...GOLDEN_DECK, pages: manyPages }}
        activePageIndex={0}
        onSelectPage={onSelect}
      />,
    );

    const rail = container.querySelector(".ks-atlas-bar") as HTMLElement;
    expect(rail).not.toBeNull();
    // Simulate overflow so scroll buttons appear
    Object.defineProperty(rail, "scrollWidth", { value: 1600, configurable: true });
    Object.defineProperty(rail, "clientWidth", { value: 400, configurable: true });
    Object.defineProperty(rail, "scrollLeft", { value: 120, writable: true, configurable: true });
    const scrollByMock = vi.fn((opts?: ScrollToOptions | number) => {
      if (typeof opts === "object" && opts && typeof opts.left === "number") {
        rail.scrollLeft += opts.left;
      }
    });
    rail.scrollBy = scrollByMock as typeof rail.scrollBy;

    fireEvent.scroll(rail);
    const leftBtn = screen.getByTestId("ks-atlas-scroll-left");
    const rightBtn = screen.getByTestId("ks-atlas-scroll-right");
    expect(leftBtn).toBeInTheDocument();
    expect(rightBtn).toBeInTheDocument();

    fireEvent.click(rightBtn);
    expect(rail.scrollBy).toHaveBeenCalled();

    const prevLeft = rail.scrollLeft;
    fireEvent.wheel(rail, { deltaY: 80, deltaX: 0 });
    expect(rail.scrollLeft).toBe(prevLeft + 80);
  });

  it("BraceTaxonomyView collapses redundant single-pillar duplicate root title into one spine while preserving actions", () => {
    const singlePillarPage: KnowledgeSheetDeck["pages"][number] = {
      ...GOLDEN_DECK.pages[0],
      pageId: "pg_sole_pillar",
      title: "参数估计 · 点估计与最大似然估计",
      nodes: [
        {
          id: "r_sole",
          parentId: null,
          orderIndex: 0,
          tier: "root",
          zoomLevel: "L1",
          title: "参数估计 · 点估计与最大似然估计",
        },
        {
          id: "p_sole",
          parentId: "r_sole",
          orderIndex: 0,
          tier: "pillar",
          zoomLevel: "L1",
          title: "点估计与最大似然估计",
        },
        {
          id: "c_sole_1",
          parentId: "p_sole",
          orderIndex: 0,
          tier: "concept",
          zoomLevel: "L1",
          title: "矩估计",
          conditionBadge: { lines: ["总体矩存在且参数可识别"] },
          slots: { laws: ["样本矩依概率收敛于总体矩"] },
        },
        {
          id: "c_sole_2",
          parentId: "p_sole",
          orderIndex: 1,
          tier: "concept",
          zoomLevel: "L1",
          title: "最大似然估计",
          conditionBadge: { lines: ["似然函数可微"] },
          slots: { laws: ["不变性"] },
        },
      ],
      edges: [
        { id: "e_rp", source: "r_sole", target: "p_sole", kind: "brace_child" },
        { id: "e_pc1", source: "p_sole", target: "c_sole_1", kind: "brace_child" },
        { id: "e_pc2", source: "p_sole", target: "c_sole_2", kind: "brace_child" },
      ],
    };

    const { container } = render(
      <KnowledgeSheetPageRenderer
        deck={{ ...GOLDEN_DECK, pages: [singlePillarPage] }}
        page={singlePillarPage}
        pageIndex={0}
        totalPages={1}
        zoomLevel="L3"
        clozeMode="none"
        revealedClozeIds={new Set()}
        onToggleCloze={() => {}}
        onOpenBranchExpand={vi.fn()}
      />,
    );

    const depth0 = container.querySelector(".ks-depth-0.is-collapsed-sole-pillar");
    expect(depth0).not.toBeNull();
    // Title must NOT be duplicated side-by-side in both root spine and a redundant middle pillar
    const occurrences = (depth0?.textContent ?? "").match(/点估计与最大似然估计/g) ?? [];
    expect(occurrences.length).toBe(1);
    // Expand action on the collapsed pillar remains accessible
    expect(container.querySelector('[data-testid="ks-expand-trigger-p_sole"]')).not.toBeNull();
  });

  it("partitionPrintPage cleanly bisects dense contrast_matrix pages without losing rows", () => {
    const matrixPage: KnowledgeSheetDeck["pages"][number] = {
      ...GOLDEN_DECK.pages[0],
      pageId: "pg_cm_big",
      primaryArchetype: "contrast_matrix",
      nodes: [
        { id: "r_cm", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "常见分布" },
        ...Array.from({ length: 8 }, (_, i) => ({
          id: `cm_n_${i}`,
          parentId: "r_cm",
          orderIndex: i,
          tier: "concept" as const,
          zoomLevel: "L1" as const,
          title: `分布 ${i + 1}`,
        })),
      ],
      edges: [],
      contrastMatrix: {
        groups: [
          {
            groupId: "g_dist",
            title: "离散与连续分布",
            columns: [
              { key: "pmf", label: "分布律" },
              { key: "ev", label: "期望方差" },
            ],
            rows: Array.from({ length: 8 }, (_, i) => ({
              rowId: `row_${i}`,
              nodeId: `cm_n_${i}`,
              itemLabel: `分布 ${i + 1}`,
              cells: { pmf: `P_${i}`, ev: `E_${i}` },
            })),
          },
        ],
      },
    };

    const parts = partitionPrintPage(matrixPage, new Set(["pg_cm_big"]));
    expect(parts).not.toBeNull();
    expect(parts?.length).toBe(2);
    const allRowIds = (parts ?? []).flatMap((p) =>
      (p.contrastMatrix?.groups ?? []).flatMap((g) => g.rows.map((r) => r.rowId)),
    );
    expect(allRowIds).toEqual(Array.from({ length: 8 }, (_, i) => `row_${i}`));
    expect(parts?.[0].pageId).not.toBe(parts?.[1].pageId);
  });

  it("renders explicit Undo/Redo labels and exports A3 pageSize when deck pages use a3_poster", async () => {
    const a3Deck: KnowledgeSheetDeck = {
      ...GOLDEN_DECK,
      deckId: "ksd_a3_export_01",
      pages: GOLDEN_DECK.pages.map((p) => ({ ...p, aspectTarget: "a3_poster" as const })),
    };
    const exportMock = vi.fn().mockResolvedValue({
      ok: false,
      error: "Error invoking remote method 'desktop:export-knowledge-sheet-pdf': Error: 导出被用户取消",
    });
    const prevBridge = (window as unknown as { deeptutorDesktop?: Record<string, unknown> }).deeptutorDesktop;
    (window as unknown as { deeptutorDesktop?: Record<string, unknown> }).deeptutorDesktop = {
      exportKnowledgeSheetPdf: exportMock,
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes(`/knowledge-sheets/${a3Deck.deckId}`)) {
        return new Response(JSON.stringify({ deck: a3Deck, status: "ready", snapshots: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/knowledge-sheets")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                deck_id: a3Deck.deckId,
                title: a3Deck.title,
                status: "ready",
                ai_base_rev: 1,
                page_count: a3Deck.pages.length,
                material_revision: 1,
                updated_at: "2026-12-15T10:00:00Z",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify({ items: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    try {
      render(
        <KnowledgeSheetWorkbench
          materialId="rm_a3_export_test"
          materialTitle={a3Deck.title}
          onJumpToLocator={vi.fn()}
        />,
      );

      const undoBtn = await screen.findByTestId("ks-undo-btn");
      const redoBtn = await screen.findByTestId("ks-redo-btn");
      expect(undoBtn.textContent).toContain("撤销");
      expect(redoBtn.textContent).toContain("重做");

      const exportBtn = screen.getByTestId("ks-export-pdf-btn");
      fireEvent.click(exportBtn);

      await waitFor(() => expect(exportMock).toHaveBeenCalledTimes(1));
      expect(exportMock).toHaveBeenCalledWith(
        expect.objectContaining({
          deckId: a3Deck.deckId,
          pageSize: "A3",
          landscape: true,
        }),
      );
      // Electron IPC prefix must be stripped in user-facing error banner
      await waitFor(() => {
        expect(screen.getByText("导出被用户取消")).toBeInTheDocument();
        expect(screen.queryByText(/Error invoking remote method/i)).toBeNull();
      });
    } finally {
      (window as unknown as { deeptutorDesktop?: Record<string, unknown> }).deeptutorDesktop = prevBridge;
    }
  });
});
