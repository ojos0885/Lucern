import { createHash, randomUUID, verify } from 'node:crypto';
import { applyDeltaUpdateWithFallback, downloadFileWithRange } from './delta-update-engine.mjs';
export { downloadFileWithRange as downloadRuntimeUpdateWithRange };
import { createReadStream } from 'node:fs';
import { readFile, mkdir, rename, rm, open, lstat, mkdtemp, copyFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { runtimeLayout } from './platform.mjs';
import { privateDirectory, checkedDirectory, moveDirectory } from './private-paths.mjs';
import { inspectArchive, inspectLayeredArchives } from './runtime-archive.mjs';

export function canonicalManifest(manifest) {
  return JSON.stringify(Object.fromEntries(Object.entries(manifest).filter(([key]) => key !== 'signature').sort(([a], [b]) => a.localeCompare(b))));
}

class InvalidRuntimeSignature extends Error {}

export function stagingErrorCode(error) {
  if (error instanceof InvalidRuntimeSignature) return 'signature_invalid';
  if (['shell_incompatible', 'runtime_quarantined', 'candidate_conflict'].includes(error.code)) return error.code;
  if (['ENOSPC', 'EPERM', 'EACCES', 'EROFS', 'EBUSY', 'EIO', 'EXDEV'].includes(error.code)) return 'disk_or_permission';
  return 'integrity_failed';
}

function freezeManifest(value) {
  if (value && typeof value === 'object') {
    for (const child of Object.values(value)) freezeManifest(child);
    Object.freeze(value);
  }
  return value;
}

const LEGACY_ARCHIVE_RE = /^[a-zA-Z0-9][a-zA-Z0-9.+_-]*\.tar\.gz$/;
const LAYER_UNCOMPRESSED_RE = /^[a-zA-Z0-9][a-zA-Z0-9.+_-]*\.(?:tar|dat)$/;
const SHA256_RE = /^[a-f0-9]{64}$/;

export function manifestLayers(manifest) {
  if (Array.isArray(manifest?.layers)) {
    return manifest.layers.map(layer => ({
      archive: layer.archive,
      sha256: layer.sha256,
      compressed: layer.compression !== 'none',
    }));
  }
  if (manifest?.archive && manifest?.sha256) {
    return [{ archive: manifest.archive, sha256: manifest.sha256, compressed: true }];
  }
  return [];
}

function hasValidLayers(layers) {
  if (!Array.isArray(layers) || layers.length === 0 || layers.length > 16) return false;
  const seen = new Set();
  for (const layer of layers) {
    if (!layer || typeof layer !== 'object' || Array.isArray(layer)) return false;
    if (layer.compression !== 'none' && layer.compression !== 'gzip') return false;
    const validArchive = layer.compression === 'none'
      ? LAYER_UNCOMPRESSED_RE.test(layer.archive)
      : LEGACY_ARCHIVE_RE.test(layer.archive);
    if (!validArchive || !SHA256_RE.test(layer.sha256)) return false;
    const key = layer.archive.toLowerCase();
    if (seen.has(key)) return false;
    seen.add(key);
  }
  return true;
}

export function verifyManifest(manifest, publicKey, architecture = process.arch, platform = process.platform) {
  const validNodeRuntime = manifest?.nodeRuntime === undefined
    || manifest.nodeRuntime === 'bundled'
    || manifest.nodeRuntime === 'electron';
  const isLayered = Boolean(manifest && Object.hasOwn(manifest, 'layers'));
  const validPayload = isLayered
    ? (manifest.archive === undefined && manifest.sha256 === undefined && hasValidLayers(manifest.layers))
    : (LEGACY_ARCHIVE_RE.test(manifest?.archive) && SHA256_RE.test(manifest?.sha256));
  if (!manifest || manifest.formatVersion !== 1 || manifest.protocolVersion !== 1
    || manifest.platform !== platform || manifest.arch !== architecture
    || !/^[a-zA-Z0-9][a-zA-Z0-9.+_-]{0,100}$/.test(manifest.runtimeId)
    || !validNodeRuntime
    || !validPayload) throw new Error('This core bundle is not compatible with this app or this computer');
  if (!verify(null, Buffer.from(canonicalManifest(manifest)), publicKey, Buffer.from(manifest.signature ?? '', 'base64'))) {
    throw new InvalidRuntimeSignature('The core bundle signature is invalid');
  }
  return freezeManifest(manifest);
}

export function versionParts(value) {
  if (typeof value !== 'string') return null;
  const match = /^v?(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})(?:\.(0|[1-9][0-9]{0,8}))?$/.exec(value.trim());
  return match ? match.slice(1).map(part => Number(part ?? 0)) : null;
}

