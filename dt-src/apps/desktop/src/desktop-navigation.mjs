import { randomUUID } from 'node:crypto';
import { DESKTOP_SETTLING_SELECTOR, DESKTOP_USABLE_SELECTOR, hasControlPixels, isControlRect } from './content-ready.mjs';
import net from 'node:net';
import { setTimeout as delay } from 'node:timers/promises';
export { captureControlPixels } from './content-ready.mjs';

export function isAbortedNavigationError(error) {
  if (!error) return false;
  if (error.errno === -3 || error.code === 'ERR_ABORTED') return true;
  return /\bERR_ABORTED\b|\(-3\)/.test(String(error?.message ?? error));
}

export async function safeLoadDesktopURL(
  contents,
  targetUrl,
  { maxRetries = 2, retryDelayMs = 200, settleDelayMs = 60, forceReload = false } = {},
) {
  if (!contents || contents.isDestroyed?.()) return false;
  const target = new URL(targetUrl);
  const currentUrl = contents.getURL?.() || '';
  try {
    const cur = new URL(currentUrl);
    if (!forceReload && cur.origin === target.origin && cur.pathname === target.pathname && !contents.isLoadingMainFrame?.()) {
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
      // A cancelled reload can leave the old URL and document in place.
      if (!forceReload && settledUrl.startsWith(target.origin + '/')) return true;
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
      // Each refused connection must detach from the long-lived preview.
      const end = result => {
        signal.removeEventListener('abort', cancel);
        socket.destroy();
        resolve(result);
      };
      const cancel = () => end(false);
      signal.addEventListener('abort', cancel, { once: true });
      socket.once('connect', () => end(true));
      socket.once('error', cancel);
      socket.once('close', cancel);
      socket.setTimeout(125, cancel);
    });
    if (signal.aborted) return false;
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
      const attempt = AbortSignal.any([signal, AbortSignal.timeout(1200)]);
      const result = await fetch(entry, { method: 'HEAD', redirect: 'manual', signal: attempt });
      attempt.throwIfAborted();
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
export function prepareDesktopPage(contents, url, backend, ipc, signal = AbortSignal.timeout(240000)) {
  const entry = new URL(url);
  const frontend = entry.origin;
  const prioritizeChat = entry.pathname === '/chat' && !entry.search && !entry.hash;
  const api = new URL(backend).origin;
  const requests = contents.session.webRequest;
  const id = randomUUID();
  let painted;
  const frame = new Promise(resolve => { painted = resolve; });
  const controller = new AbortController();
  let invalidate;
  const invalidated = new Promise(resolve => { invalidate = resolve; });
  const queued = new Set();
  let poisoned = false;
  const usable = () => !poisoned && !controller.signal.aborted && !signal.aborted && !contents.isDestroyed();
  let observing = true;
  let pending = true;
  let domReady = false;
  const watch = () => {
    domReady = true;
    // The renderer has its own observation timeout. Start it only on admission.
    if (!pending && observing && usable()) {
      try { contents.send('desktop:observe-content', id, DESKTOP_USABLE_SELECTOR, DESKTOP_SETTLING_SELECTOR); }
      catch { release(false); }
    }
  };
  const trusted = (event, nonce) => observing && !pending && nonce === id && !contents.isDestroyed() &&
    event.sender === contents && event.senderFrame === contents.mainFrame &&
    event.senderFrame?.url.startsWith(frontend + '/');
  const observe = (event, nonce) => {
    if (!trusted(event, nonce)) return;
    // From this point forward the only remaining dependency is the host's
    // identity challenge. Keep the background queue out of its way until
    // handoff completes or the observation signal is cancelled.
    holdReadsUntilHandoff();
    painted(true);
    stopObserving();
  };
  let capturing = false;
  const verifyControl = async (event, nonce, rect) => {
    if (capturing || !trusted(event, nonce) || !isControlRect(rect)) return;
    capturing = true;
    try {
      if (await hasControlPixels(contents, rect)) observe(event, nonce);
    } catch { /* Navigation may have replaced that frame. */ }
    finally { capturing = false; }
  };
  function dispose() {
    if (pending) { release(false); return; }
    finishReads(usable());
    signal.removeEventListener('abort', cancel);
    stopObserving();
  }
  function stopObserving() {
    if (!observing) return;
    painted(false);
    observing = false;
    ipc.removeListener('desktop:visible-control', verifyControl);
    contents.removeListener('dom-ready', watch);
    ipc.removeListener('desktop:usable-frame', observe);
    // The renderer can disappear after isDestroyed() but before IPC delivery.
    try {
      if (!contents.isDestroyed()) contents.send('desktop:end-content-observation', id);
    } catch { /* The host still has to release queued requests. */ }
  }
  contents.on('dom-ready', watch);
  ipc.on('desktop:usable-frame', observe);
  ipc.on('desktop:visible-control', verifyControl);
  let navigating = false;
  let settle;
  const admission = new Promise(resolve => { settle = resolve; });
  let readsTimer, settleReads;
  const reads = new Promise(resolve => { settleReads = resolve; });
  function holdReadsUntilHandoff() { clearTimeout(readsTimer); }
  function invalidatePreview() {
    if (poisoned) return;
    poisoned = true;
    invalidate(false);
    stopObserving();
  }
  function finishReads(allowed) {
    if (!settleReads) return;
    clearTimeout(readsTimer);
    // Session teardown can invalidate either native handle independently.
    try { requests.onBeforeRequest(null); } catch {}
    try { requests.onErrorOccurred(null); } catch {}
    queued.clear();
    settleReads(allowed);
    settleReads = null;
  }
  function release(allowed) {
    if (poisoned) allowed = false;
    if (!allowed && !controller.signal.aborted) {
      controller.abort();
      invalidatePreview();
      signal.removeEventListener('abort', cancel);
      finishReads(false);
      try {
        if (navigating && !contents.isDestroyed()) contents.stop();
      } catch { /* The renderer is gone. Still settle admission below. */ }
    }
    if (!pending) return;
    pending = false;
    if (allowed && prioritizeChat) {
      // A redirect or failed picker must never stall the rest of the shell.
      readsTimer = setTimeout(() => finishReads(true), 6000);
    } else finishReads(allowed);
    settle(allowed);
    if (allowed && domReady) watch();
  }
  function cancel() { release(false); }
  signal.addEventListener('abort', cancel, { once: true });
  const filter = { urls: ['http://127.0.0.1/*', 'ws://127.0.0.1/*'] };
  requests.onErrorOccurred(filter, details => {
    // A renderer can abort fetch while its callback is still held. Invalidate
    // the document but keep subsequent retries gated until backend admission.
    if (queued.delete(details.id)) invalidatePreview();
  });
  requests.onBeforeRequest(filter, (details, done) => {
    const request = new URL(details.url);
    const origin = request.origin.replace(/^ws:/, 'http:');
    const serviceCall = origin === api || (origin === frontend && /^\/(?:api|ws|health)(?:\/|$)/.test(request.pathname));
    if (details.webContentsId !== contents.id || !serviceCall) return done({ cancel: false });
    const background = prioritizeChat && details.method === 'GET' && CHAT_BACKGROUND_READS.has(request.pathname);
    if (pending || background) queued.add(details.id);
    void (background ? reads : admission).then(allowed => {
      queued.delete(details.id);
      const cancel = !allowed || !usable();
      try { done({ cancel }); } catch { /* This request has already disappeared. */ }
    });
  });
  if (signal.aborted) cancel();
  const available = waitForFrontend(url, controller.signal);
  const loaded = available.then(async listening => {
    if (!listening || controller.signal.aborted || contents.isDestroyed()) return false;
    navigating = true;
    try {
      await contents.loadURL(url);
      return usable();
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
  return { available, loaded, release, frame, usable, invalidated, dispose, holdReadsUntilHandoff };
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
    return true;
  };
  const reusable = () => preload?.usable?.() === true;
  const loadedFrame = async () => {
    if (!await preload.loaded || !reusable() || stage !== 'navigation') return false;
    assertCurrent();
    stage = 'first paint';
    return positive(paint());
  };
  const handoff = async () => {
    // At most two attempts under the same deadline: an admitted preview,
    // then (only if invalidated) a new document with its own health check.
    for (let reuse = reusable(); ; reuse = false) {
      assertCurrent();
      stage = 'navigation';
      try {
        if (reuse) {
          // A trusted frame can precede loadURL. Cancellation must also wake
          // a handoff stuck waiting for navigation or a parked frame.
          const first = Promise.any([loadedFrame(), positive(preload.frame)]);
          const painted = await (preload.invalidated ? Promise.race([first, preload.invalidated]) : first);
          if (!painted || !reusable()) continue;
          // The host's own paint check can win before the renderer IPC.
          // Its fallback timer must not release reads during verification.
          preload.holdReadsUntilHandoff?.();
        } else {
          preload?.release?.(false);
          if (!await navigate({ forceReload: Boolean(preload) })) throw new Error('Desktop navigation failed');
          assertCurrent();
          stage = 'first paint';
          await positive(paint());
        }
      } catch {
        assertCurrent();
        throw new Error(`No usable desktop frame during ${stage}`);
      }
      assertCurrent();
      stage = 'backend health';
      const result = await health();
      assertCurrent();
      if (!runtimeId || result?.runtimeId !== runtimeId || result.healthy !== true) {
        throw new Error('Desktop runtime health or identity mismatch');
      }
      if (reuse && !reusable()) continue;
      stage = 'mount';
      // Maximizing the hidden window can yield to a queued fetch cancellation.
      // Recheck the preview at the last synchronous boundary before reveal.
      const invalid = new Error('Desktop preview invalidated before reveal');
      const check = () => {
        assertCurrent();
        if (reuse && !reusable()) throw invalid;
      };
      try {
        await mount(check);
        check();
        return true;
      } catch (error) {
        if (error !== invalid) throw error;
      }
    }
  };
  try {
    return await Promise.race([handoff(), deadline]);
  } catch (error) {
    // Normal disposal admits deferred reads. A failed identity check,
    // timeout or superseded window must instead cancel the old queue.
    preload?.release?.(false);
    throw error;
  } finally {
    expired = true;
    clearTimeout(timer);
    preload?.dispose();
  }
}

// The attached launcher has already established the service identity. It still
// needs a fresh document if the preview lost a request before admission.
export async function paintAttachedDesktopPage(contents, entry, prepared, paint) {
  const reuse = prepared?.usable();
  prepared?.release(Boolean(reuse));
  try {
    if (reuse) {
      const loaded = prepared.loaded.then(ok => ok && prepared.usable() ? paint() : null);
      const result = await Promise.race([prepared.frame, prepared.invalidated, loaded]);
      if (result !== null && prepared.usable()) return result;
    }
    prepared?.release(false);
    if (!await safeLoadDesktopURL(contents, entry, { forceReload: Boolean(prepared) })) return false;
    return await paint();
  } finally {
    prepared?.dispose();
  }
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
