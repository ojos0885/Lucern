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
import {
  listMaterialKnowledgeSheets,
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
