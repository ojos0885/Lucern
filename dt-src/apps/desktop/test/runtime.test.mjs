import test from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync, sign } from 'node:crypto';
import http from 'node:http';
import { mkdtemp, mkdir, writeFile, readFile, rm, utimes } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { gzipSync } from 'node:zlib';
import { existsSync, writeFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { localURL, externalURL, validateConfig } from '../src/config.mjs';
import { moveDirectory } from '../src/private-paths.mjs';
import {
  STAGING_RUNTIME_FILE,
  bundleConfig,
  canonicalManifest,
  criticalPaths,
  installBundle,
  newerRuntime,
  resolveBootSelection,
  sha256,
  stagingErrorCode,
  stageRuntimeUpdate,
  startupRuntime,
  verifyManifest,
} from '../src/bundles.mjs';
import {
  buildMsixRuntimeLayers,
  createDeterministicTar,
  msixAppPayloadBucket,
} from '../scripts/lib/deterministic-tar.mjs';
import {
  ELECTRON_NODE_MIN_SHELL_VERSION,
  sealRuntimeManifest,
  verifyReleaseManifest,
} from '../scripts/lib/runtime-compatibility.mjs';
import { runtimeLayout, systemTar } from '../src/platform.mjs';
import { ProcessGroup, availablePort, probe, waitReady } from '../src/processes.mjs';
import { SourceRuntime, stageBundledWeb } from '../src/runtime.mjs';

test('only explicit loopback origins are accepted for attachment', () => {
  assert.equal(localURL('http://127.0.0.1:3782/'), 'http://127.0.0.1:3782');
  for (const url of ['https://example.com', 'http://localhost.attacker.com', 'http://user@localhost:80', 'file:///tmp/test', 'http://localhost/?token=foo']) {
    assert.throws(() => localURL(url));
  }
  assert.equal(externalURL('file:///etc/passwd'), false);
  assert.equal(externalURL('https://deeptutor.info/'), true);
});

test('source data cannot share the checkout', () => {
  const config = { schemaVersion: 1, mode: 'source', sourcePath: '/tmp/core', pythonPath: '/python', nodePath: '/node', runtimeHome: '/tmp/core/data' };
  assert.throws(() => validateConfig(config));
  assert.equal(validateConfig({ ...config, runtimeHome: '/tmp/data' }).runtimeHome, path.resolve('/tmp/data'));
});

test('update signatures bind version, checksum and architecture', () => {
  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const manifest = { formatVersion: 1, protocolVersion: 1, platform: process.platform, arch: 'arm64', runtimeId: '1.7.0-test-arm64', archive: 'core.tar.gz', sha256: 'a'.repeat(64) };
  manifest.signature = sign(null, Buffer.from(canonicalManifest(manifest)), privateKey).toString('base64');
  assert.equal(verifyManifest(manifest, publicKey, 'arm64'), manifest);
  assert.throws(() => verifyManifest({ ...manifest, sha256: 'b'.repeat(64) }, publicKey, 'arm64'));
  assert.throws(() => verifyManifest(manifest, publicKey, 'x64'));
  assert.throws(() => verifyManifest({ ...manifest, runtimeId: '../outside' }, publicKey, 'arm64'));
  assert.throws(() => verifyManifest({ ...manifest, archive: '../core.tar.gz' }, publicKey, 'arm64'));
});

test('Lucern shipped runtime-public.pem is an independent Ed25519 key distinct from upstream keys', async () => {
  const { createPublicKey } = await import('node:crypto');
  const pemPath = new URL('../assets/runtime-public.pem', import.meta.url);
  const pem = (await readFile(pemPath, 'utf8')).trim();
  const parsed = createPublicKey(pem);
  assert.equal(parsed.asymmetricKeyType, 'ed25519');
  assert.ok(!pem.includes('MCowBQYDK2VwAyEAk7aCNtMExO4fy9WktsQU/cyhioYTSC6f9QOjtAk2IF0='));
  assert.ok(!pem.includes('MCowBQYDK2VwAyEAWr7LxwSX7g8M/wUrkuDILFGpKDuiijEhXFKK6tmDJu0='));
});

test('newerRuntime upgrades only strictly newer core semver andstartupRuntime handles retired keys safely', () => {
  const runtime = (coreVersion, runtimeId = `${coreVersion}-aaa-x64`) => ({ coreVersion, runtimeId });
  assert.equal(newerRuntime(runtime('2.0.0'), runtime('1.99.0')), true);
  assert.equal(newerRuntime(runtime('1.7.2'), null), true);
  assert.equal(newerRuntime(runtime('1.7.1'), runtime('1.7.2')), false);
  assert.equal(newerRuntime(runtime('1.7.2', '1.7.2-def-x64'), runtime('1.7.2')), false);
  assert.equal(newerRuntime(runtime('dev'), runtime('1.7.1')), false);

  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const signed = (coreVersion, runtimeId) => {
    const manifest = { formatVersion: 1, protocolVersion: 1, platform: process.platform, arch: process.arch, runtimeId, coreVersion, archive: 'core.tar.gz', sha256: 'a'.repeat(64) };
    manifest.signature = sign(null, Buffer.from(canonicalManifest(manifest)), privateKey).toString('base64');
    return manifest;
  };
  const saved = signed('1.7.1', '1.7.1-aaa-x64');
  const seed = signed('1.7.2', '1.7.2-bbb-x64');
  assert.deepEqual(startupRuntime({ saved: null, seed, publicKey }), {});
  assert.deepEqual(startupRuntime({ saved, seed, publicKey }), { current: saved, upgrade: true, seedError: undefined });
  assert.equal(startupRuntime({ saved: seed, seed: saved, publicKey }).upgrade, false);
  assert.equal(startupRuntime({ saved, seed: null, publicKey }).upgrade, false);
  const retired = generateKeyPairSync('ed25519');
  const old = { ...saved, signature: sign(null, Buffer.from(canonicalManifest(saved)), retired.privateKey).toString('base64') };
  assert.deepEqual(startupRuntime({ saved: old, seed, publicKey }), { replaceUntrusted: true });
  assert.throws(() => startupRuntime({ saved: old, seed: old, publicKey }), /signature/);
  assert.throws(() => startupRuntime({ saved: old, seed: null, publicKey }), /signature/);
  const tampered = startupRuntime({ saved, seed: { ...seed, coreVersion: '9.0.0' }, publicKey });
  assert.equal(tampered.upgrade, false);
  assert.match(tampered.seedError.message, /signature/);
  const failed = { phase: 'recovered', failed: true, previous: saved, candidate: seed };
  assert.equal(startupRuntime({ saved, seed, transaction: failed, publicKey }).upgrade, false);
  const rotated = { ...failed, previous: null, backup: 'workspace-backup' };
  assert.deepEqual(startupRuntime({ saved: null, seed, transaction: rotated, publicKey }), { replaceUntrusted: true });
});

test('occupied ports are left alone and an available port is chosen', async t => {
  const server = http.createServer((_req, res) => res.end('ready'));
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => server.close());
  const occupied = server.address().port;
  assert.notEqual(await availablePort(occupied), occupied);
  assert.equal(await probe(`http://127.0.0.1:${occupied}`), true);
});

