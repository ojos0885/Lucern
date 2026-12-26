import { describe, expect, it } from "vitest";
import { REACTIVE_LAB_PRESETS } from "@/features/lab/model/lab-presets";
import { compileReactiveNotebook, evaluateCompiledNotebook } from "@/lib/reactive-notebook-runtime";

for (const variant of ["payload", "zhPayload"] as const) {
  function evaluate(id: string, controls: Record<string, number>) {
    const definition = REACTIVE_LAB_PRESETS.find((item) => item.id === id)![variant];
    const compiled = compileReactiveNotebook(definition);
    expect(compiled.hasCycle).toBe(false);
    const result = evaluateCompiledNotebook(compiled, controls);
    return (key: string) => result.cells.find((cell) => cell.id === key)!;
  }

  describe(variant + " / desktop science lab", () => {
    it.each([2, 4, 5])("shows a 1 V zero-state series current at R=%s", (R) => {
      const points = evaluate("rlc_oscillator", { R, L: 1, C: 0.25 })("decay").seriesPoints;
      expect(points.length).toBeGreaterThan(40);
      for (const { x: t, y } of points) {
        // Independent roots for this circuit. At R=5 they are -1 and -4.
        const expected = R === 5
          ? (Math.exp(-t) - Math.exp(-4 * t)) / 3
          : R === 4
            ? t * Math.exp(-2 * t)
            : Math.exp(-t) * Math.sin(Math.sqrt(3) * t) / Math.sqrt(3);
        expect(y).toBeCloseTo(expected, 8);
      }
      expect(points.some((point) => point.y < 0)).toBe(R === 2);
    });

    it.each([
      [5, Math.log(3) / 0.6, 3],
      [10, 0, 3],
      [15, 0, 2.25],
      [20, 0, 0],
      [35, 0, -15.75],
    ])("handles every starting region at K=20, N0=%s", (N0, time, slope) => {
      const cell = evaluate("logistic_growth", { K: 20, N0, r: 0.6 });
      expect(cell("t_half").value).toBeCloseTo(time, 8);
      expect(cell("max_rate").value).toBeCloseTo(slope, 8);
      expect(cell("max_rate").seriesPoints[0].y).toBeCloseTo(N0, 8);
    });

    it.each([[0, 1], [0.8, 0.2], [4, 0.2], [1, 3]])("evaluates class one and entropy at z1=%s, T=%s", (z1, tau) => {
      const cell = evaluate("softmax_entropy", { z1, tau });
      const scores = [z1, 0.8, -0.4].map((v) => Math.exp(v / tau));
      const probabilities = scores.map((w) => w / scores.reduce((a, b) => a + b));
      const entropy = -probabilities.reduce((sum, p) => sum + p * Math.log(p), 0);
      expect(cell("p1").title).not.toMatch(/Top-Class|最高类别/i);
      expect(cell("p1").value).toBeCloseTo(probabilities[0], 8);
      expect(cell("entropy")?.value).toBeCloseTo(entropy, 8);
    });

    it("never shows a non-finite result at any shipped slider corner", () => {
      for (const item of REACTIVE_LAB_PRESETS) {
        const payload = item[variant];
        const compiled = compileReactiveNotebook(payload);
        const sliders = payload.controls ?? [];
        for (let mask = 0; mask < 2 ** sliders.length; mask++) {
          const args = Object.fromEntries(sliders.map((s, i) => [s.name, mask & (1 << i) ? s.min : s.max]));
          const result = evaluateCompiledNotebook(compiled, args);
          for (const cell of result.cells) {
            expect(Number.isFinite(cell.value), item.id + "/" + cell.id).toBe(true);
            if (payload.cells.find((c) => c.id === cell.id)?.series) {
              expect(cell.seriesPoints.length).toBeGreaterThan(30);
              expect(cell.seriesPoints.every(({ y }) => Number.isFinite(y))).toBe(true);
            }
          }
        }
      }
    });
  });
}
