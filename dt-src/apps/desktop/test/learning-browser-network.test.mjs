import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { mkdtemp, rm } from 'node:fs/promises';
import { registerHooks } from 'node:module';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';

const hooks = registerHooks({
  resolve(name, context, next) {
    if (name !== 'electron') return next(name, context);
    const source = `
      import { EventEmitter } from 'node:events';
      export const ipcMain = new EventEmitter(), app = {}, session = {};
      export const BrowserWindow = {};
      export class WebContentsView {
        constructor({ webPreferences }) { this.webContents = webPreferences.session.contents; }
        setVisible() {}
      }
    `;
    return { shortCircuit: true, url: 'data:text/javascript,' + encodeURIComponent(source) };
  },
});
const { app, ipcMain, session } = await import('electron');
const { attachLearningBrowser } = await import('../src/learning-browser.mjs');
hooks.deregister();

async function fixture(t, guest) {
  const profile = await mkdtemp(path.join(tmpdir(), 'lucern-network-'));
  t.after(() => rm(profile, { recursive: true, force: true }));
  app.getPath = () => profile;
  const events = [];
  const window = Object.assign(new EventEmitter(), {
    isDestroyed: () => false, getContentBounds: () => ({ width: 800, height: 600 }),
    contentView: { addChildView() {}, removeChildView() {} },
  });
  const owner = {
    mainFrame: {}, isDestroyed: () => false, getZoomFactor: () => 1,
    getURL: () => 'http://127.0.0.1:18627/learning/video-browser',
    send(channel, payload) { if (channel === 'learning-browser:event') events.push(payload.type); },
    session: { fetch: async url => Response.json(url.endsWith('/auth/status')
      ? { authenticated: true, user_id: guest.userId ?? 'fixture' } : guest.route ?? { mode: 'system' }) },
  };
  let command;
  ipcMain.handle = (name, fn) => { if (name === 'learning-browser:command') command = fn; };
  ipcMain.removeHandler = () => { command = undefined; };
  session.fromPartition = () => guest;
  let current = owner;
  const browser = attachLearningBrowser(window, () => current);
  t.after(() => window.emit('closed'));
  const run = (action, payload) => command({ sender: owner, senderFrame: owner.mainFrame }, action, payload);
  const open = () => run('open', { url: 'https://www.youtube.com/watch?v=testfixture' });
  return { browser, events, open, owner, window, run, replaceOwner(next) { current = next; } };
}

for (const fault of ['throw', 'reject', 'stall', 'partition']) {
  test(`study session resume still reaches the owner on ${fault}`, async t => {
    let resets = 0;
    const guest = {
      getUserAgent: () => 'fixture', setUserAgent() {},
      setProxy() { throw new Error('offline'); }, // Bind the account without opening a guest.
      closeAllConnections() {
        ++resets;
        if (fault === 'throw') throw new Error('session closed');
        if (fault === 'reject') return Promise.reject(new Error('offline'));
        return new Promise(() => {});
      },
    };
    const { browser, events, open } = await fixture(t, guest);
    assert.equal((await open()).error, 'browser_connection_failed');
    browser.onPowerSuspend();
    if (fault === 'partition') session.fromPartition = () => { throw new Error('partition closed'); };
    assert.doesNotThrow(() => browser.onPowerResume());
    assert.equal(resets, fault === 'partition' ? 0 : 1);
    assert.deepEqual(events.slice(-2), ['power-suspend', 'power-resume']);
  });
}

function studySession() {
  let url = '';
  const contents = Object.assign(new EventEmitter(), {
    isDestroyed: () => false, setWindowOpenHandler() {}, close() {},
    isAudioMuted: () => false, setAudioMuted() {}, async executeJavaScriptInIsolatedWorld() {},
    getUserAgent: () => 'fixture', setUserAgent() {},
    getURL: () => url, getTitle: () => '', isLoading: () => false,
    navigationHistory: { canGoBack: () => false, canGoForward: () => false },
    async loadURL(target) { url = target; },
  });
  return Object.assign(new EventEmitter(), {
    contents, getUserAgent: () => 'fixture', setUserAgent() {},
    setPermissionCheckHandler() {}, setPermissionRequestHandler() {},
    webRequest: { onBeforeRequest() {} },
    async setProxy() {}, async clearAuthCache() {}, async clearHostResolverCache() {},
    async closeAllConnections() {},
  });
}

