import test from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { randomBytes } from 'node:crypto';
import { createForegroundRetry, createHostMetricsPoller, restoreBackendVault } from '../src/shell-recovery.mjs';
import { clearLogSecrets, redactText } from '../src/log-redactor.mjs';

function service() {
  const owner = new EventEmitter();
  owner.connected = true;
  owner.sent = [];
  owner.send = message => owner.sent.push(message);
  owner.reply = fields => owner.emit('message', {
    type: 'maintenance-result', id: owner.sent.at(-1).id, ...fields,
  });
  return owner;
}

test('a cooled error consumes one tray / focus / second-instance burst', () => {
  let now = 0, boots = 0;
  const error = { phase: 'error' };
  const retry = createForegroundRetry(() => {
    ++boots;
    retry.reopen(error);
  }, () => now);
  retry.reopen(error);
  retry.record('error');
  now = 29_999;
  retry.record(undefined);
  retry.reopen(error);
  now++;
  for (const flag of ['busy', 'quitting', 'restartReserved']) retry.reopen({ ...error, [flag]: true });
  retry.reopen({ phase: 'ready' });
  assert.equal(boots, 0);
  retry.reopen(error);
  retry.reopen(error);
  now += 100_000;
  retry.reopen(error);
  assert.equal(boots, 1);
  retry.record('error');
  now += 24_000;
  retry.record('error');
  now += 6_000;
  retry.reopen(error);
  assert.equal(boots, 1);
  now += 24_000;
  retry.reopen(error);
  assert.equal(boots, 2);
  retry.record('error');
  retry.record('starting');
  now += 31_000;
  retry.reopen(error);
  assert.equal(boots, 2);
});

test('metrics skip overlapping ticks and reset after collection and IPC errors', async () => {
  const owner = service();
  let samples = 0;
  const published = [];
  const poller = createHostMetricsPoller({
    readyWorker: () => owner,
    getMetrics: () => {
      if (++samples === 1) throw new Error('OS sample unavailable');
      return [{ memory: { privateBytes: 4, workingSetSize: 5 } }, { memory: { workingSetSize: 2 } }];
    },
    onSnapshot: snap => published.push(snap),
  });
  await poller.poll();
  const first = poller.poll();
  await Promise.all([poller.poll(), poller.poll()]);
  assert.equal(samples, 2);
  assert.equal(owner.sent.length, 1);
  assert.equal(owner.sent[0].operation, 'host-metrics');
  assert.deepEqual(owner.sent[0].payload, {
    total_private_bytes: 6144, total_working_set_bytes: 7168, process_count: 2,
  });
  owner.reply({ error: 'timed out' });
  await first;
  const second = poller.poll();
  owner.reply({ value: { level: 'PRESSURE' } });
  await second;
  assert.deepEqual(published, [{ level: 'PRESSURE' }]);
  assert.equal(owner.listenerCount('message'), 0);
});

test('sleep and lock overlap, late metrics cannot affect the next session', async () => {
  let owner = service(), published = 0;
  const poller = createHostMetricsPoller({
    readyWorker: () => owner, getMetrics: () => [], onSnapshot: () => ++published,
  });
  const pending = poller.poll();
  assert.equal(poller.pause('lock', true), true);
  assert.equal(poller.pause('sleep', true), false);
  await poller.poll();
  assert.equal(poller.pause('sleep', false), false);
  await poller.poll();
  assert.equal(poller.pause('lock', false), true);
  assert.equal(poller.pause('lock', false), false);
  assert.equal(owner.sent.length, 2);
  assert.deepEqual(owner.sent[1], { type: 'cancel-maintenance', id: owner.sent[0].id });
  owner.reply();
  await pending;
  const old = owner;
  const stale = poller.poll();
  owner = service();
  old.reply();
  await stale;
  owner.connected = false;
  await poller.poll();
  assert.equal(owner.sent.length, 0);
  assert.equal(published, 0);
  owner.connected = true;
  const fresh = poller.poll();
  owner.reply();
  await fresh;
  assert.equal(published, 1);
  poller.pause('sleep', true);
  await poller.poll();
  assert.equal(owner.sent.length, 1);
});

