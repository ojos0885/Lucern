import { createHash } from 'node:crypto';
import { lstat, readFile, rm } from 'node:fs/promises';
import path from 'node:path';
import {
  canonicalManifest, quarantinedId, sha256, STAGING_RUNTIME_FILE, verifyManifest,
  versionAbove, versionParts,
} from './bundles.mjs';

// Preflight can repair a database, so protect the backup before invoking it.
// Keep the last journal until the worker is actually eligible to start.
export async function prepareRuntimeTrial({ transaction, previousTransaction, preflight, persist }) {
  if (transaction && preflight) {
    await persist({ ...transaction, beforePreflight: previousTransaction ?? null });
  }
  const options = preflight ? await preflight() : {};
  if (options && transaction) await persist(transaction);
  return options;
}

// Called only after any required snapshot exchange has succeeded.
export async function finishUpgradeRecovery(transaction, { transactionFile, activeFile, stagingFile, writeJSON }) {
  if (!transaction.failed && Object.hasOwn(transaction, 'beforePreflight')) {
    const prior = transaction.beforePreflight;
    if (prior === null) await rm(transactionFile, { force: true });
    else {
      if (!prior || typeof prior !== 'object' || Array.isArray(prior) ||
          prior.phase === 'testing' || Object.hasOwn(prior, 'beforePreflight')) {
        throw new Error('Invalid preflight checkpoint');
      }
      await writeJSON(transactionFile, prior);
    }
    // Neither the running version nor the staging pointer changed.
    return;
  }
  await writeJSON(activeFile, transaction.previous);
  await writeJSON(transactionFile, {
    ...transaction, phase: 'recovered', expectedRuntimeId: transaction.candidate.runtimeId,
    actualRuntimeId: '', fallbackReason: transaction.failed ? 'runtime_rollback' : 'interrupted_upgrade',
    quarantinedRuntimeId: transaction.candidate.runtimeId,
  });
  await rm(stagingFile, { force: true }).catch(() => {});
}

export function updateOutcome(transaction) {
  if (!transaction) return null;
  return {
    expectedRuntimeId: transaction.expectedRuntimeId ?? transaction.candidate?.runtimeId ?? '',
    actualRuntimeId: transaction.actualRuntimeId ?? '',
    fallbackReason: transaction.fallbackReason ?? '',
  };
}

export function bootOutcome(previous, expected, actual) {
  if (expected && expected !== actual) {
    return { expectedRuntimeId: expected, actualRuntimeId: actual,
      fallbackReason: 'staged_unavailable', quarantinedRuntimeId: expected };
  }
  if (!expected && quarantinedId(previous) && quarantinedId(previous) !== actual) {
    return { expectedRuntimeId: quarantinedId(previous), actualRuntimeId: actual,
      fallbackReason: previous.fallbackReason || 'runtime_rollback', quarantinedRuntimeId: quarantinedId(previous) };
  }
  return { expectedRuntimeId: actual, actualRuntimeId: actual, fallbackReason: '' };
}

function requireMatch(condition) {
  if (!condition) throw new Error('Update candidate changed or is no longer eligible');
}

function matchIdentity(input, identity) {
  const fields = Object.keys(identity);
  const supplied = ['operationId', 'version', 'runtimeId', 'manifestSha256', 'installerSha256']
    .filter(key => input[key] !== undefined);
  if (supplied.length) requireMatch(supplied.length === fields.length && supplied.every(key => fields.includes(key)));
  // Legacy renderers supplied only a mode/path. Their single remaining
  // candidate has already been checked by the caller. Never accept partial IDs.
  if (supplied.length) requireMatch(fields.every(key => input[key] === identity[key]));
  if (input.abandon) requireMatch(supplied.length && identity.operationId);
}

async function readRecord(file) {
  try {
    const info = await lstat(file);
    requireMatch(info.isFile() && info.size <= 512 * 1024);
    const record = JSON.parse(await readFile(file, 'utf8'));
    requireMatch(record && typeof record === 'object');
    return record;
  } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw error;
  }
}

// Caller holds the runtime lease until restart is reserved or the candidate discarded.
export async function verifyHandoff({ input, userRoot, downloads, publicKey, resolveTrustedUpdateDownloadPath,
  shellVersion, coreVersion }) {
  const pointer = path.join(userRoot, STAGING_RUNTIME_FILE);
  const receipt = path.join(downloads, 'installer-handoff.json');
  const staged = await readRecord(pointer);
  const setup = await readRecord(receipt);
  requireMatch(Boolean(staged) !== Boolean(setup));
  if (input.mode === 'runtime') {
    requireMatch(staged);
    const manifest = verifyManifest(staged.manifest ?? staged, publicKey);
    const { runtimeId, coreVersion: version } = manifest;
    requireMatch(!staged.stagingRuntimeId || staged.stagingRuntimeId === runtimeId);
    if (staged.manifestSha256 || staged.operationId) {
      requireMatch(typeof staged.manifestText === 'string' &&
        createHash('sha256').update(staged.manifestText).digest('hex') === staged.manifestSha256);
      const original = JSON.parse(staged.manifestText);
      requireMatch(original.signature === manifest.signature && canonicalManifest(original) === canonicalManifest(manifest));
    }
    matchIdentity(input, { operationId: staged.operationId, version, runtimeId, manifestSha256: staged.manifestSha256 });
    if (input.abandon) {
      await rm(pointer);
      return { ok: true, abandoned: true };
    }
    requireMatch(versionAbove(version, coreVersion) && versionAbove(version, shellVersion));
    requireMatch(!Object.hasOwn(manifest, 'minShellVersion') ||
      (versionParts(manifest.minShellVersion) && !versionAbove(manifest.minShellVersion, shellVersion)));
    const transaction = await readRecord(path.join(userRoot, 'upgrade.json'));
    requireMatch(quarantinedId(transaction) !== runtimeId);
    const installed = await readRecord(path.join(userRoot, 'runtimes', runtimeId, 'installed.json'));
    requireMatch(verifyManifest(installed, publicKey).signature === manifest.signature);
    // Keep the exact verified object inside main until boot selects it.
    return { ok: true, mode: 'runtime', runtimeId, manifest };
  }
  requireMatch(input.mode === 'installer' && setup);
  const file = resolveTrustedUpdateDownloadPath(input.installerPath);
  requireMatch(/^[a-zA-Z0-9._-]+\.exe$/i.test(setup.name) && path.basename(file) === setup.name);
  matchIdentity(input, { operationId: setup.operationId, version: setup.version, installerSha256: setup.sha256 });
  if (input.abandon) {
    await rm(receipt);
    return { ok: true, abandoned: true };
  }
  requireMatch(versionAbove(setup.version, shellVersion) && versionAbove(setup.version, coreVersion));
  requireMatch(/^[0-9a-f]{64}$/.test(setup.sha256) && (await lstat(file)).isFile());
  requireMatch(await sha256(file) === setup.sha256);
  return { ok: true, mode: 'installer', file };
}

export async function spawnInstaller(file, spawn, requestQuit) {
  await new Promise((resolve, reject) => {
    const child = spawn(file, ['/UPDATE', '/AUTOSTART'], {
      detached: true, stdio: 'ignore', windowsHide: false, shell: false,
    });
    child.once('error', reject);
    child.once('spawn', () => {
      child.unref();
      resolve();
    });
  });
  requestQuit();
}
