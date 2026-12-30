import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { runInNewContext } from 'node:vm';

// Exercise the real main-process stop handshake without launching Electron,
// touching a profile, or letting a simulated timeout target a real process.
const main = readFileSync(new URL('../src/main.mjs', import.meta.url), 'utf8');
const start = main.indexOf('let unconfirmedStop');
const end = main.indexOf('async function checkRecoveredPage', start);
assert.ok(start >= 0 && end > start);

function fixture(failure, quitting = false) {
  const events = [];
  const child = Object.assign(new EventEmitter(), {
    connected: true, exitCode: null, signalCode: null,
    send(message, callback) {
      events.push(message.type);
      const error = Object.assign(new Error('closed IPC'), { code: 'EPIPE' });
      if (failure === 'throw') throw error;
      if (failure === 'callback') return queueMicrotask(() => callback(error));
      if (failure === 'hang') return;
      callback(null);
      this.emit('message', { type: 'services-stopped' });
      this.exitCode = failure === 'exit' ? 1 : 0;
      this.emit('exit', this.exitCode);
    },
    disconnect() {
      events.push('disconnect');
      this.connected = false;
      // The supervisor also drains on parent disconnect but cannot acknowledge.
      queueMicrotask(() => { this.exitCode = 0; this.emit('exit', 0); });
    },
  });
  const stop = runInNewContext(main.slice(start, end) + '\nstopWorker', {
    worker: child, WINDOWS: true, launchGeneration: 0, stoppingWorker: undefined,
    hostMetrics: undefined, quitting,
    cancelLaunchPage() {
      if (failure === 'preview') throw new Error('Object has been destroyed');
    },
    killTree(target) { assert.equal(target, child); events.push('forced'); },
    waitForExit(done) {
      // Drain callbacks; model an unresponsive worker without a 39 second wait.
      return Promise.race([done, new Promise((_, reject) => {
        setImmediate(() => reject(new Error('exit timeout')));
      })]);
    },
  });
  return { stop, child, events };
}

for (const failure of ['throw', 'callback']) {
  test(`stop IPC ${failure} lets the supervisor drain without confirming an upgrade`, async () => {
    const { stop, child, events } = fixture(failure);
    await stop();
    assert.deepEqual(events, ['stop', 'disconnect']);
    assert.equal(child.exitCode, 0);
    assert.equal(child.listenerCount('exit'), 0);
    assert.equal(child.listenerCount('message'), 0);
    await assert.rejects(stop({ requireRelease: true }), /Recovery files retained/);
  });
}

test('a preview destroyed on quit cannot bypass the service stop handshake', async () => {
  const { stop, child, events } = fixture('preview', true);
  await stop();
  assert.deepEqual(events, ['stop']);
  assert.equal(child.exitCode, 0);
  assert.equal(child.listenerCount('exit'), 0);
  assert.equal(child.listenerCount('message'), 0);
  // Replacement and restore still require a clean detach.
  await assert.rejects(fixture('preview').stop(), /destroyed/);
  await assert.rejects(fixture('preview', true).stop({ requireRelease: true }), /destroyed/);
});

test('a failed forced stop releases its exit and acknowledgement listeners', async () => {
  const { stop, child, events } = fixture('hang');
  await assert.rejects(stop(), /exit timeout/);
  assert.deepEqual(events, ['stop', 'forced']);
  assert.equal(child.listenerCount('message'), 0);
  assert.equal(child.listenerCount('exit'), 0);
  await assert.rejects(stop({ requireRelease: true }), /Recovery files retained/);
});

test('a confirmed release requires both the acknowledgement and a clean exit', async () => {
  const good = fixture();
  await good.stop({ requireRelease: true });
  assert.deepEqual(good.events, ['stop']);
  await assert.rejects(fixture('exit').stop({ requireRelease: true }), /Recovery files retained/);
});
