import assert from 'node:assert/strict';
import { once } from 'node:events';
import { createServer } from 'node:http';
import test from 'node:test';
import { maintenanceRequest } from '../src/backup-host.mjs';
import { exportDesktopDiagnostics } from '../src/diagnostics-export.mjs';
import { SourceRuntime } from '../src/runtime.mjs';
import { vaultIpcGate } from '../src/vault-kek.mjs';

const origin = 'http://127.0.0.1:18723';
const owner = { port: 18723, instance: 'fixture' };

function runtime() {
  const service = new SourceRuntime();
  service.state.phase = 'ready';
  service.settlement = service.warmup = owner;
  service.backend = { exitCode: null, signalCode: null };
  return service;
}

function stalled(status = 503, headers = {}) {
  let cancelled = 0;
  const body = new ReadableStream({ cancel() { ++cancelled; } });
  const response = new Response(body, { status, headers });
  return { response, closed: () => cancelled };
}

test('rejecting a stalled maintenance response closes the real socket before the transport timeout', async t => {
  const closed = Promise.withResolvers();
  const server = createServer((req, res) => {
    res.on('close', closed.resolve);
    res.writeHead(503).write('partial');
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(async () => {
    server.closeAllConnections();
    await new Promise(resolve => server.close(resolve));
  });
  await assert.rejects(maintenanceRequest({ ...owner, port: server.address().port }, 'health-summary'), /503/);
  let timer;
  try {
    const timeout = new Promise(resolve => { timer = setTimeout(() => resolve(false), 2000); });
    assert.equal(await Promise.race([closed.promise.then(() => true), timeout]), true);
  } finally {
    clearTimeout(timer);
  }
});

test('stopping the runtime cancels pending power and home-ready requests without a late warning', async t => {
  const service = runtime(), log = [], pending = [];
  service.group.log = message => log.push(message);
  t.mock.method(globalThis, 'fetch', (url, { signal, body }) => {
    const request = Promise.withResolvers();
    pending.push({ kind: body ? JSON.parse(body).state : 'warmup', signal });
    signal.addEventListener('abort', () => request.reject(signal.reason), { once: true });
    return request.promise;
  });
  service.onTrayBackground();
  service.onPowerSuspend();
  service.onPowerResume();
  const warming = service.contentReady();
  assert.deepEqual(pending.map(item => item.kind), ['tray_background', 'suspend', 'resume', 'warmup']);
  assert.equal(pending.some(item => item.signal.aborted), false);

  // A dead backend cannot answer the pending requests or participate in shutdown.
  service.backend.exitCode = 1;
  await service.stop();
  assert.deepEqual(pending.filter(item => !item.signal.aborted).map(item => item.kind), []);
  await warming;
  assert.deepEqual(log, []);
});

test('power callbacks during settlement do not start new work or suppress graceful shutdown', async t => {
  const service = runtime(), paths = [];
  const server = createServer((req, res) => {
    paths.push(req.url);
    service.onPowerSuspend();
    service.onPowerResume();
    service.onTrayForeground();
    res.writeHead(204).end();
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(async () => {
    server.closeAllConnections();
    await new Promise(resolve => server.close(resolve));
  });
  service.settlement = { ...owner, port: server.address().port };
  t.mock.method(globalThis, 'fetch', async (url, { signal }) => {
    paths.push(new URL(url).pathname);
    signal.throwIfAborted();
    return new Response(null, { status: 204 });
  });
  await service.stop();
  assert.deepEqual(paths, ['/health/desktop-settlement', '/internal/maintenance/shutdown']);
  assert.equal(service.suspended, false);
});

test('both challenge and legacy health errors close their bodies without granting ownership', async t => {
  const service = runtime();
  const first = stalled(), second = stalled();
  const replies = [first.response, Response.json({ status: 'ready' }), second.response];
  t.mock.method(globalThis, 'fetch', async () => replies.shift());
  assert.equal(await service.ownedBackendReady(), false);
  assert.equal(await service.ownedBackendReady(), false);
  assert.equal(replies.length, 0);
  assert.deepEqual([first.closed(), second.closed()], [1, 1]);
});

for (const status of [200, 503]) {
  test(`power and home-ready headers release unused HTTP ${status} bodies`, async t => {
    const service = runtime();
    const first = stalled(status), second = stalled(status);
    const replies = [first.response, second.response];
    t.mock.method(globalThis, 'fetch', async () => replies.shift());
    service.onTrayForeground();
    await service.contentReady();
    assert.deepEqual([first.closed(), second.closed()], [1, 1]);
  });
}

test('denied vault status drops the body and never invokes the private operation', async () => {
  const denied = stalled(403);
  const gate = vaultIpcGate({ getOrigin: () => origin, assertTrustedContent: () => {} });
  const event = { sender: { session: { fetch: async () => denied.response } } };
  await assert.rejects(gate(event, 'vault-unlock', () => assert.fail('unexpected unlock')), /administrator/);
  assert.equal(denied.closed(), 1);
});

for (const failure of ['preview', 'export', 'filename']) {
  test(`rejected diagnostic ${failure} closes the stream without choosing a file`, async () => {
    const bad = failure === 'filename' ? stalled(200, { 'content-type': 'application/zip' }) : stalled(403);
    const session = { fetch: async url => {
      const response = failure !== 'preview' && url.includes('/preview?')
        ? Response.json({ redaction_gate: { passed: true, zero_leak_verified: true, pass2_findings: 0 } })
        : bad.response;
      Object.defineProperty(response, 'url', { value: url });
      return response;
    } };
    await assert.rejects(exportDesktopDiagnostics({ origin, session, chooseFile: () => assert.fail('unexpected file dialog') }),
      /administrator|privacy checks|filename/);
    assert.equal(bad.closed(), 1);
  });
}

test('shutdown discards a response body without waiting for a stalled cancellation handshake', async t => {
  const server = createServer((req, res) => res.writeHead(204).end());
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(async () => {
    server.closeAllConnections();
    await new Promise(resolve => server.close(resolve));
  });
  const service = runtime();
  service.settlement = { ...owner, port: server.address().port };
  let cancelled = 0;
  const body = new ReadableStream({ cancel() { ++cancelled; return new Promise(() => {}); } });
  t.mock.method(globalThis, 'fetch', async () => new Response(body));
  let timer;
  try {
    const timeout = new Promise(resolve => { timer = setTimeout(() => resolve(false), 2000); });
    assert.equal(await Promise.race([service.stop().then(() => true), timeout]), true);
    assert.equal(cancelled, 1);
  } finally {
    clearTimeout(timer);
  }
});
