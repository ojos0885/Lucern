import { render, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import QuizBlock from "@/components/quiz/QuizBlock";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import { initI18n } from "@/i18n/init";
import { bufferStreamingInlineMath, protectMathDollarsForRemark } from "@/lib/latex-normalize";
import type { Block } from "@/lib/book-types";

initI18n("zh");

describe("math Markdown rendering", () => {
  const cost = String.raw`Plug $n = 8$ back in: the fixed fee is $\$8$, and the visits cost $5 \times 8 = \$40$, giving $\$48$ exactly.`;
  const formulas = (el: HTMLElement) =>
    Array.from(el.querySelectorAll('.katex annotation[encoding="application/x-tex"]'), (node) => node.textContent);

  it.each(["stream", "saved", "source", "inline"])(
    "keeps escaped amounts in their formulas without turning prose into math (%s)",
    async (mode) => {
      const { container } = render(
        mode === "inline" ? (
          <RichInlineMarkdown content={cost} />
        ) : (
          <MarkdownRenderer content={cost} isStreaming={mode === "stream"} trackSourceLines={mode === "source"} />
        ),
      );
      await waitFor(() => expect(container.querySelector(".katex, .dt-math-error")).not.toBeNull());
      expect(formulas(container)).toEqual(["n = 8", String.raw`\$8`, String.raw`5 \times 8 = \$40`, String.raw`\$48`]);
      expect(container).toHaveTextContent(", and the visits cost");
      expect(container.querySelector(".katex-error, .dt-math-error, .katex-display")).toBeNull();
    },
  );

  it.each([
    String.raw`设条件概率为 $P(B\mid A)=\frac{P(AB)}{P(A)}\tag{5.2}$，其中 $P(A)>0$。`,
    String.raw`> 设条件概率为 $P(B\mid A)=\frac{P(AB)}{P(A)}\tag{5.2}$，其中 $P(A)>0$。`,
    "| 定义 |\n| --- |\n| " + String.raw`$P(B\mid A)=\frac{P(AB)}{P(A)}\tag{5.2}$` + " |",
  ])("renders a tagged formula without losing its source or surrounding prose: %s", async (content) => {
    const { container } = render(<MarkdownRenderer content={content} variant="prose" />);
    await waitFor(() => expect(container.querySelector(".katex-display .tag")).not.toBeNull(), { timeout: 5000 });
    expect(container.querySelector(".katex-error")).toBeNull();
    expect(container.querySelector(".katex-display")).toHaveAttribute(
      "data-tex", String.raw`P(B\mid A)=\frac{P(AB)}{P(A)}\tag{5.2}`,
    );
    expect(container.querySelector(".tag")).toHaveTextContent("5.2");
    if (content.includes("其中")) expect(container).toHaveTextContent("其中");
  });

  it("buffers the unfinished charge across chunk boundaries and restores the original TeX", async () => {
    const start = "Visit $n = 8$. Charges: ";
    const amount = String.raw`$5 \times 8 = \$40$`;
    const { container, rerender } = render(<MarkdownRenderer content={start} isStreaming />);
    await waitFor(() => expect(formulas(container)).toEqual(["n = 8"]));
    for (const price of [amount, String.raw`$\$8$`]) {
      const from = price.includes("times") ? price.indexOf("times") + 5 : 3;
      for (let i = from; i < price.length; ++i) {
        rerender(<MarkdownRenderer content={start + price.slice(0, i)} isStreaming />);
        expect(container).toHaveTextContent("Charges:");
        expect(container.querySelector(".katex-error, .dt-math-error")).toBeNull();
        expect(formulas(container)).toEqual(["n = 8"]);
        expect(container).not.toHaveTextContent(String.raw`\times`);
      }
      rerender(<MarkdownRenderer content={start + price} isStreaming />);
      expect(formulas(container)).toEqual(["n = 8", price.slice(1, -1)]);
    }
  });

  it("keeps adjacent prose, prices, normal code and display math separate from charge formulas", async () => {
    const content = [
      String.raw`Price: $5 and $10. Exact: $\$4 + \$6 = \$10$. Symbol: $\$$.`,
      "", "$$", String.raw`x=\$3`, "$$", "",
      "~~~text", String.raw`$\$99$`, "~~~",
    ].join("\n");
    const { container } = render(<MarkdownRenderer content={content} />);
    await waitFor(() => expect(formulas(container)).toHaveLength(3));
    expect(formulas(container)).toEqual([String.raw`\$4 + \$6 = \$10`, String.raw`\$`, String.raw`x=\$3`]);
    expect(container).toHaveTextContent("Price: $5 and $10.");
    expect(container).toHaveTextContent(String.raw`$\$99$`);
    expect(container.querySelectorAll(".katex-display")).toHaveLength(1);
    expect(container.querySelector(".katex-error, .dt-math-error")).toBeNull();
  });

  it("does not touch prices, examples or a second render pass", () => {
    for (const sample of [
      String.raw`Prices: \$5 and \$10. Shipping: $4`,
      String.raw`The entry is $5 with a \$2 fee.`,
      String.raw`这是 $100，不含运费 \$10。`,
      "`$\\$12$`", "~~~example\n$5 \\times 8 = \\$4",
      String.raw`x: $a=2$; y: $$b=\$2$$`,
    ]) {
      expect(protectMathDollarsForRemark(sample)).toEqual(sample);
      expect(bufferStreamingInlineMath(sample)).toEqual(sample);
    }
    const safe = protectMathDollarsForRemark(cost);
    expect(protectMathDollarsForRemark(safe)).toEqual(safe);
  });

  it("retains the visible fallback for a genuinely invalid tagged formula", async () => {
    const { container } = render(<MarkdownRenderer content={String.raw`$\frac{1}{\tag{5.2}$`} />);
    await waitFor(() => expect(container.querySelector(".dt-math-error")).not.toBeNull());
    expect(container).toHaveTextContent(String.raw`\frac{1}{\tag{5.2}`);
  });

  it("keeps the latest text and its source link when the simple renderer loads", async () => {
    const { container, rerender, findByRole } = render(
      <MarkdownRenderer content="正在整理教材内容" variant="prose" />,
    );
    rerender(<MarkdownRenderer content="**标准化**，参见[第 58 页](#page-58)。" variant="prose" />);
    expect(container).toHaveTextContent("标准化");
    expect(container).not.toHaveTextContent("正在整理教材内容");
    const link = await findByRole("link", { name: "第 58 页" }, { timeout: 5000 });
    expect(link).toHaveAttribute("href", "#page-58");
    expect(container.querySelector("strong")).toHaveTextContent("标准化");
  });

  it("renders the plain inline formulas from the reported chat response with KaTeX", async () => {
    const { container } = render(
      <MarkdownRenderer
        content="假设有一个函数 $f(x)$，在 $x=2$ 这个点上，函数值趋近 $5$。"
        variant="prose"
      />,
    );

    await waitFor(() => {
      expect(container.querySelectorAll(".katex")).toHaveLength(3);
    });
    expect(container).not.toHaveTextContent("$f(x)$");
    expect(container).not.toHaveTextContent("$x=2$");
  });

  it("renders the formulas a model wrote without $ delimiters", async () => {
    const { container } = render(
      <MarkdownRenderer
        content={"反演律 \\overline{A+B}=\\bar{A}\\bar{B} 必须熟练。"}
        variant="prose"
      />,
    );

    await waitFor(() => {
      expect(container.querySelectorAll(".katex")).toHaveLength(1);
    });
    // KaTeX keeps the source in a MathML <annotation>, so assert on what the
    // reader actually sees rather than on the element's text content.
    expect(container.querySelector(".katex-html")?.textContent).not.toContain(
      "\\overline",
    );
  });

  it("renders a formula the model put in a code span", async () => {
    const { container } = render(
      <MarkdownRenderer
        content={"反演律 `\\overline{A+B}=\\bar{A}\\bar{B}` 必须熟练。"}
        variant="prose"
      />,
    );

    await waitFor(() => {
      expect(container.querySelectorAll(".katex")).toHaveLength(1);
    });
    expect(container.querySelector("code")).toBeNull();
  });

  it("keeps prices as prices in a message that also renders maths", async () => {
    const { container } = render(
      <MarkdownRenderer
        content={"设 $x=1$。门票 $5 和 $10，共 $15。"}
        variant="prose"
      />,
    );

    await waitFor(() => {
      expect(container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(
        1,
      );
    });
    expect(container).toHaveTextContent("门票 $5 和 $10，共 $15。");
  });

  it("renders generated quiz stems and option formulas with KaTeX", async () => {
    const block: Block = {
      id: "math-quiz",
      type: "quiz",
      status: "ready",
      title: "",
      params: {},
      payload: {
        questions: [
          {
            question_id: "q1",
            question: "若 $f(x)=x^2$，则 $f(2)$ 等于多少？",
            question_type: "multiple_choice",
            options: { A: "$2$", B: "$4$" },
            correct_answer: "B",
            explanation: "代入可得 $f(2)=2^2=4$。",
          },
        ],
      },
      source_anchors: [],
      metadata: {},
      error: "",
      created_at: 0,
      updated_at: 0,
    };

    const { container } = render(<QuizBlock block={block} />);

    await waitFor(() => {
      expect(container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(
        4,
      );
    });
    expect(container).not.toHaveTextContent("$f(x)=x^2$");
    expect(container).not.toHaveTextContent("$4$");
  });
});
