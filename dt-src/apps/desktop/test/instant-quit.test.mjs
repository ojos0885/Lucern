import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { mkdtemp, mkdir, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { promisify } from 'node:util';

const execFileAsync = promisify(execFile);
const desktopRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const attachedUrl = pathToFileURL(path.join(desktopRoot, 'src/attached.mjs')).href;
const bundledUrl = pathToFileURL(path.join(desktopRoot, 'src/main.mjs')).href;

const ELECTRON_MOCK_SOURCE = `
import { EventEmitter } from 'node:events';
const events = [];
let flushResolve, onMainCreated, onQuitAccepted;
const mainCreated = new Promise(resolve => { onMainCreated = resolve; });
const quitAccepted = new Promise(resolve => { onQuitAccepted = resolve; });
const flushPromise = new Promise(r => { flushResolve = r; });
const app = new EventEmitter();
const ready = Promise.withResolvers();
const proxyCase = process.env.MOCK_STARTUP.startsWith('proxy-');
const racing = proxyCase || ['ready', 'bounds'].includes(process.env.MOCK_STARTUP);
app.getAppPath = () => process.env.MOCK_DESKTOP_DIR;
app.getVersion = () => '0.0.0';
app.getPath = () => process.env.OPEN_DEEPTUTOR_TEST_HOME;
app.getName = () => 'Lucern';
app.setName = () => {};
app.setPath = () => {};
app.setAppUserModelId = () => {};
app.commandLine = { appendSwitch: () => {} };
app.requestSingleInstanceLock = () => process.env.MOCK_QUIT_FLAG !== 'delegate';
app.exit = code => events.push('app.exit:' + code);
app.whenReady = () => {
  if (racing) return {
    then(callback) {
      const started = ready.promise.then(callback);
      globalThis.__mockElectron.started = started;
      return started;
    },
  };
  if (['fresh', 'delegate'].includes(process.env.MOCK_QUIT_FLAG)) {
    events.push('unexpected boot');
    return new Promise(() => {});
  }
  return Promise.resolve();
};
app.quit = () => {
  events.push('app.quit');
  const ev = { defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } };
  app.emit('before-quit', ev);
  events.push('before-quit-prevented:' + ev.defaultPrevented);
  if (!ev.defaultPrevented) onQuitAccepted();
};
function checkStartup() {
  if (racing && events.includes('app.quit')) {
    events.push('resumed startup');
    throw new Error('resumed startup');
  }
  if (['window', 'dialog'].includes(process.env.MOCK_STARTUP)) throw new Error('window startup failed');
}
class BrowserWindow extends EventEmitter {
  static getAllWindows() { return []; }
  constructor(opts) {
    super();
    checkStartup();
    this._id = opts?.frame === false ? 'splash' : 'main';
    this._destroyed = false;
    if (this._id === 'main') onMainCreated();
    this.webContents = new EventEmitter();
    this.webContents.isDestroyed = () => this._destroyed;
    this.webContents.setWindowOpenHandler = () => {};
    this.webContents.setBackgroundThrottling = () => {};
    this.webContents.getURL = () => 'http://127.0.0.1:3782/chat';
    this.webContents.executeJavaScript = () => Promise.resolve(true);
    this.webContents.session = { flushStorageData: () => session.defaultSession.flushStorageData() };
  }
  setMenu() {}
  setOpacity() {}
  setSkipTaskbar() {}
  setIgnoreMouseEvents() {}
  setBackgroundColor() {}
  isVisible() { return true; }
  isMinimized() { return false; }
  isDestroyed() { return this._destroyed; }
  loadFile() { return this.loadURL(); }
  loadURL() {
    if (this._id === 'splash' && process.env.MOCK_STARTUP === 'splash') {
      return Promise.reject(new Error('splash navigation failed'));
    }
    return Promise.resolve();
  }
  hide() {
    events.push(this._id + '.hide');
    if (process.env.MOCK_BROKEN === this._id + '.hide') throw new Error('renderer gone');
  }
  show() {}
  showInactive() {}
  focus() {}
  moveTop() {}
  destroy() {
    if (!this._destroyed) {
      this._destroyed = true;
      events.push(this._id + '.destroy');
      if (process.env.MOCK_BROKEN === this._id + '.destroy') throw new Error('renderer gone');
      this.emit('closed');
    }
  }
}
const session = {
  fromPartition: () => session.defaultSession,
  defaultSession: {
    setProxy(config) {
      if (!proxyCase) return new Promise(resolve => setImmediate(resolve));
      events.push('proxy:' + JSON.stringify(config));
      const attempt = events.filter(value => value.startsWith('proxy:')).length;
      const mode = process.env.MOCK_STARTUP;
      if (mode === 'proxy-quit') app.quit();
      if (mode === 'proxy-denied') return Promise.reject(new Error('policy'));
      if (mode === 'proxy-ok' || (attempt === 2 && mode !== 'proxy-stall')) return Promise.resolve();
      if (mode === 'proxy-throw') throw new Error('service restarting');
      if (mode === 'proxy-reject') return Promise.reject(new Error('unavailable'));
      return new Promise((_resolve, reject) => { globalThis.__mockElectron.late = reject; });
    },
    closeAllConnections() {
      events.push('reset connections');
      if (process.env.MOCK_STARTUP === 'resume-throw') throw new Error('session unavailable');
      if (process.env.MOCK_STARTUP === 'resume-reject') return Promise.reject(new Error('offline'));
      return new Promise(() => {});
    },
    getUserAgent: () => 'fixture',
    setUserAgent() {},
    setPermissionCheckHandler() {},
    setPermissionRequestHandler() {},
    fetch: async (url, options) => {
      if (process.env.MOCK_STALL === '/api/auth/status' && url.endsWith('/api/auth/status')) {
        return globalThis.fetch(url, options);
      }
      return { ok: false };
    },
    flushStorageData() {
      events.push('flushStorageData.start');
      if (process.env.MOCK_FLUSH === 'throw') throw new Error('session closed');
      if (process.env.MOCK_FLUSH === 'reject') return Promise.reject(new Error('write failed'));
      if (process.env.MOCK_FLUSH === 'stall') return new Promise(() => {});
      return flushPromise.then(() => { events.push('flushStorageData.done'); });
    },
  },
};
const clipboard = { readText: () => '' };
const dialog = {
  showMessageBox: async () => ({ response: 1 }),
  showErrorBox(_title, message) {
    events.push('errorBox:' + message);
    if (process.env.MOCK_STARTUP === 'dialog') throw new Error('dialog unavailable');
  },
};
const ipcMain = Object.assign(new EventEmitter(), { handle: checkStartup, removeHandler: () => {} });
export const crashReporter = { start() {} };
const Menu = { setApplicationMenu: () => {}, buildFromTemplate: () => ({}) };
const nativeTheme = Object.assign(new EventEmitter(), { themeSource: 'system', shouldUseDarkColors: false });
const powerMonitor = new EventEmitter();
const screen = { getAllDisplays() {
  if (proxyCase) { events.push('bounds'); app.quit(); }
  if (process.env.MOCK_STARTUP === 'bounds') { events.push('bounds'); app.quit(); }
  if (process.env.MOCK_STARTUP.startsWith('resume-')) {
    powerMonitor.emit('suspend');
    powerMonitor.emit('resume');
    events.push('resume complete');
    app.quit();
  }
  return [];
} };
const shell = { openExternal: async () => {} };
class WebContentsView extends EventEmitter {
  constructor() { super(); this.webContents = new EventEmitter(); }
  setBounds() {}
}
class Tray extends EventEmitter {
  destroy() { events.push('tray.destroy'); }
  setToolTip() {}
  setContextMenu() {}
}
globalThis.__mockElectron = {
  ready, racing, proxyCase,
  app, events, mainCreated, quitAccepted, powerMonitor, admitted: Promise.withResolvers(),
  flushResolve: () => flushResolve(),
};
export { app, BrowserWindow, clipboard, dialog, ipcMain, Menu, nativeTheme, powerMonitor, screen, session, shell, Tray, WebContentsView };
`;

const CHILD_PROCESS_MOCK_SOURCE = `
import { EventEmitter } from 'node:events';
export function fork() { throw new Error('unexpected supervisor fork'); }
export function execFile(_cmd, _args, _opts, cb) {
  const callback = typeof _opts === 'function' ? _opts : cb;
  if (typeof callback === 'function') {
    callback(null, '"user","S-1-5-21-0-0-0-1000"\\n', '');
  }
}
export function spawn(cmd, args) {
  const op = args.find(a => a.startsWith('--'));
  globalThis.__mockElectron.events.push('spawn:' + op);
  const child = new EventEmitter();
  child.stdin = { end() {
    this.writableEnded = true;
    globalThis.__mockElectron.events.push('serviceOwner.stdin.end');
  } };
  child.stdout = new EventEmitter();
  child.stderr = new EventEmitter();
  child.kill = () => {};
  setTimeout(() => {
    if (op === '--services') {
      child.stdout.emit('data', JSON.stringify({
        frontend: 3782, backend: 8001, splash: 3783,
        url: 'http://127.0.0.1:3782/chat', native_probe: false,
        warmup: { port: 8001, instance: 'fixture' },
      }) + '\\n');
      globalThis.__mockElectron.admitted.resolve();
    } else if (op === '--stop') {
      globalThis.__expireShutdown?.();
      if (process.env.MOCK_STOP_FAILS === '1') {
        child.stderr.emit('data', 'stop failed');
        child.emit('close', 1);
      } else {
        child.stdout.emit('data', JSON.stringify({ stopped: ['backend'] }));
        child.emit('close', 0);
      }
    } else {
      child.stdout.emit('data', '{}');
      child.emit('close', 0);
    }
  }, 20);
  return child;
}
`;

async function runAttachedQuitScenario(tmpRoot, {
  stopFails = false, flush = '', broken = '', expire = false, power = [], stall = '', quitFlag = '',
  startup = '', bundled = false,
} = {}) {
  const homeDir = path.join(tmpRoot, 'home');
  const desktopDir = path.join(homeDir, 'desktop');
  await mkdir(desktopDir, { recursive: true });
  // The bundled entry waits for the shell before attempting recovery.
  if (bundled) await writeFile(path.join(homeDir, 'restore-transaction.json'), '{}');
  await writeFile(path.join(desktopDir, 'splash.html'), '<html></html>', 'utf8');

  const loaderPath = path.join(tmpRoot, 'loader.mjs');
  const runnerPath = path.join(tmpRoot, 'runner.mjs');
  await writeFile(
    loaderPath,
    [
      `export async function resolve(specifier, context, nextResolve) {`,
      `  if (specifier === 'electron') return { url: 'mock:electron', shortCircuit: true };`,
      `  if (specifier === 'node:child_process') return { url: 'mock:child_process', shortCircuit: true };`,
      `  return nextResolve(specifier, context);`,
      `}`,
      `export async function load(url, context, nextLoad) {`,
      `  if (url === 'mock:electron') return { format: 'module', shortCircuit: true, source: ${JSON.stringify(ELECTRON_MOCK_SOURCE)} };`,
      `  if (url === 'mock:child_process') return { format: 'module', shortCircuit: true, source: ${JSON.stringify(CHILD_PROCESS_MOCK_SOURCE)} };`,
      `  return nextLoad(url, context);`,
      `}`,
    ].join('\n'),
    'utf8',
  );
  await writeFile(
    runnerPath,
    [
      `import { register } from 'node:module';`,
      `register(${JSON.stringify(pathToFileURL(loaderPath).href)});`,
      `const started = Promise.withResolvers();`,
      `globalThis.fetch = async (url, options) => {`,
      `  if (url.endsWith('/power-event')) {`,
      `    globalThis.__mockElectron.events.push('power:' + JSON.parse(options.body).state);`,
      `  }`,
      `  const path = new URL(url).pathname;`,
      `  const stall = process.env.MOCK_STALL;`,
      `  if (stall && (path.endsWith('/power-event') || path === stall)) {`,
      `    const { events } = globalThis.__mockElectron;`,
      `    events.push('pending:' + path);`,
      `    if (path !== '/internal/maintenance/power-event') started.resolve();`,
      `    return new Promise((_, reject) => options.signal.addEventListener('abort', () => {`,
      `      events.push(options.signal.reason.name + ':' + path);`,
      `      reject(options.signal.reason);`,
      `    }, { once: true }));`,
      `  }`,
      `  return Response.json({ status: 'ready', auth_enabled: false });`,
      `};`,
      `const quitOnly = ['fresh', 'delegate'].includes(process.env.MOCK_QUIT_FLAG);`,
      `if (quitOnly) process.argv.push('--quit-if-running');`,
      `await import(${JSON.stringify(bundled ? bundledUrl : attachedUrl)});`,
      `if (process.env.MOCK_STARTUP) {`,
      `  const mock = globalThis.__mockElectron;`,
      `  if (mock.racing) {`,
      `    const schedule = globalThis.setTimeout;`,
      `    if (mock.proxyCase) globalThis.setTimeout = (fn, ms, ...args) => schedule(fn, ms === 5000 ? 5 : ms, ...args);`,
      `    if (process.env.MOCK_STARTUP === 'ready') mock.app.quit();`,
      `    mock.ready.resolve();`,
      `    let guard;`,
      `    try {`,
      `      await Promise.race([mock.started.catch(() => {}), new Promise((_, reject) => {`,
      `        guard = schedule(() => reject(new Error('startup stuck')), 2000);`,
      `      })]);`,
      `    } finally { clearTimeout(guard); globalThis.setTimeout = schedule; }`,
      `    mock.late?.(new Error('stale proxy result'));`,
      `  }`,
      `  globalThis.__mockElectron.flushResolve();`,
      `  await globalThis.__mockElectron.quitAccepted;`,
      `}`,
      `if (quitOnly || process.env.MOCK_STARTUP) {`,
      `  console.log(JSON.stringify({ events: globalThis.__mockElectron.events }));`,
      `} else {`,
      `await globalThis.__mockElectron.mainCreated;`,
      `const power = ${JSON.stringify(power)};`,
      `if (power.length) await globalThis.__mockElectron.admitted.promise;`,
      `for (const event of power) {`,
      `  globalThis.__mockElectron.events.push('os:' + event);`,
      `  globalThis.__mockElectron.powerMonitor.emit(event);`,
      `  await Promise.resolve();`,
      `}`,
      `if (${expire}) {`,
      `  const schedule = globalThis.setTimeout;`,
      `  globalThis.setTimeout = (callback, ms, ...args) => {`,
      `    if (ms === 30000) globalThis.__expireShutdown = () => {`,
      `      globalThis.__mockElectron.events.push('quit.deadline');`,
      `      callback();`,
      `    };`,
      `    return schedule(callback, ms, ...args);`,
      `  };`,
      `}`,
      `if (process.env.MOCK_STALL) await started.promise;`,
      `const t0 = Date.now();`,
      `if (process.env.MOCK_QUIT_FLAG === 'running') {`,
      `  const { app, events } = globalThis.__mockElectron;`,
      `  app.emit('second-instance', {}, ['Lucern.exe', '--quit-if-running']);`,
      `  if (!events.includes('app.quit')) { events.push('ignored'); app.quit(); }`,
      `} else globalThis.__mockElectron.app.quit();`,
      `const syncCount = globalThis.__mockElectron.events.length;`,
      `const syncElapsedMs = Date.now() - t0;`,
      `globalThis.__mockElectron.flushResolve();`,
      `await globalThis.__mockElectron.quitAccepted;`,
      `console.log(JSON.stringify({ events: globalThis.__mockElectron.events, syncCount, syncElapsedMs }));`,
      `}`,
    ].join('\n'),
    'utf8',
  );

  const { stdout } = await execFileAsync(process.execPath, [runnerPath], {
    env: {
      ...process.env,
      MOCK_DESKTOP_DIR: desktopDir,
      OPEN_DEEPTUTOR_ISOLATED: '1',
      OPEN_DEEPTUTOR_TEST_HOME: homeDir,
      LOCALAPPDATA: path.join(tmpRoot, 'local'),
      APPDATA: path.join(tmpRoot, 'roaming'),
      MOCK_STARTUP: startup,
      MOCK_STOP_FAILS: stopFails ? '1' : '0',
      MOCK_BROKEN: broken,
      MOCK_FLUSH: flush,
      MOCK_STALL: stall,
      MOCK_QUIT_FLAG: quitFlag,
    },
    timeout: 15000,
  });
  const parsed = JSON.parse(stdout.trim());
  try {
    const { readFileSync } = await import('node:fs');
    parsed.restoreLog = readFileSync(path.join(homeDir, 'desktop-profile', 'restore.log'), 'utf8');
  } catch {
    parsed.restoreLog = '';
  }
  return parsed;
}

test('attached.mjs before-quit hides window, destroys splash synchronously, flushes storage, destroys renderer before --stop, and quits cleanly', async () => {
  const tmpRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-attached-quit-'));
  try {
    const result = await runAttachedQuitScenario(tmpRoot, { stopFails: false });
    const { events, syncCount, syncElapsedMs, restoreLog } = result;

    assert.ok(syncElapsedMs < 50, `expected synchronous hide/dispose <50ms, got ${syncElapsedMs}ms`);
    const syncEvents = events.slice(0, syncCount);
    assert.ok(syncEvents.includes('main.hide'), `expected main.hide synchronously, got ${syncEvents}`);
    assert.ok(syncEvents.includes('splash.destroy'), `expected splash.destroy synchronously, got ${syncEvents}`);
    assert.ok(syncEvents.includes('before-quit-prevented:true'));

    const idxFlushDone = events.indexOf('flushStorageData.done');
    const idxMainDestroy = events.indexOf('main.destroy');
    const idxStop = events.indexOf('spawn:--stop');
    assert.ok(idxFlushDone >= 0 && idxMainDestroy > idxFlushDone, `expected main.destroy after flushStorageData.done: ${events} | log=${restoreLog}`);
    assert.ok(idxStop > idxMainDestroy, `expected main.destroy BEFORE helper('--stop'): ${events} | log=${restoreLog}`);
    assert.ok(events.indexOf('serviceOwner.stdin.end') > idxStop);

    assert.equal(events.at(-1), 'before-quit-prevented:false');
  } finally {
    await rm(tmpRoot, { recursive: true, force: true });
  }
});

for (const fault of ['ok', 'throw', 'reject', 'retry', 'stall', 'denied', 'quit']) {
  test(`core system proxy initialization stays bounded and preserves loopback rules on ${fault}`, async t => {
    const tmpRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-boot-proxy-'));
    t.after(() => rm(tmpRoot, { recursive: true, force: true }));
    const { events } = await runAttachedQuitScenario(tmpRoot, { startup: 'proxy-' + fault, bundled: true });
    const calls = events.filter(event => event.startsWith('proxy:'));
    assert.equal(calls.length, ['ok', 'quit'].includes(fault) ? 1 : 2, events.join(', '));
    for (const call of calls) assert.deepEqual(JSON.parse(call.slice(6)), {
      mode: 'system', proxyBypassRules: '<-loopback>;127.0.0.1;localhost;[::1]',
    });
    const failed = ['stall', 'denied'].includes(fault);
    assert.equal(events.includes('bounds'), !(failed || fault === 'quit'), events.join(', '));
    assert.equal(events.some(event => event.startsWith('errorBox:')), failed, events.join(', '));
    assert.equal(events.at(-1), 'before-quit-prevented:false');
  });
}

for (const fault of ['throw', 'reject', 'stall']) {
  test(`resume survives a connection reset ${fault} during a proxy change`, async t => {
    const tmpRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-resume-'));
    t.after(() => rm(tmpRoot, { recursive: true, force: true }));
    const { events } = await runAttachedQuitScenario(tmpRoot, { startup: 'resume-' + fault, bundled: true });
    assert.equal(events.filter(event => event === 'reset connections').length, 1);
    assert.ok(events.includes('resume complete'), events.join(', '));
    assert.ok(!events.some(event => event.startsWith('errorBox:')), events.join(', '));
    assert.equal(events.at(-1), 'before-quit-prevented:false');
  });
}

for (const bundled of [false, true]) {
  for (const startup of ['ready', 'bounds']) {
    test(`${bundled ? 'bundled' : 'attached'} quit during ${startup} cannot recreate windows`, async t => {
      const tmpRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-quit-race-'));
      t.after(() => rm(tmpRoot, { recursive: true, force: true }));
      const { events } = await runAttachedQuitScenario(tmpRoot, { startup, bundled });
      assert.equal(events.includes('bounds'), startup === 'bounds', events.join(', '));
      assert.ok(!events.includes('resumed startup'), events.join(', '));
      assert.ok(!events.some(event => event.startsWith('errorBox:')), events.join(', '));
      assert.equal(events.filter(event => event === 'flushStorageData.done').length, 1);
      assert.equal(events.at(-1), 'before-quit-prevented:false');
    });
  }
  const failures = ['window', 'dialog'];
  if (!bundled || process.platform === 'win32') failures.push('splash');
  for (const startup of failures) {
    test(`${bundled ? 'bundled' : 'attached'} startup failure (${startup}) drains before quitting`, async t => {
      const tmpRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-quit-startup-'));
      t.after(() => rm(tmpRoot, { recursive: true, force: true }));
      const { events } = await runAttachedQuitScenario(tmpRoot, { startup, bundled });
      const reason = startup === 'splash' ? 'splash navigation failed' : 'window startup failed';
      assert.ok(events.includes('errorBox:' + reason), events.join(', '));
      assert.ok(events.includes('before-quit-prevented:true'), events.join(', '));
      assert.ok(events.includes('flushStorageData.done'), events.join(', '));
      if (!bundled) {
        assert.equal(events.filter(event => event === 'spawn:--stop').length, 1);
        assert.ok(events.includes('serviceOwner.stdin.end'));
      }
      assert.equal(events.at(-1), 'before-quit-prevented:false');
    });
  }
}

for (const quitFlag of ['fresh', 'delegate', 'running']) {
  test(`attached --quit-if-running respects the instance lock (${quitFlag})`, async t => {
    const tmpRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-quit-lock-'));
    t.after(() => rm(tmpRoot, { recursive: true, force: true }));
    const { events } = await runAttachedQuitScenario(tmpRoot, { quitFlag });
    if (quitFlag === 'fresh') return assert.deepEqual(events, ['app.exit:0']);
    if (quitFlag === 'delegate') return assert.deepEqual(events, ['app.quit', 'before-quit-prevented:false']);
    assert.ok(!events.includes('ignored'), events.join(', '));
    assert.equal(events.filter(event => event === 'spawn:--services').length, 1);
    assert.equal(events.filter(event => event === 'spawn:--stop').length, 1);
    assert.ok(events.includes('serviceOwner.stdin.end'));
    assert.equal(events.at(-1), 'before-quit-prevented:false');
  });
}

for (const broken of ['main.hide', 'splash.destroy', 'main.destroy']) {
  test(`a failed ${broken} cannot prevent storage flush or leave the owner running`, async t => {
    const tmpRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-quit-window-'));
    t.after(() => rm(tmpRoot, { recursive: true, force: true }));
    const { events } = await runAttachedQuitScenario(tmpRoot, { broken });
    assert.ok(events.includes(broken), events.join(', '));
    const flush = events.indexOf('flushStorageData.done');
    assert.ok(flush >= 0 && events.indexOf('spawn:--stop') > flush, events.join(', '));
    assert.equal(events.filter(event => event === 'spawn:--stop').length, 1);
    assert.ok(events.includes('serviceOwner.stdin.end'));
    assert.equal(events.at(-1), 'before-quit-prevented:false');
  });
}

for (const flush of ['throw', 'reject', 'stall']) {
  test(`attached quits through a storage flush ${flush} and still stops services once`, async t => {
    const tmpRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-quit-storage-'));
    t.after(() => rm(tmpRoot, { recursive: true, force: true }));
    const { events } = await runAttachedQuitScenario(tmpRoot, { flush });
    const start = events.indexOf('flushStorageData.start');
    const destroy = events.indexOf('main.destroy');
    assert.ok(start >= 0 && destroy > start && events.indexOf('spawn:--stop') > destroy, events.join(', '));
    assert.equal(events.filter(event => event === 'spawn:--stop').length, 1);
    assert.equal(events.at(-1), 'before-quit-prevented:false');
  });
}

for (const [first, second, early, final] of [
  ['lock-screen', 'suspend', 'resume', 'unlock-screen'],
  ['suspend', 'lock-screen', 'unlock-screen', 'resume'],
]) {
  test(`attached waits for ${final} even after an earlier ${early}`, async t => {
    const tmpRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-quit-power-'));
    t.after(() => rm(tmpRoot, { recursive: true, force: true }));
    const power = [first, first, second, early, early, final, final];
    const { events, restoreLog } = await runAttachedQuitScenario(tmpRoot, { power });
    assert.deepEqual(events.filter(event => event.startsWith('power:')), ['power:suspend', 'power:resume'],
      events.join(', ') + ' ' + restoreLog);
    assert.ok(events.indexOf('power:suspend') < events.indexOf('os:' + second));
    assert.ok(events.indexOf('power:resume') > events.indexOf('os:' + final));
  });
}

for (const [stall, endpoint] of [
  ['warmup', '/health/desktop-home-ready'], ['auth', '/api/auth/status'], ['ready', '/health/ready'],
]) {
  test(`attached quit aborts pending power and ${stall} traffic before the service stop`, async t => {
    const tmpRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-attached-fetch-'));
    t.after(() => rm(tmpRoot, { recursive: true, force: true }));
    const { events } = await runAttachedQuitScenario(tmpRoot, { power: ['suspend'], stall: endpoint });
    for (const expected of [endpoint, '/internal/maintenance/power-event']) {
      assert.ok(events.includes('pending:' + expected), events.join(', '));
      const aborted = events.indexOf('AbortError:' + expected);
      assert.ok(aborted > events.indexOf('app.quit') && aborted < events.indexOf('spawn:--stop'), events.join(', '));
    }
    assert.equal(events.at(-1), 'before-quit-prevented:false');
  });
}

test('the attached shutdown deadline closes the owner pipe before allowing quit', async t => {
  const tmpRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-quit-deadline-'));
  t.after(() => rm(tmpRoot, { recursive: true, force: true }));
  const { events } = await runAttachedQuitScenario(tmpRoot, { expire: true });
  const deadline = events.indexOf('quit.deadline');
  const closed = events.indexOf('serviceOwner.stdin.end');
  assert.ok(deadline > events.indexOf('spawn:--stop'), events.join(', '));
  assert.ok(closed > deadline && closed < events.indexOf('before-quit-prevented:false'), events.join(', '));
  assert.equal(events.lastIndexOf('serviceOwner.stdin.end'), closed);
  assert.equal(events.filter(event => event === 'before-quit-prevented:false').length, 1);
});

test('attached.mjs still completes quit cleanly when helper(--stop) fails after renderer destruction', async () => {
  const tmpRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-attached-quit-fail-'));
  try {
    const result = await runAttachedQuitScenario(tmpRoot, { stopFails: true });
    const destroyed = result.events.indexOf('main.destroy');
    assert.ok(destroyed >= 0 && result.events.indexOf('spawn:--stop') > destroyed);
    const closed = result.events.indexOf('serviceOwner.stdin.end');
    assert.ok(closed > result.events.indexOf('spawn:--stop'), result.events.join(', '));
    assert.equal(result.events.lastIndexOf('serviceOwner.stdin.end'), closed);
    assert.ok(closed < result.events.lastIndexOf('app.quit'));
    assert.equal(result.events.at(-1), 'before-quit-prevented:false');
  } finally {
    await rm(tmpRoot, { recursive: true, force: true });
  }
});
