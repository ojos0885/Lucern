import assert from 'node:assert/strict';
import { EventEmitter, once } from 'node:events';
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import http from 'node:http';
import { syncBuiltinESMExports } from 'node:module';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';
import timers from 'node:timers/promises';
import { SourceRuntime } from '../src/runtime.mjs';

function worker() {
  const done = Promise.withResolvers();
  return {
    exitCode: null, signalCode: null, done: done.promise,
    exit({ code = null, signal = null, error } = {}) {
      this.exitCode = code;
      this.signalCode = signal;
      this.failure = error;
      done.resolve({ code, signal, error });
    },
  };
}

function fixture(t, onSpawn) {
  const logs = [], delays = [], signals = [], children = [], recovered = [], launches = [];
  const runtime = new SourceRuntime({ log: line => logs.push(line) });
  const old = worker();
  const backend = runtime.services.backend;
  runtime.state.phase = 'ready';
  runtime.config = { pythonPath: 'python', runtimeHome: '.' };
  runtime.backend = old;
  runtime.frontend = worker();
  runtime.backendLaunchSpec = { backendURL: 'http://127.0.0.1:18801', env: {} };
  runtime.frontendLaunchSpec = { entryURL: 'http://127.0.0.1:18802' };
  runtime._watchChild('backend', old);
  runtime.group.signal = (child, signal) => {
    signals.push({ child, signal, generation: backend.generation });
    child.exit({ signal });
  };
  runtime.group.spawn = (_, __, options) => {
    launches.push(options);
    const child = worker();
    children.push(child);
    onSpawn?.(child, children.length);
    return child;
  };
  runtime.ownedBackendReady = async () => runtime.backend !== old;
  runtime.on('backend-recovered', generation => recovered.push({
    generation, current: backend.generation, healthy: backend.healthy, phase: runtime.state.phase,
  }));

  let now = 1000;
  runtime.backendBreaker.clock = () => now;
  runtime.backendBreaker.markStarted();
  t.mock.method(timers, 'setTimeout', async (ms, _, { signal }) => {
    signal.throwIfAborted();
    delays.push(ms);
    now += ms;
  });
  // runtime.mjs and processes.mjs both use the named timers/promises import.
  syncBuiltinESMExports();
  t.after(() => { t.mock.restoreAll(); syncBuiltinESMExports(); });
  t.mock.method(http, 'get', (_, __, respond) => {
    const request = new EventEmitter();
    queueMicrotask(() => {
      const response = new EventEmitter();
      respond(Object.assign(response, { statusCode: 200, complete: true, resume() {} }));
      response.emit('end');
      request.emit('close');
    });
    return request;
  });
  return { runtime, old, backend, logs, delays, signals, children, recovered, launches, advance: ms => { now += ms; } };
}

for (const action of ['suspend', 'resume', 'suspend-resume']) {
  test(`a health check spanning ${action} cannot change health or consume a retry`, async t => {
    const { runtime, backend, launches } = fixture(t);
    backend.healthy = true;
    backend.misses = 5;
    const answer = Promise.withResolvers();
    let probeSignal;
    runtime.ownedBackendReady = ({ requestSignal } = {}) => {
      probeSignal = requestSignal;
      return answer.promise;
    };
    const checking = runtime._monitorServices();
    if (action.includes('suspend')) runtime.onPowerSuspend();
    if (action.includes('resume')) runtime.onPowerResume();
    runtime.resumeGraceUntil = 0; // Even a long-delayed pre-sleep result is stale.
    answer.resolve(false);
    await checking;
    assert.equal(backend.misses, 0);
    assert.equal(backend.healthy, true);
    assert.equal(probeSignal.aborted, true);
    assert.equal(runtime.services.frontend.healthy, false);
    assert.equal(launches.length, 0);
    if (action === 'suspend') runtime.onPowerResume();
    runtime.resumeGraceUntil = 0;
    await runtime._monitorServices();
    assert.equal(backend.misses, 1);
  });
}

