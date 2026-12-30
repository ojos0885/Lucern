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
      ? { authenticated: true, user_id: 'fixture' } : guest.route ?? { mode: 'system' }) },
  };
  let command;
  ipcMain.handle = (name, fn) => { if (name === 'learning-browser:command') command = fn; };
  ipcMain.removeHandler = () => { command = undefined; };
  session.fromPartition = () => guest;
  const browser = attachLearningBrowser(window, () => owner);
  t.after(() => window.emit('closed'));
  const run = (action, payload) => command({ sender: owner, senderFrame: owner.mainFrame }, action, payload);
  const open = () => run('open', { url: 'https://www.youtube.com/watch?v=testfixture' });
  return { browser, events, open, owner, window };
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

for (const fault of ['setProxy', 'clearAuthCache', 'clearHostResolverCache', 'closeAllConnections']) {
  test(`a proxy change interrupted by ${fault} must reapply the previous route`, async t => {
    const guest = studySession();
    const modes = [];
    const proxy = { mode: 'proxy', proxy_url: 'http://local:fixture@proxy.invalid:3128' };
    guest.route = proxy;
    guest.setProxy = async config => modes.push(config.mode);
    const { open } = await fixture(t, guest);
    const challenge = () => {
      let reply;
      guest.contents.emit('login', { preventDefault() {} }, {},
        { isProxy: true, host: 'proxy.invalid', port: 3128 }, (...args) => { reply = args; });
      return reply;
    };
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
    const answers = [];
    guest.contents.emit('login', { preventDefault() {} }, {},
      { isProxy: true, host: 'proxy.invalid', port: 3128 }, (...args) => { answers.push(args); });
    assert.deepEqual(answers, [[]]);
    if (action !== 'close') {
      owner.getURL = previous;
      assert.equal((await open()).ok, true);
      assert.equal(setups, 2);
    }
  });
}
