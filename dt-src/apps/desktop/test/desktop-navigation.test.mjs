import assert from 'node:assert/strict';
import { EventEmitter, getEventListeners } from 'node:events';
import { createServer } from 'node:http';
import net from 'node:net';
import { test } from 'node:test';
import {
  captureControlPixels,
  handoffDesktopPage,
  isAbortedNavigationError,
  paintAttachedDesktopPage,
  prepareDesktopPage,
  safeLoadDesktopURL,
  waitForLearningPage,
} from '../src/desktop-navigation.mjs';

test('a prepared renderer waits for an admitted service and its own painted frame', async () => {
  const server = createServer((_req, res) => res.end('test'));
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const origin = 'http://127.0.0.1:' + server.address().port;
  const ipc = new EventEmitter();
  const contents = new EventEmitter();
  let listener, nonce;
  contents.id = 19;
  contents.mainFrame = { url: origin + '/chat' };
  contents.session = { webRequest: { onErrorOccurred() {}, onBeforeRequest(filter, fn) { listener = fn; } } };
  contents.send = (_channel, id) => { nonce = id; };
  contents.isDestroyed = () => false;
  contents.loadURL = async () => { contents.emit('dom-ready'); };
  const observe = (details) => new Promise(resolve => listener(details, resolve));
  try {
    const page = prepareDesktopPage(contents, origin + '/chat', origin, ipc);
    assert.equal(await page.loaded, true);
    let admitted = false;
    const request = observe({ url: origin + '/api/settings', webContentsId: 19 }).then(value => {
      admitted = true;
      assert.equal(value.cancel, false);
    });
    assert.deepEqual(await observe({ url: origin + '/api/settings', webContentsId: 24 }), { cancel: false });
    assert.equal(admitted, false);
    assert.equal(nonce, undefined, 'the renderer observation timer must not run during backend startup');
    // Any frame notification sent before admission release (while /api/* is blocked) must be ignored.
    let earlyConfirmed = false;
    void page.frame.then(() => { earlyConfirmed = true; });
    ipc.emit('desktop:usable-frame', { sender: contents, senderFrame: contents.mainFrame }, nonce);
    await Promise.resolve();
    assert.equal(earlyConfirmed, false);
    page.release(true);
    assert.ok(nonce);
    await request;
    let confirmed = false;
    void page.frame.then(() => { confirmed = true; });
    ipc.emit('desktop:usable-frame', { sender: contents, senderFrame: {} }, nonce);
    await Promise.resolve();
    assert.equal(confirmed, false);
    ipc.emit('desktop:usable-frame', { sender: contents, senderFrame: contents.mainFrame }, nonce);
    assert.equal(await page.frame, true);
    assert.equal(ipc.listenerCount('desktop:usable-frame'), 0);
    page.dispose();
  } finally {
    await new Promise(resolve => server.close(resolve));
  }
});

