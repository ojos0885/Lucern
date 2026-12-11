import assert from "node:assert/strict";
import test from "node:test";

import {
  compileSafeMathExpr,
  computeNiceTicks,
  numericalDefiniteIntegral,
  numericalDerivative,
} from "../lib/math-lab-eval";

test("compileSafeMathExpr handles operators, implicit multiplication, trig, and parameters without eval", () => {
  const fn = compileSafeMathExpr("2a * sin(k x) + x^2");
  const val = fn({ a: 1.5, k: Math.PI / 2, x: 1 });
  // 2 * 1.5 * sin(pi/2) + 1 = 3.0 + 1.0 = 4.0
  assert.ok(Math.abs(val - 4.0) < 1e-9);

  // Reject unsafe or malformed syntax
  assert.throws(() => compileSafeMathExpr("window.alert(1)"));
});

test("numericalDerivative and numericalDefiniteIntegral match exact calculus identities", () => {
  const parabola = (x: number) => 3 * x * x - 2 * x + 1;
  // f'(2) = 6*2 - 2 = 10
  assert.ok(Math.abs(numericalDerivative(parabola, 2) - 10) < 1e-5);

  // ∫[0, 2] (3x^2) dx = [x^3]_0^2 = 8
  const area = numericalDefiniteIntegral((x) => 3 * x * x, 0, 2, 80);
  assert.ok(Math.abs(area - 8.0) < 1e-6);

  const ticks = computeNiceTicks(-5, 5, 6);
  assert.ok(ticks.includes(0));
  assert.ok(ticks.length >= 4);
});
