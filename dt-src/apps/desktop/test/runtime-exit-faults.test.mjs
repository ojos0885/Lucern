import assert from 'node:assert/strict';
import { once } from 'node:events';
import { createServer } from 'node:http';
import test from 'node:test';

import { SourceRuntime } from '../src/runtime.mjs';

test('reentrant quit and concurrent callers share one settlement and one shutdown', async t => {
  const events = [];
  const server = createServer((req, res) => {
    assert.equal(req.headers['x-deeptutor-instance'], 'owned-fixture');
    events.push(req.method + ' ' + req.url);
    res.writeHead(204).end();
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(async () => {
    server.closeAllConnections();
    await new Promise(resolve => server.close(resolve));
  });
  const runtime = new SourceRuntime();
  runtime.state.phase = 'ready';
  runtime.settlement = { port: server.address().port, instance: 'owned-fixture' };
  runtime.backend = { exitCode: null, signalCode: null };
  runtime.on('status', ({ phase }) => events.push(phase));
  let reentered;
  runtime.once('status', () => { reentered = runtime.stop(); });
  const first = runtime.stop();
  assert.equal(runtime.state.phase, 'stopping');
  assert.equal(runtime.controller.signal.aborted, true);
  await Promise.all([first, reentered, runtime.stop()]);
  await runtime.stop();
  assert.deepEqual(events, [
    'stopping', 'GET /health/desktop-settlement', 'POST /internal/maintenance/shutdown', 'stopped',
  ]);
});

test('a failed ownership release can be retried without allowing new children', async () => {
  const runtime = new SourceRuntime();
  const { group } = runtime;
  const child = { done: Promise.resolve({ signal: 'SIGTERM' }) };
  group.children.add(child);
  const denied = Object.assign(new Error('job handle locked'), { code: 'EPERM' });
  let attempts = 0;
  group.signal = (owned, signal) => {
    assert.equal(owned, child);
    if (signal === 'SIGTERM' && ++attempts === 1) throw denied;
  };
  group.running = () => false;
  const results = await Promise.allSettled([runtime.stop(), runtime.stop()]);
  for (const result of results) {
    assert.equal(result.status, 'rejected');
    assert.equal(result.reason, denied);
  }
  assert.equal(group.children.has(child), true);
  assert.equal(runtime.state.phase, 'stopping');
  assert.equal(group.stopping, true);
  const frame = Buffer.from('temporary-test-key');
  assert.throws(() => group.spawn('', [], { stdinFrame: frame }), /Startup was cancelled/);
  assert.equal(frame.every(byte => byte === 0), true);
  await Promise.all([runtime.stop(), runtime.stop()]);
  assert.equal(attempts, 2);
  assert.equal(group.children.size, 0);
  assert.equal(runtime.state.phase, 'stopped');
});
