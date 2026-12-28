import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';
import { test } from 'node:test';
import {
  afterDesktopContentPaint,
  DESKTOP_SETTLING_SELECTOR,
  DESKTOP_USABLE_SELECTOR,
} from '../src/content-ready.mjs';

test('DESKTOP_USABLE_SELECTOR covers both chat composers and non-input learning/reading shells', () => {
  assert.ok(DESKTOP_USABLE_SELECTOR.includes('textarea'));
  assert.ok(DESKTOP_USABLE_SELECTOR.includes('[data-app-ready="true"]'));
  assert.ok(DESKTOP_USABLE_SELECTOR.includes('main.dt-app-main :is(button, a[href], input)'));
  assert.ok(DESKTOP_USABLE_SELECTOR.includes('.dt-app-main main'));
  assert.ok(DESKTOP_USABLE_SELECTOR.includes('[data-reading-workspace]'));
});

test('afterDesktopContentPaint resolves immediately without 4000ms timeout when [data-app-ready="true"] is painted', async () => {
  let scheduledTimeoutMs = null;
  let cleared = false;

  const contents = {
    isDestroyed: () => false,
    executeJavaScript: async code => {
      const ctx = vm.createContext({
        innerWidth: 1200, innerHeight: 800,
        getComputedStyle: () => ({ visibility: 'visible', opacity: '1' }),
        document: {
          documentElement: {},
          elementFromPoint: () => 'visible control',
          querySelectorAll: selector => {
            assert.equal(selector, DESKTOP_USABLE_SELECTOR);
            return [{ contains: node => node === 'visible control', getBoundingClientRect: () => ({ left: 10, top: 20, right: 100, bottom: 60, width: 90, height: 40 }), closest: () => null, disabled: false, readOnly: false }];
          },
        },
        MutationObserver: class {
          observe() {}
          disconnect() {}
        },
        requestAnimationFrame: fn => setImmediate(fn),
        setTimeout: (_fn, ms) => {
          scheduledTimeoutMs = ms;
          return 99;
        },
        clearTimeout: id => {
          if (id === 99) cleared = true;
        },
      });
      return vm.runInContext(code, ctx);
    },
  };

  await afterDesktopContentPaint(contents);
  assert.equal(scheduledTimeoutMs, 4000);
  assert.equal(cleared, true);
});

function parkedControl({ pixels, settling = false, covered = false, disabled = false, onCapture } = {}) {
  const captures = [];
  const control = {
    contains: hit => hit === control, closest: () => null, disabled,
    getBoundingClientRect: () => ({ left: -8, top: 20, right: 420, bottom: 148, width: 428, height: 128 }),
  };
  const ctx = vm.createContext({
    innerWidth: 1200, innerHeight: 800, setTimeout, clearTimeout,
    requestAnimationFrame() {},
    MutationObserver: class { observe() {} disconnect() {} },
    getComputedStyle: () => ({ display: 'block', visibility: 'visible', opacity: '1' }),
    document: {
      hidden: false, documentElement: {},
      elementFromPoint: () => covered ? {} : control,
      querySelector: selector => selector === DESKTOP_SETTLING_SELECTOR && settling ? {} : null,
      querySelectorAll: selector => selector === DESKTOP_USABLE_SELECTOR ? [control] : [],
    },
  });
  return {
    captures, isDestroyed: () => false,
    executeJavaScript: async code => vm.runInContext(code, ctx),
    capturePage: async rect => {
      captures.push({ ...rect });
      settling = onCapture?.() ?? settling;
      return { toBitmap: () => pixels };
    },
  };
}

test('a visible WebContentsView with parked rAF verifies actual control pixels in under a second', async () => {
  const contents = parkedControl({ pixels: Buffer.from([255, 255, 255, 255, 32, 32, 32, 255]) });
  const start = performance.now();
  assert.equal(await afterDesktopContentPaint(contents, 1500), true);
  assert.ok(performance.now() - start < 1000);
  // Exclude the page-colored fringe introduced by fractional Windows scaling.
  assert.deepEqual(contents.captures, [{ x: 2, y: 22, width: 252, height: 92 }]);
});