test('workers lost during sleep restart once on wake without spending retries while asleep', async t => {
  const { runtime, old, backend, launches, delays, recovered } = fixture(t);
  runtime._watchChild('frontend', runtime.frontend);
  runtime.onPowerSuspend();
  old.exit({ code: 2 });
  runtime.frontend.exit({ code: 2 });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(backend.generation, 0);
  assert.deepEqual(launches, []);
  assert.deepEqual(delays, []);
  runtime.onPowerResume();
  runtime.onPowerResume();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(launches.length, 2);
  assert.equal(recovered.length, 1);
  assert.equal(backend.healthy, true);
  assert.equal(runtime.services.frontend.healthy, true);
  assert.equal(runtime.services.frontend.generation, 1);
});

for (const action of ['resume', 'stop']) {
  test(`suspend during recovery pauses the pending spawn until ${action}`, async t => {
    const { runtime, old, launches, recovered } = fixture(t);
    old.exit({ code: 2 });
    const pending = runtime._recoverChild('backend');
    runtime.onPowerSuspend();
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(launches.length, 0);
    if (action === 'stop') await runtime.stop();
    else runtime.onPowerResume();
    await pending;
    assert.equal(launches.length, action === 'stop' ? 0 : 1);
    assert.equal(recovered.length, launches.length);
  });
}

test('six misses retire the old watcher before SIGTERM and recover once', async t => {
  const { runtime, old, backend, logs, delays, signals, children, recovered, advance } = fixture(t);
  const generation = backend.generation;
  for (let i = 0; i < 5; i++) {
    advance(5000);
    await runtime._monitorServices();
  }
  assert.equal(signals.length, 0);
  assert.equal(backend.misses, 5);
  advance(5000);
  await runtime._monitorServices();
  assert.equal(runtime.state.phase, 'ready', runtime.state.message);
  assert.deepEqual(signals, [{ child: old, signal: 'SIGTERM', generation: generation + 1 }]);
  assert.deepEqual(delays, [2000]);
  assert.equal(children.length, 1);
  assert.equal(runtime.backend, children[0]);
  assert.equal(backend.pending, false);
  assert.equal(backend.recovering, false);
  assert.equal(backend.misses, 0);
  assert.deepEqual(recovered, [{ generation: generation + 1, current: generation + 1, healthy: true, phase: 'ready' }]);
  assert.ok(logs.every(line => /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z /.test(line)));
  assert.match(logs.join(''), /reason=probe .*stage=old-exit .*signal=SIGTERM/);
  assert.match(logs.join(''), /stage=respawn outcome=ready/);

  // The new watch remains armed after recovery completes.
  const next = once(runtime, 'backend-recovered');
  runtime.backend.exit({ code: 7 });
  await next;
  assert.equal(children.length, 2);
  assert.equal(signals.length, 1);
  assert.deepEqual(delays, [2000, 5000]);
  assert.match(logs.join(''), /reason=unexpected-exit .*stage=old-exit .*code=7/);
});

