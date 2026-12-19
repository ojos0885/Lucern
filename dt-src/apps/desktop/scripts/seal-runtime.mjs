import { createPrivateKey, generateKeyPairSync } from 'node:crypto';
import { mkdir, readFile, rm, writeFile, access } from 'node:fs/promises';
import path from 'node:path';
import { sealRuntimeManifest } from './lib/runtime-compatibility.mjs';
import { buildMsixRuntimeLayers, createDeterministicTarGz } from './lib/deterministic-tar.mjs';
import { criticalPaths, sha256 } from '../src/bundles.mjs';
import { appRoot, loadTarget } from './lib/target.mjs';
import { assertSigningKey } from './lib/signing.mjs';
import { signMacRuntime } from './lib/macos-runtime-signing.mjs';

// One signing identity covers every platform; the manifest binds platform and architecture.
const target = await loadTarget();
const isRelease = process.argv.includes('--release');
const allowNewKey = process.argv.includes('--new-key');
if (isRelease && allowNewKey) {
  throw new Error('Cannot combine --release with --new-key; release builds require the production signing key.');
}
const keyFile = path.join(appRoot, '.local/signing-private.pem');
const publicKeyFile = path.join(appRoot, 'assets/runtime-public.pem');
await rm(target.seed, { recursive: true, force: true });
await mkdir(target.seed, { recursive: true });
if (process.env.OPEN_DEEPTUTOR_SIGNING_KEY) {
  await writeFile(keyFile, process.env.OPEN_DEEPTUTOR_SIGNING_KEY, { mode: 0o600 });
}
try { await access(keyFile); }
catch {
  // A new key orphans every shell already shipped, so it is never implicit.
  if (isRelease || !allowNewKey) {
    throw new Error(`Missing ${keyFile}. Restore the release signing key, set OPEN_DEEPTUTOR_SIGNING_KEY, or pass --new-key to start a new signing identity.`);
  }
  const keys = generateKeyPairSync('ed25519');
  await writeFile(keyFile, keys.privateKey.export({ type: 'pkcs8', format: 'pem' }), { mode: 0o600 });
  await writeFile(publicKeyFile, keys.publicKey.export({ type: 'spki', format: 'pem' }));
}
const privateKey = createPrivateKey(await readFile(keyFile));
assertSigningKey(privateKey, await readFile(publicKeyFile));
const coreVersion = /__version__\s*=\s*['"]([^'"]+)/.exec(await readFile(path.join(target.runtime, 'core/deeptutor/__version__.py'), 'utf8'))[1];
const commit = (await readFile(path.join(target.runtime, 'BUILD_COMMIT'), 'utf8')).trim();
const runtimeId = `${coreVersion}-${commit.slice(0, 9)}-${target.arch}`;
const archive = `open-deeptutor-core-${runtimeId}.tar.gz`;
// Sign native code before computing the archive hash and Ed25519 signature.
if (target.platform === 'darwin') {
  await signMacRuntime(target.runtime, process.env.APPLE_SIGNING_IDENTITY,
    path.join(appRoot, 'assets/entitlements.runtime.mac.plist'));
}
const archivePath = path.join(target.seed, archive);
const archiveStats = await createDeterministicTarGz({
  sourceDir: target.runtime,
  outFile: archivePath,
});
const archiveSha = await sha256(archivePath);
if (archiveSha !== archiveStats.sha256) {
  throw new Error('Runtime archive checksum changed immediately after sealing');
}
const manifest = sealRuntimeManifest({
  formatVersion: 1, protocolVersion: 1, platform: target.platform, arch: target.arch,
  nodeRuntime: 'electron',
  criticalFiles: Object.fromEntries(await Promise.all(
    criticalPaths(target.platform, { nodeRuntime: 'electron' }).map(async name =>
      [name, await sha256(path.join(target.runtime, name))]),
  )),
  runtimeId, coreVersion, commit, archive, sha256: archiveSha,
}, privateKey);
await writeFile(path.join(target.seed, 'runtime.json'), JSON.stringify(manifest, null, 2) + '\n');
if (target.platform === 'win32') {
  const msixSeedDir = path.join(target.seed, 'msix');
  const { layers, stats } = await buildMsixRuntimeLayers({ runtimeDir: target.runtime, outDir: msixSeedDir });
  const msixManifest = sealRuntimeManifest({
    formatVersion: 1, protocolVersion: 1, platform: target.platform, arch: target.arch,
    nodeRuntime: 'electron',
    criticalFiles: Object.fromEntries(await Promise.all(
      criticalPaths(target.platform, { nodeRuntime: 'electron' }).map(async name =>
        [name, await sha256(path.join(target.runtime, name))]),
    )),
    runtimeId, coreVersion, commit, layers,
  }, privateKey);
  await writeFile(path.join(msixSeedDir, 'runtime.json'), JSON.stringify(msixManifest, null, 2) + '\n');
  const baseMb = (stats.base.bytes / 1048576).toFixed(1);
  const appMb = (stats.app.bytes / 1048576).toFixed(1);
  console.log(`Sealed ${target.id} MSIX layers: runtime-base.dat (${baseMb} MiB), app-payload.dat (${appMb} MiB)`);
}
console.log(`Sealed ${target.id} runtime ${runtimeId}`);
