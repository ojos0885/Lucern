/**
 * Fine-grained 60fps reactive store for Lab parameter sliders & draggable tangent points (ADR-LAB-2.0).
 *
 * Designed for `useSyncExternalStore` so high-frequency `pointermove` / slider drags
 * re-render ONLY the subscribed SVG plot leaf and the single active slider readout,
 * leaving `LabWorkspaceShell`, formula editors, and sibling slider cards at 0 re-renders.
 */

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
    commit: () => {
      flush();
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