export function versionAbove(candidate, current) {
  const next = versionParts(candidate);
  const installed = versionParts(current);
  if (!next || !installed) return false;
  for (let index = 0; index < next.length; index += 1) {
    if (next[index] !== installed[index]) return next[index] > installed[index];
  }
  return false;
}

export function newerRuntime(candidate, current) {
  if (!candidate || !versionParts(candidate.coreVersion)) return false;
  if (!current) return true;
  return candidate.runtimeId !== current.runtimeId && versionAbove(candidate.coreVersion, current.coreVersion);
}

// All runtime writers and disk GC live in the single-instance Electron main
// process. Queue writers per root. A sweep observing an owner must skip, not
// wait on a writer that may itself be waiting for the sweep.
const runtimeOwners = new Map();
export function withRuntimeLease(root, work, onBusy) {
  const key = process.platform === 'win32' ? path.resolve(root).toLowerCase() : path.resolve(root);
  const owner = runtimeOwners.get(key);
  if (owner && onBusy) return Promise.resolve(onBusy());
  const task = (owner ?? Promise.resolve()).then(work);
  const tail = task.catch(() => {});
  runtimeOwners.set(key, tail);
  return task.finally(() => {
    if (runtimeOwners.get(key) === tail) runtimeOwners.delete(key);
  });
}

export function quarantinedId(transaction) {
  if (transaction?.quarantinedRuntimeId) return transaction.quarantinedRuntimeId;
  return transaction?.failed || transaction?.phase === 'recovered'
    ? transaction.candidate?.runtimeId : null;
}

/**
 * Whether a recorded rollback quarantine should block a pre-expanded builtIn
 * runtime shipped inside an installed desktop shell.
 *
 * A legacy upgrade.json (no shellVersion), a failure recorded under an older
 * shell, or a failure from a staged hot-switch must never veto a newly
 * installed Setup.exe builtIn runtime. Crash-loop protection still applies
 * when the same shellVersion's own builtIn runtime failed.
 */
export function isBuiltInQuarantined(builtIn, transaction, shellVersion) {
  const failedCandidateId = quarantinedId(transaction);
  if (!builtIn || !failedCandidateId || failedCandidateId !== builtIn.runtimeId) return false;
  if (transaction?.candidateSource === 'staged') return false;
  if (shellVersion) {
    if (!transaction?.shellVersion || !versionParts(transaction.shellVersion)) return false;
    if (versionAbove(shellVersion, transaction.shellVersion)) return false;
  }
  return true;
}

async function optionalJSON(file) {
  try { return JSON.parse(await readFile(file, 'utf8')); }
  catch (error) { if (error.code === 'ENOENT') return null; throw error; }
}

