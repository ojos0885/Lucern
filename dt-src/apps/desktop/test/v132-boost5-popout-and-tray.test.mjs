import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { mkdtemp, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {
  createPopoutManager,
  normalizePopoutTarget,
  resolveInitialPopoutBounds,
} from '../src/popout-manager.mjs';
import {
  buildTrayMenuTemplate,
  createTrayQuickReviewPoller,
  formatTrayQuickReviewLabel,
  formatTrayTooltip,
  parseTodayDueCount,
} from '../src/tray-quick-review.mjs';
import { translate } from '../src/i18n.mjs';

test('popout target normalization strictly allows local origin routes and blocks external/scheme injection', () => {
  const origin = 'http://127.0.0.1:3782';
  assert.deepEqual(normalizePopoutTarget('/learning/reading/book-1?page=4', origin), {
    path: '/learning/reading/book-1?page=4',
    url: 'http://127.0.0.1:3782/learning/reading/book-1?page=4',
  });
  assert.deepEqual(normalizePopoutTarget('http://127.0.0.1:3782/chat/s1', origin), {
    path: '/chat/s1',
    url: 'http://127.0.0.1:3782/chat/s1',
  });
  assert.deepEqual(normalizePopoutTarget('', origin), {
    path: '/chat',
    url: 'http://127.0.0.1:3782/chat',
  });

  for (const bad of [
    'https://evil.example/phish',
    '//evil.example/phish',
    'file:///C:/Windows/win.ini',
    'javascript:alert(1)',
    '/chat\nInjected',
  ]) {
    assert.equal(normalizePopoutTarget(bad, origin), null, `expected rejection for ${bad}`);
  }
});

test('popout window manager places first popout on secondary monitor, shares session partition, focuses, merges, and opens < 1.5s', async t => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-boost5-popout-'));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const boundsFile = path.join(dir, 'popout-bounds.json');

  const displays = [
    { id: 1, bounds: { x: 0, y: 0, width: 1920, height: 1080 }, workArea: { x: 0, y: 0, width: 1920, height: 1040 } },
    { id: 2, bounds: { x: 1920, y: 0, width: 1920, height: 1080 }, workArea: { x: 1920, y: 0, width: 1920, height: 1040 } },
  ];

  // Smart secondary monitor placement when main window sits on primary monitor
  const initial = resolveInitialPopoutBounds({
    savedBounds: null,
    displays,
    mainBounds: { x: 100, y: 100, width: 1360, height: 920 },
  });
  assert.ok(initial.x >= 1920, `expected secondary monitor placement >=1920, got ${initial.x}`);

  const created = [];
  class MockPopoutWindow extends EventEmitter {
    constructor(opts) {
      super();
      this.opts = opts;
      this.destroyed = false;
      this.focused = false;
      this.minimized = false;
      this.currentUrl = '';
      this.title = opts.title || 'Lucern';
      this.bounds = { x: opts.x ?? 0, y: opts.y ?? 0, width: opts.width, height: opts.height };
      this.webContents = {
        mainFrame: { url: '' },
        getURL: () => this.currentUrl,
        send: () => {},
        isDestroyed: () => this.destroyed,
      };
      created.push(this);
    }
    setMenuBarVisibility() {}
    removeMenu() {}
    setBounds(b) { this.appliedBounds = b; }
    getBounds() { return this.bounds; }
    getTitle() { return this.title; }
    isMinimized() { return this.minimized; }
    restore() { this.minimized = false; }
    show() {}
    focus() { this.focused = true; this.emit('focus'); }
    isFocused() { return this.focused; }
    isDestroyed() { return this.destroyed; }
    async loadURL(url) {
      if (url.includes('fail-load')) {
        throw new Error('ERR_CONNECTION_REFUSED');
      }
      this.currentUrl = url;
      this.webContents.mainFrame.url = url;
    }
    destroy() {
      if (this.destroyed) return;
      this.destroyed = true;
      this.emit('closed');
    }
  }

  let mainFocused = 0;
  const mainNavigated = [];
  const manager = createPopoutManager({
    BrowserWindow: MockPopoutWindow,
    screen: { getAllDisplays: () => displays },
    boundsFile,
    preloadPath: 'C:\\preload.cjs',
    partition: 'persist:deeptutor',
    getContentOrigin: () => 'http://127.0.0.1:3782',
    getMainWindow: () => ({ isDestroyed: () => false, getBounds: () => ({ x: 80, y: 80, width: 1360, height: 920 }) }),
    getMainCurrentPath: () => '/chat',
    focusMainWindow: () => { mainFocused += 1; },
    navigateMainWindow: route => mainNavigated.push(route),
    maxPopouts: 2,
  });

  // Open first pop-out -> shared partition, opens < 1500ms, placed on secondary display
  const open1 = await manager.openPopout('/learning/reading/calc-101');
  assert.equal(open1.ok, true);
  assert.equal(open1.reused, false);
  assert.ok(open1.openDurationMs < 1500);
  assert.equal(created[0].opts.webPreferences.partition, 'persist:deeptutor');
  assert.ok(created[0].opts.webPreferences.additionalArguments.includes('--lucern-popout=true'));
  assert.ok(created[0].opts.x >= 1920);
  assert.ok(created[0].appliedBounds && created[0].appliedBounds.x >= 1920, 'mixed-DPI setBounds must be re-applied');
  assert.equal(manager.isPopoutWebContents(created[0].webContents), true);
  assert.equal(manager.getPopoutWindowForContents(created[0].webContents), created[0]);

  // Failed loadURL must destroy & remove popout immediately without leaking hidden windows
  const failed = await manager.openPopout('/fail-load');
  assert.equal(failed.ok, false);
  assert.equal(failed.reason, 'load_failed');
  assert.equal(manager.listPopouts().length, 1);
  assert.equal(created[1].isDestroyed(), true);

  // Opening the exact same route focuses existing pop-out without duplicating
  const dup = await manager.openPopout('/learning/reading/calc-101');
  assert.equal(dup.ok, true);
  assert.equal(dup.reused, true);
  assert.equal(created.length, 2);
  assert.equal(manager.listPopouts().length, 1);

  // Open second distinct route
  const open2 = await manager.openPopout('/learning/practice');
  assert.equal(open2.ok, true);
  assert.equal(manager.listPopouts().length, 2);

  // Focus pop-out restores minimized window (created[1] was destroyed failed load, created[2] is open2)
  created[2].minimized = true;
  const focused = manager.focusPopout(open2.id);
  assert.equal(focused.ok, true);
  assert.equal(created[2].minimized, false);

  // Merge all closes all pop-outs, focuses main window, and navigates main window to active pop-out route
  // Even when Date.now() does not advance (same millisecond), monotonic focusOrder guarantees open2 stays first!
  assert.equal(manager.listPopouts()[0].id, open2.id);
  const merged = manager.mergeAllPopouts();
  assert.equal(merged.ok, true);
  assert.equal(merged.mergedCount, 2);
  assert.equal(merged.lastPath, '/learning/practice');
  assert.equal(manager.listPopouts().length, 0);
  assert.equal(mainFocused, 1);
  assert.deepEqual(mainNavigated, ['/learning/practice']);

  // Verify same-millisecond focus ordering explicitly under frozen Date.now()
  const realDateNow = Date.now;
  Date.now = () => 1_700_000_000_000;
  try {
    const a = await manager.openPopout('/chat');
    const b = await manager.openPopout('/learning/practice');
    assert.equal(manager.listPopouts()[0].id, b.id);
    manager.focusPopout(a.id);
    assert.equal(manager.listPopouts()[0].id, a.id);
    assert.equal(manager.focusPopout().id, a.id);
    const mergedFrozen = manager.mergeAllPopouts({ navigateMain: false });
    assert.equal(mergedFrozen.lastPath, '/chat');
  } finally {
    Date.now = realDateNow;
  }

  manager.disposeAll();
});