test('R4-MED-03: availablePort skips EACCES reserved Windows ports and succeeds on the next free port', async () => {
  const src = await readFile(new URL('../src/processes.mjs', import.meta.url), 'utf8');
  assert.match(src, /error\.code === ['"]EADDRINUSE['"] \|\| error\.code === ['"]EACCES['"]/);
  // Behavioral check with simulated net.createServer throwing EACCES on preferred port
  const attempted = [];
  const fnMatch = src.match(/export async function availablePort[\s\S]*?\n\}/);
  assert.ok(fnMatch, 'availablePort source must exist');
  const fakeNet = {
    createServer() {
      const handlers = new Map();
      return {
        unref() {},
        once(ev, cb) { handlers.set(ev, cb); },
        listen(port, _host, onListening) {
          attempted.push(port);
          if (port === 18801) {
            const err = new Error('listen EACCES: permission denied 127.0.0.1:18801');
            err.code = 'EACCES';
            queueMicrotask(() => handlers.get('error')?.(err));
            return;
          }
          queueMicrotask(() => {
            if (typeof _host === 'function') _host();
            else onListening?.();
          });
        },
        address() { return { port: attempted[attempted.length - 1] }; },
        close(cb) { cb?.(); },
      };
    },
  };
  const body = fnMatch[0].replace(/^export\s+/, '');
  const availablePortMocked = new Function('net', `${body}; return availablePort;`)(fakeNet);
  const picked = await availablePortMocked(18801);
  assert.equal(picked, 18802);
  assert.deepEqual(attempted, [18801, 18802]);
});

test('a signed bundle installs from and into paths containing spaces and Chinese characters', async t => {
  const root = await mkdtemp(path.join(os.tmpdir(), 'DeepTutor 安装 test '));
  t.after(() => rm(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }));
  const source = path.join(root, 'source');
  const seed = path.join(root, 'seed');
  await mkdir(seed, { recursive: true });
  const layout = runtimeLayout();
  for (const relative of [layout.python, layout.node, 'core/deeptutor_cli/main.py', 'web/server.js']) {
    const file = path.join(source, relative);
    await mkdir(path.dirname(file), { recursive: true });
    await writeFile(file, 'test runtime file');
  }
  // Keep tar's arguments ASCII; the regression is in the installer's paths.
  execFileSync(systemTar(), ['-czf', '../seed/core.tar.gz', '.'], { cwd: source });
  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const manifest = {
    formatVersion: 1, protocolVersion: 1, platform: process.platform, arch: process.arch,
    runtimeId: 'test-unicode', archive: 'core.tar.gz', sha256: await sha256(path.join(seed, 'core.tar.gz')),
  };
  manifest.signature = sign(null, Buffer.from(canonicalManifest(manifest)), privateKey).toString('base64');
  const manifestFile = path.join(seed, 'runtime.json');
  await writeFile(manifestFile, JSON.stringify(manifest));
  const installed = await installBundle(manifestFile, path.join(root, '用户 data'), publicKey);
  assert.equal(await readFile(path.join(installed.destination, layout.python), 'utf8'), 'test runtime file');
  assert.deepEqual((await installBundle(manifestFile, path.join(root, '用户 data'), publicKey)).manifest, manifest);
  await writeFile(path.join(installed.destination, layout.python), 'changed');
  await assert.rejects(installBundle(manifestFile, path.join(root, '用户 data'), publicKey), /integrity/);
});

test('stopping attach mode never stops the attached server', async t => {
  const server = http.createServer((_req, res) => res.end('ready'));
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => server.close());
  const url = `http://127.0.0.1:${server.address().port}`;
  const runtime = new SourceRuntime();
  await runtime.start({ schemaVersion: 1, mode: 'attach', url }, '/unused');
  assert.equal(runtime.state.phase, 'ready');
  await runtime.stop();
  assert.equal(await probe(url), true);
});

test('process owner terminates a real child and rejects nonzero commands', async () => {
  const group = new ProcessGroup();
  await assert.rejects(group.run(process.execPath, ['-e', 'process.exit(7)']), /7/);
  const port = await availablePort();
  const child = group.spawn(process.execPath, ['-e', `require('http').createServer((q,s)=>s.end('ok')).listen(${port},'127.0.0.1')`]);
  await waitReady(`http://127.0.0.1:${port}`, { timeout: 5000 });
  await group.stop();
  assert.equal(group.alive(child), false);
  assert.equal(await probe(`http://127.0.0.1:${port}`), false);
});

test('readiness polling can be cancelled', async () => {
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(waitReady('http://127.0.0.1:1', { signal: controller.signal }), /abort/i);
});

test('public placeholders are patched in a cache, preserving immutable bundle', async t => {
  const root = await mkdtemp(path.join(os.tmpdir(), 'Open DeepTutor test '));
  t.after(() => rm(root, { recursive: true, force: true }));
  const source = path.join(root, 'source');
  await mkdir(path.join(source, '.next/static'), { recursive: true });
  const contents = '__NEXT_PUBLIC_API_BASE_PLACEHOLDER__ __NEXT_PUBLIC_AUTH_ENABLED_PLACEHOLDER__';
  await writeFile(path.join(source, 'server.js'), contents);
  await writeFile(path.join(source, '.next/static/client.js'), contents);
  const cache = await stageBundledWeb(source, path.join(root, 'cache'), 'http://127.0.0.1:1001', 'false');
  assert.equal(await readFile(path.join(cache, 'server.js'), 'utf8'), 'http://127.0.0.1:1001 false');
  assert.equal(await readFile(path.join(source, 'server.js'), 'utf8'), contents);
  await stageBundledWeb(source, path.join(root, 'cache'), 'http://127.0.0.1:1002', 'true');
  assert.equal(await readFile(path.join(cache, '.next/static/client.js'), 'utf8'), 'http://127.0.0.1:1002 true');
});

