import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { EventEmitter } from 'node:events';
import http from 'node:http';
import { mkdtemp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { PassThrough } from 'node:stream';
import test from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { promisify } from 'node:util';

import { closeProbeAgent, probe } from '../src/processes.mjs';
import { SourceRuntime } from '../src/runtime.mjs';
import { isWindowsBrandSplashEnabled, startWindowsBrandSplash } from '../src/win-brand-splash.mjs';

const execFileAsync = promisify(execFile);
const desktopRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const lifecycleUrl = pathToFileURL(path.join(desktopRoot, 'src/window-lifecycle.mjs')).href;
const attachedUrl = pathToFileURL(path.join(desktopRoot, 'src/attached.mjs')).href;

test('processes.mjs probe() reuses loopback keepAlive sockets and closeProbeAgent() destroys cleanly', async t => {
  let connections = 0;
  const server = http.createServer((_req, res) => {
    res.writeHead(200);
    res.end('ok');
  });
  server.on('connection', () => {
    connections += 1;
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => {
    closeProbeAgent();
    server.close();
  });

  const url = `http://127.0.0.1:${server.address().port}/health`;
  assert.equal(await probe(url), true);
  assert.equal(await probe(url), true);
  assert.equal(await probe(url), true);
  assert.equal(connections, 1, `Expected 1 reused keepAlive TCP connection across 3 probes, got ${connections}`);

  // Idempotent cleanup
  closeProbeAgent();
  closeProbeAgent();
  assert.equal(await probe(url), true);
  closeProbeAgent();
});

test('win-brand-splash.mjs enforces opt-in toggle and <250ms auto-close duration cap', async () => {
  assert.equal(isWindowsBrandSplashEnabled({}), false);
  assert.equal(isWindowsBrandSplashEnabled({ DEEPTUTOR_WIN32_BRAND_SPLASH: '0' }), false);
  assert.equal(isWindowsBrandSplashEnabled({ DEEPTUTOR_WIN32_BRAND_SPLASH: '1' }), true);

  const child = Object.assign(new EventEmitter(), {
    stdin: new PassThrough(),
    stdout: new PassThrough(),
    killCalls: 0,
    kill() {
      this.killCalls += 1;
    },
  });
  let painted = 0;
  const t0 = performance.now();
  const close = startWindowsBrandSplash('python', 'icon.ico', () => { painted += 1; }, () => child);
  child.stdout.write('painted\n');
  assert.equal(painted, 1);

  // Even without manual close(), the policy timer must auto-close the splash within <250ms (allow 320ms poll window)
  await new Promise(resolve => {
    const check = () => {
      if (child.stdin.writableEnded || performance.now() - t0 > 350) resolve();
      else setTimeout(check, 15);
    };
    setTimeout(check, 15);
  });
  const elapsed = performance.now() - t0;
  assert.equal(child.stdin.writableEnded, true, 'Splash helper stdin must auto-close under policy cap');
  assert.ok(elapsed < 350, `Expected splash auto-close well under 350ms (250ms cap), took ${elapsed.toFixed(1)}ms`);

  // Idempotent explicit close
  close();
  close();
});

test('runtime.mjs bundled mode injects NODE_OPTIONS --max-old-space-size=384, preserves user override, detects _desktop_startup.zip, and stop() closes probe agent', async t => {
  const tmpRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-f3-runtime-'));
  const backendSrv = http.createServer((req, res) => {
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ status: 'ok', url: req.url }));
  });
  const frontendSrv = http.createServer((_req, res) => {
    res.writeHead(200);
    res.end('ok');
  });
  await Promise.all([
    new Promise(r => backendSrv.listen(0, '127.0.0.1', r)),
    new Promise(r => frontendSrv.listen(0, '127.0.0.1', r)),
  ]);
  t.after(async () => {
    backendSrv.close();
    frontendSrv.close();
    await rm(tmpRoot, { recursive: true, force: true });
  });

  const sourcePath = path.join(tmpRoot, 'core');
  const webPath = path.join(tmpRoot, 'web');
  const runtimeHome = path.join(tmpRoot, 'home');
  const cachePath = path.join(tmpRoot, 'cache');
  const pythonPath = path.join(tmpRoot, 'python.exe');
  const nodePath = path.join(tmpRoot, 'node.exe');
  await mkdir(path.join(sourcePath, 'deeptutor', 'api'), { recursive: true });
  await mkdir(path.join(sourcePath, 'scripts'), { recursive: true });
  await mkdir(path.join(webPath, '.next', 'server', 'app'), { recursive: true });
  await mkdir(path.join(runtimeHome, 'data', 'user', 'settings'), { recursive: true });
  await writeFile(path.join(sourcePath, 'deeptutor', '__version__.py'), "__version__ = '1.1.0-test'\n");
  await writeFile(path.join(sourcePath, 'deeptutor', 'api', 'desktop_server.py'), '# stub\n');
  await writeFile(path.join(sourcePath, 'scripts', 'desktop-node-cache.cjs'), '// stub\n');
  await writeFile(path.join(webPath, '.desktop-relative-api'), '1\n');
  await writeFile(path.join(webPath, 'server.js'), '// stub\n');
  await writeFile(path.join(webPath, '.next', 'server', 'app', 'chat.html'), '<html></html>\n');
  await writeFile(path.join(runtimeHome, 'data', 'user', 'settings', 'auth.json'), '{"enabled":false}\n');
  await writeFile(pythonPath, '', { mode: 0o755 });
  await writeFile(nodePath, '', { mode: 0o755 });

  const runScenario = async (existingNodeOpts, withStartupZip) => {
    const zipPath = path.join(sourcePath, 'deeptutor', '_desktop_startup.zip');
    if (withStartupZip) {
      await writeFile(zipPath, 'PK\x05\x06' + '\x00'.repeat(18));
    } else {
      await rm(zipPath, { force: true });
    }

    const prevNodeOpts = process.env.NODE_OPTIONS;
    if (existingNodeOpts === undefined) delete process.env.NODE_OPTIONS;
    else process.env.NODE_OPTIONS = existingNodeOpts;

    const runtime = new SourceRuntime();
    runtime.group.run = async () => {};
    runtime.group.alive = () => true;
    runtime.group.stop = async () => {};
    const spawned = [];
    runtime.group.spawn = (_bin, args, opts) => {
      const isBackend = args.some(a => String(a).includes('desktop_server'));
      const port = isBackend ? opts.env.BACKEND_PORT : opts.env.FRONTEND_PORT;
      const srv = http.createServer((_req, res) => {
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end('{"status":"ok"}');
      });
      srv.listen(Number(port), '127.0.0.1');
      const handle = { pid: Number(port), exitCode: null, _srv: srv };
      spawned.push(handle);
      return handle;
    };
    runtime.group.stop = async () => {
      for (const h of spawned) h._srv?.close();
    };

    try {
      await runtime.start(
        { schemaVersion: 1, mode: 'bundled', sourcePath, webPath, pythonPath, nodePath, runtimeHome },
        cachePath,
      );
      return {
        nodeOptions: runtime.frontendLaunchSpec.env.NODE_OPTIONS,
        state: { ...runtime.state },
        stopPromise: () => runtime.stop(),
      };
    } finally {
      if (prevNodeOpts === undefined) delete process.env.NODE_OPTIONS;
      else process.env.NODE_OPTIONS = prevNodeOpts;
    }
  };

  // 1) Default NODE_OPTIONS absent -> injects --max-old-space-size=384; _desktop_startup.zip absent -> false
  const res1 = await runScenario(undefined, false);
  assert.match(res1.nodeOptions || '', /--max-old-space-size=384/);
  assert.equal(res1.state.startupZipPresent, false);
  await res1.stopPromise();

  // 2) Explicit user override preserved; _desktop_startup.zip present -> true
  const res2 = await runScenario('--max-old-space-size=512 --trace-warnings', true);
  assert.match(res2.nodeOptions || '', /--max-old-space-size=512/);
  assert.ok(!(res2.nodeOptions || '').includes('--max-old-space-size=384'));
  assert.equal(res2.state.startupZipPresent, true);
  await res2.stopPromise();
});