test('parked rAF rejects blank, solid, transparent, obscured, disabled or settling controls', async () => {
  const painted = Buffer.from([255, 255, 255, 255, 32, 32, 32, 255]);
  const cases = [
    { pixels: Buffer.alloc(0) }, { pixels: Buffer.alloc(16, 255) },
    { pixels: Buffer.from([0, 0, 0, 0, 32, 32, 32, 255]) },
    { pixels: painted, onCapture: () => true },
    { pixels: painted, covered: true }, { pixels: painted, settling: true }, { pixels: painted, disabled: true },
  ];
  await Promise.all(cases.map(async options => {
    const contents = parkedControl(options);
    assert.equal(await afterDesktopContentPaint(contents, 650), false);
    assert.equal(contents.captures.length > 0, !(options.covered || options.settling || options.disabled));
  }));
});

test('afterDesktopContentPaint defers handoff while first-run onboarding readiness is settling', async () => {
  let pending = true;
  let observerCallback = null;
  let resolved = false;

  const contents = {
    isDestroyed: () => false,
    executeJavaScript: async code => {
      const ctx = vm.createContext({
        innerWidth: 1200, innerHeight: 800,
        getComputedStyle: () => ({ visibility: 'visible', opacity: '1' }),
        document: {
          documentElement: {},
          elementFromPoint: () => 'visible control',
          querySelector: () => (pending ? {} : null),
          querySelectorAll: () => [{
            contains: node => node === 'visible control',
            getBoundingClientRect: () => ({ left: 10, top: 20, right: 100, bottom: 60, width: 90, height: 40 }),
            closest: () => null,
            disabled: false,
            readOnly: false,
          }],
        },
        MutationObserver: class {
          constructor(cb) { observerCallback = cb; }
          observe() {}
          disconnect() {}
        },
        requestAnimationFrame: fn => setImmediate(fn),
        setTimeout: () => 99,
        clearTimeout: () => {},
      });
      return vm.runInContext(code, ctx);
    },
  };

  const promise = afterDesktopContentPaint(contents).then(v => {
    resolved = true;
    return v;
  });
  await new Promise(r => setTimeout(r, 20));
  assert.equal(resolved, false);

  pending = false;
  observerCallback?.();
  const painted = await promise;
  assert.equal(painted, true);
});

test('learning-browser-preload defers desktop:usable-frame and desktop:visible-control while workspace gate or onboarding is settling', async () => {
  const preloadPath = fileURLToPath(new URL('../src/learning-browser-preload.cjs', import.meta.url));
  const preloadSrc = readFileSync(preloadPath, 'utf8');
  const listeners = new Map();
  const sent = [];
  let settlingActive = true;
  let ariaDisabled = true;
  let observerCallback = null;

  const ipcRenderer = {
    on(channel, fn) {
      if (!listeners.has(channel)) listeners.set(channel, new Set());
      listeners.get(channel).add(fn);
    },
    removeListener(channel, fn) {
      listeners.get(channel)?.delete(fn);
    },
    send(channel, ...args) {
      sent.push({ channel, args });
    },
    invoke: async () => null,
  };

  const ctx = vm.createContext({
    require: id => (id === 'electron' ? { contextBridge: { exposeInMainWorld() {} }, ipcRenderer } : {}),
    process: { isMainFrame: true, platform: 'win32' },
    window: { dispatchEvent() {} },
    innerWidth: 1280,
    innerHeight: 800,
    performance: { now: () => 500 },
    getComputedStyle: () => ({ visibility: 'visible', opacity: '1' }),
    document: {
      hidden: false,
      documentElement: {},
      addEventListener() {},
      removeEventListener() {},
      elementFromPoint: () => 'visible control',
      querySelector: sel => {
        assert.equal(sel, DESKTOP_SETTLING_SELECTOR);
        return settlingActive ? {} : null;
      },
      querySelectorAll: () => [{
        contains: node => node === 'visible control',
        getBoundingClientRect: () => ({ left: 10, top: 20, right: 110, bottom: 60, width: 100, height: 40, x: 10, y: 20 }),
        closest: selector => ariaDisabled && selector.includes('aria-disabled') ? {} : null,
        disabled: false,
        readOnly: false,
      }],
    },
    MutationObserver: class {
      constructor(cb) { observerCallback = cb; }
      observe() {}
      disconnect() {}
    },
    requestAnimationFrame: fn => setImmediate(fn),
    setInterval: () => 1,
    clearInterval: () => {},
    setTimeout: () => 2,
    clearTimeout: () => {},
  });

  vm.runInContext(preloadSrc, ctx);
  for (const fn of listeners.get('desktop:observe-content') ?? []) {
    fn({}, 'nonce-1', DESKTOP_USABLE_SELECTOR, DESKTOP_SETTLING_SELECTOR);
  }
  await new Promise(r => setTimeout(r, 20));
  assert.equal(sent.length, 0, 'must not emit visible-control or usable-frame while settling');

  settlingActive = false;
  observerCallback?.();
  await new Promise(r => setImmediate(r));
  assert.equal(sent.length, 0, 'a disabled button must not win the preload race');
  ariaDisabled = false;
  observerCallback?.();
  await new Promise(r => setTimeout(r, 20));
  assert.ok(sent.some(m => m.channel === 'desktop:usable-frame' && m.args[0] === 'nonce-1'));
});