test('Plan 2 stageRuntimeUpdate stages newer signed bundle in parallel and rejects downgrades', async t => {
  const root = await mkdtemp(path.join(os.tmpdir(), 'Lucern 热更新 test '));
  t.after(() => rm(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }));
  const source = path.join(root, 'source');
  const dlDir = path.join(root, 'downloads');
  const userRoot = path.join(root, 'userRoot');
  await mkdir(dlDir, { recursive: true });
  const layout = runtimeLayout();
  for (const relative of [layout.python, layout.node, 'core/deeptutor_cli/main.py', 'web/server.js']) {
    const file = path.join(source, relative);
    await mkdir(path.dirname(file), { recursive: true });
    await writeFile(file, 'runtime v1.0.2');
  }
  const archiveName = 'open-deeptutor-core-1.0.2-abcdef123-x64.tar.gz';
  execFileSync(systemTar(), ['-czf', `../downloads/${archiveName}`, '.'], { cwd: source });
  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const manifest = {
    formatVersion: 1,
    protocolVersion: 1,
    platform: process.platform,
    arch: process.arch,
    runtimeId: '1.0.2-abcdef123-x64',
    coreVersion: '1.0.2',
    archive: archiveName,
    sha256: await sha256(path.join(dlDir, archiveName)),
  };
  manifest.signature = sign(null, Buffer.from(canonicalManifest(manifest)), privateKey).toString('base64');
  const manifestFile = path.join(dlDir, 'Lucern-Runtime-v1.0.2-windows-x64.manifest.json');
  await writeFile(manifestFile, JSON.stringify(manifest));

  const currentOld = { coreVersion: '1.0.1', runtimeId: '1.0.1-000000000-x64' };
  const staged = await stageRuntimeUpdate({
    manifestFile,
    userRoot,
    publicKey,
    currentManifest: currentOld,
    progress(step) {
      if (step === 'verifying') writeFileSync(manifestFile, '{}');
      if (step === 'firstLaunch') writeFileSync(path.join(dlDir, archiveName), 'replaced');
    },
  });
  assert.ok(Object.isFrozen(staged.manifest));
  assert.equal(staged.manifest.runtimeId, manifest.runtimeId);
  await writeFile(manifestFile, JSON.stringify(manifest));
  const stagingJson = JSON.parse(await readFile(path.join(userRoot, STAGING_RUNTIME_FILE), 'utf8'));
  assert.equal(stagingJson.stagingRuntimeId, manifest.runtimeId);
  assert.equal(stagingJson.manifest.coreVersion, '1.0.2');

  // Downgrade or same version must be rejected.
  await assert.rejects(
    stageRuntimeUpdate({
      manifestFile,
      userRoot,
      publicKey,
      currentManifest: { coreVersion: '1.0.2', runtimeId: '1.0.2-other-x64' },
    }),
    /not newer/,
  );
});

test('resolveBootSelection handles fresh builtIn, Plan 2 staged hot-switch, rollback, and Plan 1 shell upgrade', () => {
  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const signed = (coreVersion, runtimeId = `${coreVersion}-aaa-${process.arch}`) => {
    const manifest = {
      formatVersion: 1,
      protocolVersion: 1,
      platform: process.platform,
      arch: process.arch,
      runtimeId,
      coreVersion,
      archive: `open-deeptutor-core-${runtimeId}.tar.gz`,
      sha256: 'a'.repeat(64),
    };
    manifest.signature = sign(null, Buffer.from(canonicalManifest(manifest)), privateKey).toString('base64');
    return manifest;
  };
  const v101 = signed('1.0.1');
  const v102 = signed('1.0.2');
  const v110 = signed('1.1.0');

  // 1. Fresh install boots pre-expanded builtIn
  const fresh = resolveBootSelection({ builtIn: v101, saved: null, staged: null, transaction: null, publicKey });
  assert.equal(fresh.source, 'builtIn');
  assert.equal(fresh.manifest.runtimeId, v101.runtimeId);

  // 2. Plan 2 staged 1.0.2 promotes over builtIn 1.0.1
  const promote = resolveBootSelection({
    builtIn: v101,
    saved: null,
    staged: { stagingRuntimeId: v102.runtimeId, manifest: v102 },
    transaction: null,
    publicKey,
  });
  assert.equal(promote.source, 'staged');
  assert.equal(promote.manifest.runtimeId, v102.runtimeId);
  assert.equal(promote.previous.runtimeId, v101.runtimeId);
  assert.equal(promote.clearStaging, true);

  // 3. Steady-state hot-switched runtime (saved 1.0.2 > builtIn 1.0.1) stays on installed 1.0.2
  const steady = resolveBootSelection({ builtIn: v101, saved: v102, staged: null, transaction: null, publicKey });
  assert.equal(steady.source, 'installed');
  assert.equal(steady.manifest.runtimeId, v102.runtimeId);

  // 4. Failed staged 1.0.2 rolls back cleanly to builtIn 1.0.1 and clears staging
  const rolledBack = resolveBootSelection({
    builtIn: v101,
    saved: v101,
    staged: { stagingRuntimeId: v102.runtimeId, manifest: v102 },
    transaction: { phase: 'recovered', failed: true, previous: v101, candidate: v102 },
    publicKey,
  });
  assert.equal(rolledBack.source, 'builtIn');
  assert.equal(rolledBack.manifest.runtimeId, v101.runtimeId);
  const interrupted = resolveBootSelection({
    builtIn: v101, saved: v101, publicKey,
    staged: { stagingRuntimeId: v102.runtimeId, manifest: v102 },
    transaction: { phase: 'recovered', previous: v101, candidate: v102 },
  });
  assert.equal(interrupted.manifest.runtimeId, v101.runtimeId);
  assert.equal(interrupted.clearStaging, true);
  assert.equal(rolledBack.clearStaging, true);

  // 5. Future Plan 1 Setup.exe upgrade (builtIn 1.1.0 > saved 1.0.2) switches to new pre-expanded builtIn
  const shellUpgrade = resolveBootSelection({ builtIn: v110, saved: v102, staged: null, transaction: null, publicKey });
  assert.equal(shellUpgrade.source, 'builtIn');
  assert.equal(shellUpgrade.manifest.runtimeId, v110.runtimeId);
  assert.equal(shellUpgrade.previous.runtimeId, v102.runtimeId);
});

