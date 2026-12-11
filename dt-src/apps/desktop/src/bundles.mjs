import { createHash, verify } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { readFile, mkdir, rename, rm, access, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { pipeline } from 'node:stream/promises';
import { runtimeLayout, systemTar } from './platform.mjs';

const exec = promisify(execFile);
export function canonicalManifest(manifest) {
  return JSON.stringify(Object.fromEntries(Object.entries(manifest).filter(([key]) => key !== 'signature').sort(([a], [b]) => a.localeCompare(b))));
}

class InvalidRuntimeSignature extends Error {}

export function verifyManifest(manifest, publicKey, architecture = process.arch, platform = process.platform) {
  if (!manifest || manifest.formatVersion !== 1 || manifest.protocolVersion !== 1
    || manifest.platform !== platform || manifest.arch !== architecture
    || !/^[a-zA-Z0-9][a-zA-Z0-9.+_-]{0,100}$/.test(manifest.runtimeId)
    || !/^[a-zA-Z0-9][a-zA-Z0-9.+_-]*\.tar\.gz$/.test(manifest.archive)
    || !/^[a-f0-9]{64}$/.test(manifest.sha256)) throw new Error('This core bundle is not compatible with this app or this computer');
  if (!verify(null, Buffer.from(canonicalManifest(manifest)), publicKey, Buffer.from(manifest.signature ?? '', 'base64'))) {
    throw new InvalidRuntimeSignature('The core bundle signature is invalid');
  }
  return manifest;
}

function versionParts(value) {
  const match = /^(\d+)(?:\.(\d+))?(?:\.(\d+))?/.exec(String(value ?? ''));
  return match ? match.slice(1).map(part => Number(part ?? 0)) : null;
}

export function newerRuntime(candidate, current) {
  if (!candidate) return false;
  if (!current) return true;
  if (candidate.runtimeId === current.runtimeId) return false;
  const next = versionParts(candidate.coreVersion);
  const installed = versionParts(current.coreVersion);
  if (!next || !installed) return false;
  for (let index = 0; index < next.length; index += 1) {
    if (next[index] !== installed[index]) return next[index] > installed[index];
  }
  return false;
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
  const failed = Boolean(transaction?.failed) && transaction.candidate?.runtimeId === bundled?.runtimeId;
  return { current, upgrade: newerRuntime(bundled, current) && !failed, seedError };
}

export async function sha256(filename) {
  const hash = createHash('sha256');
  for await (const chunk of createReadStream(filename)) hash.update(chunk);
  return hash.digest('hex');
}

export async function installBundle(manifestFile, root, publicKey, progress = () => {}) {
  const manifest = verifyManifest(JSON.parse(await readFile(manifestFile, 'utf8')), publicKey);
  const destination = path.join(root, 'runtimes', manifest.runtimeId);
  try {
    const existing = JSON.parse(await readFile(path.join(destination, 'installed.json'), 'utf8'));
    if (existing.sha256 === manifest.sha256 && existing.signature === manifest.signature) {
      await checkLayout(destination);
      return { manifest, destination };
    }
    throw new Error('A different core is already installed under this runtime ID; use a new runtime ID');
  } catch (error) { if (error.code !== 'ENOENT') throw error; }
  progress('verifying');
  const archive = path.join(path.dirname(manifestFile), manifest.archive);
  if (await sha256(archive) !== manifest.sha256) throw new Error('The core bundle checksum does not match; download it again');
  await mkdir(path.dirname(destination), { recursive: true, mode: 0o700 });
  const staging = `${destination}.installing`;
  await rm(staging, { recursive: true, force: true });
  await mkdir(staging, { mode: 0o700 });
  try {
    progress('firstLaunch');
    // Only locally signed, hash-verified artifacts reach extraction.
    // Windows' system tar can mangle non-ASCII command-line paths. Node opens
    // the archive and sets the working directory using Unicode-aware OS APIs.
    const extraction = exec(systemTar(), ['-xzf', '-'], { cwd: staging, timeout: 600000, windowsHide: true });
    const [input, result] = await Promise.allSettled([
      pipeline(createReadStream(archive), extraction.child.stdin), extraction,
    ]);
    if (result.status === 'rejected') throw result.reason;
    if (input.status === 'rejected') throw input.reason;
    await checkLayout(staging);
    await writeFile(path.join(staging, 'installed.json'), JSON.stringify(manifest, null, 2));
    await rename(staging, destination);
    return { manifest, destination };
  } catch (error) {
    await rm(staging, { recursive: true, force: true });
    throw error;
  }
}

async function checkLayout(root) {
  const { python, node } = runtimeLayout();
  for (const relative of [python, node, 'core/deeptutor_cli/main.py', 'web/server.js']) {
    await access(path.join(root, relative));
  }
}

export const STAGING_RUNTIME_FILE = 'staging-runtime.json';

export async function stageRuntimeUpdate({
  manifestFile,
  userRoot,
  publicKey,
  currentManifest = null,
  progress = () => {},
}) {
  const manifest = verifyManifest(JSON.parse(await readFile(manifestFile, 'utf8')), publicKey);
  if (currentManifest && !newerRuntime(manifest, currentManifest)) {
    throw new Error('The downloaded update is not newer than the active runtime');
  }
  const installed = await installBundle(manifestFile, userRoot, publicKey, progress);
  const stagingPath = path.join(userRoot, STAGING_RUNTIME_FILE);
  const payload = {
    formatVersion: 1,
    stagingRuntimeId: installed.manifest.runtimeId,
    manifest: installed.manifest,
    stagedAt: new Date().toISOString(),
  };
  await mkdir(path.dirname(stagingPath), { recursive: true, mode: 0o700 });
  await writeFile(`${stagingPath}.tmp`, JSON.stringify(payload, null, 2), { mode: 0o600 });
  await rename(`${stagingPath}.tmp`, stagingPath);
  return { ...installed, stagingPath };
}

/**
 * Resolve which verified runtime boot() should start, handling:
 * 1. Pre-expanded resources/runtime (builtIn) fresh start or shell-installer upgrade (builtIn > saved).
 * 2. In-app staged parallel runtime hot-switch (staged > base, not previously failed).
 * 3. Steady-state hot-switched runtime (saved > builtIn).
 * 4. Rollback after failed staged or seed upgrade without bricking.
 */
export function resolveBootSelection({ builtIn, saved, staged, transaction, publicKey }) {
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
      validStaged = verifyManifest(rawStaged, publicKey);
    } catch {
      clearStaging = true;
    }
  }

  const failedCandidateId = transaction?.failed ? transaction.candidate?.runtimeId : null;

  // Determine the base runtime before considering staged updates.
  let base = null;
  if (builtIn) {
    const builtInFailed = Boolean(failedCandidateId && failedCandidateId === builtIn.runtimeId);
    if (!validSaved || validSaved.runtimeId === builtIn.runtimeId) {
      base = {
        source: 'builtIn',
        manifest: builtIn,
        previous: null,
        replaceUntrusted,
      };
    } else if (newerRuntime(builtIn, validSaved) && !builtInFailed) {
      // A newer Setup.exe installed a newer pre-expanded builtIn runtime on top of an older hot-switched saved runtime.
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

export function bundleConfig(destination, runtimeHome, runtimeId) {
  const { python, node } = runtimeLayout();
  return {
    schemaVersion: 1, mode: 'bundled', runtimeId,
    sourcePath: path.join(destination, 'core'),
    pythonPath: path.join(destination, python),
    nodePath: path.join(destination, node),
    webPath: path.join(destination, 'web'), runtimeHome,
  };
}
