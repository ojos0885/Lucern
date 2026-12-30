import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import { setTimeout as delay } from 'node:timers/promises';
import http from 'node:http';
import net from 'node:net';
import path from 'node:path';
import { createRedactingWriter } from './log-redactor.mjs';
import { WINDOWS } from './platform.mjs';

const require = createRequire(import.meta.url);

export function liveChild(child) {
  if (!child?.pid || child.exitCode !== null || child.signalCode !== null) return false;
  // ChildProcess.kill(0) checks the retained libuv process handle on Windows.
  try { return child.kill(0); } catch { return false; }
}

export function killTree(child, log = () => {}) {
  if (!liveChild(child)) return false;
  // Closing the wrapper handle tree releases its kill-on-close Job. Avoid
  // resolving a numeric PID again when the owner has a process handle.
  if (child.ownsJob) return child.kill('SIGKILL');
  const { spawnSync } = require('node:child_process');
  const taskkill = path.join(process.env.SystemRoot ?? 'C:\\Windows', 'System32', 'taskkill.exe');
  const result = spawnSync(taskkill, ['/PID', String(child.pid), '/T', '/F'], {
    windowsHide: true, encoding: 'utf8', timeout: 4000,
  });
  if (result.status !== 0) log('Could not confirm taskkill completion\n');
  return result.status === 0;
}

export async function waitForExit(done, timeout = 5000) {
  let timer;
  try {
    return await Promise.race([done, new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error('Process ownership release was not confirmed')), timeout);
    })]);
  } finally { clearTimeout(timer); }
}

// Publish the attempt before a status listener or child callback can reenter
// stop(). Only successful release is final. A failed attempt keeps ownership.
export function stopOnce(owner, release) {
  if (owner.stopPromise) return owner.stopPromise;
  const { promise, resolve, reject } = Promise.withResolvers();
  owner.stopPromise = promise;
  release().then(resolve, error => {
    owner.stopPromise = undefined;
    reject(error);
  });
  return promise;
}

export class ProcessGroup {
  constructor(log = () => {}) { this.children = new Set(); this.log = log; this.stopping = false; }

  spawn(command, args, options = {}) {
    if (this.stopping) {
      options.stdinFrame?.fill(0);
      throw new Error('Startup was cancelled');
    }
    // POSIX children lead their own process group; Windows children stay in this tree for taskkill /T.
    if (WINDOWS && this.jobPython) {
      args = ['-S', '-m', 'deeptutor.runtime.owned_process', command, ...args];
      command = this.jobPython;
    }
    const { stdinFrame, ...spawnOptions } = options;
    if (WINDOWS && this.jobPython) {
      spawnOptions.env = { ...(spawnOptions.env ?? process.env), LUCERN_SUPERVISOR_PID: String(process.pid) };
    }
    let child;
    try {
      child = spawn(command, args, { ...spawnOptions, detached: !WINDOWS, windowsHide: true,
        shell: false, stdio: [stdinFrame ? 'pipe' : 'ignore', 'pipe', 'pipe'] });
    } catch (error) {
      stdinFrame?.fill(0);
      throw error;
    }
    if (stdinFrame) {
      const wipe = () => stdinFrame.fill(0);
      child.once('error', wipe);
      child.stdin.once('error', wipe);
      child.stdin.end(stdinFrame, wipe);
    }
    child.ownsJob = Boolean(WINDOWS && this.jobPython);
    this.children.add(child);
    child.on('error', error => { child.failure = error; });
    // Keep each pipe independent when chunks from multiple children interleave.
    for (const pipe of [child.stdout, child.stderr]) {
      const writer = createRedactingWriter(text => this.log(Buffer.from(text)));
      pipe.on('data', chunk => writer.write(chunk));
      pipe.once('end', () => writer.flush());
      pipe.once('close', () => writer.flush());
    }
    child.done = new Promise(resolve => {
      child.once('error', error => {
        if (!child.pid) { this.children.delete(child); resolve({ error }); }
      });
      child.once('exit', (code, signal) => {
        if (WINDOWS || !this.running(child)) this.children.delete(child);
        resolve({ code, signal });
      });
    });
    return child;
  }

  async run(command, args, options = {}, timeout = 60000) {
    const child = this.spawn(command, args, options);
    let timer;
    const result = await Promise.race([
      child.done,
      new Promise(resolve => { timer = setTimeout(() => resolve({ error: new Error('Command timed out') }), timeout); }),
    ]);
    clearTimeout(timer);
    if (result.error || result.code !== 0) {
      this.signal(child, 'SIGTERM');
      throw result.error ?? new Error(`${command} exited with ${result.code ?? result.signal}; see the runtime log`);
    }
    this.children.delete(child);
  }

  signal(child, signal) {
    if (!child?.pid || !this.children.has(child)) return;
    if (WINDOWS) return void killTree(child, this.log);
    try { process.kill(-child.pid, signal); }
    catch (error) { if (error.code !== 'ESRCH') this.log(`${error.message}\n`); }
  }