function proxyChallenge(contents, overrides = {}) {
  const answers = [];
  contents.emit('login', { preventDefault() {} }, {},
    { isProxy: true, host: 'proxy.invalid', port: 3128, ...overrides }, (...args) => answers.push(args));
  assert.equal(answers.length, 1);
  return answers[0];
}

for (const fault of ['setProxy', 'clearAuthCache', 'clearHostResolverCache', 'closeAllConnections']) {
  test(`a proxy change interrupted by ${fault} must reapply the previous route`, async t => {
    const guest = studySession();
    const modes = [];
    const proxy = { mode: 'proxy', proxy_url: 'http://local:fixture@proxy.invalid:3128' };
    guest.route = proxy;
    guest.setProxy = async config => modes.push(config.mode);
    const { open } = await fixture(t, guest);
    const challenge = () => proxyChallenge(guest.contents);
    assert.equal((await open()).ok, true);
    assert.deepEqual(challenge(), ['local', 'fixture']);
    const original = guest[fault];
    guest.route = { mode: 'system' };
    guest[fault] = async (...args) => { await original(...args); throw new Error('offline'); };
    assert.equal((await open()).error, 'browser_connection_failed');
    const interrupted = challenge();
    guest[fault] = original;
    guest.route = proxy;
    assert.equal((await open()).ok, true);
    assert.equal((await open()).ok, true);
    assert.deepEqual(modes, ['fixed_servers', 'system', 'fixed_servers']);
    assert.deepEqual(interrupted, []);
    assert.deepEqual(challenge(), ['local', 'fixture']);
  });
}

for (const action of ['hide', 'navigate', 'close']) {
  test(`a completed proxy reset cannot resume a stale view after ${action}`, async t => {
    const guest = studySession();
    const { browser, open, owner, window } = await fixture(t, guest);
    assert.equal((await open()).ok, true);
    const resetting = Promise.withResolvers();
    const finish = Promise.withResolvers();
    let setups = 0;
    guest.route = { mode: 'proxy', proxy_url: 'http://local:fixture@proxy.invalid:3128' };
    guest.setProxy = async () => { ++setups; };
    guest.closeAllConnections = () => { resetting.resolve(); return finish.promise; };
    const pending = open();
    assert.equal(await Promise.race([resetting.promise.then(() => 'reset'), pending]), 'reset');
    const previous = owner.getURL;
    if (action === 'navigate') owner.getURL = () => 'http://127.0.0.1:18627/chat';
    if (action === 'hide') browser.hide();
    if (action === 'close') window.emit('closed');
    finish.resolve();
    await pending;
    assert.deepEqual(proxyChallenge(guest.contents), []);
    if (action !== 'close') {
      owner.getURL = previous;
      assert.equal((await open()).ok, true);
      assert.equal(setups, 2);
    }
  });
}

for (const fault of ['detach', 'close once', 'close twice', 'manual']) {
  test(`study teardown detaches IPC on native ${fault} failure`, async t => {
    const guest = studySession();
    guest.route = { mode: 'proxy', proxy_url: 'http://fixture:test@proxy.invalid:3128' };
    const { window, open, run } = await fixture(t, guest);
    assert.equal((await open()).ok, true);
    const expected = ipcMain.listenerCount('lucern-guest:telemetry') - 1;
    let attempts = 0, closed = 0;
    guest.contents.close = () => {
      ++attempts;
      if (fault === 'close twice' || (attempts === 1 && fault !== 'detach')) {
        throw new Error('native child busy');
      }
      ++closed;
    };
    if (fault === 'manual') {
      assert.equal((await run('clear')).error, 'browser_connection_failed');
      assert.equal(ipcMain.listenerCount('lucern-guest:telemetry'), expected + 1);
    }
    if (fault === 'detach') window.contentView.removeChildView = () => { throw new Error('parent gone'); };
    assert.doesNotThrow(() => window.emit('closed'));
    assert.equal(ipcMain.listenerCount('lucern-guest:telemetry'), expected);
    assert.throws(() => run('state'), TypeError);
    assert.deepEqual(proxyChallenge(guest.contents), []);
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(attempts, fault === 'detach' ? 1 : 2);
    assert.equal(closed, fault === 'close twice' ? 0 : 1);
  });
}

