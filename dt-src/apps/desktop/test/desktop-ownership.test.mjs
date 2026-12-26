import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { createHmac } from 'node:crypto';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { once } from 'node:events';
import { ProcessGroup, abortable, killTree, waitForExit } from '../src/processes.mjs';
import { recoverFrontendPage } from '../src/desktop-navigation.mjs';
import { SourceRuntime } from '../src/runtime.mjs';
import { RotatingLogWriter } from '../src/rotating-log.mjs';
import { supervisorRequest } from '../src/backup-host.mjs';
import { EventEmitter } from 'node:events';

test('exited PIDs are removed, stale handles are not killed and done has a deadline', async () => {
  const group = new ProcessGroup();
  const child = group.spawn(process.execPath, ['-e', 'process.exit(0)']);
  await child.done;
  assert.equal(group.children.has(child), false);
  assert.equal(killTree(child), false);
  assert.equal(killTree({pid: 99, exitCode: null, signalCode: null, kill: signal => {
    assert.equal(signal, 0);
    return false;
  }}), false);
  await assert.rejects(waitForExit(new Promise(() => {}), 15), /not confirmed/);
});

test('abort before fork and during health RPC drops late completions', async () => {
  const controller = new AbortController();
  const child = new EventEmitter();
  child.connected = true;
  const messages = [];
  child.send = value => messages.push(value);
  const rpc = supervisorRequest(child, 'health-summary', {}, controller.signal);
  const gate = Promise.withResolvers();
  let forks = 0;
  const launch = abortable(gate.promise, controller.signal).then(() => forks++);
  controller.abort(new Error('revoked'));
  await Promise.all([assert.rejects(launch, /revoked/), assert.rejects(rpc, /revoked/)]);
  gate.resolve();
  assert.equal(messages[1].type, 'cancel-maintenance');
  assert.equal(child.listenerCount('message'), 0);
  assert.equal(forks, 0);
});

