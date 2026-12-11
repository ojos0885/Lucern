import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import { setTimeout as delay } from 'node:timers/promises';
import http from 'node:http';
import net from 'node:net';
import path from 'node:path';
import { createRedactingWriter } from './log-redactor.mjs';
import { WINDOWS } from './platform.mjs';

const require = createRequire(import.meta.url);

/** Windows has no process groups or POSIX signals; taskkill ends a process and all its descendants. */
export function killTree(pid, log = () => {}) {
  const { spawnSync } = require('node:child_process');
  const taskkill = path.join(process.env.SystemRoot ?? 'C:\\Windows', 'System32', 'taskkill.exe');
  const result = spawnSync(taskkill, ['/PID', String(pid), '/T', '/F'], { windowsHide: true, encoding: 'utf8' });
  // 128: the process already exited.
  if (result.status !== 0 && result.status !== 128) log(`${result.stderr || result.error?.message || 'taskkill failed'}\n`);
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
      child.once('error', error => resolve({ error }));
      child.once('exit', (code, signal) => resolve({ code, signal }));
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
    if (!child.pid) return;
    if (WINDOWS) return void killTree(child.pid, this.log);
    try { process.kill(-child.pid, signal); }
    catch (error) { if (error.code !== 'ESRCH') this.log(`${error.message}\n`); }
  }

  running(child) {
    try { process.kill(WINDOWS ? child.pid : -child.pid, 0); return true; } catch { return false; }
  }

  alive(child) { return !child.failure && child.exitCode === null && child.signalCode === null; }

  async stop() {
    if (this.stopPromise) return this.stopPromise;
    this.stopping = true;
    this.stopPromise = (async () => {
      const children = [...this.children];
      for (const child of children) this.signal(child, 'SIGTERM');
      // A leader can exit before its children. Check process groups, not just PIDs.
      const deadline = Date.now() + 5000;
      while (Date.now() < deadline) {
        if (!children.some(child => child.pid && this.running(child))) break;
        await delay(100);
      }
      for (const child of children) this.signal(child, 'SIGKILL');
      await Promise.all(children.map(child => child.done));
      this.children.clear();
    })();
    return this.stopPromise;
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

export function probe(url, { timeout = 2500 } = {}) {
  // Node HTTP deliberately bypasses shell/system proxy settings for loopback.
  return new Promise(resolve => {
    let settled = false;
    const done = value => {
      if (settled) return;
      settled = true;
      resolve(value);
    };
    const request = http.get(url, { agent: probeAgent }, response => {
      response.resume();
      done(response.statusCode >= 200 && response.statusCode < 400);
    });
    const timer = setTimeout(() => {
      request.destroy();
      done(false);
    }, timeout);
    timer.unref?.();
    request.once('close', () => clearTimeout(timer));
    request.once('error', () => done(false));
  });
}

export async function waitReady(url, { signal, alive = () => true, timeout = 180000 } = {}) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    signal?.throwIfAborted();
    if (!alive()) throw new Error('A runtime process exited early; see the runtime log');
    if (await probe(url)) return;
    await delay(70, undefined, { signal });
  }
  throw new Error(`Timed out waiting for ${url}`);
}
