const {contextBridge,ipcRenderer}=require('electron');

// A sandboxed WebContentsView cannot infer the parent BrowserWindow chrome.
// Ignore missing, duplicate or malformed capabilities and keep native spacing.
const chromeArgs = process.argv?.filter(arg => arg.startsWith('--lucern-window=')) ?? [];
const chromeInfo = chromeArgs.length === 1
  ? /^--lucern-window=(win32|darwin|linux):(true|false)$/.exec(chromeArgs[0])
  : null;
const platform = chromeInfo?.[1] ?? process.platform;
const hasTitleBarOverlay = chromeInfo?.[2] === 'true';
const isPopout = (process.argv ?? []).includes('--lucern-popout=true');

const visibilityListeners = new Set();
let hiddenSince = 0;

function normalizeVisibilityPayload(payload) {
  const rawState = typeof payload === 'string' ? payload : payload && payload.state;
  if (rawState !== 'hidden' && rawState !== 'visible') return null;
  if (rawState === 'hidden') {
    if (!hiddenSince) hiddenSince = Date.now();
    return Object.freeze({ state: 'hidden', hiddenDurationMs: 0, cleanupHint: false });
  }
  const measuredHiddenMs =
    payload && typeof payload.hiddenDurationMs === 'number' && Number.isFinite(payload.hiddenDurationMs)
      ? Math.max(0, payload.hiddenDurationMs)
      : (hiddenSince > 0 ? Math.max(0, Date.now() - hiddenSince) : 0);
  hiddenSince = 0;
  const detail = {
    state: 'visible',
    hiddenDurationMs: measuredHiddenMs,
    cleanupHint: measuredHiddenMs > 30000,
  };
  if (payload && typeof payload.reopenDurationMs === 'number' && Number.isFinite(payload.reopenDurationMs)) {
    detail.reopenDurationMs = Math.max(0, payload.reopenDurationMs);
  }
  return Object.freeze(detail);
}

ipcRenderer.on('desktop:visibility', (_event, payload) => {
  if (process.isMainFrame === false) return;
  const detail = normalizeVisibilityPayload(payload);
  if (!detail) return;
  try {
    if (typeof window !== 'undefined' && typeof CustomEvent === 'function' && typeof window.dispatchEvent === 'function') {
      window.dispatchEvent(new CustomEvent('lucern:desktop-visibility', { detail: { ...detail } }));
    }
  } catch {}
  for (const listener of [...visibilityListeners]) {
    try {
      listener(detail);
    } catch {}
  }
});

contextBridge.exposeInMainWorld('learningBrowser',Object.freeze({
  command:(action,payload)=>ipcRenderer.invoke('learning-browser:command',action,payload),
  onLesson:callback=>{const handler=(_event,url)=>callback(url);ipcRenderer.on('learning-browser:lesson',handler);return()=>ipcRenderer.removeListener('learning-browser:lesson',handler);},
  onState:callback=>{const handler=(_event,state)=>callback(state);ipcRenderer.on('learning-browser:state',handler);return()=>ipcRenderer.removeListener('learning-browser:state',handler);},
  onShortcut:callback=>{const handler=(_event,payload)=>callback(payload);ipcRenderer.on('learning-browser:shortcut',handler);return()=>ipcRenderer.removeListener('learning-browser:shortcut',handler);},
  onEvent:callback=>{const handler=(_event,payload)=>callback(payload);ipcRenderer.on('learning-browser:event',handler);return()=>ipcRenderer.removeListener('learning-browser:event',handler);},
}));
// A focus event or unrelated user activation is not consent. Consume a
// trusted click from this exact preview once, in the isolated preload world.
let clipboardConsent;
document.addEventListener('click', event => {
  clipboardConsent = event.isTrusted && process.isMainFrame
    ? event.target?.closest?.('[data-testid="clipboard-confirm"]')?.dataset.fingerprint
    : undefined;
  setTimeout(() => { clipboardConsent = undefined; }, 0);
}, true);

