/**
 * Fine-grained 60fps reactive store for Lab parameter sliders & draggable tangent points (ADR-LAB-2.0).
 *
 * Designed for `useSyncExternalStore` so high-frequency `pointermove` / slider drags
 * re-render ONLY the subscribed SVG plot leaf and the single active slider readout,
 * leaving `LabWorkspaceShell`, formula editors, and sibling slider cards at 0 re-renders.
 */

import { createContext, useContext, useLayoutEffect, type MutableRefObject } from "react";
import type { MathLabPayload } from "@/lib/math-lab-eval";
import type { ReactiveNotebookPayload } from "@/lib/reactive-notebook-runtime";

type LabSample = {
  state: MathLabPayload | ReactiveNotebookPayload;
  svg: SVGSVGElement | null;
  metrics: Array<{ label: string; value: string }>;
};

export type LabSampler = () => LabSample | null;
export const LabSamplerContext = createContext<MutableRefObject<LabSampler | null> | null>(null);

// Register only committed renders. Dragging never notifies the workspace shell.
export function useLabSampler(sample: LabSampler) {
  const targetRef = useContext(LabSamplerContext);
  useLayoutEffect(() => {
    if (!targetRef) return;
    targetRef.current = sample;
    return () => {
      if (targetRef.current === sample) targetRef.current = null;
    };
  }, [targetRef, sample]);
}

export interface LabLiveSnapshot {
  params: Readonly<Record<string, number>>;
  tangentX: number;
  version: number;
}

export interface LabLiveStore {
  getSnapshot: () => LabLiveSnapshot;
  getParam: (name: string, fallback?: number) => number;
  getTangentX: () => number;
  subscribeAll: (listener: () => void) => () => void;
  subscribeKey: (key: string, listener: () => void) => () => void;
  setParam: (name: string, value: number, options?: { immediate?: boolean }) => void;
  setTangentX: (x: number, options?: { immediate?: boolean }) => void;
  setOnCommit: (cb: ((snapshot: LabLiveSnapshot) => void) | undefined) => void;
  reset: (params: Readonly<Record<string, number>>, tangentX: number) => void;
  flushPending: () => void;
  commit: () => void;
  dispose: () => void;
}

export function createLabLiveStore(
  initialParams: Readonly<Record<string, number>>,
  initialTangentX: number,
  onCommit?: (snapshot: LabLiveSnapshot) => void,
): LabLiveStore {
  let commitHandler = onCommit;
  let params: Record<string, number> = { ...initialParams };
  let tangentX = Number.isFinite(initialTangentX) ? initialTangentX : 0;
  let version = 0;
  let snapshot: LabLiveSnapshot = { params: { ...params }, tangentX, version };

  const allListeners = new Set<() => void>();
  const keyListeners = new Map<string, Set<() => void>>();

  let rafId: number | null = null;
  const dirtyKeys = new Set<string>();
  let allDirty = false;

  const flush = () => {
    rafId = null;
    if (!allDirty && dirtyKeys.size === 0) return;
    version += 1;
    snapshot = { params: { ...params }, tangentX, version };

    const keysToNotify = Array.from(dirtyKeys);
    dirtyKeys.clear();
    const notifyAll = allDirty;
    allDirty = false;

    for (const key of keysToNotify) {
      const listeners = keyListeners.get(key);
      if (listeners) {
        for (const fn of listeners) fn();
      }
    }
    if (notifyAll) {
      for (const fn of allListeners) fn();
    }
  };

  const scheduleFlush = (immediate?: boolean) => {
    if (immediate || typeof window === "undefined" || typeof window.requestAnimationFrame !== "function") {
      if (rafId !== null && typeof window !== "undefined") {
        window.cancelAnimationFrame(rafId);
        rafId = null;
      }
      flush();
      return;
    }
    if (rafId === null) {
      rafId = window.requestAnimationFrame(flush);
    }
  };

  return {
    getSnapshot: () => snapshot,
    getParam: (name: string, fallback = 0) =>
      Object.hasOwn(params, name) && Number.isFinite(params[name])
        ? params[name]
        : fallback,
    getTangentX: () => tangentX,
    subscribeAll: (listener: () => void) => {
      allListeners.add(listener);
      return () => {
        allListeners.delete(listener);
      };
    },
    subscribeKey: (key: string, listener: () => void) => {
      let bucket = keyListeners.get(key);
      if (!bucket) {
        bucket = new Set();
        keyListeners.set(key, bucket);
      }
      bucket.add(listener);
      return () => {
        bucket?.delete(listener);
        if (bucket && bucket.size === 0) keyListeners.delete(key);
      };
    },
    setParam: (name: string, value: number, options?: { immediate?: boolean }) => {
      if (!Number.isFinite(value)) return;
      if (Object.hasOwn(params, name) && params[name] === value) return;
      params[name] = value;
      dirtyKeys.add(`param:${name}`);
      allDirty = true;
      scheduleFlush(options?.immediate);
    },
    setTangentX: (x: number, options?: { immediate?: boolean }) => {
      if (!Number.isFinite(x) || x === tangentX) return;
      tangentX = x;
      dirtyKeys.add("tangentX");
      allDirty = true;
      scheduleFlush(options?.immediate);
    },
    setOnCommit: (cb) => {
      commitHandler = cb;
    },
    reset: (nextParams: Readonly<Record<string, number>>, nextTangentX: number) => {
      params = { ...nextParams };
      tangentX = Number.isFinite(nextTangentX) ? nextTangentX : 0;
      for (const key of keyListeners.keys()) {
        dirtyKeys.add(key);
      }
      allDirty = true;
      scheduleFlush(true);
    },
    flushPending: () => scheduleFlush(true),
    commit: () => {
      scheduleFlush(true);
      commitHandler?.(snapshot);
    },
    dispose: () => {
      if (rafId !== null && typeof window !== "undefined") {
        window.cancelAnimationFrame(rafId);
        rafId = null;
      }
      allListeners.clear();
      keyListeners.clear();
    },
  };
}