test('resolveBootSelection never lets stale staged or older-shell quarantine veto a fresh Setup.exe builtIn runtime', () => {
  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const signed = (coreVersion, runtimeId) => {
    const manifest = {
      formatVersion: 1,
      protocolVersion: 1,
      platform: process.platform,
      arch: process.arch,
      runtimeId,
      coreVersion,
      archive: `open-deeptutor-core-${runtimeId}.tar.gz`,
      sha256: 'a'.repeat(64),
    };
    manifest.signature = sign(null, Buffer.from(canonicalManifest(manifest)), privateKey).toString('base64');
    return manifest;
  };
  const v127 = signed('1.2.7', `1.2.7-old-${process.arch}`);
  const v128a = signed('1.2.8', `1.2.8-cd9583837-${process.arch}`);
  const v128b = signed('1.2.8', `1.2.8-patched01-${process.arch}`);
  const v129 = signed('1.2.9', `1.2.9-hot000001-${process.arch}`);

  // 1. Legacy upgrade.json quarantine (written by 1.1.1 shell without shellVersion/candidateSource)
  // MUST NOT veto freshly installed Setup.exe builtIn runtime, even with identical runtimeId.
  const legacyQuarantine = {
    phase: 'recovered',
    failed: true,
    previous: v127,
    candidate: v128a,
    quarantinedRuntimeId: v128a.runtimeId,
    fallbackReason: 'runtime_rollback',
  };
  const afterLegacy = resolveBootSelection({
    builtIn: v128a,
    saved: v127,
    staged: null,
    transaction: legacyQuarantine,
    shellVersion: '1.2.8',
    publicKey,
  });
  assert.equal(afterLegacy.source, 'builtIn');
  assert.equal(afterLegacy.manifest.runtimeId, v128a.runtimeId);
  assert.equal(afterLegacy.previous.runtimeId, v127.runtimeId);

  // 2. Staged hot-switch failure MUST NOT veto a fresh Setup.exe builtIn of the same runtimeId.
  const stagedQuarantine = {
    phase: 'recovered',
    failed: true,
    previous: v127,
    candidate: v128a,
    candidateSource: 'staged',
    shellVersion: '1.2.8',
    quarantinedRuntimeId: v128a.runtimeId,
  };
  const afterStaged = resolveBootSelection({
    builtIn: v128a,
    saved: v127,
    staged: null,
    transaction: stagedQuarantine,
    shellVersion: '1.2.8',
    publicKey,
  });
  assert.equal(afterStaged.source, 'builtIn');
  assert.equal(afterStaged.manifest.runtimeId, v128a.runtimeId);

  // 3. Genuine builtIn failure under the SAME shellVersion MUST still quarantine to prevent crash loops.
  const sameShellBuiltInFailure = {
    phase: 'recovered',
    failed: true,
    previous: v127,
    candidate: v128a,
    candidateSource: 'builtIn',
    shellVersion: '1.2.8',
    quarantinedRuntimeId: v128a.runtimeId,
  };
  const crashLoopGuard = resolveBootSelection({
    builtIn: v128a,
    saved: v127,
    staged: null,
    transaction: sameShellBuiltInFailure,
    shellVersion: '1.2.8',
    publicKey,
  });
  assert.equal(crashLoopGuard.source, 'installed');
  assert.equal(crashLoopGuard.manifest.runtimeId, v127.runtimeId);

  // 4. Repacked Setup.exe for the same coreVersion (different runtimeId) upgrades saved 1.2.8-old -> builtIn 1.2.8-new.
  const sameVersionRepack = resolveBootSelection({
    builtIn: v128b,
    saved: v128a,
    staged: null,
    transaction: null,
    shellVersion: '1.2.8',
    publicKey,
  });
  assert.equal(sameVersionRepack.source, 'builtIn');
  assert.equal(sameVersionRepack.manifest.runtimeId, v128b.runtimeId);
  assert.equal(sameVersionRepack.previous.runtimeId, v128a.runtimeId);

  // 5. Steady-state hot-switched runtime strictly newer than builtIn still stays active.
  const steadyNewer = resolveBootSelection({
    builtIn: v128b,
    saved: v129,
    staged: null,
    transaction: null,
    shellVersion: '1.2.8',
    publicKey,
  });
  assert.equal(steadyNewer.source, 'installed');
  assert.equal(steadyNewer.manifest.runtimeId, v129.runtimeId);
});

test('Windows Plan B WPF installer supports silent /S /AUTOSTART relaunch without breaking headless /S smoke tests', async () => {
  const setupSrc = await readFile(new URL('../platforms/windows-x64/setup-ui/LucernSetup.cs', import.meta.url), 'utf8');
  assert.match(setupSrc, /string\.Equals\(raw,\s*"\/S",\s*StringComparison\.OrdinalIgnoreCase\)/);
  assert.match(setupSrc, /string\.Equals\(raw,\s*"\/UPDATE",\s*StringComparison\.OrdinalIgnoreCase\)/);
  assert.match(setupSrc, /string\.Equals\(raw,\s*"\/AUTOSTART",\s*StringComparison\.OrdinalIgnoreCase\)/);
  assert.match(setupSrc, /if \(opts\.AutoStart && !autostartLaunched\)[\s\S]*Process\.Start\(psi\)/);
  assert.doesNotMatch(setupSrc, /taskkill|TerminateProcess|Process\.Kill/i);
  assert.match(setupSrc, /Switch\.System\.IO\.UseLegacyPathHandling/);
  assert.match(setupSrc, /Switch\.System\.IO\.BlockLongPaths/);
});