test('a persistent study partition releases the retired window policy before reuse', async t => {
  const guest = studySession();
  let before, check, request;
  guest.webRequest.onBeforeRequest = (_filter, fn) => { before = fn; };
  guest.setPermissionCheckHandler = fn => { check = fn; };
  guest.setPermissionRequestHandler = fn => { request = fn; };
  const allowed = url => {
    const results = [];
    before({ url }, ({ cancel }) => results.push(!cancel));
    assert.equal(results.length, 1);
    return results[0];
  };
  const permission = (name, expected) => {
    assert.equal(check(null, name), expected);
    const replies = [];
    request(null, name, value => replies.push(value));
    assert.deepEqual(replies, [expected]);
  };
  const origin = 'http://10.1.2.3:8080';
  const publicUrl = 'https://www.youtube.com/';
  for (let i = 0; i < 2; ++i) {
    guest.contents = studySession().contents;
    const { open, run, window } = await fixture(t, guest);
    assert.equal((await open()).ok, true);
    assert.equal(allowed(publicUrl), true);
    assert.equal(allowed(origin), false);
    assert.equal((await run('trust-campus-intranet', { confirmed: true, origin })).ok, true);
    assert.equal(allowed(origin + '/course'), true);
    for (const url of ['http://10.1.2.3:8081', 'https://127.0.0.1/', 'https://[::1]/', 'http://169.254.169.254/']) {
      assert.equal(allowed(url), false);
    }
    if (i) {
      assert.equal((await run('untrust-campus-intranet', { origin })).ok, true);
      assert.equal(allowed(origin), false);
    }
    permission('fullscreen', true);
    permission('camera', false);
    window.emit('closed');
    assert.equal(allowed(origin), false);
    assert.equal(allowed(publicUrl), false);
    permission('fullscreen', false);
    assert.equal(guest.listenerCount('will-download'), 1);
    let denied = 0;
    guest.emit('will-download', { preventDefault() { ++denied; } });
    assert.equal(denied, 1);
  }
});

for (const phase of ['probe', 'proxy', 'failed probe', 'new document']) {
  test(`a study open abandons a replaced main renderer during ${phase}`, async t => {
    const guest = studySession();
    guest.route = { mode: 'proxy', proxy_url: 'http://fixture:test@proxy.invalid:3128' };
    const { owner, open, replaceOwner } = await fixture(t, guest);
    const fetch = owner.session.fetch;
    const started = Promise.withResolvers();
    const resume = Promise.withResolvers();
    let loads = 0, resets = 0, probes = 0;
    guest.contents.loadURL = async () => { ++loads; };
    guest.setProxy = async () => {
      ++resets;
      if (phase === 'proxy') {
        started.resolve();
        await resume.promise;
      }
    };
    owner.session.fetch = async (url, options) => {
      ++probes;
      if (phase !== 'proxy' && url.endsWith('/auth/status')) {
        started.resolve();
        await resume.promise;
        if (phase === 'failed probe') throw new Error('offline');
      }
      return fetch(url, options);
    };
    const result = open();
    assert.equal(await Promise.race([started.promise.then(() => 'started'), result]), 'started');
    if (phase === 'new document') owner.mainFrame = {};
    else replaceOwner({ ...owner, mainFrame: {} });
    resume.resolve();
    const stale = await result;
    assert.equal(probes, 2);
    assert.equal(resets, phase === 'proxy' ? 1 : 0);
    assert.equal(loads, 0);
    assert.equal(stale.state, undefined);
    replaceOwner(owner);
    owner.session.fetch = fetch;
    assert.equal((await open()).ok, true);
    assert.equal(loads, 1);
    assert.deepEqual(proxyChallenge(guest.contents), ['fixture', 'test']);
  });
}

