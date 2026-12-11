import React from "react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { initI18n } from "@/i18n/init";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  formatLatexForInline,
  isPureCjkNonFormula,
} from "@/features/whiteboard/lib/exportSvgAsset";
import { FormulaAnatomyCard } from "@/features/whiteboard/charts/FormulaAnatomyCard";

beforeAll(() => {
  initI18n("zh");
});

afterEach(() => {
  cleanup();
});

describe("Track C: Pure-CJK $...$ / $$...$$ Fallback & FormulaAnatomyCard Rendering", () => {
  it("renders pure-CJK $...$ and $$...$$ spans as plain text without '$' or KaTeX errors", () => {
    const pureCjkCases = [
      { input: "$多肽$", expected: "多肽" },
      { input: "$$无核心公式$$", expected: "无核心公式" },
      { input: "（参量 $\\,盐水混合问题$）", expected: "（参量 盐水混合问题）" },
      { input: "$\\,85分$", expected: "85分" },
      { input: "$分$", expected: "分" },
      { input: "$蛋白质$ 与 $加热$", expected: "蛋白质 与 加热" },
    ];

    for (const { input, expected } of pureCjkCases) {
      const { container, unmount } = render(<InlineMathText text={input} />);
      expect(container.querySelectorAll(".katex")).toHaveLength(0);
      expect(container.querySelectorAll(".katex-error")).toHaveLength(0);
      expect(container.textContent).toBe(expected);
      expect(container.textContent).not.toContain("$");
      unmount();
    }
  });

  it("preserves currency ranges, Chinese equations, ASCII math, chemistry, and inline code spans", () => {
    const currency1 = render(<InlineMathText text="Costs $50 to $100 per seat." />);
    expect(currency1.container.querySelectorAll(".katex")).toHaveLength(0);
    expect(currency1.container.textContent).toBe("Costs $50 to $100 per seat.");
    currency1.unmount();

    const currency2 = render(<InlineMathText text="价格是$50到$100之间。" />);
    expect(currency2.container.querySelectorAll(".katex")).toHaveLength(0);
    expect(currency2.container.textContent).toBe("价格是$50到$100之间。");
    currency2.unmount();

    const currency3 = render(<InlineMathText text="区间 $50 到 $100 之间" />);
    expect(currency3.container.querySelectorAll(".katex")).toHaveLength(0);
    expect(currency3.container.textContent).toBe("区间 $50 到 $100 之间");
    currency3.unmount();

    const cjkEq = render(<InlineMathText text="$速度 = 路程/时间$" />);
    expect(cjkEq.container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(1);
    expect(cjkEq.container.querySelectorAll(".katex-error")).toHaveLength(0);
    cjkEq.unmount();

    const poly = render(<InlineMathText text="$x^2+1$" />);
    expect(poly.container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(1);
    expect(poly.container.querySelectorAll(".katex-error")).toHaveLength(0);
    poly.unmount();

    const chem = render(<InlineMathText text="$\\text{O}_2$" />);
    expect(chem.container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(1);
    expect(chem.container.querySelectorAll(".katex-error")).toHaveLength(0);
    chem.unmount();

    const code = render(<InlineMathText text="示例 `echo $多肽$` 与 $多肽$" />);
    expect(code.container.textContent).toBe("示例 `echo $多肽$` 与 多肽");
    code.unmount();
  });

  it("formatLatexForInline skips wrapping pure-CJK terms while preserving real LaTeX", () => {
    expect(isPureCjkNonFormula("多肽")).toBe(true);
    expect(isPureCjkNonFormula("无核心公式")).toBe(true);
    expect(isPureCjkNonFormula("\\frac{精盐质量}{粗盐质量}")).toBe(false);
    expect(isPureCjkNonFormula("速度 = 路程/时间")).toBe(false);

    expect(formatLatexForInline("多肽")).toBe("多肽");
    expect(formatLatexForInline("无核心公式", true)).toBe("无核心公式");
    expect(formatLatexForInline("\\frac{精盐质量}{粗盐质量}", true)).toBe(
      "$$\\frac{精盐质量}{粗盐质量}$$",
    );
  });

  it("FormulaAnatomyCard renders pure-CJK symbols cleanly and real LaTeX fractions via KaTeX", () => {
    const { container: cjkCard, unmount } = render(
      <FormulaAnatomyCard
        spec={{
          kind: "formula_anatomy_card",
          title_zh: "制取氧气实验要点",
          intuition_one_liner_zh: "先查气密性再加热。",
          hero_formula_latex: "无核心公式",
          symbol_breakdowns: [
            {
              symbol_latex: "加热",
              role_label_zh: "操作",
              explanation_zh: "均匀预热后集中加热。",
              semantic_tone: "focal",
            },
            {
              symbol_latex: "气密性",
              role_label_zh: "检验",
              explanation_zh: "手捂试管观察气泡。",
              semantic_tone: "info",
            },
          ],
        }}
      />,
    );
    expect(screen.getByTestId("wb-chart-formula_anatomy_card")).toBeInTheDocument();
    expect(cjkCard.textContent).not.toContain("$");
    expect(cjkCard.textContent).toContain("无核心公式");
    expect(cjkCard.textContent).toContain("加热");
    expect(cjkCard.textContent).toContain("气密性");
    expect(cjkCard.querySelectorAll(".katex-error")).toHaveLength(0);
    unmount();

    const { container: mathCard } = render(
      <FormulaAnatomyCard
        spec={{
          kind: "formula_anatomy_card",
          title_zh: "粗盐提纯产率",
          intuition_one_liner_zh: "精盐质量占粗盐质量百分比。",
          hero_formula_latex: "\\frac{精盐质量}{粗盐质量}",
          symbol_breakdowns: [
            {
              symbol_latex: "精盐质量",
              role_label_zh: "分子",
              explanation_zh: "蒸发结晶所得纯盐质量。",
              semantic_tone: "ok",
            },
          ],
        }}
      />,
    );
    expect(mathCard.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(1);
    expect(mathCard.querySelectorAll(".katex-error")).toHaveLength(0);
    expect(mathCard.textContent).not.toContain("$");
  });
});