export function startupRuntime({ saved, seed, transaction, publicKey }) {
  if (!saved) {
    // Rollback after key rotation has a workspace backup but no trusted prior
    // manifest. Retrying still has to protect that restored workspace.
    if (transaction?.phase === 'recovered' && transaction.previous === null && transaction.backup) {
      return { replaceUntrusted: true };
    }
    return {};
  }
  let current;
  try { current = verifyManifest(saved, publicKey); }
  catch (error) {
    // A shell with a rotated key can recover only from its own trusted seed.
    if (!(error instanceof InvalidRuntimeSignature) || !seed) throw error;
    verifyManifest(seed, publicKey);
    return { replaceUntrusted: true };
  }
  let bundled = null;
  let seedError;
  if (seed) {
    try { bundled = verifyManifest(seed, publicKey); }
    catch (error) { seedError = error; }
  }
  const failed = (transaction?.failed || transaction?.phase === 'recovered') &&
    transaction.candidate?.runtimeId === bundled?.runtimeId;
  return { current, upgrade: newerRuntime(bundled, current) && !failed, seedError };
}

export async function sha256(filename) {
  const hash = createHash('sha256');
  for await (const chunk of createReadStream(filename)) hash.update(chunk);
  return hash.digest('hex');
}

export function criticalPaths(platform, manifest = null) {
  const { python, node } = runtimeLayout(platform);
  const paths = [python];
  if (manifest?.nodeRuntime !== 'electron') paths.push(node);
  paths.push('core/deeptutor_cli/main.py', 'web/server.js');
  return paths;
}

export async function verifyRuntimeFiles(root, digests, platform = process.platform, manifest = null) {
  for (const name of criticalPaths(platform, manifest)) {
    const file = path.join(root, name);
    await checkedDirectory(path.dirname(file));
    if (!(await lstat(file)).isFile() || !digests?.[name] || await sha256(file) !== digests[name]) {
      throw new Error('Runtime entry point failed integrity verification');
    }
  }
}

export async function installBundle(
  manifestFile,
  root,
  publicKey,
  progress = () => {},
  selected,
  { moveDirectoryFn = moveDirectory } = {},
) {
  const manifest = verifyManifest(selected ?? JSON.parse(await readFile(manifestFile, 'utf8')), publicKey);
  return withRuntimeLease(root, () => installVerified(manifest, manifestFile, root, progress, moveDirectoryFn));
}

async function moveFileAcrossBoundary(source, destination) {
  try {
    await rename(source, destination);
  } catch (error) {
    if (error?.code !== 'EXDEV') throw error;
    await copyFile(source, destination);
    await rm(source, { force: true });
  }
}