test('a newer study status retires a pending request without losing the current account', async t => {
  const guest = studySession();
  const { open, owner, run } = await fixture(t, guest);
  assert.equal((await open()).ok, true);
  const fetch = owner.session.fetch;
  const delayed = Promise.withResolvers();
  let signal;
  owner.session.fetch = (_url, options) => {
    signal = options.signal;
    signal.addEventListener('abort', () => delayed.reject(signal.reason), { once: true });
    return delayed.promise;
  };
  const previous = run('state');
  owner.session.fetch = fetch;
  const current = await run('state');
  delayed.resolve(Response.json({ authenticated: false }));
  assert.deepEqual(await previous, { ok: true });
  assert.equal(signal.aborted, true);
  assert.equal(current.ok, true);
  assert.match(current.state.url, /testfixture/);
});

for (const step of ['hide', 'close', 'navigate', 'new owner', 'new account', 'logout']) {
  test(`a stale study status cannot retire another view on ${step}`, async t => {
    const guest = studySession();
    const { open, owner, replaceOwner, run, browser, window } = await fixture(t, guest);
    assert.equal((await open()).ok, true);
    let closes = 0;
    guest.contents.close = () => { ++closes; };
    const resume = Promise.withResolvers();
    const fetch = owner.session.fetch;
    let pending;
    owner.session.fetch = async (_url, { signal }) => {
      pending = signal;
      await resume.promise; // Simulate a late success even after abort.
      return Response.json({ authenticated: false });
    };
    const status = run('state');
    assert.ok(pending);
    owner.session.fetch = fetch;
    if (step === 'hide') browser.hide();
    if (step === 'close') window.emit('closed');
    if (step === 'navigate') owner.getURL = () => 'http://127.0.0.1:18627/chat';
    if (step === 'new owner') replaceOwner({ ...owner, mainFrame: {} });
    if (step === 'new account') {
      guest.userId = 'next';
      guest.route = { mode: 'proxy', proxy_url: 'http://next:fixture@proxy.invalid:3128' };
      const second = studySession();
      second.contents.close = () => { ++closes; };
      session.fromPartition = () => second;
      assert.equal((await open()).ok, true);
      guest.contents = second.contents;
    }
    const cancelled = pending.aborted;
    resume.resolve();
    const response = await status;
    assert.equal(closes, ['close', 'new account', 'logout'].includes(step) ? 1 : 0);
    if (step === 'logout') {
      assert.equal(response.ok, true);
      assert.equal(response.state.url, '');
    } else {
      assert.equal(response.state, undefined);
      if (!['navigate', 'new owner'].includes(step)) assert.equal(cancelled, true);
    }
    if (step === 'new account') assert.deepEqual(proxyChallenge(guest.contents), ['next', 'fixture']);
  });
}

for (const step of ['active', 'already hidden', 'hide', 'close', 'new page', 'new open', 'opening', 'sleep', 'suspended']) {
  test(`an OOM retry belongs to the visible study page on ${step}`, async t => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const guest = studySession();
    guest.clearCache = async () => {};
    const { browser, owner, open, window, replaceOwner } = await fixture(t, guest);
    assert.equal((await open()).ok, true);
    const previous = guest.contents;
    guest.contents = studySession().contents;
    const fetch = owner.session.fetch;
    const hold = Promise.withResolvers();
    let probes = 0, loads = 0;
    owner.session.fetch = async (...args) => {
      ++probes;
      if (step === 'new open' || step === 'opening') await hold.promise;
      return fetch(...args);
    };
    guest.contents.loadURL = async () => { ++loads; };
    if (step === 'already hidden') browser.hide();
    let manual;
    if (step === 'opening') {
      manual = open();
      await new Promise(resolve => setImmediate(resolve));
      assert.equal(probes, 2);
    }
    previous.emit('render-process-gone', {}, { reason: 'oom' });
    if (step === 'hide') browser.hide();
    if (step === 'close') window.emit('closed');
    if (step === 'new page') replaceOwner({ ...owner, mainFrame: {} });
    if (step === 'sleep') browser.onPowerSuspend();
    if (step === 'suspended') browser.onResourceGuardLevel('SUSPENDED');
    if (step === 'new open') manual = open();
    await new Promise(resolve => setImmediate(resolve));
    t.mock.timers.tick(1500);
    hold.resolve();
    await manual;
    await new Promise(resolve => setImmediate(resolve));
    const expected = step === 'active' || manual;
    assert.equal(probes, expected ? 2 : 0);
    assert.equal(loads, expected ? 1 : 0);
  });
}

