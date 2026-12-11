import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { SourceRuntime } from '../src/runtime.mjs';

test('source desktop waits for this instance to finish billing before stopping its processes', async () => {
  const events = [];
  const server = createServer((req, res) => {
    assert.equal(req.headers['x-deeptutor-instance'], 'this-instance');
    if (req.url === '/internal/maintenance/shutdown') {
      assert.equal(req.method, 'POST');
      events.push('shutdown');
      res.writeHead(202).end();
      return;
    }
    assert.equal(req.url, '/health/desktop-settlement');
    events.push('probe');
    res.writeHead(events.length === 1 ? 202 : 204).end();
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  try {
    const runtime = new SourceRuntime();
    runtime.settlement = { port: server.address().port, instance: 'this-instance' };
    runtime.backend = {};
    runtime.group = { alive: () => !events.includes('shutdown'), stop: async () => events.push('stop') };
    await runtime.stop();
    assert.deepEqual(events, ['probe', 'probe', 'shutdown', 'stop']);
  } finally {
    await new Promise(resolve => server.close(resolve));
  }
});

test('attached desktop stops without probing another server', async () => {
  const runtime = new SourceRuntime();
  let stops = 0;
  runtime.group = { stop: async () => { stops += 1; } };
  await runtime.stop();
  await runtime.stop();
  assert.equal(stops, 1);
});
