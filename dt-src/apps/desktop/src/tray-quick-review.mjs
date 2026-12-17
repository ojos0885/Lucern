/**
 * Low-overhead system tray quick-review poller (Boost #5).
 *
 * Periodically checks local `/api/question-notebook/practice/today` only while the
 * local backend is online, failing silently on offline/auth/5xx responses without
 * disturbing the learner.
 */

const DEFAULT_POLL_INTERVAL_MS = 5 * 60 * 1000; // 5 minutes
const DEFAULT_TIMEOUT_MS = 3000;

export function parseTodayDueCount(payload) {
  if (!payload || typeof payload !== 'object') return null;
  if (Number.isFinite(payload.total_due) && payload.total_due >= 0) {
    return Math.floor(payload.total_due);
  }
  if (Array.isArray(payload.groups)) {
    const sum = payload.groups.reduce(
      (acc, g) => acc + (Number.isFinite(g?.due) && g.due > 0 ? Math.floor(g.due) : 0),
      0,
    );
    return sum;
  }
  return null;
}

export function formatTrayQuickReviewLabel(dueCount, language = 'zh') {
  const count = Number.isFinite(dueCount) && dueCount >= 0 ? Math.floor(dueCount) : 0;
  const zh = String(language || 'zh').toLowerCase().startsWith('zh');
  if (zh) {
    return count > 0
      ? `今日待复习：${count} 题 → 一键进入快刷`
      : '今日待复习：0 题 → 进入复习练习';
  }
  return count > 0
    ? `Due Today: ${count} → Quick Review`
    : 'Due Today: 0 → Open Practice';
}

export function formatTrayTooltip(dueCount, language = 'zh') {
  const count = Number.isFinite(dueCount) && dueCount > 0 ? Math.floor(dueCount) : 0;
  if (count <= 0) return 'Lucern · 澄灯';
  const zh = String(language || 'zh').toLowerCase().startsWith('zh');
  return zh ? `Lucern · 澄灯（今日待复习 ${count} 题）` : `Lucern (${count} due today)`;
}

/**
 * Pure system tray context menu template builder with optional quick-review,
 * global capture, and secondary pop-out window shortcuts.
 */
export function buildTrayMenuTemplate({
  label,
  language = 'zh',
  quickReviewState = null,
  captureShortcutLabel = '',
  onOpenQuickReview,
  onTriggerCapture,
  onOpenPopout,
  onReopen,
  onQuit,
} = {}) {
  const items = [];

  if (typeof onOpenQuickReview === 'function') {
    const dueCount = Number.isFinite(quickReviewState?.dueCount) ? quickReviewState.dueCount : 0;
    items.push({
      id: 'tray-quick-review',
      label: formatTrayQuickReviewLabel(dueCount, language),
      click: () => onOpenQuickReview('/learning/practice'),
    });
    items.push({ type: 'separator' });
  }

  if (typeof onTriggerCapture === 'function') {
    const base = label('trayCapture');
    items.push({
      id: 'tray-capture',
      label: captureShortcutLabel ? `${base} (${captureShortcutLabel})` : base,
      click: () => onTriggerCapture(),
    });
  }

  if (typeof onOpenPopout === 'function') {
    items.push({
      id: 'tray-popout',
      label: label('trayNewPopout'),
      click: () => onOpenPopout(),
    });
  }

  if (typeof onTriggerCapture === 'function' || typeof onOpenPopout === 'function') {
    items.push({ type: 'separator' });
  }

  items.push(
    { id: 'tray-open-desktop', label: label('openDesktop'), click: () => onReopen?.() },
    { type: 'separator' },
    { id: 'tray-quit', label: label('quitFully'), click: () => onQuit?.() },
  );

  return items;
}

export function createTrayQuickReviewPoller({
  getBackendOrigin = () => '',
  isBackendReady = () => false,
  isQuitting = () => false,
  getFetchImpl = () => globalThis.fetch,
  getTimeZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC',
  intervalMs = DEFAULT_POLL_INTERVAL_MS,
  timeoutMs = DEFAULT_TIMEOUT_MS,
  onUpdate = () => {},
} = {}) {
  let timer = null;
  let inFlight = false;
  let state = {
    online: false,
    dueCount: 0,
    estimateMinutes: 0,
    updatedAt: 0,
  };

  async function refreshNow() {
    if (inFlight || isQuitting() || !isBackendReady()) return state;
    const origin = getBackendOrigin();
    const fetchImpl = getFetchImpl();
    if (!origin || typeof fetchImpl !== 'function') return state;

    inFlight = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const tz = getTimeZone() || 'UTC';
      const url = new URL(`/api/question-notebook/practice/today?timezone=${encodeURIComponent(tz)}`, origin).href;
      const response = await fetchImpl(url, {
        method: 'GET',
        credentials: 'include',
        redirect: 'error',
        signal: controller.signal,
      });
      if (!response || !response.ok) {
        return state;
      }
      const data = await response.json();
      const dueCount = parseTodayDueCount(data);
      if (dueCount === null) return state;

      const next = {
        online: true,
        dueCount,
        estimateMinutes: Number.isFinite(data?.estimate_minutes) ? Math.max(0, Math.round(data.estimate_minutes)) : 0,
        updatedAt: Date.now(),
      };
      const changed = next.online !== state.online || next.dueCount !== state.dueCount;
      state = next;
      if (changed) {
        try { onUpdate(state); } catch {}
      }
      return state;
    } catch {
      // Strictly silent on backend offline / timeout / network errors.
      return state;
    } finally {
      clearTimeout(timeout);
      inFlight = false;
    }
  }

  function start() {
    if (timer) return;
    timer = setInterval(() => {
      void refreshNow();
    }, intervalMs);
    timer.unref?.();
  }

  function stop() {
    if (timer) {
      clearInterval(timer);
      timer = null;
    }
  }

  return {
    start,
    stop,
    refreshNow,
    getState: () => ({ ...state }),
  };
}
