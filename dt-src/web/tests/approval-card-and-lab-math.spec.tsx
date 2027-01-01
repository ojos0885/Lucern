import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import {
  AskUserOptions,
  extractAskUserPayload,
} from "@/components/chat/home/AskUserOptions";
import { LabMathFormula } from "@/features/lab/components/LabMathFormula";
import { MathExprEditor } from "@/features/lab/components/MathExprEditor";
import InteractiveMathLab from "@/components/visualize/InteractiveMathLab";
import ReactiveNotebookLab from "@/components/visualize/ReactiveNotebookLab";
import { OfflineSympyVerifierCard } from "@/features/lab/components/OfflineSympyVerifierCard";
import {
  MATH_LAB_PRESETS,
  getReactiveLabPresetPayload,
} from "@/features/lab/model/lab-presets";
import {
  formatLabLegendForInline,
  labExprToLatex,
} from "@/features/lab/model/lab-math-format";
import { compileSafeMathExprDetailed } from "@/lib/math-lab-eval";
import { ReadingActiveBriefCard } from "@/components/reading/workspace/ReadingActiveBriefCard";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { normalizeExtendedLatex } from "@/lib/katex-config";
import { normalizeMathMarkup } from "@/lib/latex-normalize";

initI18n("zh");
afterEach(cleanup);

it("exposes a keyboard-adjustable tangent inside a named plot and keeps static plots as images", async () => {
  const user = userEvent.setup();
  const { payload } = MATH_LAB_PRESETS[0];
  const interactive = render(<InteractiveMathLab payload={payload} />);
  const handle = interactive.container.querySelector<SVGGElement>('svg [role="slider"]')!;
  const plot = handle.closest("svg");
  expect(plot).toHaveAttribute("role", "group");
  expect(plot).toHaveAccessibleName();
  expect(handle).toHaveAccessibleName();
  handle.focus();
  const before = Number(handle.getAttribute("aria-valuenow"));
  await user.keyboard("{ArrowRight}");
  expect(Number(handle.getAttribute("aria-valuenow"))).toBeGreaterThan(before);
  interactive.unmount();

  const fixed = render(<InteractiveMathLab payload={{ ...payload, tangent: undefined }} />);
  const image = fixed.container.querySelector("svg:has([data-mathlab-plot-clip])");
  expect(image).toHaveAttribute("role", "img");
  expect(image).toHaveAccessibleName();
  expect(image?.querySelector('[role="slider"]')).toBeNull();
});

describe("Structured Tool Approval Confirmation Card", () => {
  it("renders human-readable code preview with 1-click Approve/Decline and no Skip button", async () => {
    const user = userEvent.setup();
    const submit = vi.fn();
    const code = "from fractions import Fraction\nprint(Fraction(1, 11))";

    const data = extractAskUserPayload([
      {
        type: "tool_result",
        timestamp: 0,
        source: "chat",
        stage: "exploring",
        content: "Awaiting a decision",
        metadata: {
          tool_call_id: "tc-1",
          tool_metadata: {
            proposal_type: "tool_approval",
            ask_user: {
              questions: [
                {
                  id: "q-approve-1",
                  prompt: "确认运行 Python 验算代码",
                  allow_free_text: false,
                  multi_select: false,
                  options: [{ label: "同意本次操作" }, { label: "拒绝" }],
                  approval: {
                    kind: "tool_approval",
                    tool_name: "exec",
                    title: "确认运行 Python 验算代码",
                    summary: "本轮对话包含外部文档或检索内容，为防间接提示词注入，执行代码前需由你确认。",
                    code,
                    code_language: "python",
                    fields: [],
                    approve_label: "同意本次操作",
                    decline_label: "拒绝",
                  },
                },
              ],
            },
          },
        },
      },
    ]);

    expect(data).not.toBeNull();
    render(<AskUserOptions data={data!} onSubmit={submit} />);

    const card = screen.getByTestId("tool-approval-card");
    expect(card).toHaveTextContent("确认运行 Python 验算代码");
    expect(card).toHaveTextContent("from fractions import Fraction");
    expect(card.textContent).not.toContain('{"code":');
    expect(screen.queryByRole("button", { name: /Skip|跳过/i })).toBeNull();

    await user.click(screen.getByRole("button", { name: "同意本次操作" }));
    expect(submit).toHaveBeenCalledWith({
      text: "同意本次操作",
      answers: [{ questionId: "q-approve-1", text: "同意本次操作" }],
    });
  });

  it("upgrades legacy persisted raw-JSON `操作确认\\nexec\\n{...}` prompts into structured code cards", () => {
    const legacyPrompt =
      '操作确认\nexec\n{"code":"from fractions import Fraction\\nprint(Fraction(1, 11))\\n"}';
    const data = extractAskUserPayload([
      {
        type: "tool_result",
        timestamp: 0,
        source: "chat",
        stage: "exploring",
        content: "",
        metadata: {
          tool_call_id: "tc-legacy",
          tool_metadata: {
            ask_user: {
              questions: [
                {
                  id: "q-legacy",
                  prompt: legacyPrompt,
                  allow_free_text: false,
                  multi_select: false,
                  options: [{ label: "同意本次操作" }, { label: "拒绝" }],
                },
              ],
            },
          },
        },
      },
    ]);

    expect(data).not.toBeNull();
    expect(data!.payload.questions[0].approval?.tool_name).toBe("exec");
    expect(data!.payload.questions[0].approval?.code).toContain("from fractions import Fraction");

    render(<AskUserOptions data={data!} onSubmit={vi.fn()} />);
    const card = screen.getByTestId("tool-approval-card");
    expect(card).toHaveTextContent("确认运行 Python 验算代码");
    expect(card.textContent).not.toContain('{"code":');
  });
});