for (const timing of ['window-close', 'clear', 'destroyed']) {
  test(`a missing study webContents releases its view on ${timing}`, async t => {
    const guest = studySession();
    const { open, run, window } = await fixture(t, guest);
    let child, removed = 0, cleared = 0;
    window.contentView.addChildView = view => { child = view; };
    window.contentView.removeChildView = view => { assert.equal(view, child); ++removed; };
    guest.clearStorageData = async () => { ++cleared; };
    guest.clearCache = async () => {};
    assert.equal((await open()).ok, true);
    const previous = child;
    const wc = guest.contents;
    // Electron removes this property once the native contents have gone away.
    previous.webContents = undefined;
    try {
      if (timing === 'window-close') {
        const count = ipcMain.listenerCount('lucern-guest:telemetry');
        window.emit('closed');
        assert.equal(ipcMain.listenerCount('lucern-guest:telemetry'), count - 1);
        assert.throws(() => run('state'), TypeError);
      } else if (timing === 'clear') {
        assert.equal((await run('clear')).ok, true);
        assert.equal(cleared, 1);
      } else {
        wc.emit('destroyed');
        guest.contents = studySession().contents;
        assert.equal((await open()).ok, true);
        assert.notEqual(child, previous);
        assert.deepEqual(proxyChallenge(wc), []);
      }
      assert.equal(removed, 1);
    } finally {
      previous.webContents = wc;
    }
  });
}

test('a destroyed study renderer cannot block OOM teardown by losing its URL', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const guest = studySession();
  const { open, window } = await fixture(t, guest);
  assert.equal((await open()).ok, true);
  let removed = 0, cleared = 0;
  window.contentView.removeChildView = () => { ++removed; };
  guest.clearCache = async () => { ++cleared; };
  guest.contents.isDestroyed = () => true;
  guest.contents.getURL = () => { throw new Error('Object has been destroyed'); };
  guest.contents.emit('render-process-gone', {}, { reason: 'oom' });
  assert.equal(removed, 1);
  assert.equal(cleared, 1);
});

for (const stage of ['oom', 'pressure', 'retention']) {
  for (const fault of ['partition', 'throw', 'reject']) {
    test(`study memory cleanup survives cache ${fault} during ${stage}`, async t => {
      t.mock.timers.enable({ apis: ['setTimeout'] });
      const guest = studySession();
      let closes = 0, attempts = 0;
      guest.contents.close = () => { ++closes; };
      guest.clearCache = async () => {};
      const { browser, open } = await fixture(t, guest);
      assert.equal((await open()).ok, true);
      if (stage === 'retention') {
        await browser.handleMemoryCritical();
        browser.hide();
      }
      const fail = () => {
        ++attempts;
        const error = Object.assign(new Error('cache busy'), { code: 'EBUSY' });
        if (fault === 'reject') return Promise.reject(error);
        throw error;
      };
      if (fault === 'partition') session.fromPartition = fail;
      else guest.clearCache = fail;

      if (stage === 'pressure') await browser.handleMemoryCritical();
      if (stage === 'retention') t.mock.timers.tick(15_001);
      if (stage === 'oom') guest.contents.emit('render-process-gone', {}, { reason: 'oom' });
      assert.equal(attempts, 1);
      assert.equal(closes, stage === 'pressure' ? 0 : 1);
    });
  }
}

for (const stage of ['backend', 'reset', 'account', 'current']) {
  test(`study route repair only reopens the initiating page (${stage})`, async t => {
    const guest = studySession();
    const { open, owner, run, browser } = await fixture(t, guest);
    assert.equal((await open()).ok, true);
    const started = Promise.withResolvers();
    const resume = Promise.withResolvers();
    const fetch = owner.session.fetch;
    let closes = 0, probes = 0;
    const pause = () => { started.resolve(); return resume.promise; };
    owner.session.fetch = async (url, options) => {
      if (url.endsWith('/browser-repair')) {
        if (stage !== 'reset') await pause();
        return Response.json({ repaired: true });
      }
      ++probes;
      return fetch(url, options);
    };
    guest.contents.close = () => { ++closes; };
    if (stage === 'reset') guest.closeAllConnections = pause;
    const repair = run('repair', {});
    assert.equal(await Promise.race([started.promise.then(() => 'paused'), repair]), 'paused');
    if (stage === 'account') {
      guest.userId = 'new-account';
      const next = studySession();
      next.contents.close = () => { ++closes; };
      session.fromPartition = () => next;
      assert.equal((await open()).ok, true);
      probes = 0;
    } else if (stage !== 'current') browser.hide();
    resume.resolve();
    const response = await repair;
    assert.equal(response.repair.repaired, true);
    assert.equal(probes, stage === 'current' ? 2 : 0);
    assert.equal(closes, stage === 'backend' ? 0 : 1);
  });
}