async function installVerified(manifest, manifestFile, root, progress, moveDirectoryFn = moveDirectory) {
  const parent = path.join(root, 'runtimes');
  const destination = path.join(parent, manifest.runtimeId);
  await checkedDirectory(destination);
  const installedFile = path.join(destination, 'installed.json');
  const existing = await readFile(installedFile, 'utf8').catch(error => {
    if (error.code !== 'ENOENT') throw error;
    return null;
  });
  if (existing !== null) {
    let saved = null;
    try {
      const parsed = JSON.parse(existing);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) saved = parsed;
    } catch {
      saved = null;
    }
    if (saved === null) {
      // Corrupted or truncated installed.json cannot prove which core is on disk.
      // When installing from an external signed archive (single or layered), quarantine
      // the broken directory aside under the runtime lease and perform a fresh verified
      // reinstall; otherwise fail closed with a structured error.
      const manifestDir = path.resolve(path.dirname(manifestFile));
      const destResolved = path.resolve(destination);
      const layers = manifestLayers(manifest);
      let hasExternalArchive = manifestDir !== destResolved && layers.length > 0;
      if (hasExternalArchive) {
        for (const layer of layers) {
          const exists = await lstat(path.join(manifestDir, layer.archive)).then(info => info.isFile(), () => false);
          if (!exists) {
            hasExternalArchive = false;
            break;
          }
        }
      }
      if (!hasExternalArchive) {
        const error = new Error('Installed runtime metadata is corrupted; reinstall or use a new runtime ID');
        error.code = 'runtime_corrupted';
        throw error;
      }
      const quarantine = path.join(parent, `.corrupt-${manifest.runtimeId}-${randomUUID().slice(0, 8)}`);
      await moveDirectoryFn(destination, quarantine);
    } else {
      if (saved.signature !== manifest.signature || canonicalManifest(saved) !== canonicalManifest(manifest)) {
        throw new Error('A different core is already installed under this runtime ID; use a new runtime ID');
      }
      let digests = manifest.criticalFiles;
      if (!digests) {
        if (Array.isArray(manifest.layers)) {
          throw new Error('Runtime entry point failed integrity verification');
        }
        // Older signed manifests only bind the archive. Never trust a writable hash cache.
        const handle = await open(path.join(destination, '.verified.tar.gz'), 'r');
        try { digests = await inspectArchive(handle, manifest.sha256, null, criticalPaths(process.platform, manifest)); }
        finally { await handle.close(); }
      }
      await verifyRuntimeFiles(destination, digests, process.platform, manifest);
      return { manifest, destination };
    }
  }
  progress('verifying');
  await mkdir(parent, { recursive: true, mode: 0o700 });
  const scratch = await mkdtemp(path.join(parent, '.install-'));
  try {
    await privateDirectory(scratch);
    await progress('unpacking', scratch);
    const staging = path.join(scratch, 'runtime');
    await mkdir(staging, { mode: 0o700 });
    const layers = manifestLayers(manifest);
    const pinnedPaths = [];
    for (let i = 0; i < layers.length; i += 1) {
      const pinned = path.join(scratch, layers.length === 1 ? 'archive' : `layer-${i}`);
      await copyFile(path.join(path.dirname(manifestFile), layers[i].archive), pinned);
      pinnedPaths.push(pinned);
    }
    const opened = [];
    let digests;
    let closeFailure;
    try {
      for (let i = 0; i < layers.length; i += 1) {
        opened.push({
          handle: await open(pinnedPaths[i], 'r'),
          expected: layers[i].sha256,
          compressed: layers[i].compressed,
        });
      }
      digests = await inspectLayeredArchives(opened, staging, criticalPaths(process.platform, manifest), progress);
    } finally {
      // Settle every descriptor before removing scratch. Report a close error
      // only when opening and verifying the layers themselves succeeded.
      const results = await Promise.allSettled(opened.map(async ({ handle }) => handle.close()));
      closeFailure = results.find(result => result.status === 'rejected');
    }
    if (closeFailure) throw closeFailure.reason;
    await verifyRuntimeFiles(staging, manifest.criticalFiles ?? digests, process.platform, manifest);
    if (!manifest.criticalFiles && !Array.isArray(manifest.layers)) {
      await moveFileAcrossBoundary(pinnedPaths[0], path.join(staging, '.verified.tar.gz'));
    }
    await writeFile(path.join(staging, 'installed.json'), JSON.stringify(manifest, null, 2), { flag: 'wx', mode: 0o600 });
    // Clear any unsealed leftover directory from an interrupted prior attempt (verified above to lack installed.json).
    const leftover = await lstat(destination).catch(error => (error.code === 'ENOENT' ? null : Promise.reject(error)));
    if (leftover) {
      await checkedDirectory(destination);
      const hasInstalled = await lstat(installedFile).then(() => true, error => (error.code === 'ENOENT' ? false : Promise.reject(error)));
      if (!hasInstalled) {
        await rm(destination, { recursive: true, force: true, maxRetries: 3 });
      }
    }
    await moveDirectoryFn(staging, destination, { commitFile: 'installed.json' });
    return { manifest, destination };
  } finally {
    await rm(scratch, { recursive: true, force: true, maxRetries: 3 });
  }
}

export const STAGING_RUNTIME_FILE = 'staging-runtime.json';

export function stageRuntimeUpdate(options) {
  return withRuntimeLease(options.userRoot, () => stageCandidate(options));
}