test('only background reads for the initial chat wait for handoff, and cancellation releases the queue', async t => {
  const server = createServer();
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => server.close());
  const origin = 'http://127.0.0.1:' + server.address().port;
  async function begin(entry = '/chat') {
    let listener, nonce;
    const contents = Object.assign(new EventEmitter(), {
      id: 1, mainFrame: { url: origin + entry },
      session: { webRequest: { onErrorOccurred() {}, onBeforeRequest(_filter, fn) { listener = fn; } } },
      send: (_channel, id) => { nonce = id; }, isDestroyed: () => false,
      loadURL: async () => { contents.emit('dom-ready'); },
    });
    const ipc = new EventEmitter();
    const controller = new AbortController();
    const page = prepareDesktopPage(contents, origin + entry, origin, ipc, controller.signal);
    assert.equal(await page.loaded, true);
    return {
      page, controller,
      ready: () => ipc.emit('desktop:usable-frame', { sender: contents, senderFrame: contents.mainFrame }, nonce),
      released: () => listener == null,
      request: (path, method = 'GET', webContentsId = 1) =>
        new Promise(resolve => listener({ url: origin + path, webContentsId, method }, resolve)),
    };
  }
  const first = await begin();
  let sent = false;
  const sessions = first.request('/api/sessions?dt_workspace=A').then(r => { sent = true; return r; });
  const login = first.request('/api/auth/status');
  t.mock.timers.enable({ apis: ['setTimeout'] });
  first.page.release(true);
  assert.equal((await login).cancel, false);
  for (const path of ['/api/settings/llm-options', '/api/settings/vault/status', '/api/settings/ui', '/api/sessions/7']) {
    assert.equal((await first.request(path)).cancel, false);
  }
  assert.equal((await first.request('/api/sessions', 'POST')).cancel, false);
  assert.equal((await first.request('/api/sessions', 'GET', 2)).cancel, false);
  first.ready();
  assert.equal(await first.page.frame, true);
  // A slow identity challenge cannot be starved by the fallback timer.
  t.mock.timers.tick(8000);
  await Promise.resolve();
  t.mock.timers.reset();
  assert.equal(sent, false);
  first.page.dispose();
  assert.deepEqual(await sessions, { cancel: false });
  assert.equal(first.released(), true);
  const missing = await begin();
  const read = missing.request('/api/sessions');
  t.mock.timers.enable({ apis: ['setTimeout'] });
  missing.page.release(true);
  t.mock.timers.tick(6000);
  assert.deepEqual(await read, { cancel: false });
  missing.page.dispose();
  t.mock.timers.reset();
  for (const route of ['/settings', '/chat?session=11']) {
    const deepLink = await begin(route);
    const reads = deepLink.request('/api/sessions');
    deepLink.page.release(true);
    assert.deepEqual(await reads, { cancel: false });
    assert.equal(deepLink.released(), true);
    deepLink.page.dispose();
  }
  for (const admitted of [true, false]) {
    const attempt = await begin();
    const read = attempt.request('/api/reading/workspaces/index');
    if (admitted) attempt.page.release(true);
    attempt.controller.abort();
    assert.deepEqual(await read, { cancel: true });
    assert.equal(attempt.released(), true);
    assert.equal(await attempt.page.frame, false);
  }
});

test('cancelled API reads force a clean same-URL navigation even after loaded or a positive preload frame', async t => {
  const server = createServer();
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => server.close());
  const origin = 'http://127.0.0.1:' + server.address().port;
  const url = origin + '/chat';
  for (const mode of ['abort', 'release', 'after-frame']) {
    const ipc = new EventEmitter();
    const controller = new AbortController();
    let listener, nonce;
    const calls = [];
    const contents = Object.assign(new EventEmitter(), {
      id: 19, mainFrame: { url }, getURL: () => url, isDestroyed: () => false,
      session: { webRequest: { onErrorOccurred() {}, onBeforeRequest(_filter, fn) { listener = fn; } } },
      send: (_channel, id) => { nonce = id; },
      loadURL: async next => { assert.equal(next, url); calls.push('load'); contents.emit('dom-ready'); },
    });
    const preload = prepareDesktopPage(contents, url, origin, ipc, controller.signal);
    assert.equal(await preload.loaded, true);
    const path = mode === 'after-frame' ? '/api/sessions' : '/api/modules?view=navigation';
    const queued = new Promise(done => listener({ url: origin + path, method: 'GET', webContentsId: 19 }, done));
    if (mode === 'after-frame') {
      preload.release(true);
      ipc.emit('desktop:usable-frame', { sender: contents, senderFrame: contents.mainFrame }, nonce);
      assert.equal(await preload.frame, true);
    }
    if (mode === 'release') preload.release(false);
    else controller.abort();
    assert.deepEqual(await queued, { cancel: true });
    assert.equal(listener, undefined);
    preload.release(true); // a late backend-ready must never revive the old document
    assert.equal(await handoffDesktopPage({
      preload, current: () => true, runtimeId: 'new', timeout: 500,
      navigate: options => safeLoadDesktopURL(contents, url, options),
      paint: async () => { calls.push('paint'); return true; },
      health: async () => { calls.push('health'); return { healthy: true, runtimeId: 'new' }; },
      mount: () => { calls.push('mount'); },
    }), true);
    assert.deepEqual(calls, ['load', 'load', 'paint', 'health', 'mount'], mode);
    assert.equal(preload.usable(), false);
    assert.equal(ipc.listenerCount('desktop:visible-control'), 0);
  }
});