test('a fast original outage and two genuine replacement exits still reach the 12s retry', async t => {
  const { runtime, old, backend, logs, delays, children, launches, recovered } = fixture(t, (child, index) => {
    if (index === 1) child.exit({ code: 12 });
  });
  runtime.backendLaunchSpec.env = {
    DEEPTUTOR_PREFLIGHT_DONE: '1', DEEPTUTOR_VAULT_STDIN: '1', LUCERN_VAULT_PATH: 'fixture-vault',
  };
  runtime.ownedBackendReady = async () => {
    if (children.length === 2) runtime.backend.exit({ signal: 'SIGKILL' });
    return true;
  };
  old.exit({ code: 1 });
  const recovery = runtime._recoverChild('backend');
  runtime.onPowerResume(); // A concurrent report of the same outage must be harmless.
  await recovery;
  assert.equal(runtime.state.phase, 'ready');
  assert.deepEqual(delays, [2000, 5000, 12000]);
  assert.equal(children.length, 3);
  assert.deepEqual(recovered, [{ generation: 3, current: 3, healthy: true, phase: 'ready' }]);
  assert.equal(backend.recovering, false);
  assert.equal(backend.pending, false);
  assert.equal(runtime.backendBreaker.failures.length, 3);
  assert.equal(runtime.backendBreaker.consecutiveFastExits, 2);
  assert.match(logs.join(''), /attempt=1 stage=respawn outcome=exited code=12/);
  assert.match(logs.join(''), /attempt=2 stage=respawn outcome=exited .*signal=SIGKILL/);
  assert.match(logs.join(''), /attempt=3 stage=respawn outcome=ready/);
  for (const { env, stdinFrame } of launches) {
    assert.equal(env.DEEPTUTOR_PREFLIGHT_DONE, undefined);
    assert.equal(env.DEEPTUTOR_VAULT_STDIN, '1');
    assert.equal(env.LUCERN_VAULT_PATH, 'fixture-vault');
    assert.equal(stdinFrame.toString(), '{"status":"locked"}\n');
    assert.ok(!logs.join('').includes(env.DEEPTUTOR_DESKTOP_INSTANCE));
  }
  assert.equal(new Set(launches.map(item => item.stdinFrame)).size, 3);
  assert.equal(new Set(launches.map(item => item.env.DEEPTUTOR_DESKTOP_INSTANCE)).size, 3);
  assert.doesNotMatch(logs.join(''), /fixture-vault|kek_b64/);
});

test('resume of a dead unmanaged worker keeps stdin disabled and ignores duplicate recovery requests', async t => {
  const { runtime, old, backend, launches, recovered, delays } = fixture(t);
  runtime.backendLaunchSpec.env = { DEEPTUTOR_VAULT_STDIN: '1' };
  old.exit({ code: 2 });
  const ready = once(runtime, 'backend-recovered');
  runtime.onPowerResume();
  runtime.onPowerResume();
  await ready;
  assert.equal(launches.length, 1);
  assert.equal(launches[0].env.DEEPTUTOR_VAULT_STDIN, undefined);
  assert.equal(launches[0].stdinFrame, undefined);
  assert.deepEqual(delays, [2000]);
  assert.equal(recovered.length, 1);
  assert.equal(backend.pending, false);
});

