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
      export const BrowserWindow = {}, WebContentsView = {};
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
  const window = Object.assign(new EventEmitter(), { isDestroyed: () => false });
  const owner = {
    mainFrame: {}, isDestroyed: () => false,
    getURL: () => 'http://127.0.0.1:18627/learning/video-browser',
    send(channel, payload) { if (channel === 'learning-browser:event') events.push(payload.type); },
    session: { fetch: async url => Response.json(url.endsWith('/auth/status')
      ? { authenticated: true, user_id: 'fixture' } : { mode: 'system' }) },
  };
  let command;
  ipcMain.handle = (name, fn) => { if (name === 'learning-browser:command') command = fn; };
  ipcMain.removeHandler = () => { command = undefined; };
  session.fromPartition = () => guest;
  const browser = attachLearningBrowser(window, () => owner);
  t.after(() => window.emit('closed'));
  const run = (action, payload) => command({ sender: owner, senderFrame: owner.mainFrame }, action, payload);
  const open = () => run('open', { url: 'https://www.youtube.com/watch?v=testfixture' });
  return { browser, events, open };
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