function testArchive(name, type, target = '') {
  const header = Buffer.alloc(512);
  header.write(name);
  header.write('0000755', 100);
  header.write('00000000000', 124);
  header.fill(32, 148, 156);
  header.write(type, 156);
  header.write(target, 157);
  header.write(header.reduce((a, b) => a + b, 0).toString(8).padStart(6, '0') + '\0 ', 148);
  return gzipSync(Buffer.concat([header, Buffer.alloc(1024)]));
}

test('signed staging rejects traversal, escaping links, special files and changed transport hashes', async t => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'archive boundary '));
  t.after(() => rm(dir, { recursive: true, force: true, maxRetries: 3 }));
  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const manifestFile = path.join(dir, 'runtime.json');
  const archive = path.join(dir, 'core.tar.gz');
  const options = { userRoot: dir, manifestFile, publicKey, shellVersion: '1.0.0' };
  const manifest = {
    formatVersion: 1, protocolVersion: 1, platform: process.platform, arch: process.arch,
    runtimeId: 'test', archive: 'core.tar.gz', coreVersion: '1.0.2',
  };
  const publish = async () => {
    manifest.signature = sign(null, Buffer.from(canonicalManifest(manifest)), privateKey).toString('base64');
    await writeFile(manifestFile, JSON.stringify(manifest));
  };
  for (const args of [['../outside', '0'], ['dir/link', '2', '../../escape'], ['link', '1', '/escape'], ['device', '3']]) {
    await writeFile(archive, testArchive(...args));
    manifest.sha256 = await sha256(archive);
    await publish();
    await assert.rejects(stageRuntimeUpdate(options), /unsafe/i);
  }
  await assert.rejects(readFile(path.join(dir, STAGING_RUNTIME_FILE)), { code: 'ENOENT' });
  await assert.rejects(stageRuntimeUpdate({ ...options, manifestSha256: '0'.repeat(64) }), /changed/);
  await writeFile(archive, 'replaced');
  await assert.rejects(stageRuntimeUpdate(options), /checksum/);
  manifest.minShellVersion = '2.0.0';
  await writeFile(manifestFile, JSON.stringify(manifest));
  await assert.rejects(stageRuntimeUpdate(options), error => stagingErrorCode(error) === 'signature_invalid');
  await publish();
  await assert.rejects(stageRuntimeUpdate(options), error => stagingErrorCode(error) === 'shell_incompatible');
  assert.equal(stagingErrorCode({ code: 'ENOSPC' }), 'disk_or_permission');
});

test('corrupted installed.json is isolated without weakening signature verification', async t => {
  const root = await mkdtemp(path.join(os.tmpdir(), 'lucern-corrupt-installed-'));
  t.after(() => rm(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }));
  const source = path.join(root, 'source');
  const seed = path.join(root, 'seed');
  const userRoot = path.join(root, 'user');
  await mkdir(seed, { recursive: true });
  const layout = runtimeLayout();
  for (const relative of [layout.python, layout.node, 'core/deeptutor_cli/main.py', 'web/server.js']) {
    const file = path.join(source, relative);
    await mkdir(path.dirname(file), { recursive: true });
    await writeFile(file, 'verified runtime');
  }
  execFileSync(systemTar(), ['-czf', '../seed/core.tar.gz', '.'], { cwd: source });
  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const manifest = {
    formatVersion: 1, protocolVersion: 1, platform: process.platform, arch: process.arch,
    runtimeId: 'test-corrupt', archive: 'core.tar.gz', sha256: await sha256(path.join(seed, 'core.tar.gz')),
  };
  manifest.signature = sign(null, Buffer.from(canonicalManifest(manifest)), privateKey).toString('base64');
  const manifestFile = path.join(seed, 'runtime.json');
  await writeFile(manifestFile, JSON.stringify(manifest));

  const installed = await installBundle(manifestFile, userRoot, publicKey);
  const installedJson = path.join(installed.destination, 'installed.json');

  // 1. Corrupt installed.json with in-place load (no external archive) fails closed cleanly.
  await writeFile(installedJson, '{truncated-json');
  await assert.rejects(
    installBundle(installedJson, userRoot, publicKey, () => {}, manifest),
    error => error.code === 'runtime_corrupted',
  );

  // 2. Corrupt installed.json with valid external signed archive quarantines broken dir and reinstalls.
  const repaired = await installBundle(manifestFile, userRoot, publicKey);
  assert.deepEqual(repaired.manifest, manifest);
  assert.equal(await readFile(path.join(repaired.destination, layout.python), 'utf8'), 'verified runtime');

  // 3. Valid JSON with mismatched signature is still rejected (never quarantined away).
  await writeFile(installedJson, JSON.stringify({ ...manifest, signature: 'tampered-sig' }));
  await assert.rejects(installBundle(manifestFile, userRoot, publicKey), /different core/i);
});

