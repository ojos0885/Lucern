import {
  compileSafeMathExprDetailed,
  type CompiledMathFn,
} from "@/lib/math-lab-eval";

export interface ReactiveControl {
  name: string;
  label: string;
  min: number;
  max: number;
  step: number;
  initial: number;
  unit?: string;
}

export interface ReactiveNotebookCell {
  id: string;
  title: string;
  code: string;
  outputVar: string;
  expr: string;
  /** Optional v2 hybrid compute mode (`"expr"` default 0ms AST; `"pyodide"` optional WASM cell). */
  kind?: "expr" | "pyodide";
  pyCode?: string;
  unit?: string;
  series?: {
    varName?: string;
    xMin: number;
    xMax: number;
    steps?: number;
    expr: string;
    label?: string;
  };
  note?: string;
}

export interface ReactiveNotebookPayload {
  title?: string;
  summary?: string;
  controls: ReactiveControl[];
  cells: ReactiveNotebookCell[];
}

export type ReactiveNotebookPayloadV2 = ReactiveNotebookPayload;

export interface EvaluatedReactiveCell {
  id: string;
  title: string;
  outputVar: string;
  value: number;
  formattedValue: string;
  dependsOn: string[];
  seriesPoints: Array<{ x: number; y: number }>;
  error?: string;
  inCycle?: boolean;
}

export interface ReactiveEvaluationResult {
  /** Executable sources, including only finite direct Python inputs in evaluation order. */
  pyInputs: Record<string, string>;
  order: string[];
  env: Record<string, number>;
  cells: EvaluatedReactiveCell[];
  hasCycle: boolean;
  cycleCellIds: string[];
  cycleChain: string[];
}

interface CompiledReactiveCell {
  cell: ReactiveNotebookCell;
  exprFn: CompiledMathFn | null;
  exprError?: string;
  seriesFn: CompiledMathFn | null;
  seriesVarName: string;
  seriesSteps: number;
  pythonDeps: string[];
  dependsOn: string[];
}

export interface CompiledReactiveNotebook {
  payload: ReactiveNotebookPayload;
  evalOrder: string[];
  cellsById: ReadonlyMap<string, CompiledReactiveCell>;
  displayOrderIds: string[];
  hasCycle: boolean;
  cycleCellIds: string[];
  cycleChain: string[];
}

function findCycleChain(
  cycleIds: Set<string>,
  parentsByCell: Map<string, Set<string>>,
  cellById: Map<string, ReactiveNotebookCell>,
): string[] {
  if (cycleIds.size === 0) return [];
  // Build forward dependency edges (u -> v means v depends on u) within cycleIds
  const adj = new Map<string, string[]>();
  for (const id of cycleIds) adj.set(id, []);
  for (const id of cycleIds) {
    for (const parent of parentsByCell.get(id) ?? []) {
      if (cycleIds.has(parent)) {
        adj.get(parent)?.push(id);
      }
    }
  }
  const visited = new Set<string>();
  const stack: string[] = [];
  const inStack = new Map<string, number>();

  const dfs = (u: string): string[] | null => {
    visited.add(u);
    inStack.set(u, stack.length);
    stack.push(u);
    for (const v of adj.get(u) ?? []) {
      const idx = inStack.get(v);
      if (idx !== undefined) {
        const loop = [...stack.slice(idx), v];
        return loop.map((cid) => cellById.get(cid)?.outputVar || cid);
      }
      if (!visited.has(v)) {
        const found = dfs(v);
        if (found) return found;
      }
    }
    stack.pop();
    inStack.delete(u);
    return null;
  };

  for (const id of cycleIds) {
    if (!visited.has(id)) {
      const found = dfs(id);
      if (found) return found;
    }
  }
  return Array.from(cycleIds).map((cid) => cellById.get(cid)?.outputVar || cid);
}

/**
 * Stage 1 (Compile once per formula/topology edit):
 * - Compiles every cell expression & series expression via the hardened AST compiler.
 * - Extracts free variables directly from the AST (eliminating stateful `/g` regex bugs).
 * - Excludes `series.varName` from dependency edges so local sweep variables never shadow
 *   an upstream cell's `outputVar` to create false cycles.
 * - Runs Kahn topological sort and reports exact `cycleCellIds` and `cycleChain`.
 */
