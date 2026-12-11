import test from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import os from 'node:os';
import path from 'node:path';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';

import {
  attachWindowBoundsPersistence,
  DEFAULT_WINDOW_BOUNDS,
  loadWindowBounds,
  resolveNativeThemeSource,
  resolveRestoredBounds,
  saveWindowBounds,
} from '../src/window-bounds.mjs';

test('resolveRestoredBounds keeps valid on-screen bounds and clamps minimum size', () => {
  const displays = [{ workArea: { x: 0, y: 0, width: 1920, height: 1040 } }];
  const restored = resolveRestoredBounds(
    { x: 100, y: 60, width: 600, height: 400, maximized: true },
    displays,
  );
  assert.deepEqual(restored, { x: 100, y: 60, width: 900, height: 620, maximized: true });
});

test('resolveRestoredBounds resets off-screen secondary monitor coordinates safely', () => {
  const displays = [{ workArea: { x: 0, y: 0, width: 1440, height: 900 } }];
  const restored = resolveRestoredBounds(
    { x: 2600, y: 200, width: 1360, height: 920, maximized: false },
    displays,
  );
  assert.equal(restored.x, undefined);
  assert.equal(restored.y, undefined);
  assert.equal(restored.width, 1360);
  assert.equal(restored.height, 900);
});

test('resolveNativeThemeSource maps Lucern palettes cleanly for Windows titlebar sync', () => {
  assert.equal(resolveNativeThemeSource('dark'), 'dark');
  assert.equal(resolveNativeThemeSource('obsidian'), 'dark');
  assert.equal(resolveNativeThemeSource('light'), 'light');
  assert.equal(resolveNativeThemeSource('paper'), 'light');
  assert.equal(resolveNativeThemeSource('gemini'), 'light');
  assert.equal(resolveNativeThemeSource('glacier'), 'light');
  assert.equal(resolveNativeThemeSource('snow'), 'light');
  assert.equal(resolveNativeThemeSource('system'), 'system');
  assert.equal(resolveNativeThemeSource(undefined), 'light');
});

