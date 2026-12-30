import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, render, waitFor } from "@testing-library/react";
import katex from "katex";
import ts from "typescript";
import { afterEach, describe, expect, it } from "vitest";

import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import RichMarkdownRenderer from "@/components/common/RichMarkdownRenderer";
import { initI18n } from "@/i18n/init";
import { hasMarkdownMath, processMarkdownContent } from "@/lib/latex";
import {
  bufferStreamingInlineMath,
  normalizeMathMarkup,
  protectMathDollarsForRemark,
} from "@/lib/latex-normalize";
import {
  normalizeMarkdownForDisplay,
  stabilizeStreamingMarkdown,
  STREAMING_MATH_PLACEHOLDER,
} from "@/lib/markdown-display";

initI18n("en");
afterEach(cleanup);

// Verify the real TeX annotations. A broken delimiter can silently turn prose
// into math without ever producing a KaTeX error element.
const renderers = {
  "components/common/RichInlineMarkdown.tsx": (text: string) => <RichInlineMarkdown content={text} />,
  "components/common/RichMarkdownRenderer.tsx": (text: string) => (
    <RichMarkdownRenderer content={text} enableMath />
  ),
};

describe("compact and JSON-decoded formulas", () => {
  it("keeps the sign, product and nested scripts in a single KaTeX expression", () => {
    const wrappers = ["#", "计算 #。", "$#$", "\\(#\\)", "$$#$$"];
    const failures: string[] = [];
    for (const sign of ["", "-", "−"]) {
      for (const first of ["\\frac12", "tfrac12", "dfrac13", "\frac12", "\tfrac13"]) {
        for (const op of ["×", "\\times", "\times", "\\cdot"]) {
          for (const last of ["\\sqrt2", "sqrt2", "\\tfrac34", "x_{i_j}^{k+1}"]) {
            for (const wrapper of wrappers) {
              const source = wrapper.replace("#", sign + first + op + last);
              const result = normalizeMathMarkup(source);
              const expressions = [...result.matchAll(/(\${1,2})([^$\n]+)\1/g)];
              const body = expressions[0]?.[2].trim() ?? "";
              const product = op === "\times" ? "\\times" : op;
              if (
                expressions.length !== 1 ||
                !body.startsWith(sign + "\\") ||
                !body.includes(product) ||
                !body.endsWith(last.startsWith("x") ? last : last.includes("sqrt") ? "\\sqrt{2}" : "\\tfrac{3}{4}") ||
                processMarkdownContent(source).replaceAll("\n", "") !== result ||
                !hasMarkdownMath(source) ||
                normalizeMathMarkup(result) !== result
              ) {
                failures.push(source + " → " + result);
              } else {
                katex.renderToString(body, { throwOnError: true, strict: "error" });
              }
            }
          }
        }
      }
    }
    expect(failures.slice(0, 5)).toEqual([]);
  });

  it.each([
    ["$\\\\frac12$", "$\\frac{1}{2}$"],
    ["$\\\\sqrt2$", "$\\sqrt{2}$"],
    ["$-tfrac12 + dfrac13 - sqrt2$", "$-\\tfrac{1}{2} + \\dfrac{1}{3} - \\sqrt{2}$"],
    ["$\\left(x\right) = \boxed{\frac12}$", "$\\left(x\\right) = \\boxed{\\frac{1}{2}}$"],
    ["$\\frac1{2}\\times\\sqrt[3]8$", "$\\frac{1}{2}\\times\\sqrt[3]{8}$"],
    ["$\\dfrac{x}2 x_{i_j}^{n^{k+1}}$", "$\\dfrac{x}{2} x_{i_j}^{n^{k+1}}$"],
  ])("recovers the exact operands and delimiters in %s on the first pass", (source, expected) => {
    expect(normalizeMathMarkup(source)).toBe(expected);
    expect(normalizeMathMarkup(expected)).toBe(expected);
  });

  it("routes recovered commands to KaTeX without routing prices, paths or identifiers", () => {
    for (const source of ["dfrac13", "tfrac12", "sqrt2", "\frac12", "\theta", "\beta"]) {
      expect(hasMarkdownMath(source)).toBe(true);
    }
    for (const source of ["Price $100 and $200", "tfrac12px", "fractional", "https://example.org/dfrac13", "C:\\Users\\dfrac13\\data"]) {
      expect(hasMarkdownMath(source)).toBe(false);
    }
  });

  it.each(Object.entries(renderers))("renders compact signs and decoded commands in %s", async (_, view) => {
    const text = "支付 \\$100，计算 -dfrac13×sqrt2。然后 $\\left(\beta + \theta\right) \rightarrow \frac12$。";
    const { container } = render(view(text));
    await waitFor(() =>
      expect(
        Array.from(container.querySelectorAll('.katex annotation[encoding="application/x-tex"]'), (el) => el.textContent),
      ).toEqual(["-\\dfrac{1}{3}×\\sqrt{2}", "\\left(\\beta + \\theta\\right) \\rightarrow \\frac{1}{2}"]),
    );
    expect(container).toHaveTextContent("支付 $100");
    expect(container.querySelector(".katex-error, .dt-math-error")).toBeNull();
  });

  it.each([
    "fractional subtraction sqrtless tfrac12px dfrac13file misfrac12",
    "column\timesheet\tfracUnits\r\nnext row",
    "https://example.org/dfrac13",
    "C:\\Users\\dfrac13\\data",
    "Price \\$100 or \\$200.",
    "~~~tex\ndfrac13 \\frac12 \\sqrt2\n~~~",
    "$\\text{literal dfrac13} + \\cdots$",
    "$x_{i_{j}}^{m^{n+1}}\\times\\frac{a_{i}}{b^{j}}$",
  ])("leaves unrelated text and complete formulas alone for %s", (source) => {
    expect(normalizeMathMarkup(source)).toBe(source);
    expect(processMarkdownContent(source)).toBe(source);
  });
});