import { handoffDesktopPage } from '../src/desktop-navigation.mjs';

const handoff = overrides => handoffDesktopPage({
  navigate: async () => true, paint: async () => true, current: () => true,
  runtimeId: 'new', health: async () => ({ runtimeId: 'new', healthy: true }),
  mount: async () => {}, timeout: 150, ...overrides,
});

test('expired preload cannot win handoff before a positive frame', async () => {
  let resolve, mounted = false;
  const pending = handoff({
    preload: { loaded: false, frame: Promise.resolve(false), dispose() {} },
    paint: () => new Promise(done => { resolve = done; }),
    mount: () => { mounted = true; },
  });
  await new Promise(done => setImmediate(done));
  assert.equal(mounted, false);
  resolve(true);
  assert.equal(await pending, true);
  await assert.rejects(handoff({ paint: () => false }), /No usable/);
});

test('handoff watchdog covers navigation, first paint and mount and rejects stale workers', async () => {
  const hung = () => new Promise(() => {});
  for (const phase of ['navigate', 'paint', 'mount']) {
    await assert.rejects(handoff({ [phase]: hung, timeout: 15 }), /timed out/);
  }
  assert.equal(await afterDesktopContentPaint({ isDestroyed: () => false, executeJavaScript: hung }, 15), false);
  for (const result of [{runtimeId: 'old', healthy: true}, {runtimeId: 'new', healthy: false}]) {
    await assert.rejects(handoff({ health: () => result }), /mismatch/);
  }
  let current = true;
  await assert.rejects(handoff({ current: () => current, mount: () => { current = false; } }), /superseded/);
});

test('main.mjs reveals WebContentsView before first-paint check and avoids self-backup on rollback to active builtIn', () => {
  const mainPath = fileURLToPath(new URL('../src/main.mjs', import.meta.url));
  const mainSrc = readFileSync(mainPath, 'utf8');
  const paintMatch = mainSrc.match(/paint:\s*\(\)\s*=>\s*\{([\s\S]*?)\},\s*\r?\n\s*health:/);
  assert.ok(paintMatch, 'openContent must pass a paint callback to handoffDesktopPage');
  const paintBody = paintMatch[1];
  const visibleIdx = paintBody.indexOf('view.setVisible?.(true)');
  const layoutIdx = paintBody.indexOf('layout()');
  const afterPaintIdx = paintBody.indexOf('afterDesktopContentPaint(content');
  assert.ok(
    visibleIdx >= 0 && layoutIdx > visibleIdx && afterPaintIdx > layoutIdx,
    'openContent paint() must call view.setVisible(true) and layout() before afterDesktopContentPaint() so hidden views do not deadlock at innerWidth=0 / parked rAF',
  );
  assert.match(
    mainSrc,
    /recoveringToSameBuiltIn\s*=\s*alreadyActiveBuiltIn\s*&&\s*previousTransaction\?\.phase\s*===\s*'recovered'/,
    'boot() must not re-backup or self-quarantine the already-active builtIn runtime after rolling back a failed candidate',
  );
});