export function compileReactiveNotebook(
  payload: ReactiveNotebookPayload,
): CompiledReactiveNotebook {
  const controlNames = new Set((payload.controls ?? []).map((c) => c.name));
  const cells = payload.cells ?? [];
  const cellById = new Map<string, ReactiveNotebookCell>();
  const producerByVar = new Map<string, string>();

  for (const cell of cells) {
    cellById.set(cell.id, cell);
    if (cell.outputVar) {
      producerByVar.set(cell.outputVar, cell.id);
    }
  }

  const compiledMap = new Map<string, CompiledReactiveCell>();
  const cellParents = new Map<string, Set<string>>();

  for (const cell of cells) {
    const isPyodide = cell.kind === "pyodide";
    const exprCompiled = !isPyodide
      ? compileSafeMathExprDetailed(cell.expr || "")
      : null;

    const seriesVarName = cell.series?.varName || "x";
    const seriesCompiled =
      cell.series && cell.series.expr
        ? compileSafeMathExprDetailed(cell.series.expr)
        : null;

    const deps = new Set<string>();
    const parents = new Set<string>();

    const registerIdent = (
      ident: string,
      ignoreVar?: string,
      allowSelfOutput = false,
    ) => {
      if (ignoreVar && ident === ignoreVar) return;
      if (controlNames.has(ident)) {
        deps.add(ident);
      } else if (producerByVar.has(ident)) {
        const producerId = producerByVar.get(ident)!;
        if (producerId !== cell.id) {
          deps.add(ident);
          parents.add(producerId);
        } else if (!allowSelfOutput) {
          // Direct self-reference in the cell's own scalar formula forms a 1-node cycle.
          // Series plots run AFTER cell.expr computes cell.outputVar, so self-output is valid there.
          deps.add(ident);
          parents.add(cell.id);
        }
      }
    };

    const registerShadowedConsts = (
      rawSource: string,
      ignoreVar?: string,
      allowSelfOutput = false,
    ) => {
      if (!rawSource) return;
      for (const name of ["pi", "e", "tau"] as const) {
        if (
          (controlNames.has(name) || producerByVar.has(name)) &&
          new RegExp(`\\b${name}\\b`).test(rawSource)
        ) {
          registerIdent(name, ignoreVar, allowSelfOutput);
        }
      }
    };

    if (exprCompiled && exprCompiled.ok) {
      for (const ident of exprCompiled.freeVars) {
        registerIdent(ident);
      }
      registerShadowedConsts(cell.expr || "");
    } else if (isPyodide) {
      // For optional Pyodide cells, track referenced controls & upstream outputVars cleanly
      const tokenMatches = (cell.pyCode || cell.expr || "").match(/[A-Za-z_][A-Za-z0-9_]*/g) ?? [];
      for (const ident of tokenMatches) {
        if (ident !== cell.outputVar) registerIdent(ident);
      }
    }

    // A series-only dependency redraws its plot without running Python again.
    const pythonDeps = isPyodide ? Array.from(deps) : [];
    if (seriesCompiled && seriesCompiled.ok) {
      for (const ident of seriesCompiled.freeVars) {
        registerIdent(ident, seriesVarName, true);
      }
      registerShadowedConsts(cell.series?.expr || "", seriesVarName, true);
    }

    cellParents.set(cell.id, parents);
    compiledMap.set(cell.id, {
      cell,
      pythonDeps,
      exprFn: exprCompiled && exprCompiled.ok ? exprCompiled.fn : null,
      exprError:
        exprCompiled && !exprCompiled.ok ? exprCompiled.error.message : undefined,
      seriesFn: seriesCompiled && seriesCompiled.ok ? seriesCompiled.fn : null,
      seriesVarName,
      seriesSteps: Math.max(
        8,
        Math.min(80, Math.round(cell.series?.steps ?? 36)),
      ),
      dependsOn: Array.from(deps),
    });
  }

  // Kahn topological sort
  const inDegree = new Map<string, number>();
  const children = new Map<string, string[]>();
  for (const cell of cells) {
    const parents = cellParents.get(cell.id) ?? new Set<string>();
    inDegree.set(cell.id, parents.size);
    for (const p of parents) {
      const list = children.get(p) ?? [];
      list.push(cell.id);
      children.set(p, list);
    }
  }

  const queue: string[] = cells
    .filter((c) => (inDegree.get(c.id) ?? 0) === 0)
    .map((c) => c.id);
  const order: string[] = [];
  while (queue.length > 0) {
    const id = queue.shift()!;
    order.push(id);
    for (const child of children.get(id) ?? []) {
      const nextDeg = (inDegree.get(child) ?? 1) - 1;
      inDegree.set(child, nextDeg);
      if (nextDeg === 0) queue.push(child);
    }
  }

  const orderedSet = new Set(order);
  const cycleCellIds = cells
    .filter((c) => !orderedSet.has(c.id))
    .map((c) => c.id);
  const hasCycle = cycleCellIds.length > 0;
  const cycleChain = hasCycle
    ? findCycleChain(new Set(cycleCellIds), cellParents, cellById)
    : [];
  const evalOrder = hasCycle ? cells.map((c) => c.id) : order;

  return {
    payload,
    evalOrder,
    cellsById: compiledMap,
    displayOrderIds: cells.map((c) => c.id),
    hasCycle,
    cycleCellIds,
    cycleChain,
  };
}