describe("currency in math-enabled Markdown", () => {
  it("covers each production entry point that loads remark-math", () => {
    const files: string[] = [];
    function visit(dir: string) {
      for (const item of readdirSync(dir, { withFileTypes: true })) {
        const file = join(dir, item.name);
        if (item.isDirectory()) {
          visit(file);
        } else if (item.isFile() && /\.[cm]?[jt]sx?$/.test(item.name)) {
          const source = readFileSync(file, "utf8");
          if (!source.includes("remark-math")) continue;
          const imports = ts.preProcessFile(source, true, true).importedFiles;
          if (imports.some((entry) => entry.fileName === "remark-math")) files.push(file.replaceAll("\\", "/"));
        }
      }
    }

    for (const root of ["app", "components", "context", "features", "hooks", "i18n", "lib", "shared"]) visit(root);
    expect(files.sort()).toEqual(Object.keys(renderers).sort());
  });

  it.each(Object.entries(renderers))("keeps the price, explanation and change distinct in %s", async (_, view) => {
    const text = "You paid $\\$12$ for a $\\$9$ ticket, so your change is $12 - 9 = \\$3$.";
    const { container } = render(view(text));
    const formulas = () =>
      Array.from(container.querySelectorAll('.katex annotation[encoding="application/x-tex"]'), (el) => el.textContent);
    await waitFor(() => expect(formulas()).toEqual(["\\$12", "\\$9", "12 - 9 = \\$3"]));
    expect(container).toHaveTextContent("ticket, so your change is");
    expect(container.querySelector(".katex-error, .dt-math-error")).toBeNull();
  });
});


describe("a price before a real inline formula", () => {
  const rows: Array<[string, string]> = [
    ["花了 $100，求 ", "x"],
    ["Budget $100 and ", "x"],
    ["Ticket $5, now solve ", "x"],
    ["单价$100，比较", "x^2"],
    ["Cost $100. x=", "x"],
    ["$5/件. x=", "y"],
    ["$5/件，比较", "x"],
    ["Cost $5 USD, x=", "x"],
    ["Price $5 + $10. x=", "-\\frac12"],
    ["$7.50 – $12.50. x=", "x_1"],
    ["$1,000.50, x:", "x"],
    ["$5-$10 = ", "-5"],
    ["$5/$10 = ", "\\frac12"],
    ["$5>", "x"],
    ["单价 $100，减 $50.00=", "p"],
  ];

  it.each(rows)("keeps the entire equation after %s", (prefix, expression) => {
    const source = prefix + "$" + expression + "$";
    const body = expression.replace("\\frac12", "\\frac{1}{2}");
    const expected = prefix.replaceAll("$", "\\$") + "$" + body + "$";
    expect(hasMarkdownMath(source)).toBe(true);
    expect(normalizeMathMarkup(source)).toBe(expected);
    expect(normalizeMathMarkup(expected)).toBe(expected);
    expect(processMarkdownContent(source)).toBe(expected);
    expect(normalizeMathMarkup(source, { inline: "…", display: "…" })).toBe(prefix + "…");
  });

  it.each(Object.entries(renderers))("keeps every price outside KaTeX in %s", async (_, view) => {
    const text = rows.map(([prefix, expression]) => prefix + "$" + expression + "$").join("\n\n");
    const { container } = render(view(text));
    const tex = () => Array.from(container.querySelectorAll(".katex annotation"), (node) => node.textContent);
    await waitFor(() => expect(tex()).toEqual(rows.map(([, expr]) => expr.replace("\\frac12", "\\frac{1}{2}"))));
    for (const [prefix] of rows) expect(container.textContent).toContain(prefix);
    expect(container.querySelector(".katex-error, .dt-math-error")).toBeNull();
  });

  it("distinguishes explicit numeric formulas from plain amounts", () => {
    for (const source of ["$100 + $3 = $103.", "Price $50 to $100", "$5 USD, $7 USD or $10 USD"]) {
      expect(hasMarkdownMath(source)).toBe(false);
    }
    for (const source of ["$1/2$", "$0.1x^2=2$", "$5.0, x=2$", "$1,2,3$", "$5 \\times 4 = \\$20$"]) {
      expect(hasMarkdownMath(source)).toBe(true);
      expect(normalizeMathMarkup(source)).toBe(source);
    }
  });

  it.each([["5", "10"], ["100", "200"], ["9.99", "200"], ["1,100.50", "200"]])(
    "protects ranges between %s and %s with either dollar escaped",
    (low, high) => {
      const failures: string[] = [];
      for (const [left, right] of [["$", "$"], ["\\$", "$"], ["$", "\\$"], ["\\$", "\\$"]]) {
        for (const op of ["-", "–", "/", "+", "至", " or ", " + "]) {
          for (const end of ["，另算 ", "；计算", "; then "]) {
            const prefix = "预算 " + left + low + op + right + high + end;
            const source = prefix + "-dfrac13×sqrt2。";
            const expected = "预算 \\$" + low + op + "\\$" + high + end + "$-\\dfrac{1}{3}×\\sqrt{2}$。";
            const actual = normalizeMathMarkup(source);
            if (
              !hasMarkdownMath(source) ||
              actual !== expected ||
              normalizeMathMarkup(actual) !== expected ||
              processMarkdownContent(source) !== expected
            ) {
              failures.push(source + " → " + actual);
            }
          }
        }
      }
      expect(failures.slice(0, 5)).toEqual([]);
    },
  );
});


