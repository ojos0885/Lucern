import assert from 'node:assert/strict';
import { getEventListeners, once } from 'node:events';
import http from 'node:http';
import test from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';

import { closeProbeAgent, probe, waitReady } from '../src/processes.mjs';

async function loopback(t, respond) {
  const server = http.createServer(respond);
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(async () => {
    closeProbeAgent();
    server.closeAllConnections();
    await new Promise(resolve => server.close(resolve));
  });
  return 'http://127.0.0.1:' + server.address().port + '/health/ready';
}

test('a cancelled startup closes the active socket before a late ready reply', async t => {
  const controller = new AbortController();
  const reason = new Error('quit during startup');
  let closed;
  const peerClosed = new Promise(resolve => { closed = resolve; });
  const url = await loopback(t, req => {
    req.socket.once('close', closed);
    controller.abort(reason);
    // A server that is still loading will never send headers.
  });
  const pending = waitReady(url, { signal: controller.signal, timeout: 5000 });
  const checked = assert.rejects(pending, error => error === reason);
  let timer;
  try {
    await Promise.race([
      Promise.all([checked, peerClosed]),
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error('waiting for an aborted socket')), 2000);
      }),
    ]);
  } finally { clearTimeout(timer); }
});

test('a reply outside the startup deadline cannot promote the service to ready', async t => {
  const url = await loopback(t, (_req, res) => {
    const timer = setTimeout(() => res.end('late'), 250);
    res.on('close', () => clearTimeout(timer));
  });
  await assert.rejects(waitReady(url, { timeout: 80 }), /Timed out waiting/);
});

test('a successful response from a child that exited during the probe is stale', async t => {
  let alive = true;
  const url = await loopback(t, (_req, res) => {
    alive = false;
    res.end('ready');
  });
  await assert.rejects(waitReady(url, { alive: () => alive }), /exited early/);
});

test('a truncated 200 response fails and the next probe uses a fresh connection', async t => {
  let requests = 0;
  const url = await loopback(t, (_req, res) => {
    if (++requests === 1) {
      res.writeHead(200, { 'Content-Length': '12', Connection: 'close' });
      res.end('half');
    } else {
      res.end('ready');
    }
  });
  assert.equal(await probe(url), false);
  assert.equal(await probe(url), true);
});

test('a stalled response body cannot retain cancellation listeners or block the probe pool', async t => {
  const controller = new AbortController();
  let stall = true;
  const url = await loopback(t, (_req, res) => {
    if (stall) res.write('partial');
    else res.end('ready');
  });
  const signal = controller.signal;
  const attempts = await Promise.all(Array.from({ length: 8 }, () => probe(url, { signal, timeout: 100 })));
  assert.deepEqual(attempts, Array(8).fill(false));
  stall = false;
  for (let i = 0; i < 20; i++) assert.equal(await probe(url, { signal }), true);
  await delay(0);
  assert.equal(getEventListeners(signal, 'abort').length, 0);
});

test('offline loopback startup bypasses proxy changes and works after agent teardown', async t => {
  let intercepted = 0;
  const proxy = await loopback(t, (_req, res) => {
    intercepted += 1;
    res.writeHead(502).end();
  });
  const url = await loopback(t, (_req, res) => res.end('ready'));
  const keys = ['HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NO_PROXY'];
  const saved = keys.map(key => [key, process.env[key]]);
  t.after(() => {
    for (const [key, value] of saved) {
      if (value === undefined) delete process.env[key];
      else process.env[key] = value;
    }
  });
  process.env.NO_PROXY = '';
  for (const origin of [new URL(proxy).origin, 'http://127.0.0.1:1']) {
    process.env.HTTP_PROXY = process.env.HTTPS_PROXY = process.env.ALL_PROXY = origin;
    closeProbeAgent();
    await waitReady(url, { timeout: 1500 });
  }
  assert.equal(intercepted, 0);
});
