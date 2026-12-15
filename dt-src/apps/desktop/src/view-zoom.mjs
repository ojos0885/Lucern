export const MIN_ZOOM_LEVEL = -3;
export const MAX_ZOOM_LEVEL = 5;
export const CONTENT_ZOOM_STOPS = [0.75, 0.8, 0.9, 1, 1.1, 1.25, 1.5, 1.75];

function nearestZoomStopIndex(value) {
  return CONTENT_ZOOM_STOPS.reduce(
    (best, stop, index) =>
      Math.abs(stop - value) < Math.abs(CONTENT_ZOOM_STOPS[best] - value) ? index : best,
    0,
  );
}

/**
 * Own zoom on the application page only; the private shell has a separate view.
 * Persists Windows Ctrl+/Ctrl-/Ctrl+0 and wheel zoom factors across restarts (#2970).
 */
export function createContentZoom(saved, persist = () => {}) {
  let factor = typeof saved === 'number' && Number.isFinite(saved)
    ? CONTENT_ZOOM_STOPS[nearestZoomStopIndex(saved)]
    : 1;
  let current;
  let loaded = false;
  const ready = () => loaded && current && !current.isDestroyed();
  function apply(next) {
    if (!ready()) return;
    current.setZoomFactor(next);
    factor = next;
    persist(next);
  }
  function step(direction) {
    if (!ready()) return;
    const base = typeof current.getZoomFactor === 'function' ? current.getZoomFactor() : factor;
    const idx = Math.max(
      0,
      Math.min(CONTENT_ZOOM_STOPS.length - 1, nearestZoomStopIndex(base) + direction),
    );
    apply(CONTENT_ZOOM_STOPS[idx]);
  }
  return {
    get factor() { return factor; },
    step,
    reset: () => apply(1),
    attach(contents) {
      current = contents;
      loaded = false;
      // Manual mode updates the factor without scaling pixels; isolate rendered zoom to this view.
      contents.setZoomMode?.('isolated');
      contents.on('did-finish-load', () => {
        if (contents !== current || contents.isDestroyed()) return;
        loaded = true;
        contents.setZoomFactor(factor);
      });
      contents.on('zoom-changed', (_event, direction) => {
        if (contents === current) step(direction === 'in' ? 1 : -1);
      });
      contents.on('before-input-event', (event, input) => {
        if (
          contents !== current ||
          !ready() ||
          input.type !== 'keyDown' ||
          !(input.control || input.meta) ||
          input.alt
        ) {
          return;
        }
        if (
          input.code === 'NumpadAdd' ||
          input.key === '+' ||
          input.key === '=' ||
          input.code === 'Equal'
        ) {
          event.preventDefault();
          step(1);
        } else if (
          input.code === 'NumpadSubtract' ||
          input.key === '-' ||
          input.key === '_' ||
          input.code === 'Minus'
        ) {
          event.preventDefault();
          step(-1);
        } else if (
          input.code === 'Numpad0' ||
          input.key === '0' ||
          input.code === 'Digit0'
        ) {
          event.preventDefault();
          apply(1);
        }
      });
    },
  };
}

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
