import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { runInNewContext } from 'node:vm';

const source = readFileSync(new URL('../src/attached.mjs', import.meta.url), 'utf8');
const start = source.indexOf('async function boot() {');
const end = source.indexOf('const singleInstanceAction', start);
assert.ok(start > 0 && end > start);

for (const stage of ['recovery', 'services', 'health', 'frontend', 'fallback', 'entry', 'report', 'ready', 'diagnostic']) {
  test('attached boot respects shutdown at ' + stage, async () => {
    const late = [], actions = [], releases = [];
    const shellRequests = new AbortController();
    const local = 'http://127.0.0.1:4211';
    const state = {
      frontend: 4210, splash: 4211, backend: 4212, url: local + '/startup',
      native_probe: true, warmup: { instance: 'instance' },
    };
    function quit() {
      context.quitting = context.handoffDone = true;
      shellRequests.abort();
      context.splashWindow = undefined;
    }
    function step(name) {
      (context.quitting ? late : actions).push(name);
      if (stage === name) quit();
    }
    const context = {
      URL, admission: undefined, backendOrigin: '', shellRequests, quitting: false, handoffDone: false,
      untilQuit: () => shellRequests.signal, allowedOrigins: new Set(), allowed: () => true,
      window: { webContents: {} }, ipcMain: {}, markStartup() { if (context.quitting) late.push('metric'); },
      splashWindow: {
        isDestroyed: () => false, webContents: { on() {}, getURL: () => '' },
        async loadURL() { step('load'); },
      },
      desktopBackup: { async recover() { step('recovery'); return false; } },
      async helper(mode) {
        if (mode === '--services') {
          step('services');
          if (stage === 'report') throw new Error('admission failed');
          return state;
        }
        step(mode === '--startup-page' ? 'fallback' : mode);
      },
      async waitForBackendHealth() {
        if (stage === 'health') await Promise.resolve();
        step('health');
        return ['ready', 'health'].includes(stage) && { status: 'ready' };
      },
      prepareDesktopPage() {
        return { available: Promise.resolve().then(() => {
          if (stage === 'frontend') quit();
          return stage === 'ready';
        }), release(value) { releases.push(value); } };
      },
      async fetch() {
        if (context.quitting) late.push('entry');
        return { ok: true, async json() {
          if (!context.quitting) step('entry');
          return { reachable: stage === 'entry', learning_ready: true };
        } };
      },
      discardResponse() {},
      async visitLearning() { step('visit'); },
      async log() { step('report'); },
      activeDialogParent() {}, label: key => key, redactText: text => text,
      dialog: { async showMessageBox() { step('dialog'); return { response: 1 }; } },
      app: { quit() { step('quit'); } },
    };
    const boot = runInNewContext('(' + source.slice(start, end).trim() + ')', context);
    await boot();
    assert.deepEqual(late, []);
    if (['health', 'frontend', 'fallback', 'entry', 'diagnostic'].includes(stage)) assert.deepEqual(releases, [false]);
    if (stage === 'ready') assert.deepEqual(actions, ['recovery', 'services', 'health', 'visit']);
    else if (stage === 'diagnostic') assert.deepEqual(actions, ['recovery', 'services', 'health', 'fallback', 'entry', 'load']);
    else assert.equal(shellRequests.signal.aborted, true);
  });
}