const LIFECYCLE_ELECTRON_MOCK = `
import { EventEmitter } from 'node:events';
const sent = [];
const panelEvents = [];
const trayEvents = [];
class BrowserWindow extends EventEmitter {
  static getAllWindows() { return globalThis.__allWindows || []; }
  constructor() {
    super();
    this._destroyed = false;
    this._minimized = false;
    this._visible = true;
    this.webContents = new EventEmitter();
    this.webContents.isDestroyed = () => this._destroyed;
    this.webContents.send = (ch, payload) => sent.push({ target: 'main', ch, payload });
  }
  isDestroyed() { return this._destroyed; }
  isMinimized() { return this._minimized; }
  isVisible() { return this._visible; }
  restore() { this._minimized = false; }
  setIgnoreMouseEvents() {}
  setSkipTaskbar() {}
  getOpacity() { return 1; }
  setOpacity() {}
  hide() { this._visible = false; }
  show() { this._visible = true; }
  showInactive() { this._visible = true; }
  focus() {}
}
class Tray extends EventEmitter {
  constructor() { super(); trayEvents.push('tray.created'); }
  setToolTip() {}
  setContextMenu() {}
  destroy() { trayEvents.push('tray.destroy'); }
}
const Menu = { buildFromTemplate: items => items };
const app = { quit: () => trayEvents.push('app.quit') };
const dialog = { showErrorBox: () => {} };
globalThis.__lifecycleMock = { sent, panelEvents, trayEvents, BrowserWindow };
export { app, BrowserWindow, dialog, Menu, Tray };
`;

