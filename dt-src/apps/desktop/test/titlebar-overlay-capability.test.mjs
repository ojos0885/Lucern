import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { runInNewContext } from 'node:vm';

const main = readFileSync(new URL('../src/main.mjs', import.meta.url), 'utf8');
const preload = readFileSync(new URL('../src/learning-browser-preload.cjs', import.meta.url), 'utf8');

function fragment(start, end) {
  const from = main.indexOf(start);
  const to = main.indexOf(end, from);
  assert.ok(from >= 0 && to > from, 'Missing constructor fragment ' + start);
  return main.slice(from, to);
}

// Execute the actual constructor expressions with small test doubles. This
// exercises both recipients without starting the desktop runtime or updater.
function construct(platform, optIn) {
  const context = {
    process: { platform, env: { LUCERN_TITLE_BAR_OVERLAY: optIn } },
    WINDOWS: platform === 'win32',
    path, sourceDirectory: 'src', restoredBounds: { width: 1200, height: 800 },
    app: { getName: () => 'Lucern' }, BACKGROUND: { light: 'white' }, ui: { theme: 'light' },
    BrowserWindow: class { constructor(options) { this.options = options; } },
    WebContentsView: class { constructor(options) { this.options = options; } },
  };
  const config = fragment('const mainTitleBar =', 'function createContent(');
  const host = fragment('window = new BrowserWindow({', 'if (WINDOWS) {');
  const view = fragment('view = new WebContentsView({', 'view.setBackgroundColor');
  runInNewContext(config + host + view, context);
  const { webPreferences } = context.view.options;
  assert.equal(path.basename(webPreferences.preload), 'learning-browser-preload.cjs');
  assert.equal(webPreferences.sandbox, true);
  assert.equal(webPreferences.contextIsolation, true);
  assert.equal(webPreferences.nodeIntegration, false);
  return { options: context.window.options, argv: webPreferences.additionalArguments };
}

function expose(platform, argv) {
  const world = {};
  runInNewContext(preload, {
    process: { platform, argv, isMainFrame: true },
    require(id) {
      assert.equal(id, 'electron');
      return {
        contextBridge: { exposeInMainWorld: (key, value) => { world[key] = value; } },
        ipcRenderer: { on() {}, invoke: assert.fail },
      };
    },
    document: { addEventListener() {} },
  });
  assert.ok(Object.isFrozen(world.deeptutorDesktop));
  assert.equal(world.desktop.platform, world.deeptutorDesktop.platform);
  assert.equal(world.deeptutorDesktop.argv, undefined);
  assert.equal(typeof world.learningBrowser.command, 'function');
  return world.deeptutorDesktop;
}

for (const [platform, optIn, expectedStyle] of [
  ['win32', undefined, undefined],
  ['win32', '0', undefined],
  ['win32', '1', 'hidden'],
  ['darwin', '1', 'hiddenInset'],
]) {
  test('title bar matches content preload on ' + platform + ' with opt-in ' + (optIn ?? 'unset'), () => {
    const { options, argv } = construct(platform, optIn);
    assert.equal(options.titleBarStyle, expectedStyle);
    if (expectedStyle === 'hidden') assert.equal(options.titleBarOverlay.height, 44);
    else assert.equal(options.titleBarOverlay, undefined);
    assert.equal(argv.length, 1);
    const desktop = expose(platform, ['electron', '--unrelated', ...argv]);
    assert.equal(desktop.platform, platform);
    assert.equal(desktop.hasTitleBarOverlay, Boolean(options.titleBarOverlay));
  });
}

test('a missing, malformed or ambiguous capability never opts a native window into Overlay', () => {
  const flag = '--lucern-window=win32:';
  for (const argv of [undefined, [], [flag + 'yes'], [flag + 'true', flag + 'false'], [flag + 'true-extra']]) {
    const desktop = expose('win32', argv);
    assert.equal(desktop.platform, 'win32');
    assert.equal(desktop.hasTitleBarOverlay, false);
  }
});