describe("streaming formula boundaries", () => {
  const expressions = [
    "x^{n+1}",
    "x_{i_j}^{k+1}",
    "-\\frac12\\times\\sqrt2",
    "\\$100",
    "\\frac{x_{i}}{\\sqrt[3]{1+x}}",
    "dfrac13×sqrt2",
    "tfrac12",
    "\\sqrt[3]{x}",
    "2+3",
    "x<2",
    "x>y",
    "sin(x)",
    "x!",
    "πr^2",
    "x−y",
    "a×b",
    "x²",
    "x\\cdot y",
    "\\begin{aligned}x+1&=2\\\\y&=0\\end{aligned}",
    "2+\\frac{1}{3}",
    "2/3",
    "2*\\frac12",
    "f'(x)",
    "α^2",
    "(x+1)",
    "\\text{cost \\$100}",
    "1.2x - y^2",
    "x = \\sqrt{y}",
    "-\frac12\times\\sqrt2",
  ];
  it.each([
    "",
    "已知 $y$，再算 ",
    "Cost $100. x=",
    "示例 `a$b`。再算 ",
    "~~~\na $x\n~~~\n",
    "前面是 $$\nx+y\n$$\n",
    "价格 $100-$200，另算 ",
    "已知 $a$，示例 `x$y`，代入 ",
  ])("never reopens the prior line or renders partial TeX after %s", (before) => {
    const failures: string[] = [];
    const live = (text: string) => processMarkdownContent(text, { isStreaming: true });
    const prefix = live(before).replaceAll("\n", "").trim();
    for (const [open, close] of [
      ["$", "$"],
      ["$$", "$$"],
      ["\\(", "\\)"],
      ["\\[", "\\]"],
    ]) {
      for (const body of expressions) {
        const expression = open + body + close;
        for (let end = 2; end < expression.length; end++) {
          const partial = expression.slice(0, end);
          const source = before + partial;
          const normalized = normalizeMathMarkup(source);
          const rendered = live(source).replaceAll("\n", "").trimEnd();
          const amount = /^\$\d+(?:\.\d*)?$/.test(partial);
          if (
            normalizeMathMarkup(normalized) !== normalized ||
            (amount
              ? !rendered.endsWith(partial)
              : !rendered.endsWith("…") || rendered.slice(0, -1).trim() !== prefix)
          ) {
            failures.push(JSON.stringify({ source, normalized, rendered }));
          }
        }
      }
    }
    expect(failures.slice(0, 3)).toEqual([]);
  });

  it("renders only completed equations while replacing a live partial formula", async () => {
    const prefix = "已知 $z=1$。价格 \\$100，再算 ";
    const formula = "$-\\frac12\\times\\sqrt2$";
    const { container, rerender } = render(
      <RichMarkdownRenderer content={prefix} isStreaming enableMath />,
    );
    const tex = () =>
      [...container.querySelectorAll(".katex annotation")].map((node) => node.textContent);
    await waitFor(() => expect(tex()).toEqual(["z=1"]));
    for (let i = 2; i < formula.length; i++) {
      rerender(<RichMarkdownRenderer content={prefix + formula.slice(0, i)} isStreaming enableMath />);
      expect(tex()).toEqual(["z=1"]);
      expect(container).toHaveTextContent("价格 $100");
      expect(container).not.toHaveTextContent("\\frac");
      expect(container.querySelector(".katex-error, .dt-math-error")).toBeNull();
    }
    rerender(<RichMarkdownRenderer content={prefix + formula} isStreaming enableMath />);
    expect(tex()).toEqual(["z=1", "-\\frac{1}{2}\\times\\sqrt{2}"]);
  });

  it.each(["$x^", "$\\frac1", "$\\$100", "$dfrac1", "$2+3", "$-\\sqrt2", "\\(x_{i}", "\\[\\frac12"])(
    "masks only a live tail %s in the loading preview",
    (partial) => {
      expect(hasMarkdownMath(partial)).toBe(true);
      const source = "总计 $100，先看 $z=1$。再算 " + partial;
      expect(normalizeMathMarkup(source, { inline: "…", display: "…" })).toBe(
        "总计 $100，先看 …。再算 …",
      );
    },
  );

  it.each([
    ["$ \\frac12$", "$\\frac{1}{2}$"],
    ["$\\frac12 $", "$\\frac{1}{2}$"],
    ["$ -\\sqrt2 $", "$-\\sqrt{2}$"],
    ["$ dfrac13 $", "$\\dfrac{1}{3}$"],
    ["$ x=2 $", "$x=2$"],
  ])("holds %s until the closing dollar, even with padding", (raw, expected) => {
    const source = "算 " + raw;
    const partial = source.slice(0, -1);
    expect(normalizeMathMarkup(normalizeMathMarkup(partial))).toBe(normalizeMathMarkup(partial));
    expect(processMarkdownContent(partial, { isStreaming: true })).toBe("算 …");
    expect(processMarkdownContent(source, { isStreaming: true })).toBe("算 " + expected);
    expect(normalizeMathMarkup(source)).toBe("算 " + expected);
  });

  it("does not buffer plain prices, escaped dollars or unfinished code fences", () => {
    for (const text of [
      "Cost $100",
      "Shipping $3.50",
      "Ticket $-30",
      "Paid $10+shipping",
      "费用 $50+税费",
      "$5/件",
      "$10/year",
      "Cost $10-20 per user",
      "价格为 $5 × 2 元",
      "Use $HOME",
      "Set $max price",
      "Median $48k per year",
      "Use ${HOME} here",
      "Use $fractional",
      "$100-\\$200",
      "Pay \\$12",
      "Use $PATH",
      "~~~md\n$-\\frac1",
      "`$\\frac1`",
    ]) {
      if (!text.includes("\\frac")) expect(hasMarkdownMath(text)).toBe(false);
      expect(bufferStreamingInlineMath(text)).toBe(text);
      // micromark also consumes an escaped dollar as a closer.
      const expected = text === "$100-\\$200" ? "\\$100-\\$200" : text;
      expect(processMarkdownContent(text, { isStreaming: true })).toBe(expected);
    }
  });
});


