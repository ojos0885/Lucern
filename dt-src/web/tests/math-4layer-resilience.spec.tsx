import { cleanup, render, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { initI18n } from "@/i18n/init";
import { resolveDocumentEquationRefs } from "@/lib/math-equation-refs";

initI18n("zh");

afterEach(cleanup);

describe("4-Layer Academic Math Rendering Resilience", () => {
  it("Layer 1: renders mhchem chemistry/units, academic ML/physics macros, and legacy eqnarray natively in KaTeX", async () => {
    const md = [
      String.raw`化学反应 $\ce{2H2 + O2 -> 2H2O}$，重力加速度 $\pu{9.8 m/s^2}$。`,
      "",
      String.raw`$$\pdv{\mathcal{L}}{\bm{\theta}} = \argmin_{\theta \in \R^d} \E\left[\norm{\bm{w}}_2^2\right], \quad X \indep Y \mid Z$$`,
      "",
      String.raw`$$\begin{eqnarray} f'(x) &=& \dv{f}{x} \nonumber \\ g(x) &=& \mbox{const} \end{eqnarray}$$`,
    ].join("\n");

    const { container } = render(
      <MarkdownRenderer content={md} variant="prose" enableCode={false} />,
    );

    await waitFor(
      () => {
        expect(container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(4);
      },
      { timeout: 6000 },
    );
    expect(container.querySelector(".katex-error")).toBeNull();
    expect(container.querySelector(".dt-math-error")).toBeNull();
  });

  it("Layer 1 (InlineMathText): renders mhchem & academic macros with lazy mhchem registration", async () => {
    const { container } = render(
      <InlineMathText
        text={String.raw`水分子 $\ce{H2O}$ 与梯度 $\pdv{L}{\bm{w}}$ 及条件独立 $X \indep Y$`}
      />,
    );
    await waitFor(
      () => {
        expect(container.querySelectorAll(".katex").length).toBe(3);
      },
      { timeout: 6000 },
    );
    expect(container.querySelector(".katex-error")).toBeNull();
  });

  it("Layer 2: auto-numbers \\label equations and turns \\eqref into clickable in-document anchors while leaving code fences untouched", async () => {
    const md = [
      String.raw`$$\label{eq:prior} P(D) = 0.001$$`,
      "",
      String.raw`$$\label{eq:bayes} P(D \mid +) = \frac{P(+ \mid D) P(D)}{P(+)}$$`,
      "",
      String.raw`结合先验 \eqref{eq:prior} 可推出后验 \eqref{eq:bayes}。`,
      "",
      "```tex",
      String.raw`\label{eq:code_only} \eqref{eq:code_only}`,
      "```",
    ].join("\n");

    const preprocessed = resolveDocumentEquationRefs(md);
    expect(preprocessed).toContain(String.raw`\label{eq:code_only} \eqref{eq:code_only}`);
    expect(preprocessed).toContain("[(1)](#dt-eq-eq-prior)");
    expect(preprocessed).toContain("[(2)](#dt-eq-eq-bayes)");

    const { container } = render(
      <MarkdownRenderer content={md} variant="prose" enableCode={false} />,
    );

    await waitFor(
      () => {
        expect(container.querySelectorAll(".katex-display .tag").length).toBe(2);
      },
      { timeout: 6000 },
    );
    expect(container.querySelector(".katex-error")).toBeNull();
    expect(container.querySelector("#dt-eq-eq-prior")).not.toBeNull();
    expect(container.querySelector("#dt-eq-eq-bayes")).not.toBeNull();
    const refLink1 = container.querySelector('a[href="#dt-eq-eq-prior"]');
    const refLink2 = container.querySelector('a[href="#dt-eq-eq-bayes"]');
    expect(refLink1?.textContent).toBe("(1)");
    expect(refLink2?.textContent).toBe("(2)");
  });

  it("Layer 4: lazily rescues KaTeX-unsupported valid LaTeX via offline MathJax SVG", async () => {
    // `\comm{A}{B}` (physics commutator) is unsupported by KaTeX yet valid in MathJax `physics`
    const md = String.raw`量子对易子：$$\comm{\hat{x}}{\hat{p}} = i\hbar$$`;

    const { container } = render(
      <MarkdownRenderer content={md} variant="prose" enableCode={false} />,
    );

    await waitFor(
      () => {
        expect(container.querySelector('[data-mathjax-rescued="true"] svg')).not.toBeNull();
      },
      { timeout: 10000 },
    );
    expect(container.querySelector('[data-testid="math-graceful-fallback"]')).toBeNull();
  });

  it("Layer 3: degrades non-web packages (TikZ) into a calm warm-paper source card with Copy LaTeX button", async () => {
    const md = String.raw`$$\begin{tikzpicture}\draw (0,0) -- (1,1);\end{tikzpicture}$$`;

    const { container } = render(
      <MarkdownRenderer content={md} variant="prose" enableCode={false} />,
    );

    await waitFor(
      () => {
        expect(container.querySelector('[data-testid="math-graceful-fallback"]')).not.toBeNull();
      },
      { timeout: 6000 },
    );
    expect(container.querySelector('[data-mathjax-rescued="true"]')).toBeNull();
    expect(container).toHaveTextContent(String.raw`\begin{tikzpicture}`);
    expect(container.querySelector("button")).not.toBeNull();
  });
});