test('cancellation during paint, identity check or window resize cannot authorize a stale mount', async () => {
  for (const cancelAt of ['paint', 'health', 'resize']) {
    const calls = [];
    let cancel;
    let usable = true;
    const invalidated = new Promise(resolve => { cancel = () => { usable = false; resolve(false); }; });
    const preload = {
      loaded: Promise.resolve(true), frame: new Promise(() => {}), invalidated,
      usable: () => usable, dispose() {},
    };
    const result = await handoffDesktopPage({
      preload, current: () => true, runtimeId: 'new', timeout: 500,
      navigate: async options => { assert.equal(options.forceReload, true); calls.push('load'); return true; },
      paint: async () => {
        calls.push('paint');
        if (usable && cancelAt === 'paint') { cancel(); return new Promise(() => {}); }
        return true;
      },
      health: async () => {
        calls.push('health');
        if (usable && cancelAt === 'health') cancel();
        return { healthy: true, runtimeId: 'new' };
      },
      mount: async check => {
        if (usable && cancelAt === 'resize') {
          await Promise.resolve();
          cancel();
        }
        check(); // revealMainWindow checks its lease just before showing.
        calls.push('mount');
      },
    });
    assert.equal(result, true);
    const prior = cancelAt === 'paint' ? ['paint'] : ['paint', 'health'];
    assert.deepEqual(calls, [...prior, 'load', 'paint', 'health', 'mount']);
  }
});

test('forced navigation cannot accept the dirty URL left behind by ERR_ABORTED', async () => {
  const url = 'http://127.0.0.1:41234/chat';
  let loads = 0;
  const contents = {
    isDestroyed: () => false, getURL: () => url,
    loadURL: async () => { loads++; throw new Error('ERR_ABORTED (-3)'); },
  };
  await assert.rejects(safeLoadDesktopURL(contents, url, {
    forceReload: true, maxRetries: 1, retryDelayMs: 0, settleDelayMs: 0,
  }), /ERR_ABORTED/);
  assert.equal(loads, 2);
});

test('a mixed-ownership host waits for usable HTML or its same-origin login redirect', async t => {
  let phase = 0;
  const server = createServer((_req, res) => {
    if (phase++ === 0) res.writeHead(503);
    else if (phase === 2) res.writeHead(200, { 'Content-Type': 'application/json' });
    else res.writeHead(307, { Location: '/login?next=/chat' });
    res.end();
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => new Promise(resolve => server.close(resolve)));
  const url = 'http://127.0.0.1:' + server.address().port + '/chat';
  assert.equal(await waitForLearningPage(url), true);
  assert.equal(phase, 3);
  assert.equal(await waitForLearningPage(url, AbortSignal.abort()), false);
});

test('the compositor confirms a painted control while a parked renderer has no RAF', async t => {
  const server = createServer((_req, res) => res.end('fixture'));
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => new Promise(resolve => server.close(resolve)));
  const origin = 'http://127.0.0.1:' + server.address().port;
  const ipc = new EventEmitter();
  const contents = new EventEmitter();
  const controller = new AbortController();
  contents.mainFrame = { url: origin + '/chat' };
  contents.session = { webRequest: { onErrorOccurred() {}, onBeforeRequest() {} } };
  contents.isDestroyed = () => false;
  contents.loadURL = async () => { contents.emit('dom-ready'); };
  let nonce, image = Buffer.alloc(16, 255);
  contents.send = (_channel, id) => { nonce = id; };
  contents.capturePage = async () => ({ toBitmap: () => image });
  const page = prepareDesktopPage(contents, origin + '/chat', origin, ipc, controller.signal);
  assert.equal(await page.loaded, true);
  page.release(true);
  const event = { sender: contents, senderFrame: contents.mainFrame };
  const rect = { x: 18, y: 32, width: 60, height: 24 };
  ipc.emit('desktop:visible-control', event, nonce, rect);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(ipc.listenerCount('desktop:visible-control'), 1);
  image = Buffer.from([255, 255, 255, 255, 32, 32, 32, 255]);
  ipc.emit('desktop:visible-control', event, nonce, rect);
  assert.equal(await page.frame, true);
  assert.equal(ipc.listenerCount('desktop:visible-control'), 0);

  const canceled = prepareDesktopPage(contents, origin + '/chat', origin, ipc, controller.signal);
  controller.abort();
  assert.equal(await canceled.frame, false);
});

