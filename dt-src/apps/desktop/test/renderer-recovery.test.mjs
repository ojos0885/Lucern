import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import * as cleanup from '../src/response-cleanup.mjs';

// Run the actual renderer failure listener without a real profile, session or worker.
const main = readFileSync(new URL('../src/main.mjs', import.meta.url), 'utf8');
const start = main.indexOf('const rendererOwner = worker;');
const end = main.indexOf('window.contentView.addChildView(view);', start);
assert.ok(start >= 0 && end > start);

function renderer(fault) {
  const events = [], timers = [];
  const content = Object.assign(new EventEmitter(), { getURL: () => 'http://127.0.0.1:3782/chat' });
  function reclaim(target) {
    events.push(target);
    if (fault === target + '-throw') throw new Error('partition closed');
    if (fault === target + '-reject') return Promise.reject(new Error('cache busy'));
    if (fault === target + '-stall') return new Promise(() => {});
    return Promise.resolve();
  }
  const context = {
    ...cleanup, content, view: { webContents: content }, worker: { connected: true }, quitting: false,
    logStartupFailure() {},
    session: {
      fromPartition(partition) {
        events.push(partition);
        if (fault === 'partition') throw new Error('network service unavailable');
        return { clearCache: () => reclaim('core') };
      },
    },
    learningBrowserControl: { handleMemoryCritical: () => reclaim('study') },
    async supervisorRequest(_, name, { level }) { events.push([name, level].join('/')); },
    rendererBreaker: { recordFailure: () => ({ allowRestart: true, delayMs: 1000 }) },
    setTimeout(callback, delay) { timers.push({ callback, delay }); },
    async openContent(url) { events.push(url); },
  };
  runInNewContext(main.slice(start, end), context);
  return { context, events, timers, crash: () => content.emit('render-process-gone', {}, { reason: 'oom' }) };
}

for (const fault of ['partition', 'core-throw', 'core-reject', 'core-stall', 'study-throw', 'study-reject', 'study-stall']) {
  test(`main OOM still signals pressure and schedules recovery on ${fault}`, async () => {
    const { crash, events, timers } = renderer(fault);
    crash();
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(events, ['persist:deeptutor', ...(fault === 'partition' ? [] : ['core']),
      'study', 'memory-pressure/CRITICAL']);
    assert.deepEqual(timers.map(entry => entry.delay), [1000]);
    timers[0].callback();
    assert.equal(events.at(-1), 'http://127.0.0.1:3782/chat');
  });
}

for (const action of ['quit', 'replace', 'disconnect']) {
  test(`late OOM retry cannot reopen a renderer after ${action}`, () => {
    const { context, crash, events, timers } = renderer();
    crash();
    if (action === 'quit') context.quitting = true;
    if (action === 'replace') context.view = undefined;
    if (action === 'disconnect') context.worker.connected = false;
    timers[0].callback();
    assert.equal(events.includes('http://127.0.0.1:3782/chat'), false);
  });
}

test('main renderer lost before URL lookup still triggers pressure and uses the runtime entry', () => {
  const { context, crash, events, timers } = renderer();
  context.state = { entryURL: 'http://127.0.0.1:3782/chat', url: 'http://127.0.0.1:3782' };
  context.content.isDestroyed = () => true;
  context.content.getURL = () => { throw new Error('Object has been destroyed'); };
  crash();
  assert.ok(events.includes('memory-pressure/CRITICAL'));
  assert.equal(timers.length, 1);
  timers[0].callback();
  assert.equal(events.at(-1), context.state.entryURL);
});

const teardown = main.indexOf('function hideContent()');
const afterTeardown = main.indexOf('const mainTitleBar', teardown);
assert.ok(teardown >= 0 && afterTeardown > teardown);

for (const gone of ['child', 'destroyed', 'parent', 'both', 'live', 'busy']) {
  test(`main content teardown with a ${gone} native object`, () => {
    const events = [];
    const parentGone = gone === 'parent' || gone === 'both';
    const childGone = gone === 'child' || gone === 'both';
    const webContents = {
      isDestroyed: () => gone === 'destroyed',
      close() {
        if (gone === 'busy') throw new Error('close refused');
        if (this.isDestroyed()) throw new Error('already destroyed');
        events.push('close');
      },
    };
    const context = {
      contentGeneration: 4,
      preparedPage: { release(value) { events.push(['release', value]); } },
      window: {
        isDestroyed: () => parentGone,
        get contentView() {
          if (parentGone) throw new Error('Object has been destroyed');
          return { removeChildView() { events.push('remove'); } };
        },
      },
      view: { webContents: childGone ? undefined : webContents },
    };
    const hide = runInNewContext(main.slice(teardown, afterTeardown) + '\nhideContent', context);
    if (gone === 'busy') {
      assert.throws(hide, /close refused/);
      assert.equal(context.view.webContents, webContents);
      return;
    }
    hide();
    assert.equal(context.contentGeneration, 5);
    assert.equal(context.preparedPage, undefined);
    assert.equal(context.view, undefined);
    hide();
    assert.deepEqual(events, [
      ['release', false],
      ...(parentGone ? [] : ['remove']),
      ...(childGone || gone === 'destroyed' ? [] : ['close']),
    ]);
  });
}

const attached = readFileSync(new URL('../src/attached.mjs', import.meta.url), 'utf8');
for (const host of ['main', 'attached']) {
  const bundled = host === 'main';
  const source = bundled ? main : attached;
  const name = bundled ? 'trimCoreSessionCache' : 'trimAttachedRendererCache';
  const first = source.indexOf((bundled ? 'const ' : 'function ') + name);
  const limit = bundled ? '\n  };' : '\n}';
  const last = source.indexOf(limit, first);
  assert.ok(first >= 0 && last > first);
  for (const fault of ['throw', 'reject', 'stall', ...(bundled ? [] : ['partition'])]) {
    test(host + ' cache trim tolerates ' + fault + ' and stops on quit', async () => {
      let calls = 0;
      const coreSession = {
        clearCache() {
          calls++;
          if (fault === 'throw') throw new Error('partition already destroyed');
          if (fault === 'reject') return Promise.reject(new Error('disk cache busy'));
          return new Promise(() => {});
        },
      };
      const context = {
        ...cleanup, coreSession, quitting: false, lastCoreCacheTrimAt: 0, CORE_CACHE_TRIM_COOLDOWN_MS: 30000,
        session: { get defaultSession() {
          if (fault === 'partition') { calls++; throw new Error('session not available'); }
          return coreSession;
        } },
      };
      const trim = runInNewContext(source.slice(first, last + limit.length) + '\n' + name, context);
      trim();
      assert.equal(calls, 1);
      if (bundled) {
        trim();
        assert.equal(calls, 1); // cooldown still applies
        trim({ force: true });
        assert.equal(calls, 2);
      }
      context.quitting = true;
      trim({ force: true });
      await new Promise(resolve => setImmediate(resolve));
      assert.equal(calls, bundled ? 2 : 1);
    });
  }
}
