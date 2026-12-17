/**
 * On-demand Mathpix-style screen capture & lightweight floating result controller.
 *
 * Memory redline (< 25 MB idle/tray):
 * - Zero overlay or result BrowserWindows exist while idle or minimized to tray.
 * - All overlay windows and full-screen `nativeImage` buffers are destroyed/released
 *   immediately after selection completes or cancels.
 * - Closing the floating result widget destroys its BrowserWindow and clears buffers.
 */

import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  computeDisplayCaptureSize,
  computeFloatingWidgetBounds,
  computePhysicalCropRect,
} from './capture-geometry.mjs';
import {
  LATEX_DELIMITER_MODES,
  formatLatexWithDelimiter,
  recognizeCapturedImage,
} from './capture-ocr.mjs';

const SRC_DIR = path.dirname(fileURLToPath(import.meta.url));
const OVERLAY_HTML = path.join(SRC_DIR, 'capture-overlay.html');
const OVERLAY_PRELOAD = path.join(SRC_DIR, 'capture-overlay-preload.cjs');
const RESULT_HTML = path.join(SRC_DIR, 'capture-result.html');
const RESULT_PRELOAD = path.join(SRC_DIR, 'capture-result-preload.cjs');

function buildFormattedMap(coreLatex) {
  const out = {};
  for (const mode of LATEX_DELIMITER_MODES) {
    out[mode] = formatLatexWithDelimiter(coreLatex, mode);
  }
  return out;
}

