import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { mkdtemp, readFile, rm, stat } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import {
  computeDisplayCaptureSize,
  computeFloatingWidgetBounds,
  computePhysicalCropRect,
  computeVirtualDesktopBounds,
  mapVirtualSelectionToDisplay,
} from '../src/capture-geometry.mjs';
import { createCaptureManager } from '../src/capture-manager.mjs';
import {
  LATEX_DELIMITER_MODES,
  extractCoreLatex,
  formatLatexWithDelimiter,
  parseBtwSsePayload,
  recognizeCapturedImage,
} from '../src/capture-ocr.mjs';
import {
  DEFAULT_CAPTURE_SHORTCUT,
  createCaptureShortcutManager,
  formatShortcutLabel,
  normalizeCaptureAccelerator,
} from '../src/capture-shortcut.mjs';

test('capture-shortcut normalizes valid accelerators, rejects bare keys, detects conflicts, and persists rebindings with rollback', async t => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-boost5-shortcut-'));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const configFile = path.join(dir, 'desktop-os-config.json');

  assert.equal(normalizeCaptureAccelerator('ctrl+alt+s'), 'CommandOrControl+Alt+S');
  assert.equal(normalizeCaptureAccelerator('Shift+Ctrl+F9'), 'CommandOrControl+Shift+F9');
  assert.equal(normalizeCaptureAccelerator(''), '');
  assert.equal(normalizeCaptureAccelerator('S'), null);
  assert.equal(normalizeCaptureAccelerator('Escape'), null);
  assert.equal(normalizeCaptureAccelerator('Ctrl+A+B'), null);
  assert.equal(formatShortcutLabel('CommandOrControl+Alt+S', 'win32'), 'Ctrl+Alt+S');
  assert.equal(formatShortcutLabel('CommandOrControl+Alt+S', 'darwin'), '⌘⌥S');

  // Mock Electron globalShortcut where CommandOrControl+Alt+S is occupied by another OS app
  const registered = new Map();
  const occupied = new Set([DEFAULT_CAPTURE_SHORTCUT]);
  const conflicts = [];
  let triggers = 0;

  const mockGlobalShortcut = {
    isRegistered: acc => registered.has(acc) || occupied.has(acc),
    register: (acc, fn) => {
      if (occupied.has(acc)) return false;
      registered.set(acc, fn);
      return true;
    },
    unregister: acc => {
      registered.delete(acc);
    },
  };

  const mgr = createCaptureShortcutManager({
    globalShortcut: mockGlobalShortcut,
    configFile,
    platform: 'win32',
    onTrigger: () => { triggers += 1; },
    onConflict: detail => conflicts.push(detail),
  });

  // Initial default conflicts -> must NOT crash, must report conflict + suggestions
  const initState = await mgr.init();
  assert.equal(initState.registered, false);
  assert.equal(initState.conflict, true);
  assert.equal(conflicts.length, 1);
  assert.equal(conflicts[0].accelerator, DEFAULT_CAPTURE_SHORTCUT);
  assert.ok(conflicts[0].suggestions.length >= 2);

  // Rebind to available shortcut -> succeeds, triggers callback, persists to JSON
  const rebindOk = await mgr.setShortcut('Ctrl+Shift+S');
  assert.equal(rebindOk.ok, true);
  assert.equal(rebindOk.registered, true);
  assert.equal(rebindOk.conflict, false);
  assert.equal(rebindOk.displayLabel, 'Ctrl+Shift+S');
  registered.get('CommandOrControl+Shift+S')();
  assert.equal(triggers, 1);

  const persisted = JSON.parse(await readFile(configFile, 'utf8'));
  assert.equal(persisted.captureShortcut, 'CommandOrControl+Shift+S');

  // Rebinding to an occupied shortcut fails cleanly, rolls back to previous working shortcut,
  // and does NOT permanently poison status().conflict once rolled back to a working shortcut!
  occupied.add('Alt+Shift+S');
  const rebindConflict = await mgr.setShortcut('Alt+Shift+S');
  assert.equal(rebindConflict.ok, false);
  assert.equal(rebindConflict.error, 'shortcut_conflict');
  assert.equal(rebindConflict.conflict, true);
  assert.equal(rebindConflict.conflictDetail.accelerator, 'Alt+Shift+S');
  assert.equal(registered.has('CommandOrControl+Shift+S'), true);
  assert.equal(mgr.status().accelerator, 'CommandOrControl+Shift+S');
  assert.equal(mgr.status().registered, true);
  assert.equal(mgr.status().conflict, false);

  // Disable shortcut cleanly and verify persistence
  const disabled = await mgr.setShortcut('');
  assert.equal(disabled.ok, true);
  assert.equal(disabled.enabled, false);
  assert.equal(registered.size, 0);

  mgr.dispose();
});

