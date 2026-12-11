/**
 * Lightweight (<2 KB) Send-to-Lab intent builder & 3-channel handoff dispatcher (ADR-LAB-2.0).
 *
 * Pure TypeScript module (zero React/UI imports) safe for import across Reading, Chat,
 * Practice, and Notes without bloating route bundles or breaking dependency rules.
 */

import type {
  MathLabParam,
  MathLabPayloadV2,
} from "@/lib/math-lab-eval";
import { browserStorage } from "@/shared/storage";
import {
  LAB_LAUNCH_INTENT_KEY,
  LAB_OPEN_EVENT,
  isLabMode,
  isValidLabLaunchIntent,
  type LabLaunchIntent,
} from "./lab-contracts";

const RESERVED_MATH_VARS = new Set(["x", "y", "t", "theta", "pi", "e", "tau"]);
const FORMULA_HINT_RE =
  /(\\(?:frac|sqrt|sin|cos|tan|ln|log|exp|int|sum|partial|alpha|beta|gamma|theta|lambda|mu|pi|sigma|omega)|[=^]|[αβγθλμπστω]|\b(?:sin|cos|tan|exp|ln|log|sqrt)\s*\()/i;

export function looksLikeMathFormula(raw: string): boolean {
  const trimmed = String(raw ?? "").trim();
  if (!trimmed || trimmed.length > 260) return false;
  if (FORMULA_HINT_RE.test(trimmed)) return true;
  // Compact algebraic expressions like "a*x + b" or "2x + 3"
  return /^[A-Za-z0-9\s+\-*/^().,_|]+$/.test(trimmed) && /[+\-*/^]/.test(trimmed) && /[a-zA-Z]/.test(trimmed);
}

/**
 * Construct a ready-to-explore Mode A MathLabPayloadV2 from a raw LaTeX or textbook formula,
 * auto-discovering up to 6 free slider parameters and enabling a draggable tangent point.
 */
export async function buildMathPayloadFromFormula(
  rawFormula: string,
): Promise<MathLabPayloadV2> {
  const { compileSafeMathExprDetailed, extractPlottableExpression } = await import(
    "@/lib/math-lab-eval"
  );
  const plottable = extractPlottableExpression(rawFormula) || "x^2";
  const detailed = compileSafeMathExprDetailed(plottable);
  const expr = detailed.ok ? detailed.normalizedExpr : "x^2";

  const params: MathLabParam[] = [];
  if (detailed.ok) {
    for (const v of detailed.freeVars) {
      if (RESERVED_MATH_VARS.has(v)) continue;
      if (params.length >= 6) break;
      params.push({
        name: v,
        label: v,
        min: -3,
        max: 3,
        step: 0.1,
        initial: 1,
      });
    }
  }

  return {
    view: { x_min: -5, x_max: 5, y_min: -5, y_max: 5 },
    params,
    functions: [
      {
        expr,
        label: `f(x) = ${expr}`.slice(0, 64),
        color: "cobalt",
      },
    ],
    tangent: {
      enabled: true,
      func_index: 0,
      initial_x: 1,
      show_derivative: false,
      secant_h: null,
    },
  };
}

export interface LabOpenEventDetail {
  intent: LabLaunchIntent;
  handled: boolean;
}

/**
 * Dispatch a `LabLaunchIntent` via one of 3 channels:
 * 1. Same-page 380px companion drawer (`dt:lab-open`) when `displayTarget === "drawer"` and mounted.
 * 2. Lightweight URL query (`/learning/lab?mode=...&snapshot=...` or `&expr=...`, <= 1500 chars).
 * 3. One-shot `browserStorage` session handoff slot (`?mode=...&handoff=1`) for rich payloads/code.
 */
export function openLabIntent(
  rawIntent: LabLaunchIntent,
  navigate?: (href: string) => void,
): void {
  // Enforce security invariant: external/AI Pyodide code NEVER auto-executes
  const intent: LabLaunchIntent = rawIntent.pyodide
    ? {
        ...rawIntent,
        pyodide: {
          ...rawIntent.pyodide,
          autoRun: false,
        },
      }
    : rawIntent;

  if (typeof window === "undefined") return;

  if (intent.displayTarget === "drawer") {
    const detail: LabOpenEventDetail = { intent, handled: false };
    window.dispatchEvent(new CustomEvent<LabOpenEventDetail>(LAB_OPEN_EVENT, { detail }));
    if (detail.handled) return;
  }

  let href = `/learning/lab?mode=${encodeURIComponent(intent.mode)}`;
  const isSimpleSnapshot = Boolean(
    intent.snapshotId && !intent.mathPayload && !intent.reactivePayload && !intent.pyodide,
  );
  const isSimpleExpr = Boolean(
    intent.mode === "math" &&
      intent.rawLatexExpr &&
      intent.rawLatexExpr.length <= 400 &&
      !intent.mathPayload &&
      !intent.snapshotId,
  );

  if (isSimpleSnapshot && intent.snapshotId) {
    href = `/learning/lab?mode=${encodeURIComponent(intent.mode)}&snapshot=${encodeURIComponent(intent.snapshotId)}`;
  } else if (isSimpleExpr && intent.rawLatexExpr) {
    const candidate = `/learning/lab?mode=math&expr=${encodeURIComponent(intent.rawLatexExpr)}`;
    if (candidate.length <= 1500) {
      href = candidate;
    } else {
      browserStorage.write(LAB_LAUNCH_INTENT_KEY, intent);
      href = `/learning/lab?mode=math&handoff=1`;
    }
  } else {
    browserStorage.write(LAB_LAUNCH_INTENT_KEY, intent);
    href = `/learning/lab?mode=${encodeURIComponent(intent.mode)}&handoff=1`;
  }

  if (navigate) {
    navigate(href);
  } else {
    window.location.assign(href);
  }
}

/**
 * Consume a pending `LabLaunchIntent` on `/learning/lab` mount (from `?handoff=1` one-shot
 * sessionStorage slot or lightweight `?mode=...&expr=...` query params).
 */
export function consumeLabLaunchIntent(
  search?: string,
): LabLaunchIntent | null {
  if (typeof window === "undefined") return null;
  const params = new URLSearchParams(search ?? window.location.search);

  if (params.get("handoff") === "1") {
    const stored = browserStorage.read(LAB_LAUNCH_INTENT_KEY);
    browserStorage.remove(LAB_LAUNCH_INTENT_KEY);
    if (stored && isValidLabLaunchIntent(stored)) {
      return stored.pyodide
        ? { ...stored, pyodide: { ...stored.pyodide, autoRun: false } }
        : stored;
    }
    return null;
  }

  const modeRaw = params.get("mode");
  const exprRaw = params.get("expr");
  if (exprRaw && exprRaw.trim()) {
    const mode = isLabMode(modeRaw) ? modeRaw : "math";
    return {
      version: 1,
      mode,
      origin: { source: "direct" },
      rawLatexExpr: exprRaw.trim(),
    };
  }

  if (isLabMode(modeRaw) && !params.get("snapshot")) {
    return {
      version: 1,
      mode: modeRaw,
      origin: { source: "direct" },
    };
  }

  return null;
}
