import { isWindowsBrandSplashEnabled, startWindowsBrandSplash } from './win-brand-splash.mjs';
import { paintAttachedDesktopPage, prepareDesktopPage, safeLoadDesktopURL, waitForLearningPage } from './desktop-navigation.mjs';
import { startupMetrics } from './startup-metrics.mjs';
import { createBackupHost, maintenanceRequest } from './backup-host.mjs';
import { discardResponse, runPressureCleanup } from './response-cleanup.mjs';
import { isQuitSignalArgv, resolveQuitFlagAction } from './crash-breaker.mjs';
import { updatePowerPause } from './shell-recovery.mjs';
import { createPathPickerHandlers } from './path-picker.mjs';
import { closeProbeAgent } from './processes.mjs';
// Native window for an existing local desktop home. The installed edition uses
// main.mjs and its bundled supervisor; both hosts share the same close choices.
import * as electron from 'electron';
const { app, BrowserWindow, clipboard, desktopCapturer, dialog, globalShortcut, ipcMain, Menu, nativeImage, nativeTheme, powerMonitor, screen, session, shell } = electron;
import { extractClipboardApiKeyCandidate } from './clipboard-key.mjs';
import { attachedDiagnosticsOrigin, exportDesktopDiagnostics } from './diagnostics-export.mjs';
import { createRedactingWriter, redactText, registerLogSecret } from './log-redactor.mjs';
import { createSetupHandoffBridge, registerLucernProtocolClient } from './deep-link-handoff.mjs';
import { privateDirectory, privateFile } from './private-paths.mjs';
import { buildIsolatedPythonEnv } from './python-env.mjs';
import { spawn } from 'node:child_process';
import { appendFile, readFile, rename, stat, writeFile } from 'node:fs/promises';
import { existsSync, mkdirSync, watch } from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { openExternalHttps, protectLearningLinks } from './window-links.mjs';
import { attachContextMenu } from './context-menu.mjs';
import { attachCloseChoices, disposeOnQuit, flushStorageOnQuit } from './window-lifecycle.mjs';
import { resolveLanguage, translate } from './i18n.mjs';
import { attachLearningBrowser } from './learning-browser.mjs';
import { fileURLToPath } from 'node:url';
import { afterDesktopContentPaint } from './content-ready.mjs';
import { resolveDesktopThemePalette } from './theme-palettes.mjs';
import {
  attachWindowBoundsPersistence,
  loadWindowBounds,
  resolveNativeThemeSource,
} from './window-bounds.mjs';
import { createWorkspaceFileGuard, readRegisteredWorkspaceRoots } from './workspace-file-guard.mjs';
import { createCaptureShortcutManager } from './capture-shortcut.mjs';
import { createCaptureManager } from './capture-manager.mjs';
import { createPopoutManager } from './popout-manager.mjs';
import { createPdfHandoffBridge } from './pdf-handoff.mjs';
import { createTrayQuickReviewPoller } from './tray-quick-review.mjs';

const desktop = app.getAppPath();
const home = path.dirname(desktop);
const markStartup = startupMetrics(home, 'attached');
const profile = path.join(home, 'desktop-profile');
mkdirSync(profile, { recursive: true });
app.setName('Lucern');
app.setPath('userData', profile);
app.setAppUserModelId('org.deeptutor.learning.local');
app.commandLine.appendSwitch('disable-features', 'Translate,TranslateUI');
const icon = existsSync(path.join(home, 'lucern.ico'))
  ? path.join(home, 'lucern.ico')
  : path.join(home, 'deeptutor-e-v1.ico');
const splash = path.join(desktop, 'splash.html');
const python = process.env.DEEPTUTOR_DESKTOP_PYTHON || path.join(home, '.venv/Scripts/pythonw.exe');
let window, splashWindow, choices, admission, serviceOwner, interfaceWatcher, themeDebounce, trayTrimTimer, restoreServices;
let startupPage;
let pdfHandoff, popoutManager, captureManager, captureShortcut, trayQuickReview;
let backendOrigin = '';
const desktopOsConfigFile = path.join(profile, 'desktop-os-config.json');
const popoutBoundsFile = path.join(profile, 'popout-bounds.json');
const workspaceFileGuard = createWorkspaceFileGuard({
  allowedRoots: [home, profile],
  getDynamicRoots: () => readRegisteredWorkspaceRoots(home),
});
let watchAppearance = () => {};
let quitting = false, exitAllowed = false, handoffDone = false, revealing = false, pendingMaximize = false, hiddenToTrayAt = 0, language = 'zh';
const allowedOrigins = new Set();
// Scope page probes and background notifications to this shell. The service
// owner and shutdown helper still need to run after quit begins.
const shellRequests = new AbortController();
const untilQuit = ms => AbortSignal.any([shellRequests.signal, AbortSignal.timeout(ms)]);
const label = key => translate(language, key);
let privateLog;
const restoreLog = path.join(profile, 'restore.log');
const MAX_RESTORE_LOG_BYTES = 2 * 1024 * 1024;
const KEEP_RESTORE_LOG_BYTES = 1024 * 1024;
function clearTrayTrimTimer() {
  if (trayTrimTimer) {
    clearTimeout(trayTrimTimer);
    trayTrimTimer = undefined;
  }
}
function trimAttachedRendererCache() {
  if (quitting) return;
  void runPressureCleanup(() => session.defaultSession?.clearCache?.());
}
function sendAttachedPowerEvent(state) {
  if (quitting) return;
  const target = restoreServices?.warmup;
  if (target?.instance && Number.isInteger(target.port)) {
    void maintenanceRequest(target, 'power-event', { state }, shellRequests.signal).catch(() => {});
    return;
  }
  if (!admission) return;
  void admission.then(resolved => {
    if (quitting || !resolved?.warmup?.instance || !Number.isInteger(resolved?.warmup?.port)) return;
    return maintenanceRequest(resolved.warmup, 'power-event', { state }, shellRequests.signal);
  }).catch(() => {});
}
function endServiceOwnerStdin() {
  try {
    if (serviceOwner?.stdin && !serviceOwner.stdin.destroyed && !serviceOwner.stdin.writableEnded) {
      serviceOwner.stdin.end();
    }
  } catch { /* Ignore closed pipe errors during shutdown. */ }
}
const log = async message => {
  try {
    privateLog ??= privateDirectory(profile).then(() => privateFile(restoreLog, { create: true }));
    await privateLog;
    await appendFile(restoreLog, '[desktop] ' + redactText(message) + '\n', { mode: 0o600 });
    const info = await stat(restoreLog).catch(() => null);
    if (info && info.size > MAX_RESTORE_LOG_BYTES) {
      const content = await readFile(restoreLog);
      const tail = content.subarray(Math.max(0, content.length - KEEP_RESTORE_LOG_BYTES));
      const nl = tail.indexOf(0x0a);
      const trimmed = nl >= 0 ? tail.subarray(nl + 1) : tail;
      const tmp = restoreLog + '.tmp';
      await writeFile(tmp, trimmed, { mode: 0o600 });
      await privateFile(tmp);
      await rename(tmp, restoreLog);
    }
  } catch { privateLog = undefined; }
};