test('capture-geometry computes exact physical crop rects across 100%, 125%, 150%, 200% multi-monitor DPI scales', () => {
  const displays = [
    { id: 1, bounds: { x: -1536, y: 0, width: 1536, height: 864 }, workArea: { x: -1536, y: 0, width: 1536, height: 824 }, scaleFactor: 1.25 },
    { id: 2, bounds: { x: 0, y: 0, width: 1920, height: 1080 }, workArea: { x: 0, y: 0, width: 1920, height: 1040 }, scaleFactor: 1.0 },
    { id: 3, bounds: { x: 1920, y: 0, width: 1280, height: 720 }, workArea: { x: 1920, y: 0, width: 1280, height: 680 }, scaleFactor: 1.5 },
    { id: 4, bounds: { x: 3200, y: 0, width: 1920, height: 1080 }, workArea: { x: 3200, y: 0, width: 1920, height: 1040 }, scaleFactor: 2.0 },
  ];

  const vBounds = computeVirtualDesktopBounds(displays);
  assert.deepEqual(vBounds, { x: -1536, y: 0, width: 6656, height: 1080 });

  for (const display of displays) {
    const capSize = computeDisplayCaptureSize(display);
    assert.equal(capSize.width, Math.round(display.bounds.width * display.scaleFactor));
    assert.equal(capSize.height, Math.round(display.bounds.height * display.scaleFactor));

    const crop = computePhysicalCropRect(
      { x: 100, y: 80, width: 200, height: 120 },
      display,
      { width: capSize.width, height: capSize.height },
    );
    assert.equal(crop.x, Math.round(100 * display.scaleFactor));
    assert.equal(crop.y, Math.round(80 * display.scaleFactor));
    assert.equal(crop.width, Math.round(200 * display.scaleFactor));
    assert.equal(crop.height, Math.round(120 * display.scaleFactor));
  }

  // Reverse drag and tiny accidental click rejection
  const reverseCrop = computePhysicalCropRect(
    { startX: 300, startY: 200, endX: 100, endY: 80 },
    displays[3],
    { width: 3840, height: 2160 },
  );
  assert.deepEqual({ x: reverseCrop.x, y: reverseCrop.y, width: reverseCrop.width, height: reverseCrop.height }, {
    x: 200, y: 160, width: 400, height: 240,
  });
  assert.equal(computePhysicalCropRect({ x: 10, y: 10, width: 3, height: 3 }, displays[1]), null);

  // Negative coordinate secondary display virtual mapping
  const mapped = mapVirtualSelectionToDisplay({ x: -1000, y: 100, width: 300, height: 200 }, displays);
  assert.equal(mapped.display.id, 1);
  assert.deepEqual(mapped.localRect, { x: 536, y: 100, width: 300, height: 200 });

  // Floating result widget never clips past bottom-right workArea edge
  const widget = computeFloatingWidgetBounds({ x: 1850, y: 980, width: 60, height: 50 }, displays[1], { width: 440, height: 348 });
  assert.ok(widget.x + widget.width <= displays[1].workArea.width - 12);
  assert.ok(widget.y >= 12 && widget.y + widget.height <= displays[1].workArea.height - 12);
});