export function stageDeltaRuntimeUpdate(options) {
  return withRuntimeLease(options.userRoot, () =>
    applyDeltaUpdateWithFallback({
      manifest: options.deltaManifest,
      baseFilePath: options.baseArchivePath,
      currentRuntimeDir: options.currentRuntimeDir,
      targetFilePath: options.targetArchivePath,
      stageDir: options.stageDir,
      patchProvider: options.patchProvider,
      fullPackageProvider: options.fullPackageProvider,
      downloadOptions: options.downloadOptions ?? null,
      publicKey: options.publicKey ?? null,
      maxOutputBytes: options.maxOutputBytes,
      maxPatchBytes: options.maxPatchBytes,
    })
  );
}

async function stageCandidate({
  manifestFile,
  userRoot,
  publicKey,
  currentManifest = null,
  shellVersion,
  manifestSha256,
  operationId = '',
  expectedVersion,
  canPublish = () => true,
  runtimeId,
  progress = () => {},
}) {
  if (!canPublish()) throw new Error('Desktop maintenance is busy');
  if (operationId && (!runtimeId || !expectedVersion || !manifestSha256)) {
    throw new Error('Incomplete update identity');
  }
  const bytes = await readFile(manifestFile);
  if (bytes.length > 65536 || (manifestSha256 && createHash('sha256').update(bytes).digest('hex') !== manifestSha256)) {
    throw new Error('Downloaded manifest changed before staging');
  }
  const manifest = verifyManifest(JSON.parse(bytes.toString('utf8')), publicKey);
  if ((runtimeId && manifest.runtimeId !== runtimeId) || (expectedVersion && manifest.coreVersion !== expectedVersion)) {
    throw new Error('Unexpected update identity');
  }
  const transaction = await optionalJSON(path.join(userRoot, 'upgrade.json'));
  if (quarantinedId(transaction) === manifest.runtimeId) {
    throw Object.assign(new Error('Previously rolled back runtime'), { code: 'runtime_quarantined' });
  }
  if (!newerRuntime(manifest, currentManifest) || (shellVersion && !versionAbove(manifest.coreVersion, shellVersion))) {
    throw new Error('The downloaded update is not newer than the active runtime and shell');
  }
  if (Object.hasOwn(manifest, 'minShellVersion')) {
    if (typeof manifest.minShellVersion !== 'string' || !versionParts(manifest.minShellVersion) || !versionParts(shellVersion)) {
      throw new Error('Invalid shell version constraint');
    }
    if (versionAbove(manifest.minShellVersion, shellVersion)) {
      throw Object.assign(new Error('A newer desktop shell is required'), { code: 'shell_incompatible' });
    }
  }
  const stagingPath = path.join(userRoot, STAGING_RUNTIME_FILE);
  const digest = createHash('sha256').update(bytes).digest('hex');
  const existing = await optionalJSON(stagingPath);
  if (existing && (existing.manifestSha256 !== digest || existing.stagingRuntimeId !== manifest.runtimeId ||
      existing.operationId !== operationId)) {
    throw Object.assign(new Error('Another runtime is staged'), { code: 'candidate_conflict' });
  }
  const installed = await installVerified(manifest, manifestFile, userRoot, progress);
  await progress('publishing', installed.destination);
  const payload = {
    formatVersion: 1,
    stagingRuntimeId: installed.manifest.runtimeId,
    operationId, manifestSha256: digest, manifestText: bytes.toString('utf8'),
    manifest: installed.manifest,
    stagedAt: new Date().toISOString(),
  };
  await mkdir(path.dirname(stagingPath), { recursive: true, mode: 0o700 });
  const temp = `${stagingPath}.${randomUUID()}.tmp`;
  try {
    await writeFile(temp, JSON.stringify(payload, null, 2), { mode: 0o600, flag: 'wx' });
    if (!canPublish()) throw new Error('Desktop maintenance is busy');
    await rename(temp, stagingPath);
  } finally { await rm(temp, { force: true }); }
  return { ...installed, stagingPath };
}