test('layered deterministic MSIX tar bundle unpacks, omits node/, enforces tamper/collision checks, and enables ELECTRON_RUN_AS_NODE', async t => {
  const root = await mkdtemp(path.join(os.tmpdir(), 'lucern-layered-msix-'));
  t.after(() => rm(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }));

  const runtimeSrc = path.join(root, 'runtime-src');
  const seedA = path.join(root, 'seed-a');
  const seedB = path.join(root, 'seed-b');
  const userRoot = path.join(root, 'user');
  const layout = runtimeLayout();

  const longSegment = 'segment_' + 'a'.repeat(55);
  const longUnicodePath = `core/deeptutor/${longSegment}/${longSegment}/教材说明_长路径.txt`;
  const files = {
    [layout.python]: 'fake-python-bin',
    [layout.node]: 'should-be-omitted-from-msix-layers',
    'core/deeptutor_cli/main.py': 'print("cli")',
    'core/deeptutor/_desktop_startup.zip': 'STARTUP_ZIP_PAYLOAD',
    'core/deeptutor/api/main.py': 'app = True',
    'core/deeptutor/__version__.py': '__version__ = "1.4.1"\n',
    'web/public/fonts/font.ttf': 'FONT_BYTES',
    'web/node_modules/next/index.js': 'module.exports = {}',
    'web/.next/server/app/chat.html': '<html>chat</html>',
    'web/server.js': 'console.log("web")',
    'BUILD_COMMIT': 'abcdef123456\n',
    [longUnicodePath]: '中文长路径内容',
  };
  for (const [rel, body] of Object.entries(files)) {
    const file = path.join(runtimeSrc, rel);
    await mkdir(path.dirname(file), { recursive: true });
    await writeFile(file, body, 'utf8');
  }

  // 1. Build twice with different file mtimes -> must be bit-for-bit identical!
  const first = await buildMsixRuntimeLayers({ runtimeDir: runtimeSrc, outDir: seedA });
  const shifted = new Date(Date.now() - 86_400_000);
  await utimes(path.join(runtimeSrc, layout.python), shifted, shifted);
  await utimes(path.join(runtimeSrc, 'web/server.js'), shifted, shifted);
  const second = await buildMsixRuntimeLayers({ runtimeDir: runtimeSrc, outDir: seedB });

  assert.deepEqual(first.layers, second.layers);
  assert.equal(first.layers.length, 2);
  assert.equal(first.layers[0].archive, 'runtime-base.dat');
  assert.equal(first.layers[1].archive, 'app-payload.dat');
  assert.equal(first.layers[0].compression, 'none');

  // Verify bucket ordering keeps stable vendor/public -> _desktop_startup.zip -> volatile code -> metadata.
  assert.ok(msixAppPayloadBucket('web/public/fonts/font.ttf') < msixAppPayloadBucket('core/deeptutor/_desktop_startup.zip'));
  assert.ok(msixAppPayloadBucket('core/deeptutor/_desktop_startup.zip') < msixAppPayloadBucket('core/deeptutor/api/main.py'));
  assert.ok(msixAppPayloadBucket('core/deeptutor/api/main.py') < msixAppPayloadBucket('web/.next/server/app/chat.html'));
  assert.ok(msixAppPayloadBucket('web/.next/server/app/chat.html') < msixAppPayloadBucket('BUILD_COMMIT'));
  const appTarBytes = await readFile(path.join(seedA, 'app-payload.dat'));
  assert.ok(appTarBytes.indexOf('FONT_BYTES') < appTarBytes.indexOf('STARTUP_ZIP_PAYLOAD'));
  assert.ok(appTarBytes.indexOf('STARTUP_ZIP_PAYLOAD') < appTarBytes.indexOf('<html>chat</html>'));

  // 2. Sign layered manifest with nodeRuntime: 'electron' and verify installBundle() round-trip!
  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const critList = criticalPaths(process.platform, { nodeRuntime: 'electron' });
  assert.ok(!critList.includes(layout.node), 'electron nodeRuntime must not require bundled node binary');
  const criticalFiles = Object.fromEntries(
    await Promise.all(critList.map(async rel => [rel, await sha256(path.join(runtimeSrc, rel))])),
  );
  const manifest = {
    formatVersion: 1,
    protocolVersion: 1,
    platform: process.platform,
    arch: process.arch,
    runtimeId: '1.4.1-abcdef123-x64',
    coreVersion: '1.4.1',
    nodeRuntime: 'electron',
    criticalFiles,
    layers: first.layers,
  };
  manifest.signature = sign(null, Buffer.from(canonicalManifest(manifest)), privateKey).toString('base64');
  const manifestFile = path.join(seedA, 'runtime.json');
  await writeFile(manifestFile, JSON.stringify(manifest, null, 2));

  assert.equal(verifyManifest(JSON.parse(await readFile(manifestFile, 'utf8')), publicKey).nodeRuntime, 'electron');
  // Reject malformed layered manifests (mismatched extension/compression, duplicate layers, or mixed legacy fields).
  assert.throws(() => verifyManifest({
    ...manifest,
    layers: [{ archive: 'runtime-base.tar.gz', compression: 'none', sha256: 'a'.repeat(64) }],
  }, publicKey));
  assert.throws(() => verifyManifest({
    ...manifest,
    archive: 'legacy.tar.gz',
    sha256: 'a'.repeat(64),
  }, publicKey));

  const installed = await installBundle(manifestFile, userRoot, publicKey);
  assert.equal(await readFile(path.join(installed.destination, layout.python), 'utf8'), 'fake-python-bin');
  assert.equal(await readFile(path.join(installed.destination, longUnicodePath), 'utf8'), '中文长路径内容');
  assert.equal(existsSync(path.join(installed.destination, layout.node)), false, 'MSIX layered install must omit node/');
  // Second idempotent call re-verifies criticalFiles without node/.
  assert.deepEqual((await installBundle(manifestFile, userRoot, publicKey)).manifest, manifest);

  // 3. bundleConfig + validateConfig preserve nodeRunAsNode and route nodePath to Electron executable.
  const cfg = bundleConfig(installed.destination, path.join(root, 'home'), manifest.runtimeId, {
    nodeRuntime: manifest.nodeRuntime,
    electronExecPath: process.execPath,
  });
  assert.equal(cfg.nodePath, process.execPath);
  assert.equal(cfg.nodeRunAsNode, true);
  assert.equal(validateConfig(cfg).nodeRunAsNode, true);
  const legacyCfg = bundleConfig(installed.destination, path.join(root, 'home'), manifest.runtimeId);
  assert.equal(legacyCfg.nodeRunAsNode, undefined);
  assert.equal(validateConfig(legacyCfg).nodeRunAsNode, undefined);

  // 4. Cross-layer path collision must be rejected cleanly!
  const dupDir = path.join(root, 'dup');
  await mkdir(path.join(dupDir, 'python'), { recursive: true });
  await writeFile(path.join(dupDir, 'python', 'collide.txt'), 'v1');
  const layer1 = await createDeterministicTar({ sourceDir: dupDir, outFile: path.join(dupDir, 'l1.tar'), includeEntries: ['python'] });
  const layer2 = await createDeterministicTar({ sourceDir: dupDir, outFile: path.join(dupDir, 'l2.tar'), includeEntries: ['python'] });
  const dupManifest = {
    formatVersion: 1, protocolVersion: 1, platform: process.platform, arch: process.arch,
    runtimeId: '1.4.1-dup-x64', nodeRuntime: 'electron',
    layers: [
      { archive: 'l1.tar', compression: 'none', sha256: layer1.sha256 },
      { archive: 'l2.tar', compression: 'none', sha256: layer2.sha256 },
    ],
  };
  dupManifest.signature = sign(null, Buffer.from(canonicalManifest(dupManifest)), privateKey).toString('base64');
  const dupManifestFile = path.join(dupDir, 'runtime.json');
  await writeFile(dupManifestFile, JSON.stringify(dupManifest));
  await assert.rejects(installBundle(dupManifestFile, userRoot, publicKey), /unsafe|malformed/i);

  // 5. Tampered layer checksum is rejected before extraction.
  await writeFile(path.join(seedB, 'app-payload.dat'), 'tampered-bytes');
  await writeFile(path.join(seedB, 'runtime.json'), JSON.stringify({ ...manifest, runtimeId: '1.4.1-tamper-x64' }));
  const tamperedManifest = { ...manifest, runtimeId: '1.4.1-tamper-x64' };
  tamperedManifest.signature = sign(null, Buffer.from(canonicalManifest(tamperedManifest)), privateKey).toString('base64');
  await writeFile(path.join(seedB, 'runtime.json'), JSON.stringify(tamperedManifest));
  await assert.rejects(installBundle(path.join(seedB, 'runtime.json'), userRoot, publicKey), /checksum/i);
});