test('a missing display surface requests only the trusted control clip and releases its debugger', async () => {
  let attached = false;
  const commands = [];
  const contents = {
    capturePage: async () => { throw new Error('surface unavailable'); },
    isDevToolsOpened: () => false,
    debugger: {
      isAttached: () => attached,
      attach() { attached = true; },
      detach() { attached = false; },
      async sendCommand(command, options) {
        commands.push([command, options]);
        if (command === 'Page.getLayoutMetrics') return { cssVisualViewport: { pageX: 1, pageY: 2 } };
        return { data: Buffer.from('control').toString('base64') };
      },
    },
  };
  const rect = { x: 20, y: 15, width: 90, height: 25 };
  assert.equal((await captureControlPixels(contents, rect, b => b)).toString(), 'control');
  assert.deepEqual(commands[1][1].clip, { x: 21, y: 17, width: 90, height: 25, scale: 1 });
  assert.equal(commands[1][1].captureBeyondViewport, false);
  assert.equal(attached, false);
  contents.isDevToolsOpened = () => true;
  await assert.rejects(captureControlPixels(contents, rect), /surface unavailable/);
  assert.equal(commands.length, 2);
});

test('prepareDesktopPage returns loaded true when loadURL rejects with ERR_ABORTED (-3) on same origin', async t => {
  const server = createServer((_req, res) => res.end('ok'));
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => new Promise(resolve => server.close(resolve)));
  const origin = 'http://127.0.0.1:' + server.address().port;
  const ipc = new EventEmitter();
  const contents = new EventEmitter();
  contents.id = 31;
  contents.mainFrame = { url: origin + '/chat?dt_workspace=ws1' };
  contents.session = { webRequest: { onErrorOccurred() {}, onBeforeRequest() {} } };
  contents.send = () => {};
  contents.isDestroyed = () => false;
  contents.getURL = () => origin + '/chat?dt_workspace=ws1';
  contents.loadURL = async () => {
    const err = new Error('ERR_ABORTED (-3) loading');
    err.errno = -3;
    err.code = 'ERR_ABORTED';
    throw err;
  };
  const page = prepareDesktopPage(contents, origin + '/chat', origin, ipc);
  assert.equal(await page.loaded, true);
  page.dispose();
  page.release(true);
});

test('safeLoadDesktopURL skips loadURL when already on target origin and pathname', async () => {
  const origin = 'http://127.0.0.1:41234';
  let loadCalls = 0;
  const contents = {
    isDestroyed: () => false,
    getURL: () => origin + '/chat?dt_workspace=ws1',
    isLoadingMainFrame: () => false,
    loadURL: async () => { loadCalls += 1; },
  };
  assert.equal(await safeLoadDesktopURL(contents, origin + '/chat'), true);
  assert.equal(loadCalls, 0);
});

test('safeLoadDesktopURL resolves true without retrying when -3 settles on same-origin login redirect', async () => {
  const origin = 'http://127.0.0.1:41234';
  let loadCalls = 0;
  let currentUrl = '';
  const contents = {
    isDestroyed: () => false,
    getURL: () => currentUrl,
    isLoadingMainFrame: () => false,
    loadURL: async () => {
      loadCalls += 1;
      currentUrl = origin + '/login?next=%2Fchat';
      const err = new Error('ERR_ABORTED (-3)');
      err.errno = -3;
      err.code = 'ERR_ABORTED';
      throw err;
    },
  };
  assert.equal(
    await safeLoadDesktopURL(contents, origin + '/chat', { maxRetries: 2, retryDelayMs: 5, settleDelayMs: 5 }),
    true,
  );
  assert.equal(loadCalls, 1);
});

test('safeLoadDesktopURL retries on -3 when URL stays blank and succeeds on retry', async () => {
  const origin = 'http://127.0.0.1:41234';
  let loadCalls = 0;
  let currentUrl = '';
  const contents = {
    isDestroyed: () => false,
    getURL: () => currentUrl,
    isLoadingMainFrame: () => false,
    loadURL: async target => {
      loadCalls += 1;
      if (loadCalls === 1) {
        const err = new Error('ERR_ABORTED (-3)');
        err.errno = -3;
        throw err;
      }
      currentUrl = target;
    },
  };
  assert.equal(
    await safeLoadDesktopURL(contents, origin + '/chat', { maxRetries: 2, retryDelayMs: 5, settleDelayMs: 5 }),
    true,
  );
  assert.equal(loadCalls, 2);
});

