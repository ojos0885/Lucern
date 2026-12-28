import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import { FormulaAnatomyDialog } from "@/features/formula-anatomy/components/FormulaAnatomyDialog";
import {
  clearFormulaAnatomyCache,
  readCachedFormulaAnatomy,
  writeCachedFormulaAnatomy,
} from "@/features/formula-anatomy/model/cache";
import {
  FORMULA_ANATOMY_OPEN_EVENT,
  FORMULA_STEP_DRILL_EVENT,
  dispatchOpenFormulaAnatomy,
  type DrillFormulaStepDetail,
} from "@/features/formula-anatomy/model/events";
import {
  extractFormulaFromSelection,
  normalizeStepAttempt,
} from "@/features/formula-anatomy/model/formula-detect";
import { FormulaAnatomyHost } from "@/features/formula-anatomy/components/FormulaAnatomyHost";
import { MarkdownFormulaTriggerBridge } from "@/features/formula-anatomy/components/MarkdownFormulaTriggerBridge";
import { READER_FAST_FOLLOWUP_EVENT } from "@/lib/reading-fast-ask";
import * as formulaClient from "@/features/formula-anatomy/transport/formula-anatomy-client";
import type { FormulaAnatomyResponse } from "@/features/formula-anatomy/transport/formula-anatomy-client";
import { AnnotationActions } from "@/components/reading/AnnotationActions";
import { PdfSnipActions } from "@/components/reading/PdfSnipActions";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { WhiteboardLectureStage } from "@/features/whiteboard/components/WhiteboardLectureStage";
import * as whiteboardApi from "@/features/whiteboard/transport/whiteboard-api";
import * as ocrClient from "@/features/reading-ocr/transport/offline-ocr-client";
import { READER_ACTION_EVENT } from "@/lib/reading-reader-action";
import type { AnnotationItem } from "@/lib/reading-api";
import type { SnipCapture } from "@/components/reading/pdf-snip-types";

function makeSampleResponse(overrides?: Partial<FormulaAnatomyResponse>): FormulaAnatomyResponse {
  return {
    normalized_latex: String.raw`\nabla f = \lambda \nabla g`,
    domain_signature: "analogy:game_systems::active:undergrad_exam",
    locale: "zh",
    title: "拉格朗日乘子条件",
    source_mode: "llm_enriched",
    cache_hit: false,
    sympy_verified: true,
    verification: {
      sympy_verified: true,
      status: "verified",
      summary: "SymPy 符号解析与数值特例验算通过。",
      parsed_symbols: ["f", "g", "lam"],
      simplified_form: String.raw`\lambda \nabla g`,
      checks: [
        {
          kind: "parse",
          passed: true,
          label: "符号解析",
          detail: "识别 3 个核心符号",
        },
        {
          kind: "numerical_probe",
          passed: true,
          label: "数值特例验算",
          detail: "代入 lam=2 ⇒ 梯度共线比例为 2",
        },
      ],
      elapsed_ms: 42.5,
    },
    symbols: [
      {
        id: "sym_0",
        token_latex: String.raw`\nabla f`,
        display_name: "目标函数梯度 ∇f",
        role: "operator",
        intuition: "指向目标函数增长最快的法向方向。",
        dimension_or_scope: "与自变量同维的梯度向量。",
        common_misconception: "把梯度误当成等高线切线方向（实为垂直于等高线）。",
        match_spans: [{ start: 0, end: 8 }],
      },
      {
        id: "sym_1",
        token_latex: String.raw`\lambda`,
        display_name: "拉格朗日乘子 λ",
        role: "parameter",
        intuition: "约束边界放宽 1 单位时目标最优值的边际增益（影子价格）。",
        dimension_or_scope: "实标量 λ ∈ ℝ。",
        common_misconception: "误以为 λ 必须恒大于 0（等式约束下可正可负）。",
        match_spans: [{ start: 11, end: 18 }],
      },
    ],
    quadrants: {
      essence: "极值点处目标函数等高线与约束曲面必须相切，因此两者的法向梯度共线。",
      analogy_or_intuition: {
        mode: "analogy",
        domain_label: "游戏机制与数值",
        content:
          "好比在固定体力预算下冲最高战力，当预算线与等战力线刚好相切时再多走一步都无法提升。",
        breakdown_boundary: "仅映射局部相切关系，不保证全局最优，且在约束梯度为零的退化点失效。",
        analogy_gate_reason: "",
      },
      preconditions_and_counterexample:
        "前提：$f, g$ 连续可微且满足约束规范 $\\nabla g \\neq 0$。反例：$g(x,y)=x^2+y^2=0$ 在原点处 $\\nabla g=0$ 导致乘子不存在。",
      cross_page_origins: [
        {
          symbol_latex: String.raw`\lambda`,
          plain_symbol: "λ",
          first_page: 5,
          snippet: "其中 $\\lambda$ 表示约束乘子（影子价格）。",
          occurrences: [5, 12],
          source: "glossary",
        },
      ],
    },
    derivation_steps: [
      {
        step_index: 1,
        title: "构造拉格朗日函数",
        latex: String.raw`\mathcal{L}(x, \lambda) = f(x) - \lambda g(x)`,
        explanation: "将约束条件乘以待定乘子并入目标函数。",
        is_key_transform: false,
        hint: "引入乘子构造增广函数。",
      },
      {
        step_index: 2,
        title: "对状态变量求梯度令为零",
        latex: String.raw`\nabla_x \mathcal{L} = \nabla f - \lambda \nabla g = 0`,
        explanation: "一阶必要条件要求驻点处偏导全为零。",
        is_key_transform: true,
        hint: "令 $\\nabla_x \\mathcal{L} = 0$。",
      },
      {
        step_index: 3,
        title: "整理得到梯度共线方程",
        latex: String.raw`\nabla f = \lambda \nabla g`,
        explanation: "移项即得目标梯度与约束梯度成比例。",
        is_key_transform: false,
        hint: "将含乘子项移到等号右侧。",
      },
    ],
    latency_ms: 185.0,
    degraded_reason: "",
    ...overrides,
  };
}