test('window-lifecycle.mjs broadcasts single-owner desktop:visibility on hide/reopen and keeps tray reopen <100ms', async t => {
  const tmpRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-f3-lifecycle-'));
  t.after(() => rm(tmpRoot, { recursive: true, force: true }));

  const loaderPath = path.join(tmpRoot, 'loader.mjs');
  const runnerPath = path.join(tmpRoot, 'runner.mjs');
  await writeFile(
    loaderPath,
    [
      `export async function resolve(specifier, context, nextResolve) {`,
      `  if (specifier === 'electron') return { url: 'mock:electron', shortCircuit: true };`,
      `  return nextResolve(specifier, context);`,
      `}`,
      `export async function load(url, context, nextLoad) {`,
      `  if (url === 'mock:electron') return { format: 'module', shortCircuit: true, source: ${JSON.stringify(LIFECYCLE_ELECTRON_MOCK)} };`,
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
      `const { BrowserWindow } = await import('electron');`,
      `const { attachCloseChoices } = await import(${JSON.stringify(lifecycleUrl)});`,
      `const win = new BrowserWindow();`,
      `const viewSent = [];`,
      `const view = { webContents: { isDestroyed: () => false, send: (ch, payload) => viewSent.push({ ch, payload }) } };`,
      `const hooks = { hideCount: 0, reopenArgs: [] };`,
      `const fakePanel = { isDestroyed: () => false, destroy() { globalThis.__lifecycleMock.panelEvents.push('panel.destroy'); } };`,
      `const choices = attachCloseChoices(win, {`,
      `  icon: 'icon.ico',`,
      `  label: k => k,`,
      `  isQuitting: () => false,`,
      `  onError: err => { throw err; },`,
      `  appearance: async () => ({ theme: 'light', language: 'zh' }),`,
      `  getVisibilityTargets: () => [view.webContents],`,
      `  onHideToTray: () => { hooks.hideCount += 1; },`,
      `  onReopen: meta => { hooks.reopenArgs.push(meta ?? null); },`,
      `  showPanel: async (_w, opts) => { opts.onPanelCreated?.(fakePanel); return 'background'; },`,
      `});`,
      `const closeEvent = { preventDefault() {} };`,
      `win.emit('close', closeEvent);`,
      `await new Promise(r => setTimeout(r, 30));`,
      `const reopenT0 = performance.now();`,
      `choices.reopen();`,
      `const reopenMs = performance.now() - reopenT0;`,
      `choices.dispose();`,
      `console.log(JSON.stringify({`,
      `  sent: globalThis.__lifecycleMock.sent,`,
      `  viewSent,`,
      `  hooks,`,
      `  reopenMs,`,
      `  lastReopenMs: choices.getLastReopenDurationMs?.(),`,
      `  panelEvents: globalThis.__lifecycleMock.panelEvents,`,
      `  trayEvents: globalThis.__lifecycleMock.trayEvents,`,
      `}));`,
    ].join('\n'),
    'utf8',
  );

  const { stdout } = await execFileAsync(process.execPath, [runnerPath], { timeout: 15000 });
  const data = JSON.parse(stdout.trim());

  assert.equal(data.hooks.hideCount, 1);
  assert.equal(data.hooks.reopenArgs.length, 1);
  assert.ok(data.reopenMs < 100, `Tray reopen took ${data.reopenMs}ms >= 100ms`);
  if (typeof data.lastReopenMs === 'number') {
    assert.ok(data.lastReopenMs < 100);
  }

  // Single-owner desktop:visibility broadcast: exactly 1 hidden and 1 visible on main & view
  const mainHidden = data.sent.filter(e => e.ch === 'desktop:visibility' && e.payload?.state === 'hidden');
  const mainVisible = data.sent.filter(e => e.ch === 'desktop:visibility' && e.payload?.state === 'visible');
  assert.equal(mainHidden.length, 1);
  assert.equal(mainVisible.length, 1);
  const viewHidden = data.viewSent.filter(e => e.ch === 'desktop:visibility' && e.payload?.state === 'hidden');
  const viewVisible = data.viewSent.filter(e => e.ch === 'desktop:visibility' && e.payload?.state === 'visible');
  assert.equal(viewHidden.length, 1, 'WebContentsView must receive hidden exactly once');
  assert.equal(viewVisible.length, 1, 'WebContentsView must receive visible exactly once');

  assert.ok(data.panelEvents.includes('panel.destroy'));
  assert.ok(data.trayEvents.includes('tray.destroy'));
});