test('capture-ocr formats 4 LaTeX delimiter modes, parses SSE OCR responses, and degrades gracefully offline', async t => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-boost5-ocr-'));
  t.after(() => rm(dir, { recursive: true, force: true }));

  assert.equal(extractCoreLatex('```latex\n$$\\int_0^1 x^2\\,dx = \\frac{1}{3}$$\n```'), '\\int_0^1 x^2\\,dx = \\frac{1}{3}');
  assert.equal(LATEX_DELIMITER_MODES.length, 4);
  assert.equal(formatLatexWithDelimiter('E = mc^2', 'inline-dollar'), '$E = mc^2$');
  assert.equal(formatLatexWithDelimiter('E = mc^2', 'block-dollar'), '$$E = mc^2$$');
  assert.equal(formatLatexWithDelimiter('E = mc^2', 'inline-paren'), '\\(E = mc^2\\)');
  assert.equal(formatLatexWithDelimiter('E = mc^2', 'block-bracket'), '\\[E = mc^2\\]');

  const sseSample = [
    'event: delta',
    'data: {"text":"$$\\\\nabla \\\\cdot E = "}',
    '',
    'event: delta',
    'data: {"text":"\\\\frac{\\\\rho}{\\\\varepsilon_0}$$"}',
    '',
    'event: done',
    'data: {"status":"ok","answer":"$$\\\\nabla \\\\cdot E = \\\\frac{\\\\rho}{\\\\varepsilon_0}$$"}',
    '',
  ].join('\n');
  const parsed = parseBtwSsePayload(sseSample);
  assert.equal(parsed.donePayload.status, 'ok');

  const pngBytes = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0x01]);

  // 1. Successful OCR recognition via mocked local backend SSE
  const ocrOk = await recognizeCapturedImage({
    pngBuffer: pngBytes,
    backendOrigin: 'http://127.0.0.1:8001',
    runtimeHome: dir,
    fetchImpl: async () => ({ ok: true, status: 200, text: async () => sseSample }),
  });
  assert.equal(ocrOk.ok, true);
  assert.equal(ocrOk.fallback, false);
  assert.equal(ocrOk.coreLatex, '\\nabla \\cdot E = \\frac{\\rho}{\\varepsilon_0}');
  assert.equal(ocrOk.latex, '$\\nabla \\cdot E = \\frac{\\rho}{\\varepsilon_0}$');
  assert.ok(ocrOk.savedPath);
  assert.ok((await stat(ocrOk.savedPath)).size === pngBytes.length);

  // 2. Unconfigured LLM graceful fallback
  const noLlm = await recognizeCapturedImage({
    pngBuffer: pngBytes,
    backendOrigin: 'http://127.0.0.1:8001',
    runtimeHome: dir,
    fetchImpl: async () => ({
      ok: true,
      status: 200,
      text: async () => 'event: done\ndata: {"status":"no_llm_configured","answer":""}\n\n',
    }),
  });
  assert.equal(noLlm.ok, false);
  assert.equal(noLlm.fallback, true);
  assert.equal(noLlm.reason, 'no_llm_configured');
  assert.ok(noLlm.savedPath);

  // 2b. Backend prebaked_offline reply (no real VLM OCR) MUST degrade to offline_fallback, never copy prose as LaTeX!
  const prebaked = await recognizeCapturedImage({
    pngBuffer: pngBytes,
    backendOrigin: 'http://127.0.0.1:8001',
    runtimeHome: dir,
    fetchImpl: async () => ({
      ok: true,
      status: 200,
      text: async () => 'event: done\ndata: {"status":"ok","source":"prebaked_offline","answer":"Offline study hint"}\n\n',
    }),
  });
  assert.equal(prebaked.ok, false);
  assert.equal(prebaked.fallback, true);
  assert.equal(prebaked.reason, 'no_llm_configured');

  // 3. Offline / network failure graceful fallback (never throws)
  const offline = await recognizeCapturedImage({
    pngBuffer: pngBytes,
    backendOrigin: 'http://127.0.0.1:8001',
    runtimeHome: dir,
    fetchImpl: async () => { throw new Error('ECONNREFUSED'); },
  });
  assert.equal(offline.ok, false);
  assert.equal(offline.fallback, true);
  assert.equal(offline.reason, 'backend_offline');
  assert.ok(offline.savedPath);
});

