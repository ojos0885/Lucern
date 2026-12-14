import React from "react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { initI18n } from "@/i18n/init";
import {
  escapeLiteralPercentsInMath,
  parseTeachingMicrocards,
} from "@/lib/teaching-microcards";
import { TeachingMicrocard } from "@/components/chat/home/TeachingMicrocard";
import { prepareIframeHtml } from "@/lib/iframe-html";
import {
  attachObservedVisualStateToPrompt,
  clearObservedVisualState,
  getObservedVisualState,
  publishObservedVisualState,
  resetObservedVisualStateForTest,
  shouldConsumeObservedVisualState,
} from "@/lib/visual-state-store";
import {
  buildVisualRepairBtwBody,
  buildVisualRepairKey,
  claimAutoRepairSlot,
  extractHtmlFromRepairResponse,
  MAX_AUTO_REPAIRS,
  requestSilentVisualRepair,
  resetVisualSelfHealForTest,
  runVisualRepairOnce,
  VISUAL_REPAIR_FRAME_ID,
  VISUAL_REPAIR_TIMEOUT_MS,
  type VisualRepairRequestInput,
} from "@/lib/visual-self-heal";
import { ObservedVisualStateChip } from "@/components/visualize/ObservedVisualStateChip";
import VisualizationViewer from "@/components/visualize/VisualizationViewer";
import { InlineVisualCard } from "@/components/visualize/InlineVisualCard";
import type { VisualizeCanvasResult } from "@/lib/visualize-types";
import { WhiteboardLectureStage } from "@/features/whiteboard/components/WhiteboardLectureStage";
import type { WhiteboardLessonDeck } from "@/features/whiteboard/transport/whiteboard-api";

const wbMocks = vi.hoisted(() => ({
  fetchWhiteboardLessonDeck: vi.fn(),
  listWhiteboardHighlights: vi.fn(),
  fetchCoreMemoryCard: vi.fn(),
  askWhiteboardBtw: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/learning/mastery",
  useSearchParams: () => new URLSearchParams(""),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div data-testid="mock-md">{content}</div>,
}));

vi.mock("@/lib/iframe-html", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/iframe-html")>();
  return {
    ...actual,
    loadIframeMathHead: vi.fn().mockResolvedValue(""),
  };
});

vi.mock("@/features/whiteboard/transport/whiteboard-api", async (orig) => {
  const actual = await orig<typeof import("@/features/whiteboard/transport/whiteboard-api")>();
  return {
    ...actual,
    fetchWhiteboardLessonDeck: wbMocks.fetchWhiteboardLessonDeck,
    listWhiteboardHighlights: wbMocks.listWhiteboardHighlights,
    fetchCoreMemoryCard: wbMocks.fetchCoreMemoryCard,
    saveWhiteboardHighlight: vi.fn().mockResolvedValue({ id: "hl_1" }),
    gradeWhiteboardQuickCheck: vi.fn(),
    askWhiteboardBtw: wbMocks.askWhiteboardBtw,
  };
});

function makeHtmlResult(
  html = "<!doctype html><html><body><div>Bayes Slider</div></body></html>",
  title = "贝叶斯后验滑块演示",
): VisualizeCanvasResult {
  return {
    schema_version: "deeptutor.visualization/v1",
    response: "",
    render_type: "html",
    renderer: {
      id: "html",
      version: "1.0.0",
      target: "native",
      native_renderer: "html",
      entry_url: "",
    },
    payload: { format: "html", data: html },
    presentation: {
      title,
      description: "拖动先验概率和假阳性率滑块，观察后验概率变化。",
      alt_text: "贝叶斯定理交互演示：当先验为 0.1%、假阳性率为 1% 时，首次阳性后验仅约 9%。",
      aspect_ratio: "",
    },
    interaction: { events: ["prompt", "resize"] },
    fallback: {},
    code: { language: "html", content: html },
    analysis: {
      render_type: "html",
      description: "",
      data_description: "",
      chart_type: "",
      visual_elements: [],
      rationale: "",
    },
    review: { optimized_code: "", changed: false, review_notes: "" },
  };
}

function dispatchIframeMessage(iframe: HTMLIFrameElement, data: Record<string, unknown>) {
  act(() => {
    window.dispatchEvent(
      new MessageEvent("message", {
        data,
        origin: "null",
        source: iframe.contentWindow,
      }),
    );
  });
}

beforeAll(() => {
  initI18n("zh");
});

beforeEach(() => {
  vi.clearAllMocks();
  resetObservedVisualStateForTest();
  resetVisualSelfHealForTest();
});

afterEach(() => {
  cleanup();
  resetObservedVisualStateForTest();
  resetVisualSelfHealForTest();
  vi.restoreAllMocks();
});