function helper(operation, signal) {
  return new Promise((resolve, reject) => {
    // Starting services only needs the standard library. The stop helper also uses psutil.
    const ownsServices = operation === '--services';
    const flags = ['--services', '--startup-page'].includes(operation) ? ['-S'] : [];
    const child = spawn(python, ['-E', '-s', ...flags, '-B', '-X', 'utf8', path.join(desktop, 'desktop_launch.py'), operation], {
      cwd: desktop, windowsHide: true, signal, stdio: [ownsServices ? 'pipe' : 'ignore', 'pipe', 'pipe'],
      env: buildIsolatedPythonEnv(process.env, {
        DEEPTUTOR_HOME: home,
        DEEPTUTOR_DESKTOP_WARM_AFTER_HOME: '1',
        DEEPTUTOR_DESKTOP_NATIVE_ENTRY: '1',
        DEEPTUTOR_DESKTOP_PARENT_PIPE: '1',
      }),
    });
    if (ownsServices) child.stdin?.on?.('error', () => {});
    const timer = setTimeout(() => {
      child.kill();
      reject(new Error(operation === '--stop' ? label('stopTimeout') : label('startTimeout')));
    }, 45000);
    let result = '', error = '';
    const diagnostics = createRedactingWriter(line => { error = (error + line).slice(-65536); });
    child.stdout.on('data', chunk => {
      result += chunk;
      if (ownsServices && result.includes('\n') && serviceOwner !== child) {
        try {
          const state = JSON.parse(result);
          registerLogSecret(state.warmup?.instance);
          registerLogSecret(state.instance);
          clearTimeout(timer);
          serviceOwner = child;
          resolve(state);
        } catch (cause) {
          child.stdin.end();
          reject(cause);
        }
      }
    });
    child.stderr.on('data', chunk => diagnostics.write(chunk));
    child.stderr.once('end', () => diagnostics.flush());
    let pageAbort;
    child.once('error', cause => {
      // Abort can report an error before the launcher and its pipes close.
      if (operation === '--startup-page' && signal?.aborted) {
        pageAbort = cause;
        return;
      }
      clearTimeout(timer);
      reject(cause);
    });
    child.once('close', code => {
      diagnostics.flush();
      clearTimeout(timer);
      if (serviceOwner === child) serviceOwner = undefined;
      if (pageAbort) return reject(pageAbort);
      if (code !== 0) return reject(new Error(error.trim() || label('errorTitle')));
      try { resolve(JSON.parse(result)); } catch (cause) { reject(cause); }
    });
  });
}

function allowed(url) {
  try { return allowedOrigins.has(new URL(url).origin); } catch { return false; }
}

function getFrontendOrigin() {
  const url = window?.webContents?.getURL?.();
  if (url && allowed(url)) return new URL(url).origin;
  const first = [...allowedOrigins][0];
  return first || '';
}

function navigateMainRoute(routePath) {
  if (typeof routePath !== 'string' || !routePath.startsWith('/') || routePath.startsWith('//')) return false;
  if (!window || window.isDestroyed() || window.webContents.isDestroyed()) return false;
  const origin = getFrontendOrigin();
  if (!origin) return false;
  try {
    const targetUrl = new URL(routePath, origin).href;
    window.webContents.send('desktop:navigate-route', routePath);
    const currentUrl = window.webContents.getURL?.() || '';
    if (currentUrl !== targetUrl) {
      let samePathQueryChange = false;
      try {
        const cur = new URL(currentUrl);
        const tgt = new URL(targetUrl);
        samePathQueryChange = cur.origin === tgt.origin && cur.pathname === tgt.pathname && (cur.search !== tgt.search || cur.hash !== tgt.hash);
      } catch {}
      if (samePathQueryChange) {
        void window.webContents.loadURL(targetUrl).catch(() => {});
      } else {
        void safeLoadDesktopURL(window.webContents, targetUrl).catch(() => {});
      }
    }
    return true;
  } catch {
    return false;
  }
}

function focusAttachedMainWindow() {
  if (!handoffDone && splashWindow && !splashWindow.isDestroyed()) {
    splashWindow.show();
    splashWindow.focus();
    return;
  }
  choices?.reopen();
}