beforeEach(() => {
  initI18n("zh");
  clearFormulaAnatomyCache();
  vi.restoreAllMocks();
});

afterEach(() => {
  vi.useRealTimers();
  clearFormulaAnatomyCache();
});

describe("Boost #1: SymPy Interactive Formula Anatomy Card", () => {
  it("highlights clicked symbols in hero formula, renders 4 quadrants, and jumps cross-page origin", async () => {
    const spy = vi
      .spyOn(formulaClient, "analyzeFormulaAnatomy")
      .mockResolvedValue(makeSampleResponse());
    const jumpListener = vi.fn();
    window.addEventListener(READER_ACTION_EVENT, jumpListener);
    const onClose = vi.fn();

    render(
      <FormulaAnatomyDialog
        open
        request={{
          latex: String.raw`\nabla f = \lambda \nabla g`,
          materialId: "0123456789abcdef",
          currentPage: 12,
        }}
        onClose={onClose}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("formula-sympy-badge")).toHaveAttribute(
        "data-sympy-status",
        "verified",
      );
    });
    expect(spy).toHaveBeenCalledTimes(1);

    // Hero display renders KaTeX with zero katex-error and highlights first token by default
    const hero = screen.getByTestId("formula-hero-display");
    expect(hero.querySelector(".katex-error")).toBeNull();
    expect(hero).toHaveAttribute("data-highlighted-symbol", "sym_0");
    expect(hero).toHaveAttribute("data-highlight-applied", "true");

    // Click second token (\lambda) -> updates highlight & symbol inspector
    fireEvent.click(screen.getByTestId("formula-symbol-token-1"));
    expect(hero).toHaveAttribute("data-highlighted-symbol", "sym_1");
    expect(hero).toHaveAttribute("data-highlighted-token", String.raw`\lambda`);
    expect(screen.getByTestId("formula-symbol-inspector")).toHaveTextContent("拉格朗日乘子 λ");

    // All 4 quadrants rendered cleanly
    expect(screen.getByTestId("formula-quadrant-essence")).toBeInTheDocument();
    expect(screen.getByTestId("formula-quadrant-analogy")).toHaveAttribute("data-mode", "analogy");
    expect(screen.getByTestId("formula-analogy-boundary")).toBeInTheDocument();
    expect(screen.getByTestId("formula-quadrant-preconditions")).toBeInTheDocument();
    expect(screen.getByTestId("formula-quadrant-origins")).toBeInTheDocument();

    // Cross-page jump badge dispatches READER_ACTION_EVENT (0-LLM goto page 5)
    fireEvent.click(screen.getByTestId("formula-origin-jump-5"));
    expect(jumpListener).toHaveBeenCalledTimes(1);
    expect((jumpListener.mock.calls[0][0] as CustomEvent).detail).toMatchObject({
      reader_action: "goto",
      material_id: "0123456789abcdef",
      locator: 5,
    });
    expect(onClose).toHaveBeenCalledTimes(1);
    window.removeEventListener(READER_ACTION_EVENT, jumpListener);
  });

  it("compares the whole written step and keeps later work hidden until the learner is ready", async () => {
    const response = makeSampleResponse();
    response.quadrants.cross_page_origins = [];
    Object.assign(response.derivation_steps[1], {
      title: "The answer is A=20",
      latex: "A=20",
      hint: "Try substituting the given values.",
    });
    vi.spyOn(formulaClient, "analyzeFormulaAnatomy").mockResolvedValue(response);
    render(<FormulaAnatomyDialog open request={{ latex: "A=4b" }} onClose={() => {}} />);
    fireEvent.click(await screen.findByTestId("formula-self-derive-toggle"));
    const field = screen.getByTestId("formula-step-attempt-2");
    for (const value of ["A=2", "A=200", "a=20", "-A=20", "A=20+1", "A=2 0"]) {
      fireEvent.change(field, { target: { value } });
      fireEvent.keyDown(field, { key: "Enter" });
      expect(screen.queryByTestId("formula-step-matched-2"), value).toBeNull();
      expect(screen.getByTestId("formula-step-retry-2")).toBeVisible();
    }
    expect(screen.queryByText(/The answer is/)).toBeNull();
    expect(screen.queryByTestId("formula-drill-step-2")).toBeNull();
    expect(screen.queryByTestId("formula-step-item-3")).toBeNull();
    expect(field).toHaveAccessibleName();
    expect(screen.getByTestId("formula-quadrant-origins")).not.toHaveTextContent(
      /离线免费|Computed locally|Offline/i,
    );
    fireEvent.change(field, { target: { value: " $ A = 20 $ " } });
    expect(screen.queryByTestId("formula-step-retry-2")).toBeNull();
    fireEvent.click(screen.getByTestId("formula-step-check-2"));
    expect(screen.getByTestId("formula-step-matched-2")).toBeVisible();
    expect(screen.getByTestId("formula-step-item-3")).toBeVisible();
    expect(screen.getByTestId("formula-drill-step-2")).toBeVisible();
  });

  it("keeps unlike symbols and numeric tokens distinct but allows harmless LaTeX spacing", () => {
    expect(normalizeStepAttempt("A")).not.toBe(normalizeStepAttempt("a"));
    expect(normalizeStepAttempt("10")).not.toBe(normalizeStepAttempt("1 0"));
    expect(normalizeStepAttempt("\\leftarrow")).not.toBe(normalizeStepAttempt("arrow"));
    expect(normalizeStepAttempt("\\cdots")).not.toBe(normalizeStepAttempt("*s"));
    expect(normalizeStepAttempt("\\sin x")).not.toBe(normalizeStepAttempt("\\sinx"));
    expect(normalizeStepAttempt("\\left( 2x − 1 \\right)")).toBe(normalizeStepAttempt("(2x-1)"));
  });

  it("supports playback speed switching (0.75x / 1x / 1.5x) and self-derive mask reveal & checking", async () => {
    vi.spyOn(formulaClient, "analyzeFormulaAnatomy").mockResolvedValue(makeSampleResponse());

    render(
      <FormulaAnatomyDialog
        open
        request={{ latex: String.raw`\nabla f = \lambda \nabla g` }}
        onClose={() => {}}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("formula-derivation-player")).toBeInTheDocument();
    });

    // Switch playback speeds 0.75x -> 1.5x -> 1x
    const player = screen.getByTestId("formula-derivation-player");
    expect(player).toHaveAttribute("data-playback-speed", "1");

    fireEvent.click(screen.getByTestId("formula-speed-0.75"));
    expect(player).toHaveAttribute("data-playback-speed", "0.75");
    expect(screen.getByTestId("formula-speed-0.75")).toHaveAttribute("aria-checked", "true");

    fireEvent.click(screen.getByTestId("formula-speed-1.5"));
    expect(player).toHaveAttribute("data-playback-speed", "1.5");
    expect(screen.getByTestId("formula-speed-1.5")).toHaveAttribute("aria-checked", "true");

    // Verify timer advances step using 1.5x interval (~1867ms)
    vi.useFakeTimers();
    fireEvent.click(screen.getByTestId("formula-derive-play"));
    expect(screen.queryByTestId("formula-step-item-2")).not.toBeInTheDocument();
    act(() => {
      vi.advanceTimersByTime(1950);
    });
    expect(screen.getByTestId("formula-step-item-2")).toBeInTheDocument();
    vi.useRealTimers();

    // Activate self-derive mode: key step 2 is masked!
    fireEvent.click(screen.getByTestId("formula-self-derive-toggle"));
    expect(screen.getByTestId("formula-step-item-2")).toHaveAttribute("data-step-masked", "true");
    expect(screen.getByTestId("formula-step-mask-2")).toBeInTheDocument();

    // Wrong attempt -> retry message
    fireEvent.change(screen.getByTestId("formula-step-attempt-2"), {
      target: { value: "x = 0" },
    });
    fireEvent.click(screen.getByTestId("formula-step-check-2"));
    expect(screen.getByTestId("formula-step-retry-2")).toBeInTheDocument();

    // Matching attempt -> unveils step 2 and shows matched badge!
    fireEvent.change(screen.getByTestId("formula-step-attempt-2"), {
      target: { value: String.raw`\nabla f - \lambda \nabla g = 0` },
    });
    fireEvent.click(screen.getByTestId("formula-step-check-2"));
    expect(screen.getByTestId("formula-step-item-2")).toHaveAttribute("data-step-masked", "false");
    expect(screen.getByTestId("formula-step-matched-2")).toBeInTheDocument();

    // Re-toggle self-derive and test direct click reveal button
    fireEvent.click(screen.getByTestId("formula-self-derive-toggle"));
    fireEvent.click(screen.getByTestId("formula-self-derive-toggle"));
    expect(screen.getByTestId("formula-step-mask-2")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("formula-step-reveal-2"));
    expect(screen.getByTestId("formula-step-item-2")).toHaveAttribute("data-step-masked", "false");
  });

  it("dispatches lucern:drill-formula-step with full payload", async () => {
    vi.spyOn(formulaClient, "analyzeFormulaAnatomy").mockResolvedValue(makeSampleResponse());
    const drillEvents: DrillFormulaStepDetail[] = [];
    const listener = (e: Event) => {
      drillEvents.push((e as CustomEvent<DrillFormulaStepDetail>).detail);
      e.preventDefault();
    };
    window.addEventListener(FORMULA_STEP_DRILL_EVENT, listener);

    render(
      <FormulaAnatomyDialog
        open
        request={{ latex: String.raw`\nabla f = \lambda \nabla g` }}
        onClose={() => {}}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("formula-drill-step-1")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByTestId("formula-drill-step-1"));

    expect(drillEvents).toHaveLength(1);
    expect(drillEvents[0]).toMatchObject({
      formula: String.raw`\nabla f = \lambda \nabla g`,
      stepIndex: 1,
      stepLatex: String.raw`\mathcal{L}(x, \lambda) = f(x) - \lambda g(x)`,
    });
    window.removeEventListener(FORMULA_STEP_DRILL_EVENT, listener);
  });

  it("does not cache a temporary local verification failure even if the AI responded", () => {
    const response = makeSampleResponse();
    response.sympy_verified = false;
    response.verification = { ...response.verification, sympy_verified: false, status: "degraded" };
    writeCachedFormulaAnatomy(response);
    expect(readCachedFormulaAnatomy({ latex: response.normalized_latex, locale: "zh" })).toBeNull();
  });

  it("bounds slow analysis with a dialog signal and cancels immediately on close", async () => {
    vi.useFakeTimers();
    const requests: AbortSignal[] = [];
    vi.stubGlobal(
      "fetch",
      (_: unknown, init: RequestInit) =>
        new Promise<Response>((_, reject) => {
          const signal = init.signal!;
          requests.push(signal);
          signal.addEventListener("abort", () => reject(signal.reason), { once: true });
        }),
    );
    try {
      const first = new AbortController();
      const closed = formulaClient.analyzeFormulaAnatomy({ latex: "x" }, undefined, first.signal);
      first.abort();
      await expect(closed).rejects.toThrow();
      expect(requests[0].aborted).toBe(true);
      expect(vi.getTimerCount()).toBe(0);

      const second = new AbortController();
      const slow = formulaClient.analyzeFormulaAnatomy({ latex: "y" }, undefined, second.signal);
      const timedOut = expect(slow).rejects.toMatchObject({ appError: { status: 408 } });
      await vi.advanceTimersByTimeAsync(35_000);
      expect(requests[1].aborted).toBe(false);
      await vi.advanceTimersByTimeAsync(10_000);
      expect(requests[1].aborted).toBe(true);
      await timedOut;
      expect(second.signal.aborted).toBe(false);
      expect(vi.getTimerCount()).toBe(0);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("opens from local cache in < 50ms on second open without calling network", async () => {
    const spy = vi
      .spyOn(formulaClient, "analyzeFormulaAnatomy")
      .mockResolvedValue(makeSampleResponse());

    const req = { latex: String.raw`\nabla f = \lambda \nabla g` };
    const { rerender } = render(<FormulaAnatomyDialog open request={req} onClose={() => {}} />);
    await waitFor(() => {
      expect(screen.getByTestId("formula-sympy-badge")).toBeInTheDocument();
    });
    expect(spy).toHaveBeenCalledTimes(1);

    // Close and reopen -> MUST hit local cache synchronously in < 50ms with zero extra network call!
    const card = screen.getByTestId("formula-anatomy-card");
    rerender(<FormulaAnatomyDialog open={false} request={null} onClose={() => {}} />);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByTestId("formula-manual-entry")).not.toBeInTheDocument();
    if (card.isConnected) {
      expect(card.closest("[data-dialog-layer]")).toHaveAttribute("inert");
      expect(screen.getByTestId("formula-sympy-badge")).toBeInTheDocument();
    }
    const t0 = performance.now();
    rerender(<FormulaAnatomyDialog open request={{ ...req }} onClose={() => {}} />);
    const reopenMs = performance.now() - t0;

    expect(screen.getByTestId("formula-anatomy-card")).toHaveAttribute(
      "data-local-cache-hit",
      "true",
    );
    expect(reopenMs).toBeLessThan(50);
    expect(spy).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("formula-cache-badge")).toBeInTheDocument();
  });

  it("gracefully renders SymPy offline card when no LLM key is configured or network 429 occurs (never blank)", async () => {
    // 1. Offline mode returned by backend (no API key)
    vi.spyOn(formulaClient, "analyzeFormulaAnatomy").mockResolvedValueOnce(
      makeSampleResponse({
        source_mode: "sympy_offline",
        degraded_reason: "no_llm_configured",
        quadrants: {
          ...makeSampleResponse().quadrants,
          analogy_or_intuition: {
            mode: "geometric_intuition",
            domain_label: "",
            content: "法向量平行几何直觉。",
            breakdown_boundary: "",
            analogy_gate_reason: "no_domain_configured",
          },
        },
      }),
    );

    const { rerender } = render(
      <FormulaAnatomyDialog open request={{ latex: String.raw`E = m c^2` }} onClose={() => {}} />,
    );
    await waitFor(() => {
      expect(screen.getByTestId("formula-offline-badge")).toBeInTheDocument();
    });
    expect(screen.getByTestId("formula-quadrant-analogy")).toHaveAttribute(
      "data-mode",
      "geometric_intuition",
    );
    expect(screen.queryByTestId("formula-analogy-domain-badge")).not.toBeInTheDocument();

    // 2. Network 429 error -> renders local emergency fallback view (no blank screen!)
    vi.spyOn(formulaClient, "analyzeFormulaAnatomy").mockRejectedValueOnce(
      new Error("HTTP 429 Too Many Requests"),
    );
    clearFormulaAnatomyCache();
    rerender(
      <FormulaAnatomyDialog open request={{ latex: String.raw`F = m a` }} onClose={() => {}} />,
    );
    await waitFor(() => {
      expect(screen.getByTestId("formula-hero-display")).toBeInTheDocument();
      expect(screen.getByTestId("formula-preview")).toBeInTheDocument();
      expect(screen.getByText(/公式预览|Formula preview/)).toBeVisible();
      expect(screen.getByTestId("formula-sympy-badge")).toHaveTextContent(/尚未验算|Not verified/);
      expect(screen.getByTestId("formula-anatomy-card")).toHaveTextContent(
        /请求过于频繁|Too many requests/,
      );
    });
    expect(screen.queryByTestId("formula-quadrants-grid")).toBeNull();
    expect(screen.queryByTestId("formula-derivation-player")).toBeNull();
    expect(screen.queryByTestId("formula-pure-math-toggle")).toBeNull();

    const recovery = vi.spyOn(formulaClient, "analyzeFormulaAnatomy");
    recovery.mockResolvedValueOnce(makeSampleResponse({ normalized_latex: "F = m a" }));
    fireEvent.click(screen.getByTestId("formula-refresh-btn"));
    expect(screen.getByTestId("formula-anatomy-loading").querySelector(".katex")).not.toBeNull();
    expect(await screen.findByTestId("formula-quadrants-grid")).toBeInTheDocument();
    expect(recovery.mock.calls.at(-1)?.[0]).toMatchObject({ latex: "F = m a", bypass_cache: true });
    expect(screen.getByTestId("formula-llm-badge")).not.toHaveTextContent(/\d+ ms/);
  });

  it("wires Entry #1 (AnnotationActions & PdfSnipActions) cleanly for formulas", async () => {
    const openEvents: CustomEvent[] = [];
    const onOpen = (e: Event) => openEvents.push(e as CustomEvent);
    window.addEventListener(FORMULA_ANATOMY_OPEN_EVENT, onOpen);

    // Annotation with plain prose -> no formula dissect button
    const proseAnn: AnnotationItem = {
      annotation_id: "ann-prose",
      locator: 4,
      kind: "highlight",
      color: "yellow",
      quote: "按照预期有权收取的金额确认收入",
      note: "",
      rects: [],
      source_anchor: "",
      author: "user",
      created_at: 1,
      updated_at: 1,
    };
    const { rerender } = render(
      <AnnotationActions
        annotation={proseAnn}
        materialId="mat-1"
        justSaved={false}
        deleting={false}
        onRemove={() => {}}
        onDismiss={() => {}}
      />,
    );
    expect(screen.queryByTestId("annotation-formula-anatomy-btn")).not.toBeInTheDocument();

    // Annotation with formula -> shows Dissect Formula button & dispatches open event
    const mathAnn: AnnotationItem = {
      ...proseAnn,
      annotation_id: "ann-math",
      quote: String.raw`$$P(A|B) = \frac{P(B|A)P(A)}{P(B)}$$`,
    };
    rerender(
      <AnnotationActions
        annotation={mathAnn}
        materialId="mat-1"
        justSaved={false}
        deleting={false}
        onRemove={() => {}}
        onDismiss={() => {}}
      />,
    );
    const annBtn = screen.getByTestId("annotation-formula-anatomy-btn");
    fireEvent.click(annBtn);
    expect(openEvents.some((ev) => ev.detail.source === "pdf_annotation")).toBe(true);

    // PdfSnipActions direct formula dissect runs OCR and opens card
    vi.spyOn(ocrClient, "extractReadingOcr").mockResolvedValue({
      ok: true,
      markdown: String.raw`$$E = mc^2$$`,
      latex: String.raw`E = mc^2`,
      engine: "pix2tex",
      elapsed_ms: 95,
    });
    const snipCapture: SnipCapture = {
      locator: 7,
      bbox: [10, 10, 120, 60],
      normRect: [0.1, 0.1, 0.3, 0.2],
      screenRect: { left: 100, top: 100, width: 200, height: 80 },
      dataUrl: "data:image/png;base64,iVBORw0KGgo=",
    };
    render(
      <PdfSnipActions
        initialCapture={snipCapture}
        materialId="mat-1"
        materialTitle="Physics"
        onDismiss={() => {}}
      />,
    );
    fireEvent.click(screen.getByTestId("snip-formula-anatomy-btn"));
    await waitFor(() => {
      expect(
        openEvents.some((ev) => ev.detail.source === "pdf_snip" && ev.detail.latex === "E = mc^2"),
      ).toBe(true);
    });

    window.removeEventListener(FORMULA_ANATOMY_OPEN_EVENT, onOpen);
  });

  it.each(["inline", "display"])("opens the selected %s math on the first click, once", async kind => {
    vi.spyOn(formulaClient, "analyzeFormulaAnatomy").mockResolvedValue(makeSampleResponse());
    const opened = vi.fn();
    window.addEventListener(FORMULA_ANATOMY_OPEN_EVENT, opened);
    try {
      const formula = String.raw`e^{4x} - 1`;
      const content = kind === "inline" ? "Compare $" + formula + "$." : "Compare:\n\n$$\n" + formula + "\n$$";
      const { container } = render(
        <div data-chat-message-role="assistant">
          <MarkdownRenderer content={content} enableMath />
        </div>,
      );
      const math = await waitFor(() => {
        const el = container.querySelector(".katex .katex-html");
        expect(el).toBeTruthy();
        return el!;
      });
      fireEvent.click(math);
      expect(opened).toHaveBeenCalledOnce();
      expect(opened.mock.calls[0][0].detail).toMatchObject({ latex: formula, source: "markdown_block" });
      expect(await screen.findByTestId("formula-anatomy-card")).toBeInTheDocument();
    } finally {
      window.removeEventListener(FORMULA_ANATOMY_OPEN_EVENT, opened);
    }
  });

  it("enables keyboard access after streaming without taking over choices or text selections", async () => {
    vi.spyOn(formulaClient, "analyzeFormulaAnatomy").mockResolvedValue(makeSampleResponse());
    const opened = vi.fn();
    window.addEventListener(FORMULA_ANATOMY_OPEN_EVENT, opened);
    const view = (streaming: boolean) => (
      <div data-chat-message-role="assistant">
        <div>
          <span className="katex" data-tex="u+v" data-testid="free-math">u + v</span>
          <button type="button"><span data-testid="bound-math" className="katex" data-tex="x">x</span></button>
        </div>
        <MarkdownFormulaTriggerBridge enabled isStreaming={streaming} />
      </div>
    );
    try {
      const { rerender } = render(view(true));
      const el = screen.getByTestId("free-math");
      fireEvent.click(el);
      rerender(view(false));
      await waitFor(() => expect(el).toHaveAttribute("tabindex", "0"));
      fireEvent.click(screen.getByTestId("bound-math"));
      window.getSelection()?.selectAllChildren(el);
      fireEvent.click(el);
      window.getSelection()?.removeAllRanges();
      expect(opened).not.toHaveBeenCalled();
      fireEvent.keyDown(el, { key: "Enter" });
      expect(opened).toHaveBeenCalledOnce();
      rerender(view(true));
      expect(el).not.toHaveAttribute("tabindex");
    } finally {
      window.getSelection()?.removeAllRanges();
      window.removeEventListener(FORMULA_ANATOMY_OPEN_EVENT, opened);
    }
  });

  it("wires Entry #2 (MarkdownRenderer block formula hover trigger) cleanly", async () => {
    vi.spyOn(formulaClient, "analyzeFormulaAnatomy").mockResolvedValue(makeSampleResponse());
    const openEvents: CustomEvent[] = [];
    const onOpen = (e: Event) => openEvents.push(e as CustomEvent);
    window.addEventListener(FORMULA_ANATOMY_OPEN_EVENT, onOpen);

    render(
      <MarkdownRenderer
        content={"核心梯度条件：\n\n$$\n\\nabla f = \\lambda \\nabla g\n$$"}
        enableMath
      />,
    );

    const trigger = await waitFor(() => screen.getByTestId("formula-anatomy-md-trigger"), {
      timeout: 4000,
    });
    fireEvent.click(trigger);

    expect(openEvents.length).toBeGreaterThanOrEqual(1);
    expect(openEvents[0].detail.source).toBe("markdown_block");
    expect(openEvents[0].detail.latex).toContain(String.raw`\nabla f`);

    await waitFor(() => {
      expect(screen.getByTestId("formula-anatomy-card")).toBeInTheDocument();
    });
    window.removeEventListener(FORMULA_ANATOMY_OPEN_EVENT, onOpen);
  });

  it("puts dissection in the same action group as both exports on a formula card", async () => {
    vi.spyOn(whiteboardApi, "fetchWhiteboardLessonDeck").mockResolvedValue({
      deck_id: "deck-1",
      path_id: "path-1",
      kp_id: "kp-1",
      title_zh: "梯度与极值",
      source_mode: "offline_compiled",
      total_frames: 1,
      familiar_progress: 0.25,
      last_frame_id: "f1",
      frames: [
        {
          frame_id: "f1",
          frame_index: 1,
          lesson_phase: "p2_build",
          keypoint_zh: "拉格朗日乘子几何条件",
          narration: {
            spoken_narration_zh: "观察梯度共线条件。",
            estimated_duration_sec: 12,
          },
          blocks: [{
            id: "formula", kind: "micro_chart", chart_type: "formula_anatomy_card",
            normalized_spec: {
              kind: "formula_anatomy_card", title_zh: "速度", intuition_one_liner_zh: "单位时间通过的路程",
              hero_formula_latex: "v=\\frac{s}{t}", symbol_breakdowns: [
                { symbol_latex: "t", role_label_zh: "时间", explanation_zh: "所用时间", semantic_tone: "info" },
              ],
            },
          },
          ],
        },
      ],
    } as unknown as whiteboardApi.WhiteboardLessonDeck);
    vi.spyOn(whiteboardApi, "listWhiteboardHighlights").mockResolvedValue([]);
    render(<WhiteboardLectureStage pathId="path-1" kpId="kp-1" kpTitle="速度" language="zh" />);
    const action = await screen.findByTestId("wb-formula-anatomy-badge", {}, { timeout: 8000 });
    const group = screen.getByTestId("wb-chart-export-svg").closest('[role="group"]');
    expect(group).toContainElement(screen.getByTestId("wb-chart-export-png"));
    expect(group).toContainElement(action);
    expect(action).not.toHaveClass("absolute");
    expect(action).toHaveAttribute("data-formula-tex", "v=\\frac{s}{t}");
  });

  it("wires Entry #3 (WhiteboardLectureStage hover micro-badge) without clearing canvas on 429", async () => {
    vi.spyOn(whiteboardApi, "fetchWhiteboardLessonDeck").mockResolvedValue({
      deck_id: "deck-1",
      path_id: "path-1",
      kp_id: "kp-1",
      title_zh: "梯度与极值",
      source_mode: "offline_compiled",
      total_frames: 1,
      familiar_progress: 0.25,
      last_frame_id: "f1",
      frames: [
        {
          frame_id: "f1",
          frame_index: 1,
          lesson_phase: "p2_build",
          keypoint_zh: "拉格朗日乘子几何条件",
          narration: {
            spoken_narration_zh: "观察梯度共线条件。",
            estimated_duration_sec: 12,
          },
          blocks: [
            {
              id: "b1",
              kind: "board_markdown",
              tone: "neutral",
              markdown: "约束极值满足核心方程：\n\n$$\\nabla f = \\lambda \\nabla g$$",
            },
          ],
        },
      ],
    } as unknown as whiteboardApi.WhiteboardLessonDeck);
    vi.spyOn(whiteboardApi, "listWhiteboardHighlights").mockResolvedValue([]);
    vi.spyOn(formulaClient, "analyzeFormulaAnatomy").mockRejectedValue(
      new Error("HTTP 429 rate limited"),
    );

    render(
      <WhiteboardLectureStage pathId="path-1" kpId="kp-1" kpTitle="拉格朗日乘子" language="zh" />,
    );

    const badge = await waitFor(() => screen.getByTestId("wb-formula-anatomy-badge"));
    fireEvent.click(badge);

    // Formula card opens in graceful offline fallback mode
    await waitFor(() => {
      expect(screen.getByTestId("formula-anatomy-card")).toBeInTheDocument();
    });
    // Whiteboard stage & block content MUST remain completely intact (never cleared!)
    expect(screen.getByTestId("whiteboard-lecture-stage")).toBeInTheDocument();
    expect(screen.getByTestId("wb-top-frame-title")).toHaveTextContent("拉格朗日乘子几何条件");
  });

  it("isolates local cache across materialIds and never caches transient 429 fallbacks", async () => {
    const spy = vi
      .spyOn(formulaClient, "analyzeFormulaAnatomy")
      .mockResolvedValueOnce(
        makeSampleResponse({
          quadrants: {
            ...makeSampleResponse().quadrants,
            cross_page_origins: [
              {
                symbol_latex: String.raw`\lambda`,
                plain_symbol: "λ",
                first_page: 2,
                snippet: "From PDF A",
                occurrences: [2],
                source: "glossary",
              },
            ],
          },
        }),
      )
      .mockResolvedValueOnce(
        makeSampleResponse({
          quadrants: {
            ...makeSampleResponse().quadrants,
            cross_page_origins: [
              {
                symbol_latex: String.raw`\lambda`,
                plain_symbol: "λ",
                first_page: 9,
                snippet: "From PDF B",
                occurrences: [9],
                source: "glossary",
              },
            ],
          },
        }),
      );

    const { rerender } = render(
      <FormulaAnatomyDialog
        open
        request={{ latex: String.raw`\nabla f = \lambda \nabla g`, materialId: "mat-A" }}
        onClose={() => {}}
      />,
    );
    await waitFor(() => {
      expect(screen.getByTestId("formula-origin-jump-2")).toBeInTheDocument();
    });

    // Switching to mat-B MUST NOT reuse mat-A's page-2 origins!
    rerender(
      <FormulaAnatomyDialog
        open
        request={{ latex: String.raw`\nabla f = \lambda \nabla g`, materialId: "mat-B" }}
        onClose={() => {}}
      />,
    );
    await waitFor(() => {
      expect(screen.getByTestId("formula-origin-jump-9")).toBeInTheDocument();
    });
    expect(spy).toHaveBeenCalledTimes(2);
    expect(screen.queryByTestId("formula-origin-jump-2")).not.toBeInTheDocument();
  });

  it("preserves open FormulaAnatomyDialog across host owner unmount and locks PdfSnipActions modal state", async () => {
    vi.spyOn(formulaClient, "analyzeFormulaAnatomy").mockResolvedValue(makeSampleResponse());
    const onModalOpenChange = vi.fn();
    const snipCapture: SnipCapture = {
      locator: 3,
      bbox: [10, 10, 120, 60],
      normRect: [0.1, 0.1, 0.3, 0.2],
      screenRect: { left: 100, top: 100, width: 200, height: 80 },
      dataUrl: "data:image/png;base64,iVBORw0KGgo=",
    };

    const { rerender } = render(
      <div>
        <FormulaAnatomyHost key="host-1" />
        <PdfSnipActions
          key="snip-host"
          initialCapture={snipCapture}
          materialId="mat-1"
          materialTitle="Calc"
          onModalOpenChange={onModalOpenChange}
          onDismiss={() => {}}
        />
      </div>,
    );

    act(() => {
      dispatchOpenFormulaAnatomy({
        latex: String.raw`\nabla f = \lambda \nabla g`,
        source: "pdf_snip",
      });
    });

    await waitFor(() => {
      expect(screen.getByTestId("formula-anatomy-card")).toBeInTheDocument();
    });
    expect(onModalOpenChange).toHaveBeenCalledWith(true);

    // Unmount first host while second host (inside PdfSnipActions) remains mounted -> dialog stays open!
    rerender(
      <div>
        <PdfSnipActions
          key="snip-host"
          initialCapture={snipCapture}
          materialId="mat-1"
          materialTitle="Calc"
          onModalOpenChange={onModalOpenChange}
          onDismiss={() => {}}
        />
      </div>,
    );
    expect(screen.getByTestId("formula-anatomy-card")).toBeInTheDocument();
  });

  it("drill-step fallback prefills reading composer cleanly without double-submitting and ignores URLs in formula detection", async () => {
    vi.spyOn(formulaClient, "analyzeFormulaAnatomy").mockResolvedValue(makeSampleResponse());
    const readerAskEvents: CustomEvent[] = [];
    const fastFollowupEvents: CustomEvent[] = [];
    const onReaderAsk = (e: Event) => readerAskEvents.push(e as CustomEvent);
    const onFastFollowup = (e: Event) => fastFollowupEvents.push(e as CustomEvent);
    window.addEventListener("dt:reader-ask", onReaderAsk);
    window.addEventListener(READER_FAST_FOLLOWUP_EVENT, onFastFollowup);

    render(
      <div>
        <div data-reading-composer="">
          <textarea aria-label="reading-composer" />
        </div>
        <FormulaAnatomyDialog
          open
          request={{ latex: String.raw`\nabla f = \lambda \nabla g`, currentPage: 5 }}
          onClose={() => {}}
        />
      </div>,
    );

    await waitFor(() => {
      expect(screen.getByTestId("formula-drill-step-1")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByTestId("formula-drill-step-1"));

    expect(readerAskEvents).toHaveLength(1);
    expect(readerAskEvents[0].detail.prefillOnly).toBe(true);
    expect(fastFollowupEvents).toHaveLength(0);

    window.removeEventListener("dt:reader-ask", onReaderAsk);
    window.removeEventListener(READER_FAST_FOLLOWUP_EVENT, onFastFollowup);

    // URL / HTML attr guard + Chinese textbook equation slice extraction
    expect(extractFormulaFromSelection("https://example.com/docs?page=2&lang=zh")).toBeNull();
    expect(extractFormulaFromSelection('<div class="card">hello</div>')).toBeNull();
    expect(extractFormulaFromSelection("公式 2.3（牛顿第二定律）：F = ma")).toBe("F = ma");
  });

  it("portals Markdown formula trigger directly inside .dt-math-copy-control toolbar to avoid overlap", async () => {
    render(
      <div>
        <div className="md-renderer">
          <span
            className="dt-math-display group relative block max-w-full"
            data-tex={String.raw`E = m c^2`}
          >
            <span className="katex-display">E = mc^2</span>
            <span
              className="dt-math-copy-control inline-flex items-center gap-1"
              data-testid="existing-math-toolbar"
            >
              <button type="button">Copy LaTeX</button>
            </span>
          </span>
        </div>
        <MarkdownFormulaTriggerBridge
          enabled
          isStreaming={false}
          contextText="Einstein mass-energy"
        />
      </div>,
    );

    const trigger = await screen.findByTestId("formula-anatomy-md-trigger");
    const toolbar = screen.getByTestId("existing-math-toolbar");
    expect(toolbar.contains(trigger)).toBe(true);
    expect(trigger.className).not.toContain("absolute");
  });

  it("isolates local cache across currentPage on the same materialId and renders honest flagged badge + script-safe hero highlight", async () => {
    const gaussLatex = String.raw`f(x) = \frac{1}{\sigma\sqrt{2\pi}} e^{-\frac{(x-\mu)^2}{2\sigma^2}}`;
    const firstSigma = gaussLatex.indexOf(String.raw`\sigma`);
    const secondSigma = gaussLatex.lastIndexOf(String.raw`\sigma`);
    const spy = vi
      .spyOn(formulaClient, "analyzeFormulaAnatomy")
      .mockResolvedValueOnce(
        makeSampleResponse({
          normalized_latex: gaussLatex,
          sympy_verified: false,
          verification: {
            ...makeSampleResponse().verification,
            sympy_verified: false,
            status: "flagged",
          },
          symbols: [
            {
              id: "sym_0",
              token_latex: String.raw`\sigma`,
              display_name: "标准差 σ",
              role: "parameter",
              intuition: "控制钟形曲线宽窄。",
              dimension_or_scope: "σ > 0",
              common_misconception: "与方差混淆。",
              match_spans: [
                { start: firstSigma, end: firstSigma + 6 },
                { start: secondSigma, end: secondSigma + 6 },
              ],
            },
          ],
          quadrants: {
            ...makeSampleResponse().quadrants,
            cross_page_origins: [
              {
                symbol_latex: String.raw`\sigma`,
                plain_symbol: "σ",
                first_page: 1,
                snippet: "Page 1 definition",
                occurrences: [1],
                source: "glossary",
              },
            ],
          },
        }),
      )
      .mockResolvedValueOnce(
        makeSampleResponse({
          normalized_latex: gaussLatex,
          quadrants: {
            ...makeSampleResponse().quadrants,
            cross_page_origins: [
              {
                symbol_latex: String.raw`\sigma`,
                plain_symbol: "σ",
                first_page: 8,
                snippet: "Page 8 definition",
                occurrences: [8],
                source: "glossary",
              },
            ],
          },
        }),
      );

    const { rerender } = render(
      <FormulaAnatomyDialog
        open
        request={{ latex: gaussLatex, materialId: "mat-page", currentPage: 2 }}
        onClose={() => {}}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("formula-origin-jump-1")).toBeInTheDocument();
    });

    // Hero highlight in exponent uses \mathchoice with zero .katex-error
    const hero = screen.getByTestId("formula-hero-display");
    expect(hero).toHaveAttribute("data-highlight-applied", "true");
    expect(hero.querySelector(".katex-error")).toBeNull();

    // Flagged formula badge must NOT be contradicted by "SymPy 验真" on the right pill
    expect(screen.getByTestId("formula-sympy-badge")).toHaveAttribute(
      "data-sympy-status",
      "flagged",
    );
    expect(screen.getByTestId("formula-llm-badge")).not.toHaveTextContent(/验真|验算|Verified/);
    expect(screen.getByTestId("formula-llm-badge")).toHaveTextContent(/AI 讲解|AI explanation/);

    // Reopening same formula on page 15 MUST NOT reuse page 2's cached cross-page origins!
    rerender(
      <FormulaAnatomyDialog
        open
        request={{ latex: gaussLatex, materialId: "mat-page", currentPage: 15 }}
        onClose={() => {}}
      />,
    );
    await waitFor(() => {
      expect(screen.getByTestId("formula-origin-jump-8")).toBeInTheDocument();
    });
    expect(spy).toHaveBeenCalledTimes(2);
  });
});