async function bundledPaths(t) {
  const root = await mkdtemp(path.join(tmpdir(), 'lucern-recovery-hint-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const sourcePath = path.join(root, 'source'), webPath = path.join(root, 'web');
  await mkdir(path.join(sourcePath, 'deeptutor/api'), { recursive: true });
  await mkdir(webPath);
  await writeFile(path.join(sourcePath, 'deeptutor/api/desktop_server.py'), '');
  await writeFile(path.join(sourcePath, 'deeptutor/__version__.py'), '');
  await writeFile(path.join(webPath, 'server.js'), '');
  await writeFile(path.join(webPath, '.desktop-relative-api'), '1');
  return { root, sourcePath, webPath };
}

for (const [step, expectedLaunches] of [
  ['checking', 0], ['startingCore', 0], ['preparingUi', 1], ['openingSpace', 1],
  ['backend-ready', 2], ['ready', 2],
]) {
  test('quit at ' + step + ' cannot finish startup or leave a monitor running', async t => {
    const { root, sourcePath, webPath } = await bundledPaths(t);
    const { runtime, launches } = fixture(t);
    const statuses = [];
    let stop;
    let initializations = 0;
    runtime.group.run = async () => { initializations++; };
    runtime._canContactBackend = () => false;
    runtime.on('status', state => {
      statuses.push(state.step);
      if (state.step === step) stop = runtime.stop();
    });
    if (step === 'backend-ready') runtime.once('backend-ready', () => { stop = runtime.stop(); });
    t.after(() => clearInterval(runtime.monitor));
    const bootstrap = expectedLaunches ? undefined : {
      file: path.join(root, 'fixture-vault'),
      frame: { status: 'unlocked', kid: 'abcd1234', kek_b64: 'fixture-secret' },
    };
    await runtime.start({
      schemaVersion: 1, mode: 'bundled', pythonPath: process.execPath, nodePath: process.execPath,
      sourcePath, webPath, runtimeHome: path.join(root, 'home'),
    }, path.join(root, 'cache'), bootstrap);
    assert.ok(stop);
    await stop;
    assert.equal(bootstrap?.frame.kek_b64, undefined);
    assert.equal(runtime.state.phase, 'stopped', statuses.join(', '));
    assert.deepEqual(statuses.slice(statuses.indexOf('stopping')), ['stopping', 'stopped']);
    assert.equal(initializations, step === 'checking' ? 0 : 1);
    assert.equal(launches.length, expectedLaunches);
    assert.equal(runtime.monitor, undefined);
    assert.equal(runtime.services.backend.healthy, false);
    assert.equal(runtime.services.frontend.healthy, false);
  });
}

for (const status of ['locked', 'unlocked', 'unconfigured']) {
  test(`managed startup in ${status} state retains only the public hint for a replacement`, async t => {
    const { root, sourcePath, webPath } = await bundledPaths(t);
    const { runtime, launches, logs } = fixture(t);
    runtime.group.run = async () => {};
    const frame = { status, kid: status === 'unconfigured' ? null : 'abcd1234', reason: 'fixture-secret' };
    if (status === 'unlocked') frame.kek_b64 = 'fixture-secret';
    await runtime.start({
      schemaVersion: 1, mode: 'bundled', pythonPath: process.execPath, nodePath: process.execPath,
      sourcePath, webPath, runtimeHome: path.join(root, 'home'),
    }, path.join(root, 'cache'), { file: path.join(root, 'fixture-vault'), frame });
    clearInterval(runtime.monitor);
    assert.equal(runtime.state.phase, 'ready', runtime.state.message);
    launches[0].stdinFrame.fill(0);
    const hint = status === 'unconfigured' ? { status } : { status: 'locked', kid: 'abcd1234' };
    assert.deepEqual(runtime.vaultHint, hint);
    assert.equal(frame.kek_b64, undefined);
    runtime.backend.exit({ code: 1 });
    await runtime._recoverChild('backend');
    assert.deepEqual(JSON.parse(launches.at(-1).stdinFrame.toString()), hint);
    runtime.vaultHint = { status: 'locked', kid: '1234abcd', kek_b64: 'fixture-secret' };
    runtime.backend.exit({ code: 2 });
    await runtime._recoverChild('backend');
    assert.deepEqual(JSON.parse(launches.at(-1).stdinFrame.toString()), { status: 'locked', kid: '1234abcd' });
    assert.doesNotMatch(logs.join(''), /fixture-secret/);
    runtime.vaultHint = { status: 'unlocked', kid: ['1234abcd'] };
    assert.deepEqual(runtime.vaultHint, { status: 'locked' });
    runtime.vaultHint = { status: 'unlocked', kid: 'abcde123\nfixture-secret' };
    assert.deepEqual(runtime.vaultHint, { status: 'locked' });
  });
}

test('no instance-bearing maintenance or shutdown request reaches an unverified replacement', async t => {
  const { runtime, old, recovered } = fixture(t);
  runtime.settlement = runtime.warmup = { port: 18801, instance: 'initial-worker' };
  const checking = Promise.withResolvers(), ownership = Promise.withResolvers();
  runtime.ownedBackendReady = () => { checking.resolve(); return ownership.promise; };
  const requests = [];
  t.mock.method(globalThis, 'fetch', async url => { requests.push(url); return Response.json({}); });
  t.mock.method(http, 'request', (options, respond) => {
    requests.push(options.path);
    const request = new EventEmitter();
    request.end = () => respond({ statusCode: 204, resume() {} });
    return request;
  });
  syncBuiltinESMExports();
  old.exit({ code: 1 });
  const recovery = runtime._recoverChild('backend');
  await checking.promise;
  runtime.onPowerSuspend();
  runtime.onPowerResume();
  runtime.onTrayForeground();
  await runtime.contentReady();
  await runtime.stop();
  ownership.resolve(true);
  await recovery;
  assert.equal(runtime.state.phase, 'stopped');
  assert.deepEqual(requests, []);
  assert.deepEqual(recovered, []);
});

test('power events and warmup still reach the initial and authenticated replacement workers', async t => {
  const { runtime, old } = fixture(t);
  runtime.settlement = runtime.warmup = { port: 18801, instance: 'initial-worker' };
  const requests = [];
  t.mock.method(globalThis, 'fetch', async (url, { headers }) => {
    const instance = new Headers(headers).get('x-deeptutor-instance');
    requests.push([new URL(url).pathname, instance === runtime.settlement.instance]);
    return Response.json({});
  });
  runtime.onTrayBackground();
  old.exit({ code: 1 });
  await runtime._recoverChild('backend');
  runtime.onPowerResume();
  await runtime.contentReady();
  assert.deepEqual(requests, [
    ['/internal/maintenance/power-event', true],
    ['/internal/maintenance/power-event', true],
    ['/health/desktop-home-ready', true],
  ]);
});

test('a replacement without a readiness proof cannot fall back to sending an instance secret', async t => {
  const runtime = new SourceRuntime();
  runtime.state.phase = 'ready';
  runtime.backend = worker();
  runtime.services.backend.generation = 1;
  runtime.settlement = { port: 18801, instance: 'replacement-worker' };
  const headers = [];
  t.mock.method(globalThis, 'fetch', async (_, options) => {
    headers.push(Object.keys(options.headers));
    return Response.json({ status: 'ready', auth_enabled: false });
  });
  assert.equal(await runtime.ownedBackendReady(), false);
  assert.deepEqual(headers, [['x-lucern-health-challenge']]);
});

test('three failed fast replacements trip once, logging only safe exit fields', async t => {
  const secret = 'fixture-secret';
  const { runtime, old, logs, children, delays, recovered } = fixture(t, (child, index) => {
    if (index === 1) child.exit({ error: new TypeError(secret) });
    if (index === 2) child.exit({ code: secret, signal: secret, error: { name: secret } });
    if (index === 3) child.exit({ code: 23 });
  });
  old.exit({ error: new SyntaxError(secret) });
  await runtime._recoverChild('backend');
  assert.equal(runtime.state.phase, 'error');
  assert.equal(runtime.backendBreaker.tripped, true);
  assert.equal(children.length, 3);
  assert.deepEqual(delays, [2000, 5000, 12000]);
  assert.deepEqual(recovered, []);
  const output = logs.join('');
  assert.match(output, /stage=old-exit .*error=SyntaxError/);
  assert.match(output, /attempt=1 stage=respawn outcome=exited .*error=TypeError/);
  assert.match(output, /attempt=2 stage=respawn outcome=exited code=none signal=none error=Error/);
  assert.match(output, /attempt=3 stage=respawn outcome=exited code=23/);
  assert.match(output, /stage=breaker outcome=tripped limit=fast-exits failures=4 fastExits=3/);
  assert.equal(logs.filter(line => line.includes('outcome=failed')).length, 1);
  assert.ok(!output.includes(secret));
});

for (const [lifetime, limit] of [[11000, 'failure-window'], [59000, 'attempts']]) {
  test(`slow respawn failures remain bounded by ${limit}`, async t => {
    const { runtime, old, logs, delays, children, advance } = fixture(t);
    runtime.ownedBackendReady = async () => {
      advance(lifetime);
      runtime.backend.exit({ code: 1 });
      return false;
    };
    old.exit({ code: 1 });
    await runtime._recoverChild('backend');
    assert.equal(runtime.state.phase, 'error');
    assert.equal(children.length, 3);
    assert.deepEqual(delays, [2000, 5000, 12000]);
    assert.ok(logs.some(line => line.includes('stage=breaker outcome=tripped limit=' + limit)));
  });
}

for (const action of ['stop', 'fail']) {
  test(`${action} cancels recovery while waiting for the old worker to exit`, async t => {
    const { runtime, old, backend, children, delays, recovered } = fixture(t);
    const recovery = runtime._recoverChild('backend');
    assert.equal(backend.recovering, true);
    if (action === 'stop') await runtime.stop();
    else await runtime.fail(new Error('other service failed'));
    await recovery;
    old.exit({ code: 1 });
    await old.done;
    assert.equal(runtime.state.phase, action === 'stop' ? 'stopped' : 'error');
    assert.equal(backend.recovering, false);
    assert.equal(backend.pending, false);
    assert.deepEqual(delays, []);
    assert.deepEqual(children, []);
    assert.deepEqual(recovered, []);
  });
}

test('a live replacement failing ownership is rejected without announcing recovery', async t => {
  const { runtime, old, logs, recovered, children } = fixture(t);
  runtime.ownedBackendReady = async () => false;
  old.exit({ code: 1 });
  await runtime._recoverChild('backend');
  assert.equal(runtime.state.phase, 'error');
  assert.deepEqual(recovered, []);
  assert.equal(children.length, 1);
  assert.match(logs.join(''), /attempt=1 stage=ownership outcome=failed error=Error/);
});

for (const [code, failures, attempts, phase] of [
  ['ENOMEM', 2, 3, 'ready'], ['ENOMEM', 3, 3, 'error'], ['EAGAIN', 1, 2, 'ready'], ['ENOENT', 1, 1, 'error'],
]) {
  test(`synchronous ${code} leaves the backend in ${phase} after ${failures} failed launches`, async t => {
    const { runtime, logs, delays, signals, recovered } = fixture(t);
    const spawn = runtime.group.spawn;
    let count = 0;
    runtime.group.spawn = (...args) => {
      if (++count <= failures) throw Object.assign(new Error('fixture-secret'), { code });
      return spawn(...args);
    };
    await runtime._recoverChild('backend', 'probe');
    assert.equal(count, attempts);
    assert.equal(runtime.state.phase, phase);
    assert.equal(signals.length, 1);
    assert.deepEqual(delays, [2000, 5000, 12000].slice(0, attempts));
    assert.equal(recovered.length, phase === 'ready' ? 1 : 0);
    assert.equal(logs.filter(line => line.includes('stage=spawn outcome=failed error=Error errno=' + code)).length, failures);
    assert.doesNotMatch(logs.join(''), /fixture-secret/);
  });
}

test('missing exit confirmation fails closed without overlapping workers', async t => {
  const { runtime, logs, children, delays } = fixture(t);
  const timeout = Promise.withResolvers();
  runtime.group.signal = () => {};
  t.mock.method(globalThis, 'setTimeout', (callback, ms) => { timeout.resolve({ callback, ms }); });
  const recovery = runtime._recoverChild('backend', 'probe');
  const timer = await timeout.promise;
  assert.equal(timer.ms, 5000);
  timer.callback();
  await recovery;
  assert.equal(runtime.state.phase, 'error');
  assert.equal(children.length, 0);
  assert.deepEqual(delays, []);
  assert.match(logs.join(''), /reason=probe .*stage=old-exit outcome=failed error=Error/);
});

test('direct runtime failures log a timestamp and a safe class without sensitive text', async () => {
  const lines = [];
  const runtime = new SourceRuntime({ log: line => lines.push(line) });
  await runtime.fail(Object.assign(new RangeError('fixture-secret'), { code: 'fixture-secret' }));
  assert.equal(lines.length, 1);
  assert.match(lines[0], /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z runtime outcome=failed error=RangeError\n$/);
});

test('backend healthy reset and the frontend retry policy stay intact', async t => {
  const { runtime, old, advance } = fixture(t);
  old.exit({ code: 1 });
  await runtime._recoverChild('backend');
  advance(120000);
  await runtime._monitorServices();
  assert.equal(runtime.backendBreaker.failures.length, 0);
  const web = runtime.frontendBreaker;
  web.clock = runtime.backendBreaker.clock;
  for (const delay of [1000, 2000, 5000]) {
    web.markStarted();
    advance(11000);
    assert.equal(web.recordFailure().delayMs, delay);
  }
  assert.equal(web.recordFailure().allowRestart, false);
  web.reset();
  web.markStarted();
  assert.equal(web.recordFailure().allowRestart, true);
  web.markStarted();
  assert.equal(web.recordFailure().allowRestart, false);
});