describe("adjacent inline math and display fences", () => {
  it("protects the second formula from citation links and empty HTML cleanup", () => {
    for (const formula of ["$x$$x_{i} = [12, 15]$", "$x$$\\text{<details></details>}$"]) {
      const result = normalizeMarkdownForDisplay("参见 [3]，代入 " + formula + "。");
      expect(result).toContain("[3](#references");
      expect(result).toContain(formula);
      expect(normalizeMarkdownForDisplay(result)).toBe(result);
    }
  });

  it.each(["", "求 ", "前面是 $x$$y$，再算 ", "示例 `$$`，求 "])(
    "does not escape the closing fence after %s",
    (prefix) => {
      for (const end of ["。", "，求值。", ", then evaluate.", "!"]) {
        const source = prefix + "$$\nx^2+1\n$$" + end;
        expect(normalizeMathMarkup(source)).toBe(source);
      }
    },
  );

  it.each(Object.entries(renderers))("preserves every formula in %s", async (_, view) => {
    const source = [
      "代入 $x$$y$$z$，再算 $2\\times x$$-\\frac12$$\\sqrt2$。",
      "价格$100，再算$\\$5$$\\$10$$x_1$。",
      "例 `$x$$y$`，然后 $u$$v$$w$$z$。",
    ].join("\n\n");
    const { container } = render(view(source));
    const expected = [
      "x",
      "y",
      "z",
      "2\\times x",
      "-\\frac{1}{2}",
      "\\sqrt{2}",
      "\\$5",
      "\\$10",
      "x_1",
      "u",
      "v",
      "w",
      "z",
    ];
    await waitFor(() =>
      expect(
        Array.from(container.querySelectorAll(".katex annotation"), (node) => node.textContent),
      ).toEqual(expected),
    );
    expect(container).toHaveTextContent("价格$100");
    expect(container.querySelector("code")).toHaveTextContent("$x$$y$");
    expect(container.querySelector(".katex-error, .dt-math-error, .katex-display")).toBeNull();
  });

  it.each([
    "示例 `$$`，求",
    "示例 ``a$``，再算",
    "~~~md\n$$x$$\n~~~\n",
    "成本 $100，计算",
    "另付$10+运费，算",
    "$100:",
    "预算 $50-$100，另算",
  ])("distinguishes touching dollars and display math after %s", async (prefix) => {
    const source = prefix + "$2\\times x$$\\frac12$$e^x$，求$$\nx^2+1\n$$，取正值。";
    expect(stabilizeStreamingMarkdown(source)).toBe(source);
    const math = normalizeMathMarkup(source);
    expect(normalizeMathMarkup(math)).toBe(math);
    const text = processMarkdownContent(source, { isStreaming: true });
    expect(processMarkdownContent(text, { isStreaming: true })).toBe(text);
    expect(text).not.toContain("\u200B");
    const safe = protectMathDollarsForRemark(text);
    expect(protectMathDollarsForRemark(safe)).toBe(safe);
    const { container } = render(<RichMarkdownRenderer content={source} isStreaming enableMath />);
    await waitFor(() =>
      expect(Array.from(container.querySelectorAll(".katex annotation"), (n) => n.textContent)).toEqual(
        ["2\\times x", "\\frac{1}{2}", "e^x", "x^2+1"],
      ),
    );
    expect(container.querySelectorAll(".katex-display")).toHaveLength(1);
    expect(container).toHaveTextContent("取正值。");
    expect(container.querySelector(".katex-error, .dt-math-error")).toBeNull();
  });

  it.each(["`$$`", "``x$y``", "~~~\n$$\n~~~"])(
    "keeps the code %s out of later display formulas",
    (code) => {
      const source = code + "\n$x$$e^x$\n$$\nx^2\n$$";
      expect(normalizeMathMarkup(source)).toBe(source);
      expect(stabilizeStreamingMarkdown(source)).toBe(source);
      expect(processMarkdownContent(source, { isStreaming: true })).toBe(source);
    },
  );
});


