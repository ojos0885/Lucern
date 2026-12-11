import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render } from "@testing-library/react";
import spec from "../../shared/academic-latex-spec.json";
import NoteMath from "@/components/common/NoteMath";
import { createKatexOptions, katex, normalizeExtendedLatex } from "@/lib/katex-config";
import { textFromDomSelection } from "@/lib/selection-text";

afterEach(cleanup);

describe("shared academic LaTeX contract", () => {
  it.each(spec.goldens)("normalizes $tex", ({tex, normalized}) => {
    expect(normalizeExtendedLatex(tex)).toBe(normalized);
  });

  it("isolates user macros between renders", () => {
    katex.renderToString(String.raw`\gdef\localmacro{x}\localmacro`, createKatexOptions({throwOnError: true}));
    expect(() => katex.renderToString(String.raw`\localmacro`, createKatexOptions({throwOnError: true}))).toThrow();
  });

  it("shows the original source when a note formula cannot be rendered", () => {
    const formula = String.raw`\unavailableExample{x}`;
    const { getByTestId } = render(<NoteMath formula={formula} display />);
    expect(getByTestId("math-graceful-fallback").getAttribute("data-tex")).toBe(formula);
  });

  it("quotes rescued display math with the original delimiters", () => {
    const { container } = render(<span data-mathjax-rescued="true" data-tex="x^2" data-math-display="true"><span>x²</span></span>);
    const sel = window.getSelection()!;
    const range = document.createRange();
    range.selectNodeContents(container.querySelector("span span")!);
    sel.removeAllRanges();
    sel.addRange(range);
    expect(textFromDomSelection(sel)).toBe("$$x^2$$");
    sel.removeAllRanges();
  });
});