contextBridge.exposeInMainWorld('deeptutorDesktop',Object.freeze({
  platform,
  hasTitleBarOverlay,
  vaultStatus:()=>ipcRenderer.invoke('desktop:vault-status'),
  vaultUnlock:input=>ipcRenderer.invoke('desktop:vault-unlock',input),
  vaultSetupPassphrase:input=>ipcRenderer.invoke('desktop:vault-setup-passphrase',input),
  vaultReset:input=>ipcRenderer.invoke('desktop:vault-reset',input),
  onNavigateHistory:callback=>{if(typeof callback!=='function')return()=>{};const handler=(_event,direction)=>callback(direction);ipcRenderer.on('desktop:nav-history',handler);return()=>ipcRenderer.removeListener('desktop:nav-history',handler);},
  onVisibilityChange:callback=>{if(typeof callback!=='function')return()=>{};const entry=detail=>callback(detail);visibilityListeners.add(entry);return()=>{visibilityListeners.delete(entry);};},
  onSetupHandoff:callback=>{if(typeof callback!=='function')return()=>{};const handler=(_event,uri)=>{if(typeof uri==='string')callback(uri);};ipcRenderer.on('desktop:setup-handoff',handler);return()=>ipcRenderer.removeListener('desktop:setup-handoff',handler);},
  consumePendingSetupLink:()=>ipcRenderer.invoke('desktop:consume-setup-handoff'),
  confirmClipboardKey:fingerprint=>{
    const allowed = fingerprint && fingerprint === clipboardConsent && navigator.userActivation?.isActive;
    clipboardConsent = undefined;
    return allowed ? ipcRenderer.invoke('desktop:confirm-clipboard-key',fingerprint) : Promise.resolve(null);
  },
  readClipboardKeyCandidate:()=>ipcRenderer.invoke('desktop:read-clipboard-key-candidate'),
  updateCapabilities:()=>ipcRenderer.invoke('desktop:update-capabilities'),
  openStoreUpdates:()=>ipcRenderer.invoke('desktop:open-store-updates'),
  downloadUpdateArtifact:input=>ipcRenderer.invoke('desktop:download-update-artifact',input),
  stageDeltaUpdate:input=>ipcRenderer.invoke('desktop:stage-delta-update',input),
  onUpdateDownloadProgress:callback=>{if(typeof callback!=='function')return()=>{};const handler=(_event,progress)=>callback(progress);ipcRenderer.on('desktop:update-download-progress',handler);return()=>ipcRenderer.removeListener('desktop:update-download-progress',handler);},
  stageRuntimeUpdate:input=>ipcRenderer.invoke('desktop:stage-runtime-update',input),
  restartForUpdate:input=>ipcRenderer.invoke('desktop:restart-for-update',input),
  onWindowFocus:callback=>{if(typeof callback!=='function')return()=>{};const handler=()=>callback();ipcRenderer.on('desktop:window-focus',handler);return()=>ipcRenderer.removeListener('desktop:window-focus',handler);},
  exportKnowledgeSheetPdf:options=>ipcRenderer.invoke('desktop:export-knowledge-sheet-pdf',options),
}));
contextBridge.exposeInMainWorld('desktop',Object.freeze({
  platform,
  exportDiagnostics:options=>ipcRenderer.invoke('desktop:export-diagnostics',options),
  vaultUnlock:input=>ipcRenderer.invoke('desktop:vault-unlock',input),
  backup:(action,ticket,profile)=>ipcRenderer.invoke('desktop:backup',action,ticket,profile),
  pickDirectory:title=>ipcRenderer.invoke('desktop:pick-directory',title),
  pickFile:options=>ipcRenderer.invoke('desktop:pick-file',options),
}));

contextBridge.exposeInMainWorld('lucernDesktop', Object.freeze({
  platform,
  hasTitleBarOverlay,
  isPopout,
  // Secondary-screen Pop-out window control
  openPopout: targetPath => ipcRenderer.invoke('desktop:popout-open', targetPath),
  focusPopout: id => ipcRenderer.invoke('desktop:popout-focus', id),
  mergePopouts: () => ipcRenderer.invoke('desktop:popout-merge-all'),
  listPopouts: () => ipcRenderer.invoke('desktop:popout-list'),
  // Global screenshot capture & shortcut management
  triggerCapture: () => ipcRenderer.invoke('desktop:capture-trigger'),
  getCaptureShortcut: () => ipcRenderer.invoke('desktop:capture-shortcut-get'),
  setCaptureShortcut: accelerator => ipcRenderer.invoke('desktop:capture-shortcut-set', accelerator),
  onShortcutConflict: callback => {
    if (typeof callback !== 'function') return () => {};
    const handler = (_event, payload) => callback(payload);
    ipcRenderer.on('desktop:shortcut-conflict', handler);
    return () => ipcRenderer.removeListener('desktop:shortcut-conflict', handler);
  },
  onCaptureHandoff: callback => {
    if (typeof callback !== 'function') return () => {};
    const handler = (_event, payload) => callback(payload);
    ipcRenderer.on('desktop:capture-handoff', handler);
    return () => ipcRenderer.removeListener('desktop:capture-handoff', handler);
  },
  consumePendingCapture: () => ipcRenderer.invoke('desktop:capture-consume-pending'),
  // Native .pdf file association handoff
  onPdfOpen: callback => {
    if (typeof callback !== 'function') return () => {};
    const handler = (_event, payload) => callback(payload);
    ipcRenderer.on('desktop:pdf-handoff', handler);
    return () => ipcRenderer.removeListener('desktop:pdf-handoff', handler);
  },
  consumePendingPdf: () => ipcRenderer.invoke('desktop:pdf-consume-pending'),
  // Upstream #3652 guarded workspace file operations
  openWorkspacePath: targetPath => ipcRenderer.invoke('desktop:open-workspace-path', targetPath),
  showItemInFolder: targetPath => ipcRenderer.invoke('desktop:show-in-folder', targetPath),
  // Tray quick review & route navigation
  getTrayReviewState: () => ipcRenderer.invoke('desktop:tray-review-state'),
  onNavigateRoute: callback => {
    if (typeof callback !== 'function') return () => {};
    const handler = (_event, route) => { if (typeof route === 'string') callback(route); };
    ipcRenderer.on('desktop:navigate-route', handler);
    return () => ipcRenderer.removeListener('desktop:navigate-route', handler);
  },
}));