for (const reason of ['hide', 'close', 'behind-active']) {
  test(`queued study opens stay cancelled across ${reason}`, async t => {
    const guest = studySession();
    const { browser, owner, window, open } = await fixture(t, guest);
    const started = Promise.withResolvers();
    const reset = Promise.withResolvers();
    const original = owner.session.fetch;
    let probes = 0, loads = 0;
    owner.session.fetch = (...args) => { ++probes; return original(...args); };
    guest.contents.loadURL = async () => { ++loads; };
    guest.closeAllConnections = () => { started.resolve(); return reset.promise; };
    const first = open();
    if (reason === 'behind-active') {
      assert.equal(await Promise.race([started.promise.then(() => 'started'), first]), 'started');
    }
    const second = open();
    if (reason === 'close') window.emit('closed');
    else browser.hide();
    reset.resolve();
    await Promise.all([first, second]);
    assert.equal(probes, reason === 'behind-active' ? 2 : 0);
    assert.equal(loads, 0);
    if (reason !== 'close') {
      const current = await Promise.all([open(), open()]);
      assert.ok(current.every(result => result.ok));
      assert.equal(loads, 2);
    }
  });
}

test('late login callbacks from a retired view cannot use the next account proxy', async t => {
  const first = studySession();
  first.route = { mode: 'proxy', proxy_url: 'http://first:fixture@proxy.invalid:3128' };
  const { open } = await fixture(t, first);
  assert.equal((await open()).ok, true);
  assert.deepEqual(proxyChallenge(first.contents), ['first', 'fixture']);
  const second = studySession();
  session.fromPartition = () => second;
  first.userId = 'second-account';
  first.route = { mode: 'proxy', proxy_url: 'http://second:fixture@proxy.invalid:3128' };
  assert.equal((await open()).ok, true);
  assert.deepEqual(proxyChallenge(first.contents), []);
  first.contents.emit('destroyed');
  assert.deepEqual(proxyChallenge(second.contents), ['second', 'fixture']);
  for (const change of [{ isProxy: false }, { host: 'other.invalid' }, { port: 8123 }]) {
    assert.deepEqual(proxyChallenge(second.contents, change), []);
  }
  second.contents.isDestroyed = () => true;
  assert.deepEqual(proxyChallenge(second.contents), []);
});

for (const reason of ['hide', 'close', 'auth', 'route']) {
  test(`a study open abandoned on ${reason} releases both outstanding backend probes`, async t => {
    const { browser, owner, window, open } = await fixture(t, studySession());
    const original = owner.session.fetch;
    const started = Promise.withResolvers();
    const pending = new Map();
    owner.session.fetch = (url, { signal }) => {
      const name = url.endsWith('/auth/status') ? 'auth' : 'route';
      const request = Promise.withResolvers();
      pending.set(name, { signal, request });
      signal.addEventListener('abort', () => request.reject(signal.reason), { once: true });
      if (pending.size === 2) started.resolve();
      return request.promise;
    };
    const result = open();
    assert.equal(await Promise.race([started.promise.then(() => 'started'), result]), 'started');
    if (reason === 'hide') browser.hide();
    else if (reason === 'close') window.emit('closed');
    else pending.get(reason).request.reject(new Error('offline'));
    await new Promise(resolve => setImmediate(resolve));
    const active = [...pending].filter(([name, { signal }]) => name !== reason && !signal.aborted);
    // Settle the fake transports even when this assertion regresses.
    if (pending.has(reason)) browser.hide();
    for (const { request } of pending.values()) request.reject(new Error('fixture cleanup'));
    await result;
    assert.deepEqual(active.map(([name]) => name), []);
    if (reason !== 'close') {
      owner.session.fetch = original;
      assert.equal((await open()).ok, true);
    }
  });
}
