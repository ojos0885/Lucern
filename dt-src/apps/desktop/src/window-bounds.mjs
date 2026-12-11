import { mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import path from 'node:path';

export const DEFAULT_WINDOW_BOUNDS = Object.freeze({
  width: 1360,
  height: 920,
  maximized: false,
});

const MIN_WIDTH = 900;
const MIN_HEIGHT = 620;

/**
 * Clamp and validate saved window bounds against currently connected displays
 * so unplugging a secondary monitor never strands the Lucern window off-screen.
 */
export function resolveRestoredBounds(saved, displays = []) {
  const fallback = { width: DEFAULT_WINDOW_BOUNDS.width, height: DEFAULT_WINDOW_BOUNDS.height, maximized: false };
  if (!saved || typeof saved !== 'object') return fallback;

  const width = Number.isFinite(saved.width) ? Math.max(MIN_WIDTH, Math.round(saved.width)) : fallback.width;
  const height = Number.isFinite(saved.height) ? Math.max(MIN_HEIGHT, Math.round(saved.height)) : fallback.height;
  const maximized = Boolean(saved.maximized);
  const hasPos = Number.isFinite(saved.x) && Number.isFinite(saved.y);
  if (!hasPos) return { width, height, maximized };

  const x = Math.round(saved.x);
  const y = Math.round(saved.y);
  if (!Array.isArray(displays) || displays.length === 0) {
    return { x, y, width, height, maximized };
  }

  // Require at least a 120x80 corner of the window to remain inside some connected display's workArea.
  const visible = displays.some((display) => {
    const area = display?.workArea ?? display?.bounds;
    if (!area) return false;
    const overlapX = Math.min(x + width, area.x + area.width) - Math.max(x, area.x);
    const overlapY = Math.min(y + height, area.y + area.height) - Math.max(y, area.y);
    return overlapX >= 120 && overlapY >= 80;
  });

  if (!visible) {
    const primary = displays[0]?.workArea ?? displays[0]?.bounds;
    if (primary) {
      return {
        width: Math.min(width, Math.max(MIN_WIDTH, primary.width)),
        height: Math.min(height, Math.max(MIN_HEIGHT, primary.height)),
        maximized,
      };
    }
    return { width, height, maximized };
  }
  return { x, y, width, height, maximized };
}

/**
 * Map Lucern's saved `interface.json` theme preference to Electron's `nativeTheme.themeSource`
 * so the Windows native titlebar & frame immediately follow Light / Dark / System mode.
 */
export function resolveNativeThemeSource(savedTheme) {
  const raw = String(savedTheme || '').trim().toLowerCase();
  if (raw === 'dark' || raw === 'midnight' || raw === 'obsidian') return 'dark';
  if (raw === 'system') return 'system';
  return 'light';
}

export async function loadWindowBounds(filePath, displays = []) {
  try {
    const raw = JSON.parse(await readFile(filePath, 'utf8'));
    return resolveRestoredBounds(raw, displays);
  } catch {
    return { width: DEFAULT_WINDOW_BOUNDS.width, height: DEFAULT_WINDOW_BOUNDS.height, maximized: false };
  }
}

export async function saveWindowBounds(filePath, bounds) {
  try {
    await mkdir(path.dirname(filePath), { recursive: true });
    const tmp = `${filePath}.tmp`;
    await writeFile(tmp, JSON.stringify(bounds, null, 2), 'utf8');
    await rename(tmp, filePath);
  } catch {
    // Non-fatal persistence skip
  }
}

/**
 * Attach debounced resize/move/maximize listeners to persist main window geometry.
 */
export function attachWindowBoundsPersistence(win, filePath, options = {}) {
  const shouldPersist = typeof options?.shouldPersist === 'function' ? options.shouldPersist : () => true;
  let timer = null;
  const capture = () => {
    if (!win || win.isDestroyed() || !shouldPersist()) return;
    const maximized = Boolean(win.isMaximized?.());
    const rect = maximized && typeof win.getNormalBounds === 'function'
      ? win.getNormalBounds()
      : win.getBounds?.();
    if (!rect || !Number.isFinite(rect.width) || !Number.isFinite(rect.height)) return;
    const payload = {
      x: Math.round(rect.x),
      y: Math.round(rect.y),
      width: Math.max(MIN_WIDTH, Math.round(rect.width)),
      height: Math.max(MIN_HEIGHT, Math.round(rect.height)),
      maximized,
    };
    void saveWindowBounds(filePath, payload);
  };
  const schedule = () => {
    if (!shouldPersist()) return;
    if (timer) clearTimeout(timer);
    timer = setTimeout(capture, 250);
  };
  win.on('resize', schedule);
  win.on('move', schedule);
  win.on('maximize', capture);
  win.on('unmaximize', capture);
  win.on('close', capture);
}