for (const change of ['sleep', 'replacement']) {
  test('an unanswered metrics request cannot block a new poll after ' + change, async () => {
    const old = service();
    let owner = old;
    const published = [];
    const poller = createHostMetricsPoller({
      readyWorker: () => owner,
      getMetrics: () => [{ memory: { privateBytes: 1 } }],
      onSnapshot: value => published.push(value),
    });
    const pending = poller.poll();
    const [first] = old.sent;
    let fresh;
    try {
      if (change === 'sleep') {
        poller.pause('sleep', true);
        poller.pause('lock', true);
        poller.pause('sleep', false);
        await poller.poll();
        assert.equal(old.listenerCount('message'), 0);
        poller.pause('lock', false);
      } else {
        owner = service();
      }
      fresh = poller.poll();
      const second = owner.sent.at(-1);
      assert.equal(second?.type, 'maintenance');
      assert.notEqual(second.id, first.id);
      assert.deepEqual(old.sent[1], { type: 'cancel-maintenance', id: first.id });
      await pending;
      // Completion of the old poll must not clear the replacement's in-flight flag.
      const overlapping = poller.poll();
      assert.equal(owner.sent.at(-1), second);
      old.emit('message', { type: 'maintenance-result', id: first.id, value: 'stale' });
      owner.reply({ value: 'current' });
      await Promise.all([fresh, overlapping]);
      assert.deepEqual(published, ['current']);
      for (const worker of new Set([old, owner])) {
        for (const event of ['message', 'disconnect', 'exit']) assert.equal(worker.listenerCount(event), 0);
      }
    } finally {
      old.emit('disconnect');
      owner.emit('disconnect');
      await Promise.all([pending, fresh]);
    }
  });
}

test('recovery sends one unlock per generation and wipes both frames on success and failure', async t => {
  t.after(clearLogSecrets);
  const owner = service();
  const key = randomBytes(32).toString('base64');
  let frame;
  const vault = {
    status: () => ({ status: 'unlocked' }),
    perform: fn => fn(),
    bootstrap: () => (frame = { kid: 'aaaaaaaa', kek_b64: key, source: 'passphrase' }),
  };
  for (const generation of [1, 2]) {
    const result = restoreBackendVault(owner, generation, vault, () => true);
    const { operation, payload, recoveryGeneration } = owner.sent.at(-1);
    assert.equal(operation, 'vault-unlock');
    assert.equal(recoveryGeneration, generation);
    assert.deepEqual(Object.keys(payload).sort(), ['kek_b64', 'kid', 'source']);
    assert.ok(payload.kek_b64 === key && !redactText(key).includes(key));
    await restoreBackendVault(owner, generation, vault, () => true);
    assert.equal(owner.sent.length, generation);
    if (generation === 1) {
      owner.reply({ value: { status: 'unlocked' } });
      await result;
    } else {
      owner.reply({ error: 'handoff refused' });
      await assert.rejects(result, /handoff refused/);
    }
    assert.ok(!('kek_b64' in payload) && !('kek_b64' in frame));
  }
});

test('locked, superseded, stale, malformed and disconnected recoveries never read key material', async () => {
  const owner = service();
  const waiting = [];
  let unlocked = true, current = true, reads = 0;
  const vault = {
    status: () => ({ status: unlocked ? 'unlocked' : 'locked' }),
    perform: fn => waiting.push(fn),
    bootstrap: () => { ++reads; throw new Error('should not export'); },
  };
  const run = n => restoreBackendVault(owner, n, vault, () => current);
  for (const id of [0, -1, '2', 1.2, null, undefined, Infinity]) await run(id);
  assert.equal(waiting.length, 0);
  await run(1);
  await run(2);
  await waiting.shift()();
  current = false;
  await waiting.shift()();
  await run(3);
  assert.equal(waiting.length, 0);
  current = true;
  await run(3);
  unlocked = false;
  await waiting.shift()();
  unlocked = true;
  await run(4);
  owner.connected = false;
  await waiting.shift()();
  await run(2);
  assert.equal(waiting.length, 0);
  assert.equal(reads, 0);
  assert.equal(owner.sent.length, 0);
});