  running(child) {
    if (WINDOWS) return this.children.has(child) && liveChild(child);
    try { process.kill(-child.pid, 0); return true; } catch { return false; }
  }

  alive(child) { return Boolean(child) && !child.failure && child.exitCode === null && child.signalCode === null; }

  stop() {
    this.stopping = true;
    return stopOnce(this, async () => {
      const children = [...this.children];
      for (const child of children) this.signal(child, 'SIGTERM');
      // A leader can exit before its children. Check process groups, not just PIDs.
      const deadline = Date.now() + 5000;
      while (Date.now() < deadline) {
        if (!children.some(child => child.pid && this.running(child))) break;
        await delay(100);
      }
      for (const child of children) this.signal(child, 'SIGKILL');
      await waitForExit(Promise.all(children.map(child => child.done)));
      if (children.some(child => this.running(child))) throw new Error('A desktop service is still running');
      this.children.clear();
    });
  }
}

export async function availablePort(preferred = 0, excluded = new Set()) {
  const tryListen = (port) =>
    new Promise((resolve, reject) => {
      const server = net.createServer();
      server.once('error', reject);
      server.listen(port, '127.0.0.1', () => {
        const bound = server.address().port;
        server.close(error => error ? reject(error) : resolve(bound));
      });
    });

  async function ephemeral() {
    let port;
    do { port = await tryListen(0); } while (excluded.has(port));
    return port;
  }
  if (!preferred) return ephemeral();
  // Probe preferred..preferred+9 first so companion tools (e.g. Browser Clipper
  // scanning 18801..18810) can deterministically discover Desktop on port conflicts.
  const candidates = [];
  for (let offset = 0; offset < 10; offset += 1) {
    candidates.push(preferred + offset);
  }
  for (const candidate of candidates) {
    if (excluded.has(candidate)) continue;
    try {
      return await tryListen(candidate);
    } catch (error) {
      if (error && (error.code === 'EADDRINUSE' || error.code === 'EACCES')) continue;
      throw error;
    }
  }
  return ephemeral();
}

const probeAgent = new http.Agent({ keepAlive: true, maxSockets: 4 });

export function closeProbeAgent() {
  probeAgent?.destroy?.();
}

export function probe(url, { timeout = 2500, signal } = {}) {
  // Node HTTP deliberately bypasses shell/system proxy settings for loopback.
  return new Promise(resolve => {
    if (signal?.aborted || timeout <= 0) return resolve(false);
    let settled = false;
    let timer;
    const done = value => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      resolve(value);
    };
    const request = http.get(url, { agent: probeAgent, signal }, response => {
      // A dying child can flush a 200 header and die halfway through the body.
      response.once('aborted', () => done(false));
      response.once('error', () => done(false));
      response.once('end', () => done(
        response.complete && response.statusCode >= 200 && response.statusCode < 400,
      ));
      response.resume();
    });
    timer = setTimeout(() => {
      request.destroy();
      done(false);
    }, timeout);
    timer.unref?.();
    request.once('close', () => done(false));
    request.once('error', () => done(false));
  });
}

export async function waitReady(url, { signal, alive = () => true, timeout = 180000 } = {}) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    signal?.throwIfAborted();
    if (!alive()) throw new Error('A runtime process exited early; see the runtime log');
    const ready = await probe(url, { signal, timeout: Math.min(2500, deadline - Date.now()) });
    signal?.throwIfAborted();
    if (!alive()) throw new Error('A runtime process exited early; see the runtime log');
    const remaining = deadline - Date.now();
    if (remaining <= 0) break;
    if (ready) return;
    await delay(Math.min(70, remaining), undefined, { signal });
  }
  throw new Error(`Timed out waiting for ${url}`);
}

export async function abortable(task, signal) {
  if (!signal) return task;
  signal.throwIfAborted();
  let cancel;
  const aborted = new Promise((_, reject) => {
    cancel = () => reject(signal.reason);
    signal.addEventListener('abort', cancel, { once: true });
  });
  try { return await Promise.race([task, aborted]); }
  finally { signal.removeEventListener('abort', cancel); }
}

// Probe the same byte lock as DesktopRuntimeLock. Only ENOENT is an idle
// result on open failure. A helper error must never authorize a data swap.
export async function assertRuntimeIdle(python, home) {
  const { execFile } = require('node:child_process');
  const check = [
    'import os, sys',
    'try: fd = os.open(sys.argv[1], os.O_RDWR)',
    'except FileNotFoundError: sys.exit(0)',
    'if os.name == "nt":',
    '    import msvcrt',
    '    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)',
    'else:',
    '    import fcntl',
    '    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)',
    'os.close(fd)',
  ].join('\n');
  const lock = path.join(home, 'data', 'user', '.runtime', 'desktop-runtime.lock');
  await new Promise((resolve, reject) => {
    execFile(python, ['-I', '-S', '-c', check, lock], { windowsHide: true, timeout: 5000 }, error =>
      error ? reject(new Error('Desktop runtime lock release not confirmed')) : resolve());
  });
}
