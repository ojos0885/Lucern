import { createHmac, randomUUID } from 'node:crypto';
import { request } from 'node:http';
import { constants as osConstants } from 'node:os';
import { setTimeout as delay } from 'node:timers/promises';
import { EventEmitter } from 'node:events';
import { access, cp, mkdir, readFile, rm, symlink, realpath, readdir, writeFile } from 'node:fs/promises';
import { constants } from 'node:fs';
import path from 'node:path';
import { maintenanceRequest } from './backup-host.mjs';
import { discardResponse } from './response-cleanup.mjs';
import { CrashLoopBreaker } from './crash-breaker.mjs';
import { registerLogSecret } from './log-redactor.mjs';
import { buildIsolatedPythonEnv } from './python-env.mjs';
import { validateConfig } from './config.mjs';
import { ProcessGroup, abortable, availablePort, closeProbeAgent, waitReady, waitForExit, probe, stopOnce } from './processes.mjs';
import { WINDOWS, runtimePath } from './platform.mjs';

export function validatePreflightReport(report) {
  if (report?.schema !== 'lucern.preflight.v1' || report.complete !== true ||
      !['healthy', 'confirmed_corrupt'].includes(report.status) ||
      !Number.isSafeInteger(report.checked_dbs) || report.checked_dbs < 0 ||
      !Array.isArray(report.blocked) || report.blocked.length ||
      !Array.isArray(report.incidents) || report.safe_mode_required !== (report.incidents.length > 0) ||
      !report.incidents.every(i => typeof i?.original_path === 'string' && typeof i.quarantined_path === 'string') ||
      (report.safe_mode_required && report.status !== 'confirmed_corrupt') ||
      typeof report.readonly_schema !== 'boolean' || !Array.isArray(report.cloud_sync_paths) ||
      !report.cloud_sync_paths.every(item => typeof item === 'string')) {
    throw new Error('SQLite preflight incomplete. Close other processes and retry startup.');
  }
  return report;
}

const SKIP = new Set(['node_modules', 'dist', 'out', 'coverage', 'playwright-report', 'test-results', '.git']);

export async function stageBundledWeb(source, cachePath, backendURL, authEnabled) {
  // This build uses same-origin browser requests and a server-side API origin.
  // It can run in its installed directory without copying or patching the UI.
  try {
    if ((await readFile(path.join(source, '.desktop-relative-api'), 'utf8')).trim() === '1') return source;
  } catch (error) { if (error.code !== 'ENOENT') throw error; }
  const target = path.join(cachePath, 'web');
  const marker = JSON.stringify({ source, backendURL, authEnabled });
  try {
    if (await readFile(path.join(target, '.desktop-config'), 'utf8') === marker) return target;
  } catch (error) { if (error.code !== 'ENOENT') throw error; }
  await rm(target, { recursive: true, force: true });
  await cp(source, target, { recursive: true });
  async function patch(file) {
    if (!/\.(js|json|html|txt)$/.test(file)) return;
    const text = await readFile(file, 'utf8');
    const updated = text.replaceAll('__NEXT_PUBLIC_API_BASE_PLACEHOLDER__', backendURL)
      .replaceAll('__NEXT_PUBLIC_AUTH_ENABLED_PLACEHOLDER__', authEnabled);
    if (updated !== text) await writeFile(file, updated);
  }
  async function walk(folder) {
    for (const entry of await readdir(folder, { withFileTypes: true })) {
      const filename = path.join(folder, entry.name);
      if (entry.isDirectory()) await walk(filename);
      else if (entry.isFile()) await patch(filename);
    }
  }
  await walk(path.join(target, '.next'));
  await patch(path.join(target, 'server.js'));
  await writeFile(path.join(target, '.desktop-config'), marker);
  return target;
}