test('afterDesktopContentPaint succeeds when window is hidden or minimized with parked rAF and hydrated controls', async () => {
  for (const viewport of [
    { innerWidth: 1280, innerHeight: 800, rect: { left: 10, top: 20, right: 110, bottom: 60, width: 100, height: 40 } },
    { innerWidth: 0, innerHeight: 0, rect: { left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0 } },
  ]) {
    const contents = {
      isDestroyed: () => false,
      executeJavaScript: async code => {
        const ctx = vm.createContext({
          innerWidth: viewport.innerWidth,
          innerHeight: viewport.innerHeight,
          getComputedStyle: () => ({ display: 'block', visibility: 'visible', opacity: '1' }),
          document: {
            hidden: true,
            documentElement: {},
            addEventListener() {},
            removeEventListener() {},
            elementFromPoint: () => null,
            querySelector: () => null,
            querySelectorAll: () => [{
              getBoundingClientRect: () => viewport.rect,
              closest: () => null,
              disabled: false,
              readOnly: false,
            }],
          },
          MutationObserver: class {
            observe() {}
            disconnect() {}
          },
          requestAnimationFrame: () => { throw new Error('rAF should not be required while hidden'); },
          setTimeout,
          clearTimeout,
        });
        return vm.runInContext(code, ctx);
      },
    };
    const painted = await afterDesktopContentPaint(contents, 400);
    assert.equal(painted, true);
  }
});

test('afterDesktopContentPaint still rejects blank or settling hidden pages and re-checks on visibilitychange', async () => {
  const blankHidden = {
    isDestroyed: () => false,
    executeJavaScript: async code => {
      const ctx = vm.createContext({
        innerWidth: 0,
        innerHeight: 0,
        getComputedStyle: () => ({ display: 'none', visibility: 'visible', opacity: '1' }),
        document: {
          hidden: true,
          documentElement: {},
          addEventListener() {},
          removeEventListener() {},
          elementFromPoint: () => null,
          querySelector: () => null,
          querySelectorAll: () => [{ closest: () => null, disabled: false, readOnly: false }],
        },
        MutationObserver: class {
          observe() {}
          disconnect() {}
        },
        requestAnimationFrame: () => {},
        setTimeout,
        clearTimeout,
      });
      return vm.runInContext(code, ctx);
    },
  };
  assert.equal(await afterDesktopContentPaint(blankHidden, 80), false);

  let visibilityHandler = null;
  let hidden = true;
  let settling = true;
  const restored = {
    isDestroyed: () => false,
    executeJavaScript: async code => {
      const ctx = vm.createContext({
        innerWidth: 1280,
        innerHeight: 800,
        getComputedStyle: () => ({ display: 'block', visibility: 'visible', opacity: '1' }),
        document: {
          get hidden() { return hidden; },
          documentElement: {},
          addEventListener(event, fn) { if (event === 'visibilitychange') visibilityHandler = fn; },
          removeEventListener(event, fn) { if (event === 'visibilitychange' && visibilityHandler === fn) visibilityHandler = null; },
          elementFromPoint: () => 'visible control',
          querySelector: () => (settling ? {} : null),
          querySelectorAll: () => [{
            contains: node => node === 'visible control',
            getBoundingClientRect: () => ({ left: 10, top: 20, right: 110, bottom: 60, width: 100, height: 40 }),
            closest: () => null,
            disabled: false,
            readOnly: false,
          }],
        },
        MutationObserver: class {
          observe() {}
          disconnect() {}
        },
        requestAnimationFrame: fn => setImmediate(fn),
        setTimeout,
        clearTimeout,
      });
      return vm.runInContext(code, ctx);
    },
  };
  const pending = afterDesktopContentPaint(restored, 500);
  await new Promise(r => setTimeout(r, 25));
  hidden = false;
  settling = false;
  visibilityHandler?.();
  assert.equal(await pending, true);
  assert.equal(visibilityHandler, null, 'visibilitychange listener must be cleaned up');
});
