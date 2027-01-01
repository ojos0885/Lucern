import {
  bootOutcome, finishUpgradeRecovery, prepareRuntimeTrial, spawnInstaller, updateOutcome, verifyHandoff,
} from './update-handoff.mjs';
import { isWindowsBrandSplashEnabled, startWindowsBrandSplash } from './win-brand-splash.mjs';
import { handoffDesktopPage, prepareDesktopPage, recoverFrontendPage, safeLoadDesktopURL } from './desktop-navigation.mjs';
import { startupMetrics } from './startup-metrics.mjs';
import { writeAtomicJSON as writeJSON } from './atomic-record.mjs';
import { createBackupHost, supervisorRequest } from './backup-host.mjs';
import { createForegroundRetry, createHostMetricsPoller, restoreBackendVault } from './shell-recovery.mjs';
import { clearUpdateCache, resetConnectionsOnResume, runPressureCleanup } from './response-cleanup.mjs';
import { exportDesktopDiagnostics } from './diagnostics-export.mjs';
import { createRedactingWriter, redactText, registerLogSecret } from './log-redactor.mjs';
import { createSetupHandoffBridge, registerLucernProtocolClient } from './deep-link-handoff.mjs';
import { privateDirectory, privateFile } from './private-paths.mjs';
import { DesktopVault, envelopeHelper, vaultIpcGate, withoutVaultEnv } from './vault-kek.mjs';
import { buildIsolatedPythonEnv } from './python-env.mjs';
import * as electron from 'electron';
const { app, clipboard, crashReporter, desktopCapturer, globalShortcut, nativeImage, safeStorage, BrowserWindow, WebContentsView, Menu, ipcMain, shell, dialog, session, nativeTheme, powerMonitor, screen } = electron;
import { execFile, fork, spawn } from 'node:child_process';
import { existsSync, readFileSync, unlinkSync, watch, writeFileSync } from 'node:fs';
import { lstat, mkdir, readFile, rm, appendFile } from 'node:fs/promises';
import path from 'node:path';
import { promisify } from 'node:util';
import { createHash } from 'node:crypto';
import { fileURLToPath, pathToFileURL } from 'node:url';
import {
  STAGING_RUNTIME_FILE,
  withRuntimeLease,
  bundleConfig,
  downloadRuntimeUpdateWithRange,
  installBundle,
  resolveBootSelection,
  stagingErrorCode,
  stageDeltaRuntimeUpdate,
  verifyRuntimeFiles,
  stageRuntimeUpdate,
  startupRuntime,
  verifyManifest,
} from './bundles.mjs';
import { RangeDownloadError } from './range-downloader.mjs';
import { afterDesktopContentPaint } from './content-ready.mjs';
import { openExternalHttps, protectLearningLinks } from './window-links.mjs';
import { attachContextMenu } from './context-menu.mjs';
import { resolveLanguage, startupProblem, translate } from './i18n.mjs';
import { WINDOWS, agentMarker, edition, resolveDesktopUserRoot, targetId } from './platform.mjs';
import {
  STORE_UPDATES_URI,
  isStorePackage,
  resolveUpdateCapabilities,
} from './store-channel.mjs';
import { abortable, assertRuntimeIdle, closeProbeAgent, killTree, waitForExit } from './processes.mjs';
import { attachCloseChoices, disposeOnQuit, flushStorageOnQuit } from './window-lifecycle.mjs';
import { DESKTOP_PALETTES, normalizePaletteId, resolveDesktopThemePalette } from './theme-palettes.mjs';
import { attachContentLayout } from './content-layout.mjs';
import { attachLearningBrowser } from './learning-browser.mjs';
import { createPathPickerHandlers } from './path-picker.mjs';
import { createSheetPdfExportHandler } from './sheet-pdf-export.mjs';
import { inspectClipboardKey, confirmClipboardKey } from './clipboard-key.mjs';
import { createSafeUpgradeBackup, recoverUpgradeBackup, snapshotIdentity, targetKey } from './backup-maintenance.mjs';
import { CrashLoopBreaker, isQuitSignalArgv, resolveQuitFlagAction } from './crash-breaker.mjs';
import { runDesktopDiskGc } from './disk-gc.mjs';
import { adjustViewZoom, createContentZoom, reloadViewSafely } from './view-zoom.mjs';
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

const learningEdition = process.platform === 'win32' && app.isPackaged && existsSync(path.join(process.resourcesPath, 'learning-edition.json'));
const storePackage = isStorePackage({
  platform: process.platform,
  isPackaged: app.isPackaged,
  resourcesPath: process.resourcesPath,
  windowsStore: Boolean(process.windowsStore),
  env: process.env,
  exists: existsSync,
});
const isolated = process.env.OPEN_DEEPTUTOR_ISOLATED === '1';
if (isolated && !process.env.OPEN_DEEPTUTOR_TEST_HOME) throw new Error('Isolated installation requires its own data directory');
app.setName('Lucern');
if (WINDOWS && !storePackage) {
  const baseId = learningEdition ? 'org.deeptutor.learning' : 'org.deeptutor.open-desktop';
  const suffix = isolated ? `.test.${createHash('sha256').update(path.resolve(process.env.OPEN_DEEPTUTOR_TEST_HOME).toLowerCase()).digest('hex').slice(0, 16)}` : '';
  app.setAppUserModelId(baseId + suffix);
}
const EDITION = edition();
const sourceDirectory = path.dirname(fileURLToPath(import.meta.url));
const shellURL = pathToFileURL(path.join(sourceDirectory, 'index.html')).href;
function buildShellURL(theme = ui.theme, lang = ui.language) {
  const url = new URL(shellURL);
  if (theme) url.searchParams.set('theme', theme);
  if (lang) url.searchParams.set('lang', lang);
  return url.href;
}
function isShellURL(targetUrl) {
  return targetUrl === shellURL || targetUrl.startsWith(`${shellURL}?`);
}
function isDirectoryWritable(dir) {
  if (!dir) return false;
  const probeFile = path.join(dir, `.lucern-write-probe-${process.pid}-${Date.now()}`);
  try {
    writeFileSync(probeFile, '', { flag: 'wx' });
    return true;
  } catch {
    return false;
  } finally {
    try { unlinkSync(probeFile); } catch {}
  }
}
// Runtimes are large and machine-specific, so Windows keeps them out of the roaming profile.
// Existing Open DeepTutor data directories are reused automatically so upgrades never orphan user data.
const appDataBase = WINDOWS ? process.env.LOCALAPPDATA ?? app.getPath('appData') : app.getPath('appData');
const portableDir = app.isPackaged ? path.dirname(app.getPath('exe')) : '';
const userRoot = resolveDesktopUserRoot(appDataBase, {
  testHome: process.env.OPEN_DEEPTUTOR_TEST_HOME || '',
  learningEdition,
  exists: existsSync,
  portableDir,
  isWritable: isDirectoryWritable,
});
app.setPath('userData', userRoot);
const disableHwAccelFile = path.join(userRoot, 'disable-hw-accel.json');
if (existsSync(disableHwAccelFile)) {
  app.disableHardwareAcceleration();
}
const execFileAsync = promisify(execFile);
const runtimeHome = path.join(userRoot, 'workspace');
const markStartup = startupMetrics(runtimeHome, 'bundled');
const logPath = path.join(userRoot, 'logs/runtime.log');
const activeFile = path.join(userRoot, 'active.json');
const zoomFile = path.join(userRoot, 'content-zoom.json');
let contentZoom;
let zoomWrite = Promise.resolve();
let restartReserved = false;
const stagingFile = path.join(userRoot, STAGING_RUNTIME_FILE);
const transactionFile = path.join(userRoot, 'upgrade.json');
// DeepTutor's own Settings page writes the interface language and theme here.
const interfaceFile = path.join(runtimeHome, 'data/user/settings/interface.json');
const activeProfileUiFile = path.join(runtimeHome, 'data/system/active_profile_ui.json');
const windowBoundsFile = path.join(userRoot, 'window-bounds.json');
const popoutBoundsFile = path.join(userRoot, 'popout-bounds.json');
const desktopOsConfigFile = path.join(userRoot, 'desktop-os-config.json');
const workspaceFileGuard = createWorkspaceFileGuard({
  allowedRoots: [runtimeHome, path.dirname(logPath)],
  getDynamicRoots: () => readRegisteredWorkspaceRoots(runtimeHome),
});
const seed = app.isPackaged ? path.join(process.resourcesPath, 'seed/runtime.json') : path.join(sourceDirectory, '../.local', targetId(), 'seed/runtime.json');
const publicKey = await readFile(path.join(sourceDirectory, '../assets/runtime-public.pem'), 'utf8');
// macOS draws the shell's own title bar under the traffic lights; Windows keeps its native frame and menu bar.
const HEADER_HEIGHT = WINDOWS ? 0 : 44;
const BACKGROUND = { light: DESKTOP_PALETTES.light.bg, dark: DESKTOP_PALETTES.dark.bg };
let window;
let shellReady;
const nativeShellReady = new Promise(resolve => { shellReady = resolve; });
let splashWindow;
let handoffDone = !WINDOWS;
let revealing = false;
let pendingMaximize = false;
let view;
let preparedPage;
let contentOrigin;
let worker;
let desktopVault;
let setupHandoff;
let pdfHandoff;
let popoutManager;
let captureManager;
let captureShortcut;
let trayQuickReview;
const appReadyPromise = app.whenReady();
let stoppingWorker;
let state = { phase: 'starting', step: 'opening' };
let ui = { language: 'zh', theme: 'light' };
let interfaceWatcher;
let interfaceTimer;
let busy = false;
let quitting = false;
let exitAllowed = false;
let closeChoices;
let active;
let lastLaunchOptions = {};
let learningBrowserControl;
const foregroundRetry = createForegroundRetry(boot);
let hostMetrics;
let hostMetricsTimer;
let diskGcTimer;
let trayTrimTimer;
let trayHiddenAt = 0;
let lastCoreCacheTrimAt = 0;
const CORE_CACHE_TRIM_COOLDOWN_MS = 30_000;
let layout = () => {};
const rendererBreaker = new CrashLoopBreaker({ windowMs: 120_000, maxFailures: 3, backoffsMs: [1000, 3000], fastExitMs: 0, maxConsecutiveFastExits: 0 });
const supervisorBreaker = new CrashLoopBreaker({ windowMs: 300_000, maxFailures: 3, backoffsMs: [2000, 5000], fastExitMs: 0, maxConsecutiveFastExits: 0 });
const gpuCrashTimestamps = [];

const t = (key, values) => translate(ui.language, key, values);

async function readJSON(file) {
  try { return JSON.parse(await readFile(file, 'utf8')); }
  catch (error) { if (error.code === 'ENOENT') return null; throw error; }
}

function coreVersion() {
  return active?.manifest.coreVersion ?? app.getVersion();
}

/** What the shell page shows, already in the user's language. */
function snapshot() {
  const copy = state.phase === 'error' ? startupProblem(ui.language, state) : {
    title: state.phase === 'stopped' ? t('stoppedTitle') : '',
    message: state.step ? t(state.step) : '',
    detail: '',
  };
  return {
    phase: state.phase, theme: ui.theme, language: ui.language,
    ...copy,
    tagline: t('tagline'), retry: t('retry'), logs: t('logs'),
    edition: `${EDITION.full} v${coreVersion()}`,
  };
}

