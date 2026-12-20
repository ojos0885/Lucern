import { randomUUID } from 'node:crypto';
import { DESKTOP_SETTLING_SELECTOR, DESKTOP_USABLE_SELECTOR } from './content-ready.mjs';
import net from 'node:net';
import { setTimeout as delay } from 'node:timers/promises';

export function isAbortedNavigationError(error) {
  if (!error) return false;
  if (error.errno === -3 || error.code === 'ERR_ABORTED') return true;
  return /\bERR_ABORTED\b|\(-3\)/.test(String(error?.message ?? error));
}

export async function safeLoadDesktopURL(
  contents,
  targetUrl,
  { maxRetries = 2, retryDelayMs = 200, settleDelayMs = 60 } = {},
) {
  if (!contents || contents.isDestroyed?.()) return false;
  const target = new URL(targetUrl);
  const currentUrl = contents.getURL?.() || '';
  try {
    const cur = new URL(currentUrl);
    if (cur.origin === target.origin && cur.pathname === target.pathname && !contents.isLoadingMainFrame?.()) {
      return true;
    }
  } catch { /* Blank or unparseable URL proceeds to loadURL. */ }

  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    if (contents.isDestroyed?.()) return false;
    try {
      await contents.loadURL(target.href);
      return true;
    } catch (error) {
      if (!isAbortedNavigationError(error)) throw error;
      if (settleDelayMs > 0) await delay(settleDelayMs);
      if (contents.isDestroyed?.()) return false;
      const settledUrl = contents.getURL?.() || '';
      if (settledUrl.startsWith(target.origin + '/')) return true;
      if (attempt < maxRetries) {
        if (retryDelayMs > 0) await delay(retryDelayMs);
        continue;
      }
      throw error;
    }
  }
  return false;
}

async function waitForFrontend(url, signal) {
  const { hostname, port } = new URL(url);
  if (hostname !== '127.0.0.1' || !port) return false;
  while (!signal.aborted) {
    const connected = await new Promise(resolve => {
      const socket = net.createConnection({ host: hostname, port: Number(port) });
      const end = result => { socket.destroy(); resolve(result); };
      socket.once('connect', () => end(true));
      socket.once('error', () => end(false));
      socket.setTimeout(125, () => end(false));
    });
    if (connected) return true;
    await delay(60, undefined, { signal }).catch(() => {});
  }
  return false;
}

// Existing/mixed-ownership services do not have the native preview. Wait for
// the actual frontend route (an auth redirect on the same origin is valid).
export async function waitForLearningPage(url, signal = AbortSignal.timeout(12000)) {
  const entry = new URL(url);
  if (entry.protocol !== 'http:' || entry.hostname !== '127.0.0.1' || !entry.port) return false;
  while (!signal.aborted) {
    try {
      const result = await fetch(entry, { method: 'HEAD', redirect: 'manual',
        signal: AbortSignal.any([signal, AbortSignal.timeout(1200)]) });
      if (result.ok && /text\/html/i.test(result.headers.get('content-type') || '')) return true;
      if ([301, 302, 303, 307, 308].includes(result.status)) {
        const location = result.headers.get('location');
        if (location && new URL(location, entry).origin === entry.origin) return true;
      }
    } catch { /* The standalone server may still be loading Next. */ }
    await delay(70, undefined, { signal }).catch(() => {});
  }
  return false;
}

// WebContentsView can have a visible learning control before Windows supplies
// a display surface. Request a real Chromium composited frame in that case.
export async function captureControlPixels(contents, rect, decode) {
  try {
    return (await contents.capturePage(rect)).toBitmap();
  } catch (error) {
    const debuggerSession = contents.debugger;
    if (!debuggerSession || debuggerSession.isAttached() || contents.isDevToolsOpened()) throw error;
    debuggerSession.attach('1.3');
    try {
      const { cssVisualViewport } = await debuggerSession.sendCommand('Page.getLayoutMetrics');
      const clip = { ...rect, x: rect.x + cssVisualViewport.pageX, y: rect.y + cssVisualViewport.pageY, scale: 1 };
      const { data } = await debuggerSession.sendCommand('Page.captureScreenshot', {
        format: 'png', fromSurface: true, captureBeyondViewport: false, clip,
      });
      if (!data || data.length > 524288) throw new Error('Invalid startup control frame');
      const png = Buffer.from(data, 'base64');
      if (decode) return decode(png);
      const { nativeImage } = await import('electron');
      return nativeImage.createFromBuffer(png).toBitmap();
    } finally {
      if (debuggerSession.isAttached()) debuggerSession.detach();
    }
  }
}

