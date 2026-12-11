import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import MemoizedMarkdown, { markdownBlocks } from "@/components/common/MemoizedMarkdown";

const options = { remarkPlugins: [remarkGfm, remarkMath], rehypePlugins: [rehypeKatex] };
const samples = [
  "## 条件概率\n\n设 $P(B)>0$，则 $P(A\\mid B)=\\frac{P(AB)}{P(B)}$。\n\n继续下一步。",
  "推导\n\n$$\n\\begin{aligned}P(A)&=P(AB)+P(A\\bar B)\\\\&=1\\end{aligned}\n\n$$\n\n结论。",
  "1. 第一项\n\n   条件保持在同一列表内。\n   - 嵌套项 $x^2$\n2. 第二项\n\n段落。",
  "| 取值 | 概率 |\n| --- | --- |\n| 0 | $1/2$ |\n| 1 | $1/2$ |\n\n[原文第 58 页](#page-58)",
  "```python\nprint('a')\n\nprint('b')\n```\n\n尾段",
  "尚未关闭\n\n```python\nprint('a')\n\n更多文本",
  "参见 [公式][ref]。\n\n[ref]: https://example.test/source\n\n结论。",
  "<details>\n<summary>原文</summary>\n\n正文\n\n</details>",
  "[不安全](javascript:alert%281%29)\n\n![图](https://example.test/image.png)",
  "前言\n\n标题\n---\n\n> 引文\n>\n> 第二段",
];
describe("memoized markdown compatibility", () => {
  for (const [index, source] of samples.entries()) {
    it(`preserves the existing renderer output for fixture ${index + 1}`, () => {
      const original = render(<ReactMarkdown {...options}>{source}</ReactMarkdown>);
      const optimized = render(<MemoizedMarkdown {...options}>{source}</MemoizedMarkdown>);
      // ReactMarkdown inserts inter-block whitespace. Only ignore separators
      // between element tags, never whitespace inside code or rendered text.
      const canonical = (html: string) => html.replace(/>\n+</g, "><");
      expect(canonical(optimized.container.innerHTML)).toBe(canonical(original.container.innerHTML));
    });
  }
  it("leaves prior formulas and selection nodes mounted while the tail grows", () => {
    const { container, rerender } = render(<MemoizedMarkdown {...options}>{"已知 $P(A)=1$。\n\n继续"}</MemoizedMarkdown>);
    const formula = container.querySelector(".katex");
    const first = container.querySelector("p");
    rerender(<MemoizedMarkdown {...options}>{"已知 $P(A)=1$。\n\n继续推导 $P(B)=1$。"}</MemoizedMarkdown>);
    expect(container.querySelector(".katex")).toBe(formula);
    expect(container.querySelector("p")).toBe(first);
    expect(container.querySelectorAll(".katex")).toHaveLength(2);
  });
  it("keeps source offsets and document-scoped definitions on the full path", () => {
    const source = "第一段\n\n第二段";
    expect(markdownBlocks(source, true)).toEqual([source]);
    expect(markdownBlocks(samples[6])).toEqual([samples[6]]);
    expect(markdownBlocks(samples[7])).toEqual([samples[7]]);
    expect(markdownBlocks(samples[1])).toHaveLength(3);
  });
});
