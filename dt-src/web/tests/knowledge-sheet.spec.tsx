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
import { FigureCropRenderer } from "@/features/knowledge-sheet/Schematics";
import { KnowledgeSheetPageRenderer } from "@/features/knowledge-sheet/KnowledgeSheetPageRenderer";
import {
  applyOverridesToDeck,
  extractProtectedSuggestions,
  useSheetOverrides,
} from "@/features/knowledge-sheet/useSheetOverrides";
import {
  buildFigureCropUrl,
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
import type { KnowledgeSheetDeck } from "@/features/knowledge-sheet/types";
import { ExamCheatsheetModal } from "@/components/learning/ExamCheatsheetModal";
import { ReadingConceptMapModal } from "@/components/reading/ReadingConceptMapModal";
import * as closedLoopApi from "@/lib/closed-loop-api";
import * as readingApi from "@/lib/reading-api";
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
    expect(onJump).toHaveBeenCalledWith(12);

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

    const fsBtn = screen.getByTestId("concept-map-fullscreen-toggle");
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

    const fetchMock = vi.fn().mockImplementation(async (_url: RequestInfo | URL, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : {};
      const nextOv = JSON.parse(JSON.stringify(deckWithDetached.userOverrides));
      if (body.detached_action?.action === "restore") {
        nextOv.detachedOverrides = [];
        nextOv.nodes[body.detached_action.target_node_id] = { customNote: "注意边界条件" };
      } else if (body.nodes) {
        for (const [nid, patch] of Object.entries(body.nodes)) {
          if (patch === null) delete nextOv.nodes[nid];
          else nextOv.nodes[nid] = patch;
        }
      }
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
    await rollbackKnowledgeSheetSnapshot("rm_1", "deck_1", "snap_001", { workspaceId: "ws_v2" });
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
