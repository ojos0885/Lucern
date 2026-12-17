/**
 * Shared-process secondary-screen Pop-out window manager (Boost #5).
 *
 * - Shares the exact same Electron session partition & local backend connection as the
 *   main window (zero extra Python/Node backend processes, < 50 MB incremental RAM).
 * - Persists pop-out window bounds via `window-bounds.mjs` and automatically places the
 *   first pop-out on a connected secondary monitor when available.
 * - Supports opening current study page in pop-out, focusing active pop-out, and merging
 *   all pop-out windows back into the main window.
 */

import { performance } from 'node:perf_hooks';
import {
  attachWindowBoundsPersistence,
  loadWindowBounds,
  resolveRestoredBounds,
} from './window-bounds.mjs';

const DEFAULT_POPOUT_SIZE = Object.freeze({ width: 1120, height: 780 });
const MAX_POPOUT_WINDOWS = 3;

/**
 * Strictly normalize a requested pop-out path or local URL against `contentOrigin`.
 * Blocks external origins, protocol-relative URLs, `file://`, and `javascript:`.
 */
export function normalizePopoutTarget(rawTarget, contentOrigin) {
  if (!contentOrigin || typeof contentOrigin !== 'string') return null;
  let originUrl;
  try {
    originUrl = new URL(contentOrigin);
  } catch {
    return null;
  }

  const raw = typeof rawTarget === 'string' ? rawTarget.trim() : '';
  if (!raw) {
    return { path: '/chat', url: new URL('/chat', originUrl).href };
  }

  // Reject protocol-relative //evil.com and control chars
  if (raw.startsWith('//') || /[\0\r\n]/.test(raw)) {
    return null;
  }

  let resolved;
  try {
    resolved = raw.startsWith('/')
      ? new URL(raw, originUrl)
      : new URL(raw);
  } catch {
    return null;
  }

  if (resolved.origin !== originUrl.origin) {
    return null;
  }
  if (resolved.protocol !== 'http:' && resolved.protocol !== 'https:') {
    return null;
  }

  return {
    path: `${resolved.pathname}${resolved.search}${resolved.hash}`,
    url: resolved.href,
  };
}

/**
 * Pick smart initial bounds for a pop-out window:
 * 1. If saved bounds exist and are on-screen, honor them (clamped via `resolveRestoredBounds`).
 * 2. Otherwise, if a secondary monitor is connected, center the pop-out on that secondary display.
 * 3. Otherwise, offset slightly from the main window inside the primary display workArea.
 */
export function resolveInitialPopoutBounds({ savedBounds, displays = [], mainBounds = null } = {}) {
  const validDisplays = Array.isArray(displays) ? displays : [];
  if (savedBounds && Number.isFinite(savedBounds.x) && Number.isFinite(savedBounds.y)) {
    return resolveRestoredBounds(savedBounds, validDisplays);
  }

  const width = savedBounds?.width ?? DEFAULT_POPOUT_SIZE.width;
  const height = savedBounds?.height ?? DEFAULT_POPOUT_SIZE.height;

  if (validDisplays.length > 1) {
    // Find which display currently holds the main window center
    let mainDisplayIndex = 0;
    if (mainBounds && Number.isFinite(mainBounds.x) && Number.isFinite(mainBounds.y)) {
      const cx = mainBounds.x + (mainBounds.width ?? 0) / 2;
      const cy = mainBounds.y + (mainBounds.height ?? 0) / 2;
      const found = validDisplays.findIndex(d => {
        const b = d?.bounds;
        return b && cx >= b.x && cx < b.x + b.width && cy >= b.y && cy < b.y + b.height;
      });
      if (found >= 0) mainDisplayIndex = found;
    }
    const secondary = validDisplays.find((_, idx) => idx !== mainDisplayIndex);
    const area = secondary?.workArea ?? secondary?.bounds;
    if (area) {
      const w = Math.min(width, Math.max(900, area.width - 40));
      const h = Math.min(height, Math.max(620, area.height - 40));
      return {
        x: Math.round(area.x + Math.max(0, (area.width - w) / 2)),
        y: Math.round(area.y + Math.max(0, (area.height - h) / 2)),
        width: w,
        height: h,
        maximized: false,
      };
    }
  }

  const primary = validDisplays[0]?.workArea ?? validDisplays[0]?.bounds;
  if (primary) {
    const w = Math.min(width, Math.max(900, primary.width - 40));
    const h = Math.min(height, Math.max(620, primary.height - 40));
    const baseX = Number.isFinite(mainBounds?.x) ? mainBounds.x + 36 : primary.x + Math.round((primary.width - w) / 2);
    const baseY = Number.isFinite(mainBounds?.y) ? mainBounds.y + 36 : primary.y + Math.round((primary.height - h) / 2);
    return resolveRestoredBounds({ x: baseX, y: baseY, width: w, height: h, maximized: false }, validDisplays);
  }

  return { width, height, maximized: false };
}

