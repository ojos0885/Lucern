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
import { normalizeMathMarkup } from "@/lib/latex-normalize";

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
