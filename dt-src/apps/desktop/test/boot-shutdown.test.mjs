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
      URL, admission: undefined, startupPage: undefined, backendOrigin: '', shellRequests, quitting: false, handoffDone: false,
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

// Stop at each await before activation. Once publication starts its own
// identity and transaction checks remain responsible for completing the write.
const main = readFileSync(new URL('../src/main.mjs', import.meta.url), 'utf8');
const beforeRecovery = main.indexOf("if (existsSync(path.join(userRoot, 'restore-transaction.json')))");
const afterActivation = main.indexOf('if (!transaction && outcome.fallbackReason', beforeRecovery);
assert.ok(beforeRecovery > 0 && afterActivation > beforeRecovery);

for (const stage of ['wait for recovery', 'recover', 'idle', 'marker', 'journal', 'check', 'shell', 'appearance', 'ready']) {
  test('bundled boot respects shutdown at ' + stage, async () => {
    const { prepareRuntimeTrial } = await import('../src/update-handoff.mjs');
    const actions = [], late = [];
    const candidate = { runtimeId: 'signed' };
    function step(name) {
      (context.quitting ? late : actions).push(name);
      if (stage === name) context.quitting = true;
    }
    const context = {
      quitting: false, trialStarted: false, transaction: undefined,
      userRoot: 'root', runtimeHome: 'home', transactionFile: 'journal', process: { env: {} },
      path: { join: (...parts) => parts.join('/') },
      existsSync(name) { return name === 'home' || stage === 'wait for recovery'; },
      nativeShellReady: { then(done) { step(stage === 'wait for recovery' ? stage : 'shell'); done(); } },
      app: { getVersion: () => 'test' }, active: { manifest: candidate }, builtIn: null,
      selection: { source: 'staged', manifest: candidate }, rollbackManifest: null, previousTransaction: null,
      promotedFromStaging: false, needsBackup: true, status() {}, snapshotIdentity: () => ({}),
      desktopBackup: { async recover() { step('recover'); return false; } },
      async requireIdle() { step('idle'); },
      async backupForUpgrade() { step('snapshot'); },
      async readJSON() { step('marker'); return null; },
      async writeJSON(_, record) { step(Object.hasOwn(record, 'beforePreflight') ? 'journal' : 'trial'); },
      prepareRuntimeTrial,
      async runStartupSqlitePreflight() { step('check'); return {}; },
      async resolveSafeModePreflight() { step('resolve'); return {}; },
      async launchRuntime() { step('launch'); return {}; },
      buildMenu() { step('menu'); }, publish() { step('publish'); }, watchInterface() { step('watch'); },
      async refreshInterface() { step('appearance'); },
      bootOutcome: () => ({}), async commitRuntime() { step('activate'); },
    };
    const boot = runInNewContext('(async () => {' + main.slice(beforeRecovery, afterActivation) + '})', context);
    await boot();
    assert.deepEqual(late, []);
    if (stage === 'ready') {
      assert.deepEqual(actions, [
        'recover', 'idle', 'snapshot', 'marker', 'journal', 'check', 'resolve', 'trial',
        'launch', 'shell', 'menu', 'publish', 'watch', 'appearance', 'activate',
      ]);
    } else assert.equal(actions.at(-1), stage);
  });
}

// The diagnostic launcher can spawn the splash server independently of
// --services. Never let a delayed helper outlive the service stop request.
for (const result of ['complete', 'fail']) {
  test('quit drains the fallback launcher before stopping services on ' + result, async () => {
    const entered = Promise.withResolvers();
    const page = Promise.withResolvers();
    const ended = Promise.withResolvers();
    const shellRequests = new AbortController();
    const events = [];
    let launchSignal;
    const context = {
      app: {
        on(name, handler) { assert.equal(name, 'before-quit'); context.onQuit = handler; },
        quit() { ended.resolve(); },
      },
      shellRequests, untilQuit: () => shellRequests.signal,
      admission: Promise.resolve({
        frontend: 4210, backend: 4212, splash: 4211, url: 'http://127.0.0.1:4211/startup',
        native_probe: true,
      }),
      startupPage: undefined, quitting: false, exitAllowed: false, handoffDone: false,
      window: { isDestroyed: () => true }, splashWindow: { isDestroyed: () => false },
      backendOrigin: '', allowedOrigins: new Set(), allowed: () => true,
      desktopBackup: { async recover() { return false; } },
      async waitForBackendHealth() { return false; },
      async waitForLearningPage() { return false; },
      helper(mode, signal) {
        events.push(mode);
        if (mode === '--startup-page') {
          launchSignal = signal;
          entered.resolve();
          return page.promise;
        }
        return Promise.resolve();
      },
      clearTrayTrimTimer() {}, themeDebounce: null, interfaceWatcher: undefined,
      setTimeout, clearTimeout, disposeOnQuit() {}, closeProbeAgent() {},
      async flushStorageOnQuit() {}, async log() {}, endServiceOwnerStdin() {},
    };
    const begin = source.indexOf("app.on('before-quit', event => {");
    const after = source.indexOf("app.on('window-all-closed'", begin);
    assert.ok(begin > 0 && after > begin);
    runInNewContext(source.slice(begin, after), context);
    const boot = runInNewContext('(' + source.slice(start, end).trim() + ')', context);
    const work = boot();
    await entered.promise;
    context.onQuit({ preventDefault() {} });
    await new Promise(resolve => setImmediate(resolve));
    events.push('settled');
    if (result === 'fail') page.reject(new Error('launcher closed'));
    else page.resolve();
    await Promise.all([work, ended.promise]);
    assert.deepEqual(events, ['--startup-page', 'settled', '--stop']);
    assert.equal(launchSignal?.aborted, true);
  });
}