type Fields = Record<string, unknown>;
export function isLabObject(value: unknown): value is Fields {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

const text = (v: unknown): v is string => typeof v === "string";
const numeric = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const name = (v: unknown) => text(v) && v.trim().length > 0;
const optionalText = (v: Fields, ...keys: string[]) =>
  keys.every(k => v[k] === undefined || text(v[k]));
const optionalNumbers = (v: Fields, ...keys: string[]) =>
  keys.every(k => v[k] === undefined || numeric(v[k]));
const scalar = (v: unknown) => numeric(v) || text(v);

function controls(value: unknown) {
  return Array.isArray(value) && value.every(c => isLabObject(c) && name(c.name) &&
    optionalText(c, "label", "unit") && numeric(c.min) && numeric(c.max) &&
    numeric(c.step) && c.step > 0 && numeric(c.initial) && c.min <= c.initial && c.initial <= c.max);
}

function plots(items: unknown, valid: (item: Fields) => boolean) {
  return items === undefined || (Array.isArray(items) && items.every(item =>
    isLabObject(item) && optionalText(item, "label", "color") && valid(item)));
}

export function isMathState(v: unknown): v is MathLabPayload {
  if (!isLabObject(v) || !isLabObject(v.view)) return false;
  const { x_min, x_max, y_min, y_max } = v.view;
  if (!numeric(x_min) || !numeric(x_max) || !numeric(y_min) || !numeric(y_max) ||
      x_min >= x_max || y_min >= y_max) return false;
  if (v.params !== undefined && !controls(v.params)) return false;
  if (!plots(v.functions, f => text(f.expr)) ||
      !plots(v.vectors, f => scalar(f.x) && scalar(f.y)) ||
      !plots(v.parametric, f => text(f.x_expr) && text(f.y_expr) && optionalNumbers(f, "t_min", "t_max", "steps")) ||
      !plots(v.polar, f => text(f.r_expr) && optionalNumbers(f, "theta_min", "theta_max", "steps"))) return false;
  for (const item of [v.tangent, v.integral, v.series, v.vector_field, v.matrix]) {
    if (item === undefined) continue;
    if (!isLabObject(item) || !optionalText(item, "expr", "color", "label", "kind", "riemann_rule") ||
        !optionalNumbers(item, "initial_x", "func_index", "from", "to", "riemann_n", "order", "period", "center", "grid") ||
        (item.func_index !== undefined && !Number.isInteger(item.func_index)) ||
        (item.secant_h != null && !numeric(item.secant_h))) return false;
  }
  if (isLabObject(v.vector_field) && (!text(v.vector_field.dx_expr) || !text(v.vector_field.dy_expr))) return false;
  if (isLabObject(v.matrix)) {
    const rows = v.matrix.entries;
    if (!Array.isArray(rows) || rows.length !== 2 ||
        !rows.every(row => Array.isArray(row) && row.length === 2 && row.every(scalar))) return false;
  }
  return true;
}

export function isReactiveState(v: unknown, editing = false): v is ReactiveNotebookPayload {
  if (!isLabObject(v) || !optionalText(v, "title", "summary") || !controls(v.controls) ||
      !Array.isArray(v.cells) || !v.cells.length) return false;
  const ids = new Set<string>();
  return v.cells.every(cell => {
    if (!isLabObject(cell) || !text(cell.id) || !name(cell.id) || ids.has(cell.id) ||
        !name(cell.outputVar) || !optionalText(cell, "title", "code", "expr", "pyCode", "unit", "note")) return false;
    ids.add(cell.id);
    const s = cell.series;
    if (s !== undefined && (!isLabObject(s) || !text(s.expr) || !numeric(s.xMin) || !numeric(s.xMax) ||
        !optionalText(s, "label", "varName") || !optionalNumbers(s, "steps"))) return false;
    if (cell.kind === "pyodide") return editing || name(cell.pyCode) || name(cell.expr);
    return (cell.kind === undefined || cell.kind === "expr") && text(cell.expr) && (editing || name(cell.expr));
  });
}