// Keep background readers out of the first six loopback connections. They
// share the same host as auth, appearance, the workspace and the model picker.
// Only the initial chat page's non-interactive reads can wait, never mutations.
const CHAT_BACKGROUND_READS = new Set([
  '/api/system/update/desktop', '/api/sessions', '/api/settings/page-customization',
  '/api/settings/learning-profile', '/api/reading/workspaces/index', '/api/mastery-paths/topics/index',
  '/api/question-notebook/practice/sync/webdav/config', '/api/question-notebook/practice/today-queue',
  '/api/question-notebook/practice/reminder-prefs', '/api/question-notebook/practice/pedagogy-mode',
  '/api/dashboard/suggestions', '/api/settings/workspace/resources', '/api/courses',
  '/api/settings/chat-attachments', '/api/knowledge-bases/list', '/api/settings/billing/budget-status',
]);

/** Load local app JS behind the splash while the real backend initializes.
 * Only release the renderer's API calls once the native host admits the page.
 * External websites and the learning browser have their own session partitions.
 */
export function prepareDesktopPage(contents, url, backend, ipc, signal = AbortSignal.timeout(15000)) {
  const entry = new URL(url);
  const frontend = entry.origin;
  const prioritizeChat = entry.pathname === '/chat' && !entry.search && !entry.hash;
  const api = new URL(backend).origin;
  const requests = contents.session.webRequest;
  const id = randomUUID();
  let painted;
  const frame = new Promise(resolve => { painted = resolve; });
  const watch = () => contents.send('desktop:observe-content', id, DESKTOP_USABLE_SELECTOR, DESKTOP_SETTLING_SELECTOR);
  let observing = true;
  let pending = true;
  const trusted = (event, nonce) => observing && !pending && nonce === id && !contents.isDestroyed() &&
    event.sender === contents && event.senderFrame === contents.mainFrame &&
    event.senderFrame?.url.startsWith(frontend + '/');
  const observe = (event, nonce) => {
    if (!trusted(event, nonce)) return;
    // From this point forward the only remaining dependency is the host's
    // identity challenge. Keep the background queue out of its way until
    // handoff completes or the observation signal is cancelled.
    clearTimeout(readsTimer);
    painted(true);
    // Keep the background reads queued until the host also completes
    // its health check and hands the visible window to the learner.
    stopObserving();
  };
  let capturing = false;
  const verifyControl = async (event, nonce, rect) => {
    if (capturing || !trusted(event, nonce) || !rect || ![rect.x, rect.y, rect.width, rect.height].every(Number.isInteger) ||
        rect.x < 0 || rect.y < 0 || rect.width < 1 || rect.width > 256 || rect.height < 1 || rect.height > 96) return;
    capturing = true;
    try {
      // A child WebContentsView can have a visible control while Chromium parks
      // its RAF callbacks. Ask the compositor for that actual control's pixels.
      // No pixels leave this function; an empty/solid canvas is not a rendered control.
      const bitmap = await captureControlPixels(contents, rect);
      for (let offset = 4; offset + 3 < bitmap.length; offset += 4) {
        if (bitmap[offset + 3] && (bitmap[offset] !== bitmap[0] || bitmap[offset + 1] !== bitmap[1] ||
            bitmap[offset + 2] !== bitmap[2])) {
          observe(event, nonce);
          return;
        }
      }
    } catch { /* Navigation may have replaced that frame. */ }
    finally { capturing = false; }
  };
  function dispose() {
    if (pending) { release(false); return; }
    finishReads(!signal.aborted && !contents.isDestroyed());
    signal.removeEventListener('abort', dispose);
    stopObserving();
  }
  function stopObserving() {
    if (!observing) return;
    painted(false);
    if (observing && !contents.isDestroyed()) contents.send('desktop:end-content-observation', id);
    observing = false;
    ipc.removeListener('desktop:visible-control', verifyControl);
    contents.removeListener('dom-ready', watch);
    ipc.removeListener('desktop:usable-frame', observe);
  }
  contents.on('dom-ready', watch);
  ipc.on('desktop:usable-frame', observe);
  ipc.on('desktop:visible-control', verifyControl);
  signal.addEventListener('abort', dispose, { once: true });
  const controller = new AbortController();
  let navigating = false;
  let settle;
  const admission = new Promise(resolve => { settle = resolve; });
  let readsTimer, settleReads;
  const reads = new Promise(resolve => { settleReads = resolve; });
  function finishReads(allowed) {
    if (!settleReads) return;
    clearTimeout(readsTimer);
    requests.onBeforeRequest(null);
    settleReads(allowed);
    settleReads = null;
  }
  function release(allowed) {
    if (!pending) {
      if (!allowed) finishReads(false);
      return;
    }
    pending = false;
    if (allowed && prioritizeChat) {
      // A redirect or failed picker must never stall the rest of the shell.
      readsTimer = setTimeout(() => finishReads(true), 6000);
    } else finishReads(allowed);
    signal.removeEventListener('abort', cancel);
    if (!allowed) {
      dispose();
      controller.abort();
      if (navigating && !contents.isDestroyed()) contents.stop();
    }
    settle(allowed);
  }
  function cancel() { controller.abort(); release(false); }
  signal.addEventListener('abort', cancel, { once: true });
  requests.onBeforeRequest({ urls: ['http://127.0.0.1/*', 'ws://127.0.0.1/*'] }, (details, done) => {
    const request = new URL(details.url);
    const origin = request.origin.replace(/^ws:/, 'http:');
    const serviceCall = origin === api || (origin === frontend && /^\/(?:api|ws|health)(?:\/|$)/.test(request.pathname));
    if (details.webContentsId !== contents.id || !serviceCall) return done({ cancel: false });
    const background = prioritizeChat && details.method === 'GET' && CHAT_BACKGROUND_READS.has(request.pathname);
    void (background ? reads : admission).then(allowed => done({ cancel: !allowed || contents.isDestroyed() }));
  });
  if (signal.aborted) cancel();
  const available = waitForFrontend(url, controller.signal);
  const loaded = available.then(async listening => {
    if (!listening || controller.signal.aborted || contents.isDestroyed()) return false;
    navigating = true;
    try {
      await contents.loadURL(url);
      return true;
    } catch (error) {
      if (isAbortedNavigationError(error) && !controller.signal.aborted && !contents.isDestroyed() &&
          (contents.getURL?.() || '').startsWith(frontend + '/')) {
        return true;
      }
      return false;
    } finally {
      navigating = false;
    }
  }).catch(() => false);
  return { available, loaded, release, frame, dispose };
}