const DEFAULT_SETTLING_SELECTOR =
  '[data-workspace-gate-pending="true"], [data-llm-setup-pending="true"], [data-onboarding-loading="true"], [data-onboarding-chrome-pending="true"]';

// Observe the real document in the isolated preload world. Images or fonts may
// still be loading when a user can already act on a visible learning control.
ipcRenderer.on('desktop:observe-content', (_event, id, selector, settlingSelector) => {
  if (!process.isMainFrame || typeof id !== 'string' || typeof selector !== 'string') return;
  const activeSettlingSelector =
    typeof settlingSelector === 'string' && settlingSelector.trim()
      ? settlingSelector
      : DEFAULT_SETTLING_SELECTOR;
  let scheduled = false;
  let lastCapture = -Infinity;
  const settling = () => Boolean(document.querySelector && document.querySelector(activeSettlingSelector));
  const usable = () => !document.hidden && !settling() && [...document.querySelectorAll(selector)].find(element => {
    const style = getComputedStyle(element);
    if (style.display === 'none' || style.visibility !== 'visible' || style.opacity === '0' ||
        element.checkVisibility?.({ opacityProperty: true }) === false) return false;
    const bounds = element.getBoundingClientRect();
    const x = (Math.max(0, bounds.left) + Math.min(innerWidth, bounds.right)) / 2;
    const y = (Math.max(0, bounds.top) + Math.min(innerHeight, bounds.bottom)) / 2;
    return element.contains(document.elementFromPoint(x, y)) && bounds.width > 0 && bounds.height > 0 && bounds.right > 0 && bounds.bottom > 0 &&
      bounds.left < innerWidth && bounds.top < innerHeight && !element.disabled && !element.readOnly &&
      !element.closest(':disabled, [inert], [aria-disabled="true"], [aria-hidden="true"]');
  });
  const check = () => {
    const control = usable();
    if (!control) return;
    // The first compositor surface can be empty while the onboarding wizard
    // replaces the navigation. Refresh the actual visible control until painted.
    if (performance.now() - lastCapture >= 160) {
      lastCapture = performance.now();
      const rect = control.getBoundingClientRect();
      const x = Math.max(0, Math.floor(rect.x));
      const y = Math.max(0, Math.floor(rect.y));
      const width = Math.min(256, Math.floor(Math.min(innerWidth, rect.right) - x));
      const height = Math.min(96, Math.floor(Math.min(innerHeight, rect.bottom) - y));
      if (width > 0 && height > 0) ipcRenderer.send('desktop:visible-control', id, { x, y, width, height });
    }
    if (scheduled) return;
    scheduled = true;
    requestAnimationFrame(() => requestAnimationFrame(() => {
      scheduled = false;
      if (!usable()) return;
      stop();
      ipcRenderer.send('desktop:usable-frame', id);
    }));
  };
  const observer = new MutationObserver(check);
  observer.observe(document.documentElement, { childList: true, subtree: true, attributes: true });
  document.addEventListener('visibilitychange', check);
  const retry = setInterval(check, 180);
  const timer = setTimeout(stop, 15000);
  function stop() {
    clearTimeout(timer);
    clearInterval(retry);
    observer.disconnect();
    document.removeEventListener('visibilitychange', check);
    ipcRenderer.removeListener('desktop:end-content-observation', end);
  }
  function end(_event, nonce) { if (nonce === id) stop(); }
  ipcRenderer.on('desktop:end-content-observation', end);
  check();
});