function activeDialogParent() {
  if (!handoffDone && splashWindow && !splashWindow.isDestroyed()) return splashWindow;
  if (window && !window.isDestroyed()) return window;
  return undefined;
}

async function waitForSettledFrame(contents, timeoutMs = 60) {
  const timer = new Promise(resolve => setTimeout(resolve, timeoutMs));
  if (!contents || contents.isDestroyed?.()) {
    await timer;
    return;
  }
  const raf = contents.executeJavaScript(
    'new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))'
  ).catch(() => false);
  await Promise.race([raf, timer]);
}

async function revealMainWindow() {
  if (handoffDone || revealing || quitting) return;
  revealing = true;
  try {
    if (window && !window.isDestroyed()) {
      window.setOpacity?.(0);
      if (!window.isVisible()) {
        window.setSkipTaskbar?.(true);
        window.setIgnoreMouseEvents?.(true);
        window.showInactive();
        if (splashWindow && !splashWindow.isDestroyed()) splashWindow.moveTop();
      }
      if (pendingMaximize) {
        pendingMaximize = false;
        await new Promise(resolve => {
          let settled = false;
          const finish = () => {
            if (settled) return;
            settled = true;
            clearTimeout(timer);
            window?.removeListener?.('resize', finish);
            resolve();
          };
          const timer = setTimeout(finish, 180);
          if (window.isMaximized?.()) finish();
          else {
            window.once('resize', finish);
            window.maximize();
          }
        });
        await waitForSettledFrame(window.webContents, 60);
        if (quitting || !window || window.isDestroyed()) return;
      }
      handoffDone = true;
      window.setIgnoreMouseEvents?.(false);
      window.setSkipTaskbar?.(false);
      if (!window.isVisible()) window.show();
      window.setOpacity?.(1);
      window.focus();
    } else {
      handoffDone = true;
    }
    if (splashWindow && !splashWindow.isDestroyed()) {
      const closing = splashWindow;
      splashWindow = undefined;
      const destroySplash = () => {
        if (!closing.isDestroyed()) closing.destroy();
      };
      app.once('before-quit', destroySplash);
      const timer = setTimeout(() => {
        app.removeListener('before-quit', destroySplash);
        destroySplash();
      }, 40);
      timer.unref?.();
    }
  } finally {
    revealing = false;
  }
}

// The native window has its own cookies. Check only on entry so an expired
// session mid-lesson still uses the web app's normal draft-preserving flow.
async function visitLearning(url, warmup, authEnabled, prepared) {
  let entry = url;
  // Only the locally owned core can certify that login is disabled. All other
  // configurations perform the original cookie-bearing check through the web origin.
  if (authEnabled !== false) {
    try {
      const response = await session.defaultSession.fetch(new URL('/api/auth/status', url).href, {
        credentials: 'include', redirect: 'error', signal: untilQuit(2000),
      });
      if (response.ok) {
        const state = await response.json();
        if (state.enabled === true && state.authenticated === false) {
          const login = new URL('/login', url);
          login.searchParams.set('next', new URL(url).pathname);
          entry = login.href;
        }
      } else void discardResponse(response);
    } catch { /* The learning page handles a temporarily unavailable auth service. */ }
  }
  if (quitting || !window || window.isDestroyed()) {
    prepared?.release(false);
    return;
  }
  if (!handoffDone && splashWindow && !window.isVisible()) {
    // Give Chromium a Windows compositor surface without exposing a blank screen behind the splash card.
    window.setOpacity?.(0);
    window.setSkipTaskbar?.(true);
    window.setIgnoreMouseEvents?.(true);
    window.showInactive();
    splashWindow.moveTop();
  }
  if (entry !== url) prepared?.release(false);
  const contents = window.webContents;
  const painted = await paintAttachedDesktopPage(contents, entry, prepared, () => afterDesktopContentPaint(contents, 8000));
  if (painted) void markStartup('paint').catch(() => {});
  else void afterDesktopContentPaint(contents, 120000).then(ready => {
    if (ready && window?.webContents === contents && !quitting) return markStartup('paint');
  }).catch(() => {});
  if (quitting || window.isDestroyed()) return;
  await revealMainWindow();
  window.webContents.setBackgroundThrottling?.(true);
  void trayQuickReview?.refreshNow?.();
  if (pdfHandoff?.peekPendingPdf?.() && !window.isDestroyed()) {
    void pdfHandoff.flushToTarget(window.webContents);
  }
  const shortcutState = captureShortcut?.status?.();
  if (shortcutState?.conflict && shortcutState.conflictDetail && !window.isDestroyed() && !window.webContents.isDestroyed()) {
    try { window.webContents.send('desktop:shortcut-conflict', shortcutState.conflictDetail); } catch {}
  }
  void log(`Opened ${new URL(entry).pathname} after ${Math.round(process.uptime() * 1000)} ms in the desktop process`);
  if (!quitting && Number.isInteger(warmup?.port) && warmup.port > 0 && warmup.port <= 65535 && warmup.instance) {
    // The owning native process sends this once, after the page has loaded.
    // The instance credential never enters a URL or the renderer.
    void fetch(`http://127.0.0.1:${warmup.port}/health/desktop-home-ready`, {
      method: 'POST', redirect: 'error', signal: untilQuit(8000),
      headers: { 'x-deeptutor-instance': warmup.instance },
    }).then(response => {
      void discardResponse(response);
      if (!quitting && !response.ok) void log(`Background retrieval returned HTTP ${response.status}`);
    }).catch(() => { if (!quitting) void log('Could not schedule background retrieval'); });
  }
}