describe("literal prices around an escaped or soft-line dollar", () => {
  const rows = [
    ["$100-\\$200", "$100-$200"],
    ["$10 + \\$20", "$10 + $20"],
    ["$5 with a \\$2 fee.", "$5 with a $2 fee."],
    ["$1,200.50 → \\$2,450", "$1,200.50 → $2,450"],
    ["\\$5 / $10 + \\$1", "$5 / $10 + $1"],
    ["$5\n\\$10", "$5 $10"],
    ["$5\n$10", "$5 $10"],
    ["$5 at `$x`", "$5 at $x"],
    ["Use $HOME, pay \\$8", "Use $HOME, pay $8"],
  ];
  it.each(Object.entries(renderers))("does not pass a price to KaTeX in %s", async (_, view) => {
    const text = rows.map(([source]) => source + "\n$x^2$").join("\n\n");
    const { container } = render(view(text));
    const tex = () => Array.from(container.querySelectorAll(".katex annotation"), (n) => n.textContent);
    await waitFor(() => expect(tex()).toEqual(rows.map(() => "x^2")));
    for (const [, expected] of rows) expect(container).toHaveTextContent(expected);
    expect(container.querySelector(".katex-error, .dt-math-error")).toBeNull();
  });
  it.each([
    "$10 ",
    "$1,200.50 ",
    "$-30 ",
    "$+20 ",
    "$10→",
    "$100⇒",
    "$100-\\$200 ",
    "$10 and \\$22.50 ",
  ])("recognizes a whole formula after %s", (prefix) => {
    const price = prefix.replace(/(?<!\\)\$/g, "\\$");
    for (const [formula, expected] of [
      ["$x$", "$x$"],
      ["$ x $", "$x$"],
      ["$-\\frac12$", "$-\\frac{1}{2}$"],
      ["$\\$5$", "$\\$5$"],
    ]) {
      const text = prefix + formula;
      const actual = normalizeMathMarkup(text);
      expect(actual).toBe(price + expected);
      expect(normalizeMathMarkup(actual)).toBe(actual);
      expect(processMarkdownContent(text, { isStreaming: true })).toBe(actual);
    }
  });
  it.each(["$10 ", "$-30 ", "$10 - \\$20 ", "$100 + $10 ", "$5.25\n"])(
    "keeps the price visible while a formula starts after %s",
    (prefix) => {
      for (const partial of ["$x", "$x_1", "$\\frac1", "$-\\frac12", "$ 2+3"]) {
        const source = prefix + partial;
        const shown = processMarkdownContent(source, { isStreaming: true });
        expect(shown.replaceAll("\\$", "$")).toBe(prefix.replaceAll("\\$", "$") + "…");
        expect(normalizeMathMarkup(source, { inline: "…", display: "…" })).toBe(prefix + "…");
      }
    },
  );

  it.each(["$$x^2$$", "$$\nx^2\n$$", "\\(x^2\\)", "\\[x^2\\]"])(
    "keeps an amount in front of %s in both live and loading previews",
    (math) => {
      const source = "$10 " + math;
      const normalized = normalizeMathMarkup(source);
      expect(normalized).toContain("\\$10 ");
      expect(normalized).toContain("x^2");
      expect(normalizeMathMarkup(normalized)).toBe(normalized);
      const live = processMarkdownContent(source, { isStreaming: true });
      expect(live).toContain("\\$10");
      expect(live).toContain("x^2");
      const preview = normalizeMathMarkup(source, { inline: "…", display: "…" });
      expect(preview.replaceAll("\n", "").trim()).toBe("$10 …");
    },
  );

  it.each(["$10 $", "$5-\\$10$", "$5 × \\$2 = \\$10$"])("keeps explicit math %s", (source) => {
    const expected = source.replace(" $", "$");
    expect(normalizeMathMarkup(source)).toBe(expected);
    expect(processMarkdownContent(source, { isStreaming: true })).toBe(expected);
  });
});