test('saveWindowBounds and loadWindowBounds roundtrip atomically', async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-bounds-'));
  const file = path.join(dir, 'window-bounds.json');
  try {
    const empty = await loadWindowBounds(file, []);
    assert.deepEqual(empty, DEFAULT_WINDOW_BOUNDS);
    await saveWindowBounds(file, { x: 120, y: 80, width: 1400, height: 880, maximized: false });
    const loaded = await loadWindowBounds(file, [{ workArea: { x: 0, y: 0, width: 1920, height: 1080 } }]);
    assert.deepEqual(loaded, { x: 120, y: 80, width: 1400, height: 880, maximized: false });
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('attachWindowBoundsPersistence ignores pre-handoff events so deferred maximize is not clobbered', async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-bounds-guard-'));
  const file = path.join(dir, 'window-bounds.json');
  try {
    await saveWindowBounds(file, { x: 100, y: 50, width: 1400, height: 900, maximized: true });
    let handoffDone = false;
    let maximized = false;
    const fakeWin = new EventEmitter();
    fakeWin.isDestroyed = () => false;
    fakeWin.isMaximized = () => maximized;
    fakeWin.getBounds = () => ({ x: 100, y: 50, width: 1400, height: 900 });
    fakeWin.getNormalBounds = () => ({ x: 100, y: 50, width: 1400, height: 900 });

    attachWindowBoundsPersistence(fakeWin, file, { shouldPersist: () => handoffDone });
    // Before handoff completes, hidden/pre-paint resize or close must NOT overwrite maximized:true.
    fakeWin.emit('resize');
    fakeWin.emit('close');
    await new Promise(resolve => setTimeout(resolve, 320));
    const stillMaximized = await loadWindowBounds(file, [{ workArea: { x: 0, y: 0, width: 1920, height: 1080 } }]);
    assert.equal(stillMaximized.maximized, true);

    // Once handoff completes, user unmaximize is persisted normally.
    handoffDone = true;
    maximized = false;
    fakeWin.emit('unmaximize');
    await new Promise(resolve => setTimeout(resolve, 60));
    const afterHandoff = await loadWindowBounds(file, [{ workArea: { x: 0, y: 0, width: 1920, height: 1080 } }]);
    assert.equal(afterHandoff.maximized, false);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('desktop hosts defer Windows maximize until splash handoff and hide pre-paint showInactive at opacity 0', async () => {
  const srcDir = path.dirname(fileURLToPath(new URL('../src/window-bounds.mjs', import.meta.url)));
  for (const name of ['attached.mjs', 'main.mjs']) {
    const source = await readFile(path.join(srcDir, name), 'utf8');
    assert.match(source, /pendingMaximize/, `${name} should defer Windows maximize until revealMainWindow`);
    assert.match(source, /opacity:\s*0/, `${name} should start hidden main window at opacity 0 on Windows`);
    assert.match(source, /window\.setOpacity\?\.\(1\)/, `${name} should restore opacity 1 on revealMainWindow`);
    assert.doesNotMatch(
      source,
      /if\s*\(\s*restoredBounds\.maximized\s*\)\s*window\.maximize\(\)/,
      `${name} must not call window.maximize() immediately on Windows hidden BrowserWindow`,
    );
  }
});

test('desktop hosts eliminate splash flicker, sync theme before first paint, and settle maximized bounds before reveal', async () => {
  const srcDir = path.dirname(fileURLToPath(new URL('../src/window-bounds.mjs', import.meta.url)));
  const attachedSrc = await readFile(path.join(srcDir, 'attached.mjs'), 'utf8');
  const mainSrc = await readFile(path.join(srcDir, 'main.mjs'), 'utf8');
  const indexHtml = await readFile(path.join(srcDir, 'index.html'), 'utf8');
  const rendererJs = await readFile(path.join(srcDir, 'renderer.js'), 'utf8');
  const shellCss = await readFile(path.join(srcDir, 'shell.css'), 'utf8');
  const launcherSplash = await readFile(
    path.resolve(srcDir, '../platforms/windows-x64/local-launcher/splash.html'),
    'utf8',
  );

  for (const [name, source] of [['attached.mjs', attachedSrc], ['main.mjs', mainSrc]]) {
    assert.match(source, /isWindowsBrandSplashEnabled/, `${name} must gate Win32 GDI splash behind opt-in flag`);
    assert.match(source, /waitForSettledFrame/, `${name} must wait for maximized resize/frame settle before opacity 1`);
    assert.match(source, /setTimeout\([\s\S]*?closing\.destroy\(\)/, `${name} should delay splashWindow destruction after main reveal`);
    const whenReadyIdx = source.indexOf('app.whenReady().then');
    const splashWinIdx = source.indexOf('splashWindow = new BrowserWindow', whenReadyIdx);
    const proxyOrAppearanceIdx = name === 'attached.mjs'
      ? source.indexOf('await appearance()', whenReadyIdx)
      : source.indexOf('await coreSession.setProxy', whenReadyIdx);
    assert.ok(whenReadyIdx >= 0 && splashWinIdx > whenReadyIdx && splashWinIdx < proxyOrAppearanceIdx,
      `${name} must create splashWindow at the top of app.whenReady() before async setup`);
  }

  assert.match(attachedSrc, /backgroundColor:\s*'#FDFBF7'/);
  assert.match(mainSrc, /backgroundColor:\s*BACKGROUND\[ui\.theme\]/);
  assert.match(mainSrc, /buildShellURL\(ui\.theme,\s*ui\.language\)/);
  assert.match(mainSrc, /isShellURL\(event\.senderFrame\.url\)/);

  const scriptIdx = indexHtml.indexOf('<script src="renderer.js"></script>');
  const cssIdx = indexHtml.indexOf('<link rel="stylesheet" href="shell.css">');
  assert.ok(scriptIdx >= 0 && cssIdx > scriptIdx, 'index.html must load renderer.js before shell.css for sync theme');
  assert.match(rendererJs, /new URLSearchParams\(window\.location\.search\)/);
  assert.match(rendererJs, /root\.dataset\.theme\s*=\s*initialTheme/);

  for (const [label, cssDoc] of [['shell.css', shellCss], ['splash.html', launcherSplash]]) {
    for (const anim of ['settle', 'orbitReveal', 'ringDraw', 'leafLeft', 'leafRight', 'textReveal']) {
      assert.doesNotMatch(cssDoc, new RegExp(`@keyframes\\s+${anim}\\b`), `${label} must not run entrance @keyframes ${anim}`);
    }
  }
});