describe("Learning Lab 4-Layer Academic Formula Typography", () => {
  it("converts plain algebra and raw LaTeX expressions cleanly without leaking backslashes", () => {
    expect(labExprToLatex("sigma / sqrt(n)")).toBe("\\frac{\\sigma}{\\sqrt{n}}");
    expect(labExprToLatex("a * x^2 + b * x")).toBe("a x^{2} + b x");
    expect(labExprToLatex("sin(x)^2 + cos(x)^2")).toBe("\\sin^{2}(x) + \\cos^{2}(x)");
    expect(formatLabLegendForInline(String.raw`f1(x) = \frac{\sin(x)}{x}`)).toBe(
      String.raw`$f_1(x) = \frac{\sin(x)}{x}$`,
    );

    // Textbook trig powers emitted by MathVisualField compile and evaluate accurately
    const compiled = compileSafeMathExprDetailed(String.raw`\sin^{2}(x) + \cos^{2}(x)`);
    expect(compiled.ok).toBe(true);
    if (compiled.ok) {
      expect(compiled.fn({ x: 0.73 })).toBeCloseTo(1, 10);
    }
  });

  it("LabMathFormula renders Layer 1 KaTeX + mhchem + Copy button and falls back cleanly on TikZ", () => {
    const { container, rerender } = render(
      <LabMathFormula tex={String.raw`\int_0^\infty x^2 e^{-x}\,\mathrm{d}x = 2`} display />,
    );
    expect(container.querySelector(".katex")).not.toBeNull();
    expect(container.querySelector(".katex-error")).toBeNull();
    expect(container.querySelector("[data-math-copy]")).not.toBeNull();

    rerender(
      <LabMathFormula
        tex={String.raw`\begin{tikzpicture}\draw (0,0)--(1,1);\end{tikzpicture}`}
        display
      />,
    );
    expect(screen.getByTestId("math-graceful-fallback")).toBeInTheDocument();
  });

  it("wires native LabFormulaInput, localized Chinese Reactive Lab, non-stretched Plot Legend, and KaTeX Symbol Glossary", async () => {
    // 1. Mode A MathLab: explicit curve legend label OUTSIDE .dt-svg-root so 20px swatch never stretches
    const { container: mathContainer } = render(
      <InteractiveMathLab payload={MATH_LAB_PRESETS[0].payload} title="导数与切线交互实验" />,
    );
    expect(mathContainer.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(2);
    expect(mathContainer.querySelector(".katex-error")).toBeNull();
    expect(mathContainer.textContent).toContain("当前曲线");
    expect(mathContainer.textContent).not.toContain("60fps");
    // Ensure legend text is NOT inside `.dt-svg-root`
    const plotRoot = mathContainer.querySelector(".dt-lab-plot-box");
    expect(plotRoot?.classList.contains("dt-svg-root")).toBe(true);

    // 2. MathExprEditor: unified single-box LabFormulaInput with Σ palette & source toggle (no duplicate preview box)
    const { container: editorContainer } = render(
      <MathExprEditor
        payload={{
          view: { x_min: -5, x_max: 5, y_min: -5, y_max: 5 },
          params: [],
          functions: [{ expr: String.raw`\frac{\sin(x)}{x}`, label: String.raw`f1(x) = \frac{\sin(x)}{x}` }],
        }}
        onChange={vi.fn()}
      />,
    );
    expect(editorContainer.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(1);
    expect(editorContainer.querySelector(".katex-error")).toBeNull();
    expect(editorContainer.querySelector('[data-testid="lab-formula-input"]')).not.toBeNull();
    expect(editorContainer.querySelector('[data-lab-formula-palette="true"]')).not.toBeNull();
    expect(editorContainer.querySelector('[data-lab-formula-source-toggle="true"]')).not.toBeNull();

    // 3. Mode B ReactiveNotebookLab: full Simplified Chinese preset & clean formula cards (no stacked duplicate raw input)
    const zhCiPreset = getReactiveLabPresetPayload("ci_sample", true);
    expect(zhCiPreset.title).toContain("抽样分布");
    expect(zhCiPreset.cells[0].title).toContain("标准误");
    const { container: reactiveContainer } = render(
      <ReactiveNotebookLab payload={zhCiPreset} editable />,
    );
    expect(reactiveContainer.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(4);
    expect(reactiveContainer.querySelector(".katex-error")).toBeNull();
    expect(reactiveContainer.textContent).toContain("公式");
    expect(reactiveContainer.textContent).not.toContain("Sampling & 95% Confidence Interval");
    expect(reactiveContainer.querySelector('[data-testid="lab-formula-input"]')).toBeNull();

    // 4. OfflineSympyVerifierCard: two native LabFormulaInput editors + `=?` badge
    const { container: sympyContainer } = render(<OfflineSympyVerifierCard />);
    expect(sympyContainer.querySelectorAll('[data-testid="lab-formula-input"]').length).toBe(2);
    expect(sympyContainer.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(1);
    expect(sympyContainer.querySelector(".katex-error")).toBeNull();

    // 5. ReadingActiveBriefCard: renders cross-page Symbol Glossary (`B_{1}, B_{2}, \cdots` & `$\mu$`) via KaTeX
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async () =>
        new Response(
          JSON.stringify({
            material_id: "prob_book",
            material_title: "概率论与数理统计",
            locator: 25,
            is_offline_fallback: true,
            skeleton: [String.raw`【原文句 1】$P(B \mid A) = \frac{1}{3}$`],
            core_formula_and_boundary: String.raw`$P(B \mid A) = \frac{P(AB)}{P(A)}$`,
            killer_counterexample: "若 $P(A) = 0$ 则条件概率无定义。",
            page_symbols: [
              {
                symbol: String.raw`B_{1}, B_{2}, \cdots`,
                definition: "两两互不相容的事件",
                first_locator: 25,
                kind: "symbol",
              },
              {
                symbol: String.raw`\bar{X}`,
                definition: String.raw`$\mu$ 的无偏估计量`,
                first_locator: 184,
                kind: "symbol",
              },
            ],
            gate_question: {
              check_id: "mc_rb_test",
              blindspot_tag: "条件概率",
              question: String.raw`写出条件概率公式 $P(B \mid A) = $ ____`,
              question_mode: "cloze",
              options: {},
              correct_answer: "P(AB)/P(A)",
              expected_answer: "P(AB)/P(A)",
              explanation: String.raw`定义要求 $P(A) > 0$。`,
            },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      ),
    );
    try {
      render(<ReadingActiveBriefCard materialId="prob_book" locator={25} autoTrigger />);
      const symSection = await screen.findByTestId("reading-brief-symbols");
      expect(symSection.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(3);
      expect(symSection.querySelector(".katex-error")).toBeNull();
      // Clone without hidden KaTeX MathML <annotation> so we verify visible DOM has zero raw TeX
      const visibleClone = symSection.cloneNode(true) as HTMLElement;
      visibleClone.querySelectorAll(".katex-mathml").forEach((el) => el.remove());
      expect(visibleClone.textContent).not.toContain("$");
      expect(visibleClone.textContent).not.toContain("\\");
      expect(visibleClone.textContent).toContain("⋯");
      expect(visibleClone.textContent).toContain("μ");
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("handles MinerU OCR spaced LaTeX, percentage signs, escaped dollars, display envs, and extended MathJax commands in InlineMathText & normalizer", () => {
    // 1. MinerU spaced `\begin { aligned }` + `\mbox {` + `%` percentage sign + `\label`
    const norm = normalizeExtendedLatex(String.raw`\begin { aligned } 50% + \mbox { x } \label{eq:1} \end { aligned }`);
    expect(norm).toContain(String.raw`\begin{aligned}`);
    expect(norm).toContain(String.raw`50\%`);
    expect(norm).toContain(String.raw`\text{`);
    expect(norm).not.toContain(String.raw`\label`);

    // 2. Extended MathJax command `\mqty` is NOT escaped to `\$` by `normalizeMathMarkup`
    const mqty = normalizeMathMarkup(String.raw`Matrix $\mqty(1 & 0 \\ 0 & 1)$ stays math`);
    expect(mqty).toContain(String.raw`$\mqty(1 & 0 \\ 0 & 1)$`);
    expect(mqty).not.toContain(String.raw`\$`);

    // 3. Escaped `\$` inside math stays intact
    const escDollar = normalizeMathMarkup(String.raw`Cost is $x + \$5$ dollars`);
    expect(escDollar).toContain(String.raw`$x + \$5$`);

    // 4. InlineMathText renders loose OCR `$ B _ { 1 } $`, `$50% + x$`, `$\text{a}\\$`, and `\begin{align}` cleanly without katex-error
    const { container } = render(
      <InlineMathText
        text={String.raw`Loose $ B _ { 1 } $ and $50% + x$ and $\text{ok}\\$ and $$\begin{align} a &= b \end{align}$$`}
        inlineDisplayMath
      />,
    );
    expect(container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(4);
    expect(container.querySelector(".katex-error")).toBeNull();
  });
});