export async function handoffDesktopPage({ preload, navigate, paint, health, runtimeId, current, mount, timeout = 30000 }) {
  let stage = 'navigation';
  let expired = false;
  let timer;
  const assertCurrent = () => {
    if (expired || !current()) throw new Error(`Desktop handoff superseded during ${stage}`);
  };
  const deadline = new Promise((_, reject) => {
    timer = setTimeout(() => {
      expired = true;
      reject(new Error(`Desktop handoff timed out during ${stage}`));
    }, timeout);
  });
  const positive = async promise => {
    if (await promise !== true) throw new Error('No usable frame');
  };
  const load = async () => {
    if (!preload || !await preload.loaded) {
      assertCurrent();
      if (!await navigate()) throw new Error('Desktop navigation failed');
    }
    assertCurrent();
    stage = 'first paint';
    await positive(paint());
  };
  const handoff = async () => {
    const candidates = [load()];
    if (preload) candidates.push(positive(preload.frame));
    try { await Promise.any(candidates); }
    catch { throw new Error(`No usable desktop frame during ${stage}`); }
    assertCurrent();
    stage = 'backend health';
    const result = await health();
    assertCurrent();
    if (!runtimeId || result?.runtimeId !== runtimeId || result.healthy !== true) {
      throw new Error('Desktop runtime health or identity mismatch');
    }
    stage = 'mount';
    await mount(assertCurrent);
    assertCurrent();
    return true;
  };
  try { return await Promise.race([handoff(), deadline]); }
  finally { expired = true; clearTimeout(timer); preload?.dispose(); }
}

export async function recoverFrontendPage({ content, origin, entry, current, inspect, navigate }) {
  if (!current()) return;
  const url = content && !content.isDestroyed() ? content.getURL() : '';
  const local = url.startsWith(origin + '/');
  const usable = local && await inspect(content, 2500);
  if (!current()) return;
  if (usable && !content.isDestroyed()) {
    // Reconnect subscriptions without replacing the learner's live document.
    await content.executeJavaScript("window.dispatchEvent(new Event('online'))").catch(() => {});
  } else {
    await navigate(local ? url : entry);
  }
}