test('tray quick review polls /api/question-notebook/practice/today silently and builds full tray menu', async () => {
  assert.equal(parseTodayDueCount({ total_due: 7, groups: [] }), 7);
  assert.equal(parseTodayDueCount({ groups: [{ due: 2 }, { due: 4 }] }), 6);
  assert.equal(parseTodayDueCount(null), null);
  assert.equal(formatTrayQuickReviewLabel(5, 'zh'), '今日待复习：5 题 → 一键进入快刷');
  assert.equal(formatTrayQuickReviewLabel(5, 'en'), 'Due Today: 5 → Quick Review');
  assert.equal(formatTrayTooltip(5, 'zh'), 'Lucern · 澄灯（今日待复习 5 题）');

  let backendOnline = false;
  let fetchCalls = 0;
  let updates = [];

  const poller = createTrayQuickReviewPoller({
    getBackendOrigin: () => 'http://127.0.0.1:8001',
    isBackendReady: () => backendOnline,
    isQuitting: () => false,
    getTimeZone: () => 'Asia/Shanghai',
    getFetchImpl: () => async url => {
      fetchCalls += 1;
      assert.match(url, /\/api\/question-notebook\/practice\/today\?timezone=Asia%2FShanghai$/);
      return {
        ok: true,
        json: async () => ({ total_due: 9, estimate_minutes: 12 }),
      };
    },
    onUpdate: state => updates.push(state),
  });

  // Backend offline -> zero fetches
  await poller.refreshNow();
  assert.equal(fetchCalls, 0);

  // Backend online -> fetches due count cleanly
  backendOnline = true;
  const st = await poller.refreshNow();
  assert.equal(fetchCalls, 1);
  assert.equal(st.online, true);
  assert.equal(st.dueCount, 9);
  assert.equal(updates.length, 1);

  // Backend error -> silent no-crash preservation
  const failingPoller = createTrayQuickReviewPoller({
    getBackendOrigin: () => 'http://127.0.0.1:8001',
    isBackendReady: () => true,
    getFetchImpl: () => async () => { throw new Error('offline'); },
  });
  const failState = await failingPoller.refreshNow();
  assert.equal(failState.dueCount, 0);

  // Build tray menu and verify top quick-review item, capture item, and pop-out item
  const clicked = [];
  const tpl = buildTrayMenuTemplate({
    label: key => translate('zh', key),
    language: 'zh',
    quickReviewState: st,
    captureShortcutLabel: 'Ctrl+Alt+S',
    onOpenQuickReview: route => clicked.push(['review', route]),
    onTriggerCapture: () => clicked.push(['capture']),
    onOpenPopout: () => clicked.push(['popout']),
    onReopen: () => clicked.push(['reopen']),
    onQuit: () => clicked.push(['quit']),
  });

  assert.equal(tpl[0].id, 'tray-quick-review');
  assert.equal(tpl[0].label, '今日待复习：9 题 → 一键进入快刷');
  const captureItem = tpl.find(item => item.id === 'tray-capture');
  const popoutItem = tpl.find(item => item.id === 'tray-popout');
  assert.equal(captureItem.label, '全局截题 (Ctrl+Alt+S)');
  assert.equal(popoutItem.label, '新建副屏窗口');

  tpl[0].click();
  captureItem.click();
  popoutItem.click();
  assert.deepEqual(clicked, [['review', '/learning/practice'], ['capture'], ['popout']]);

  poller.stop();
  failingPoller.stop();
});