test('safeLoadDesktopURL rethrows non-(-3) immediately and rethrows -3 fail-closed after exhausting retries', async () => {
  const origin = 'http://127.0.0.1:41234';
  assert.equal(isAbortedNavigationError(null), false);
  assert.equal(isAbortedNavigationError(undefined), false);
  assert.equal(isAbortedNavigationError({ errno: -3 }), true);
  assert.equal(isAbortedNavigationError({ code: 'ERR_ABORTED' }), true);
  assert.equal(isAbortedNavigationError(new Error('Navigation (-3) failed')), true);
  assert.equal(isAbortedNavigationError(new Error('ERR_CONNECTION_REFUSED (-102)')), false);

  let nonAbortCalls = 0;
  const nonAbortContents = {
    isDestroyed: () => false,
    getURL: () => '',
    isLoadingMainFrame: () => false,
    loadURL: async () => {
      nonAbortCalls += 1;
      const err = new Error('ERR_CONNECTION_REFUSED (-102)');
      err.errno = -102;
      err.code = 'ERR_CONNECTION_REFUSED';
      throw err;
    },
  };
  await assert.rejects(
    safeLoadDesktopURL(nonAbortContents, origin + '/chat', { maxRetries: 2, retryDelayMs: 5, settleDelayMs: 5 }),
    /ERR_CONNECTION_REFUSED/,
  );
  assert.equal(nonAbortCalls, 1);

  let abortCalls = 0;
  const failClosedContents = {
    isDestroyed: () => false,
    getURL: () => 'about:blank',
    isLoadingMainFrame: () => false,
    loadURL: async () => {
      abortCalls += 1;
      const err = new Error('ERR_ABORTED (-3)');
      err.errno = -3;
      err.code = 'ERR_ABORTED';
      throw err;
    },
  };
  await assert.rejects(
    safeLoadDesktopURL(failClosedContents, origin + '/chat', { maxRetries: 2, retryDelayMs: 5, settleDelayMs: 5 }),
    /ERR_ABORTED/,
  );
  assert.equal(abortCalls, 3);
});

test('a renderer abort poisons only its queued preview and keeps the backend gate closed', { timeout: 6000 }, async t => {
  const server = createServer();
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => server.close());
  const origin = 'http://127.0.0.1:' + server.address().port;
  const url = origin + '/chat';
  for (const phase of ['queued', 'background', 'shutdown']) {
    let intercept, failed, sent = false;
    const calls = [];
    const contents = Object.assign(new EventEmitter(), {
      id: 1, mainFrame: { url }, getURL: () => url, isDestroyed: () => false,
      session: { webRequest: {
        onBeforeRequest(_filter, fn) { intercept = fn; },
        onErrorOccurred(_filter, fn) { failed = fn; },
      } },
      send() {},
      loadURL: async target => { assert.equal(target, url); calls.push('load'); contents.emit('dom-ready'); },
    });
    const lifetime = new AbortController();
    const page = prepareDesktopPage(contents, url, 'http://127.0.0.1:18801', new EventEmitter(), lifetime.signal);
    assert.equal(await page.loaded, true);
    const request = (id, path, webContentsId = 1) => new Promise(resolve =>
      intercept({ id, url: origin + path, method: 'GET', webContentsId }, resolve));
    const abort = id => failed({ id, webContentsId: 1, error: 'net::ERR_ABORTED' });
    assert.equal(typeof failed, 'function');
    assert.equal((await request(2, '/api/sessions', 2)).cancel, false);
    assert.equal((await request(3, '/_next/static/app.js')).cancel, false);
    abort(2);
    abort(3);
    assert.equal(page.usable(), true);
    const background = phase === 'background';
    const cancelled = request(4, background ? '/api/sessions' : '/api/modules?view=navigation');
    if (background) {
      const admitted = request(5, '/api/auth/status');
      page.release(true);
      assert.equal((await admitted).cancel, false);
      abort(5); // Past the preview gate, no longer a queued request.
      assert.equal(page.usable(), true);
    }
    abort(4);
    assert.equal(page.usable(), false);
    assert.equal(await page.invalidated, false);
    const later = request(6, '/api/question-notebook/practice/today-queue').then(result => {
      sent = true;
      return result;
    });
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(sent, false, 'a cancelled fetch must not release the next request');
    if (phase === 'shutdown') lifetime.abort();
    else page.release(true);
    assert.equal((await cancelled).cancel, true);
    assert.equal((await later).cancel, true);
    assert.equal(intercept, undefined);
    assert.equal(failed, undefined);
    if (phase === 'shutdown') continue;
    await handoffDesktopPage({
      preload: page, current: () => true, runtimeId: 'new',
      navigate: options => safeLoadDesktopURL(contents, url, options),
      paint: async () => { calls.push('paint'); return true; },
      health: async () => { calls.push('health'); return { healthy: true, runtimeId: 'new' }; },
      mount: () => { calls.push('mount'); },
    });
    assert.deepEqual(calls, ['load', 'load', 'paint', 'health', 'mount']);
  }
});