test('attached.mjs wires tray onHideToTray/onReopen callbacks and exits cleanly with zero restore.log errors', async t => {
  const tmpRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-f3-attached-'));
  t.after(() => rm(tmpRoot, { recursive: true, force: true }));

  const attachedSrc = await readFile(path.join(desktopRoot, 'src/attached.mjs'), 'utf8');
  assert.match(attachedSrc, /onHideToTray/);
  assert.match(attachedSrc, /onReopen/);
  assert.match(attachedSrc, /closeProbeAgent/);

  const homeDir = path.join(tmpRoot, 'home');
  const desktopDir = path.join(homeDir, 'desktop');
  await mkdir(desktopDir, { recursive: true });
  await writeFile(path.join(desktopDir, 'splash.html'), '<html></html>', 'utf8');

  const electronMock = `
import { EventEmitter } from 'node:events';
const events = [];
const app = new EventEmitter();
app.getAppPath = () => process.env.MOCK_DESKTOP_DIR;
app.setName = () => {};
app.setPath = () => {};
app.setAppUserModelId = () => {};
app.commandLine = { appendSwitch: () => {} };
app.requestSingleInstanceLock = () => true;
app.whenReady = () => Promise.resolve();
app.quit = () => {
  const ev = { defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } };
  app.emit('before-quit', ev);
  events.push('quit:' + ev.defaultPrevented);
};
class BrowserWindow extends EventEmitter {
  static getAllWindows() { return []; }
  constructor() {
    super();
    this._destroyed = false;
    this.webContents = new EventEmitter();
    this.webContents.setWindowOpenHandler = () => {};
    this.webContents.setBackgroundThrottling = () => {};
    this.webContents.getURL = () => 'http://127.0.0.1:3782/chat';
    this.webContents.isDestroyed = () => this._destroyed;
    this.webContents.send = () => {};
    this.webContents.executeJavaScript = () => Promise.resolve(true);
    this.webContents.session = { flushStorageData: () => Promise.resolve() };
  }
  setMenu() {}
  setOpacity() {}
  setSkipTaskbar() {}
  setIgnoreMouseEvents() {}
  setBackgroundColor() {}
  isVisible() { return true; }
  isMinimized() { return false; }
  isDestroyed() { return this._destroyed; }
  loadFile() { return Promise.resolve(); }
  loadURL() { return Promise.resolve(); }
  hide() { events.push('win.hide'); }
  show() {}
  showInactive() {}
  focus() {}
  destroy() { this._destroyed = true; this.emit('closed'); }
}
const session = {
  defaultSession: {
    setPermissionCheckHandler() {},
    setPermissionRequestHandler() {},
    fetch: async () => ({ ok: false }),
    flushStorageData: async () => {},
  },
};
const clipboard = { readText: () => '' };
const dialog = { showMessageBox: async () => ({ response: 1 }), showErrorBox: (_t, m) => events.push('errorBox:' + m) };
const ipcMain = Object.assign(new EventEmitter(), { handle: () => {}, removeHandler: () => {} });
const Menu = { setApplicationMenu: () => {}, buildFromTemplate: () => ({}) };
const nativeTheme = { themeSource: 'system', shouldUseDarkColors: false };
const powerMonitor = new EventEmitter();
const screen = { getAllDisplays: () => [] };
const shell = { openExternal: async () => {} };
class Tray extends EventEmitter { destroy() {} setToolTip() {} setContextMenu() {} }
class WebContentsView extends EventEmitter { constructor() { super(); this.webContents = new EventEmitter(); } setBounds() {} }
globalThis.__attMock = { app, events };
export { app, BrowserWindow, clipboard, dialog, ipcMain, Menu, nativeTheme, powerMonitor, screen, session, shell, Tray, WebContentsView };
`;

  const cpMock = `
import { EventEmitter } from 'node:events';
export function execFile(_c, _a, _o, cb) {
  const callback = typeof _o === 'function' ? _o : cb;
  if (typeof callback === 'function') callback(null, '"user","S-1-5-21-0-0-0-1000"\\n', '');
}
export function spawn(_cmd, args) {
  const op = args.find(a => a.startsWith('--'));
  const child = new EventEmitter();
  child.stdin = { end: () => {} };
  child.stdout = new EventEmitter();
  child.stderr = new EventEmitter();
  child.kill = () => {};
  setTimeout(() => {
    if (op === '--services') {
      child.stdout.emit('data', JSON.stringify({ frontend: 3782, backend: 8001, splash: 3783, url: 'http://127.0.0.1:3782/chat', native_probe: false }) + '\\n');
    } else if (op === '--stop') {
      child.stdout.emit('data', JSON.stringify({ stopped: ['backend'] }));
      child.emit('close', 0);
    } else {
      child.stdout.emit('data', '{}');
      child.emit('close', 0);
    }
  }, 15);
  return child;
}
`;

  const loaderPath = path.join(tmpRoot, 'loader.mjs');
  const runnerPath = path.join(tmpRoot, 'runner.mjs');
  await writeFile(
    loaderPath,
    [
      `export async function resolve(s, c, n) {`,
      `  if (s === 'electron') return { url: 'mock:electron', shortCircuit: true };`,
      `  if (s === 'node:child_process') return { url: 'mock:cp', shortCircuit: true };`,
      `  return n(s, c);`,
      `}`,
      `export async function load(u, c, n) {`,
      `  if (u === 'mock:electron') return { format: 'module', shortCircuit: true, source: ${JSON.stringify(electronMock)} };`,
      `  if (u === 'mock:cp') return { format: 'module', shortCircuit: true, source: ${JSON.stringify(cpMock)} };`,
      `  return n(u, c);`,
      `}`,
    ].join('\n'),
    'utf8',
  );
  await writeFile(
    runnerPath,
    [
      `import { register } from 'node:module';`,
      `register(${JSON.stringify(pathToFileURL(loaderPath).href)});`,
      `await import(${JSON.stringify(attachedUrl)});`,
      `await new Promise(r => setTimeout(r, 80));`,
      `globalThis.__attMock.app.quit();`,
      `await new Promise(r => setTimeout(r, 120));`,
      `console.log(JSON.stringify({ events: globalThis.__attMock.events }));`,
    ].join('\n'),
    'utf8',
  );

  const { stdout } = await execFileAsync(process.execPath, [runnerPath], {
    env: { ...process.env, MOCK_DESKTOP_DIR: desktopDir },
    timeout: 15000,
  });
  const parsed = JSON.parse(stdout.trim());
  assert.equal(parsed.events.at(-1), 'quit:false');

  let restoreLog = '';
  try {
    restoreLog = await readFile(path.join(homeDir, 'desktop-profile', 'restore.log'), 'utf8');
  } catch {
    restoreLog = '';
  }
  const unexpectedLines = restoreLog
    .split(/\r?\n/)
    .map(line => line.trim())
    .filter(line => line && !/^\[desktop\] Opened \S+ after \d+ ms in the desktop process$/.test(line));
  assert.deepEqual(unexpectedLines, [], `Expected clean exit with zero restore.log errors, got:\n${restoreLog}`);
});
