import assert from 'node:assert/strict';
import test from 'node:test';
import { committedVideo, selectedVideo } from '../src/learning-browser-policy.mjs';
import { createAutoBoardWatcher } from '../src/learning-board-watcher.mjs';

test('Bilibili episode is stable across tracking changes and invalid p never aliases P1', () => {
  const base = 'https://www.bilibili.com/video/BV12U4y1V7xH/';
  assert.equal(selectedVideo(base + '?p=1&spm=x').url, base);
  assert.equal(selectedVideo(base + '?p=2&vd_source=x').url, base + '?p=2');
  for (const bad of ['0', '1000', '2x', '', '2&p=1', '-1']) {
    assert.equal(selectedVideo(base + '?p=' + bad), null);
  }
  assert.equal(committedVideo('https://b23.tv/abc', 0, {}), null);
  assert.equal(committedVideo('https://youtu.be/dQw4w9WgXcQ', 0, {}), null);
  assert.equal(committedVideo(base, 0, {}, true), null);
  assert.equal(committedVideo(base + '?p=3').episode, 3);
  assert.equal(committedVideo('https://www.youtube.com/watch?t=1&v=dQw4w9WgXcQ&list=12345678901').url,
    'https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=12345678901');
});

test('disk fragments use the same stable path, fid and escaping as the server', () => {
  const base = 'https://pan.baidu.com/disk/main';
  assert.equal(selectedVideo(base), null);
  const a = selectedVideo(base + '?token=1#/index?sign=x&path=/A+B&fid=1&from=t');
  const b = selectedVideo(base + '#/index?FID=1&path=%2FA%20B&tracking=3');
  assert.equal(a.url, base + '#/index?fid=1&path=%2FA+B');
  assert.equal(a.url, b.url);
  assert.notEqual(a.url, selectedVideo(base + '#/index?path=/B&fid=1').url);
  const q = 'https://pan.quark.cn/list';
  assert.equal(selectedVideo(q + '?utm_x=1#/list/all?ticket=y&fid=abc&pdir_fid=2').url,
    q + '#/list/all?fid=abc&pdir_fid=2');
  assert.notEqual(selectedVideo(q + '#fid=1').url, selectedVideo(q + '#fid=2').url);
  assert.equal(selectedVideo(q + '#access_token=secret'), null);
});

function deferred() {
  let resolve;
  const promise = new Promise(done => { resolve = done; });
  return { promise, resolve };
}
const coarse = { gray: new Uint8Array(96 * 54), width: 96, height: 54 };
function fixture(overrides = {}) {
  let ctx = { lectureKey: 'A', navigationId: 1, webContents: {}, visible: true, playing: true };
  const events = [];
  const watcher = createAutoBoardWatcher({
    getContext: () => ctx,
    captureCoarseGray: async () => coarse,
    captureFullBoard: async () => ({ base64: 'jpeg' }),
    onBoardCaptured: frame => events.push(frame),
    settleMs: 0, cooldownMs: 0, ...overrides,
  });
  return { watcher, events, change: patch => { ctx = { ...ctx, ...patch }; } };
}

test('the first asynchronous context probe already holds the busy reservation', async () => {
  const probe = deferred();
  let calls = 0;
  const { watcher } = fixture({ getContext: () => { calls++; return probe.promise; } });
  const first = watcher.tickOnce();
  assert.equal((await watcher.tickOnce()).reason, 'disabled_or_busy');
  assert.equal(calls, 1);
  watcher.stop();
  probe.resolve({ lectureKey: 'A', playing: true, visible: true });
  assert.equal((await first).captured, false);
});

for (const interruption of ['stop', 'disable', 'reset', 'navigate', 'episode', 'rebuild', 'hide', 'minimize']) {
  test('discard full frame and counter on ' + interruption, async () => {
    const entered = deferred();
    const full = deferred();
    const { watcher, change, events } = fixture({
      captureFullBoard: () => { entered.resolve(); return full.promise; },
    });
    const run = watcher.tickOnce();
    await entered.promise;
    if (interruption === 'stop') watcher.stop();
    if (interruption === 'disable') watcher.setEnabled(false);
    if (interruption === 'reset') watcher.resetLecture('A');
    if (interruption === 'navigate') change({ navigationId: 3 });
    if (interruption === 'episode') change({ lectureKey: 'B' });
    if (interruption === 'rebuild') change({ webContents: {} });
    if (interruption === 'hide') change({ visible: false });
    if (interruption === 'minimize') change({ minimized: true });
    full.resolve({ base64: 'old' });
    assert.equal((await run).captured, false);
    assert.equal(watcher.getCapturedCount(), 0);
    assert.equal(events.length, 0);
  });
}

for (const sample of [2, 3]) {
  test('navigation during settle sample ' + sample + ' invalidates the capture', async () => {
    let count = 0;
    const { watcher, events, change } = fixture({
      settleMs: 20,
      captureCoarseGray: async () => {
        if (++count === sample) change({ navigationId: 2 });
        return coarse;
      },
      captureFullBoard: () => assert.fail('stale full capture'),
    });
    assert.equal((await watcher.tickOnce()).captured, false);
    assert.equal(events.length, 0);
  });
}

test('new generation can capture before a cancelled probe resolves', async () => {
  const first = deferred();
  let reads = 0;
  const { watcher, change, events } = fixture({ captureCoarseGray: () => ++reads === 1 ? first.promise : coarse });
  const pending = watcher.tickOnce();
  await Promise.resolve();
  watcher.resetLecture('B');
  change({ lectureKey: 'B', navigationId: 2 });
  assert.equal((await watcher.tickOnce()).captured, true);
  first.resolve(coarse);
  assert.equal((await pending).captured, false);
  assert.equal(events.length, 1);
  assert.equal(events[0].lectureKey, 'B');
  assert.equal(events[0].navigationId, 2);
  assert.equal(watcher.getCapturedCount(), 1);
});