function publish() {
  const data = snapshot();
  if (window && !window.isDestroyed()) window.webContents.send('desktop:status', data);
  if (splashWindow && !splashWindow.isDestroyed()) splashWindow.webContents.send('desktop:status', data);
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

async function revealMainWindow(check = () => {}) {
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
        if (quitting || !window || window.isDestroyed()) return;
        layout();
        await waitForSettledFrame(view?.webContents ?? window.webContents, 60);
        if (quitting || !window || window.isDestroyed()) return;
      }
      check();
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

function status(next) {
  foregroundRetry.record(next.phase);
  state = { ...state, ...next };
  publish();
  if (next.phase && next.phase !== 'ready' && !(preparedPage && next.phase === 'starting' && next.step === 'openingSpace')) hideContent();
}

function resolveInterfaceState(saved = {}) {
  const themeSource = resolveNativeThemeSource(saved?.theme);
  const dark = themeSource === 'dark' || (themeSource === 'system' && nativeTheme.shouldUseDarkColors);
  const palette = resolveDesktopThemePalette(saved, dark);
  return {
    language: resolveLanguage(saved?.language || 'zh'),
    theme: palette.mode === 'dark' ? 'dark' : 'light',
    bg: palette.bg,
    themeSource,
  };
}

function readInterfaceSync() {
  for (const file of [activeProfileUiFile, interfaceFile]) {
    try {
      const parsed = JSON.parse(readFileSync(file, 'utf8'));
      if (parsed && typeof parsed === 'object') return resolveInterfaceState(parsed);
    } catch {}
  }
  return resolveInterfaceState({});
}

async function readInterface() {
  for (const file of [activeProfileUiFile, interfaceFile]) {
    try {
      const saved = await readJSON(file);
      if (saved && typeof saved === 'object') return resolveInterfaceState(saved);
    } catch { if (file === interfaceFile) return ui; } // A half-written or hand-edited file keeps the current choice.
  }
  return resolveInterfaceState({});
}

async function refreshInterface() {
  const next = await readInterface();
  if (next.themeSource && nativeTheme.themeSource !== next.themeSource) {
    nativeTheme.themeSource = next.themeSource;
  }
  if (next.language === ui.language && next.theme === ui.theme && next.bg === ui.bg) return;
  ui = next;
  buildMenu();
  closeChoices?.refresh();
  const bg = ui.bg || BACKGROUND[ui.theme];
  window?.setBackgroundColor(bg);
  view?.setBackgroundColor?.(bg);
  publish();
}

function watchInterface() {
  if (interfaceWatcher) return;
  try {
    // Settings are replaced atomically, so watch the folder rather than the file.
    interfaceWatcher = watch(path.dirname(interfaceFile), () => {
      clearTimeout(interfaceTimer);
      interfaceTimer = setTimeout(() => void refreshInterface(), 150);
    });
    interfaceWatcher.on('error', () => { interfaceWatcher?.close(); interfaceWatcher = undefined; });
  } catch { /* The folder appears after the core's first init; boot() tries again. */ }
}

let contentGeneration = 0;
function hideContent() {
  contentGeneration++;
  preparedPage?.release(false);
  preparedPage = undefined;
  if (!view) return;
  if (window && !window.isDestroyed()) window.contentView.removeChildView(view);
  // Electron clears webContents after its native child has closed. A
  // destroyed parent, conversely, may still leave a live child to close.
  const contents = view.webContents;
  if (contents && !contents.isDestroyed()) contents.close();
  view = undefined;
}

// Windows uses a native title bar by default. Pass the actual constructor
// choice to every content view, including replacements after navigation.
const mainTitleBar = WINDOWS && process.env.LUCERN_TITLE_BAR_OVERLAY === '1'
  ? { titleBarStyle: 'hidden', titleBarOverlay: { height: 44 } }
  : {};
const hasTitleBarOverlay = Boolean(mainTitleBar.titleBarOverlay);

function navigateMainRoute(routePath) {
  if (typeof routePath !== 'string' || !routePath.startsWith('/') || routePath.startsWith('//')) return false;
  const content = view?.webContents;
  if (!content || content.isDestroyed?.() || !contentOrigin) return false;
  try {
    const targetUrl = new URL(routePath, contentOrigin).href;
    content.send('desktop:navigate-route', routePath);
    const currentUrl = content.getURL?.() || '';
    if (currentUrl !== targetUrl) {
      let samePathQueryChange = false;
      try {
        const cur = new URL(currentUrl);
        const tgt = new URL(targetUrl);
        samePathQueryChange = cur.origin === tgt.origin && cur.pathname === tgt.pathname && (cur.search !== tgt.search || cur.hash !== tgt.hash);
      } catch {}
      if (samePathQueryChange) {
        void content.loadURL(targetUrl).catch(() => {});
      } else {
        void safeLoadDesktopURL(content, targetUrl).catch(() => {});
      }
    }
    return true;
  } catch {
    return false;
  }
}

function retryOnForeground() {
  void foregroundRetry.reopen({ phase: state.phase, busy, quitting, restartReserved });
}

function focusMainShellWindow() {
  retryOnForeground();
  if (!handoffDone && splashWindow && !splashWindow.isDestroyed()) {
    splashWindow.show();
    splashWindow.focus();
    return;
  }
  if (closeChoices) closeChoices.reopen();
  else if (window && !window.isDestroyed()) {
    if (window.isMinimized?.()) window.restore();
    window.show();
    window.focus();
  }
}

function createContent(url) {
  hideContent();
  const origin = new URL(url).origin;
  contentOrigin = origin;
  view = new WebContentsView({ webPreferences: {
    contextIsolation: true, sandbox: true, nodeIntegration: false, webSecurity: true,
    partition: 'persist:deeptutor', backgroundThrottling: false,
    preload: path.join(sourceDirectory,'learning-browser-preload.cjs'),
    additionalArguments: [`--lucern-window=${process.platform}:${hasTitleBarOverlay}`],
  } });
  // Match theme canvas and keep unpainted WebContentsView hidden over the native
  // splash until first usable app frame is painted (prevents white flash).
  view.setBackgroundColor?.(BACKGROUND[ui.theme]);
  // The separate Windows splash covers the window while the compositor paints this view.
  view.setVisible?.(Boolean(splashWindow && !handoffDone));
  const content = view.webContents;
  if (WINDOWS) contentZoom?.attach(content);
  attachContextMenu(content, {
    Menu,
    clipboard,
    getWindow: () => window,
    getLanguage: () => ui.language,
    isLocalLink: target => Boolean(contentOrigin && (target.startsWith(contentOrigin + '/') || target === contentOrigin)),
    openInPopout: target => { void popoutManager?.openPopout(target); },
  });
  setupHandoff?.attachWebContents(content);
  pdfHandoff?.attachWebContents(content);
  content.on('will-navigate', (event, targetUrl) => {
    if (targetUrl === shellURL || targetUrl.startsWith('file://')) {
      event.preventDefault();
    }
  });
  protectLearningLinks(content, {
    parent: window, icon: WINDOWS ? path.join(sourceDirectory, '../assets/icon.ico') : undefined,
    isLocal: target => target.startsWith(origin + '/') || target.startsWith('blob:' + origin + '/'),
    openOutside: openExternalHttps,
    onChildContents: (childContents, childWindow) => attachContextMenu(childContents, {
      Menu,
      clipboard,
      getWindow: () => childWindow ?? window,
      getLanguage: () => ui.language,
    }),
  });
  const rendererOwner = worker;
  content.on('render-process-gone', (_event, details) => {
    if (view?.webContents !== content || rendererOwner !== worker || quitting) return;
    const reason = details?.reason ?? 'crashed';
    void logStartupFailure(new Error(`Main renderer gone (${reason})`));
    let previous;
    try { previous = content.getURL(); } catch { /* Already destroyed. */ }
    const lastUrl = previous || state.entryURL || state.url;
    if (reason === 'oom') {
      void runPressureCleanup(() => session.fromPartition('persist:deeptutor').clearCache());
      void runPressureCleanup(() => learningBrowserControl?.handleMemoryCritical?.());
      if (worker?.connected) void supervisorRequest(worker, 'memory-pressure', { level: 'CRITICAL' }).catch(() => {});
    }
    const decision = rendererBreaker.recordFailure();
    if (decision.allowRestart && lastUrl && !quitting) {
      setTimeout(() => {
        if (!quitting && worker === rendererOwner && worker?.connected && view?.webContents === content) void openContent(lastUrl).catch(() => status({ phase: 'error', step: null, message: t('pageGone') }));
      }, decision.delayMs);
      return;
    }
    status({ phase: 'error', step: null, message: `${t('pageGone')} (${reason})` });
  });
  window.contentView.addChildView(view);
  layout();
  // Give the child a compositor surface as soon as it is attached. On Windows
  // a renderer can fully hydrate without presenting frames in an unshown parent,
  // so keep the window invisible (opacity 0 + skipTaskbar + click-through) until handoff.
  if (splashWindow && !handoffDone && !window.isVisible()) {
    window.setOpacity?.(0);
    window.setSkipTaskbar?.(true);
    window.setIgnoreMouseEvents?.(true);
    window.showInactive();
    splashWindow.moveTop();
  }
  return content;
}

async function openContent(url, runtimeId = worker?.runtimeId, signal) {
  signal?.throwIfAborted();
  const owner = worker;
  const shellWindow = window;
  const launch = launchGeneration;
  const preload = preparedPage?.owner === owner && preparedPage?.url === url ? preparedPage : undefined;
  const content = preload ? view.webContents : createContent(url);
  const generation = ++contentGeneration;
  const current = () => !signal?.aborted && launch === launchGeneration && generation === contentGeneration &&
    !launchController?.signal.aborted && owner === worker && owner?.connected &&
    owner.runtimeId === runtimeId && window === shellWindow && !window?.isDestroyed() &&
    view?.webContents === content && !content.isDestroyed() && !quitting;
  const check = () => { if (!current()) throw new Error('Desktop handoff superseded'); };
  preload?.release(true);
  preparedPage = undefined;
  try {
    await abortable(handoffDesktopPage({
      preload, runtimeId, current,
      navigate: options => safeLoadDesktopURL(content, url, options),
      paint: () => {
        // Electron WebContentsView keeps innerWidth/innerHeight at 0 and parks
        // requestAnimationFrame while setVisible(false); reveal after navigation
        // so first-paint verification runs on a live composited frame during
        // hot-switch updates, rollbacks, retries, restores, and non-splash boots.
        if (view?.webContents === content) view.setVisible?.(true);
        layout();
        return afterDesktopContentPaint(content, 24000);
      },
      health: () => supervisorRequest(owner, 'runtime-health', {}, signal),
      mount: async assertCurrent => {
        view.setVisible?.(true);
        layout();
        await revealMainWindow(assertCurrent);
        assertCurrent();
        content.setBackgroundThrottling?.(true);
        window.webContents.setBackgroundThrottling?.(true);
      },
    }), signal);
    check();
    if (WINDOWS && !content.isDestroyed()) {
      void content.setVisualZoomLevelLimits?.(1, 1)?.catch?.(() => {});
    }
    owner.send({ type: 'content-ready' });
    void markStartup('paint').catch(() => {});
    return check;
  } catch (error) {
    if (generation === contentGeneration && owner === worker && window === shellWindow && !quitting) {
      status({ phase: 'error', step: null, message: redactText(error.message) });
      await revealMainWindow();
      await logStartupFailure(error);
    }
    throw error;
  }
}

async function commitRuntime(ready, installed, transaction, saveActive = true) {
  const runtimeId = installed.manifest.runtimeId;
  if (transaction && transaction.candidate.runtimeId !== runtimeId) throw new Error('Runtime candidate changed');
  const check = await openContent(ready.entryURL ?? ready.url, runtimeId);
  check();
  if (saveActive) await writeJSON(activeFile, installed.manifest, check);
  if (transaction) await writeJSON(transactionFile, { ...transaction, phase: 'complete' }, check);
  void trayQuickReview?.refreshNow?.();
  if (pdfHandoff?.peekPendingPdf?.() && view?.webContents) {
    void pdfHandoff.flushToTarget(view.webContents);
  }
  const shortcutState = captureShortcut?.status?.();
  if (shortcutState?.conflict && shortcutState.conflictDetail && view?.webContents && !view.webContents.isDestroyed?.()) {
    try { view.webContents.send('desktop:shortcut-conflict', shortcutState.conflictDetail); } catch {}
  }
}

function trustedShell(event) {
  const fromMain = event.sender === window?.webContents && event.senderFrame === window.webContents.mainFrame;
  const fromSplash = event.sender === splashWindow?.webContents && event.senderFrame === splashWindow.webContents.mainFrame;
  if ((!fromMain && !fromSplash) || !isShellURL(event.senderFrame.url)) throw new Error('Untrusted desktop IPC caller');
}

let launchGeneration = 0;
let launchController;
function cancelLaunchPage() {
  launchController?.abort();
  launchController = undefined;
  if (preparedPage) hideContent();
}
let unconfirmedStop = false;
async function stopWorker({ requireRelease = false } = {}) {
  if (stoppingWorker) await stoppingWorker;
  launchGeneration++;
  try { cancelLaunchPage(); }
  catch (error) {
    // Quit destroys the host window first. A dead preview must not skip
    // supervisor shutdown, but a restart or restore still needs clean detach.
    if (!quitting || requireRelease) throw error;
  }
  const previous = worker;
  worker = undefined;
  hostMetrics?.cancel();
  if (previous) unconfirmedStop = true;
  if (previous && previous.exitCode === null && previous.signalCode === null) {
    stoppingWorker = (async () => {
      let stopped = false;
      const acknowledge = message => { if (message.type === 'services-stopped') stopped = true; };
      previous.on('message', acknowledge);
      const { promise: exited, resolve: onExit } = Promise.withResolvers();
      previous.once('exit', onExit);
      const disconnectOnFailure = error => {
        // The supervisor also drains on parent disconnect. Losing IPC is
        // never an acknowledgement that recovery files can be released.
        if (error && previous.connected && previous.exitCode === null && previous.signalCode === null) {
          try { previous.disconnect(); } catch { /* Retain the bounded exit wait. */ }
        }
      };
      try {
        const waiting = waitForExit(exited, previous.connected ? 39000 : 1);
        if (previous.connected) {
          try { previous.send({ type: 'stop' }, disconnectOnFailure); }
          catch (error) { disconnectOnFailure(error); }
        }
        try { await waiting; }
        catch {
          if (WINDOWS) killTree(previous);
          else previous.kill('SIGTERM');
          await waitForExit(exited);
        }
        unconfirmedStop = !stopped || previous.exitCode !== 0;
      } finally {
        previous.removeListener('exit', onExit);
        previous.removeListener('message', acknowledge);
      }
    })().finally(() => { stoppingWorker = undefined; });
    await stoppingWorker;
  }
  if (requireRelease && unconfirmedStop) throw new Error('Service shutdown could not be confirmed. Recovery files retained.');
}

async function checkRecoveredPage(owner, generation) {
  if (!Number.isSafeInteger(generation) || generation <= (owner.pageGeneration ?? 0)) return;
  owner.pageGeneration = generation;
  const content = view?.webContents;
  const current = () => owner === worker && owner.connected && owner.pageGeneration === generation &&
    content === view?.webContents && !quitting && !busy && state.phase === 'ready';
  if (!current()) return;
  if (!window?.isVisible()) {
    window?.once('show', () => {
      if (!current()) return;
      owner.pageGeneration--;
      void checkRecoveredPage(owner, generation).catch(logStartupFailure);
    });
    return;
  }
  await recoverFrontendPage({
    content, current, origin: state.url, entry: state.entryURL ?? state.url,
    inspect: afterDesktopContentPaint, navigate: openContent,
  });
}

const useWin32BrandSplash = isWindowsBrandSplashEnabled();
let brandFinished = !useWin32BrandSplash;
let closeBrand;
function finishBrandSplash() {
  brandFinished = true;
  closeBrand?.();
  closeBrand = undefined;
}
if (useWin32BrandSplash) app.once('will-quit', finishBrandSplash);

function runtimeBundleConfig(installed) {
  return bundleConfig(installed.destination, runtimeHome, installed.manifest.runtimeId, {
    nodeRuntime: installed.manifest.nodeRuntime,
    electronExecPath: process.execPath,
  });
}

async function launchRuntime(installed, launchOptions = {}, signal) {
  signal?.throwIfAborted();
  const generation = ++launchGeneration;
  cancelLaunchPage();
  const controller = new AbortController();
  launchController = controller;
  // Follow the supervisor's readiness deadlines, including slow Windows first runs.
  const pageSignal = signal ? AbortSignal.any([controller.signal, signal]) : controller.signal;
  const check = () => {
    signal?.throwIfAborted();
    if (generation !== launchGeneration || quitting) throw new Error('Desktop launch superseded');
  };
  lastLaunchOptions = { ...(launchOptions || {}), ...(storePackage ? { storeManaged: true } : {}) };
  const config = runtimeBundleConfig(installed);
  await abortable(appReadyPromise, signal);
  check();
  const vaultFile = path.join(userRoot, 'vault', 'kek.json');
  const helper = envelopeHelper(config, vaultFile);
  if (!desktopVault) desktopVault = new DesktopVault({ file: vaultFile, safeStorage, helper });
  else desktopVault.helper = helper;
  await abortable(desktopVault.perform(() => {
    check();
    return desktopVault.resolveDesktopVault();
  }), signal);
  check();
  if (WINDOWS && useWin32BrandSplash && !brandFinished) void app.whenReady().then(() => {
    if (generation !== launchGeneration || signal?.aborted || quitting || handoffDone || brandFinished || closeBrand) return;
    closeBrand = startWindowsBrandSplash(config.pythonPath, path.join(sourceDirectory, '../assets/icon.ico'), () => {
      if (!brandFinished) void markStartup('splash', 'win32-brand').catch(() => {});
    });
  });
  check();
  const child = fork(path.join(sourceDirectory, 'supervisor.mjs'), [], {
    execPath: config.nodePath, stdio: ['ignore', 'ignore', 'pipe', 'ipc'],
    env: {
      ...withoutVaultEnv(process.env),
      ELECTRON_RUN_AS_NODE: config.nodeRunAsNode ? '1' : '',
      DEEPTUTOR_ELECTRON_PID: String(process.pid),
    },
  });
  child.runtimeId = installed.manifest.runtimeId;
  worker = child;
  state = { ...state, loggingDegraded: false };
  supervisorBreaker.markStarted();
  const stderr = createRedactingWriter(line => process.stderr.write(line));
  child.stderr.on('data', chunk => stderr.write(chunk));
  child.stderr.once('end', () => stderr.flush());
  child.stderr.once('close', () => stderr.flush());
  return abortable(new Promise((resolve, reject) => {
    let ready = false;
    child.on('message', next => {
      if (generation !== launchGeneration || signal?.aborted || worker !== child || quitting) return;
      if (next.type === 'maintenance-result' || next.type === 'services-stopped') return;
      if (next.type === 'log-degraded') {
        console.warn(next.message);
        state = { ...state, loggingDegraded: true };
        return;
      }
      if (next.type === 'backend-recovered') {
        const current = () => worker === child && generation === launchGeneration &&
          !signal?.aborted && !quitting && ready && state.phase === 'ready';
        void restoreBackendVault(child, next.generation, desktopVault, current, signal)
          .catch(() => {
            if (current()) void logStartupFailure(new Error('Desktop vault handoff failed after backend recovery.'));
          });
        return;
      }
      if (next.type === 'frontend-recovered') {
        void checkRecoveredPage(child, next.generation).catch(logStartupFailure);
        return;
      }
      if (next.step === 'preparingUi' && next.url && next.backendURL && config.mode === 'bundled' && !handoffDone) {
        void nativeShellReady.then(() => {
          if (pageSignal.aborted || generation !== launchGeneration || worker !== child || quitting || preparedPage || state.phase !== 'starting') return;
          const entry = next.entryURL ?? next.url;
          const content = createContent(entry);
          const page = prepareDesktopPage(content, entry, next.backendURL, ipcMain, pageSignal);
          preparedPage = { ...page, owner: child, url: entry };
        }).catch(() => {});
      }
      if (next.type === 'backend-ready') { void markStartup('backend').catch(() => {}); return; }
      status(next);
      if (next.phase === 'ready' && !ready) { ready = true; resolve(next); }
      if (next.phase === 'error' && !ready) reject(new Error(next.message));
    });
    child.once('error', error => { controller.abort(); reject(error); });
    child.once('exit', code => {
      controller.abort();
      if (generation !== launchGeneration || signal?.aborted || worker !== child || quitting) return;
      unconfirmedStop = true;
      if (!ready) {
        status({ phase: 'error', step: null, message: t('workerExited', { code }) });
        reject(new Error(state.message));
        return;
      }
      const decision = supervisorBreaker.recordFailure();
      if (decision.allowRestart && active && !busy) {
        status({ phase: 'starting', step: 'starting' });
        setTimeout(() => {
          if (!quitting && !busy && active && worker === child) {
            void launchRuntime(active, { ...lastLaunchOptions, preflightDone: false })
              .then(nextReady => openContent(nextReady.entryURL ?? nextReady.url))
              .catch(err => status({ phase: 'error', step: null, message: redactText(err.message) }));
          }
        }, decision.delayMs);
        return;
      }
      status({ phase: 'error', step: null, message: t('workerExited', { code }) });
    });
    const frame = desktopVault.bootstrap();
    registerLogSecret(frame.kek_b64);
    child.send({
      type: 'start',
      config,
      logPath,
      vaultBootstrap: { file: vaultFile, frame },
      launchOptions: lastLaunchOptions,
      cachePath: path.join(userRoot, 'cache', installed.manifest.runtimeId),
    }, error => {
      delete frame.kek_b64;
      if (error) reject(new Error('Could not start the desktop service.'));
    });
  }), signal).catch(error => {
    controller.abort();
    throw error;
  });
}

async function requireIdle(installed) {
  if (unconfirmedStop || worker) throw new Error('Desktop services have not stopped');
  const config = runtimeBundleConfig(installed);
  await assertRuntimeIdle(config.pythonPath, runtimeHome);
}

async function recoverInterruptedUpgrade() {
  const transaction = await readJSON(transactionFile);
  if (!transaction || transaction.phase !== 'testing') return;
  status({ phase: 'starting', step: 'recovering' });
  if (transaction.backup || transaction.kind || transaction.snapshotId || transaction.manifestSha256 ||
      transaction.formatVersion !== undefined) {
    const candidate = verifyManifest(transaction.candidate, publicKey);
    let recovery = active;
    if (!recovery) {
      const bundled = path.join(process.resourcesPath, 'runtime');
      if (app.isPackaged && existsSync(bundled)) recovery = { manifest: candidate, destination: bundled };
      else recovery = await installBundle(path.join(userRoot, 'runtimes', candidate.runtimeId, 'installed.json'),
        userRoot, publicKey, undefined, candidate);
    }
    await recoverUpgradeBackup({
      transaction, runtimeHome, userRoot,
      beforeExchange: async identity => {
        await requireIdle(recovery);
        // Bind verified older transactions before any live file is changed.
        Object.assign(transaction, identity);
        await writeJSON(transactionFile, transaction);
      },
    });
  }
  await finishUpgradeRecovery(transaction, { transactionFile, activeFile, stagingFile, writeJSON });
}

async function logStartupFailure(error) {
  // Bundle extraction can fail before the supervisor creates the runtime log.
  const detail = redactText(error?.stack ?? error);
  console.error(detail);
  try {
    await privateDirectory(path.dirname(logPath));
    await privateFile(logPath, { create: true });
    await appendFile(logPath, `\nDesktop startup failed: ${detail}\n`);
  } catch (logError) { console.error(redactText(logError?.stack ?? logError)); }
}

async function startupManifest(saved, transaction) {
  const bundled = saved ? await readJSON(seed).catch(error => { console.error(redactText(error?.stack ?? error)); return null; }) : null;
  const { current, upgrade, seedError, replaceUntrusted } = startupRuntime({
    saved, seed: bundled, transaction, publicKey,
  });
  if (!current) return { manifestFile: seed, selected: bundled, replaceUntrusted };
  if (seedError) console.error(redactText(seedError?.stack ?? seedError));
  const installed = path.join(userRoot, 'runtimes', current.runtimeId, 'installed.json');
  return upgrade ? { manifestFile: seed, selected: bundled, previous: current, installed } : { manifestFile: installed, selected: current };
}

function backupForUpgrade(installed) {
  const { runtimeId } = installed.manifest;
  const { pythonPath, sourcePath } = runtimeBundleConfig(installed);
  return createSafeUpgradeBackup({ runtimeHome, userRoot, runtimeId, pythonPath, sourcePath });
}

// Include cold interpreter startup, file scanning and possible SQLite repair.
const SQLITE_PREFLIGHT_TIMEOUT_MS = 120_000;

class StartupDataCheckError extends Error {}

async function runStartupSqlitePreflight(installed) {
  const { pythonPath, sourcePath } = runtimeBundleConfig(installed);
  try {
    const { stdout } = await execFileAsync(
      pythonPath,
      ['-X', 'utf8', '-m', 'deeptutor.services.diagnostics.sqlite_preflight', '--home', runtimeHome, '--user-root', userRoot, '--json'],
      {
        timeout: SQLITE_PREFLIGHT_TIMEOUT_MS,
        windowsHide: true,
        maxBuffer: 4 * 1024 * 1024,
        env: buildIsolatedPythonEnv(process.env, { PYTHONPATH: sourcePath }),
      },
    );
    const { validatePreflightReport } = await import('./runtime.mjs');
    return validatePreflightReport(JSON.parse(stdout));
  } catch (error) {
    // Never log child arguments, database paths, report bodies or stderr.
    const reason = error?.killed ? 'timeout' : error instanceof SyntaxError ? 'invalid JSON'
      : Number.isInteger(error?.code) ? 'process exit ' + error.code : 'incomplete';
    throw new StartupDataCheckError('SQLite preflight failed (' + reason + '). Please retry startup.', { cause: error });
  }
}

async function resolveSafeModePreflight(installed, report) {
  const launchOptions = {
    readonlySchema: Boolean(report.readonly_schema),
    cloudSyncPaths: Array.isArray(report.cloud_sync_paths) ? report.cloud_sync_paths : [],
  };
  if (report.safe_mode_required && Array.isArray(report.incidents) && report.incidents.length > 0) {
    await appReadyPromise;
    const { pythonPath, sourcePath } = runtimeBundleConfig(installed);
    for (const incident of report.incidents) {
      if (quitting) return null;
      const bestTier = incident.tier1?.ok ? incident.tier1 : (incident.tier2?.ok ? incident.tier2 : null);
      const zh = ui.language === 'zh';
      const detail = zh
        ? `检测到核心数据库异常并已完整隔离至 .quarantine/。\n原文件：${path.basename(incident.original_path)}\n${bestTier ? `已自动抢救 ${bestTier.total_rows ?? 0} 条记录并通过完整性校验。` : '建议从快照恢复或以空库启动（原件保留在隔离目录）。'}`
        : `A core database issue was detected and safely quarantined in .quarantine/.\nDatabase: ${path.basename(incident.original_path)}\n${bestTier ? `Recovered ${bestTier.total_rows ?? 0} verified rows.` : 'Choose to start fresh while preserving quarantined originals.'}`;
      const buttons = bestTier
        ? (zh ? ['应用抢救库（推荐）', '保留隔离原件并空库启动', '退出'] : ['Apply Recovered DB (Recommended)', 'Start Empty (Keep Quarantine)', 'Quit'])
        : (zh ? ['保留隔离原件并空库启动', '退出'] : ['Start Empty (Keep Quarantine)', 'Quit']);
      const choice = await dialog.showMessageBox(window, {
        type: 'warning',
        title: zh ? 'Lucern 安全模式修复' : 'Lucern Safe Mode Recovery',
        message: zh ? '核心数据库启动自愈' : 'Core Database Startup Recovery',
        detail,
        buttons,
        defaultId: 0,
        cancelId: buttons.length - 1,
      });
      // An outstanding dialog may resolve as the window is destroyed.
      // Leave the pending marker and recovery decision for the next launch.
      if (quitting) return null;
      const incidentDir = path.dirname(incident.quarantined_path);
      if (targetKey(path.dirname(incidentDir)) !== targetKey(path.join(runtimeHome, 'data', '.quarantine'))) {
        throw new Error('Invalid SQLite recovery location.');
      }
      if (bestTier && choice.response === 0) {
        const { stdout } = await execFileAsync(
          pythonPath,
          ['-X', 'utf8', '-m', 'deeptutor.services.diagnostics.sqlite_preflight', '--home', runtimeHome, '--apply-recovery', incidentDir, bestTier.path],
          { timeout: SQLITE_PREFLIGHT_TIMEOUT_MS, windowsHide: true, env: buildIsolatedPythonEnv(process.env, { PYTHONPATH: sourcePath }) },
        );
        const result = JSON.parse(stdout);
        if (result.applied !== true || targetKey(result.original_path) !== targetKey(incident.original_path)) {
          throw new Error('SQLite recovery was not confirmed.');
        }
      } else if (choice.response === buttons.length - 2) {
        await rm(path.join(incidentDir, 'pending'));
      } else {
        exitAllowed = true;
        app.quit();
        return null;
      }
    }
  }
  if (report.cloud_sync_detected && report.cloud_sync_paths?.length) {
    await appReadyPromise;
    if (quitting) return null;
    const zh = ui.language === 'zh';
    await dialog.showMessageBox(window, {
      type: 'warning',
      title: zh ? '检测到云盘同步目录' : 'Cloud-Synced Folder Detected',
      message: zh
        ? 'Lucern 数据位于云盘同步目录中，已自动降级为非 WAL 安全模式'
        : 'Lucern data is inside a cloud-synced folder (switched to safe non-WAL mode)',
      detail: zh
        ? '为防止 OneDrive/iCloud/Dropbox 撕裂数据库，已离线切换至 DELETE + FULL 模式。建议尽快将数据迁出至本地目录，并改用内置 WebDAV / 增量同步。'
        : 'Databases were switched offline to DELETE + synchronous=FULL to reduce WAL tearing. Move your workspace to a local folder and use built-in WebDAV/incremental sync instead.',
      buttons: [zh ? '我知道了，安全模式继续' : 'Continue in Safe Mode'],
    });
  }
  return quitting ? null : { ...launchOptions, preflightResolved: true };
}

let restoredReady;
const desktopBackup = createBackupHost({
  vaultStatus: () => desktopVault?.status(),
  vaultKid: () => desktopVault?.perform(() => desktopVault.publicKid()),
  home:runtimeHome, profileDir:userRoot, dialog, getWindow:() => window, language:() => ui.language,
  config:() => runtimeBundleConfig(active),
  rpc:(op, body, signal) => supervisorRequest(worker, op, body, signal),
  assertIdle: () => requireIdle(active),
  async detach() {
    if (view?.webContents) await view.webContents.session.flushStorageData();
    hideContent();
    clearTimeout(interfaceTimer);
    interfaceWatcher?.close();
    interfaceWatcher = undefined;
    await session.defaultSession.flushStorageData();
  },
  async stop() {
    restoredReady = undefined;
    await stopWorker({ requireRelease: true });
  },
  async start(signal) {
    const ready = await launchRuntime(active, {}, signal);
    signal?.throwIfAborted();
    restoredReady = { ready, owner: worker };
  },
  async attach(signal) {
    signal?.throwIfAborted();
    const { ready, owner } = restoredReady;
    watchInterface();
    await abortable(refreshInterface(), signal);
    signal?.throwIfAborted();
    if (owner !== worker) throw new Error('Restored service was replaced');
    await openContent(ready.entryURL ?? ready.url, active.manifest.runtimeId, signal);
  },
});

const TRUSTED_UPDATE_DOWNLOAD_HOSTS = Object.freeze([
  'github.com',
  'github-releases.githubusercontent.com',
  'objects.githubusercontent.com',
  'release-assets.githubusercontent.com',
  'releases.lucern.cc',
]);
const SAFE_UPDATE_FILENAME_RE = /^[a-zA-Z0-9][a-zA-Z0-9.+_-]{0,160}$/;

function resolveTrustedUpdateDownloadPath(rawPath) {
  if (typeof rawPath !== 'string' || !rawPath.trim()) {
    throw new Error('Missing update artifact path.');
  }
  const downloadsDir = path.resolve(runtimeHome, 'data', 'user', 'update', 'downloads');
  const resolved = path.resolve(rawPath);
  const rel = path.relative(downloadsDir, resolved);
  if (!rel || rel.startsWith('..') || path.isAbsolute(rel) || rel.includes(path.sep)) {
    throw new Error('Update artifact must reside inside the verified update downloads folder.');
  }
  return resolved;
}

async function boot(confirmedManifest) {
  if (busy || quitting || (restartReserved && !confirmedManifest)) return;
  busy = true;
  let transaction;
  let trialStarted = false;
  let promotedFromStaging = false;
  let autoRollbackBoot = false;
  try {
    status({ phase: 'starting', step: 'starting' });
    await stopWorker();
    await recoverInterruptedUpgrade();
    const saved = await readJSON(activeFile);
    const staged = confirmedManifest ?? await readJSON(stagingFile).catch(() => null);
    const previousTransaction = await readJSON(transactionFile);
    const preExpandedRuntime = app.isPackaged && existsSync(path.join(process.resourcesPath, 'runtime', 'BUILD_INFO.json'));
    let builtIn = null;
    if (learningEdition) {
      builtIn = verifyManifest(await readJSON(path.join(process.resourcesPath, 'learning-edition.json')), publicKey);
    } else if (preExpandedRuntime) {
      const seedManifest = await readJSON(seed).catch(error => {
        console.error(redactText(error?.stack ?? error));
        return null;
      });
      if (seedManifest) {
        try {
          builtIn = verifyManifest(seedManifest, publicKey);
        } catch (error) {
          console.error(redactText(error?.stack ?? error));
        }
      }
    }
    const selection = resolveBootSelection({
      builtIn,
      saved,
      staged,
      transaction: previousTransaction,
      shellVersion: app.getVersion(),
      publicKey,
    });
    let needsBackup = false;
    let rollbackManifest = null;
    const loadInstalledOrFallback = async (manifest, fallbackManifest) => {
      const installedManifestFile = path.join(userRoot, 'runtimes', manifest.runtimeId, 'installed.json');
      try {
        return await installBundle(installedManifestFile, userRoot, publicKey, step => status({ step }), manifest);
      } catch (error) {
        await logStartupFailure(error);
        if (builtIn && (!fallbackManifest || fallbackManifest.runtimeId === builtIn.runtimeId)) {
          return { manifest: builtIn, destination: path.join(process.resourcesPath, 'runtime') };
        }
        if (fallbackManifest) {
          const fallbackFile = path.join(userRoot, 'runtimes', fallbackManifest.runtimeId, 'installed.json');
          return await installBundle(fallbackFile, userRoot, publicKey, step => status({ step }), fallbackManifest);
        }
        throw error;
      }
    };
    if (selection.source === 'builtIn') {
      active = { manifest: selection.manifest, destination: path.join(process.resourcesPath, 'runtime') };
      const alreadyActiveBuiltIn = Boolean(saved && saved.signature === selection.manifest.signature);
      const recoveringToSameBuiltIn = alreadyActiveBuiltIn && previousTransaction?.phase === 'recovered';
      needsBackup = Boolean(selection.previous || selection.replaceUntrusted)
        || (!recoveringToSameBuiltIn && (
          previousTransaction?.phase !== 'complete'
          || previousTransaction.candidate?.signature !== selection.manifest.signature
        ));
      rollbackManifest = selection.previous ?? (alreadyActiveBuiltIn ? null : saved);
    } else if (selection.source === 'staged') {
      active = await loadInstalledOrFallback(selection.manifest, selection.previous);
      promotedFromStaging = active.manifest.runtimeId === selection.manifest.runtimeId;
      needsBackup = promotedFromStaging || Boolean(selection.replaceUntrusted);
      rollbackManifest = selection.previous ?? null;
    } else if (selection.source === 'installed') {
      active = await loadInstalledOrFallback(selection.manifest, builtIn);
      needsBackup = false;
      rollbackManifest = null;
    } else {
      const { manifestFile, selected, previous, installed, replaceUntrusted } = await startupManifest(saved, previousTransaction);
      try { active = await installBundle(manifestFile, userRoot, publicKey, step => status({ step }), selected); }
      catch (error) {
        if (!previous) throw error;
        await logStartupFailure(error);
        active = await installBundle(installed, userRoot, publicKey, step => status({ step }), previous);
      }
      needsBackup = replaceUntrusted || Boolean(previous && active.manifest.runtimeId !== previous.runtimeId);
      rollbackManifest = previous ?? null;
    }
    if (active.manifest === builtIn && builtIn.criticalFiles) {
      await verifyRuntimeFiles(active.destination, builtIn.criticalFiles, process.platform, builtIn);
    }
    if (quitting) return;
    if (existsSync(path.join(userRoot, 'restore-transaction.json'))) {
      await nativeShellReady;
      if (quitting) return;
    }
    if (await desktopBackup.recover() || quitting) return;
    if (needsBackup) {
      let identity = {};
      if (existsSync(runtimeHome)) {
        status({ phase: 'starting', step: 'updating' });
        await requireIdle(active);
        if (quitting) return;
        identity = snapshotIdentity(await backupForUpgrade(active));
      }
      transaction = {
        phase: 'testing',
        previous: rollbackManifest,
        candidate: active.manifest,
        candidateSource: selection.source,
        shellVersion: app.getVersion(),
        ...identity,
      };
    }
    if (quitting) return;
    const cleanShutdownFile = path.join(runtimeHome, 'data', 'user', '.runtime', 'clean-shutdown.json');
    const cleanShutdown = await readJSON(cleanShutdownFile).catch(() => null);
    if (quitting) return;
    const needsPreflight = cleanShutdown?.clean !== true || process.env.OPEN_DEEPTUTOR_FORCE_SUBPROCESS_PREFLIGHT === '1' ||
      existsSync(path.join(runtimeHome, 'data', '.quarantine'));
    const launchOptions = await prepareRuntimeTrial({
      transaction, previousTransaction,
      persist: record => writeJSON(transactionFile, record),
      preflight: needsPreflight ? async () => {
        // Keep the beforePreflight journal if shutdown won the write race.
        if (quitting) return null;
        const report = await runStartupSqlitePreflight(active);
        if (quitting) return null;
        const resolved = await resolveSafeModePreflight(active, report);
        return resolved && !quitting ? { ...resolved, preflightDone: true } : null;
      } : null,
    });
    if (!launchOptions || quitting) return;
    trialStarted = true;
    const ready = await launchRuntime(active, launchOptions);
    if (quitting) return;
    const saveActive = !builtIn || builtIn.runtimeId !== active.manifest.runtimeId ||
      (saved && saved.runtimeId !== active.manifest.runtimeId);
    if (promotedFromStaging) {
      await clearUpdateCache(app, () => session.fromPartition('persist:deeptutor').clearCache());
      if (quitting) return;
    }
    await nativeShellReady;
    if (quitting) return;
    buildMenu();
    publish();
    watchInterface();
    await refreshInterface();
    if (quitting) return;
    // An MSIX layer upgrade uses the legacy seed path. Its new transaction
    // must supersede the previous rollback only after commitRuntime succeeds.
    const expected = (selection.source === 'staged' || (selection.source === 'builtIn' && Boolean(transaction)))
      ? selection.manifest.runtimeId
      : confirmedManifest?.runtimeId ?? transaction?.candidate.runtimeId;
    const outcome = bootOutcome(previousTransaction, expected, active.manifest.runtimeId);
    if (transaction) Object.assign(transaction, outcome);
    await commitRuntime(ready, active, transaction, saveActive);
    if (!transaction && outcome.fallbackReason &&
        (expected || previousTransaction?.actualRuntimeId !== outcome.actualRuntimeId)) {
      await writeJSON(transactionFile, { ...previousTransaction, phase: 'recovered', ...outcome });
    }
    if (selection.clearStaging || promotedFromStaging) {
      await rm(stagingFile, { force: true }).catch(() => {});
    }
    clearTimeout(diskGcTimer);
    diskGcTimer = setTimeout(() => {
      if (quitting) return;
      void runDesktopDiskGc({
        userRoot,
        runtimeHome,
        protectedRuntimeIds: [
          active?.manifest.runtimeId, builtIn?.runtimeId, saved?.runtimeId, rollbackManifest?.runtimeId,
          selection.manifest?.runtimeId, staged?.stagingRuntimeId, staged?.manifest?.runtimeId,
          transaction?.previous?.runtimeId, transaction?.candidate?.runtimeId,
          previousTransaction?.previous?.runtimeId, previousTransaction?.candidate?.runtimeId,
        ],
        clearPartitionCache: partition => session.fromPartition(partition).clearCache(),
      }).catch(() => {});
    }, 30000);
    diskGcTimer.unref?.();
  } catch (error) {
    await logStartupFailure(error);
    if (transaction) {
      await stopWorker();
      try {
        if (trialStarted) await writeJSON(transactionFile, { ...transaction, failed: true });
        await recoverInterruptedUpgrade();
        if (trialStarted && promotedFromStaging && (transaction.previous || app.isPackaged)) {
          autoRollbackBoot = true;
        }
      } catch (recoveryError) { await logStartupFailure(recoveryError); }
    }
    if (!autoRollbackBoot) {
      const step = error instanceof StartupDataCheckError ? 'dataCheckFailed' : null;
      status({ phase: 'error', step, message: redactText(error.message) });
      await stopWorker();
    }
  } finally {
    busy = false;
    if (autoRollbackBoot && !quitting) {
      setImmediate(() => { void boot(); });
    }
  }
}

async function installUpdate() {
  if (storePackage || busy || quitting || restartReserved || !active) return;
  const choice = await dialog.showOpenDialog(window, { title: t('updateTitle'), properties: ['openFile'], filters: [{ name: t('updateFilter'), extensions: ['json'] }] });
  if (choice.canceled) return;
  const confirmation = await dialog.showMessageBox(window, {
    type: 'question', buttons: [t('cancel'), t('updateConfirm')], defaultId: 0, cancelId: 0,
    message: t('updateMessage'), detail: t('updateDetail'),
  });
  if (confirmation.response !== 1 || busy || quitting || restartReserved) return;
  busy = true;
  let transaction;
  try {
    const next = await installBundle(choice.filePaths[0], userRoot, publicKey);
    if (next.manifest.runtimeId === active.manifest.runtimeId) return;
    status({ phase: 'starting', step: 'updating' });
    await stopWorker({ requireRelease: true });
    await requireIdle(active);
    const identity = snapshotIdentity(await backupForUpgrade(next));
    transaction = { phase: 'testing', previous: active.manifest, candidate: next.manifest, ...identity };
    await writeJSON(transactionFile, transaction);
    const ready = await launchRuntime(next);
    await commitRuntime(ready, next, transaction);
    active = next;
    buildMenu();
    publish();
  } catch (error) {
    await stopWorker();
    if (transaction) {
      try { await recoverInterruptedUpgrade(); }
      catch (recoveryError) {
        status({ phase: 'error', step: null, message: redactText(recoveryError.message) });
        await logStartupFailure(recoveryError);
        await revealMainWindow();
        return;
      }
    }
    await dialog.showMessageBox(window, { type: 'error', message: t('updateFailed'), detail: redactText(error.message), buttons: [t('reopen')] });
    busy = false;
    await boot();
  } finally { busy = false; }
}

function desktopDiagnostics(localSession, options, check = () => {}) {
  const owner = worker, origin = state.backendURL;
  const assertTrusted = () => {
    check();
    if (!owner?.connected || owner !== worker || origin !== state.backendURL || quitting) throw new Error(t('diagnosticsUnavailable'));
  };
  return exportDesktopDiagnostics({
    session: localSession, origin, logPath, assertTrusted,
    memoryTail: () => state.loggingDegraded ? supervisorRequest(owner, 'log-tail') : null,
    chooseFile: name => dialog.showSaveDialog(window, { defaultPath: name, filters: [{ name: 'ZIP', extensions: ['zip'] }] }),
  }, options);
}

function buildMenu() {
  if (WINDOWS) {
    Menu.setApplicationMenu(null);
    return;
  }
  const about = { label: t('about'), click: () => dialog.showMessageBox(window, {
    message: `${EDITION.full} v${coreVersion()}`,
    detail: t('aboutDetail', { core: active?.manifest.coreVersion ?? '—', runtime: active?.manifest.runtimeId ?? '—' }),
  }) };
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: 'Lucern', submenu: WINDOWS ? [about, { type: 'separator' }, { role: 'quit', label: t('quit') }] : [
      about,
      { type: 'separator' },
      { role: 'hide', label: t('hide') }, { role: 'hideOthers', label: t('hideOthers') }, { role: 'unhide', label: t('showAll') },
      { type: 'separator' },
      { role: 'quit', label: t('quit') },
    ] },
    { label: t('edit'), submenu: [
      { role: 'undo', label: t('undo') }, { role: 'redo', label: t('redo') }, { type: 'separator' },
      { role: 'cut', label: t('cut') }, { role: 'copy', label: t('copy') }, { role: 'paste', label: t('paste') },
      { role: 'selectAll', label: t('selectAll') },
    ] },
    { label: t('view'), submenu: [
      { label: t('reload'), accelerator: 'CmdOrCtrl+R', click: () => reloadViewSafely(view) },
      { type: 'separator' },
      { label: t('actualSize'), accelerator: 'CmdOrCtrl+Shift+0', click: () => adjustViewZoom(view, 'reset') },
      { label: t('zoomIn'), accelerator: 'CmdOrCtrl+Shift+=', click: () => adjustViewZoom(view, 0.5) },
      { label: t('zoomOut'), accelerator: 'CmdOrCtrl+Shift+-', click: () => adjustViewZoom(view, -0.5) },
      { type: 'separator' },
      { role: 'togglefullscreen', label: t('fullscreen') },
    ] },
    { label: t('core'), submenu: [
      { label: t('exportDiagnostics'), click: () => desktopDiagnostics(session.fromPartition('persist:deeptutor'))
        .catch(() => dialog.showMessageBox(window, { type: 'error', message: t('diagnosticsUnavailable') })) },
      { label: t('restartCore'), click: async () => {
        const choice = await dialog.showMessageBox(window, { message: t('restartConfirm'), buttons: [t('cancel'), t('restart')], defaultId: 0, cancelId: 0 });
        if (choice.response === 1) void boot();
      } },
      ...(storePackage ? [] : [{ label: t('installUpdate'), click: () => void installUpdate() }]), { type: 'separator' },
      { label: t('openData'), click: () => void workspaceFileGuard.safeOpenPath(shell, runtimeHome) },
      { label: t('openLogs'), click: () => void mkdir(path.dirname(logPath), { recursive: true }).then(() => workspaceFileGuard.safeOpenPath(shell, path.dirname(logPath))) },
    ] },
    { role: 'windowMenu', label: t('window'), submenu: WINDOWS ? [{ role: 'minimize', label: t('minimize') }] : [
      { role: 'minimize', label: t('minimize') }, { role: 'zoom', label: t('zoom') },
      { type: 'separator' }, { role: 'front', label: t('front') },
    ] },
  ]));
}