it.each([
  "$5 \\times 8 = \\$40$",
  "$5×8=\\$40$",
  "$2\\cdot 3=\\$6$",
  "$2+3=\\$5$",
  "$5 / 2 = \\$2.5$",
  "$-2+3=\\$1$",
  "$5 - 2 = \\$3$",
  "$0.5\\times8=\\$4$",
])("keeps the charge formula %s buffered when its price token arrives", (expr) => {
  const prefix = "Fee $n=8$. Cost ";
  for (let i = expr.indexOf("=") + 1; i < expr.length; i++) {
    const partial = prefix + expr.slice(0, i);
    expect(processMarkdownContent(partial, { isStreaming: true })).toBe(prefix + "…");
    expect(normalizeMathMarkup(partial, { inline: "…", display: "…" })).toBe("Fee …. Cost …");
  }
  expect(processMarkdownContent(prefix + expr, { isStreaming: true })).toBe(prefix + expr);
});

describe("display math in a live response", () => {
  const pending = [
    "\\frac1",
    "\\tfrac{1}",
    "\\dfrac{x_i}",
    "\\sqrt",
    "\\sqrt[3]",
    "\\fra",
    "\\binom{n}",
    "\\left(x+1",
    "\\left(x\\right",
    "\\right)",
    "\\begin{cases}x&y\\end{matrix}",
    "\\begin{aligned}a&=1\\\\\nb&=2",
    "x=\\frac{1}{2} +",
    "a=\\frac{1}{2}\\times",
    "\\frac{1}{2}\n$",
    "x_{i}^",
    "\\textcolor{red}",
    "\\sqrt[3]{\\frac1}",
    "tfrac1",
    "x_i_j",
    "x_i^{}",
    "x^{n+1}_{j^2}^2",
    "\\frac{1}\\sqrt{2}",
    "\\begin{notmath}x\\end{notmath}",
  ];
  it.each(["$$", "\\["])("does not close %s over a missing operand or a mismatched pair", (open) => {
    for (const expr of pending) {
      const source = "先看 $z=1$，再算 " + open + "\n" + expr;
      const stable = stabilizeStreamingMarkdown(source);
      expect(stable, expr).toContain("$z=1$");
      expect(stable.trimEnd().endsWith(STREAMING_MATH_PLACEHOLDER), expr).toBe(true);
      expect(stable, expr).not.toContain(expr);
      const raw = processMarkdownContent(source, { isStreaming: true });
      expect(raw.replaceAll("\n", "").trim(), expr).toBe("先看 $z=1$，再算 …");
    }
  });
  it.each([
    "x^2 + y^2 = r^2",
    "x_{i_j}^{n^{k+1}}",
    "\\frac12 \\times \\sqrt2",
    "\\sqrt[3]{\\frac{8}{27}}",
    "\\begin{aligned}x&=1\\\\y&=2\\end{aligned}",
    "\\left(x+1\\right)^2",
    "\\frac{x_{i_j}}{\\sqrt{y}}",
  ])("only closes renderable prefixes of %s", (body) => {
    for (let i = 0; i <= body.length; i++) {
      const stable = stabilizeStreamingMarkdown("结果\n$$\n" + body.slice(0, i));
      if (stable.includes(STREAMING_MATH_PLACEHOLDER)) {
        expect(i).toBeLessThan(body.length);
        continue;
      }
      expect(stable.endsWith("\n$$")).toBe(true);
      const rendered = processMarkdownContent(stable, { isStreaming: true });
      const tex = rendered.split("$$")[1]?.trim() ?? "";
      expect(tex).toBeTruthy();
      expect(() =>
        katex.renderToString(tex, { throwOnError: true, displayMode: true, strict: "ignore" }),
      ).not.toThrow();
    }
  });
  it.each(["$$", "\\["])("keeps paragraphs and code after an interrupted %s block", async (open) => {
    const prefix = "推导 $z=1$。\n" + open + "\n\\frac1";
    const suffix = "\n\n另算 $x^2$。\n\n~~~~tex\n$$\\frac1\n~~~\n~~~~";
    const source = prefix + suffix;
    for (const text of [source, stabilizeStreamingMarkdown(source)]) {
      const processed = processMarkdownContent(text, { isStreaming: true });
      expect(processed).toContain("另算 $x^2$。");
      expect(processed.split("另算")[0]).not.toContain("\\frac1");
      expect(processed).toContain("~~~~tex\n$$\\frac1\n~~~\n~~~~");
    }
    const { container } = render(<RichMarkdownRenderer content={source} isStreaming enableMath />);
    await waitFor(() =>
      expect(
        Array.from(container.querySelectorAll(".katex annotation"), (node) => node.textContent),
      ).toEqual(["z=1", "x^2"]),
    );
    expect(container.querySelector("pre code")).toHaveTextContent("$$\\frac1");
    expect(container.querySelector(".katex-error, .dt-math-error")).toBeNull();
  });
});

