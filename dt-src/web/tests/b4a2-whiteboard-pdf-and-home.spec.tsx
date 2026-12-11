import fs from "node:fs";
import path from "node:path";
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { initI18n } from "@/i18n/init";
import type { PdfDocument } from "@/lib/pdfjs-loader";
import type { FormulaAnatomyCardSpec, WhiteboardLessonDeck } from "@/features/whiteboard/transport/whiteboard-api";
import { FormulaAnatomyCard, isWideHeroFormula } from "@/features/whiteboard/charts/FormulaAnatomyCard";
import { WhiteboardLectureStage } from "@/features/whiteboard/components/WhiteboardLectureStage";
import { PdfPage } from "@/components/reading/PdfPage";
import { ChatWelcomeStage } from "@/features/chat/components/ChatWelcomeStage";
import { ExamCheatsheetModal } from "@/components/learning/ExamCheatsheetModal";
import { invalidateClientCache } from "@/lib/client-cache";

initI18n("en");

const mocks = vi.hoisted(() => ({
  fetchWhiteboardLessonDeck: vi.fn(),
  listWhiteboardHighlights: vi.fn(),
  fetchCoreMemoryCard: vi.fn(),
  fetchPageOcrBlocks: vi.fn(),
  generateExamCheatsheet: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => "/chat",
  useSearchParams: () => new URLSearchParams(""),
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
    back: vi.fn(),
    forward: vi.fn(),
    prefetch: vi.fn(),
    refresh: vi.fn(),
  }),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div data-testid="mock-md">{content}</div>,
}));

vi.mock("@/shared/ui/InlineMathText", () => ({
  InlineMathText: ({ text }: { text: string }) => <span>{text}</span>,
}));

vi.mock("@/features/whiteboard/transport/whiteboard-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/features/whiteboard/transport/whiteboard-api")>();
  return {
    ...actual,
    fetchWhiteboardLessonDeck: mocks.fetchWhiteboardLessonDeck,
    listWhiteboardHighlights: mocks.listWhiteboardHighlights,
    fetchCoreMemoryCard: mocks.fetchCoreMemoryCard,
    saveWhiteboardHighlight: vi.fn().mockResolvedValue({ id: "hl_1" }),
    gradeWhiteboardQuickCheck: vi.fn(),
    askWhiteboardBtw: vi.fn(),
  };
});

vi.mock("@/features/reading-patches/transport/ocr-blocks-client", () => ({
  fetchPageOcrBlocks: mocks.fetchPageOcrBlocks,
}));

vi.mock("@/lib/pdfjs-loader", () => ({
  outputScale: () => 1,
  pdfjsWasmUrl: () => "/pdfjs/wasm/",
  pdfjsCMapUrl: () => "/pdfjs/cmaps/",
  loadPdfjs: async () => ({
    TextLayer: class {
      async render() {}
      cancel() {}
    },
  }),
}));

vi.mock("@/lib/closed-loop-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/closed-loop-api")>();
  return {
    ...actual,
    generateExamCheatsheet: mocks.generateExamCheatsheet,
  };
});

vi.mock("@/lib/learning-outcomes-api", () => ({
  outcomeRequest: vi.fn().mockResolvedValue({ id: "out_1" }),
}));

vi.mock("@/components/chat/home/ContinueLearning", () => ({
  default: () => <div data-testid="continue-learning-stub" />,
}));

vi.mock("@/components/learning/AmbientAutopilotStrip", () => ({
  AmbientAutopilotStrip: () => <div data-testid="ambient-autopilot-stub" />,
}));

vi.mock("@/components/learning/HomeWarmHero", () => ({
  HomeWarmHero: () => <div data-testid="home-warm-hero" />,
}));

vi.mock("@/components/chat/home/FirstRunModelWizard", () => ({
  default: () => <div data-testid="first-run-wizard-stub" />,
}));

