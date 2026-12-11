import test from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync, sign } from 'node:crypto';
import http from 'node:http';
import { mkdtemp, mkdir, writeFile, readFile, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { localURL, externalURL, validateConfig } from '../src/config.mjs';
import { canonicalManifest, verifyManifest, installBundle, newerRuntime, sha256, startupRuntime } from '../src/bundles.mjs';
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