describe("Lucern v1.2.0 Teaching Microcards", () => {
  it("parses all 3 card types, repairs LaTeX backslashes & percents, handles streaming tail and invalid fallback", () => {
    expect(escapeLiteralPercentsInMath("后验 $P(D|+) = 16.42%$ 且正文 50% 不变")).toBe(
      "后验 $P(D|+) = 16.42\\%$ 且正文 50% 不变",
    );

    const md = [
      "先抓一个最容易踩的直觉坑：",
      "```lucern-card",
      '{"type":"misconception","title":"连续 $\\neq$ 可导","trap":"闭区间 $[-1,1]$ 连续就能套中值定理","truth":"还需开区间 $(-1,1)$ 处处可导，$\\frac{|x|}{x}$ 在 $x=0$ 左右极限不等","example":"$f(x)=|x|$ 在 $x=0$ 形成尖点。",}',
      "```",
      "接着停顿一下：",
      "```lucern-card",
      '{"type":"stop_think","prompt":"若复检仍为阳性，新先验应取多少？","hint":"把首次阳性后验作为第二次检测的先验","reveal":"新先验约为 $16.42%$，复检阳性后跃升至 $95%$ 以上。"}',
      "```",
    ].join("\n\n");

    const segments = parseTeachingMicrocards(md, { isStreaming: false });
    expect(segments.map((s) => s.kind)).toEqual(["markdown", "microcard", "markdown", "microcard"]);
    if (segments[1].kind === "microcard" && segments[1].card.type === "misconception") {
      expect(segments[1].card.truth).toContain("\\frac{|x|}{x}");
    }
    if (segments[3].kind === "microcard" && segments[3].card.type === "stop_think") {
      expect(segments[3].card.reveal).toContain("16.42\\%");
    }

    // Streaming unclosed lucern-card shows calm loading segment instead of raw JSON
    const streamingSegs = parseTeachingMicrocards(
      '先看一个误区：\n\n```lucern-card\n{"type":"misconception","trap":"半截',
      { isStreaming: true },
    );
    expect(streamingSegs.map((s) => s.kind)).toEqual(["markdown", "microcard_loading"]);

    // Malformed closed quick_check (<2 options) degrades cleanly to markdown
    const degraded = parseTeachingMicrocards(
      '```lucern-card\n{"type":"quick_check","question":"缺选项题","options":[{"id":"A","label":"只有一个","correct":true,"feedback":"ok"}]}\n```',
      { isStreaming: false },
    );
    expect(degraded).toHaveLength(1);
    expect(degraded[0].kind).toBe("markdown");
    if (degraded[0].kind === "markdown") {
      expect(degraded[0].content).toContain("缺选项题");
    }

    // Prose \nin must NOT be corrupted while single-escaped LaTeX inside math is restored
    const proseAndLatex = parseTeachingMicrocards(
      '```lucern-card\n{"type":"stop_think","prompt":"Check $x \\rightarrow 0$","reveal":"Step 1.\\nin $[-1, 1]$ we get $\\textbf{No}: \\boxed{0}, \\tfrac{1}{2}, 0 \\notin S$."}\n```',
      { isStreaming: false },
    );
    expect(proseAndLatex).toHaveLength(1);
    expect(proseAndLatex[0].kind).toBe("microcard");
    if (proseAndLatex[0].kind === "microcard" && proseAndLatex[0].card.type === "stop_think") {
      expect(proseAndLatex[0].card.prompt).toBe("Check $x \\rightarrow 0$");
      expect(proseAndLatex[0].card.reveal).toContain("\nin $[-1, 1]$");
      expect(proseAndLatex[0].card.reveal).not.toContain("\\nin");
      expect(proseAndLatex[0].card.reveal).toContain("\\textbf{No}: \\boxed{0}, \\tfrac{1}{2}, 0 \\notin S");
    }

    // Completed message with an unclosed lucern-card fence rescues complete JSON and never leaks raw fence
    const rescued = parseTeachingMicrocards(
      '先看结论：\n\n```lucern-card\n{"type":"misconception","trap":"连续必可导","truth":"尖点不可导"}',
      { isStreaming: false },
    );
    expect(rescued.map((s) => s.kind)).toEqual(["markdown", "microcard"]);
    const truncated = parseTeachingMicrocards(
      '先看结论：\n\n```lucern-card\n{"type":"misconception","trap":"半截',
      { isStreaming: false },
    );
    expect(
      truncated.every((s) => s.kind !== "markdown" || !s.content.includes("```lucern-card")),
    ).toBe(true);

    // Extended LaTeX commands (\therefore, \bigcup, \rbrace, \textstyle),
    // double-escaped currency \\$ before math, and duplicate quick_check ID deduplication
    const hardenedSegs = parseTeachingMicrocards(
      [
        "```lucern-card",
        '{"type":"misconception","trap":"Cost is \\\\$100 and $x \\neq 0$","truth":"$\\therefore x \\in \\bigcup A_i \\rbrace \\textstyle \\sum$"}',
        "```",
        "```lucern-card",
        '{"type":"quick_check","question":"Dup ID","options":[{"id":"A","label":"one","correct":false,"feedback":"no"},{"id":"A","label":"two","correct":true,"feedback":"yes"}]}',
        "```",
      ].join("\n"),
      { isStreaming: false },
    );
    expect(hardenedSegs).toHaveLength(2);
    if (hardenedSegs[0].kind === "microcard" && hardenedSegs[0].card.type === "misconception") {
      expect(hardenedSegs[0].card.trap).toContain("\\neq");
      expect(hardenedSegs[0].card.truth).toContain("\\therefore");
      expect(hardenedSegs[0].card.truth).toContain("\\bigcup");
      expect(hardenedSegs[0].card.truth).toContain("\\rbrace");
      expect(hardenedSegs[0].card.truth).toContain("\\textstyle");
    }
    if (hardenedSegs[1].kind === "microcard" && hardenedSegs[1].card.type === "quick_check") {
      expect(hardenedSegs[1].card.options.map((o) => o.id)).toEqual(["A", "B"]);
    }
  });

  it("renders Common Misconception with KaTeX and zero raw $ source leakage", () => {
    const { container } = render(
      <TeachingMicrocard
        card={{
          type: "misconception",
          title: "拉格朗日中值定理条件",
          trap: "只要 $f(x)=|x|$ 在 $[-1,1]$ 连续就能找到中值点",
          truth: "在 $x=0$ 处左导数 $-1$ 不等于右导数 $+1$，不可导",
          example: "$P(D\\mid +) = 16.42\\%$",
        }}
      />,
    );
    expect(screen.getByTestId("microcard-misconception")).toBeTruthy();
    expect(screen.getByTestId("microcard-misconception-trap")).toBeTruthy();
    expect(screen.getByTestId("microcard-misconception-truth")).toBeTruthy();
    expect(container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(3);
    expect(container.textContent).not.toContain("$f(x)");
    expect(container.textContent).not.toContain("$P(D");
  });

  it("renders Stop & Think with zero spoiler until clicked", () => {
    render(
      <TeachingMicrocard
        card={{
          type: "stop_think",
          prompt: "为什么 $f(x)=|x|$ 找不到切线斜率为 $0$ 的点？",
          hint: "观察 $x=0$ 左侧和右侧的斜率",
          reveal: "左侧斜率恒为 $-1$，右侧恒为 $+1$，在尖点处没有切线。",
        }}
      />,
    );
    expect(screen.queryByTestId("microcard-stop-think-answer")).toBeNull();
    fireEvent.click(screen.getByTestId("microcard-stop-think-hint-btn"));
    expect(screen.getByTestId("microcard-stop-think-hint")).toBeTruthy();

    const revealBtn = screen.getByTestId("microcard-stop-think-reveal");
    expect(revealBtn.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(revealBtn);
    expect(revealBtn.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByTestId("microcard-stop-think-answer")).toBeTruthy();
  });

  it("renders Quick Check zero-spoiler, flags wrong choice with custom distractor feedback, and confirms correct choice", () => {
    render(
      <TeachingMicrocard
        card={{
          type: "quick_check",
          question: "下列哪个函数在 $[-1,1]$ 上满足拉格朗日中值定理条件？",
          options: [
            {
              id: "A",
              label: "$f(x)=|x|$",
              correct: false,
              feedback: "干扰项 A 纠偏：$|x|$ 在 $x=0$ 处存在尖点，左右导数不等。",
            },
            {
              id: "B",
              label: "$f(x)=x^2$",
              correct: true,
              feedback: "正确：$x^2$ 在闭区间连续且开区间处处可导，在 $c=0$ 处切线斜率为 $0$。",
            },
          ],
        }}
      />,
    );
    expect(screen.queryByTestId("microcard-quick-check-feedback")).toBeNull();

    // Pick wrong distractor A -> highlighted wrong + targeted distractor feedback
    fireEvent.click(screen.getByTestId("microcard-quick-check-opt-A"));
    expect(screen.getByTestId("microcard-quick-check-opt-A").getAttribute("data-choice-state")).toBe("wrong");
    expect(screen.getByTestId("microcard-quick-check-feedback").textContent).toContain("干扰项 A 纠偏");

    // Pick correct option B -> highlighted correct + concise confirmation
    fireEvent.click(screen.getByTestId("microcard-quick-check-opt-B"));
    expect(screen.getByTestId("microcard-quick-check-opt-B").getAttribute("data-choice-state")).toBe("correct");
    expect(screen.getByTestId("microcard-quick-check-feedback").textContent).toContain("正确");

    // Retry resets selection
    fireEvent.click(screen.getByTestId("microcard-quick-check-reset"));
    expect(screen.queryByTestId("microcard-quick-check-feedback")).toBeNull();
  });
});

describe("Lucern v1.2.0 Passive Visual State Observation Bridge", () => {
  it("injects nonce-scoped passive state & early health hooks while preserving sandbox='allow-scripts'", () => {
    const prepared = prepareIframeHtml(
      "<!doctype html><html><head></head><body><input type='range' id='prior' value='0.001'></body></html>",
      undefined,
      "",
      { nonce: "nonce_test_123" },
    );
    expect(prepared).toContain("data-dt-health-early");
    expect(prepared).toContain("dt:visualize-state");
    expect(prepared).toContain("dt:visualize-health");
    expect(prepared).toContain("nonce_test_123");
    expect(prepared).toContain("window.__lucernState");
    expect(prepared).toContain('"lucernDefs" in svgEl.dataset');

    // Doctype fragments without <html>/<head> must keep <!doctype html> at offset 0
    const fragPrepared = prepareIframeHtml("<!doctype html><div>Plain fragment</div>", undefined, "", {
      nonce: "nonce_frag",
    });
    expect(fragPrepared.trimStart().toLowerCase().startsWith("<!doctype html>")).toBe(true);
  });

  it("captures nonce-verified passive slider state, displays removable composer chip, and attaches state without duplication", async () => {
    const result = makeHtmlResult();
    render(
      <div>
        <VisualizationViewer result={result} visualId="viz-bayes-1" sessionKey="sess-A" />
        <ObservedVisualStateChip sessionKey="sess-A" />
      </div>,
    );

    const iframe = (await screen.findByTitle("HTML visualization")) as HTMLIFrameElement;
    expect(iframe.getAttribute("sandbox")).toBe("allow-scripts");
    const nonce = iframe.getAttribute("data-bridge-nonce") || "";
    expect(nonce.length).toBeGreaterThan(4);

    // Spoofed wrong-nonce state update is strictly ignored
    dispatchIframeMessage(iframe, {
      type: "dt:visualize-state",
      nonce: "wrong_nonce",
      state: { prior: 0.99 },
    });
    expect(getObservedVisualState("sess-A")).toBeNull();

    // Valid-nonce passive slider update publishes to store and renders composer chip
    dispatchIframeMessage(iframe, {
      type: "dt:visualize-state",
      nonce,
      state: { prior: 0.001, fpr: 0.01, __proto__: "blocked" },
    });

    const chip = await screen.findByTestId("observed-visual-state-chip");
    expect(chip.textContent).toContain("贝叶斯后验滑块演示");
    expect(screen.getByTestId("observed-visual-state-summary").textContent).toContain("prior=0.001");

    // Session isolation prevents cross-session AND draft-null pollution
    expect(getObservedVisualState("sess-B")).toBeNull();
    expect(getObservedVisualState(null)).toBeNull();
    publishObservedVisualState({
      visualId: "side-unscoped",
      title: "Unscoped Side Canvas",
      state: { k: 42 },
      sessionKey: null,
    });
    expect(getObservedVisualState("sess-B")).toBeNull();
    expect(getObservedVisualState("sess-A")?.visualId).toBe("viz-bayes-1");

    // Direct composer follow-up attaches active slider state cleanly, idempotently, and WITHOUT truncating >500-char messages
    const snap = getObservedVisualState("sess-A");
    const attached = attachObservedVisualStateToPrompt("为什么调到这里还是 9%？", snap);
    expect(attached).toContain("[当前图解参数（贝叶斯后验滑块演示）: prior=0.001, fpr=0.01]");
    expect(attachObservedVisualStateToPrompt(attached, snap)).toBe(attached);
    expect(shouldConsumeObservedVisualState("为什么调到这里还是 9%？", attached)).toBe(true);
    expect(shouldConsumeObservedVisualState(attached, attached)).toBe(true);
    expect(shouldConsumeObservedVisualState("/btw 什么是先验？", "/btw 什么是先验？")).toBe(false);

    const longQuestion = `长问题前缀：${"这是一段详细的推导说明。".repeat(55)}结尾关键问句：为什么还是 9%？`;
    expect(longQuestion.length).toBeGreaterThan(600);
    const attachedLong = attachObservedVisualStateToPrompt(longQuestion, snap);
    expect(attachedLong).toContain("结尾关键问句：为什么还是 9%？");
    expect(attachedLong).toContain("[当前图解参数（贝叶斯后验滑块演示）: prior=0.001, fpr=0.01]");

    // Manual one-click clear dismisses chip
    fireEvent.click(screen.getByTestId("observed-visual-state-clear"));
    expect(screen.queryByTestId("observed-visual-state-chip")).toBeNull();
    expect(getObservedVisualState("sess-A")).toBeNull();
  });

  it("drops stale snapshots past TTL", () => {
    publishObservedVisualState({
      visualId: "v-ttl",
      title: "Old Visual",
      state: { k: 2 },
      sessionKey: "s1",
    });
    expect(getObservedVisualState("s1", { now: Date.now() + 20 * 60 * 1000 })).toBeNull();
    clearObservedVisualState();
  });
});

describe("Lucern v1.2.0 Sandbox Runtime Self-Heal (maxAutoRepairs = 1) & Honest Degradation", () => {
  it("enforces unbreakable per-visual MAX_AUTO_REPAIRS = 1 ceiling", () => {
    expect(MAX_AUTO_REPAIRS).toBe(1);
    expect(claimAutoRepairSlot("v-lock", 99)).toBe(true);
    expect(claimAutoRepairSlot("v-lock", 99)).toBe(false);

    // Repair key hashes full HTML beyond 4KB style preambles & repair excerpt preserves author <script>
    const preamble = `<!doctype html><html><head><style>${"a{color:red}".repeat(400)}</style></head><body>`;
    expect(buildVisualRepairKey("v1", `${preamble}<div>A</div></body></html>`)).not.toBe(
      buildVisualRepairKey("v1", `${preamble}<div>B</div></body></html>`),
    );
    const bigWidget = `${preamble}${"<div>cell</div>".repeat(300)}<script>function brokenDraw(){return missingVar+1;}brokenDraw();</script></body></html>`;
    const repairPayload = buildVisualRepairBtwBody({
      visualKey: "v1",
      title: "Large Widget",
      html: bigWidget,
      failure: { phase: "runtime_error", message: "missingVar is not defined" },
    });
    expect(repairPayload.context_excerpt).toContain("missingVar");
    expect(repairPayload.context_excerpt.length).toBeLessThanOrEqual(2950);
  });

  it("does NOT reload iframe.srcdoc when healthy widget posts dt:visualize-health ok", async () => {
    const result = makeHtmlResult(
      "<!doctype html><html><body><div>Healthy Slider</div></body></html>",
      "健康图解",
    );
    render(<VisualizationViewer result={result} visualId="viz-healthy-1" sessionKey="sess-ok" />);
    const iframe = (await screen.findByTitle("HTML visualization")) as HTMLIFrameElement;
    const nonce = iframe.getAttribute("data-bridge-nonce") || "";
    // Wait for initial async loadIframeMathHead() + first srcdoc assignment to settle
    await waitFor(() => {
      expect(iframe.srcdoc).toContain("Healthy Slider");
    });

    const srcdocSets: string[] = [];
    const protoDesc = Object.getOwnPropertyDescriptor(HTMLIFrameElement.prototype, "srcdoc");
    Object.defineProperty(iframe, "srcdoc", {
      configurable: true,
      get() {
        return protoDesc?.get?.call(this) ?? "";
      },
      set(val: string) {
        srcdocSets.push(val);
        protoDesc?.set?.call(this, val);
      },
    });

    dispatchIframeMessage(iframe, {
      type: "dt:visualize-health",
      nonce,
      status: "ok",
      phase: "mounted",
      message: "",
    });
    await new Promise((r) => setTimeout(r, 30));
    expect(srcdocSets).toHaveLength(0);
  });

  it("ignores spoofed nonce health events, executes at most 1 silent repair, and degrades honestly if repaired widget still fails", async () => {
    const repairedHtml =
      "<!doctype html><html><body><div id='fixed'>Repaired Oscillator</div></body></html>";
    const repairSpy = vi.fn(async (_input: VisualRepairRequestInput) => ({
      ok: true,
      repairedHtml,
    }));

    const result = makeHtmlResult(
      "<!doctype html><html><body><script>throw new Error('boom')</script></body></html>",
      "阻尼振动交互图",
    );

    render(
      <InlineVisualCard
        segmentKey="seg-heal-1"
        data={{
          result,
          title: "阻尼振动交互图",
          visualizer: "html",
          description: result.presentation.description,
          loadingMessages: [],
          streaming: false,
        }}
        onRequestRepair={repairSpy}
      />,
    );

    const iframe = (await screen.findByTitle("HTML visualization")) as HTMLIFrameElement;
    const firstNonce = iframe.getAttribute("data-bridge-nonce") || "";

    // Spoofed nonce health error MUST be ignored
    dispatchIframeMessage(iframe, {
      type: "dt:visualize-health",
      nonce: "forged-nonce",
      status: "error",
      phase: "runtime_error",
      message: "spoofed",
    });
    expect(repairSpy).not.toHaveBeenCalled();

    // First legitimate runtime error -> triggers exactly ONE silent repair
    dispatchIframeMessage(iframe, {
      type: "dt:visualize-health",
      nonce: firstNonce,
      status: "error",
      phase: "runtime_error",
      message: "ReferenceError: drawCurve is not defined",
    });

    await waitFor(() => {
      expect(repairSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByTestId("viz-self-healed-badge")).toBeTruthy();
    });

    // Repaired iframe rotated its nonce and swapped srcdoc
    const secondNonce = iframe.getAttribute("data-bridge-nonce") || "";
    expect(secondNonce).not.toBe(firstNonce);
    await waitFor(() => {
      expect(iframe.srcdoc).toContain("Repaired Oscillator");
    });

    // Second runtime failure on the repaired iframe MUST NOT trigger another repair -> honest degradation
    dispatchIframeMessage(iframe, {
      type: "dt:visualize-health",
      nonce: secondNonce,
      status: "error",
      phase: "blank_render",
      message: "Widget mounted with empty canvas/DOM",
    });

    const degraded = await screen.findByTestId("viz-honest-degradation");
    expect(repairSpy).toHaveBeenCalledTimes(1);
    expect(degraded.textContent).toContain("贝叶斯定理交互演示");
    expect(degraded.textContent).toContain("Widget mounted with empty canvas/DOM");
    expect(screen.queryByTitle("HTML visualization")).toBeNull();
  });

  it("P0-1: focuses large-script moveTo(x) crash site, uses >=75s timeout, and self-heals Canvas TypeError cleanly without degrading", async () => {
    const paddingComments = Array.from({ length: 140 }, (_, i) => `// helper step ${i} for Lagrange MVT layout`).join("\n");
    const brokenLagrangeHtml =
      "<!doctype html><html><head><meta name='viewport' content='width=device-width'></head>" +
      "<body><canvas id='mvt-cv' width='480' height='260'></canvas>" +
      "<label for='c-slider'>中值点 c</label><input id='c-slider' type='range' min='0' max='1' step='0.01' value='0.5'>" +
      "<button id='rst'>重置</button>" +
      `<script>\nconst cv = document.getElementById('mvt-cv');\nconst ctx = cv.getContext('2d');\n${paddingComments}\nfunction drawSecant(pt) {\n  ctx.beginPath();\n  ctx.moveTo(pt);\n  ctx.lineTo(420, 60);\n  ctx.stroke();\n}\ndrawSecant([40, 200]);\n</script></body></html>`;

    const failure = {
      phase: "runtime_error" as const,
      message:
        "Uncaught TypeError: Failed to execute 'moveTo' on 'CanvasRenderingContext2D': 2 arguments required, but only 1 present.",
      line: 148,
      col: 7,
      stack: "TypeError: Failed to execute 'moveTo' at drawSecant (about:srcdoc:148:7)",
    };

    const btwBody = buildVisualRepairBtwBody({
      visualKey: "mvt-canvas-p0-1",
      title: "拉格朗日中值定理几何直觉",
      description: "拖动中值点 c 观察切线与割线平行",
      html: brokenLagrangeHtml,
      failure,
      language: "zh",
    });

    expect(btwBody.frame_id).toBe(VISUAL_REPAIR_FRAME_ID);
    expect(btwBody.context_excerpt.length).toBeLessThanOrEqual(2950);
    // Error-focused slicing MUST retain the crashing ctx.moveTo(pt) call even near the bottom of a >5KB script
    expect(btwBody.context_excerpt).toContain("ctx.moveTo(pt)");
    expect(btwBody.derivation_anchor).toContain("Line 148:7");
    expect(btwBody.derivation_anchor).toContain("drawSecant");
    expect(VISUAL_REPAIR_TIMEOUT_MS).toBeGreaterThanOrEqual(75_000);
    expect(
      extractHtmlFromRepairResponse(
        "已修复：\n```html\n<!doctype html><html><body><canvas id='mvt-cv'></canvas></body></html>\n```",
      ),
    ).toContain("<!doctype html>");

    // Verify requestSilentVisualRepair passes timeoutMs >= 75s to fetch/apiRequest and recovers fenced HTML
    const healedLagrangeHtml =
      "<!doctype html><html><head><meta name='viewport' content='width=device-width'></head>" +
      "<body><canvas id='mvt-cv' width='480' height='260'></canvas>" +
      "<label for='c-slider'>中值点 c</label><input id='c-slider' type='range' min='0' max='1' step='0.01' value='0.5'>" +
      "<button id='rst'>重置</button>" +
      "<script>const cv=document.getElementById('mvt-cv');const ctx=cv.getContext('2d');" +
      "function drawSecant(pt){ctx.beginPath();ctx.moveTo(pt[0],pt[1]);ctx.lineTo(420,60);ctx.stroke();}" +
      "drawSecant([40,200]);</script></body></html>";

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          status: "ok",
          answer: `\`\`\`html\n${healedLagrangeHtml}\n\`\`\``,
          source: "llm",
          jump_anchor_id: VISUAL_REPAIR_FRAME_ID,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );
    try {
      const result = makeHtmlResult(brokenLagrangeHtml);
      render(
        <InlineVisualCard
          segmentKey="seg-mvt-moveTo-heal"
          data={{
            result,
            title: "拉格朗日中值定理几何直觉",
            visualizer: "html",
            description: "拖动中值点 c 观察切线与割线平行",
            loadingMessages: [],
            streaming: false,
          }}
          onRequestRepair={requestSilentVisualRepair}
        />,
      );

      const iframe = (await screen.findByTitle("HTML visualization")) as HTMLIFrameElement;
      const firstNonce = iframe.getAttribute("data-bridge-nonce") || "";

      dispatchIframeMessage(iframe, {
        type: "dt:visualize-health",
        nonce: firstNonce,
        status: "error",
        phase: "runtime_error",
        message: failure.message,
        line: failure.line,
        col: failure.col,
        stack: failure.stack,
      });

      await waitFor(() => {
        expect(fetchSpy).toHaveBeenCalledTimes(1);
        expect(screen.getByTestId("viz-self-healed-badge")).toBeTruthy();
      });

      // Repaired iframe renders cleanly and NEVER falls into the yellow degradation box
      expect(screen.queryByTestId("viz-honest-degradation")).toBeNull();
      const secondNonce = iframe.getAttribute("data-bridge-nonce") || "";
      expect(secondNonce).not.toBe(firstNonce);
      await waitFor(() => {
        expect(iframe.srcdoc).toContain("ctx.moveTo(pt[0],pt[1])");
      });

      // Confirm repaired iframe reporting healthy mount stays recovered
      dispatchIframeMessage(iframe, {
        type: "dt:visualize-health",
        nonce: secondNonce,
        status: "ok",
        phase: "mounted",
        message: "",
      });
      expect(screen.queryByTestId("viz-honest-degradation")).toBeNull();
      expect(screen.getByTitle("HTML visualization")).toBeTruthy();
    } finally {
      fetchSpy.mockRestore();
    }
  });

  it("P0-1: pinpoints crashing single-arg ctx.moveTo(pt) even after earlier valid drawAxes moveTo(x,y) and ignores duplicate in-flight errors", async () => {
    const pad = Array.from(
      { length: 75 },
      (_, i) => `  const helperVal_${i} = Math.sin(${i} * 0.1) + Math.cos(${i} * 0.2);`,
    ).join("\n");
    const multiMoveToHtml =
      "<!doctype html><html><head><meta name='viewport' content='width=device-width'></head>" +
      "<body><canvas id='cv' width='480' height='260'></canvas><button id='rst'>Reset</button><script>\n" +
      "const cv = document.getElementById('cv');\nconst ctx = cv.getContext('2d');\n" +
      "function drawAxes() {\n  ctx.beginPath();\n  ctx.moveTo(20, 220);\n  ctx.lineTo(460, 220);\n  ctx.stroke();\n}\n" +
      `${pad}\n` +
      "function drawSecant(pt) {\n  ctx.beginPath();\n  ctx.moveTo(pt);\n  ctx.lineTo(420, 60);\n  ctx.stroke();\n}\n" +
      "drawAxes(); drawSecant([40, 200]);\n</script></body></html>";

    const btwBody = buildVisualRepairBtwBody({
      visualKey: "mvt-multi-moveto",
      title: "Lagrange MVT",
      html: multiMoveToHtml,
      failure: {
        phase: "runtime_error",
        message:
          "Uncaught TypeError: Failed to execute 'moveTo' on 'CanvasRenderingContext2D': 2 arguments required, but only 1 present.",
        line: 86,
        col: 7,
        stack: "TypeError: Failed to execute 'moveTo' at drawSecant (about:srcdoc:86:7)",
      },
      language: "zh",
    });

    // Must NOT get tricked by valid ctx.moveTo(20, 220) in drawAxes(); must capture drawSecant's crashing ctx.moveTo(pt)
    expect(btwBody.context_excerpt).toContain("drawSecant");
    expect(btwBody.context_excerpt).toContain("ctx.moveTo(pt)");

    // Duplicate error arriving while repair is still in-flight must NOT reload the iframe twice
    let resolveRepair!: (res: { ok: boolean; repairedHtml: string }) => void;
    const deferred = new Promise<{ ok: boolean; repairedHtml: string }>((resolve) => {
      resolveRepair = resolve;
    });
    const repairSpy = vi.fn().mockReturnValue(deferred);

    render(
      <InlineVisualCard
        segmentKey="seg-inflight-dedupe"
        data={{
          result: makeHtmlResult(multiMoveToHtml),
          title: "Lagrange MVT",
          visualizer: "html",
          description: "Test duplicate in-flight error handling",
          loadingMessages: [],
          streaming: false,
        }}
        onRequestRepair={repairSpy}
      />,
    );

    const iframe = (await screen.findByTitle("HTML visualization")) as HTMLIFrameElement;
    const firstNonce = iframe.getAttribute("data-bridge-nonce") || "";

    dispatchIframeMessage(iframe, {
      type: "dt:visualize-health",
      nonce: firstNonce,
      status: "error",
      phase: "runtime_error",
      message: "Uncaught TypeError: Failed to execute 'moveTo' on 'CanvasRenderingContext2D': 2 arguments required, but only 1 present.",
    });
    // Second duplicate error while in-flight
    dispatchIframeMessage(iframe, {
      type: "dt:visualize-health",
      nonce: firstNonce,
      status: "error",
      phase: "blank_render",
      message: "Widget canvas remained blank after mount",
    });

    const nonceChanges: string[] = [];
    const obs = new MutationObserver(() => {
      const n = iframe.getAttribute("data-bridge-nonce") || "";
      if (n && n !== firstNonce) nonceChanges.push(n);
    });
    obs.observe(iframe, { attributes: true, attributeFilter: ["data-bridge-nonce"] });

    resolveRepair({
      ok: true,
      repairedHtml:
        "<!doctype html><html><body><canvas id='cv'></canvas><button>Reset</button><script>console.log('healed');</script></body></html>",
    });

    await waitFor(() => {
      expect(screen.getByTestId("viz-self-healed-badge")).toBeTruthy();
    });
    obs.disconnect();

    expect(repairSpy).toHaveBeenCalledTimes(1);
    expect(nonceChanges.length).toBe(1);
  });

  it("shares a single in-flight/settled repair across React StrictMode remounts without triggering a 2nd request", async () => {
    const runner = vi.fn().mockResolvedValue({
      ok: true,
      repairedHtml: "<!doctype html><html><body><div>Healed Once</div></body></html>",
    });

    const p1 = runVisualRepairOnce("strict-mode-key", 1, runner);
    const p2 = runVisualRepairOnce("strict-mode-key", 1, runner);
    expect(p1).not.toBeNull();
    expect(p2).toBe(p1);
    const [r1, r2] = await Promise.all([p1!, p2!]);
    expect(r1.ok).toBe(true);
    expect(r2.repairedHtml).toContain("Healed Once");

    // Subsequent remount after settlement reuses settled result with ZERO extra invocations
    const p3 = runVisualRepairOnce("strict-mode-key", 1, runner);
    expect(p3).not.toBeNull();
    const r3 = await p3!;
    expect(r3.repairedHtml).toContain("Healed Once");
    expect(runner).toHaveBeenCalledTimes(1);

    // Zero budget returns null immediately
    expect(runVisualRepairOnce("zero-budget-key", 0, runner)).toBeNull();

    // Alias tolerance in microcard parser
    const aliasSegs = parseTeachingMicrocards(
      [
        "```lucern-card",
        '{"type":"common_misconception","trap":"连续必可导","truth":"尖点不可导"}',
        "```",
        "```lucern-card",
        '{"type":"stop_and_think","prompt":"试看 [0,1]","reveal":"开区间可导"}',
        "```",
        "```lucern-card",
        '{"type":"quick_check","question":"哪个可导？","correct_id":"B","options":[{"id":"A","label":"$|x|$","feedback":"尖点"},{"id":"B","label":"$x^2$","feedback":"正确"}]}',
        "```",
      ].join("\n"),
    );
    const cards = aliasSegs.filter((s) => s.kind === "microcard");
    expect(cards).toHaveLength(3);
    expect(cards.map((s) => (s.kind === "microcard" ? s.card.type : ""))).toEqual([
      "misconception",
      "stop_think",
      "quick_check",
    ]);
  });
});

describe("Lucern v1.2.0 Whiteboard Mid-Lecture In-Place Interrupt Q&A Card", () => {
  it("pauses narration, inserts collapsible Q&A card directly under active frame without losing progress, and resumes audio", async () => {
    const deck: WhiteboardLessonDeck = {
      schema_version: 1,
      deck_id: "deck_iqa_1",
      path_id: "path_math",
      kp_id: "u_calc.mvt",
      subject_id: "u_calc",
      source_mode: "offline_s2d_a3",
      total_frames: 2,
      estimated_minutes: 3,
      frames: [
        {
          frame_id: "frame_1",
          frame_index: 1,
          lesson_phase: "p1_hook",
          keypoint_zh: "拉格朗日中值定理的几何直觉",
          blocks: [
            {
              id: "b1",
              kind: "board_markdown",
              markdown: "割线斜率等于开区间内某一点的切线斜率。",
            },
          ],
          narration: {
            tts_fallback_mode: "silent_timer",
            spoken_narration_zh: "我们先看第一帧的割线与切线平行关系。",
            duration_ms: 8000,
            captions: [],
          },
        },
        {
          frame_id: "frame_2",
          frame_index: 2,
          lesson_phase: "p2_build",
          keypoint_zh: "反例：尖点不可导",
          blocks: [
            {
              id: "b2",
              kind: "board_markdown",
              markdown: "$f(x)=|x|$ 在 $x=0$ 处不可导。",
            },
          ],
          narration: {
            tts_fallback_mode: "silent_timer",
            spoken_narration_zh: "第二帧我们检验反例。",
            duration_ms: 6000,
            captions: [],
          },
        },
      ],
    };

    wbMocks.fetchWhiteboardLessonDeck.mockResolvedValue(deck);
    wbMocks.listWhiteboardHighlights.mockResolvedValue([]);
    wbMocks.fetchCoreMemoryCard.mockResolvedValue({ rendered_text: "" });
    // Real backend /api/chat/btw echoes frame_id (not block_id): stage resolves a valid wb-block anchor
    wbMocks.askWhiteboardBtw.mockResolvedValue({
      answer: "因为在 $x=0$ 处左导数为 $-1$、右导数为 $+1$，导数不存在。",
      spoiler_guarded: false,
      spoiler_notice: "",
      status: "ok",
      copyable_prompt: "",
      latency_ms: 42,
      source: "llm",
      jump_anchor_id: "frame_1",
      core_memory_card_text: "",
    });

    render(
      <WhiteboardLectureStage
        pathId="path_math"
        kpId="u_calc.mvt"
        kpTitle="拉格朗日中值定理"
        language="zh"
      />,
    );

    await screen.findByTestId("whiteboard-lecture-stage");
    expect(screen.getByTestId("wb-subtitle-frame-counter").textContent).toContain("1 / 2");

    // Start narration playback
    const playBtn = screen.getByTestId("wb-subtitle-play-btn");
    fireEvent.click(playBtn);
    expect(playBtn.textContent).toMatch(/暂停|Pause/i);

    // Interrupt mid-lecture -> pauses narration & opens inline Q&A composer under frame 1
    fireEvent.click(screen.getByTestId("wb-interrupt-ask-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("wb-inline-qa-composer")).toBeTruthy();
      expect(screen.getByTestId("wb-inline-qa-paused-pill")).toBeTruthy();
      expect(playBtn.textContent).toMatch(/播放|Play/i);
    });

    // Clicking interrupt button again toggles composer closed cleanly, then re-opens
    fireEvent.click(screen.getByTestId("wb-interrupt-ask-btn"));
    expect(screen.queryByTestId("wb-inline-qa-composer")).toBeNull();
    fireEvent.click(screen.getByTestId("wb-interrupt-ask-btn"));
    expect(screen.getByTestId("wb-inline-qa-composer")).toBeTruthy();

    // Submit in-place question -> inserts collapsible card directly under frame 1 without resetting frame
    fireEvent.change(screen.getByTestId("wb-inline-qa-input"), {
      target: { value: "为什么 f(x)=|x| 在 0 点不能用？" },
    });
    fireEvent.click(screen.getByTestId("wb-inline-qa-submit"));

    const qaCard = await screen.findByTestId("wb-inline-qa-card");
    expect(wbMocks.askWhiteboardBtw).toHaveBeenCalledTimes(1);
    expect(qaCard.textContent).toContain("为什么 f(x)=|x| 在 0 点不能用？");
    expect(screen.getByTestId("wb-inline-qa-body").textContent).toContain("左导数为");
    expect(screen.getByTestId("wb-subtitle-frame-counter").textContent).toContain("1 / 2");

    // Clicking anchor jump button resolves real DOM block wb-block-b1 (even when btw returned frame_id)
    const blockEl = document.getElementById("wb-block-b1");
    expect(blockEl).toBeTruthy();
    const scrollIntoViewSpy = vi.fn();
    if (blockEl) blockEl.scrollIntoView = scrollIntoViewSpy;
    fireEvent.click(screen.getByTestId("wb-inline-qa-locate"));
    expect(scrollIntoViewSpy).toHaveBeenCalledTimes(1);

    // Collapse & expand card works cleanly
    const toggleBtn = screen.getByTestId("wb-inline-qa-toggle");
    expect(toggleBtn.getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(toggleBtn);
    expect(toggleBtn.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByTestId("wb-inline-qa-body")).toBeNull();
    fireEvent.click(toggleBtn);
    expect(screen.getByTestId("wb-inline-qa-body")).toBeTruthy();

    // Resume narration directly from inline interrupt card
    fireEvent.click(screen.getByTestId("wb-inline-qa-resume-audio"));
    await waitFor(() => {
      expect(playBtn.textContent).toMatch(/暂停|Pause/i);
    });

    // Navigating to frame 2 and back to frame 1 preserves frame 1's inserted Q&A card
    fireEvent.click(screen.getByTestId("wb-subtitle-next-frame-btn"));
    expect(screen.getByTestId("wb-subtitle-frame-counter").textContent).toContain("2 / 2");
    expect(screen.queryByTestId("wb-inline-qa-card")).toBeNull();

    fireEvent.click(screen.getByTestId("wb-subtitle-prev-frame-btn"));
    expect(screen.getByTestId("wb-subtitle-frame-counter").textContent).toContain("1 / 2");
    expect(screen.getByTestId("wb-inline-qa-card")).toBeTruthy();
  });
});
