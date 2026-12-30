import { app, BrowserWindow, dialog, Menu, Tray } from 'electron';
import { performance } from 'node:perf_hooks';
import { buildTrayMenuTemplate, formatTrayTooltip } from './tray-quick-review.mjs';

export { buildTrayMenuTemplate };

// Electron objects can be destroyed by another close handler. One failed
// synchronous cleanup must not strand the others or block service shutdown.
export function disposeOnQuit(...steps) {
  for (const step of steps) {
    try { step(); } catch { /* Continue teardown. */ }
  }
}

// Leave time for service shutdown even if a closing session throws or
// a pending preference write never settles. Restore uses its own strict flush.
export async function flushStorageOnQuit(flush, pendingWrite) {
  let timer;
  try {
    await Promise.race([
      Promise.allSettled([Promise.resolve().then(flush), pendingWrite]),
      new Promise(resolve => { timer = setTimeout(resolve, 2000); }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

/** Window close asks once. Explicit Quit (including the tray) uses the host's shutdown path. */
export function attachCloseChoices(
  window,
  {
    icon,
    label,
    isQuitting,
    onError,
    appearance,
    showPanel,
    onHideToTray,
    onReopen,
    getVisibilityTargets,
    getLanguage = () => 'zh',
    getQuickReviewState = () => null,
    getCaptureShortcutLabel = () => '',
    onOpenQuickReview,
    onTriggerCapture,
    onOpenPopout,
  },
) {
  let tray;
  let activePanel;
  let pending = false;
  let endingSession = false;
  let hiddenChildren = [];
  let hiddenAt = 0;
  let lastReopenDurationMs = null;

  function broadcastVisibility(payload) {
    const targets = new Set();
    if (window?.webContents) targets.add(window.webContents);
    const extraTargets = typeof getVisibilityTargets === 'function' ? getVisibilityTargets() : null;
    if (Array.isArray(extraTargets)) {
      for (const wc of extraTargets) {
        if (wc) targets.add(wc);
      }
    }
    for (const wc of targets) {
      try {
        if (!wc.isDestroyed?.() && typeof wc.send === 'function') {
          wc.send('desktop:visibility', payload);
        }
      } catch {
        // Ignore destroyed or closing webContents during tray transitions.
      }
    }
  }

  function reopen() {
    if (isQuitting() || window.isDestroyed()) return;
    const t0 = performance.now();
    for (const child of hiddenChildren) {
      if (!child.isDestroyed()) child.showInactive();
    }
    hiddenChildren = [];
    if (window.isMinimized()) window.restore();
    window.setIgnoreMouseEvents?.(false);
    window.setSkipTaskbar?.(false);
    if (typeof window.getOpacity === 'function' && window.getOpacity() < 1) window.setOpacity?.(1);
    window.show();
    window.focus();
    const hiddenDurationMs = hiddenAt > 0 ? Math.max(0, Date.now() - hiddenAt) : 0;
    hiddenAt = 0;
    const reopenDurationMs = Math.max(0, Math.round((performance.now() - t0) * 100) / 100);
    lastReopenDurationMs = reopenDurationMs;
    const payload = { state: 'visible', hiddenDurationMs, reopenDurationMs };
    broadcastVisibility(payload);
    onReopen?.(payload);
  }

  function currentTrayTemplate() {
    const quickState = typeof getQuickReviewState === 'function' ? getQuickReviewState() : null;
    const lang = typeof getLanguage === 'function' ? getLanguage() : 'zh';
    const shortcutLabel = typeof getCaptureShortcutLabel === 'function' ? getCaptureShortcutLabel() : '';
    return buildTrayMenuTemplate({
      label,
      language: lang,
      quickReviewState: quickState,
      captureShortcutLabel: shortcutLabel,
      onOpenQuickReview: typeof onOpenQuickReview === 'function'
        ? (route) => {
            reopen();
            onOpenQuickReview(route);
          }
        : undefined,
      onTriggerCapture: typeof onTriggerCapture === 'function' ? () => onTriggerCapture() : undefined,
      onOpenPopout: typeof onOpenPopout === 'function'
        ? () => {
            onOpenPopout();
          }
        : undefined,
      onReopen: reopen,
      onQuit: () => app.quit(),
    });
  }

  function refresh() {
    if (!tray) return;
    const quickState = typeof getQuickReviewState === 'function' ? getQuickReviewState() : null;
    const lang = typeof getLanguage === 'function' ? getLanguage() : 'zh';
    tray.setToolTip(formatTrayTooltip(quickState?.dueCount ?? 0, lang));
    tray.setContextMenu(Menu.buildFromTemplate(currentTrayTemplate()));
  }

  function keepRunning() {
    if (!tray) {
      tray = new Tray(icon);
      tray.on('click', reopen);
      refresh();
    }
    hiddenChildren = BrowserWindow.getAllWindows().filter(child => child !== window && child.isVisible());
    for (const child of hiddenChildren) child.hide();
    window.hide();
    hiddenAt = Date.now();
    const payload = { state: 'hidden' };
    broadcastVisibility(payload);
    onHideToTray?.(payload);
  }

  async function choose() {
    if (pending || isQuitting()) return;
    pending = true;
    try {
      const preferences = await appearance();
      if (isQuitting() || window.isDestroyed()) return;
      const openPanel = showPanel ?? (await import('./close-panel.mjs')).showClosePanel;
      const action = await openPanel(window, {
        icon,
        label,
        preferences,
        onPanelCreated: panel => {
          activePanel = panel;
          panel?.once?.('closed', () => {
            if (activePanel === panel) activePanel = undefined;
          });
        },
      });
      if (isQuitting() || endingSession || window.isDestroyed()) return;
      if (action === 'background') keepRunning();
      if (action === 'quit') app.quit();
    } catch (error) {
      if (isQuitting()) return;
      reopen();
      onError(error);
      dialog.showErrorBox('Lucern', label('closeFailed'));
    } finally { pending = false; }
  }

  window.on('query-session-end', () => { endingSession = true; });
  window.on('close', event => {
    if (endingSession || isQuitting()) return;
    event.preventDefault();
    void choose();
  });
  return {
    reopen,
    refresh,
    getTrayTemplate: currentTrayTemplate,
    getLastReopenDurationMs: () => lastReopenDurationMs,
    dispose() {
      // ADR-A2 §0 Trap #2: destroy any active modal close-panel so --quit-if-running never stalls!
      if (activePanel && !activePanel.isDestroyed?.()) {
        activePanel.destroy();
      }
      activePanel = undefined;
      tray?.destroy();
      tray = undefined;
    },
  };
}