test('all-channel single-archive nodeRuntime=electron omits node/ and enforces >= 1.4.1 minShellVersion', async t => {
  const root = await mkdtemp(path.join(os.tmpdir(), 'lucern-electron-node-all-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const runtimeSrc = path.join(root, 'runtime');
  const seedDir = path.join(root, 'seed');
  const userRoot = path.join(root, 'user');
  const layout = runtimeLayout(process.platform);

  for (const rel of [layout.python, 'core/deeptutor_cli/main.py', 'web/server.js']) {
    const full = path.join(runtimeSrc, rel);
    await mkdir(path.dirname(full), { recursive: true });
    await writeFile(full, `payload:${rel}`, 'utf8');
  }
  await mkdir(seedDir, { recursive: true });
  const archive = 'open-deeptutor-core-1.4.2-abc123456-x64.tar.gz';
  execFileSync(systemTar(), ['-czf', path.join(seedDir, archive), '-C', runtimeSrc, '.']);

  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const critList = criticalPaths(process.platform, { nodeRuntime: 'electron' });
  const criticalFiles = Object.fromEntries(
    await Promise.all(critList.map(async rel => [rel, await sha256(path.join(runtimeSrc, rel))])),
  );
  const manifest = sealRuntimeManifest({
    formatVersion: 1,
    protocolVersion: 1,
    platform: process.platform,
    arch: process.arch,
    nodeRuntime: 'electron',
    criticalFiles,
    runtimeId: '1.4.2-abc123456-x64',
    coreVersion: '1.4.2',
    commit: 'abc1234567890',
    archive,
    sha256: await sha256(path.join(seedDir, archive)),
  }, privateKey);

  assert.equal(manifest.minShellVersion, ELECTRON_NODE_MIN_SHELL_VERSION);
  const verified = verifyReleaseManifest(
    manifest,
    publicKey,
    { platform: process.platform, arch: process.arch },
    '1.4.2',
  );
  assert.equal(verified.nodeRuntime, 'electron');

  const manifestFile = path.join(seedDir, 'runtime.json');
  await writeFile(manifestFile, JSON.stringify(manifest, null, 2));
  const installed = await installBundle(manifestFile, userRoot, publicKey);
  assert.equal(existsSync(path.join(installed.destination, layout.node)), false);
  assert.equal(existsSync(path.join(installed.destination, layout.python)), true);

  const cfg = bundleConfig(installed.destination, path.join(root, 'home'), manifest.runtimeId, {
    nodeRuntime: installed.manifest.nodeRuntime,
    electronExecPath: process.execPath,
  });
  assert.equal(cfg.nodeRunAsNode, true);
  assert.equal(cfg.nodePath, process.execPath);
});

test('moveDirectory handles transient Windows locks, MSIX native-path rename bypass, and EXDEV commit-last copy fallback', async t => {
  const root = await mkdtemp(path.join(os.tmpdir(), 'lucern-move-dir-'));
  t.after(() => rm(root, { recursive: true, force: true }));

  // 1. Transient EBUSY/EPERM retry succeeds on atomic rename.
  const src1 = path.join(root, 'src-retry');
  const dst1 = path.join(root, 'dst-retry');
  await mkdir(src1, { recursive: true });
  await writeFile(path.join(src1, 'marker.txt'), 'ok', 'utf8');
  let retryCalls = 0;
  const res1 = await moveDirectory(src1, dst1, {
    retryDelaysMs: [1, 1],
    renameFn: async (from, to) => {
      retryCalls += 1;
      if (retryCalls <= 2) throw Object.assign(new Error('locked'), { code: retryCalls === 1 ? 'EBUSY' : 'EPERM' });
      const { rename } = await import('node:fs/promises');
      await rename(from, to);
    },
  });
  assert.equal(res1.method, 'rename');
  assert.equal(retryCalls, 3);
  assert.equal(await readFile(path.join(dst1, 'marker.txt'), 'utf8'), 'ok');

  // 2. MSIX VFS native-path fast bypass: virtual rename throws EXDEV, physical path rename succeeds atomically.
  const virtualRoot = path.join(root, 'virtual');
  const physicalRoot = path.join(root, 'physical');
  const vSrc = path.join(virtualRoot, '.install-abc', 'runtime');
  const vDst = path.join(virtualRoot, '1.4.6-msix');
  const pSrc = path.join(physicalRoot, '.install-abc', 'runtime');
  const pDst = path.join(physicalRoot, '1.4.6-msix');
  await mkdir(vSrc, { recursive: true });
  await mkdir(pSrc, { recursive: true });
  await writeFile(path.join(pSrc, 'installed.json'), '{"ok":true}', 'utf8');
  const renameAttempts = [];
  const res2 = await moveDirectory(vSrc, vDst, {
    retryDelaysMs: [],
    resolveNativeFn: async target => {
      if (path.resolve(target) === path.resolve(vSrc)) return pSrc;
      if (path.resolve(target) === path.resolve(virtualRoot)) return physicalRoot;
      return null;
    },
    renameFn: async (from, to) => {
      renameAttempts.push([from, to]);
      if (from === path.resolve(vSrc)) {
        throw Object.assign(new Error('cross-device'), { code: 'EXDEV' });
      }
      const { rename } = await import('node:fs/promises');
      await rename(from, to);
    },
  });
  assert.equal(res2.method, 'native-rename');
  assert.equal(renameAttempts.length, 2);
  assert.equal(await readFile(path.join(pDst, 'installed.json'), 'utf8'), '{"ok":true}');

  // 3. Persistent EXDEV falls back to recursive copy with commitFile written strictly last.
  const src3 = path.join(root, 'src-exdev');
  const dst3 = path.join(root, 'dst-exdev');
  await mkdir(path.join(src3, 'sub'), { recursive: true });
  await writeFile(path.join(src3, 'sub', 'payload.txt'), 'hello', 'utf8');
  await writeFile(path.join(src3, 'installed.json'), '{"sealed":1}', 'utf8');
  const events = [];
  const { cp, copyFile } = await import('node:fs/promises');
  const res3 = await moveDirectory(src3, dst3, {
    commitFile: 'installed.json',
    retryDelaysMs: [],
    resolveNativeFn: async () => null,
    renameFn: async () => { throw Object.assign(new Error('EXDEV'), { code: 'EXDEV' }); },
    cpFn: async (s, d, opts) => {
      events.push('cp');
      await cp(s, d, opts);
      assert.equal(existsSync(path.join(d, 'installed.json')), false, 'commitFile must be deferred until after tree copy');
    },
    copyFileFn: async (s, d) => {
      events.push('commitFile');
      await copyFile(s, d);
    },
  });
  assert.equal(res3.method, 'copy-fallback');
  assert.deepEqual(events, ['cp', 'commitFile']);
  assert.equal(existsSync(src3), false);
  assert.equal(await readFile(path.join(dst3, 'sub', 'payload.txt'), 'utf8'), 'hello');
  assert.equal(await readFile(path.join(dst3, 'installed.json'), 'utf8'), '{"sealed":1}');

  // 4. Interrupted EXDEV copy cleans up partial destination without leaving an unsealed runtime behind.
  const src4 = path.join(root, 'src-fail');
  const dst4 = path.join(root, 'dst-fail');
  await mkdir(src4, { recursive: true });
  await writeFile(path.join(src4, 'installed.json'), '{}', 'utf8');
  await assert.rejects(
    moveDirectory(src4, dst4, {
      retryDelaysMs: [],
      resolveNativeFn: async () => null,
      renameFn: async () => { throw Object.assign(new Error('EXDEV'), { code: 'EXDEV' }); },
      cpFn: async (_s, d) => {
        await mkdir(d, { recursive: true });
        await writeFile(path.join(d, 'partial.bin'), 'half');
        throw Object.assign(new Error('ENOSPC'), { code: 'ENOSPC' });
      },
    }),
    /ENOSPC/,
  );
  assert.equal(existsSync(dst4), false);
  assert.equal(existsSync(src4), true);
});

test('installBundle recovers from MSIX EXDEV directory rename and clears unsealed leftover directories', async t => {
  const root = await mkdtemp(path.join(os.tmpdir(), 'lucern-install-exdev-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const runtimeSrc = path.join(root, 'runtime');
  const seedDir = path.join(root, 'seed');
  const userRoot = path.join(root, 'user');
  const layout = runtimeLayout(process.platform);

  for (const rel of [layout.python, 'core/deeptutor_cli/main.py', 'web/server.js']) {
    const full = path.join(runtimeSrc, rel);
    await mkdir(path.dirname(full), { recursive: true });
    await writeFile(full, `msix:${rel}`, 'utf8');
  }
  await mkdir(seedDir, { recursive: true });
  const { layers } = await buildMsixRuntimeLayers({ runtimeDir: runtimeSrc, outDir: seedDir });
  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const critList = criticalPaths(process.platform, { nodeRuntime: 'electron' });
  const criticalFiles = Object.fromEntries(
    await Promise.all(critList.map(async rel => [rel, await sha256(path.join(runtimeSrc, rel))])),
  );
  const manifest = sealRuntimeManifest({
    formatVersion: 1,
    protocolVersion: 1,
    platform: process.platform,
    arch: process.arch,
    nodeRuntime: 'electron',
    criticalFiles,
    runtimeId: '1.4.6-exdevtest-x64',
    coreVersion: '1.4.6',
    commit: 'abc1234567890',
    layers,
  }, privateKey);
  const manifestFile = path.join(seedDir, 'runtime.json');
  await writeFile(manifestFile, JSON.stringify(manifest, null, 2));

  // Pre-seed an unsealed leftover destination (no installed.json) to simulate an interrupted prior attempt.
  const leftoverDir = path.join(userRoot, 'runtimes', manifest.runtimeId);
  await mkdir(leftoverDir, { recursive: true });
  await writeFile(path.join(leftoverDir, 'stale.tmp'), 'incomplete', 'utf8');

  let forcedExdevUsed = false;
  const installed = await installBundle(
    manifestFile,
    userRoot,
    publicKey,
    () => {},
    undefined,
    {
      moveDirectoryFn: (src, dst, opts) => {
        forcedExdevUsed = true;
        return moveDirectory(src, dst, {
          ...opts,
          retryDelaysMs: [],
          resolveNativeFn: async () => null,
          renameFn: async () => { throw Object.assign(new Error('EXDEV: cross-device link not permitted'), { code: 'EXDEV' }); },
        });
      },
    },
  );
  assert.equal(forcedExdevUsed, true);
  assert.equal(existsSync(path.join(installed.destination, 'stale.tmp')), false);
  assert.equal(existsSync(path.join(installed.destination, 'installed.json')), true);
  assert.equal(existsSync(path.join(installed.destination, layout.python)), true);

  // Subsequent installBundle() detects sealed verified runtime and returns idempotently without re-moving.
  const reused = await installBundle(manifestFile, userRoot, publicKey);
  assert.deepEqual(reused.manifest, manifest);
  assert.equal(stagingErrorCode(Object.assign(new Error('EXDEV'), { code: 'EXDEV' })), 'disk_or_permission');
});