test('the attached launcher rechecks an interrupted preview before revealing the same URL', async () => {
  const entry = 'http://127.0.0.1:9000/chat';
  for (const mode of ['clean', 'invalidated', 'timeout']) {
    const calls = [];
    const contents = { getURL: () => entry, loadURL: async target => {
      assert.equal(target, entry);
      calls.push('load');
    } };
    let cancel;
    let current = mode !== 'timeout';
    const prepared = {
      loaded: Promise.resolve(true), frame: new Promise(() => {}),
      invalidated: new Promise(resolve => { cancel = () => { current = false; resolve(false); }; }),
      usable: () => current, release: allowed => { if (!allowed) cancel(); },
      dispose: () => calls.push('dispose'),
    };
    const paint = async () => {
      calls.push('paint');
      if (mode === 'invalidated' && current) {
        cancel();
        return new Promise(() => {});
      }
      return true;
    };
    assert.equal(await paintAttachedDesktopPage(contents, entry, prepared, paint), true);
    assert.deepEqual(calls, mode === 'clean' ? ['paint', 'dispose'] :
      mode === 'timeout' ? ['load', 'paint', 'dispose'] : ['paint', 'load', 'paint', 'dispose']);
  }
});

for (const broken of ['desktop:observe-content', 'desktop:end-content-observation']) {
  test(`a renderer disappearing on ${broken} releases queued preview requests and observers`, async t => {
    const server = createServer();
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
    t.after(() => server.close());
    const origin = 'http://127.0.0.1:' + server.address().port;
    const ipc = new EventEmitter();
    let intercept, failed;
    const contents = Object.assign(new EventEmitter(), {
      id: 1, mainFrame: { url: origin + '/chat' }, isDestroyed: () => false,
      session: { webRequest: {
        onBeforeRequest(_filter, fn) { intercept = fn; },
        onErrorOccurred(_filter, fn) { failed = fn; },
      } },
      send(channel) { if (channel === broken) throw new Error('renderer disconnected'); },
      loadURL: async () => { contents.emit('dom-ready'); },
    });
    const page = prepareDesktopPage(contents, contents.mainFrame.url, origin, ipc);
    assert.equal(await page.loaded, true);
    const replies = [];
    for (const path of ['/api/auth/status', '/api/sessions']) {
      intercept({ id: path, url: origin + path, method: 'GET', webContentsId: 1 }, r => replies.push(r));
    }
    assert.doesNotThrow(() => page.release(broken === 'desktop:observe-content'));
    assert.equal(await page.frame, false);
    assert.equal(page.usable(), false);
    assert.deepEqual(replies, [{ cancel: true }, { cancel: true }]);
    assert.equal(ipc.listenerCount('desktop:usable-frame'), 0);
    assert.equal(ipc.listenerCount('desktop:visible-control'), 0);
    assert.equal(contents.listenerCount('dom-ready'), 0);
    assert.equal(intercept, undefined);
    assert.equal(failed, undefined);
    page.dispose();
  });
}