export function createPopoutManager({
  BrowserWindow,
  screen,
  boundsFile,
  preloadPath,
  icon,
  partition,
  getContentOrigin = () => '',
  getMainWindow = () => null,
  getMainCurrentPath = () => '/chat',
  getBackgroundColor = () => '#f7f5f0',
  focusMainWindow = () => {},
  navigateMainWindow = () => {},
  onAttachWebContents = () => {},
  maxPopouts = MAX_POPOUT_WINDOWS,
} = {}) {
  let nextId = 1;
  let focusSeq = 0;
  /** @type {Map<string, { id: string, window: any, path: string, createdAt: number, lastFocusedAt: number, focusOrder: number }>} */
  const popouts = new Map();
  let disposed = false;

  function markFocused(entry) {
    entry.lastFocusedAt = Date.now();
    entry.focusOrder = ++focusSeq;
  }

  function pruneDestroyed() {
    for (const [id, entry] of popouts) {
      if (!entry.window || entry.window.isDestroyed?.()) {
        popouts.delete(id);
      }
    }
  }

  function currentRouteOf(win, fallbackPath = '/chat') {
    try {
      const url = win?.webContents?.getURL?.();
      if (!url) return fallbackPath;
      const parsed = new URL(url);
      return `${parsed.pathname}${parsed.search}${parsed.hash}` || fallbackPath;
    } catch {
      return fallbackPath;
    }
  }

  function getPopoutWindowForContents(contents) {
    if (!contents) return null;
    pruneDestroyed();
    for (const entry of popouts.values()) {
      if (entry.window?.webContents === contents && !entry.window.isDestroyed?.()) {
        return entry.window;
      }
    }
    return null;
  }

  function isPopoutWebContents(contents) {
    return Boolean(getPopoutWindowForContents(contents));
  }

  function listPopouts() {
    pruneDestroyed();
    return [...popouts.values()]
      .sort((a, b) => b.focusOrder - a.focusOrder)
      .map(entry => ({
        id: entry.id,
        path: currentRouteOf(entry.window, entry.path),
        title: entry.window.getTitle?.() || 'Lucern',
        focused: Boolean(entry.window.isFocused?.()),
      }));
  }

  function focusEntry(entry) {
    if (!entry?.window || entry.window.isDestroyed?.()) return false;
    if (entry.window.isMinimized?.()) entry.window.restore?.();
    if (typeof entry.window.show === 'function') entry.window.show();
    if (typeof entry.window.focus === 'function') entry.window.focus();
    markFocused(entry);
    return true;
  }

  function focusPopout(id) {
    pruneDestroyed();
    if (popouts.size === 0) {
      return { ok: false, focused: false, count: 0 };
    }
    const target = id && popouts.has(id)
      ? popouts.get(id)
      : [...popouts.values()].sort((a, b) => b.focusOrder - a.focusOrder)[0];
    const focused = focusEntry(target);
    return { ok: focused, focused, id: target?.id ?? null, count: popouts.size };
  }

  async function openPopout(rawTargetPath) {
    if (disposed) return { ok: false, reason: 'disposed' };
    if (!BrowserWindow) return { ok: false, reason: 'window_unavailable' };
    pruneDestroyed();

    const origin = getContentOrigin();
    const target = normalizePopoutTarget(rawTargetPath || getMainCurrentPath(), origin);
    if (!target) {
      return { ok: false, reason: 'invalid_target' };
    }

    // Reuse an existing pop-out already showing the exact same route
    for (const entry of popouts.values()) {
      if (currentRouteOf(entry.window, entry.path) === target.path) {
        focusEntry(entry);
        return { ok: true, id: entry.id, path: target.path, reused: true, openDurationMs: 0 };
      }
    }

    // Enforce bounded pop-out window count to preserve memory redline (< 50 MB / popout)
    if (popouts.size >= maxPopouts) {
      const oldest = [...popouts.values()].sort((a, b) => a.focusOrder - b.focusOrder)[0];
      if (oldest && !oldest.window.isDestroyed?.()) {
        const t0 = performance.now();
        try {
          await oldest.window.loadURL(target.url);
        } catch {
          return { ok: false, reason: 'load_failed' };
        }
        oldest.path = target.path;
        focusEntry(oldest);
        return {
          ok: true,
          id: oldest.id,
          path: target.path,
          reused: true,
          openDurationMs: Math.round((performance.now() - t0) * 100) / 100,
        };
      }
    }

    const t0 = performance.now();
    const displays = screen?.getAllDisplays?.() ?? [];
    const mainWin = getMainWindow();
    const mainBounds = mainWin && !mainWin.isDestroyed?.() ? mainWin.getBounds?.() : null;
    const saved = boundsFile ? await loadWindowBounds(boundsFile, displays).catch(() => null) : null;
    // Only use saved bounds if a persisted file actually supplied x/y; otherwise place smartly on secondary display
    const initialBounds = resolveInitialPopoutBounds({
      savedBounds: saved && Number.isFinite(saved.x) ? saved : null,
      displays,
      mainBounds,
    });

    const id = `popout-${nextId++}`;
    const webPreferences = {
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      webSecurity: true,
      ...(partition ? { partition } : {}),
      ...(preloadPath ? { preload: preloadPath } : {}),
      additionalArguments: [`--lucern-window=${process.platform}:false`, '--lucern-popout=true'],
    };

    const popWin = new BrowserWindow({
      title: 'Lucern · Secondary Window',
      width: initialBounds.width,
      height: initialBounds.height,
      ...(Number.isFinite(initialBounds.x) && Number.isFinite(initialBounds.y)
        ? { x: initialBounds.x, y: initialBounds.y }
        : {}),
      minWidth: 760,
      minHeight: 540,
      show: false,
      autoHideMenuBar: true,
      backgroundColor: getBackgroundColor(),
      ...(icon ? { icon } : {}),
      webPreferences,
    });

    popWin.setMenuBarVisibility?.(false);
    popWin.removeMenu?.();
    if (Number.isFinite(initialBounds.x) && Number.isFinite(initialBounds.y)) {
      // Re-apply explicit DIP bounds after construction to defeat Windows mixed-DPI secondary display scaling bug.
      popWin.setBounds?.({
        x: initialBounds.x,
        y: initialBounds.y,
        width: initialBounds.width,
        height: initialBounds.height,
      });
    }

    const entry = {
      id,
      window: popWin,
      path: target.path,
      createdAt: Date.now(),
      lastFocusedAt: Date.now(),
      focusOrder: ++focusSeq,
    };
    popouts.set(id, entry);

    if (boundsFile) {
      attachWindowBoundsPersistence(popWin, boundsFile);
    }

    popWin.on('focus', () => {
      markFocused(entry);
      if (!popWin.isDestroyed?.() && !popWin.webContents?.isDestroyed?.()) {
        popWin.webContents.send?.('desktop:window-focus');
      }
    });
    popWin.on('closed', () => {
      popouts.delete(id);
    });

    try {
      onAttachWebContents(popWin.webContents, popWin);
    } catch {}

    try {
      await popWin.loadURL(target.url);
    } catch {
      popouts.delete(id);
      try {
        if (!popWin.isDestroyed?.()) popWin.destroy();
      } catch {}
      return { ok: false, reason: 'load_failed' };
    }
    if (popWin.isDestroyed?.() || disposed) {
      popouts.delete(id);
      return { ok: false, reason: disposed ? 'disposed' : 'window_closed' };
    }
    if (initialBounds.maximized) popWin.maximize?.();
    popWin.show?.();
    popWin.focus?.();

    const openDurationMs = Math.round((performance.now() - t0) * 100) / 100;
    return {
      ok: true,
      id,
      path: target.path,
      reused: false,
      openDurationMs,
      bounds: initialBounds,
    };
  }

  function mergeAllPopouts({ navigateMain = true } = {}) {
    pruneDestroyed();
    const sorted = [...popouts.values()].sort((a, b) => b.focusOrder - a.focusOrder);
    const mergedCount = sorted.length;
    const lastPath = sorted[0] ? currentRouteOf(sorted[0].window, sorted[0].path) : null;

    for (const entry of sorted) {
      popouts.delete(entry.id);
      try {
        if (entry.window && !entry.window.isDestroyed?.()) {
          entry.window.destroy();
        }
      } catch {}
    }

    try { focusMainWindow(); } catch {}
    if (navigateMain && lastPath && lastPath !== getMainCurrentPath()) {
      try { navigateMainWindow(lastPath); } catch {}
    }
    return { ok: true, mergedCount, lastPath };
  }

  function disposeAll() {
    disposed = true;
    for (const entry of [...popouts.values()]) {
      popouts.delete(entry.id);
      try {
        if (entry.window && !entry.window.isDestroyed?.()) {
          entry.window.destroy();
        }
      } catch {}
    }
  }

  return {
    openPopout,
    focusPopout,
    mergeAllPopouts,
    listPopouts,
    isPopoutWebContents,
    getPopoutWindowForContents,
    disposeAll,
  };
}