test('capture-manager creates on-demand windows, releases nativeImage buffers immediately, auto-copies LaTeX, and respects pin/blur/handoff', async () => {
  const createdWindows = [];
  const ipcListeners = new Map();
  const ipcHandlers = new Map();
  let clipboardText = '';
  let mainFocusCount = 0;
  const mainNavigated = [];
  const mainSent = [];
  const fakePng = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 1, 2, 3, 4]);

  class MockBrowserWindow extends EventEmitter {
    constructor(opts) {
      super();
      this.opts = opts;
      this.destroyed = false;
      this.sent = [];
      this.webContents = {
        send: (ch, payload) => this.sent.push({ ch, payload }),
        setWindowOpenHandler: () => {},
        isDestroyed: () => this.destroyed,
      };
      createdWindows.push(this);
    }
    setMenu() {}
    setBounds(b) { this.appliedBounds = b; }
    setAlwaysOnTop() {}
    async loadFile() {}
    show() {}
    focus() {}
    isDestroyed() { return this.destroyed; }
    destroy() {
      if (this.destroyed) return;
      this.destroyed = true;
      this.emit('closed');
    }
  }

  const removedHandlers = [];
  const mockIpcMain = {
    on: (ch, fn) => ipcListeners.set(ch, fn),
    removeListener: ch => { ipcListeners.delete(ch); },
    handle: (ch, fn) => ipcHandlers.set(ch, fn),
    removeHandler: ch => { ipcHandlers.delete(ch); removedHandlers.push(ch); },
  };

  let lastCropRect = null;
  const mockThumbnail = {
    getSize: () => ({ width: 2400, height: 1350 }),
    toDataURL: () => 'data:image/png;base64,AA==',
    crop: rect => {
      lastCropRect = rect;
      return { toPNG: () => fakePng };
    },
  };

  const mgr = createCaptureManager({
    BrowserWindow: MockBrowserWindow,
    screen: {
      getAllDisplays: () => [{ id: 10, bounds: { x: 0, y: 0, width: 1920, height: 1080 }, workArea: { x: 0, y: 0, width: 1920, height: 1040 }, scaleFactor: 1.25 }],
      getCursorScreenPoint: () => ({ x: 100, y: 100 }),
      getDisplayNearestPoint: () => ({ id: 10 }),
    },
    desktopCapturer: {
      getSources: async () => [{ display_id: '10', thumbnail: mockThumbnail }],
    },
    clipboard: {
      writeText: text => { clipboardText = text; },
      writeImage: () => {},
    },
    nativeImage: { createFromBuffer: buf => ({ buf }) },
    ipcMain: mockIpcMain,
    getTargetWebContents: () => ({ isDestroyed: () => false, send: (ch, p) => mainSent.push({ ch, p }) }),
    focusMainWindow: () => { mainFocusCount += 1; },
    navigateMainWindow: route => mainNavigated.push(route),
    recognizeFn: async () => ({
      ok: true,
      mode: 'ocr',
      fallback: false,
      coreLatex: 'a^2 + b^2 = c^2',
      latex: '$a^2 + b^2 = c^2$',
      savedPath: 'D:\\workspace\\captures\\snip.png',
    }),
  });

  // Idle baseline: zero windows, zero retained buffers
  assert.deepEqual(mgr.stats(), {
    active: false,
    overlayWindowCount: 0,
    hasResultWindow: false,
    retainedScreenCaptureCount: 0,
    retainedPngBytes: 0,
    pinned: false,
  });

  // Start capture -> 1 overlay created with explicit mixed-DPI setBounds
  const started = await mgr.startCapture();
  assert.equal(started.ok, true);
  assert.equal(mgr.stats().overlayWindowCount, 1);
  const overlayWin = createdWindows[0];
  assert.deepEqual(overlayWin.appliedBounds, { x: 0, y: 0, width: 1920, height: 1080 });

  // External overlay close (e.g. Alt+F4) MUST reset active & release screen captures (no permanent deadlock!)
  overlayWin.destroy();
  assert.equal(mgr.stats().active, false);
  assert.equal(mgr.stats().retainedScreenCaptureCount, 0);

  // Start capture again cleanly after Alt+F4 close
  const started2 = await mgr.startCapture();
  assert.equal(started2.ok, true);
  const overlayWin2 = createdWindows[1];

  // Simulate drag selection -> overlay destroyed & full-screen nativeImage released immediately!
  await mgr.handleSelectionPayload({ displayId: 10, rect: { x: 100, y: 80, width: 200, height: 100 } });
  assert.equal(overlayWin2.isDestroyed(), true);
  assert.equal(mgr.stats().overlayWindowCount, 0);
  assert.equal(mgr.stats().retainedScreenCaptureCount, 0);
  assert.equal(mgr.stats().hasResultWindow, true);
  assert.deepEqual({ x: lastCropRect.x, y: lastCropRect.y, width: lastCropRect.width, height: lastCropRect.height }, {
    x: 125, y: 100, width: 250, height: 125,
  });
  // Auto-copied on OCR success!
  assert.equal(clipboardText, '$a^2 + b^2 = c^2$');

  const resultWin = createdWindows[2];
  assert.ok(resultWin.appliedBounds, 'openResultWidget must call setBounds post-construct for mixed-DPI displays');
  assert.deepEqual(resultWin.appliedBounds, {
    x: resultWin.opts.x,
    y: resultWin.opts.y,
    width: resultWin.opts.width,
    height: resultWin.opts.height,
  });
  const doneMsg = resultWin.sent.find(m => m.ch === 'capture-result:update' && m.payload.phase === 'done');
  assert.equal(doneMsg.payload.autoCopied, true);
  assert.equal(doneMsg.payload.formattedByMode['block-bracket'], '\\[a^2 + b^2 = c^2\\]');

  // Pin prevents blur auto-dismiss
  await ipcHandlers.get('capture-result:pin')({ sender: resultWin.webContents }, true);
  assert.equal(mgr.stats().pinned, true);
  resultWin.emit('blur');
  await new Promise(r => setTimeout(r, 160));
  assert.equal(resultWin.isDestroyed(), false);

  // Send to Lucern focuses main window, navigates /chat, destroys result widget, and frees PNG buffer!
  const sendRes = await ipcHandlers.get('capture-result:send-to-lucern')(
    { sender: resultWin.webContents },
    { latex: '$$a^2 + b^2 = c^2$$', coreLatex: 'a^2 + b^2 = c^2', delimiterMode: 'block-dollar', fallback: false },
  );
  assert.equal(sendRes.ok, true);
  assert.equal(mainFocusCount, 1);
  assert.deepEqual(mainNavigated, ['/chat']);
  assert.equal(mainSent[0].ch, 'desktop:capture-handoff');
  assert.equal(resultWin.isDestroyed(), true);
  assert.equal(mgr.stats().retainedPngBytes, 0);
  assert.equal(mgr.consumePendingHandoff().latex, '$$a^2 + b^2 = c^2$$');
  assert.equal(mgr.consumePendingHandoff(), null);

  mgr.dispose();
  assert.equal(ipcListeners.size, 0, 'dispose must clean up ipcMain listeners');
  assert.ok(removedHandlers.includes('capture-result:send-to-lucern'));
});