export function createCaptureManager({
  BrowserWindow,
  screen,
  desktopCapturer,
  clipboard,
  nativeImage,
  ipcMain,
  getLanguage = () => 'zh',
  getTheme = () => 'light',
  getRuntimeHome = () => '',
  getBackendOrigin = () => '',
  getFetchImpl = () => globalThis.fetch,
  getTargetWebContents = () => null,
  focusMainWindow = () => {},
  navigateMainWindow = () => {},
  approveFile = () => {},
  recognizeFn = recognizeCapturedImage,
  handoffDeliveryTimeoutMs = 1200,
  onError = () => {},
} = {}) {
  let active = false;
  let overlayWindows = [];
  let displayCaptures = new Map(); // displayId -> { display, image } (cleared immediately after crop!)
  let resultWindow = null;
  let resultPinned = false;
  let blurDismissTimer = null;
  let activePngBuffer = null;
  let activeCapturePayload = null;
  let pendingHandoff = null;
  let cancelPendingHandoffDelivery = null;
  let listenersRegistered = false;
  let ipcCleanup = [];
  let disposed = false;

  function clearPendingHandoffDelivery() {
    if (typeof cancelPendingHandoffDelivery === 'function') {
      const cancel = cancelPendingHandoffDelivery;
      cancelPendingHandoffDelivery = null;
      try { cancel(); } catch {}
    }
  }

  function releaseScreenCaptures() {
    displayCaptures.clear();
  }

  function destroyOverlays() {
    const wins = overlayWindows;
    overlayWindows = [];
    for (const win of wins) {
      try {
        if (win && !win.isDestroyed?.()) win.destroy();
      } catch {}
    }
  }

  function destroyResultWindow() {
    clearTimeout(blurDismissTimer);
    blurDismissTimer = null;
    resultPinned = false;
    activePngBuffer = null;
    activeCapturePayload = null;
    const win = resultWindow;
    resultWindow = null;
    if (win && !win.isDestroyed?.()) {
      try {
        win.destroy();
      } catch {}
    }
  }

  function cancelActiveCapture() {
    active = false;
    destroyOverlays();
    releaseScreenCaptures();
  }

  function findSourceForDisplay(sources, display, index) {
    if (!Array.isArray(sources) || sources.length === 0) return null;
    const byId = sources.find(s => String(s.display_id || '') === String(display.id));
    if (byId) return byId;
    return sources[index] ?? sources[0];
  }

  async function openResultWidget(selectionRect, display, pngBuffer) {
    destroyResultWindow();
    activePngBuffer = pngBuffer;
    const imageDataUrl = `data:image/png;base64,${pngBuffer.toString('base64')}`;
    const bounds = computeFloatingWidgetBounds(selectionRect, display);

    resultWindow = new BrowserWindow({
      x: bounds.x,
      y: bounds.y,
      width: bounds.width,
      height: bounds.height,
      frame: false,
      transparent: true,
      resizable: false,
      minimizable: false,
      maximizable: false,
      fullscreenable: false,
      alwaysOnTop: true,
      skipTaskbar: true,
      show: false,
      webPreferences: {
        preload: RESULT_PRELOAD,
        contextIsolation: true,
        sandbox: true,
        nodeIntegration: false,
      },
    });
    resultWindow.setMenu?.(null);
    // Re-apply explicit DIP bounds after construction to defeat Windows per-monitor mixed-DPI scaling bug.
    resultWindow.setBounds?.({
      x: bounds.x,
      y: bounds.y,
      width: bounds.width,
      height: bounds.height,
    });
    resultWindow.webContents.setWindowOpenHandler?.(() => ({ action: 'deny' }));

    const currentWin = resultWindow;
    currentWin.on('blur', () => {
      if (resultPinned || currentWin !== resultWindow) return;
      clearTimeout(blurDismissTimer);
      blurDismissTimer = setTimeout(() => {
        if (!resultPinned && currentWin === resultWindow && !currentWin.isDestroyed?.()) {
          destroyResultWindow();
        }
      }, 120);
      blurDismissTimer.unref?.();
    });
    currentWin.on('focus', () => {
      clearTimeout(blurDismissTimer);
      blurDismissTimer = null;
    });
    currentWin.on('closed', () => {
      if (resultWindow === currentWin) {
        resultWindow = null;
        activePngBuffer = null;
        activeCapturePayload = null;
      }
    });

    await currentWin.loadFile(RESULT_HTML);
    if (currentWin !== resultWindow || currentWin.isDestroyed?.() || disposed) return;

    const language = getLanguage();
    const theme = getTheme();
    currentWin.webContents.send('capture-result:update', {
      phase: 'loading',
      theme,
      language,
      imageDataUrl,
    });
    currentWin.show();
    currentWin.focus();

    const result = await recognizeFn({
      pngBuffer,
      backendOrigin: getBackendOrigin(),
      runtimeHome: getRuntimeHome(),
      fetchImpl: getFetchImpl(),
      language,
    });

    if (result?.savedPath) {
      try { approveFile(result.savedPath); } catch {}
    }

    if (currentWin !== resultWindow || currentWin.isDestroyed?.() || disposed) return;

    let autoCopied = false;
    let formattedByMode = {};
    if (result?.ok && result.coreLatex) {
      formattedByMode = buildFormattedMap(result.coreLatex);
      const initialLatex = formattedByMode['inline-dollar'] || result.latex;
      if (initialLatex && clipboard?.writeText) {
        try {
          clipboard.writeText(initialLatex);
          autoCopied = true;
        } catch {}
      }
    }

    activeCapturePayload = {
      ...result,
      formattedByMode,
      imageDataUrl,
    };

    currentWin.webContents.send('capture-result:update', {
      phase: 'done',
      ok: Boolean(result?.ok),
      fallback: Boolean(result?.fallback),
      reason: result?.reason || '',
      coreLatex: result?.coreLatex || '',
      formattedByMode,
      delimiterMode: 'inline-dollar',
      autoCopied,
      savedPath: result?.savedPath || '',
      imageDataUrl,
      theme,
      language,
    });
  }

  async function handleSelectionPayload(payload) {
    if (!active) return;
    active = false;
    const displayId = payload?.displayId;
    const entry = displayCaptures.get(String(displayId)) ?? displayCaptures.values().next().value;
    destroyOverlays();

    if (!entry || !entry.image || entry.image.isEmpty?.()) {
      releaseScreenCaptures();
      return;
    }

    let pngBuffer = null;
    try {
      const imageSize = typeof entry.image.getSize === 'function' ? entry.image.getSize() : null;
      if (imageSize && (imageSize.width <= 0 || imageSize.height <= 0)) {
        releaseScreenCaptures();
        return;
      }
      const cropRect = computePhysicalCropRect(payload?.rect, entry.display, imageSize);
      if (!cropRect) {
        releaseScreenCaptures();
        return;
      }
      const cropped = entry.image.crop(cropRect);
      if (!cropped || cropped.isEmpty?.()) {
        releaseScreenCaptures();
        return;
      }
      pngBuffer = cropped.toPNG();
    } catch (error) {
      onError(error);
      releaseScreenCaptures();
      return;
    }

    // Immediately drop full-screen nativeImage references before opening result widget
    const targetDisplay = entry.display;
    releaseScreenCaptures();

    if (!pngBuffer || pngBuffer.length === 0) return;
    await openResultWidget(payload.rect, targetDisplay, pngBuffer);
  }

  function registerIpcOnce() {
    if (listenersRegistered || !ipcMain) return;
    listenersRegistered = true;

    const assertFromOverlay = event =>
      overlayWindows.some(win => win && !win.isDestroyed?.() && win.webContents === event.sender);
    const assertFromResult = event =>
      Boolean(resultWindow && !resultWindow.isDestroyed?.() && resultWindow.webContents === event.sender);

    const onSelect = (event, payload) => {
      if (!assertFromOverlay(event)) return;
      void handleSelectionPayload(payload).catch(onError);
    };
    const onCancel = event => {
      if (!assertFromOverlay(event)) return;
      cancelActiveCapture();
    };
    const onClose = event => {
      if (!assertFromResult(event)) return;
      destroyResultWindow();
    };
    ipcMain.on('capture-overlay:select', onSelect);
    ipcMain.on('capture-overlay:cancel', onCancel);
    ipcMain.on('capture-result:close', onClose);
    ipcCleanup.push(
      () => ipcMain.removeListener?.('capture-overlay:select', onSelect),
      () => ipcMain.removeListener?.('capture-overlay:cancel', onCancel),
      () => ipcMain.removeListener?.('capture-result:close', onClose),
    );

    ipcMain.handle('capture-result:copy', (event, input) => {
      if (!assertFromResult(event)) return { ok: false };
      const text = typeof input?.text === 'string' ? input.text : '';
      if (!text || !clipboard?.writeText) return { ok: false };
      try {
        clipboard.writeText(text);
        return { ok: true, mode: input?.mode || 'inline-dollar' };
      } catch {
        return { ok: false };
      }
    });
    ipcMain.handle('capture-result:pin', (event, pinned) => {
      if (!assertFromResult(event)) return false;
      resultPinned = Boolean(pinned);
      resultWindow?.setAlwaysOnTop?.(true, resultPinned ? 'floating' : 'normal');
      return resultPinned;
    });
    ipcMain.handle('capture-result:send-to-lucern', (event, input) => {
      if (!assertFromResult(event)) return { ok: false };
      const handoff = {
        latex: typeof input?.latex === 'string' ? input.latex : '',
        coreLatex: typeof input?.coreLatex === 'string' ? input.coreLatex : '',
        delimiterMode: typeof input?.delimiterMode === 'string' ? input.delimiterMode : 'inline-dollar',
        fallback: Boolean(input?.fallback),
        savedPath: typeof input?.savedPath === 'string' ? input.savedPath : (activeCapturePayload?.savedPath || ''),
        imageDataUrl: activeCapturePayload?.imageDataUrl || '',
        createdAt: Date.now(),
      };
      pendingHandoff = handoff;

      // Also place image or LaTeX on clipboard so user can paste immediately in any composer
      try {
        if (handoff.fallback && activePngBuffer && nativeImage?.createFromBuffer && clipboard?.writeImage) {
          clipboard.writeImage(nativeImage.createFromBuffer(activePngBuffer));
        } else if (handoff.latex && clipboard?.writeText) {
          clipboard.writeText(handoff.latex);
        }
      } catch {}

      destroyResultWindow();
      try { focusMainWindow(); } catch {}

      const targetBeforeNav = getTargetWebContents();
      let alreadyOnChat = false;
      try {
        const curUrl = targetBeforeNav?.getURL?.() || '';
        alreadyOnChat = Boolean(curUrl && new URL(curUrl).pathname === '/chat');
      } catch {}

      const deliverHandoff = () => {
        if (disposed) return;
        const target = getTargetWebContents() ?? targetBeforeNav;
        if (target && !target.isDestroyed?.()) {
          try {
            target.send('desktop:capture-handoff', handoff);
          } catch {}
        }
      };

      clearPendingHandoffDelivery();
      if (targetBeforeNav && !targetBeforeNav.isDestroyed?.() && !alreadyOnChat && typeof targetBeforeNav.once === 'function') {
        let delivered = false;
        let fallbackTimer = null;
        const cleanup = () => {
          if (fallbackTimer) {
            clearTimeout(fallbackTimer);
            fallbackTimer = null;
          }
          targetBeforeNav.removeListener?.('did-finish-load', sendOnce);
          if (cancelPendingHandoffDelivery === cancelDelivery) {
            cancelPendingHandoffDelivery = null;
          }
        };
        const cancelDelivery = () => {
          delivered = true;
          cleanup();
        };
        const sendOnce = () => {
          if (delivered) return;
          delivered = true;
          cleanup();
          deliverHandoff();
        };
        cancelPendingHandoffDelivery = cancelDelivery;
        targetBeforeNav.once('did-finish-load', sendOnce);
        let navigatedOk = false;
        try {
          navigatedOk = navigateMainWindow('/chat') !== false;
        } catch {
          navigatedOk = false;
        }
        if (!navigatedOk) {
          sendOnce();
        } else if (!delivered) {
          fallbackTimer = setTimeout(sendOnce, handoffDeliveryTimeoutMs);
          fallbackTimer.unref?.();
        }
      } else {
        try { navigateMainWindow('/chat'); } catch {}
        deliverHandoff();
      }
      return { ok: true, savedPath: handoff.savedPath };
    });
    ipcCleanup.push(
      () => ipcMain.removeHandler?.('capture-result:copy'),
      () => ipcMain.removeHandler?.('capture-result:pin'),
      () => ipcMain.removeHandler?.('capture-result:send-to-lucern'),
    );
  }

  async function startCapture() {
    if (disposed || active) return { ok: false, reason: active ? 'already_active' : 'disposed' };
    if (!BrowserWindow || !screen || !desktopCapturer) {
      return { ok: false, reason: 'capture_apis_unavailable' };
    }
    registerIpcOnce();
    destroyResultWindow();
    active = true;

    try {
      const displays = screen.getAllDisplays();
      if (!Array.isArray(displays) || displays.length === 0) {
        active = false;
        return { ok: false, reason: 'no_displays' };
      }

      // Compute max physical capture size across connected displays so 200% displays keep crisp pixels
      let maxW = 1920;
      let maxH = 1080;
      for (const d of displays) {
        const sz = computeDisplayCaptureSize(d);
        if (sz.width > maxW) maxW = sz.width;
        if (sz.height > maxH) maxH = sz.height;
      }

      const sources = await desktopCapturer.getSources({
        types: ['screen'],
        thumbnailSize: { width: maxW, height: maxH },
        fetchWindowIcons: false,
      });

      if (!active || disposed) {
        releaseScreenCaptures();
        return { ok: false, reason: 'cancelled' };
      }

      const hasUsableSource = Array.isArray(sources) && sources.some(s => s?.thumbnail && !s.thumbnail.isEmpty?.());
      if (!hasUsableSource) {
        active = false;
        releaseScreenCaptures();
        return { ok: false, reason: 'no_screen_sources' };
      }

      const language = getLanguage();
      for (let i = 0; i < displays.length; i += 1) {
        const display = displays[i];
        const source = findSourceForDisplay(sources, display, i);
        const image = source?.thumbnail ?? null;
        displayCaptures.set(String(display.id), { display, image });

        const overlay = new BrowserWindow({
          x: display.bounds.x,
          y: display.bounds.y,
          width: display.bounds.width,
          height: display.bounds.height,
          frame: false,
          transparent: true,
          resizable: false,
          movable: false,
          minimizable: false,
          maximizable: false,
          fullscreenable: false,
          alwaysOnTop: true,
          skipTaskbar: true,
          hasShadow: false,
          enableLargerThanScreen: true,
          show: false,
          webPreferences: {
            preload: OVERLAY_PRELOAD,
            contextIsolation: true,
            sandbox: true,
            nodeIntegration: false,
          },
        });
        overlay.setMenu?.(null);
        // Re-apply explicit DIP bounds after construction to defeat Windows per-monitor mixed-DPI scaling bug.
        overlay.setBounds?.({
          x: display.bounds.x,
          y: display.bounds.y,
          width: display.bounds.width,
          height: display.bounds.height,
        });
        overlay.setAlwaysOnTop?.(true, 'screen-saver');
        overlay.webContents.setWindowOpenHandler?.(() => ({ action: 'deny' }));
        overlay.on('closed', () => {
          overlayWindows = overlayWindows.filter(w => w !== overlay);
          // Prevent permanent deadlock + nativeImage leak if an overlay is closed externally (e.g. Alt+F4).
          if (active) {
            cancelActiveCapture();
          }
        });
        overlayWindows.push(overlay);

        await overlay.loadFile(OVERLAY_HTML);
        if (!active || disposed || overlay.isDestroyed?.()) {
          cancelActiveCapture();
          return { ok: false, reason: 'cancelled' };
        }
        // Lightweight preview for frozen backdrop: resize large 4K captures and encode JPEG when available
        // so IPC never transfers 15-30 MB PNG strings while full-res nativeImage stays in main for cropping.
        let previewDataUrl = '';
        try {
          if (image && !image.isEmpty?.()) {
            const imgSize = typeof image.getSize === 'function' ? image.getSize() : null;
            const targetPreviewWidth = Math.max(1, Math.min(display.bounds.width, 1920));
            const previewImg =
              imgSize && imgSize.width > targetPreviewWidth && typeof image.resize === 'function'
                ? image.resize({ width: targetPreviewWidth, quality: 'good' })
                : image;
            if (typeof previewImg.toJPEG === 'function') {
              const jpeg = previewImg.toJPEG(88);
              if (jpeg && jpeg.length > 0) {
                previewDataUrl = `data:image/jpeg;base64,${jpeg.toString('base64')}`;
              }
            }
            if (!previewDataUrl && typeof previewImg.toDataURL === 'function') {
              previewDataUrl = previewImg.toDataURL();
            }
          }
        } catch {}

        overlay.webContents.send('capture-overlay:init', {
          displayId: display.id,
          language,
          previewDataUrl,
        });
        overlay.show();
      }

      const cursorDisplay = screen.getDisplayNearestPoint?.(screen.getCursorScreenPoint?.() ?? { x: 0, y: 0 });
      const primaryOverlay = overlayWindows.find((_, idx) => displays[idx]?.id === cursorDisplay?.id) ?? overlayWindows[0];
      primaryOverlay?.focus?.();
      return { ok: true, displays: displays.length };
    } catch (error) {
      cancelActiveCapture();
      onError(error);
      return { ok: false, reason: 'capture_failed', detail: error?.message || '' };
    }
  }

  function consumePendingHandoff() {
    const item = pendingHandoff;
    pendingHandoff = null;
    return item;
  }

  function stats() {
    return {
      active,
      overlayWindowCount: overlayWindows.length,
      hasResultWindow: Boolean(resultWindow && !resultWindow.isDestroyed?.()),
      retainedScreenCaptureCount: displayCaptures.size,
      retainedPngBytes: activePngBuffer ? activePngBuffer.length : 0,
      pinned: resultPinned,
    };
  }

  function dispose() {
    disposed = true;
    clearPendingHandoffDelivery();
    cancelActiveCapture();
    destroyResultWindow();
    pendingHandoff = null;
    const cleanups = ipcCleanup;
    ipcCleanup = [];
    listenersRegistered = false;
    for (const fn of cleanups) {
      try { fn(); } catch {}
    }
  }

  return {
    startCapture,
    cancelActiveCapture,
    handleSelectionPayload,
    consumePendingHandoff,
    stats,
    dispose,
  };
}