export async function stageWeb(sourcePath, cachePath) {
  const source = path.join(sourcePath, 'web');
  const target = path.join(cachePath, 'web');
  await rm(target, { recursive: true, force: true });
  await mkdir(cachePath, { recursive: true });
  await cp(source, target, {
    recursive: true,
    filter: file => {
      const relative = path.relative(source, file);
      return !relative.split(path.sep).some(name => SKIP.has(name) || name.startsWith('.next')
        || name.startsWith('.env') || name.endsWith('.tsbuildinfo') || name.startsWith('tsconfig.deeptutor-'));
    },
  });
  await symlink(path.join(source, 'node_modules'), path.join(target, 'node_modules'), WINDOWS ? 'junction' : 'dir');
  // Next's version display reads this sibling file. It is a disposable runtime cache.
  await mkdir(path.join(cachePath, 'deeptutor'), { recursive: true });
  await cp(path.join(sourcePath, 'deeptutor', '__version__.py'), path.join(cachePath, 'deeptutor', '__version__.py'));
  return target;
}

function settlementStatus(port, instance) {
  return new Promise(resolve => {
    const req = request({
      host: '127.0.0.1', port, path: '/health/desktop-settlement',
      headers: { 'X-DeepTutor-Instance': instance }, signal: AbortSignal.timeout(500),
    }, res => { res.resume(); resolve(res.statusCode); });
    req.on('error', () => resolve(null));
    req.end();
  });
}

export function resolveBundledFrontendNodeOptions(existing = '') {
  const trimmed = String(existing || '').trim();
  if (/(?:^|\s)--max-old-space-size(?:=|\s|$)/.test(trimmed)) {
    return trimmed;
  }
  return trimmed ? `${trimmed} --max-old-space-size=384` : '--max-old-space-size=384';
}

const TRANSIENT_SPAWN_ERRORS = new Set(['ENOMEM', 'EAGAIN']);

function errorDetails(error) {
  if (!error) return 'error=none';
  const name = ['TypeError', 'RangeError', 'SyntaxError', 'AbortError', 'TimeoutError'].includes(error.name)
    ? error.name : 'Error';
  const errno = TRANSIENT_SPAWN_ERRORS.has(error.code) || ['ENOENT', 'EACCES', 'EPERM'].includes(error.code);
  return `error=${name}${errno ? ' errno=' + error.code : ''}`;
}

function exitDetails(child, result) {
  const code = result?.code ?? child.exitCode;
  const signal = result?.signal ?? child.signalCode;
  return `code=${Number.isSafeInteger(code) ? code : 'none'} ` +
    `signal=${typeof signal === 'string' && Object.hasOwn(osConstants.signals, signal) ? signal : 'none'} ` +
    errorDetails(result?.error ?? child.failure);
}

export class SourceRuntime extends EventEmitter {
  #vaultHint = { status: 'locked' };

  // Never retain the bootstrap key. A replacement only needs the public ID
  // for a later unlock/reset, or the fact that no vault has been configured.
  set vaultHint(frame) {
    const kid = frame?.kid;
    if (frame?.status === 'unconfigured') this.#vaultHint = { status: 'unconfigured' };
    else if (typeof kid === 'string' && /^[a-f0-9]{8}$/.test(kid)) this.#vaultHint = { status: 'locked', kid };
    else this.#vaultHint = { status: 'locked' };
  }