function pythonSource(cell: ReactiveNotebookCell, deps: string[], env: Record<string, number>) {
  const inputs: Record<string, number> = Object.create(null);
  for (const key of deps) {
    if (!Number.isFinite(env[key])) return null; // An upstream result is still pending.
    inputs[key] = env[key];
  }
  const code = (cell.pyCode || cell.expr || "").trim();
  if (!code) return null;
  return [
    "import json as _j",
    `locals().update(_j.loads(${JSON.stringify(JSON.stringify(inputs))}))`,
    code.includes("\n") || code.includes("=") ? code : `${cell.outputVar} = (${code})`,
    `print(float(${cell.outputVar}))`,
  ].join("\n");
}

function formatNumericValue(numVal: number): string {
  return Math.abs(numVal) >= 1000
    ? numVal.toFixed(1)
    : numVal.toFixed(4).replace(/\.?0+$/, "");
}

/**
 * Stage 2 (Hot path during 60fps slider drag — ZERO expression recompilations):
 * Evaluates a pre-compiled reactive notebook with fresh control values and optional
 * cached Pyodide cell overrides (`externalOutputs`).
 */
export function evaluateCompiledNotebook(
  compiled: CompiledReactiveNotebook,
  controlValues: Readonly<Record<string, number>>,
  externalOutputs?: Readonly<
    Record<string, { source?: string; value?: number; seriesPoints?: Array<{ x: number; y: number }>; error?: string }>
  >,
): ReactiveEvaluationResult {
  const env: Record<string, number> = Object.create(null);
  for (const ctrl of compiled.payload.controls ?? []) {
    const val = Object.hasOwn(controlValues, ctrl.name)
      ? controlValues[ctrl.name]
      : undefined;
    env[ctrl.name] =
      typeof val === "number" && Number.isFinite(val) ? val : ctrl.initial;
  }

  const cycleSet = new Set(compiled.cycleCellIds);
  const evaluatedMap = new Map<string, EvaluatedReactiveCell>();
  const pyInputs: Record<string, string> = Object.create(null);
  // Pre-allocated scratch env for series sampling (zero spread allocation per sample)
  const sampleEnv: Record<string, number> = Object.create(null);

  for (const id of compiled.evalOrder) {
    const entry = compiled.cellsById.get(id);
    if (!entry) continue;
    const { cell } = entry;
    const inCycle = cycleSet.has(id);

    let ok = false;
    let numVal = 0;
    let error: string | undefined;
    const seriesPoints: Array<{ x: number; y: number }> = [];

    if (inCycle) {
      error = "cycle_detected";
    } else if (cell.kind === "pyodide") {
      const source = pythonSource(cell, entry.pythonDeps, env);
      if (source) pyInputs[id] = source;
      const cached = externalOutputs && Object.hasOwn(externalOutputs, id) ? externalOutputs[id] : undefined;
      const ext = cached?.source === undefined || cached.source === source ? cached : undefined;
      if (ext?.error) {
        error = ext.error;
      } else if (typeof ext?.value === "number" && Number.isFinite(ext.value)) {
        ok = true;
        numVal = ext.value;
      } else {
        error = "awaiting_pyodide_run";
      }
      if (ext?.seriesPoints?.length) {
        for (const pt of ext.seriesPoints) {
          if (Number.isFinite(pt.x) && Number.isFinite(pt.y)) {
            seriesPoints.push({ x: pt.x, y: pt.y });
          }
        }
      }
    } else if (entry.exprFn) {
      const rawVal = entry.exprFn(env);
      if (Number.isFinite(rawVal)) {
        ok = true;
        numVal = rawVal;
      } else {
        error = "expression_eval_error";
      }
    } else {
      error = entry.exprError || "expression_eval_error";
    }

    if (cell.outputVar && ok) {
      env[cell.outputVar] = numVal;
    }

    if (!inCycle && cell.series && entry.seriesFn) {
      for (const k of Object.keys(sampleEnv)) {
        delete sampleEnv[k];
      }
      for (const k of Object.keys(env)) {
        sampleEnv[k] = env[k];
      }
      const steps = entry.seriesSteps;
      const varName = entry.seriesVarName;
      const span = cell.series.xMax - cell.series.xMin;
      for (let idx = 0; idx <= steps; idx += 1) {
        const xv = cell.series.xMin + (span * idx) / steps;
        sampleEnv[varName] = xv;
        const yv = entry.seriesFn(sampleEnv);
        if (Number.isFinite(yv)) {
          seriesPoints.push({ x: xv, y: yv });
        }
      }
    }

    evaluatedMap.set(id, {
      id: cell.id,
      title: cell.title,
      outputVar: cell.outputVar,
      value: numVal,
      formattedValue: ok ? formatNumericValue(numVal) : "NaN",
      dependsOn: entry.dependsOn,
      seriesPoints,
      error,
      inCycle,
    });
  }

  // Convert null-prototype env to plain object for caller serialization safety
  const plainEnv: Record<string, number> = { ...env };
  const orderedDisplay = compiled.displayOrderIds
    .map((id) => evaluatedMap.get(id))
    .filter((item): item is EvaluatedReactiveCell => Boolean(item));

  return {
    pyInputs,
    order: compiled.evalOrder,
    env: plainEnv,
    cells: orderedDisplay,
    hasCycle: compiled.hasCycle,
    cycleCellIds: compiled.cycleCellIds,
    cycleChain: compiled.cycleChain,
  };
}