test('capture-manager re-applies result widget bounds on negative-coordinate secondary mixed-DPI display and overlay CSS avoids double-dimming', async () => {
  const cssPath = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../src/capture-overlay.css');
  const overlayCss = await readFile(cssPath, 'utf8');
  const selectionBlock = overlayCss.match(/\.selection\s*\{[\s\S]*?\}/)?.[0] || '';
  assert.ok(selectionBlock, 'capture-overlay.css must define .selection');
  assert.doesNotMatch(
    selectionBlock,
    /box-shadow\s*:\s*0\s+0\s+0\s+9999px/i,
    '.selection must not add a second fullscreen dim box-shadow on top of canvas dimming',
  );

  const createdWindows = [];
  class MockBrowserWindow extends EventEmitter {
    constructor(opts) {
      super();
      this.opts = opts;
      this.destroyed = false;
      this.appliedBounds = null;
      this.webContents = {
        send: () => {},
        setWindowOpenHandler: () => {},
        isDestroyed: () => this.destroyed,
      };
      createdWindows.push(this);
    }
    setMenu() {}
    setBounds(b) { this.appliedBounds = b; }
    setAlwaysOnTop() {}
    async loadFile() {}
    show() {}
    focus() {}
    isDestroyed() { return this.destroyed; }
    destroy() {
      if (this.destroyed) return;
      this.destroyed = true;
      this.emit('closed');
    }
  }

  const secondaryDisplay = {
    id: 22,
    bounds: { x: -1536, y: 0, width: 1536, height: 864 },
    workArea: { x: -1536, y: 0, width: 1536, height: 824 },
    scaleFactor: 1.5,
  };
  const fakePng = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 9, 8, 7]);
  const mgr = createCaptureManager({
    BrowserWindow: MockBrowserWindow,
    screen: {
      getAllDisplays: () => [secondaryDisplay],
      getCursorScreenPoint: () => ({ x: -800, y: 200 }),
      getDisplayNearestPoint: () => secondaryDisplay,
    },
    desktopCapturer: {
      getSources: async () => [{
        display_id: '22',
        thumbnail: {
          getSize: () => ({ width: 2304, height: 1296 }),
          crop: () => ({ toPNG: () => fakePng }),
        },
      }],
    },
    ipcMain: { on: () => {}, removeListener: () => {}, handle: () => {}, removeHandler: () => {} },
    recognizeFn: async () => ({ ok: false, fallback: true, reason: 'backend_offline', savedPath: '' }),
  });

  await mgr.startCapture();
  await mgr.handleSelectionPayload({ displayId: 22, rect: { x: 200, y: 120, width: 300, height: 160 } });

  const resultWin = createdWindows[1];
  assert.ok(resultWin?.appliedBounds, 'secondary-display result widget must call setBounds post-construct');
  assert.ok(
    resultWin.appliedBounds.x >= secondaryDisplay.workArea.x
      && resultWin.appliedBounds.x + resultWin.appliedBounds.width <= secondaryDisplay.workArea.x + secondaryDisplay.workArea.width,
    'result widget appliedBounds must stay within negative-coordinate secondary workArea',
  );
  assert.deepEqual(resultWin.appliedBounds, {
    x: resultWin.opts.x,
    y: resultWin.opts.y,
    width: resultWin.opts.width,
    height: resultWin.opts.height,
  });
  mgr.dispose();
});