  get vaultHint() { return { ...this.#vaultHint }; }

  constructor({ log = () => {} } = {}) {
    super();
    this.group = new ProcessGroup(log);
    this.controller = new AbortController();
    this.state = { protocolVersion: 1, phase: 'idle' };
    this.suspendedAt = 0;
    this.resumeGraceUntil = 0;
    this.services = {
      backend: { generation: 0, pending: false, recovering: false, healthy: false },
      frontend: { generation: 0, pending: false, recovering: false, healthy: false },
    };
    this.backendBreaker = new CrashLoopBreaker({
      windowMs: 180_000,
      maxFailures: 4,
      backoffsMs: [2000, 5000, 12000],
      fastExitMs: 10_000,
      maxConsecutiveFastExits: 3,
    });
    this.frontendBreaker = new CrashLoopBreaker({
      windowMs: 180_000,
      maxFailures: 4,
      backoffsMs: [1000, 2000, 5000],
      fastExitMs: 10_000,
      maxConsecutiveFastExits: 2,
    });
  }

  _canContactBackend() {
    const service = this.services.backend;
    // A replacement may still be binding its port, or have lost it to another listener.
    return this.settlement && !service.recovering && this.group.alive(this.backend) &&
      (service.generation === 0 || service.verifiedGeneration === service.generation);
  }

  _sendPowerEvent(payload) {
    if (this.controller.signal.aborted || !this._canContactBackend()) return;
    const { port, instance } = this.settlement;
    void fetch(`http://127.0.0.1:${port}/internal/maintenance/power-event`, {
      method: 'POST',
      redirect: 'error',
      signal: AbortSignal.any([this.controller.signal, AbortSignal.timeout(1200)]),
      headers: { 'Content-Type': 'application/json', 'X-DeepTutor-Instance': instance },
      body: JSON.stringify(payload),
    }).then(discardResponse).catch(() => {});
  }

  get suspended() { return Boolean(this.wake); }

  onPowerSuspend() {
    if (this.controller.signal.aborted || this.suspended) return;
    this.wake = Promise.withResolvers();
    this.checking?.abort();
    this.suspendedAt = Date.now();
    this.services.backend.misses = this.services.frontend.misses = 0;
    this._sendPowerEvent({ state: 'suspend' });
  }

  onTrayBackground() {
    this._sendPowerEvent({ state: 'tray_background' });
  }

  onTrayForeground() {
    this._sendPowerEvent({ state: 'foreground' });
  }

  onPowerResume() {
    if (this.controller.signal.aborted) return;
    const sleepDurationMs = this.suspendedAt ? Math.max(0, Date.now() - this.suspendedAt) : 0;
    this.checking?.abort();
    this.wake?.resolve();
    this.wake = undefined;
    this.suspendedAt = 0;
    this.services.backend.misses = this.services.frontend.misses = 0;
    this.resumeGraceUntil = Date.now() + 30000;
    if (this.state.phase === 'ready' && this.frontend && !this.group.alive(this.frontend)) {
      void this._recoverChild('frontend');
    }
    if (this.state.phase === 'ready' && this.backend && !this.group.alive(this.backend)) {
      void this._recoverChild('backend');
      return;
    }
    if (this._canContactBackend()) {
      void maintenanceRequest(this.settlement, 'power-event', {
        state: 'resume',
        sleep_duration_ms: sleepDurationMs,
      }, this.controller.signal).catch(() => {});
    }
  }

  update(state) { this.state = { ...this.state, ...state }; this.emit('status', this.state); }

  async start(input, cachePath, vaultBootstrap, launchOptions = {}) {
    const config = validateConfig(input);
    this.config = config;
    this.cachePath = cachePath;
    this.launchOptions = launchOptions || {};
    this.group.jobPython = config.pythonPath;
    const { signal } = this.controller;
    const publish = state => {
      // Shutdown may win an awaited step or run synchronously in a status listener.
      signal.throwIfAborted();
      this.update(state);
      signal.throwIfAborted();
    };
    try {
      publish({ phase: 'starting', step: 'checking', mode: config.mode });
      if (config.mode === 'attach') {
        await waitReady(config.url, { timeout: 10000, signal });
        publish({ phase: 'ready', step: 'attached', url: config.url, owned: false });
        return;
      }
      for (const file of [config.pythonPath, config.nodePath]) await access(file, constants.X_OK);
      const desktopServer = config.mode === 'bundled' && await access(path.join(config.sourcePath, 'deeptutor/api/desktop_server.py'))
        .then(() => true, error => { if (error.code === 'ENOENT') return false; throw error; });
      if (!desktopServer) {
        await access(path.join(config.sourcePath, 'deeptutor_cli', 'main.py'));
      }
      if (config.mode === 'source') await access(path.join(config.sourcePath, 'web', 'node_modules', 'next', 'dist', 'bin', 'next'));
      else await access(path.join(config.webPath, 'server.js'));
      signal.throwIfAborted();
      await mkdir(config.runtimeHome, { recursive: true, mode: 0o700 });
      validateConfig({ ...config, sourcePath: await realpath(config.sourcePath), runtimeHome: await realpath(config.runtimeHome) });
      const isolated = process.env.OPEN_DEEPTUTOR_ISOLATED === '1' && process.env.OPEN_DEEPTUTOR_TEST_HOME;
      const backendPort = await availablePort(isolated ? 0 : 18801);
      const frontendPort = await availablePort(isolated ? 0 : 18802, new Set([backendPort]));
      const backendURL = `http://127.0.0.1:${backendPort}`;
      const url = `http://127.0.0.1:${frontendPort}`;
      const instance = randomUUID();
      registerLogSecret(instance);
      const env = buildIsolatedPythonEnv(process.env, {
        PATH: runtimePath(config.nodePath, config.pythonPath),
        PYTHONPATH: config.sourcePath,
        PYTHONUNBUFFERED: '1',
        DEEPTUTOR_HOME: config.runtimeHome,
        DEEPTUTOR_SUPERVISOR_PID: String(process.pid),
        DEEPTUTOR_DESKTOP_LAZY_ROUTERS: process.env.DEEPTUTOR_DESKTOP_LAZY_ROUTERS ?? '1',
        BACKEND_PORT: String(backendPort), FRONTEND_PORT: String(frontendPort),
        ...(process.platform === 'linux'
          ? {
              MALLOC_ARENA_MAX: process.env.MALLOC_ARENA_MAX ?? '2',
              MALLOC_TRIM_THRESHOLD_: process.env.MALLOC_TRIM_THRESHOLD_ ?? '131072',
            }
          : {}),
      });
      // A source adapter never hands environment mutation to the core's updater.
      delete env.DEEPTUTOR_LAUNCHER_PID;
      delete env.ELECTRON_RUN_AS_NODE;
      delete env.DEEPTUTOR_PREFLIGHT_DONE;
      const startupZipPresent = config.mode === 'bundled'
        ? await access(path.join(config.sourcePath, 'deeptutor', '_desktop_startup.zip')).then(() => true, () => false)
        : false;
      const authFile = path.join(config.runtimeHome, 'data/user/settings/auth.json');
      // Older bundles and new homes still get their full initialization before
      // we derive the frontend auth policy. The server repairs defaults on every start.
      let auth = desktopServer ? await readFile(authFile, 'utf8').catch(error => {
        if (error.code === 'ENOENT') return null;
        throw error;
      }) : null;
      if (auth === null) {
        signal.throwIfAborted();
        const initialize = desktopServer ? ['-m', 'deeptutor.api.desktop_server', '--initialize']
          : ['-m', 'deeptutor_cli.main', 'init', '--non-interactive', '--home', config.runtimeHome];
        await this.group.run(config.pythonPath, initialize, { cwd: config.runtimeHome, env });
        auth = await readFile(authFile, 'utf8').catch(error => {
          if (error.code === 'ENOENT') return '{}';
          throw error;
        });
      }
      auth = JSON.parse(auth);
      const authEnabled = String(Boolean(auth.enabled));
      Object.assign(env, {
        AUTH_ENABLED: authEnabled, NEXT_PUBLIC_AUTH_ENABLED: authEnabled,
        DEEPTUTOR_AUTH_ENABLED: authEnabled, DEEPTUTOR_API_BASE_URL: backendURL,
        NEXT_PUBLIC_API_BASE_EXTERNAL: backendURL, NEXT_PUBLIC_API_BASE: backendURL,
      });
      publish({ step: 'startingCore', ...(config.mode === 'bundled' ? { startupZipPresent } : {}) });
      let stdinFrame;
      if (vaultBootstrap) {
        this.vaultHint = vaultBootstrap.frame;
        stdinFrame = Buffer.from(JSON.stringify(vaultBootstrap.frame) + '\n');
        delete vaultBootstrap.frame.kek_b64;
        if (stdinFrame.length > 4096) { stdinFrame.fill(0); throw new Error('Invalid vault bootstrap.'); }
      }
      this.backendLaunchSpec = {
        args: desktopServer
          ? ['-m', 'deeptutor.api.desktop_server', String(backendPort)]
          : ['-m', 'deeptutor_cli.main', 'serve', '--host', '127.0.0.1', '--port', String(backendPort)],
        backendURL,
        env: {
          ...env,
          DEEPTUTOR_DESKTOP_INSTANCE: instance,
          ...(vaultBootstrap ? { DEEPTUTOR_VAULT_STDIN: '1', LUCERN_VAULT_PATH: vaultBootstrap.file } : {}),
          ...(desktopServer ? { DEEPTUTOR_DESKTOP_WARM_AFTER_HOME: '1' } : {}),
          ...(this.launchOptions.preflightDone === true && this.launchOptions.preflightResolved === true ? { DEEPTUTOR_PREFLIGHT_DONE: '1' } : {}),
          ...(this.launchOptions.readonlySchema ? { DEEPTUTOR_READONLY_SCHEMA_MODE: '1' } : {}),
          ...(this.launchOptions.storeManaged ? { LUCERN_STORE_MANAGED: '1' } : {}),
          ...(Array.isArray(this.launchOptions.cloudSyncPaths) && this.launchOptions.cloudSyncPaths.length
            ? { LUCERN_CLOUD_SYNC_PATHS: JSON.stringify(this.launchOptions.cloudSyncPaths) }
            : {}),
        },
      };
      this.backendBreaker.markStarted();
      this.backend = this.group.spawn(config.pythonPath, this.backendLaunchSpec.args, {
        cwd: config.runtimeHome,
        stdinFrame,
        env: this.backendLaunchSpec.env,
      });
      if (desktopServer) this.warmup = { port: backendPort, instance };
      this.settlement = { port: backendPort, instance };
      // The packaged root redirects to /chat. Let Next apply its normal session
      // policy directly at that route. Older bundles retain their own landing page.
      const hasChat = config.mode === 'bundled' && await access(path.join(config.webPath, '.next/server/app/chat.html'))
        .then(() => true, () => false);
      const entryURL = hasChat ? url + '/chat' : url;
      publish({ step: 'preparingUi', url, backendURL, entryURL });
      const webPath = config.mode === 'bundled'
        ? await stageBundledWeb(config.webPath, cachePath, backendURL, authEnabled)
        : await stageWeb(config.sourcePath, cachePath);
      signal.throwIfAborted();
      const nodeEnv = config.nodeRunAsNode ? { ...env, ELECTRON_RUN_AS_NODE: '1' } : env;
      if (config.mode === 'source') await this.group.run(config.nodePath, [path.join(webPath, 'scripts/copy-pdfjs-assets.mjs')], { cwd: webPath, env: nodeEnv });
      publish({ step: 'openingSpace' });
      const cacheHook = path.join(config.sourcePath, 'scripts/desktop-node-cache.cjs');
      const managedWeb = config.mode === 'bundled' && await access(cacheHook).then(() => true, () => false);
      signal.throwIfAborted();
      const frontendArgs = config.mode === 'bundled' ? [
        ...(managedWeb ? ['--require', cacheHook] : []), path.join(webPath, 'server.js'),
      ] : [path.join(webPath, 'scripts/dev.mjs'), '--webpack', '--hostname', '127.0.0.1', '--port', String(frontendPort)];
      this.frontendLaunchSpec = {
        args: frontendArgs,
        cwd: webPath,
        entryURL,
        env: {
          ...nodeEnv,
          PORT: String(frontendPort),
          HOSTNAME: '127.0.0.1',
          ...(config.mode === 'bundled' ? { NODE_OPTIONS: resolveBundledFrontendNodeOptions(env.NODE_OPTIONS) } : {}),
          ...(managedWeb ? { NODE_COMPILE_CACHE: path.join(cachePath, 'node-bytecode') } : {}),
          DEEPTUTOR_NEXT_DIST_DIR: '.next',
          DEEPTUTOR_NEXT_TSCONFIG: 'tsconfig.json',
          NEXT_TELEMETRY_DISABLED: '1',
        },
      };
      this.frontendBreaker.markStarted();
      this.frontend = this.group.spawn(config.nodePath, this.frontendLaunchSpec.args, {
        cwd: this.frontendLaunchSpec.cwd,
        env: this.frontendLaunchSpec.env,
      });
      const alive = () => this.group.alive(this.frontend) && this.group.alive(this.backend);
      await Promise.all([
        waitReady(backendURL + '/health/ready', { signal, alive }).then(() => {
          signal.throwIfAborted();
          this.emit('backend-ready');
        }),
        waitReady(entryURL, { signal, timeout: 240000, alive }),
      ]);
      signal.throwIfAborted();
      const versionFile = await readFile(path.join(config.sourcePath, 'deeptutor/__version__.py'), 'utf8');
      const coreVersion = /__version__\s*=\s*['"]([^'"]+)/.exec(versionFile)?.[1] ?? 'dev';
      publish({ phase: 'ready', step: 'ready', coreVersion, url, owned: true });
      this._watchChild('backend', this.backend);
      this._watchChild('frontend', this.frontend);
      this.services.backend.healthy = this.services.frontend.healthy = true;
      this.monitor = setInterval(() => void this._monitorServices(), 5000);
    } catch (error) {
      if (this.state.phase !== 'stopping' && this.state.phase !== 'stopped') await this.fail(error);
    } finally {
      // An early quit can precede serialization of the one-shot frame.
      if (vaultBootstrap?.frame) delete vaultBootstrap.frame.kek_b64;
    }
  }

  async _monitorServices() {
    if (this.checking || this.suspended || Date.now() < this.resumeGraceUntil || this.state.phase !== 'ready') return;
    this.checking = new AbortController();
    const signal = AbortSignal.any([this.checking.signal, this.controller.signal]);
    try {
      await Promise.all(['backend', 'frontend'].map(async role => {
        const state = this.services[role];
        if (state.recovering) return;
        const child = this[role];
        if (!this.group.alive(child)) return this._recoverChild(role);
        const healthy = role === 'backend'
          ? await this.ownedBackendReady({ requestSignal: signal })
          : await probe(this.frontendLaunchSpec.entryURL, { signal });
        if (signal.aborted || this[role] !== child || state.recovering || this.state.phase !== 'ready') return;
        state.healthy = healthy;
        state.misses = healthy ? 0 : (state.misses ?? 0) + 1;
        if (healthy) this[role + 'Breaker'].checkHealthyReset();
        if (state.misses >= 6) {
          state.misses = 0;
          await this._recoverChild(role, 'probe');
        }
      }));
    } finally { this.checking = undefined; }
  }

  _watchChild(role, child) {
    const state = this.services[role];
    const generation = state.generation;
    child.done.then(() => {
      if (this.state.phase !== 'ready' || generation !== state.generation || this[role] !== child) return;
      if (state.recovering) { state.pending = true; return; }
      if (!this.suspended) void this._recoverChild(role);
    });
  }

  async _recoverChild(role, reason = 'unexpected-exit') {
    if (this.state.phase !== 'ready') return;
    const state = this.services[role];
    if (state.recovering) return;
    state.healthy = false;
    state.recovering = true;
    const breaker = this[role + 'Breaker'];
    const backend = role === 'backend';
    let previous = this[role], attempt = 0, stage;
    const context = () => `recovery role=${role} reason=${reason} attempt=${attempt}`;
    const log = details => this.group.log(`${new Date().toISOString()} ${context()} ${details}\n`);
    try {
      while (this.state.phase === 'ready') {
        // Retire the old watch before even a synchronous SIGTERM exit can enqueue it.
        ++state.generation;
        state.pending = false;
        // The original backend outage counts in the window. Only replacement
        // processes consume the three fast-exit retries, even on an early outage.
        const decision = breaker.recordFailure({ countFastExit: !backend || state.generation > 1 });
        if (previous) {
          stage = attempt ? 'respawn' : 'old-exit';
          if (reason === 'probe') this.group.signal(previous, 'SIGTERM');
          const result = await waitForExit(abortable(previous.done, this.controller.signal));
          log(`stage=${stage} outcome=exited ${exitDetails(previous, result)}`);
          if (this.state.phase !== 'ready') return;
        }
        // Keep backend retries bounded even when slow failures leave the rolling window.
        if (!decision.allowRestart || (backend && attempt >= breaker.maxFailures - 1)) {
          stage = 'breaker';
          log(`stage=breaker outcome=tripped limit=${decision.reason ?? 'attempts'} ` +
            `failures=${decision.failuresInWindow} fastExits=${breaker.consecutiveFastExits}`);
          throw new Error(`The core ${role} process tripped its crash-loop breaker.`);
        }
        ++attempt;
        stage = 'backoff';
        log(`stage=backoff delayMs=${decision.delayMs}`);
        await delay(decision.delayMs, undefined, { signal: this.controller.signal });
        // Sleep can begin after a recovery has reserved its retry. Keep that
        // attempt pending across wake cycles without blocking a quit.
        while (this.wake) await abortable(this.wake.promise, this.controller.signal);
        if (this.state.phase !== 'ready') return;
        stage = 'spawn';
        const spec = this[role + 'LaunchSpec'];
        const env = { ...spec.env };
        let stdinFrame;
        if (backend) {
          delete env.DEEPTUTOR_PREFLIGHT_DONE;
          // Re-enter managed mode without a key. The handoff follows verified readiness.
          if (env.DEEPTUTOR_VAULT_STDIN === '1' && env.LUCERN_VAULT_PATH) {
            stdinFrame = Buffer.from(JSON.stringify(this.vaultHint) + '\n');
          } else delete env.DEEPTUTOR_VAULT_STDIN;
          const instance = randomUUID();
          registerLogSecret(instance);
          env.DEEPTUTOR_DESKTOP_INSTANCE = instance;
          this.settlement = { ...this.settlement, instance };
          if (this.warmup) this.warmup = this.settlement;
        }
        breaker.markStarted();
        let child;
        try {
          child = this.group.spawn(backend ? this.config.pythonPath : this.config.nodePath, spec.args,
            { cwd: backend ? this.config.runtimeHome : spec.cwd, env, stdinFrame });
        } catch (error) {
          if (!backend || !TRANSIENT_SPAWN_ERRORS.has(error?.code)) throw error;
          log(`stage=spawn outcome=failed ${errorDetails(error)}`);
          previous = null; // No process was created. Never signal or wait on the retired worker again.
          continue;
        }
        this[role] = child;
        this._watchChild(role, child);
        try {
          stage = 'readiness';
          await waitReady(backend ? spec.backendURL + '/health/ready' : spec.entryURL, {
            signal: this.controller.signal, alive: () => this.group.alive(child), timeout: backend ? 60000 : 120000,
          });
          if (backend) {
            stage = 'ownership';
            if (!await this.ownedBackendReady()) throw new Error('The backend instance changed');
          }
        } catch (error) {
          if (this.group.alive(child) && !state.pending) throw error;
        }
        if (this.state.phase !== 'ready' || this[role] !== child) return;
        if (!this.group.alive(child) || state.pending) {
          reason = 'unexpected-exit';
          previous = child;
          continue;
        }
        state.healthy = true;
        state.misses = 0;
        log('stage=respawn outcome=ready');
        if (backend) {
          state.verifiedGeneration = state.generation;
          this.emit('backend-ready');
          this.emit('backend-recovered', state.generation);
        } else this.pendingPageCheck = state.generation;
        if (this.pendingPageCheck && this.services.backend.healthy && this.services.frontend.healthy) {
          this.emit('frontend-recovered', this.pendingPageCheck);
          this.pendingPageCheck = null;
        }
        return;
      }
    } catch (error) {
      if (this.state.phase === 'ready' && !this.controller.signal.aborted) {
        await this.fail(error, `${context()} stage=${stage}`);
      }
    } finally { state.recovering = state.pending = false; }
  }

  async fail(error, context = 'runtime') {
    clearInterval(this.monitor);
    this.group.log?.(`${new Date().toISOString()} ${context} outcome=failed ${errorDetails(error)}\n`);
    this.update({ phase: 'error', step: null, message: error.message });
    this.controller.abort();
    await this.group.stop();
  }

  async ownedBackendReady({ retryTimeoutMs = 0, timeoutMs = 2500, requestSignal } = {}) {
    const owner = this.settlement;
    const child = this.backend;
    if (!owner || !this.group.alive(child) || requestSignal?.aborted || this.controller.signal.aborted) return false;
    try {
      const nonce = randomUUID();
      const url = `http://127.0.0.1:${owner.port}/health/ready`;
      const signals = [this.controller.signal, AbortSignal.timeout(timeoutMs)];
      if (requestSignal) signals.push(requestSignal);
      const signal = AbortSignal.any(signals);
      const response = await fetch(url, {
        headers: { 'x-lucern-health-challenge': nonce }, redirect: 'error', signal,
      });
      if (!response.ok) {
        void discardResponse(response);
        return false;
      }
      if ((await response.json()).status !== 'ready' || signal.aborted) return false;
      const proof = response.headers.get('x-lucern-health-proof');
      if (proof) {
        const expected = createHmac('sha256', owner.instance).update('lucern-health-v1:' + nonce).digest('hex');
        if (proof !== expected) return false;
        this.instanceProof = true;
      } else {
        // Only a first boot of a legacy core may negotiate its older private
        // response. Never downgrade after a challenge or on a replacement port.
        if (this.instanceProof || this.services.backend.recovering || this.services.backend.generation > 0) return false;
        const legacy = await fetch(url, {
          headers: { 'x-deeptutor-instance': owner.instance }, redirect: 'error', signal,
        });
        if (!legacy.ok) {
          void discardResponse(legacy);
          return false;
        }
        if (typeof (await legacy.json()).auth_enabled !== 'boolean') return false;
      }
      return !signal.aborted && this.settlement === owner && child === this.backend && this.group.alive(child);
    } catch (error) {
      // The first view can be loading a large course when handoff probes the
      // loopback server. Allow one fresh challenge for a timeout only. A bad
      // proof, HTTP failure, cancellation or worker replacement always fails.
      if (retryTimeoutMs && error?.name === 'TimeoutError' && !requestSignal?.aborted &&
          !this.controller.signal.aborted &&
          this.state.phase === 'ready' && this.settlement === owner && child === this.backend &&
          !this.services.backend.recovering && this.group.alive(child)) {
        this.group.log('Desktop readiness check timed out. Retrying once.\n');
        return this.ownedBackendReady({ timeoutMs: retryTimeoutMs, requestSignal });
      }
      if (timeoutMs > 2500 && error?.name === 'TimeoutError' && !requestSignal?.aborted) {
        this.group.log('Desktop readiness retry timed out.\n');
      }
      return false;
    }
  }

  async runtimeHealth(requestSignal) {
    const frontend = this.frontend;
    // A cold start can keep the first signed response queued for over 10s.
    // 2.5s + 16s leaves 3.5s inside the 22s RPC. Monitoring stays single-shot.
    const ready = await this.ownedBackendReady({ retryTimeoutMs: 16000, requestSignal });
    const healthy = ready && !requestSignal?.aborted && this.state.phase === 'ready' &&
      frontend === this.frontend && this.group.alive(frontend);
    return { healthy, runtimeId: this.config.runtimeId };
  }

  async contentReady() {
    const owned = this.warmup;
    const { signal } = this.controller;
    if (signal.aborted || !owned || this.state.phase !== 'ready' || !this._canContactBackend()) return;
    this.warmup = undefined;
    try {
      const response = await fetch(`http://127.0.0.1:${owned.port}/health/desktop-home-ready`, {
        method: 'POST', redirect: 'error', signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]),
        headers: { 'x-deeptutor-instance': owned.instance },
      });
      void discardResponse(response);
      if (!signal.aborted && !response.ok) this.group.log(`Background retrieval returned HTTP ${response.status}\n`);
    } catch { if (!signal.aborted) this.group.log('Could not schedule background retrieval\n'); }
  }

  stop() {
    return stopOnce(this, () => this.#stop());
  }

  async #stop() {
    if (this.state.phase === 'stopped') return;
    clearInterval(this.monitor);
    this.update({ phase: 'stopping', step: 'stopping' });
    this.controller.abort();
    if (this._canContactBackend()) {
      const { port, instance } = this.settlement;
      const deadline = Date.now() + 23000;
      let status = await settlementStatus(port, instance);
      // A busy first page can postpone the very first probe. A timeout
      // is not an affirmative answer about pending model usage.
      let until = status === 202 ? deadline : Date.now() + 3000;
      while ((status === 202 || status === null) && Date.now() < until && this.group.alive(this.backend)) {
        await delay(120);
        if (!this._canContactBackend()) break;
        status = await settlementStatus(port, instance);
        if (status === 202) until = deadline;
      }
    }
    if (this._canContactBackend()) {
      const { port, instance } = this.settlement;
      // Lazy imports can still be in flight on an immediate quit. Keep the
      // entire drain within the supervisor's existing 39 second window.
      const shutdown = await fetch('http://127.0.0.1:' + port + '/internal/maintenance/shutdown', {
        method:'POST', redirect:'error', headers:{'X-DeepTutor-Instance':instance},
        signal:AbortSignal.timeout(4000),
      }).catch(() => {});
      void discardResponse(shutdown);
      const deadline = Date.now() + 8000;
      while (shutdown?.status === 202 && this.backend && this.group.alive(this.backend) && Date.now() < deadline) await delay(100);
    }
    await this.group.stop();
    closeProbeAgent();
    this.update({ phase: 'stopped', step: 'stopped' });
  }
}