/**
 * Convenience single-call wrapper (backward compatible with existing callers and tests).
 */
export function evaluateReactiveNotebook(
  payload: ReactiveNotebookPayload,
  controlValues: Record<string, number>,
): ReactiveEvaluationResult {
  const compiled = compileReactiveNotebook(payload);
  return evaluateCompiledNotebook(compiled, controlValues);
}

const PROMPT_LABELS = {
  zh: {
    defaultTitle: "响应式 STEM 实验",
    build: (title: string, paramsSummary: string, outputsSummary: string) =>
      `我在「${title}」实验台将参数调到 (${paramsSummary})，得到响应式推导结果 (${outputsSummary})。请结合这些数值变化，帮我剖析背后的关键机理与极限趋势。`,
  },
  en: {
    defaultTitle: "Reactive STEM Lab",
    build: (title: string, paramsSummary: string, outputsSummary: string) =>
      `In the "${title}" reactive lab with (${paramsSummary}), the cells evaluated to (${outputsSummary}). Please explain the key mechanism and limiting behavior behind these results.`,
  },
} as const;

export function buildReactiveNotebookFollowupPrompt(
  payload: ReactiveNotebookPayload,
  controlValues: Record<string, number>,
  result: ReactiveEvaluationResult,
  zh: boolean,
): string {
  const paramsSummary = (payload.controls ?? [])
    .map((c) => `${c.name}=${(controlValues[c.name] ?? c.initial).toFixed(2)}`)
    .join(", ");
  const outputsSummary = result.cells
    .map((c) => `${c.outputVar}=${c.formattedValue}`)
    .join(", ");
  const copy = PROMPT_LABELS[zh ? "zh" : "en"];
  const title = payload.title || copy.defaultTitle;
  return copy.build(title, paramsSummary, outputsSummary);
}
