import assert from 'node:assert/strict';
import { fork, spawn } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { EventEmitter, getEventListeners, once } from 'node:events';
import { tmpdir } from 'node:os';
import test from 'node:test';
import { supervisorRequest } from '../src/backup-host.mjs';

function supervisor() {
  const child = new EventEmitter();
  child.connected = true;
  child.frames = [];
  child.send = message => child.frames.push(message);
  return child;
}

function assertReleased(child, signal) {
  assert.equal(getEventListeners(signal, 'abort').length, 0);
  for (const event of ['message', 'disconnect', 'exit']) {
    assert.equal(child.listenerCount(event), 0, event);
  }
}

test('lost IPC rejects promptly even if the process still owns the runtime lease', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const child = supervisor();
  const { signal } = new AbortController();
  const pending = supervisorRequest(child, 'health-summary', {}, signal);
  child.connected = false;
  child.emit('disconnect');
  t.mock.timers.tick(22_000);
  await assert.rejects(pending, /stopped|offline/i);
  assertReleased(child, signal);
});

test('a real worker can close IPC while still draining its input pipe', async () => {
  const child = spawn(process.execPath, ['-e', `
    process.stdin.resume();
    process.once('message', () => process.disconnect());
  `], { stdio: ['pipe', 'ignore', 'inherit', 'ipc'], windowsHide: true });
  const exited = once(child, 'exit');
  try {
    const request = supervisorRequest(child, 'runtime-health', {}, AbortSignal.timeout(5000));
    await assert.rejects(request, /service stopped/);
    assert.equal(child.exitCode, null);
    assert.equal(child.listenerCount('message'), 0);
  } finally {
    child.stdin.end();
    const [code] = await exited;
    assert.equal(code, 0);
  }
});

test('a synchronous IPC send failure releases listeners on every retry', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const child = supervisor();
  const { signal } = new AbortController();
  child.send = () => { throw new Error('IPC closed during send'); };
  for (let i = 0; i < 32; ++i) {
    await assert.rejects(supervisorRequest(child, 'runtime-health', {}, signal), /IPC closed/);
    assertReleased(child, signal);
  }
});

test('timeout abandons only its own request and ignores an immediate reply to cancel', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const child = supervisor();
  const { signal } = new AbortController();
  child.send = message => {
    child.frames.push(message);
    if (message.type === 'cancel-maintenance') {
      child.emit('message', { type: 'maintenance-result', id: message.id, value: 'stale' });
    }
  };
  const first = supervisorRequest(child, 'health-summary', {}, signal);
  t.mock.timers.tick(10_000);
  const second = supervisorRequest(child, 'runtime-health', {}, signal);
  t.mock.timers.tick(12_000);
  await assert.rejects(first, /timed out/);
  assert.deepEqual(child.frames[2], { type: 'cancel-maintenance', id: child.frames[0].id });
  child.emit('message', { type: 'maintenance-result', id: child.frames[1].id, value: 'fresh' });
  assert.equal(await second, 'fresh');
  t.mock.timers.tick(22_000);
  assert.equal(child.frames.length, 3);
  assertReleased(child, signal);
});

test('a closed cancellation channel preserves the original abort reason', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const child = supervisor();
  const controller = new AbortController();
  const pending = supervisorRequest(child, 'host-metrics', {}, controller.signal);
  child.send = () => { throw new Error('already disconnected'); };
  controller.abort(new Error('session ended'));
  t.mock.timers.tick(22_000);
  await assert.rejects(pending, /session ended/);
  assertReleased(child, controller.signal);
});

for (const reason of ['stop', 'disconnect', 'cancel then stop']) {
  test(`supervisor cancels active requests before runtime teardown on ${reason}`, async () => {
    const worker = fork(new URL('./fixtures/stalled-maintenance.mjs', import.meta.url), [], {
      stdio: ['ignore', 'pipe', 'inherit', 'ipc'], windowsHide: true, cwd: tmpdir(),
    });
    let output = '', started = 0;
    const results = [];
    worker.stdout.setEncoding('utf8').on('data', text => { output += text; });
    worker.on('message', message => {
      if (message.type === 'listening') worker.send({ type: 'start', logPath: 'unused.log' });
      if (message.type === 'backend-ready') {
        worker.send({ type: 'maintenance', id: 'probe', operation: 'runtime-health' });
        worker.send({ type: 'maintenance', id: 'unlock', operation: 'vault-unlock',
          payload: { kek_b64: randomBytes(32).toString('base64') } });
      }
      if (message.type === 'maintenance-result') results.push(message.id);
      if (message.type === 'stalled' && ++started === 2) {
        if (reason === 'cancel then stop') worker.send({ type: 'cancel-maintenance', id: 'unlock' });
        if (reason === 'disconnect') worker.disconnect();
        else worker.send({ type: 'stop' });
      }
    });
    const [[code]] = await Promise.all([once(worker, 'exit'), once(worker.stdout, 'end')]);
    assert.equal(code, 0);
    assert.equal(started, 2);
    assert.deepEqual(JSON.parse(output), [{ aborts: 2, cleared: true }]);
    assert.deepEqual(results, []);
  });
}