/**
 * Resolve which verified runtime boot() should start, handling:
 * 1. Pre-expanded resources/runtime (builtIn) fresh start or shell-installer upgrade (builtIn > saved).
 * 2. In-app staged parallel runtime hot-switch (staged > base, not previously failed).
 * 3. Steady-state hot-switched runtime (saved > builtIn).
 * 4. Rollback after failed staged or seed upgrade without bricking.
 */
export function resolveBootSelection({ builtIn, saved, staged, transaction, publicKey, shellVersion }) {
  let clearStaging = false;
  let validSaved = null;
  let replaceUntrusted = false;
  if (saved) {
    try {
      validSaved = verifyManifest(saved, publicKey);
    } catch (error) {
      if (!(error instanceof InvalidRuntimeSignature)) throw error;
      replaceUntrusted = true;
    }
  }

  let validStaged = null;
  if (staged) {
    const rawStaged = staged.manifest ?? staged;
    try {
      const signed = verifyManifest(rawStaged, publicKey);
      const compatible = !Object.hasOwn(signed, 'minShellVersion') ||
        (versionParts(signed.minShellVersion) && !versionAbove(signed.minShellVersion, shellVersion));
      if (shellVersion && (!compatible || !versionAbove(signed.coreVersion, shellVersion))) {
        clearStaging = true;
      } else {
        validStaged = signed;
      }
    } catch {
      clearStaging = true;
    }
  }

  // A power loss during testing can leave the original staging pointer in
  // place. An interrupted candidate must not promote itself again on rollback.
  const failedCandidateId = quarantinedId(transaction);

  // Determine the base runtime before considering staged updates.
  let base = null;
  if (builtIn) {
    const builtInFailed = isBuiltInQuarantined(builtIn, transaction, shellVersion);
    const builtInPreferred = Boolean(
      validSaved && builtIn.runtimeId !== validSaved.runtimeId &&
      versionParts(builtIn.coreVersion) && !versionAbove(validSaved.coreVersion, builtIn.coreVersion),
    );
    if (!validSaved || validSaved.runtimeId === builtIn.runtimeId) {
      base = {
        source: 'builtIn',
        manifest: builtIn,
        previous: null,
        replaceUntrusted,
      };
    } else if (builtInPreferred && !builtInFailed) {
      // A newer or repacked Setup.exe installed a builtIn runtime at or above the saved runtime version.
      base = {
        source: 'builtIn',
        manifest: builtIn,
        previous: validSaved,
        replaceUntrusted: false,
      };
    } else {
      base = {
        source: 'installed',
        manifest: validSaved,
        previous: null,
        replaceUntrusted: false,
      };
    }
  }

  if (validStaged) {
    const stagedFailed = Boolean(failedCandidateId && failedCandidateId === validStaged.runtimeId);
    const compareAgainst = base?.manifest ?? validSaved;
    if (!stagedFailed && newerRuntime(validStaged, compareAgainst)) {
      return {
        source: 'staged',
        manifest: validStaged,
        previous: compareAgainst ?? null,
        replaceUntrusted,
        clearStaging: true,
      };
    }
    clearStaging = true;
  }

  if (base) {
    return { ...base, clearStaging };
  }
  return { source: 'legacy', clearStaging };
}

export function bundleConfig(destination, runtimeHome, runtimeId, options = {}) {
  const { python, node } = runtimeLayout();
  const useElectronNode = options?.nodeRuntime === 'electron';
  return {
    schemaVersion: 1, mode: 'bundled', runtimeId,
    sourcePath: path.join(destination, 'core'),
    pythonPath: path.join(destination, python),
    nodePath: useElectronNode ? (options.electronExecPath || process.execPath) : path.join(destination, node),
    ...(useElectronNode ? { nodeRunAsNode: true } : {}),
    webPath: path.join(destination, 'web'), runtimeHome,
  };
}