test('capture-manager fails closed on zero screen sources and cleans up send-to-lucern did-finish-load listener/timer cleanly', async () => {
  const overlayJsPath = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../src/capture-overlay.js');
  const overlayJs = await readFile(overlayJsPath, 'utf8');
  assert.match(overlayJs, /addEventListener\(\s*['"]resize['"]/);
  assert.match(overlayJs, /addEventListener\(\s*['"]pointercancel['"]/);

  // 1. Zero screen sources must NOT trap the user in a blank fullscreen overlay
  let overlayConstructed = 0;
  class CountingWindow extends EventEmitter {
    constructor(opts) {
      super();
      overlayConstructed += 1;
      this.opts = opts;
      this.destroyed = false;
      this.webContents = { send: () => {}, setWindowOpenHandler: () => {}, isDestroyed: () => this.destroyed };
    }
    setMenu() {}
    setBounds() {}
    setAlwaysOnTop() {}
    async loadFile() {}
    show() {}
    focus() {}
    isDestroyed() { return this.destroyed; }
    destroy() { this.destroyed = true; this.emit('closed'); }
  }
  const emptyMgr = createCaptureManager({
    BrowserWindow: CountingWindow,
    screen: { getAllDisplays: () => [{ id: 1, bounds: { x: 0, y: 0, width: 1920, height: 1080 }, scaleFactor: 1 }] },
    desktopCapturer: { getSources: async () => [] },
    ipcMain: { on: () => {}, removeListener: () => {}, handle: () => {}, removeHandler: () => {} },
  });
  const emptyRes = await emptyMgr.startCapture();
  assert.equal(emptyRes.ok, false);
  assert.equal(emptyRes.reason, 'no_screen_sources');
  assert.equal(overlayConstructed, 0);
  assert.equal(emptyMgr.stats().active, false);
  emptyMgr.dispose();

  // 2. send-to-lucern registers did-finish-load BEFORE navigateMainWindow and cleans listener on fallback timer
  const ipcHandlers = new Map();
  const sent = [];
  let listenerCountAtNav = -1;
  const targetWc = Object.assign(new EventEmitter(), {
    isDestroyed: () => false,
    getURL: () => 'http://127.0.0.1:3782/learning/reading/rw_1',
    send: (ch, payload) => sent.push({ ch, payload }),
  });
  const fakePng = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 1, 2, 3]);
  const created = [];
  class MockWin extends CountingWindow {
    constructor(opts) {
      super(opts);
      created.push(this);
    }
  }
  const mgr = createCaptureManager({
    BrowserWindow: MockWin,
    screen: {
      getAllDisplays: () => [{ id: 1, bounds: { x: 0, y: 0, width: 1920, height: 1080 }, workArea: { x: 0, y: 0, width: 1920, height: 1040 }, scaleFactor: 1 }],
      getCursorScreenPoint: () => ({ x: 10, y: 10 }),
      getDisplayNearestPoint: () => ({ id: 1 }),
    },
    desktopCapturer: {
      getSources: async () => [{ display_id: '1', thumbnail: { getSize: () => ({ width: 1920, height: 1080 }), crop: () => ({ toPNG: () => fakePng }) } }],
    },
    ipcMain: {
      on: () => {},
      removeListener: () => {},
      handle: (ch, fn) => ipcHandlers.set(ch, fn),
      removeHandler: ch => ipcHandlers.delete(ch),
    },
    getTargetWebContents: () => targetWc,
    navigateMainWindow: () => {
      listenerCountAtNav = targetWc.listenerCount('did-finish-load');
      return true;
    },
    handoffDeliveryTimeoutMs: 30,
    recognizeFn: async () => ({ ok: true, coreLatex: 'x=1', latex: '$x=1$', fallback: false, savedPath: '' }),
  });

  await mgr.startCapture();
  await mgr.handleSelectionPayload({ displayId: 1, rect: { x: 10, y: 10, width: 100, height: 60 } });
  const resultWin = created[1];
  await ipcHandlers.get('capture-result:send-to-lucern')({ sender: resultWin.webContents }, { latex: '$x=1$', coreLatex: 'x=1' });
  assert.equal(listenerCountAtNav, 1, 'did-finish-load listener must be registered BEFORE navigateMainWindow');
  assert.equal(sent.length, 0, 'must wait for did-finish-load or fallback timer');
  await new Promise(r => setTimeout(r, 60));
  assert.equal(sent.length, 1);
  assert.equal(targetWc.listenerCount('did-finish-load'), 0, 'fallback timer must clean up did-finish-load listener');
  mgr.dispose();
});

test('idle desktop-os controllers stay far below the 25 MB memory redline', () => {
  const heapBefore = process.memoryUsage().heapUsed;
  const shortcutMgr = createCaptureShortcutManager({ globalShortcut: { register: () => true, unregister: () => {}, isRegistered: () => false } });
  const captureMgr = createCaptureManager({});
  const heapDeltaMb = (process.memoryUsage().heapUsed - heapBefore) / (1024 * 1024);
  assert.ok(heapDeltaMb < 25, `Expected idle heap increment < 25 MB, measured ${heapDeltaMb.toFixed(2)} MB`);
  assert.equal(captureMgr.stats().overlayWindowCount, 0);
  assert.equal(captureMgr.stats().retainedPngBytes, 0);
  shortcutMgr.dispose();
  captureMgr.dispose();
});