for (const failure of ['identity', 'offline', 'timeout', 'superseded', 'success', 'slow-valid', 'slow-invalid']) {
  test(`handoff (${failure}) releases deferred reads only after verified mount`, async t => {
    const slow = failure.startsWith('slow-');
    const success = failure === 'success' || failure === 'slow-valid';
    const server = createServer();
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
    t.after(() => server.close());
    const origin = 'http://127.0.0.1:' + server.address().port;
    const ipc = new EventEmitter();
    let intercept, nonce, active = true, mounted = false;
    const contents = Object.assign(new EventEmitter(), {
      id: 7, mainFrame: { url: origin + '/chat' }, isDestroyed: () => false,
      session: { webRequest: {
        onBeforeRequest(_filter, fn) { intercept = fn; },
        onErrorOccurred() {},
      } },
      send(_name, id) { nonce = id; },
      loadURL: async () => { contents.emit('dom-ready'); },
    });
    const preload = prepareDesktopPage(contents, origin + '/chat', origin, ipc);
    assert.equal(await preload.loaded, true);
    let admittedEarly = false;
    const read = new Promise(resolve =>
      intercept({ id: 3, method: 'GET', url: origin + '/api/sessions', webContentsId: 7 }, result => {
        admittedEarly = !result.cancel && !mounted;
        resolve(result);
      }));
    if (slow) t.mock.timers.enable({ apis: ['setTimeout'] });
    preload.release(true);
    // If the host proves paint first, the renderer never sends a frame IPC.
    if (!slow) ipc.emit('desktop:usable-frame', { sender: contents, senderFrame: contents.mainFrame }, nonce);
    const result = handoffDesktopPage({
      preload, runtimeId: 'local', current: () => active, timeout: slow ? 30000 : 200,
      navigate: () => assert.fail('unexpected navigation'), paint: async () => true,
      health: async () => {
        if (failure === 'offline') throw new Error('offline');
        if (failure === 'timeout') return new Promise(() => {});
        if (failure === 'superseded') active = false;
        if (slow) t.mock.timers.tick(8000);
        const wrong = failure === 'identity' || failure === 'slow-invalid';
        return { healthy: true, runtimeId: wrong ? 'foreign' : 'local' };
      },
      mount: async check => { check(); mounted = true; },
    });
    if (success) assert.equal(await result, true);
    else await assert.rejects(result, /identity mismatch|offline|timed out|superseded/);
    assert.equal(mounted, success);
    assert.deepEqual(await read, { cancel: !success });
    assert.equal(admittedEarly, false);
    assert.equal(intercept, undefined);
  });
}

for (const race of ['pending', 'connected', 'closed']) {
  test(`cancelled preview rejects a ${race} loopback probe and releases the socket`, async t => {
    let socket, navigations = 0;
    t.mock.method(net.Socket.prototype, 'connect', function () {
      socket = this;
      return this; // Keep the real socket and timers, without dialing a port.
    });
    const contents = Object.assign(new EventEmitter(), {
      id: 1, isDestroyed: () => false, send() {},
      session: { webRequest: { onBeforeRequest() {}, onErrorOccurred() {} } },
      loadURL: async () => { ++navigations; },
    });
    const lifetime = new AbortController();
    const origin = 'http://127.0.0.1:18627';
    const page = prepareDesktopPage(contents, origin + '/chat', origin, new EventEmitter(), lifetime.signal);
    assert.ok(socket);
    t.after(() => socket.destroy());
    if (race === 'connected') socket.emit('connect');
    if (race === 'closed') socket.destroy();
    lifetime.abort();
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(socket.destroyed, true);
    const deadline = new Promise(resolve => setImmediate(() => resolve('pending')));
    assert.equal(await Promise.race([page.available, deadline]), false);
    assert.equal(await page.loaded, false);
    assert.equal(navigations, 0);
    assert.equal(page.usable(), false);
  });
}