describe("bare scripts after prices and beside identifiers", () => {
  const symbols = [
    "x_{i_j}^{n^{k+1}}",
    "x_{i_j}",
    "x^{n_{i_j}}",
    "x^{\\frac12}",
    "2x_{i_j}",
    "xy_{i_j}",
    "2.5x_{i_j}^2",
    "−x_{i_j}",
    "x_{i_j}^2 × y_{m_n}^2",
    "x_{i_j}^2\\times y_{m_n}^2",
    "x_{i_j}^\\frac12",
    "x_{i_j}^\\alpha",
    "x_\\alpha^2",
    "x_\\alpha",
    "x_{i_j}\\leq 2",
    "a_{ij}",
    "a_{i+1}",
    "-x_{i_j}^{n+1}",
    "x_{a_{b_c}}^2",
    "x_i^{\\frac12}",
    "x_{\\alpha}",
    "x_{j-1}",
    "x^{2}_{i_j}",
    "x_i^2 + y_j^2",
    "x^2",
    "x_i",
    "f'(2)",
  ];
  it.each([
    "已知 ",
    "价格 $100，计算 ",
    "Price $100. Now compute ",
    "单价 $5/件，比较 ",
    "$100 - $200，比较 ",
    "$100-\\$200，比较 ",
    "Budget $5 \\$10 then ",
    "Price $1,234.50; compare ",
    "$-10，比较 ",
  ])("routes and renders one complete symbol after %s", (prefix) => {
    for (const expr of symbols) {
      const source = prefix + expr + "。";
      const tex = expr.replace("\\frac12", "\\frac{1}{2}");
      const result = normalizeMathMarkup(source);
      expect(hasMarkdownMath(source), source).toBe(true);
      expect(result.replaceAll("\\$", "$"), source).toBe(
        prefix.replaceAll("\\$", "$") + "$" + tex + "$。",
      );
      expect(normalizeMathMarkup(result), source).toBe(result);
      expect(processMarkdownContent(source, { isStreaming: true }), source).toBe(result);
      expect(() => katex.renderToString(tex, { throwOnError: true, strict: "ignore" })).not.toThrow();
    }
  });
  it("leaves malformed scripts, files, links and identifiers alone", () => {
    for (const token of [
      "x_{i}^",
      "x_{i}_",
      "x_{i}^{n^",
      "x_{i_}",
      "x_{ }",
      "x_{}",
      "x_i^{}",
      "x_{i}^{n^}",
      "user^2",
      "x_\\unknown",
      "../x^2",
      "tmp/src/x^2",
      "word_x_\\unknown",
      "x_{i_j}^_2",
      "x_{i}_{j}",
      "x^2^3",
      "x_i_j",
      "x_i^{",
      "x_i^2_",
      "x_{i}next",
      "user_x^2",
      "my_x_{1}_team",
      "user.x_{i_j}",
      "a@b.c_x^2",
      "x_{i_j}.py",
      "x^2.ts",
      "v1.2^3.md",
      "c:\\tmp\\x_i^2",
      "prod/a_{i}.md",
      "https://site.net/x_{i_j}",
      "[x_i^2](https://example.org/)",
      "[x_{i_j}](https://example.org/x_{i_j})",
      "![x_{i_j}](img.png)",
      "\x60x_{i_j}\x60",
    ]) {
      const source = "示例 " + token + "。";
      expect(hasMarkdownMath(source), source).toBe(false);
      expect(normalizeMathMarkup(source), source).toBe(source);
    }
  });
  it.each(["\\(", "\\["])("does not wrap a suffix inside unfinished %s after a price range", (open) => {
    const source = "价格 $100-$200，另算 " + open + "1.2x - y^2";
    const result = normalizeMathMarkup(source);
    expect(result).toContain(open + "1.2x - y^2");
    expect(normalizeMathMarkup(result)).toBe(result);
    expect(processMarkdownContent(source, { isStreaming: true })).not.toContain("y^2");
  });
  it("never adds a KaTeX error when a bare script arrives one character at a time", () => {
    for (const expr of [
      "x_{i_j}^2\\times y_{m_n}^2",
      "x_i^{\\frac12}",
      "x_\\alpha^2",
      "x_{i_j}^{n^{k+1}}",
    ]) {
      for (let i = 1; i <= expr.length; i++) {
        const source = "票价 $10，比较 " + expr.slice(0, i);
        const result = normalizeMathMarkup(source);
        expect(normalizeMathMarkup(result), source).toBe(result);
        for (const text of [result, processMarkdownContent(source, { isStreaming: true })]) {
          for (const [, tex] of text.matchAll(/(?<!\\)\$([^$\n]+)\$/g)) {
            expect(
              () => katex.renderToString(tex, { strict: "ignore", throwOnError: true }),
              source,
            ).not.toThrow();
          }
        }
      }
    }
  });
  it.each(Object.entries(renderers))("keeps the full exponent in %s", async (_, view) => {
    const { container } = render(view("票价 $10，比较 -x_{i_j}^{n^{k+1}} 和 x_i^{\\frac12}。"));
    await waitFor(() =>
      expect(Array.from(container.querySelectorAll(".katex annotation"), (n) => n.textContent)).toEqual(
        ["-x_{i_j}^{n^{k+1}}", "x_i^{\\frac{1}{2}}"],
      ),
    );
    expect(container).toHaveTextContent("票价 $10");
    expect(container.querySelector(".katex-error, .dt-math-error")).toBeNull();
  });
});