const desktopBackup = createBackupHost({
  home, profileDir:profile, dialog, getWindow:() => window, language:() => language,
  config:() => ({pythonPath:python,sourcePath:home}),
  async rpc(op,body) {
    const service = restoreServices || (admission && await admission);
    const connection = service?.warmup || await helper('--maintenance');
    return maintenanceRequest(connection, op, body);
  },
  async detach() {
    clearTimeout(themeDebounce);
    interfaceWatcher?.close();
    interfaceWatcher = undefined;
    if (window && !window.isDestroyed()) {
      await window.webContents.session.flushStorageData();
      await window.loadFile(splash);
    }
  },
  async stop() {
    const service = restoreServices || (admission && await admission.catch(() => undefined));
    if (service?.warmup) await maintenanceRequest(service.warmup,'shutdown').catch(() => {});
    await helper('--stop');
    endServiceOwnerStdin();
    closeProbeAgent();
    restoreServices = undefined;
    admission = undefined;
  },
  async start(signal) {
    admission = helper('--services', signal);
    const next = await admission;
    signal?.throwIfAborted();
    restoreServices = next;
    allowedOrigins.add('http://127.0.0.1:' + restoreServices.frontend);
  },
  async attach() {
    watchAppearance();
    const chat = 'http://127.0.0.1:' + restoreServices.frontend + '/chat';
    if (!await waitForLearningPage(chat)) throw new Error(label('startTimeout'));
    await visitLearning(chat, restoreServices.warmup);
  },
});
async function waitForBackendHealth(port, instance) {
  if (!Number.isInteger(port) || port < 1 || port > 65535) return false;
  const deadline = Date.now() + 12000;
  let attempt = 0;
  while (!quitting && Date.now() < deadline) {
    try {
      const response = await fetch("http://127.0.0.1:" + port + "/health/ready", {
        redirect: "error", signal: untilQuit(350),
        headers: instance ? { "x-deeptutor-instance": instance } : {},
      });
      if (response.ok) {
        const state = await response.json();
        if (!quitting && state.status === "ready") return state;
      } else void discardResponse(response);
    } catch { /* The process may still be initializing. */ }
    if (quitting) return false;
    attempt += 1;
    const delayMs = attempt <= 15 ? 20 : (attempt <= 30 ? 40 : 70);
    await new Promise(resolve => setTimeout(resolve, delayMs));
  }
  return false;
}

async function boot() {
  let prepared;
  try {
    if (quitting) return;
    // Shutdown can finish its admission drain while recovery is still pending.
    if (await desktopBackup.recover() || quitting) return;
    admission ??= helper('--services');
    const state = await admission;
    if (quitting) return;
    if (Number.isInteger(state?.backend) && state.backend > 0 && state.backend <= 65535) {
      backendOrigin = 'http://127.0.0.1:' + state.backend;
    }
    const backendReady = waitForBackendHealth(state.backend, state.warmup?.instance);
    void backendReady.then(ready => { if (ready && !quitting) return markStartup("backend"); }).catch(() => {});
    if (quitting) return;
    for (const port of [state.frontend, state.splash]) {
      if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('Invalid local port');
      allowedOrigins.add('http://127.0.0.1:' + port);
    }
    if (!allowed(state.url)) throw new Error('Invalid local service address');
    const chat = 'http://127.0.0.1:' + state.frontend + '/chat';
    // Use the same ready API and real chat HTML as the browser startup page.
    // Older cores and long/failing boots still open the existing diagnostic page.
    if (state.native_probe && state.warmup?.instance && !handoffDone) {
      prepared = prepareDesktopPage(window.webContents, chat, 'http://127.0.0.1:' + state.backend, ipcMain, untilQuit(240000));
    }
    const [ownedHealth, front] = state.native_probe ? await Promise.all([
      backendReady, prepared?.available ?? waitForLearningPage(chat, untilQuit(12000)),
    ]) : [];
    if (quitting) {
      prepared?.release(false);
      return;
    }
    const directlyReady = Boolean(ownedHealth && front);
    if (state.url === chat || directlyReady) {
      await visitLearning(chat, state.warmup, state.warmup?.instance ? ownedHealth?.auth_enabled : undefined, prepared);
    } else if (splashWindow && !splashWindow.isDestroyed()) {
      prepared?.release(false);
      if (state.native_probe) {
        // This launcher can start its own splash server after --services.
        startupPage = helper('--startup-page', shellRequests.signal);
        try { await startupPage; }
        finally { startupPage = undefined; }
      }
      if (quitting) return;
      let entryReady = false;
      try {
        const probe = await fetch(new URL('/api/entry-state', state.url).href, {
          cache: 'no-store', redirect: 'error', signal: untilQuit(200),
        });
        if (probe.ok) {
          const s = await probe.json();
          entryReady = Boolean(s?.reachable && (s.learning_ready || ((s.status === 'ready' || s.status === 'skipped') && s.frontend_ready)));
        } else void discardResponse(probe);
      } catch { /* Splash server may still be starting; fall back to status page. */ }
      if (quitting) return;
      if (entryReady) {
        await visitLearning(chat, state.warmup);
        return;
      }
      const startupOrigin = new URL(state.url).origin;
      const enter = (event, next) => {
        if (!splashWindow || splashWindow.isDestroyed()) return;
        const current = splashWindow.webContents.getURL();
        let currentOrigin = '';
        try { currentOrigin = new URL(current).origin; } catch {}
        if (next === chat && currentOrigin === startupOrigin) {
          event.preventDefault();
          splashWindow.webContents.removeListener('will-navigate', enter);
          void visitLearning(chat, state.warmup).catch(error => { if (!quitting) void log(error.message); });
          return;
        }
        if (next !== state.url && next !== pathToFileURL(splash).href && !next.startsWith(startupOrigin + '/')) {
          event.preventDefault();
        }
      };
      if (splashWindow.webContents.getURL() !== state.url) {
        splashWindow.webContents.on('will-navigate', enter);
        try { await splashWindow.loadURL(state.url); }
        catch (error) {
          if (splashWindow && !splashWindow.isDestroyed()) splashWindow.webContents.removeListener('will-navigate', enter);
          throw error;
        }
      }
    } else {
      await visitLearning(chat, state.warmup);
    }
  } catch (error) {
    prepared?.release(false);
    admission = undefined;
    if (quitting) return;
    await log(error.message);
    if (quitting) return;
    const parent = activeDialogParent();
    const response = await dialog.showMessageBox(parent, {type:'error', title:'Lucern',
      message:label('errorTitle'), detail:redactText(error.message), buttons:[label('retry'), label('cancel')], cancelId:1});
    if (response.response === 0 && !quitting) void boot();
    else if (!handoffDone && !quitting) app.quit();
  }
}

