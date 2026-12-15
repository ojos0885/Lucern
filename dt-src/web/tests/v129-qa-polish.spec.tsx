import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import { compileSafeMathExpr } from "@/lib/math-lab-eval";
import { normalizeMathMarkup } from "@/lib/latex-normalize";
import { sanitizeMathliveLatex } from "@/lib/math-input";
import {
  compileReactiveNotebook,
  evaluateCompiledNotebook,
} from "@/lib/reactive-notebook-runtime";
import { REACTIVE_LAB_PRESETS } from "@/features/lab/model/lab-presets";
import { SourceAnchorChips } from "@/features/knowledge-sheet/sheet-shared";
import { InlineMathFormula } from "@/features/knowledge-sheet/InlineMathFormula";

describe("v1.2.9 QA polish regressions", () => {
  it("evaluates RLC oscillator without alpha->alpha self-cycle and Softmax with slider tau (not 2*pi)", () => {
    const rlcPreset = REACTIVE_LAB_PRESETS.find((p) => p.id === "rlc_oscillator");
    expect(rlcPreset).toBeDefined();
    const compiledRlc = compileReactiveNotebook(rlcPreset!.payload);
    expect(compiledRlc.hasCycle).toBe(false);
    const evalRlc = evaluateCompiledNotebook(compiledRlc, { R: 2.0, L: 1.0, C: 0.25 });
    const decayCell = evalRlc.cells.find((c) => c.id === "decay");
    expect(decayCell).toBeDefined();
    expect(decayCell!.value).toBeCloseTo(1.0, 6);
    expect(decayCell!.formattedValue).toBe("1");
    expect(decayCell!.seriesPoints.length).toBeGreaterThan(20);

    const softmaxPreset = REACTIVE_LAB_PRESETS.find((p) => p.id === "softmax_entropy");
    expect(softmaxPreset).toBeDefined();
    const compiledSoftmax = compileReactiveNotebook(softmaxPreset!.payload);
    expect(compiledSoftmax.hasCycle).toBe(false);
    const evalSoftmax = evaluateCompiledNotebook(compiledSoftmax, { tau: 1.0, z1: 2.0 });
    const zCell = evalSoftmax.cells.find((c) => c.id === "z_sum");
    const p1Cell = evalSoftmax.cells.find((c) => c.id === "p1");
    expect(zCell!.value).toBeCloseTo(Math.exp(2) + Math.exp(0.8) + Math.exp(-0.4), 4);
    expect(p1Cell!.value).toBeCloseTo(Math.exp(2) / zCell!.value, 4);

    // Fallback mathematical constant tau = 2*pi still holds when env does not provide tau
    expect(compileSafeMathExpr("cos(tau / 3)")({})).toBeCloseTo(-0.5, 10);
  });

  it("preserves DP bracket inline math ($dp[n,cap]$, $val[i-1]$, $mem[i][c]$, $wgt[i]$) and sanitizes MathLive \\backslash", () => {
    const sample =
      "状态转移为 $dp[n,cap]$，取第 $i$ 个物品价值 $val[i-1]$、重量 $wgt[i]$，记忆化表 $mem[i][c]$。";
    const normalized = normalizeMathMarkup(sample);
    expect(normalized).not.toContain("\\$dp");
    expect(normalized).toContain("$dp[n,cap]$");
    expect(normalized).toContain("$val[i-1]$");
    expect(normalized).toContain("$wgt[i]$");
    expect(normalized).toContain("$mem[i][c]$");

    expect(sanitizeMathliveLatex("\\backslash sin^2(x) + \\textbackslash cos^2(x)")).toBe(
      "\\sin^2(x) + \\cos^2(x)",
    );
  });

  it("deduplicates same-page SourceAnchorChips and renders bare J_k(λ), v_{j+1}, 0^0 via KaTeX", () => {
    const { container } = render(
      <SourceAnchorChips
        compact
        anchors={[
          {
            materialId: "mat1",
            locator: 69,
            groundingType: "verbatim_source",
            matchScore: 0.72,
            bboxNorm: [0.1, 0.1, 0.4, 0.2],
          },
          {
            materialId: "mat1",
            locator: 69,
            groundingType: "verbatim_source",
            matchScore: 0.91,
            bboxNorm: [0.1, 0.5, 0.4, 0.6],
          },
        ]}
      />,
    );
    const chips = container.querySelectorAll('button[data-jump-page="69"]');
    expect(chips.length).toBe(1);

    const { container: mathBox } = render(
      <InlineMathFormula text="对 Jordan 块 J_k(λ) 有 v_{j+1} 与约定 0^0 = 1。" />,
    );
    expect(mathBox.querySelectorAll(".katex").length).toBe(3);
    expect(mathBox.querySelectorAll(".katex-error").length).toBe(0);
    // Strip hidden MathML <annotation> before asserting zero raw `_` / `^` leaks in visible DOM
    const clone = mathBox.cloneNode(true) as HTMLElement;
    clone.querySelectorAll(".katex-mathml").forEach((el) => el.remove());
    expect(clone.textContent).not.toContain("_");
    expect(clone.textContent).not.toContain("^");
  });
});
