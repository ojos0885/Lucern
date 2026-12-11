export const MIN_ZOOM_LEVEL = -3;
export const MAX_ZOOM_LEVEL = 5;

function liveWebContents(view) {
  const contents = view?.webContents;
  if (!contents) return null;
  if (typeof contents.isDestroyed === 'function' && contents.isDestroyed()) return null;
  return contents;
}

/**
 * Safely adjusts or resets the active Electron WebContentsView zoom level (WP-09).
 * Avoids TypeErrors when shortcuts fire before `openContent` mounts a view or after teardown.
 */
export function adjustViewZoom(view, deltaOrReset, { min = MIN_ZOOM_LEVEL, max = MAX_ZOOM_LEVEL } = {}) {
  const contents = liveWebContents(view);
  if (!contents) return null;
  if (deltaOrReset === 'reset') {
    contents.setZoomLevel(0);
    return 0;
  }
  const current = Number(contents.getZoomLevel());
  const base = Number.isFinite(current) ? current : 0;
  const next = Math.min(max, Math.max(min, Number((base + Number(deltaOrReset || 0)).toFixed(2))));
  contents.setZoomLevel(next);
  return next;
}

export function reloadViewSafely(view) {
  const contents = liveWebContents(view);
  if (!contents) return false;
  contents.reload();
  return true;
}
