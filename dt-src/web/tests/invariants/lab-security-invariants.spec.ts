import { afterEach, describe, expect, it, vi } from "vitest";
import { renderHook } from "@testing-library/react";
import {
  compileSafeMathExpr,
  compileSafeMathExprDetailed,
  extractPlottableExpression,
  normalizeLatexMathInput,
  translateMathExprForPython,
} from "../../lib/math-lab-eval";
import {
  compileReactiveNotebook,
  evaluateCompiledNotebook,
  evaluateReactiveNotebook,
  type ReactiveNotebookPayload,
} from "../../lib/reactive-notebook-runtime";
import { sanitizeSvg } from "../../lib/svg-sanitize";
import {
  buildSandboxIframeHtml,
  detectRequiredPyodidePackages,
  isAllowedPyodideIndexUrl,
  isLocalPyodideIndexUrl,
  isSafePyodideAssetFilename,
  LOCAL_PYODIDE_INDEX_URL,
  resetPyodideWorker,
} from "../../lib/pyodide-runtime";
import { isAuthExempt } from "../../lib/proxy-policy";
import { READER_ASK_EVENT } from "../../components/reading/ReaderPane";
import { useReadingAskActions } from "../../components/reading/workspace/useReadingAskActions";

describe("ADR-LAB-2.0 Phase 0 Security & Math Invariants", () => {
  afterEach(() => {
    resetPyodideWorker();
    vi.restoreAllMocks();
  });

  describe("1. Hardened zero-eval math engine (math-lab-eval.ts v2)", () => {
    it("blocks prototype-chain & constructor probes with zero leaks", () => {
      for (const payload of [
        "constructor(1)",
        "__proto__ + 1",
        "toString(1)",
        "valueOf(1)",
        "hasOwnProperty(1)",
        "prototype + 1",
        "__defineGetter__(1)",
      ]) {
        const res = compileSafeMathExprDetailed(payload);
        expect(res.ok, `Expected blocked probe: ${payload}`).toBe(false);
        if (!res.ok) {
          expect(res.error.code).toBe("blocked_identifier");
        }
        expect(() => compileSafeMathExpr(payload)).toThrow();
      }

      // Even if a caller passes a normal object with inherited prototype keys,
      // free variable lookup uses Object.hasOwn and never leaks Object.prototype
      const fn = compileSafeMathExpr("x + 1");
      expect(Number.isNaN(fn({}))).toBe(true);
    });

    it("enforces anti-DoS recursion depth, token/node count, and exponent bounds", () => {
      // 5000 nested parens must NEVER overflow the JS call stack (RangeError)
      const deepParens = "(".repeat(5000) + "x" + ")".repeat(5000);
      const deepRes = compileSafeMathExprDetailed(deepParens);
      expect(deepRes.ok).toBe(false);

      // Moderate deep parens inside length limit (25 chars > MAX_DEPTH=24)
      const depth26 = "(".repeat(26) + "x" + ")".repeat(26);
      const depthRes = compileSafeMathExprDetailed(depth26);
      expect(depthRes.ok).toBe(false);
      if (!depthRes.ok) {
        expect(depthRes.error.code).toBe("too_deep");
      }

      // Huge power chain converges safely to NaN (abs(exp) <= 128)
      const hugePow = compileSafeMathExpr("9^9^9^9");
      expect(Number.isNaN(hugePow({}))).toBe(true);

      const safePow = compileSafeMathExpr("2^10");
      expect(safePow({})).toBe(1024);
    });

    it("fixes scientific notation lookahead, tiny denominators, multi-arg functions, and log() translation", () => {
      // "2e-x" -> 2 * e - x (no invalid number literal crash)
      const f = compileSafeMathExpr("2e-x");
      expect(f({ x: 1 })).toBeCloseTo(2 * Math.E - 1, 10);

      // Actual scientific notation still works cleanly
      expect(compileSafeMathExpr("1e-7 / 1e-13")({})).toBeCloseTo(1e6, 6);
      expect(compileSafeMathExpr("1 / 0")({})).toBeNaN();

      // Multi-arg safe functions
      expect(compileSafeMathExpr("max(1, 5, 2)")({})).toBe(5);
      expect(compileSafeMathExpr("min(3, -2, 8)")({})).toBe(-2);
      expect(compileSafeMathExpr("clamp(12, 0, 5)")({})).toBe(5);
      expect(compileSafeMathExpr("atan2(0, -1)")({})).toBeCloseTo(Math.PI, 10);
      expect(compileSafeMathExpr("hypot(3, 4)")({})).toBe(5);
      expect(compileSafeMathExpr("fact(5)")({})).toBe(120);
      expect(compileSafeMathExpr("fact(25)")({})).toBeNaN();

      // D-LAB-1 log() semantics + cross-engine translation
      expect(compileSafeMathExpr("log(100)")({})).toBeCloseTo(2, 10);
      expect(compileSafeMathExpr("ln(e)")({})).toBeCloseTo(1, 10);
      expect(compileSafeMathExpr("log(8, 2)")({})).toBeCloseTo(3, 10);

      const detailed = compileSafeMathExprDetailed("log(x) + 1");
      expect(detailed.ok).toBe(true);
      if (detailed.ok) {
        expect(detailed.usesAmbiguousLog).toBe(true);
        expect(detailed.freeVars).toEqual(["x"]);
      }

      expect(translateMathExprForPython("log(x) + ln(y) + log(z, 2) + 2x^3")).toBe(
        "log10(x)+log(y)+log(z, 2)+2*x**3",
      );
    });

    it("normalizes common textbook LaTeX inputs cleanly", () => {
      const norm = normalizeLatexMathInput(String.raw`$\frac{\sin^2(x)}{\sqrt{x+1}}$`);
      const fn = compileSafeMathExpr(norm);
      expect(fn({ x: 3 })).toBeCloseTo((Math.sin(3) ** 2) / 2, 10);

      const expFn = compileSafeMathExpr(normalizeLatexMathInput(String.raw`e^{-x^2} + |x-1|`));
      expect(expFn({ x: 0 })).toBeCloseTo(2, 10);

      expect(extractPlottableExpression(String.raw`f(x) = 2\pi \cdot x`)).toBe("2pi * x");
      expect(compileSafeMathExpr(extractPlottableExpression(String.raw`y = 2\pi \cdot x`))({ x: 0.5 })).toBeCloseTo(
        Math.PI,
        10,
      );
    });
  });

  describe("2. Two-stage reactive notebook DAG compiler", () => {
    it("avoids false cycles from series varName shadowing and pinpoints real cycles", () => {
      const shadowed: ReactiveNotebookPayload = {
        controls: [{ name: "a", label: "a", min: 1, max: 5, step: 1, initial: 2 }],
        cells: [
          {
            id: "c1",
            title: "x output",
            code: "x = a * 2",
            outputVar: "x",
            expr: "a * 2",
            series: { varName: "x", xMin: 0, xMax: 4, steps: 8, expr: "a * x" },
          },
        ],
      };
      const compiled = compileReactiveNotebook(shadowed);
      expect(compiled.hasCycle).toBe(false);
      expect(compiled.cycleCellIds).toEqual([]);
      const res = evaluateCompiledNotebook(compiled, { a: 3 });
      expect(res.env.x).toBe(6);
      expect(res.cells[0].seriesPoints.length).toBe(9);
      expect(res.cells[0].seriesPoints[8]).toEqual({ x: 4, y: 12 });

      // True cycle: p -> q -> p
      const cyclic: ReactiveNotebookPayload = {
        controls: [],
        cells: [
          { id: "c1", title: "P", code: "p = q + 1", outputVar: "p", expr: "q + 1" },
          { id: "c2", title: "Q", code: "q = p + 1", outputVar: "q", expr: "p + 1" },
        ],
      };
      const cyclicRes = evaluateReactiveNotebook(cyclic, {});
      expect(cyclicRes.hasCycle).toBe(true);
      expect(cyclicRes.cycleCellIds).toEqual(["c1", "c2"]);
      expect(cyclicRes.cycleChain.length).toBeGreaterThanOrEqual(3);
      expect(cyclicRes.cells.every((c) => c.inCycle && c.error === "cycle_detected")).toBe(true);
    });
  });

  describe("3. Standalone SVG sanitizer (lib/svg-sanitize.ts)", () => {
    it("strips script, foreignObject, event handlers, javascript:/data:text/html URIs and scopes IDs", () => {
      const evil = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" onload="alert(1)">
        <defs><linearGradient id="g1"><stop offset="0%" stop-color="#000"/></linearGradient></defs>
        <script>alert(2)</script>
        <foreignObject width="50" height="50"><body xmlns="http://www.w3.org/1999/xhtml"><img src="x" onerror="alert(3)"/></body></foreignObject>
        <a href="javascript:alert(4)"><rect fill="url(#g1)" width="20" height="20"/></a>
        <image href="data:text/html;base64,PHNjcmlwdD4=" width="10" height="10"/>
      </svg>`;
      const clean1 = sanitizeSvg(evil);
      const clean2 = sanitizeSvg(evil);

      expect(clean1).toContain("<svg");
      expect(clean1).not.toMatch(/<script/i);
      expect(clean1).not.toMatch(/foreignObject/i);
      expect(clean1).not.toMatch(/onload=/i);
      expect(clean1).not.toMatch(/javascript:/i);
      expect(clean1).not.toMatch(/data:text\/html/i);
      // Distinct per-call ID scoping prevents collisions
      const id1 = clean1.match(/id="(dtsvg\d+-g1)"/)?.[1];
      const id2 = clean2.match(/id="(dtsvg\d+-g1)"/)?.[1];
      expect(id1).toBeTruthy();
      expect(id2).toBeTruthy();
      expect(id1).not.toBe(id2);

      // Enforces maxBytes hard limit
      expect(sanitizeSvg(evil, { maxBytes: 32 })).toBe("");
    });
  });

  describe("4. Pyodide runtime allowlists, offline connect-src 'none' CSP, asset bridge & proxy-policy", () => {
    it("allows canonical /pyodide/ local path while blocking traversal & evil hosts", () => {
      expect(isLocalPyodideIndexUrl("/pyodide/")).toBe(true);
      expect(isAllowedPyodideIndexUrl("/pyodide/")).toBe(true);
      expect(isAllowedPyodideIndexUrl("https://fastly.jsdelivr.net/pyodide/v0.27.5/full/")).toBe(true);

      for (const bad of [
        "/pyodide/../api/",
        "/pyodide/%2e%2e/api/",
        "/pyodide/?x=1",
        "//evil.com/pyodide/",
        "/api/settings",
        "http://127.0.0.1:8001/pyodide/",
      ]) {
        expect(isAllowedPyodideIndexUrl(bad), `Expected rejected indexUrl: ${bad}`).toBe(false);
      }

      // AssetBridge filename strict regex
      expect(isSafePyodideAssetFilename("pyodide.asm.wasm")).toBe(true);
      expect(isSafePyodideAssetFilename("numpy-1.26.4-cp312-pyodide.whl")).toBe(true);
      expect(isSafePyodideAssetFilename("pyodide-lock.json")).toBe(true);
      for (const badFile of [
        "../etc/passwd",
        "%2e%2e/api/settings",
        "pyodide.js?x=1",
        "evil.html",
        "sub/pyodide.js",
        "settings.json/../../x.js",
      ]) {
        expect(isSafePyodideAssetFilename(badFile), `Expected rejected asset: ${badFile}`).toBe(false);
      }

      // Local offline iframe locks connect-src 'none' and spawns inner Blob Worker
      const localHtml = buildSandboxIframeHtml(LOCAL_PYODIDE_INDEX_URL, "chan-local-1");
      expect(localHtml).toContain("connect-src 'none'");
      expect(localHtml).toContain("worker-src blob:");
      expect(localHtml).toContain('const CHANNEL = "chan-local-1"');
      expect(localHtml).not.toContain("allow-same-origin");
      expect(localHtml).not.toContain("127.0.0.1");
    });

    it("detects only real top-level allowlisted Python imports (ignoring comments & strings)", () => {
      const code = `
# import scipy
"""
import matplotlib.pyplot as plt
"""
msg = "from sympy import symbols"
import numpy as np
from sympy import diff
import micropip
`;
      expect(detectRequiredPyodidePackages(code).sort()).toEqual(["numpy", "sympy"]);
    });

    it("proxy-policy exempts .whl, .zip, and .mjs Pyodide static assets from multi-user auth gate", () => {
      expect(isAuthExempt("/pyodide/numpy-1.26.4-cp312-cp312-pyodide_2024_0_wasm32.whl")).toBe(true);
      expect(isAuthExempt("/pyodide/python_stdlib.zip")).toBe(true);
      expect(isAuthExempt("/pyodide/pyodide.mjs")).toBe(true);
      expect(isAuthExempt("/pyodide/pyodide.asm.wasm")).toBe(true);
    });
  });

  describe("5. READER_ASK_EVENT prefillOnly guard (zero accidental LLM sends)", () => {
    it("prefills composer and opens companion without calling sendMessage when prefillOnly is true", async () => {
      const sendMessage = vi.fn();
      const toggleCompanion = vi.fn();
      const setSelection = vi.fn();
      const prefill = vi.fn();
      const prefillInputRef = { current: prefill };

      const rafSpy = vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => {
        cb(0);
        return 1;
      });

      renderHook(() =>
        useReadingAskActions({
          getActiveLocator: () => 5,
          linkedSessionIds: [],
          activeCapability: "reading",
          isStreaming: false,
          sendMessage,
          toggleCompanion,
          setSelection,
          prefillInputRef,
          quizLabel: "Quiz",
        }),
      );

      window.dispatchEvent(
        new CustomEvent(READER_ASK_EVENT, {
          detail: {
            quote: "f(x) = x^2",
            locator: 5,
            prompt: "Socratic draft prompt",
            prefillOnly: true,
          },
        }),
      );

      expect(toggleCompanion).toHaveBeenCalledWith(true);
      expect(prefill).toHaveBeenCalledWith("Socratic draft prompt");
      expect(sendMessage).not.toHaveBeenCalled();
      rafSpy.mockRestore();
    });
  });
});