describe("partial bare TeX operands", () => {
  it("defers incomplete atoms until their final argument arrives", () => {
    for (const fragment of [
      "\\frac",
      "\\frac1",
      "-\\frac{a+b}",
      "\\dfrac1",
      "\\tfrac{\\sqrt{2}}",
      "\\binom{n}",
      "\\mathrm",
      "\\mathrm{g}\\fr",
      "\\sqrt",
      "\\sqrt[",
      "\\sqrt[3",
      "\\sqrt[3]",
      "\\frac{1}{2}\\times\\s",
      "\\sqrt{2}\\cos\\t",
      "\\sqrt{2}\\times\\sq",
    ]) {
      const source = "先看 " + fragment;
      expect(normalizeMathMarkup(source), source).toBe(source);
      expect(processMarkdownContent(source, { isStreaming: true }), source).toBe(source);
    }
  });
  it.each(["计算 ", "价格 $100，比较 ", "Price $10 - $50, compare ", "先算 $x$，再算 "])(
    "checks every prefix of an expression after %s",
    (start) => {
      for (const expression of [
        "-\\frac12",
        "\\dfrac13",
        "\\tfrac32",
        "\\sqrt[3]2",
        "\\sqrt{x^2+1}",
        "\\frac{a+b}{c+d}",
        "-\\frac{\\sqrt{2}}{x+2}",
        "\\dfrac{2x-1}{x+1}",
        "\\frac{\\frac12}{x_1^2}",
        "\\frac{1}{2}\\times\\sqrt2",
        "\\frac12\\times\\beta",
        "\\frac12\\pi",
        "\\sqrt2\\cos\\theta",
        "\\sqrt2\\times\\sqrt3",
        "\\sqrt{\\frac{1}{x^2}}",
        "\\frac12 x_{i_j}^2",
        "\\binom{n}{k}",
        "\\mathrm{g}\\frac{1}{2}",
        "x_{i_j}^2\\times\\frac12",
        "\\frac{a^2}{b^2}",
        "\\frac a b",
        "dfrac12",
        "sqrt2",
        "\\frac{1}{1+\\frac12}",
        "\\frac{\\sin x}{x}",
      ]) {
        for (let n = 1; n <= expression.length; n++) {
          const source = start + expression.slice(0, n);
          const result = normalizeMathMarkup(source);
          expect(normalizeMathMarkup(result), source).toBe(result);
          for (const text of [result, processMarkdownContent(source, { isStreaming: true })]) {
            for (const [, tex] of text.matchAll(/(?<!\\)\$([^$\n]+)\$/g)) {
              expect(
                () => katex.renderToString(tex, { strict: "ignore", throwOnError: true }),
                source,
              ).not.toThrow();
            }
          }
        }
        expect(normalizeMathMarkup(start + expression), expression).toMatch(/\$[^$\n]+\$$/);
      }
    },
  );
});