test('refused frontend probes release abort listeners between retries', async t => {
  const lifetime = new AbortController();
  const Controller = AbortController;
  let probe;
  t.mock.method(globalThis, 'AbortController', function () {
    const controller = new Controller();
    probe ??= controller.signal;
    return controller;
  });
  const listeners = [];
  t.mock.method(net.Socket.prototype, 'connect', function () {
    setImmediate(() => {
      listeners.push(getEventListeners(probe, 'abort').length);
      this.destroy(new Error('connection refused'));
      if (listeners.length === 4) lifetime.abort();
    });
    return this;
  });
  const contents = Object.assign(new EventEmitter(), {
    id: 1, isDestroyed: () => false, send() {},
    session: { webRequest: { onBeforeRequest() {}, onErrorOccurred() {} } },
  });
  const origin = 'http://127.0.0.1:18627';
  const page = prepareDesktopPage(contents, origin + '/chat', origin, new EventEmitter(), lifetime.signal);
  t.after(() => lifetime.abort());
  assert.equal(await page.available, false);
  assert.deepEqual(listeners, [1, 1, 1, 1]);
  assert.equal(getEventListeners(probe, 'abort').length, 0);
});

for (const failure of ['stop', 'request', 'error', 'reply']) {
  test(`a lost ${failure} handle cannot strand other requests when cancelling navigation`, async t => {
    t.mock.method(net.Socket.prototype, 'connect', function () {
      setImmediate(() => this.emit('connect'));
      return this;
    });
    const ipc = new EventEmitter();
    const origin = 'http://127.0.0.1:18627';
    const dropped = [];
    const gone = name => {
      dropped.push(name);
      if (name === failure) throw new Error('Object has been destroyed');
    };
    let intercept, finish;
    const contents = Object.assign(new EventEmitter(), {
      id: 1, isDestroyed: () => false, send() {},
      session: { webRequest: {
        onBeforeRequest(filter, fn) {
          if (filter === null) gone('request');
          intercept = fn;
        },
        onErrorOccurred(filter) { if (filter === null) gone('error'); },
      } },
      loadURL: () => new Promise(resolve => { finish = resolve; }),
      stop: () => gone('stop'),
    });
    const page = prepareDesktopPage(contents, origin + '/chat', origin, ipc);
    assert.equal(await page.available, true);
    assert.equal(typeof finish, 'function');
    t.after(() => finish());
    const replies = [];
    for (const path of ['/api/auth/status', '/api/sessions', '/api/settings/current']) {
      intercept({ id: path, url: origin + path, method: 'GET', webContentsId: 1 }, result => {
        if (path === '/api/auth/status') gone('reply');
        replies.push([path, result.cancel]);
      });
    }
    assert.doesNotThrow(() => page.release(false));
    page.release(true);
    page.dispose();
    assert.equal(await page.invalidated, false);
    assert.equal(await page.frame, false);
    assert.equal(page.usable(), false);
    assert.equal(ipc.listenerCount('desktop:usable-frame'), 0);
    assert.deepEqual(dropped.sort(), ['error', 'reply', 'request', 'stop']);
    assert.deepEqual(replies.sort(), [
      ...(failure === 'reply' ? [] : [['/api/auth/status', true]]),
      ['/api/sessions', true], ['/api/settings/current', true],
    ]);
    finish();
    assert.equal(await page.loaded, false);
  });
}

for (const status of [200, 307]) {
  test(`cancelling a learning page probe invalidates pending HEAD ${status} results`, async t => {
    const lifetime = new AbortController();
    const url = 'http://127.0.0.1:18627/chat';
    const headers = status === 200 ? { 'content-type': 'text/html' } : { location: '/login' };
    const fetch = t.mock.method(globalThis, 'fetch', async () => new Response(null, { status, headers }));
    const ready = waitForLearningPage(url, lifetime.signal);
    lifetime.abort();
    assert.equal(await ready, false);
    assert.equal(fetch.mock.callCount(), 1);
    const [, options] = fetch.mock.calls[0].arguments;
    assert.equal(options.method, 'HEAD');
    assert.equal(options.redirect, 'manual');
    assert.equal(options.signal.aborted, true);
  });
}

test('a late HTML response after the attempt deadline requires a fresh probe', async t => {
  const lifetime = new AbortController();
  const expired = new AbortController();
  let attempts = 0;
  t.mock.method(AbortSignal, 'timeout', () => attempts ? lifetime.signal : expired.signal);
  t.mock.method(globalThis, 'fetch', async () => {
    if (++attempts === 1) expired.abort();
    if (attempts > 2) lifetime.abort();
    return new Response(null, { headers: { 'content-type': 'text/html' } });
  });
  assert.equal(await waitForLearningPage('http://127.0.0.1:18627/chat', lifetime.signal), true);
  assert.equal(attempts, 2);
});