const singleInstanceAction = resolveQuitFlagAction({
  hasSingleInstanceLock: app.requestSingleInstanceLock(),
  argv: process.argv,
});
if (singleInstanceAction === 'exit-immediately') {
  // No running instance and invoked solely with --quit-if-running: exit without starting Crashpad/boot.
  app.exit(0);
} else if (singleInstanceAction === 'delegate-to-primary') {
  app.quit();
} else {
  if (!storePackage) registerLucernProtocolClient(app);
  setupHandoff = createSetupHandoffBridge({
    registerSecret: registerLogSecret,
    getTargetWebContents: () => view?.webContents,
    focusWindow: focusMainShellWindow,
  });
  setupHandoff.captureUri(process.argv);
  pdfHandoff = createPdfHandoffBridge({
    validatePdfPath: candidate => workspaceFileGuard.validatePdfHandoffPath(candidate),
    approvePdfFile: filePath => workspaceFileGuard.approveFile(filePath),
    getTargetWebContents: () => view?.webContents,
    getBackendOrigin: () => state.backendURL || contentOrigin || '',
    getFetchImpl: () => {
      const s = session.fromPartition('persist:deeptutor');
      return s?.fetch ? s.fetch.bind(s) : globalThis.fetch;
    },
    focusWindow: focusMainShellWindow,
    navigateMainWindow: navigateMainRoute,
    onError: error => void logStartupFailure(error),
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
  // ADR-A2 §6.4: 100% local offline minidump retention (zero upload server).
  app.setPath('crashDumps', path.join(userRoot, 'crashDumps'));
  crashReporter.start({
    productName: 'Lucern',
    companyName: 'Lucern',
    submitURL: '',
    uploadToServer: false,
    compress: true,
    ignoreSystemCrashHandler: false,
  });
  app.on('child-process-gone', (_event, details) => {
    void logStartupFailure(new Error(`Child process gone: type=${details?.type ?? 'unknown'} reason=${details?.reason ?? 'unknown'}`));
    if (details?.type === 'GPU') {
      const now = Date.now();
      gpuCrashTimestamps.push(now);
      while (gpuCrashTimestamps.length && now - gpuCrashTimestamps[0] > 60_000) gpuCrashTimestamps.shift();
      if (gpuCrashTimestamps.length >= 3) {
        void writeJSON(disableHwAccelFile, { disabledAt: new Date(now).toISOString(), reason: details.reason ?? 'gpu_crash_loop' }).catch(() => {});
      }
    }
  });
  // Start the verified core as soon as the exclusive desktop lock is held.
  // Recovery or an update may need a native window and must run first.
  const regularBoot = !existsSync(path.join(userRoot, 'restore-transaction.json'));
  if (regularBoot) void boot();
  app.on('second-instance', (_event, argv) => {
    if (isQuitSignalArgv(argv)) {
      // ADR-A2 §0 Trap #2: NEVER set quitting = true before app.quit(), or before-quit deadlocks!
      app.quit();
      return;
    }
    setupHandoff.captureUri(argv);
    pdfHandoff.capturePdf(argv);
    focusMainShellWindow();
  });
  app.on('before-quit', event => {
    if (exitAllowed) return;
    event.preventDefault();
    if (quitting) return;
    quitting = true;
    clearInterval(hostMetricsTimer);
    hostMetrics?.pause('quit', true);
    clearTimeout(diskGcTimer);
    clearTimeout(trayTrimTimer);
    trayTrimTimer = undefined;
    clearTimeout(interfaceTimer);
    try { interfaceWatcher?.close(); } catch {}
    interfaceWatcher = undefined;
    handoffDone = true;
    disposeOnQuit(
      () => trayQuickReview?.stop(),
      () => pdfHandoff?.dispose(),
      () => captureShortcut?.dispose(),
      () => captureManager?.dispose(),
      () => popoutManager?.disposeAll(),
      closeProbeAgent,
      () => desktopVault?.dispose(),
      () => { if (splashWindow && !splashWindow.isDestroyed()) splashWindow.destroy(); },
      () => closeChoices?.dispose(),
      // Hide before the backend drains, even if another window disappeared.
      () => { if (window && !window.isDestroyed()) window.hide(); },
    );
    splashWindow = undefined;
    const safetyExit = setTimeout(() => { exitAllowed = true; app.quit(); }, 44000);
    safetyExit.unref?.();
    void (async () => {
      try {
        await flushStorageOnQuit(() => session.fromPartition('persist:deeptutor').flushStorageData(), zoomWrite);
        disposeOnQuit(() => { if (window && !window.isDestroyed()) window.destroy(); });
        window = undefined;
        await stopWorker();
      } catch (error) {
        console.error('Service shutdown could not be confirmed:', redactText(error?.message ?? error));
      } finally {
        clearTimeout(safetyExit);
        exitAllowed = true;
        app.quit();
      }
    })();
  });
  app.on('window-all-closed', () => app.quit());
  // Electron waits for ESM evaluation before emitting ready; do not await ready
  // at module scope or the packaged application deadlocks before its first window.
  app.whenReady().then(async () => {
    if (quitting) return;
    void markStartup('ready').catch(() => {});
  if (WINDOWS) {
    const savedZoom = await readJSON(zoomFile).catch(() => null);
    if (quitting) return;
    contentZoom = createContentZoom(savedZoom?.factor, factor => {
      zoomWrite = zoomWrite.then(() => writeJSON(zoomFile, { factor })).catch(() => {});
    });
  }
  ui = readInterfaceSync();
  if (ui.themeSource) nativeTheme.themeSource = ui.themeSource;
  let splashLoad;
  if (WINDOWS) {
    splashWindow = new BrowserWindow({
      title: app.getName(),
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
      backgroundColor: BACKGROUND[ui.theme],
      icon: path.join(sourceDirectory, '../assets/icon.ico'),
      autoHideMenuBar: true,
      webPreferences: { preload: path.join(sourceDirectory, 'preload.cjs'), contextIsolation: true, sandbox: true, nodeIntegration: false },
    });
    splashWindow.setMenu(null);
    splashWindow.webContents.on('will-navigate', event => event.preventDefault());
    splashWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
    splashWindow.once('ready-to-show', () => {
      if (!handoffDone && !quitting && splashWindow && !splashWindow.isDestroyed()) splashWindow.show();
      void markStartup('splash', 'electron-status').catch(() => {});
      if (useWin32BrandSplash) {
        const timer = setTimeout(finishBrandSplash, 50);
        timer.unref?.();
      } else {
        finishBrandSplash();
      }
    });
    splashWindow.on('closed', () => {
      splashWindow = undefined;
      if (!handoffDone && !quitting) app.quit();
    });
  }
  for (const [channel, handler] of Object.entries({
    status: () => snapshot(),
    restart: () => { void boot(); },
    logs: async () => { await mkdir(path.dirname(logPath), { recursive: true }); await workspaceFileGuard.safeOpenPath(shell, path.dirname(logPath)); },
  })) ipcMain.handle(`desktop:${channel}`, (event, ...args) => { trustedShell(event); return handler(...args); });
  if (WINDOWS && splashWindow && !splashWindow.isDestroyed()) {
    splashLoad = splashWindow.loadURL(buildShellURL(ui.theme, ui.language));
    // Navigation may fail before proxy setup finishes. Keep the original
    // promise for the startup error handler below.
    void splashLoad.catch(() => {});
  }
  nativeTheme.on('updated', () => void refreshInterface());
  const coreSession = session.fromPartition('persist:deeptutor');
  const trimCoreSessionCache = ({ force = false } = {}) => {
    if (quitting) return;
    const now = Date.now();
    if (!force && now - lastCoreCacheTrimAt < CORE_CACHE_TRIM_COOLDOWN_MS) return;
    lastCoreCacheTrimAt = now;
    void runPressureCleanup(() => coreSession?.clearCache?.());
  };
  // R73 P0-4: Ensure OS/VPN system proxy rules never hijack local 127.0.0.1 UI/API loopback traffic.
  async function configureCoreProxy() {
    // Repeat only the same system rules. A late native completion cannot
    // switch the session to another route after a network service restart.
    const apply = async () => {
      try {
        await coreSession.setProxy({ mode: 'system', proxyBypassRules: '<-loopback>;127.0.0.1;localhost;[::1]' });
        return true;
      } catch { return false; }
    };
    const controller = new AbortController();
    const cancel = () => controller.abort();
    app.once('before-quit', cancel);
    try {
      for (let attempt = 0; attempt < 2; attempt++) {
        controller.signal.throwIfAborted();
        let timer;
        const timeout = new Promise(resolve => { timer = setTimeout(() => resolve(false), 5000); });
        try {
          if (await abortable(Promise.race([apply(), timeout]), controller.signal)) return;
        } finally { clearTimeout(timer); }
      }
      throw new Error(t('proxySetupFailed'));
    } finally {
      app.removeListener('before-quit', cancel);
    }
  }
  await configureCoreProxy();
  if (quitting) return splashLoad;
  hostMetrics = createHostMetricsPoller({
    readyWorker: () => !quitting && state.phase === 'ready' ? worker : undefined,
    getMetrics: () => app.getAppMetrics(),
    onSnapshot: snap => {
      const level = snap?.level || snap?.status?.level;
      if (typeof level !== 'string') return;
      learningBrowserControl?.onResourceGuardLevel?.(level);
      const normalizedLevel = level.toUpperCase();
      if (normalizedLevel === 'PRESSURE' || normalizedLevel === 'CRITICAL') {
        trimCoreSessionCache({ force: normalizedLevel === 'CRITICAL' });
      }
    },
  });
  const onPowerChange = (reason, paused) => {
    if (!hostMetrics.pause(reason, paused)) return;
    if (paused) {
      try { worker?.send?.({ type: 'power-suspend' }); } catch {}
      try { learningBrowserControl?.onPowerSuspend?.(); } catch {}
    } else {
      try { worker?.send?.({ type: 'power-resume' }); } catch {}
      try { learningBrowserControl?.onPowerResume?.(); } catch {}
    }
  };
  powerMonitor.on('suspend', () => onPowerChange('sleep', true));
  powerMonitor.on('lock-screen', () => onPowerChange('lock', true));
  powerMonitor.on('unlock-screen', () => onPowerChange('lock', false));
  powerMonitor.on('resume', () => {
    void resetConnectionsOnResume(() => coreSession);
    onPowerChange('sleep', false);
  });
  hostMetricsTimer = setInterval(hostMetrics.poll, 10_000);
  hostMetricsTimer.unref?.();
  // The web UI reads this marker to name the client, e.g. "Open DeepTutor for MacOS with Apple Silicon".
  coreSession.setUserAgent(`${coreSession.getUserAgent()} ${agentMarker(app.getVersion())}`);
  coreSession.setPermissionCheckHandler((_contents, permission) => permission === 'clipboard-sanitized-write');
  coreSession.setPermissionRequestHandler(async (contents, permission, callback, details) => {
    if (permission === 'clipboard-sanitized-write') return callback(true);
    const trustedTarget = contents === view?.webContents || Boolean(popoutManager?.isPopoutWebContents(contents));
    if (permission !== 'media' || !trustedTarget || details.requestingUrl && !details.requestingUrl.startsWith(state.url + '/')) return callback(false);
    const parentWin = popoutManager?.getPopoutWindowForContents(contents) ?? window;
    const result = await dialog.showMessageBox(parentWin, { type: 'question', message: t('mediaPrompt'), buttons: [t('deny'), t('allow')], defaultId: 0, cancelId: 0 });
    callback(result.response === 1);
  });
  if (splashLoad) await splashLoad;
  if (quitting) return;
  const restoredBounds = await loadWindowBounds(windowBoundsFile, screen.getAllDisplays());
  if (quitting) return;
  pendingMaximize = WINDOWS && Boolean(restoredBounds.maximized);
  window = new BrowserWindow({
    title: app.getName(),
    width: restoredBounds.width,
    height: restoredBounds.height,
    ...(Number.isFinite(restoredBounds.x) && Number.isFinite(restoredBounds.y)
      ? { x: restoredBounds.x, y: restoredBounds.y }
      : {}),
    minWidth: 900, minHeight: 620,
    ...mainTitleBar,
    show: !WINDOWS,
    ...(WINDOWS ? { skipTaskbar: true, opacity: 0, autoHideMenuBar: true } : {}),
    backgroundColor: BACKGROUND[ui.theme],
    ...(WINDOWS ? { icon: path.join(sourceDirectory, '../assets/icon.ico') } : { titleBarStyle: 'hiddenInset', trafficLightPosition: { x: 18, y: 16 } }),
    webPreferences: { backgroundThrottling: false, preload: path.join(sourceDirectory, 'preload.cjs'), contextIsolation: true, sandbox: true, nodeIntegration: false },
  });
  if (WINDOWS) {
    window.setMenuBarVisibility(false);
    window.removeMenu?.();
    window.webContents.setZoomMode?.('disabled');
    window.webContents.setZoomFactor?.(1);
  }
  if (!WINDOWS && restoredBounds.maximized) window.maximize();
  attachWindowBoundsPersistence(window, windowBoundsFile, { shouldPersist: () => handoffDone });
  window.webContents.on('page-title-updated', event => {
    event.preventDefault();
    window.setTitle(app.getName());
  });
  window.webContents.on('will-navigate', event => event.preventDefault());
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  window.on('focus', () => {
    retryOnForeground();
    const content = view?.webContents;
    if (content && !content.isDestroyed()) {
      content.send('desktop:window-focus');
    }
  });
  window.on('app-command', (event, command) => {
    if (command !== 'browser-backward' && command !== 'browser-forward') return;
    const content = view?.webContents;
    if (!content || content.isDestroyed()) return;
    event.preventDefault();
    content.send('desktop:nav-history', command === 'browser-backward' ? 'back' : 'forward');
  });
  layout = attachContentLayout(window, () => view, HEADER_HEIGHT);
  learningBrowserControl = attachLearningBrowser(window, () => view?.webContents, {
    header: HEADER_HEIGHT,
    onWebContents: (wc) => attachContextMenu(wc, {
      Menu,
      clipboard,
      getWindow: () => window,
      getLanguage: () => ui.language,
    }),
  });
  popoutManager = createPopoutManager({
    BrowserWindow,
    screen,
    boundsFile: popoutBoundsFile,
    preloadPath: path.join(sourceDirectory, 'learning-browser-preload.cjs'),
    icon: WINDOWS ? path.join(sourceDirectory, '../assets/icon.ico') : undefined,
    partition: 'persist:deeptutor',
    getContentOrigin: () => contentOrigin,
    getMainWindow: () => window,
    getMainCurrentPath: () => {
      try {
        const cur = view?.webContents?.getURL?.();
        if (!cur) return '/chat';
        const u = new URL(cur);
        return `${u.pathname}${u.search}${u.hash}`;
      } catch {
        return '/chat';
      }
    },
    getBackgroundColor: () => ui.bg || BACKGROUND[ui.theme],
    focusMainWindow: focusMainShellWindow,
    navigateMainWindow: navigateMainRoute,
    onAttachWebContents: (popContents, popWin) => {
      attachContextMenu(popContents, {
        Menu,
        clipboard,
        getWindow: () => popWin,
        getLanguage: () => ui.language,
        isLocalLink: target => Boolean(contentOrigin && (target.startsWith(contentOrigin + '/') || target === contentOrigin)),
        openInPopout: target => { void popoutManager?.openPopout(target); },
      });
      protectLearningLinks(popContents, {
        parent: popWin,
        icon: WINDOWS ? path.join(sourceDirectory, '../assets/icon.ico') : undefined,
        isLocal: target => Boolean(contentOrigin && (target.startsWith(contentOrigin + '/') || target.startsWith('blob:' + contentOrigin + '/'))),
        openOutside: openExternalHttps,
        onChildContents: (childContents, childWindow) => attachContextMenu(childContents, {
          Menu,
          clipboard,
          getWindow: () => childWindow ?? popWin,
          getLanguage: () => ui.language,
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
    getLanguage: () => ui.language,
    getTheme: () => ui.theme,
    getRuntimeHome: () => runtimeHome,
    getBackendOrigin: () => state.backendURL || contentOrigin || '',
    getFetchImpl: () => (coreSession?.fetch ? coreSession.fetch.bind(coreSession) : globalThis.fetch),
    getTargetWebContents: () => view?.webContents,
    focusMainWindow: focusMainShellWindow,
    navigateMainWindow: navigateMainRoute,
    approveFile: filePath => workspaceFileGuard.approveFile(filePath),
    onError: error => void logStartupFailure(error),
  });
  captureShortcut = createCaptureShortcutManager({
    globalShortcut,
    configFile: desktopOsConfigFile,
    onTrigger: () => { void captureManager?.startCapture(); },
    onConflict: detail => {
      const target = view?.webContents;
      if (target && !target.isDestroyed?.()) {
        try { target.send('desktop:shortcut-conflict', detail); } catch {}
      }
    },
  });
  void captureShortcut.init().then(() => { closeChoices?.refresh(); }).catch(() => {});
  trayQuickReview = createTrayQuickReviewPoller({
    getBackendOrigin: () => state.backendURL || contentOrigin || '',
    isBackendReady: () => state.phase === 'ready' && Boolean(state.backendURL || contentOrigin),
    isQuitting: () => quitting || exitAllowed,
    getFetchImpl: () => (coreSession?.fetch ? coreSession.fetch.bind(coreSession) : globalThis.fetch),
    onUpdate: () => { closeChoices?.refresh(); },
  });
  trayQuickReview.start();
  if (WINDOWS) {
    closeChoices = attachCloseChoices(window, {
      icon: path.join(sourceDirectory, '../assets/icon.ico'), label: t,
      appearance: async () => {
        const saved = await readJSON(interfaceFile).catch(() => null);
        const content = view?.webContents;
        let selected;
        if (content && !content.isDestroyed() && content.getURL().startsWith(contentOrigin + '/')) {
          selected = await content.executeJavaScript('document.documentElement.dataset.theme').catch(() => null);
        }
        return { ...saved, theme: normalizePaletteId(selected, saved?.theme || ui.theme), language: ui.language };
      },
      isQuitting: () => quitting || exitAllowed, onError: error => void logStartupFailure(error),
      getVisibilityTargets: () => (view?.webContents ? [view.webContents] : []),
      getLanguage: () => ui.language,
      getQuickReviewState: () => trayQuickReview?.getState?.() ?? null,
      getCaptureShortcutLabel: () => captureShortcut?.status?.().displayLabel || '',
      onOpenQuickReview: route => { navigateMainRoute(route || '/learning/practice'); },
      onTriggerCapture: () => { void captureManager?.startCapture(); },
      onOpenPopout: () => { void popoutManager?.openPopout(); },
      onHideToTray: () => {
        trayHiddenAt = Date.now();
        clearTimeout(trayTrimTimer);
        trayTrimTimer = setTimeout(() => {
          trayTrimTimer = undefined;
          if (!quitting && trayHiddenAt > 0) trimCoreSessionCache();
        }, 30_000);
        trayTrimTimer.unref?.();
        void trayQuickReview?.refreshNow?.();
        try { if (worker?.connected) worker.send({ type: 'tray-background' }); } catch {}
      },
      onReopen: (metrics) => {
        retryOnForeground();
        const hiddenMs = metrics?.hiddenDurationMs ?? (trayHiddenAt > 0 ? Date.now() - trayHiddenAt : 0);
        trayHiddenAt = 0;
        clearTimeout(trayTrimTimer);
        trayTrimTimer = undefined;
        if (!quitting && hiddenMs > 30_000) trimCoreSessionCache();
        try { if (worker?.connected) worker.send({ type: 'tray-foreground' }); } catch {}
      },
    });
  } else {
    window.on('close', event => { if (!exitAllowed) { event.preventDefault(); app.quit(); } });
  }
  const pathPicker = createPathPickerHandlers({
    getWindow: () => window,
    getWindowForSender: sender => popoutManager?.getPopoutWindowForContents(sender) ?? window,
    getContent: () => view?.webContents,
    getContentOrigin: () => contentOrigin,
    showOpenDialog: (win, opts) => dialog.showOpenDialog(win, opts),
    isExtraTrustedWebContents: sender => Boolean(popoutManager?.isPopoutWebContents(sender)),
    validateDefaultPath: candidate => workspaceFileGuard.validateTarget(candidate, { allowFiles: false }),
  });
  const sheetPdfExporter = createSheetPdfExportHandler({
    assertTrustedContent: pathPicker.assertTrustedContent,
    getWindow: () => window,
    getContentOrigin: () => contentOrigin,
    isQuitting: () => quitting || exitAllowed,
    loadTimeoutMs: 15_000,
    readyTimeoutMs: 30_000,
    printTimeoutMs: 30_000,
    writeTimeoutMs: 15_000,
    showSaveDialog: (win, opts) => dialog.showSaveDialog(win, opts),
    createBrowserWindow: opts => new BrowserWindow(opts),
  });
  ipcMain.handle('desktop:export-diagnostics', (event, options) => {
    const check = () => pathPicker.assertTrustedContent(event);
    check();
    return desktopDiagnostics(event.sender.session, options, check);
  });
  const authorizeVault = vaultIpcGate({ getOrigin: () => contentOrigin, assertTrustedContent: pathPicker.assertTrustedContent });
  const vaultActions = {
    'vault-status': () => desktopVault.status(),
    'vault-unlock': input => input?.retryKeychain === true
      ? desktopVault.retryKeychain() : desktopVault.unlockWithPassphrase(input?.passphrase),
    'vault-setup-passphrase': input => desktopVault.addPassphraseSlot(input?.passphrase),
    'vault-reset': input => desktopVault.resetVault(input),
  };
  for (const [action, handler] of Object.entries(vaultActions)) {
    ipcMain.handle('desktop:' + action, (event, input) => {
      pathPicker.assertTrustedContent(event);
      if (!desktopVault || !worker?.connected || busy || quitting) throw new Error('Desktop vault is unavailable.');
      return desktopVault.perform(() => authorizeVault(event, action, async () => {
        if (!worker?.connected || busy || quitting) throw new Error('Desktop vault is unavailable.');
        registerLogSecret(input?.passphrase);
        const result = await handler(input);
        if (action === 'vault-status' || result.status !== 'unlocked') return result;
        const frame = desktopVault.bootstrap();
        const payload = { kid: frame.kid, kek_b64: frame.kek_b64, source: frame.source };
        if (action === 'vault-reset') payload.previous_kid = input.expected_kid;
        try { return await supervisorRequest(worker, 'vault-unlock', payload); }
        finally { delete frame.kek_b64; delete payload.kek_b64; }
      }));
    });
  }
  ipcMain.handle('desktop:backup', (event, ...args) => {
    pathPicker.assertTrustedContent(event);
    if (busy || quitting) throw new Error('Desktop maintenance is busy.');
    busy = true;
    return desktopBackup.perform(...args).catch(async error => {
      if (!view && !quitting) {
        status({ phase: 'error', step: null, message: redactText(error.message) });
        await revealMainWindow();
      }
      throw error;
    }).finally(() => { busy = false; });
  });
  ipcMain.handle('desktop:pick-directory', (event, title) => pathPicker.pickDirectory(event, title));
  ipcMain.handle('desktop:pick-file', (event, options) => pathPicker.pickFile(event, options));
  ipcMain.handle('desktop:export-knowledge-sheet-pdf', (event, options) => sheetPdfExporter.exportPdf(event, options));
  ipcMain.handle('desktop:consume-setup-handoff', event => {
    pathPicker.assertTrustedContent(event);
    return setupHandoff.consumePendingUri();
  });
  ipcMain.handle('desktop:popout-open', (event, targetPath) => {
    pathPicker.assertTrustedContent(event);
    return popoutManager.openPopout(targetPath);
  });
  ipcMain.handle('desktop:popout-focus', (event, id) => {
    pathPicker.assertTrustedContent(event);
    return popoutManager.focusPopout(id);
  });
  ipcMain.handle('desktop:popout-merge-all', event => {
    pathPicker.assertTrustedContent(event);
    return popoutManager.mergeAllPopouts();
  });
  ipcMain.handle('desktop:popout-list', event => {
    pathPicker.assertTrustedContent(event);
    return popoutManager.listPopouts();
  });
  ipcMain.handle('desktop:capture-trigger', event => {
    pathPicker.assertTrustedContent(event);
    return captureManager.startCapture();
  });
  ipcMain.handle('desktop:capture-shortcut-get', event => {
    pathPicker.assertTrustedContent(event);
    return captureShortcut.status();
  });
  ipcMain.handle('desktop:capture-shortcut-set', async (event, accelerator) => {
    pathPicker.assertTrustedContent(event);
    const res = await captureShortcut.setShortcut(accelerator);
    closeChoices?.refresh();
    return res;
  });
  ipcMain.handle('desktop:capture-consume-pending', event => {
    pathPicker.assertTrustedContent(event);
    return captureManager.consumePendingHandoff();
  });
  ipcMain.handle('desktop:pdf-consume-pending', event => {
    pathPicker.assertTrustedContent(event);
    return pdfHandoff.consumePendingPdf();
  });
  ipcMain.handle('desktop:open-workspace-path', (event, targetPath) => {
    pathPicker.assertTrustedContent(event);
    return workspaceFileGuard.safeOpenPath(shell, targetPath);
  });
  ipcMain.handle('desktop:show-in-folder', (event, targetPath) => {
    pathPicker.assertTrustedContent(event);
    return workspaceFileGuard.safeShowItemInFolder(shell, targetPath);
  });
  ipcMain.handle('desktop:tray-review-state', async event => {
    pathPicker.assertTrustedContent(event);
    return trayQuickReview.getState();
  });
  ipcMain.handle('desktop:read-clipboard-key-candidate', async event => {
    pathPicker.assertTrustedContent(event);
    try {
      return inspectClipboardKey(await clipboard.readText());
    } catch {
      return null;
    }
  });
  ipcMain.handle('desktop:confirm-clipboard-key', async (event, fingerprint) => {
    pathPicker.assertTrustedContent(event);
    try {
      return confirmClipboardKey(await clipboard.readText(), fingerprint);
    } catch {
      return null;
    }
  });
  ipcMain.handle('desktop:update-capabilities', async event => {
    pathPicker.assertTrustedContent(event);
    return resolveUpdateCapabilities({
      platform: process.platform,
      arch: process.arch,
      shellVersion: app.getVersion(),
      coreVersion: coreVersion(),
      lastUpdate: updateOutcome(await readJSON(transactionFile)),
      storeManaged: storePackage,
    });
  });
  ipcMain.handle('desktop:open-store-updates', async event => {
    pathPicker.assertTrustedContent(event);
    if (!storePackage || process.platform !== 'win32') {
      return { ok: false, code: 'not_store_managed' };
    }
    try {
      await shell.openExternal(STORE_UPDATES_URI);
      return { ok: true, uri: STORE_UPDATES_URI };
    } catch {
      return { ok: false, code: 'open_failed' };
    }
  });
  ipcMain.handle('desktop:download-update-artifact', async (event, input) => {
    pathPicker.assertTrustedContent(event);
    if (storePackage) return { ok: false, code: 'store_managed' };
    if (quitting || busy || restartReserved) return { ok: false, code: 'busy' };
    try {
      const fileName = String(input?.fileName || '').trim();
      if (!SAFE_UPDATE_FILENAME_RE.test(fileName)) {
        return { ok: false, code: 'invalid_arguments', error: 'Invalid update fileName' };
      }
      const downloadsDir = path.resolve(runtimeHome, 'data', 'user', 'update', 'downloads');
      await mkdir(downloadsDir, { recursive: true, mode: 0o700 });
      const destPath = resolveTrustedUpdateDownloadPath(path.join(downloadsDir, fileName));
      const requestedThreads = Number(input?.concurrency);
      const concurrency = Number.isFinite(requestedThreads)
        ? Math.max(1, Math.min(6, Math.trunc(requestedThreads)))
        : 6;
      const result = await downloadRuntimeUpdateWithRange({
        url: input?.url,
        destPath,
        expectedSha256: typeof input?.expectedSha256 === 'string' ? input.expectedSha256 : '',
        expectedSize: typeof input?.expectedSize === 'number' && Number.isSafeInteger(input.expectedSize)
          ? input.expectedSize
          : null,
        concurrency,
        resume: input?.resume !== false,
        allowHttp: false,
        allowedHosts: TRUSTED_UPDATE_DOWNLOAD_HOSTS,
        onProgress: progress => {
          if (!event.sender.isDestroyed()) {
            event.sender.send('desktop:update-download-progress', {
              ...progress,
              operationId: typeof input?.operationId === 'string' ? input.operationId : '',
              fileName,
            });
          }
        },
      });
      return {
        ok: true,
        filePath: result.destPath,
        sha256: result.sha256,
        totalBytes: result.totalBytes,
        mode: result.mode,
        concurrencyUsed: result.concurrencyUsed,
        resumedBytes: result.resumedBytes,
        fallbackReason: result.fallbackReason,
      };
    } catch (error) {
      return {
        ok: false,
        code: error instanceof RangeDownloadError ? error.code : 'download_failed',
        error: error.message,
      };
    }
  });
  ipcMain.handle('desktop:stage-delta-update', async (event, input) => {
    pathPicker.assertTrustedContent(event);
    if (storePackage) return { ok: false, code: 'store_managed' };
    if (quitting || busy || restartReserved) return { ok: false, code: 'busy' };
    try {
      const downloadsDir = path.resolve(runtimeHome, 'data', 'user', 'update', 'downloads');
      await mkdir(downloadsDir, { recursive: true, mode: 0o700 });
      const deltaManifestPath = resolveTrustedUpdateDownloadPath(input?.deltaManifestPath);
      if (!deltaManifestPath.toLowerCase().endsWith('.json')) {
        return { ok: false, code: 'manifest_invalid', error: 'Invalid delta manifest path' };
      }
      const targetFileName = String(input?.targetFileName || '').trim();
      if (!SAFE_UPDATE_FILENAME_RE.test(targetFileName) || !targetFileName.toLowerCase().endsWith('.tar.gz')) {
        return { ok: false, code: 'invalid_arguments', error: 'Invalid target archive filename' };
      }
      const rawBasePath = typeof input?.baseArchivePath === 'string' ? input.baseArchivePath.trim() : '';
      const baseArchivePath = rawBasePath ? resolveTrustedUpdateDownloadPath(rawBasePath) : '';
      const targetArchivePath = resolveTrustedUpdateDownloadPath(path.join(downloadsDir, targetFileName));
      const descriptor = await lstat(deltaManifestPath);
      if (!descriptor.isFile() || descriptor.size > 65536) {
        return { ok: false, code: 'manifest_invalid' };
      }
      const deltaManifest = JSON.parse(await readFile(deltaManifestPath, 'utf8'));
      // In the app flow Python already fetched the patch through its resumable,
      // checksum-verified downloader. Read only the signed manifest's sibling.
      let patchProvider;
      if (input?.localPatch === true) {
        if (!deltaManifestPath.endsWith('.delta.json') ||
            deltaManifest?.fullPackage?.filename !== targetFileName ||
            deltaManifest?.targetSha256 !== input.expectedSha256 ||
            deltaManifest?.patches?.length !== 1 || !baseArchivePath || !publicKey) {
          return { ok: false, code: 'manifest_invalid' };
        }
        const patch = resolveTrustedUpdateDownloadPath(deltaManifestPath.slice(0, -5));
        const patchInfo = await lstat(patch);
        const baseInfo = await lstat(baseArchivePath);
        if (!patchInfo.isFile() || !baseInfo.isFile() ||
            patchInfo.size !== deltaManifest.patches[0].compressedSize ||
            baseInfo.size !== deltaManifest.baseSize || baseInfo.size > 512 * 1024 * 1024) {
          return { ok: false, code: 'delta_size_mismatch' };
        }
        patchProvider = async () => patch;
      }
      const requestedThreads = Number(input?.concurrency);
      const concurrency = Number.isFinite(requestedThreads)
        ? Math.max(1, Math.min(6, Math.trunc(requestedThreads)))
        : 6;
      const result = await stageDeltaRuntimeUpdate({
        userRoot,
        deltaManifest,
        baseArchivePath,
        currentRuntimeDir: active?.destination || '',
        targetArchivePath,
        stageDir: path.join(userRoot, 'delta-staging'),
        publicKey,
        patchProvider,
        downloadOptions: patchProvider ? null : {
          concurrency,
          resume: input?.resume !== false,
          resumeDir: path.join(downloadsDir, '.delta-resume'),
          allowHttp: false,
          allowedHosts: TRUSTED_UPDATE_DOWNLOAD_HOSTS,
          onProgress: progress => {
            if (!event.sender.isDestroyed()) {
              event.sender.send('desktop:update-download-progress', {
                ...progress,
                operationId: typeof input?.operationId === 'string' ? input.operationId : '',
                fileName: targetFileName,
              });
            }
          },
        },
      });
      return result;
    } catch (error) {
      return { ok: false, mode: 'failed', code: error.code || 'delta_stage_failed', error: error.message };
    }
  });
  ipcMain.handle('desktop:stage-runtime-update', async (event, input) => {
    pathPicker.assertTrustedContent(event);
    if (storePackage) return { ok: false, code: 'store_managed' };
    if (quitting || busy || restartReserved) return { ok: false, code: 'report_failed' };
    try {
      const manifestPath = resolveTrustedUpdateDownloadPath(input?.manifestPath);
      if (!manifestPath.toLowerCase().endsWith('.json')) throw new Error('Invalid update manifest');
      const staged = await stageRuntimeUpdate({
        manifestFile: manifestPath, userRoot, publicKey, currentManifest: active?.manifest ?? null,
        shellVersion: app.getVersion(), manifestSha256: input?.manifestSha256,
        runtimeId: input?.runtimeId, operationId: input?.operationId, expectedVersion: input?.version,
        canPublish: () => !restartReserved && !quitting && !busy,
      });
      return { ok: true, runtimeId: staged.manifest.runtimeId, coreVersion: staged.manifest.coreVersion ?? '' };
    } catch (error) {
      return { ok: false, code: stagingErrorCode(error) };
    }
  });
  ipcMain.handle('desktop:restart-for-update', async (event, input) => {
    pathPicker.assertTrustedContent(event);
    if (storePackage) throw new Error('Updates are managed by Microsoft Store.');
    return withRuntimeLease(userRoot, async () => {
      if (busy || quitting || restartReserved) throw new Error('Desktop maintenance is busy.');
      if (input?.mode === 'installer' && !WINDOWS) throw new Error('Windows installer required.');
      const handoff = await verifyHandoff({
        input, userRoot, publicKey, resolveTrustedUpdateDownloadPath,
        downloads: path.join(runtimeHome, 'data', 'user', 'update', 'downloads'),
        shellVersion: app.getVersion(), coreVersion: coreVersion(),
      });
      if (handoff.abandoned) return handoff;
      if (busy || quitting) throw new Error('Desktop maintenance is busy.');
      restartReserved = true;
      if (handoff.mode === 'runtime') {
        setImmediate(async () => {
          try {
            if (quitting) return;
            status({ phase: 'starting', step: 'updating' });
            await clearUpdateCache(app, () => coreSession.clearCache());
            if (quitting) return;
            await boot(handoff.manifest);
          } finally { restartReserved = false; }
        });
        return { ok: true, mode: handoff.mode, runtimeId: handoff.runtimeId };
      }
      try {
        await spawnInstaller(handoff.file, spawn, () => {
          const timer = setTimeout(() => { if (!quitting) app.quit(); }, 150);
          timer.unref?.();
        });
        return { ok: true, mode: 'installer' };
      } catch (error) {
        restartReserved = false;
        throw error;
      }
    });
  });
  buildMenu();
  watchInterface();
  const chromeLoad = window.loadURL(buildShellURL(ui.theme, ui.language));
  shellReady();
  if (!regularBoot) void boot();
  await Promise.all([splashLoad, chromeLoad]);
  if (!quitting && !splashWindow) void markStartup('splash').catch(() => {});
  }).catch(error => {
    if (quitting) return;
    // Boot may already own a supervisor. Diagnostic failures must not skip
    // the normal before-quit handshake or block it on a locked log file.
    void logStartupFailure(error).catch(() => {});
    disposeOnQuit(() => dialog.showErrorBox('Lucern', redactText(error?.message ?? error)));
    app.quit();
  });
}