test('concurrent service exits recover independently and notify the page once both are healthy', async t => {
  let instance;
  const server = http.createServer((req, res) => {
    res.setHeader('Connection', 'close');
    const nonce = req.headers['x-lucern-health-challenge'];
    if (nonce) {
      assert.equal(req.headers['x-deeptutor-instance'], undefined);
      res.setHeader('x-lucern-health-proof', createHmac('sha256', instance)
        .update('lucern-health-v1:' + nonce).digest('hex'));
    }
    res.end(JSON.stringify({status: 'ready', auth_enabled: false}));
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => server.close());
  const port = server.address().port;
  const url = `http://127.0.0.1:${port}`;
  const runtime = new SourceRuntime();
  runtime.config = {runtimeHome: '.', pythonPath: 'python', nodePath: 'node', runtimeId: 'new'};
  runtime.state.phase = 'ready';
  runtime.backendLaunchSpec = {backendURL: url, env: {DEEPTUTOR_VAULT_STDIN: '1'}};
  runtime.frontendLaunchSpec = {entryURL: url, env: {}};
  runtime.settlement = {port, instance: 'old'};
  const spawned = [];
  runtime.group.spawn = (command, _, {env}) => {
    assert.equal(env.DEEPTUTOR_VAULT_STDIN, undefined);
    if (command === 'python') instance = env.DEEPTUTOR_DESKTOP_INSTANCE;
    spawned.push(command);
    return {exitCode: null, signalCode: null, done: new Promise(() => {})};
  };
  for (const role of ['backend', 'frontend']) {
    runtime[role] = {done: Promise.resolve(), exitCode: 1};
    runtime[role + 'Breaker'].recordFailure = () => ({allowRestart: true, delayMs: role === 'backend' ? 50 : 1});
  }
  const recovered = [];
  runtime.on('frontend-recovered', generation => recovered.push(generation));
  await Promise.all([runtime._recoverChild('backend'), runtime._recoverChild('frontend')]);
  assert.deepEqual(spawned.sort(), ['node', 'python']);
  assert.notEqual(instance, 'old');
  assert.deepEqual(recovered, [1]);
  assert.equal((await runtime.runtimeHealth()).healthy, true);
  instance = 'different';
  assert.equal(await runtime.ownedBackendReady(), false);
  await runtime._monitorServices();
  assert.equal(runtime.services.frontend.healthy, true);
  assert.equal(runtime.services.backend.healthy, false);
});

test('startup logging stays redacted and waits for permission checks before writing', async t => {
  const root = await mkdtemp(path.join(tmpdir(), 'log-admission-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const file = path.join(root, 'runtime.log');
  let unlock, started;
  const checking = new Promise(resolve => { started = resolve; });
  const permitted = new Promise(resolve => { unlock = resolve; });
  const writer = new RotatingLogWriter(file, {
    hardenDir: async () => {},
    hardenFile: async () => { started(); await permitted; },
    redact: line => line.replaceAll('fixture-secret', '[REDACTED]'),
  });
  void writer.write('boot\n');
  void writer.write('fixture-secret\n');
  await checking;
  const closing = writer.close();
  await assert.rejects(readFile(file), { code: 'ENOENT' });
  unlock();
  await closing;
  assert.equal(await readFile(file, 'utf8'), 'boot\n[REDACTED]\n');
  const denied = new RotatingLogWriter(file, {
    hardenDir: async () => { throw new Error('permission denied'); },
    redact: line => line.replaceAll('fixture-secret', '[REDACTED]'),
  });
  void denied.write('fixture-secret');
  await denied.close();
  assert.equal(denied.degraded, true);
  assert.equal(denied.tail.toString(), '[REDACTED]');
  assert.equal(await readFile(file, 'utf8'), 'boot\n[REDACTED]\n');
});

test('log close drains queued writes and sharing failures degrade to a bounded redacted tail', async t => {
  const root = await mkdtemp(path.join(tmpdir(), 'tail-'));
  t.after(() => rm(root, {recursive: true, force: true}));
  const file = path.join(root, 'runtime.log');
  const options = {hardenDir: async () => {}, hardenFile: async () => {}, maxBytes: 1024};
  const writer = new RotatingLogWriter(file, options);
  writer.write('first\n');
  writer.write('last\n');
  await writer.close();
  await writer.write('ignored');
  assert.equal(await readFile(file, 'utf8'), 'first\nlast\n');
  for (const code of ['EPERM', 'EBUSY']) {
    let retries = 0, warnings = 0;
    await writeFile(file, 'x'.repeat(1024));
    const log = new RotatingLogWriter(file, { ...options, maxFiles: 1,
      renameFile: async () => { retries++; throw Object.assign(new Error('sharing'), {code}); },
      onError: () => warnings++, redact: line => line.replaceAll('fixture-secret', '[REDACTED]'),
    });
    await log.open();
    await log.write('字'.repeat(70000));
    await log.write('fixture-secret');
    await log.close();
    assert.equal(retries, 4);
    assert.equal(warnings, 1);
    assert.ok(log.degraded && log.tail.length <= 65536);
    assert.match(log.tail.toString(), /\[REDACTED\]$/);
    assert.doesNotMatch(log.tail.toString(), /fixture-secret/);
  }
});

test('frontend recovery reconnects a live page and navigates only a stale page of the current owner', async () => {
  const origin = 'http://127.0.0.1:8012';
  const events = [];
  const options = {
    content: { isDestroyed: () => false, getURL: () => origin + '/learn',
      executeJavaScript: async code => events.push(code) },
    current: () => true, origin, entry: origin + '/home', inspect: async () => true,
    navigate: async url => events.push(url),
  };
  await recoverFrontendPage(options);
  assert.match(events[0], /online/);
  await recoverFrontendPage({ ...options, inspect: async () => false });
  assert.equal(events[1], origin + '/learn');
  let active = true;
  await recoverFrontendPage({ ...options, current: () => active, inspect: async () => { active = false; return false; } });
  assert.equal(events.length, 2);
});

test('handoff retries one late readiness probe on the same live backend only', async t => {
  const runtime = new SourceRuntime();
  runtime.config = { runtimeId: 'test-runtime' };
  runtime.state.phase = 'ready';
  runtime.settlement = { port: 41119, instance: 'local-test' };
  runtime.backend = { exitCode: null, signalCode: null };
  runtime.frontend = { exitCode: null, signalCode: null };
  const challenges = [];
  const budgets = [];
  const timeout = AbortSignal.timeout;
  t.mock.method(AbortSignal, 'timeout', ms => {
    budgets.push(ms);
    return timeout.call(AbortSignal, ms);
  });
  let mode = 'late';
  t.mock.method(globalThis, 'fetch', async (_url, { headers }) => {
    const nonce = headers['x-lucern-health-challenge'];
    challenges.push(nonce);
    if (mode === 'replaced') runtime.backend = { exitCode: null, signalCode: null };
    if (mode === 'timeout' || mode === 'replaced' || challenges.length === 1) {
      throw new DOMException('slow local process', 'TimeoutError');
    }
    const proof = createHmac('sha256', 'local-test').update('lucern-health-v1:' + nonce).digest('hex');
    return Response.json({ status: 'ready' }, {
      headers: { 'x-lucern-health-proof': mode === 'invalid' ? 'invalid' : proof },
    });
  });
  assert.equal((await runtime.runtimeHealth()).healthy, true);
  assert.equal(challenges.length, 2);
  assert.notEqual(challenges[0], challenges[1]);
  // A busy desktop can take longer than a normal poll on the second probe.
  // Only the handoff retry gets extra time, within the existing outer deadline.
  assert.equal(budgets[0], 2500);
  assert.ok(budgets[1] > budgets[0] && budgets[1] <= 8000);
  mode = 'invalid';
  assert.equal((await runtime.runtimeHealth()).healthy, false);
  assert.equal(challenges.length, 3);
  mode = 'timeout';
  assert.equal((await runtime.runtimeHealth()).healthy, false);
  assert.equal(challenges.length, 5);
  mode = 'replaced';
  assert.equal((await runtime.runtimeHealth()).healthy, false);
  assert.equal(challenges.length, 6);
});

test('an inconclusive first settlement probe does not cut off a busy owned backend', async t => {
  const requests = [];
  let running = true;
  const server = http.createServer((req, res) => {
    assert.equal(req.headers['x-deeptutor-instance'], 'local-test');
    requests.push(req.url);
    res.setHeader('Connection', 'close');
    if (req.url === '/health/desktop-settlement') {
      if (requests.length === 1) return req.socket.destroy();
      res.writeHead(requests.length === 2 ? 202 : 204).end();
    } else {
      assert.equal(req.method, 'POST');
      assert.equal(req.url, '/internal/maintenance/shutdown');
      res.writeHead(202).end();
      running = false;
    }
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => server.close());
  const runtime = new SourceRuntime();
  runtime.backend = {};
  runtime.settlement = { port: server.address().port, instance: 'local-test' };
  runtime.group = { alive: child => child === runtime.backend && running, stop: async () => {} };
  await runtime.stop();
  assert.deepEqual(requests, [
    '/health/desktop-settlement', '/health/desktop-settlement', '/health/desktop-settlement',
    '/internal/maintenance/shutdown',
  ]);
  assert.equal(runtime.state.phase, 'stopped');
});