const singleInstanceAction = resolveQuitFlagAction({
  hasSingleInstanceLock: app.requestSingleInstanceLock(),
  argv: process.argv,
});
if (singleInstanceAction === 'exit-immediately') {
  app.exit(0);
} else if (singleInstanceAction === 'delegate-to-primary') {
  app.quit();
} else {
  registerLucernProtocolClient(app);
  const setupHandoff = createSetupHandoffBridge({
    registerSecret: registerLogSecret,
    getTargetWebContents: () => (window && !window.isDestroyed() ? window.webContents : null),
    focusWindow: () => {
      if (!handoffDone && splashWindow && !splashWindow.isDestroyed()) {
        splashWindow.show();
        splashWindow.focus();
        return;
      }
      choices?.reopen();
    },
  });
  setupHandoff.captureUri(process.argv);
  pdfHandoff = createPdfHandoffBridge({
    validatePdfPath: candidate => workspaceFileGuard.validatePdfHandoffPath(candidate),
    approvePdfFile: filePath => workspaceFileGuard.approveFile(filePath),
    getTargetWebContents: () => (window && !window.isDestroyed() ? window.webContents : null),
    getBackendOrigin: () => backendOrigin || getFrontendOrigin(),
    getFetchImpl: () => (session.defaultSession?.fetch ? session.defaultSession.fetch.bind(session.defaultSession) : globalThis.fetch),
    focusWindow: focusAttachedMainWindow,
    navigateMainWindow: navigateMainRoute,
    onError: error => { if (!quitting) void log(error?.message || String(error)); },
  });
  pdfHandoff.capturePdf(process.argv);
  app.on('open-url', (event, rawUri) => {
    event.preventDefault();
    setupHandoff.captureUri(rawUri);
  });
  app.on('open-file', (event, filePath) => {
    event.preventDefault();
    pdfHandoff.capturePdf(filePath);
  });
  // The lock grants one owner the right to start services. Overlap Python
  // and Node startup with Electron's first frame and appearance setup.
  if (!existsSync(path.join(profile,'restore-transaction.json'))) admission = helper('--services');
  void admission?.catch(() => {}); // boot displays the error once the window exists.
  app.on('second-instance', (_event, argv) => {
    if (quitting) return;
    if (isQuitSignalArgv(argv)) {
      // Only before-quit may take ownership of the asynchronous shutdown.
      app.quit();
      return;
    }
    setupHandoff.captureUri(argv);
    pdfHandoff.capturePdf(argv);
    if (!handoffDone && splashWindow && !splashWindow.isDestroyed()) {
      splashWindow.show();
      splashWindow.focus();
      return;
    }
    choices?.reopen();
  });
  app.on('before-quit', event => {
    if (exitAllowed) return;
    event.preventDefault();
    if (quitting) return;
    quitting = true;
    shellRequests.abort();
    handoffDone = true;
    disposeOnQuit(
      () => choices?.dispose(),
      () => { if (window && !window.isDestroyed()) window.hide(); },
      () => { if (splashWindow && !splashWindow.isDestroyed()) splashWindow.destroy(); },
    );
    splashWindow = undefined;
    clearTrayTrimTimer();
    clearTimeout(themeDebounce);
    themeDebounce = undefined;
    try { interfaceWatcher?.close(); } catch {}
    interfaceWatcher = undefined;
    disposeOnQuit(
      () => trayQuickReview?.stop(),
      () => pdfHandoff?.dispose(),
      () => captureShortcut?.dispose(),
      () => captureManager?.dispose(),
      () => popoutManager?.disposeAll(),
      closeProbeAgent,
    );
    // Preparation may still be launching children. Finish that admission before
    // stopping services, so closing during a cold start cannot leave a late worker.
    const finishQuit = () => {
      // EOF releases the launcher's Windows Job even when --stop fails.
      // Admission may also have produced an owner after the deadline.
      endServiceOwnerStdin();
      if (exitAllowed) return;
      exitAllowed = true;
      app.quit();
    };
    const safetyExit = setTimeout(finishQuit, 30000);
    safetyExit.unref?.();
    void (async () => {
      try {
        await admission?.catch(() => {});
        if (exitAllowed) return;
        await startupPage?.catch(() => {});
        if (exitAllowed) return;
        await flushStorageOnQuit(() => session.defaultSession.flushStorageData());
        if (exitAllowed) return;
        disposeOnQuit(() => { if (window && !window.isDestroyed()) window.destroy(); });
        window = undefined;
        await helper('--stop');
      } catch (error) {
        const ignorableExitError = error?.name === 'AbortError'
          || ['EPIPE', 'ECONNRESET', 'ERR_STREAM_DESTROYED'].includes(error?.code);
        if (!ignorableExitError) await log(error.message).catch(() => {});
      } finally {
        clearTimeout(safetyExit);
        finishQuit();
      }
    })();
  });
  app.on('window-all-closed', () => app.quit());
  app.whenReady().then(async () => {
    if (quitting) return;
    void markStartup('ready').catch(() => {});
    const useWin32BrandSplash = isWindowsBrandSplashEnabled();
    let brandFinished = !useWin32BrandSplash;
    const closeBrand = useWin32BrandSplash
      ? startWindowsBrandSplash(python, icon, () => {
          if (!brandFinished) void markStartup('splash', 'win32-brand').catch(() => {});
        })
      : () => {};
    const finishBrand = () => {
      brandFinished = true;
      closeBrand();
    };
    if (useWin32BrandSplash) app.once('will-quit', finishBrand);

    // Frameless rounded Warm Paper splash card: created at the very top of
    // app.whenReady() so the first frame paints immediately without dual-window handoff flicker.
    splashWindow = new BrowserWindow({
      title: 'Lucern',
      width: 560,
      height: 368,
      frame: false,
      resizable: false,
      minimizable: false,
      maximizable: false,
      fullscreenable: false,
      roundedCorners: true,
      center: true,
      show: false,
      backgroundColor: '#FDFBF7',
      icon,
      autoHideMenuBar: true,
      webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true },
    });
    splashWindow.setMenu(null);
    splashWindow.on('page-title-updated', event => event.preventDefault());
    splashWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
    splashWindow.once('ready-to-show', () => {
      if (!handoffDone && !quitting && splashWindow && !splashWindow.isDestroyed()) splashWindow.show();
      void markStartup('splash', 'electron-status').catch(() => {});
      if (useWin32BrandSplash) {
        const timer = setTimeout(finishBrand, 50);
        timer.unref?.();
      } else {
        finishBrand();
      }
    });
    splashWindow.on('closed', () => {
      splashWindow = undefined;
      if (!handoffDone && !quitting) app.quit();
    });
    const splashLoad = splashWindow.loadFile(splash);
    // Observe an early rejection while reading preferences. Await the
    // original promise below so startup still reports the navigation error.
    void splashLoad.catch(() => {});

    Menu.setApplicationMenu(null);
    const trusted = createPathPickerHandlers({
      getWindow: () => window,
      getWindowForSender: sender => popoutManager?.getPopoutWindowForContents(sender) ?? window,
      getContent: () => window?.webContents,
      getContentOrigin: () => {
        const url = window?.webContents.getURL();
        return url && allowed(url) ? new URL(url).origin : undefined;
      },
      showOpenDialog: (win, opts) => dialog.showOpenDialog(win,opts),
      isExtraTrustedWebContents: sender => Boolean(popoutManager?.isPopoutWebContents(sender)),
      validateDefaultPath: candidate => workspaceFileGuard.validateTarget(candidate, { allowFiles: false }),
    });
    ipcMain.handle('desktop:export-diagnostics', async (event, options) => {
      const check = () => {
        trusted.assertTrustedContent(event);
        if (quitting) throw new Error(label('diagnosticsUnavailable'));
      };
      check();
      const services = restoreServices || (admission && await admission);
      const origin = attachedDiagnosticsOrigin(services, label('diagnosticsUnavailable'));
      return exportDesktopDiagnostics({
        origin, session: event.sender.session, logPath: restoreLog, assertTrusted: check,
        chooseFile: name => dialog.showSaveDialog(window, { defaultPath: name, filters: [{ name: 'ZIP', extensions: ['zip'] }] }),
      }, options);
    });
    ipcMain.handle('desktop:backup', (event, ...args) => {
      trusted.assertTrustedContent(event);
      return desktopBackup.perform(...args);
    });
    ipcMain.handle('desktop:pick-directory', (event, title) => trusted.pickDirectory(event, title));
    ipcMain.handle('desktop:pick-file', (event, options) => trusted.pickFile(event, options));
    ipcMain.handle('desktop:consume-setup-handoff', event => {
      trusted.assertTrustedContent(event);
      return setupHandoff.consumePendingUri();
    });
    ipcMain.handle('desktop:popout-open', (event, targetPath) => {
      trusted.assertTrustedContent(event);
      return popoutManager.openPopout(targetPath);
    });
    ipcMain.handle('desktop:popout-focus', (event, id) => {
      trusted.assertTrustedContent(event);
      return popoutManager.focusPopout(id);
    });
    ipcMain.handle('desktop:popout-merge-all', event => {
      trusted.assertTrustedContent(event);
      return popoutManager.mergeAllPopouts();
    });
    ipcMain.handle('desktop:popout-list', event => {
      trusted.assertTrustedContent(event);
      return popoutManager.listPopouts();
    });
    ipcMain.handle('desktop:capture-trigger', event => {
      trusted.assertTrustedContent(event);
      return captureManager.startCapture();
    });
    ipcMain.handle('desktop:capture-shortcut-get', event => {
      trusted.assertTrustedContent(event);
      return captureShortcut.status();
    });
    ipcMain.handle('desktop:capture-shortcut-set', async (event, accelerator) => {
      trusted.assertTrustedContent(event);
      const res = await captureShortcut.setShortcut(accelerator);
      choices?.refresh();
      return res;
    });
    ipcMain.handle('desktop:capture-consume-pending', event => {
      trusted.assertTrustedContent(event);
      return captureManager.consumePendingHandoff();
    });
    ipcMain.handle('desktop:pdf-consume-pending', event => {
      trusted.assertTrustedContent(event);
      return pdfHandoff.consumePendingPdf();
    });
    ipcMain.handle('desktop:open-workspace-path', (event, targetPath) => {
      trusted.assertTrustedContent(event);
      return workspaceFileGuard.safeOpenPath(shell, targetPath);
    });
    ipcMain.handle('desktop:show-in-folder', (event, targetPath) => {
      trusted.assertTrustedContent(event);
      return workspaceFileGuard.safeShowItemInFolder(shell, targetPath);
    });
    ipcMain.handle('desktop:tray-review-state', event => {
      trusted.assertTrustedContent(event);
      return trayQuickReview.getState();
    });
    ipcMain.handle('desktop:read-clipboard-key-candidate', async event => {
      trusted.assertTrustedContent(event);
      try {
        return extractClipboardApiKeyCandidate(await clipboard.readText());
      } catch {
        return '';
      }
    });
    const appearance = async () => {
      let prefs = {};
      try { prefs = JSON.parse(await readFile(path.join(home, 'data/user/settings/interface.json'), 'utf8')); }
      catch { /* First launch uses the local desktop language. */ }
      language = resolveLanguage(prefs.language || 'zh');
      return { theme: prefs.theme, language };
    };
    const prefs = await appearance();
    if (quitting) return splashLoad;
    nativeTheme.themeSource = resolveNativeThemeSource(prefs.theme);
    const palette = resolveDesktopThemePalette(prefs, nativeTheme.shouldUseDarkColors);
    let currentBg = palette.bg;
    const interfaceDir = path.join(home, 'data/user/settings');
    watchAppearance = () => { try {
      if (interfaceWatcher) return;
      interfaceWatcher = watch(interfaceDir, () => {
        if (themeDebounce) clearTimeout(themeDebounce);
        themeDebounce = setTimeout(async () => {
          if (quitting) return;
          const next = await appearance();
          if (quitting) return;
          const nextSrc = resolveNativeThemeSource(next.theme);
          if (nativeTheme.themeSource !== nextSrc) nativeTheme.themeSource = nextSrc;
          const nextPal = resolveDesktopThemePalette(next, nativeTheme.shouldUseDarkColors);
          currentBg = nextPal.bg;
          choices?.refresh();
          if (window && !window.isDestroyed()) window.setBackgroundColor(nextPal.bg);
        }, 150);
      });
      interfaceWatcher.on('error', () => {
        try { interfaceWatcher?.close(); } catch {}
        interfaceWatcher = undefined;
      });
    } catch { /* Settings folder may not exist on first launch */ } };
    watchAppearance();

    await splashLoad;
    if (quitting) return;
    const boundsFile = path.join(profile, 'window-bounds.json');
    const restoredBounds = await loadWindowBounds(boundsFile, screen.getAllDisplays());
    if (quitting) return;
    pendingMaximize = Boolean(restoredBounds.maximized);
    window = new BrowserWindow({
      title: 'Lucern',
      width: restoredBounds.width,
      height: restoredBounds.height,
      ...(Number.isFinite(restoredBounds.x) && Number.isFinite(restoredBounds.y)
        ? { x: restoredBounds.x, y: restoredBounds.y }
        : {}),
      minWidth: 900, minHeight: 620,
      show: false, skipTaskbar: true, opacity: 0,
      backgroundColor: palette.bg, icon, autoHideMenuBar: true,
      webPreferences: { backgroundThrottling: false, contextIsolation: true, nodeIntegration: false, sandbox: true, preload: fileURLToPath(new URL('./learning-browser-preload.cjs', import.meta.url)) },
    });
    setupHandoff.attachWebContents(window.webContents);
    pdfHandoff.attachWebContents(window.webContents);
    attachContextMenu(window.webContents, {
      Menu,
      clipboard,
      getWindow: () => window,
      getLanguage: () => language,
      isLocalLink: target => allowed(target),
      openInPopout: target => { void popoutManager?.openPopout(target); },
    });
    window.on('focus', () => {
      if (!window.isDestroyed() && !window.webContents.isDestroyed()) {
        window.webContents.send('desktop:window-focus');
      }
    });
    attachWindowBoundsPersistence(window, boundsFile, { shouldPersist: () => handoffDone });
    const desktopSession = session.defaultSession;
    const learningBrowserControl = attachLearningBrowser(window, () => window.webContents, {
      onWebContents: (wc) => attachContextMenu(wc, {
        Menu,
        clipboard,
        getWindow: () => window,
        getLanguage: () => language,
      }),
    });
    const pauseReasons = new Set();
    const onPowerChange = (reason, paused) => {
      if (quitting || !updatePowerPause(pauseReasons, reason, paused)) return;
      if (paused) {
        try { learningBrowserControl?.onPowerSuspend?.(); } catch {}
        sendAttachedPowerEvent('suspend');
      } else {
        try { learningBrowserControl?.onPowerResume?.(); } catch {}
        sendAttachedPowerEvent('resume');
      }
    };
    powerMonitor.on('suspend', () => onPowerChange('sleep', true));
    powerMonitor.on('lock-screen', () => onPowerChange('lock', true));
    powerMonitor.on('resume', () => onPowerChange('sleep', false));
    powerMonitor.on('unlock-screen', () => onPowerChange('lock', false));
    desktopSession.setPermissionCheckHandler((_contents, permission) => permission === 'clipboard-sanitized-write');
    desktopSession.setPermissionRequestHandler(async (contents, permission, callback, details) => {
      if (permission === 'clipboard-sanitized-write') return callback(true);
      const trustedTarget = contents === window.webContents || Boolean(popoutManager?.isPopoutWebContents(contents));
      if (permission !== 'media' || !trustedTarget || !allowed(details.requestingUrl || contents.getURL())) return callback(false);
      const parentWin = popoutManager?.getPopoutWindowForContents(contents) ?? window;
      const result = await dialog.showMessageBox(parentWin, {type:'question', message:label('mediaPrompt'),
        buttons:[label('deny'),label('allow')], defaultId:0, cancelId:0});
      callback(result.response === 1);
    });
    protectLearningLinks(window.webContents, { parent: window, icon, openOutside: openExternalHttps, isLocal: url =>
      allowed(url) || url === pathToFileURL(splash).href || [...allowedOrigins].some(origin => url.startsWith('blob:' + origin + '/')),
      onChildContents: (childContents, childWindow) => attachContextMenu(childContents, {
        Menu,
        clipboard,
        getWindow: () => childWindow ?? window,
        getLanguage: () => language,
      }),
    });
    popoutManager = createPopoutManager({
      BrowserWindow,
      screen,
      boundsFile: popoutBoundsFile,
      preloadPath: fileURLToPath(new URL('./learning-browser-preload.cjs', import.meta.url)),
      icon,
      getContentOrigin: () => getFrontendOrigin(),
      getMainWindow: () => window,
      getMainCurrentPath: () => {
        try {
          const cur = window?.webContents?.getURL?.();
          if (!cur) return '/chat';
          const u = new URL(cur);
          return `${u.pathname}${u.search}${u.hash}`;
        } catch {
          return '/chat';
        }
      },
      getBackgroundColor: () => currentBg,
      focusMainWindow: focusAttachedMainWindow,
      navigateMainWindow: navigateMainRoute,
      onAttachWebContents: (popContents, popWin) => {
        attachContextMenu(popContents, {
          Menu,
          clipboard,
          getWindow: () => popWin,
          getLanguage: () => language,
          isLocalLink: target => allowed(target),
          openInPopout: target => { void popoutManager?.openPopout(target); },
        });
        protectLearningLinks(popContents, {
          parent: popWin,
          icon,
          openOutside: openExternalHttps,
          isLocal: url => allowed(url) || [...allowedOrigins].some(origin => url.startsWith('blob:' + origin + '/')),
          onChildContents: (childContents, childWindow) => attachContextMenu(childContents, {
            Menu,
            clipboard,
            getWindow: () => childWindow ?? popWin,
            getLanguage: () => language,
          }),
        });
      },
    });
    captureManager = createCaptureManager({
      BrowserWindow,
      screen,
      desktopCapturer,
      clipboard,
      nativeImage,
      ipcMain,
      getLanguage: () => language,
      getTheme: () => (nativeTheme.shouldUseDarkColors ? 'dark' : 'light'),
      getRuntimeHome: () => home,
      getBackendOrigin: () => backendOrigin || getFrontendOrigin(),
      getFetchImpl: () => (desktopSession?.fetch ? desktopSession.fetch.bind(desktopSession) : globalThis.fetch),
      getTargetWebContents: () => (window && !window.isDestroyed() ? window.webContents : null),
      focusMainWindow: focusAttachedMainWindow,
      navigateMainWindow: navigateMainRoute,
      approveFile: filePath => workspaceFileGuard.approveFile(filePath),
      onError: error => { if (!quitting) void log(error?.message || String(error)); },
    });
    captureShortcut = createCaptureShortcutManager({
      globalShortcut,
      configFile: desktopOsConfigFile,
      onTrigger: () => { void captureManager?.startCapture(); },
      onConflict: detail => {
        if (window && !window.isDestroyed() && !window.webContents.isDestroyed()) {
          try { window.webContents.send('desktop:shortcut-conflict', detail); } catch {}
        }
      },
    });
    void captureShortcut.init().then(() => { choices?.refresh(); }).catch(() => {});
    trayQuickReview = createTrayQuickReviewPoller({
      getBackendOrigin: () => backendOrigin || getFrontendOrigin(),
      isBackendReady: () => Boolean(backendOrigin || getFrontendOrigin()) && handoffDone,
      isQuitting: () => quitting || exitAllowed,
      getFetchImpl: () => (desktopSession?.fetch ? desktopSession.fetch.bind(desktopSession) : globalThis.fetch),
      onUpdate: () => { choices?.refresh(); },
    });
    trayQuickReview.start();
    choices = attachCloseChoices(window, {
      icon,
      label,
      appearance,
      isQuitting: () => quitting || exitAllowed,
      onError: e => { if (!quitting) void log(e.message); },
      getLanguage: () => language,
      getQuickReviewState: () => trayQuickReview?.getState?.() ?? null,
      getCaptureShortcutLabel: () => captureShortcut?.status?.().displayLabel || '',
      onOpenQuickReview: route => { navigateMainRoute(route || '/learning/practice'); },
      onTriggerCapture: () => { void captureManager?.startCapture(); },
      onOpenPopout: () => { void popoutManager?.openPopout(); },
      onHideToTray: () => {
        if (quitting) return;
        hiddenToTrayAt = Date.now();
        clearTrayTrimTimer();
        trayTrimTimer = setTimeout(() => {
          trayTrimTimer = undefined;
          if (!quitting && hiddenToTrayAt > 0) trimAttachedRendererCache();
        }, 30_000);
        trayTrimTimer.unref?.();
        void trayQuickReview?.refreshNow?.();
        sendAttachedPowerEvent('tray_background');
      },
      onReopen: (metrics) => {
        if (quitting) return;
        const hiddenMs = metrics?.hiddenDurationMs ?? (hiddenToTrayAt > 0 ? Date.now() - hiddenToTrayAt : 0);
        hiddenToTrayAt = 0;
        clearTrayTrimTimer();
        if (hiddenMs > 30_000) trimAttachedRendererCache();
        sendAttachedPowerEvent('foreground');
      },
    });
    // Keep a stable native title across login, startup and learning pages.
    window.on('page-title-updated', event => event.preventDefault());
    if (!quitting) void boot();
  }).catch(error => {
    if (quitting) return;
    void log(error?.message ?? error);
    disposeOnQuit(() => dialog.showErrorBox('Lucern', redactText(error?.message ?? error)));
    app.quit();
  });
}