describe("Track 3 B4a2: Whiteboard, FormulaAnatomyCard, PdfPage OCR, Minimal /chat, Cheatsheet SWR", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    invalidateClientCache("exam-cheatsheet:");
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("1) WhiteboardLectureStage fixes scroll containers, MasteryStudy has flex-col, and deduplicates matching heading/markdown", async () => {
    const deck: WhiteboardLessonDeck = {
      schema_version: 1,
      deck_id: "deck_1",
      path_id: "path_calc",
      kp_id: "kp_deriv",
      subject_id: "u_calc",
      source_mode: "offline_s2d_a3",
      total_frames: 2,
      estimated_minutes: 5,
      familiar_progress: 0.4,
      frames: [
        {
          frame_id: "f1",
          frame_index: 0,
          lesson_phase: "p1_hook",
          keypoint_zh: "导数的几何意义",
          blocks: [
            {
              id: "b1",
              kind: "board_markdown",
              markdown: "### **导数的几何意义**",
            },
            {
              id: "b2",
              kind: "concept_heading",
              title: "导数的几何意义",
            },
            {
              id: "b3",
              kind: "concept_heading",
              title: "导数的几何意义",
              subtitle: "保留带副标题的卡片",
            },
            {
              id: "b4",
              kind: "board_markdown",
              markdown: "切线斜率等于函数在该点的导数值。",
            },
          ],
          narration: {
            tts_fallback_mode: "silent_timer",
            spoken_narration_zh: "导数表示切线斜率。",
            duration_ms: 4000,
            captions: [],
          },
        },
      ],
    };

    mocks.fetchWhiteboardLessonDeck.mockResolvedValue(deck);
    mocks.listWhiteboardHighlights.mockResolvedValue([]);
    mocks.fetchCoreMemoryCard.mockResolvedValue({
      schema_version: 1,
      language: "zh",
      subject_id: "u_calc",
      path_id: "path_calc",
      weak_spots: [],
      recent_breakthrough: "",
      pace_preference: "standard",
      rendered_text: "",
      char_count: 0,
      token_estimate: 0,
      user_overridden: false,
      updated_at: "2026-12-05T00:00:00Z",
    });

    render(
      <WhiteboardLectureStage
        pathId="path_calc"
        kpId="kp_deriv"
        kpTitle="导数的几何意义"
        subjectId="u_calc"
        language="zh"
        onEnterPractice={vi.fn()}
      />,
    );

    const stage = await screen.findByTestId("whiteboard-lecture-stage");
    expect(stage.className).toContain("h-full");

    const canvas = stage.querySelector(".wb-dot-grid") as HTMLElement;
    expect(canvas).toBeTruthy();
    expect(canvas.className).toContain("min-h-0");
    expect(canvas.className).toContain("flex-1");
    expect(canvas.className).toContain("overflow-y-auto");
    expect(canvas.className).toContain("overscroll-contain");
    expect(canvas.className).not.toContain("min-h-[420px]");

    // b1 (matching first short board_markdown) and b2 (matching concept_heading without subtitle) are deduplicated
    expect(document.getElementById("wb-block-b1")).toBeNull();
    expect(document.getElementById("wb-block-b2")).toBeNull();
    // b3 (has subtitle) and b4 (distinct explanation) remain rendered
    expect(document.getElementById("wb-block-b3")).not.toBeNull();
    expect(document.getElementById("wb-block-b4")).not.toBeNull();

    // Verify MasteryStudy.tsx whiteboard wrapper includes flex-col
    const masterySrc = fs.readFileSync(
      path.join(process.cwd(), "components", "space", "learning", "MasteryStudy.tsx"),
      "utf8",
    );
    expect(masterySrc).toContain(
      'className="flex min-h-0 flex-1 flex-col overflow-hidden',
    );
  });

  it("2) FormulaAnatomyCard switches wide formulas to lg:col-span-12 and scales via ResizeObserver without clipping", () => {
    expect(isWideHeroFormula("E = mc^2")).toBe(false);
    expect(isWideHeroFormula("a \\\\ b")).toBe(true);
    expect(isWideHeroFormula("\\begin{cases} x \\\\ y \\end{cases}")).toBe(true);
    expect(
      isWideHeroFormula(
        "f'(x_0) = \\lim_{\\Delta x \\to 0} \\frac{f(x_0+\\Delta x)-f(x_0)}{\\Delta x}",
      ),
    ).toBe(true);
    expect(isWideHeroFormula("机械能守恒条件是只有重力或弹力做功")).toBe(true);

    const baseSpec: FormulaAnatomyCardSpec = {
      kind: "formula_anatomy_card",
      title_zh: "Formula",
      intuition_one_liner_zh: "Intuition",
      hero_formula_latex: "E = mc^2",
      symbol_breakdowns: [
        {
          symbol_latex: "E",
          role_label_zh: "Energy",
          explanation_zh: "Total rest energy",
          semantic_tone: "focal",
        },
      ],
    };

    const { rerender } = render(<FormulaAnatomyCard spec={baseSpec} />);
    expect(screen.getByTestId("formula-anatomy-hero").className).toContain("lg:col-span-4");
    expect(screen.getByTestId("formula-anatomy-breakdowns").className).toContain("lg:col-span-8");

    // Mock ResizeObserver & layout widths to verify FitFormulaBox downscaling for wide formulas
    let roCallback: ResizeObserverCallback | null = null;
    class MockResizeObserver {
      constructor(cb: ResizeObserverCallback) {
        roCallback = cb;
      }
      observe() {}
      unobserve() {}
      disconnect() {}
    }
    vi.stubGlobal("ResizeObserver", MockResizeObserver);

    const wideSpec: FormulaAnatomyCardSpec = {
      ...baseSpec,
      hero_formula_latex:
        "f'(x_0) = \\lim_{\\Delta x \\to 0} \\frac{f(x_0+\\Delta x)-f(x_0)}{\\Delta x}",
    };
    rerender(<FormulaAnatomyCard spec={wideSpec} />);

    const hero = screen.getByTestId("formula-anatomy-hero");
    const breakdowns = screen.getByTestId("formula-anatomy-breakdowns");
    expect(hero.className).toContain("lg:col-span-12");
    expect(hero.className).toContain("overflow-hidden");
    expect(breakdowns.className).toContain("lg:col-span-12");
    expect(breakdowns.className).toContain("sm:grid-cols-2");

    const fitBox = screen.getByTestId("fit-formula-box");
    const inner = fitBox.firstElementChild as HTMLElement;
    Object.defineProperty(fitBox, "clientWidth", { configurable: true, value: 300 });
    Object.defineProperty(inner, "scrollWidth", { configurable: true, value: 600 });

    act(() => {
      roCallback?.([], {} as ResizeObserver);
    });

    expect(fitBox).toHaveAttribute("data-fit-scale", "0.5");
    expect(inner.style.transform).toBe("scale(0.5)");
  });

  it("3) PdfPage synthetic OCR layer uses nowrap + scaleX for single-line blocks and splits multi-line blocks with fontSize <= 20px", async () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      clearRect: vi.fn(),
    } as unknown as CanvasRenderingContext2D);

    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
      this: HTMLElement,
    ) {
      if (this.tagName === "SPAN") {
        return {
          width: 150,
          height: 16,
          top: 0,
          left: 0,
          right: 150,
          bottom: 16,
          x: 0,
          y: 0,
          toJSON: () => ({}),
        } as DOMRect;
      }
      return {
        width: 600,
        height: 1000,
        top: 0,
        left: 0,
        right: 600,
        bottom: 1000,
        x: 0,
        y: 0,
        toJSON: () => ({}),
      } as DOMRect;
    });

    mocks.fetchPageOcrBlocks.mockResolvedValue({
      blocks: [
        {
          text: "Theorem 1.1: Fundamental Calculus",
          bbox: [100, 100, 600, 124],
        },
        {
          text: "Line one\nLine two\nLine three",
          bbox: [100, 200, 600, 320],
        },
        {
          text: "Alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu",
          bbox: [100, 400, 600, 510],
        },
      ],
    });

    const mockDoc = {
      getPage: async () => ({
        getViewport: ({ scale }: { scale: number }) => ({
          width: 600 * scale,
          height: 1000 * scale,
        }),
        render: () => ({ promise: Promise.resolve(), cancel: () => undefined }),
        getTextContent: async () => ({ items: [] }),
        cleanup: () => undefined,
      }),
    } as unknown as PdfDocument;

    const { container } = render(
      <PdfPage
        doc={mockDoc}
        materialId="mat_ocr_test"
        locator={1}
        width={600}
        fallbackRatio={1.66}
        active
        annotations={[]}
      />,
    );

    await waitFor(() => {
      const layer = container.querySelector('[data-synthetic-text-layer="true"]');
      expect(layer).not.toBeNull();
      expect(layer!.querySelectorAll("span").length).toBeGreaterThanOrEqual(6);
    });

    const layer = container.querySelector('[data-synthetic-text-layer="true"]')!;
    const spans = Array.from(layer.querySelectorAll("span"));

    // First span is the single-line block: targetW = ((600-100)/1000)*600 = 300, measuredW = 150 -> scaleX(2)
    const single = spans[0];
    expect(single.textContent).toBe("Theorem 1.1: Fundamental Calculus");
    expect(single.style.whiteSpace).toBe("nowrap");
    expect(single.style.lineHeight).toBe("1");
    expect(single.style.transformOrigin).toBe("left top");
    expect(single.style.transform).toBe("scaleX(2)");

    // All multi-line split spans must be single-line nowrap with fontSize <= 20px
    for (const span of spans.slice(1)) {
      expect(span.style.whiteSpace).toBe("nowrap");
      expect(span.style.transform).toBe("scaleX(2)");
      const fontPx = Number.parseFloat(span.style.fontSize);
      expect(fontPx).toBeLessThanOrEqual(20);
      expect(fontPx).toBeGreaterThanOrEqual(9);
    }
  });

  it("4) Minimal /chat home hides ContinueLearning/AmbientAutopilotStrip/HomeWarmHero when configured and keeps ComposerPet", async () => {
    // ChatWelcomeStage minimalHome={true} renders lightweight h1 without ContinueLearning/AmbientAutopilotStrip
    const { rerender } = render(<ChatWelcomeStage needsModelSetup={false} minimalHome />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Start with a book");
    expect(screen.queryByTestId("continue-learning-stub")).toBeNull();
    expect(screen.queryByTestId("ambient-autopilot-stub")).toBeNull();

    // Default minimalHome={false} preserves backward-compatible standalone tests
    rerender(<ChatWelcomeStage needsModelSetup={false} />);
    expect(screen.getByTestId("continue-learning-stub")).toBeInTheDocument();

    // ChatWorkspace hides HomeWarmHero when configured and preserves pet={composerPetEnabled}
    const workspaceSrc = fs.readFileSync(
      path.join(process.cwd(), "features", "chat", "components", "ChatWorkspace.tsx"),
      "utf8",
    );
    expect(workspaceSrc).toContain("minimalHome={!needsModelSetup}");
    expect(workspaceSrc).toContain("{!wizardActive && needsModelSetup ? (");
    expect(workspaceSrc).toContain("pet={composerPetEnabled}");
    expect(workspaceSrc).toContain("llmOptionsLoading &&");
    expect(workspaceSrc).toContain("llmOptions.length === 0");
  });

  it("5) ExamCheatsheetModal hydrates synchronously from client-cache without spinner and refreshes in background", async () => {
    mocks.generateExamCheatsheet.mockResolvedValueOnce({
      title: "Calculus Sheet v1",
      markdown: "## Key Formula 1",
      habits_count: 1,
      stubborn_count: 0,
      illusions_count: 0,
      weak_kps_count: 1,
    });

    const view = render(
      <ExamCheatsheetModal open onClose={vi.fn()} pathId="path_calc" />,
    );

    expect(await screen.findByTestId("exam-cheatsheet-content")).toHaveTextContent(
      "Key Formula 1",
    );

    // Close and reopen: should show cached v1 synchronously with ZERO loading spinner while refreshing to v2
    view.rerender(<ExamCheatsheetModal open={false} onClose={vi.fn()} pathId="path_calc" />);

    let resolveRefresh: ((val: unknown) => void) | null = null;
    mocks.generateExamCheatsheet.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveRefresh = resolve;
        }),
    );

    view.rerender(<ExamCheatsheetModal open onClose={vi.fn()} pathId="path_calc" />);

    // Cached sheet renders synchronously without spinner
    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.getByTestId("exam-cheatsheet-content")).toHaveTextContent("Key Formula 1");

    await act(async () => {
      resolveRefresh?.({
        title: "Calculus Sheet v2",
        markdown: "## Updated Key Formula 2",
        habits_count: 2,
        stubborn_count: 0,
        illusions_count: 0,
        weak_kps_count: 1,
      });
    });

    expect(await screen.findByTestId("exam-cheatsheet-content")).toHaveTextContent(
      "Updated Key Formula 2",
    );
  });

  it("6) E1.5b T3: FormulaAnatomyCard omits internal pin when onPinHighlight is omitted and WhiteboardLectureStage balances formula + lab & short-frame centered layout", async () => {
    const spec: FormulaAnatomyCardSpec = {
      kind: "formula_anatomy_card",
      title_zh: "相反数与绝对值",
      intuition_one_liner_zh: "相反数互为镜像。",
      hero_formula_latex: "a + (-a) = 0",
      symbol_breakdowns: [
        {
          symbol_latex: "a",
          role_label_zh: "数",
          explanation_zh: "任意实数。",
          semantic_tone: "info",
        },
      ],
    };

    const { rerender, unmount } = render(<FormulaAnatomyCard spec={spec} />);
    expect(screen.queryByTestId("wb-chart-pin-btn")).toBeNull();
    const onPin = vi.fn();
    rerender(<FormulaAnatomyCard spec={spec} onPinHighlight={onPin} />);
    expect(screen.getByTestId("wb-chart-pin-btn")).toBeInTheDocument();
    unmount();

    const deck: WhiteboardLessonDeck = {
      schema_version: 1,
      deck_id: "deck_b4a2_t3",
      path_id: "path_math",
      kp_id: "j_math.u01.t02",
      subject_id: "j_math",
      source_mode: "offline_s2d_a3",
      total_frames: 2,
      estimated_minutes: 3,
      persistent_visual: {
        id: "pv_kit",
        kind: "kit_lab",
        template_id: "abs_lab",
        params: {},
        title: "绝对值实验",
        html: "<div>Lab</div>",
      },
      frames: [
        {
          frame_id: "f1",
          frame_index: 1,
          lesson_phase: "p1_hook",
          keypoint_zh: "相反数",
          blocks: [
            {
              id: "f1_anat",
              kind: "micro_chart",
              chart_type: "formula_anatomy_card",
              title_zh: "相反数解剖",
              downloadable: true,
              pinnable: true,
              normalized_spec: spec,
            },
            {
              id: "f1_dup_formula",
              kind: "board_markdown",
              markdown: "$$a + (-a) = 0$$",
            },
            {
              id: "f1_kit",
              kind: "kit_lab",
              template_id: "abs_lab",
              params: {},
              title: "绝对值实验",
              html: "<div>Frame Lab</div>",
            },
          ],
          narration: {
            tts_fallback_mode: "silent_timer",
            spoken_narration_zh: "第一帧。",
            duration_ms: 3000,
            captions: [],
          },
        },
        {
          frame_id: "f2",
          frame_index: 2,
          lesson_phase: "p2_build",
          keypoint_zh: "几何意义",
          blocks: [
            {
              id: "f2_short",
              kind: "board_markdown",
              markdown: "绝对值是距离。",
            },
          ],
          narration: {
            tts_fallback_mode: "silent_timer",
            spoken_narration_zh: "第二帧。",
            duration_ms: 3000,
            captions: [],
          },
        },
      ],
    };

    mocks.fetchWhiteboardLessonDeck.mockResolvedValue(deck);
    mocks.listWhiteboardHighlights.mockResolvedValue([]);
    mocks.fetchCoreMemoryCard.mockResolvedValue({
      schema_version: 1,
      language: "zh",
      subject_id: "j_math",
      path_id: "path_math",
      weak_spots: [],
      recent_breakthrough: "",
      pace_preference: "standard",
      rendered_text: "",
      char_count: 0,
      token_estimate: 0,
      user_overridden: false,
      updated_at: "2026-12-07T00:00:00Z",
    });

    render(
      <WhiteboardLectureStage
        pathId="path_math"
        kpId="j_math.u01.t02"
        kpTitle="相反数"
        subjectId="j_math"
        language="zh"
      />,
    );

    await screen.findByTestId("whiteboard-lecture-stage");
    const formulaCard = await screen.findByTestId("wb-chart-formula_anatomy_card");
    expect(screen.getByTestId("wb-single-col-layout")).toContainElement(formulaCard);
    expect(formulaCard).toHaveAttribute("data-compact", "true");
    expect(document.getElementById("wb-block-f1_dup_formula")).toBeNull();
    const pinnedPanel = screen.getByTestId("wb-pinned-lab-panel");
    const kitWrapper = screen.getByTestId("wb-kit-lab-scroll-wrapper");
    expect(pinnedPanel).toContainElement(kitWrapper);
    expect(kitWrapper).toContainElement(screen.getByTestId("wb-kit-lab-iframe"));
    expect(kitWrapper.className).toContain("overflow-y-auto");
    expect(screen.queryByTestId("wb-next-frame-btn")).toBeNull();
    expect(screen.queryByTestId("wb-chart-pin-btn")).toBeNull();
    expect(screen.getAllByTestId("wb-pin-frame-btn")).toHaveLength(1);

    // Navigate to Frame 2 via subtitle bar stepper -> pinned lab remains visible beside wb-single-col-layout
    act(() => {
      screen.getByTestId("wb-subtitle-next-frame-btn").click();
    });
    expect(screen.getByTestId("wb-single-col-layout")).toBeInTheDocument();
    expect(document.getElementById("wb-block-f2_short")).not.toBeNull();
    expect(screen.getByTestId("wb-pinned-lab-panel")).toContainElement(
      screen.getByTestId("wb-kit-lab-scroll-wrapper"),
    );
    expect(screen.getByTestId("wb-pinned-lab-panel")).toContainElement(
      screen.getByTestId("wb-kit-lab-iframe"),
    );
  });
});
