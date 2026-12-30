import { createHash, randomUUID } from 'node:crypto';
import { constants, createReadStream, lstatSync, realpathSync } from 'node:fs';
import { copyFile, cp, lstat, mkdir, open, readFile, readdir, rename, rm } from 'node:fs/promises';
import path from 'node:path';
import { writeAtomicRecord } from './atomic-record.mjs';
import { moveDirectory } from './private-paths.mjs';

const MANIFEST = 'backup-manifest.json';
const V2 = 'core-state-v2';
const V1 = 'runtime-home-v1';
const digest = bytes => createHash('sha256').update(bytes).digest('hex');
const isHash = value => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);
const suffixes = kind => kind === 'sqlite' ? ['', '-wal', '-shm', '-journal'] : [''];

const defaultWin32Fs = { lstatSync, realpathNative: realpathSync.native };

function stripWin32ExtendedPrefix(value) {
  return value.replace(/^\\\\\?\\(?=[A-Za-z]:\\)/, '');
}

/**
 * Canonicalize a Windows path via `realpathSync.native` (`GetFinalPathNameByHandleW`)
 * without following symlinks or NTFS junctions. Aligns virtualized MSIX AppContainer
 * VFS paths and 8.3 short paths with Python `Path.resolve()`.
 */
export function canonicalizeWin32Path(resolved, fsOps = defaultWin32Fs) {
  let cur = resolved;
  const tail = [];
  while (true) {
    try {
      const info = fsOps.lstatSync(cur);
      if (info.isSymbolicLink()) return resolved;
      for (let p = path.win32.dirname(cur); p !== path.win32.dirname(p); p = path.win32.dirname(p)) {
        if (fsOps.lstatSync(p).isSymbolicLink()) return resolved;
      }
      const native = stripWin32ExtendedPrefix(fsOps.realpathNative(cur));
      return tail.length ? path.win32.join(native, ...tail.reverse()) : native;
    } catch {
      const parent = path.win32.dirname(cur);
      if (parent === cur) return resolved;
      tail.push(path.win32.basename(cur));
      cur = parent;
    }
  }
}

export function targetKey(file) {
  const normalized = path.resolve(file);
  return process.platform === 'win32' ? canonicalizeWin32Path(normalized).toLowerCase() : normalized;
}

function child(root, relative) {
  if (typeof relative !== 'string' ||
      relative.split('/').some(p => !p || p === '.' || p === '..' || /[\\:\0]|[. ]$/.test(p))) {
    throw new Error('Unsafe upgrade snapshot path');
  }
  return path.join(root, relative);
}

async function inspect(file) {
  try {
    const info = await lstat(file, { bigint: true });
    if (info.isSymbolicLink()) throw new Error('Redirected upgrade path: ' + file);
    return info;
  } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw error;
  }
}

async function checkParents(file) {
  for (let dir = path.dirname(file); dir !== path.dirname(dir); dir = path.dirname(dir)) {
    const info = await inspect(dir);
    if (info && !info.isDirectory()) throw new Error('Invalid upgrade directory: ' + dir);
  }
}

async function hashFile(file) {
  const info = await inspect(file);
  if (!info) return null;
  if (!info.isFile()) throw new Error('Expected a regular file: ' + file);
  const hash = createHash('sha256');
  for await (const bytes of createReadStream(file)) hash.update(bytes);
  return hash.digest('hex');
}

async function syncFile(file) {
  const handle = await open(file, 'r+');
  try { await handle.sync(); } finally { await handle.close(); }
}

async function syncParent(file) {
  if (process.platform === 'win32') return;
  const handle = await open(path.dirname(file), 'r');
  try { await handle.sync(); } finally { await handle.close(); }
}

async function writeRecord(file, value) {
  await writeAtomicRecord(file, JSON.stringify(value) + '\n');
  await syncParent(file);
}

async function fullTree(root, relative = '', files = []) {
  const dir = path.join(root, relative);
  for (const name of (await readdir(dir)).sort()) {
    const relPath = relative ? relative + '/' + name : name;
    if (relPath === MANIFEST) continue;
    const file = child(root, relPath);
    if ((await inspect(file))?.isDirectory()) await fullTree(root, relPath, files);
    else files.push({ relPath, sha256: await hashFile(file) });
  }
  return files;
}

async function requireFullRuntimeTree(backup, entries) {
  if (!entries.length || !(await inspect(path.join(backup, 'data/user')))?.isDirectory()) {
    throw new Error('Incomplete v1 runtime tree');
  }
}

export async function sealFullSnapshot(backup, runtimeId, snapshotId) {
  const entries = await fullTree(backup);
  // Reject an incomplete copy while it is still owned by the staging attempt.
  await requireFullRuntimeTree(backup, entries);
  await writeRecord(path.join(backup, MANIFEST), {
    kind: V1, formatVersion: 1, runtimeId, snapshotId, entries,
  });
}

export function snapshotIdentity({ backup, kind, formatVersion, snapshotId, manifestSha256 }) {
  return { backup, kind, formatVersion, snapshotId, manifestSha256 };
}

// A manifest-less v1 must contain positive evidence of a full runtime tree.
// A slim data/user directory alone is indistinguishable from a broken v2.
async function legacyTree(backup) {
  if (!(await inspect(path.join(backup, 'data/user')))?.isDirectory()) return false;
  for (const marker of ['data/user/.runtime/clean-shutdown.json', 'data/user/runtime',
    'data/user/logs', 'data/parse_cache', 'data/electron-profile']) {
    const file = path.join(backup, marker);
    await checkParents(file);
    const info = await inspect(file);
    if (marker.endsWith('.json') ? info?.isFile() : info?.isDirectory()) {
      const userEntries = await readdir(path.join(backup, 'data/user'));
      if (userEntries.some(name => !['.runtime', 'runtime', 'logs'].includes(name))) return true;
    }
  }
  return false;
}

export async function inspectUpgradeBackup(backup, expected = {}) {
  backup = path.resolve(backup);
  const snapshotId = path.basename(backup);
  const file = path.join(backup, MANIFEST);
  await checkParents(file);
  const hasIdentity = ['kind', 'formatVersion', 'snapshotId', 'manifestSha256']
    .some(field => expected[field] !== undefined);
  let manifest, manifestSha256;
  const sealed = Boolean(await inspect(file));
  if (sealed) {
    const raw = await readFile(file);
    manifestSha256 = digest(raw);
    manifest = JSON.parse(raw);
  } else {
    if ((hasIdentity && expected.kind !== V1) || !(await legacyTree(backup))) {
      throw new Error('Missing upgrade backup manifest. Full runtime tree not proven.');
    }
    const entries = await fullTree(backup);
    manifest = { kind: V1, formatVersion: 1, snapshotId, entries };
    manifestSha256 = digest(JSON.stringify(manifest));
  }
  const { kind, formatVersion, entries } = manifest ?? {};
  if (!Array.isArray(entries) || !((kind === V2 && formatVersion === 2) ||
      (kind === V1 && formatVersion === 1)) ||
      (manifest.snapshotId !== undefined && manifest.snapshotId !== snapshotId)) {
    throw new Error('Invalid upgrade backup manifest or format');
  }
  const identity = { backup, kind, formatVersion, snapshotId, manifestSha256 };
  if (hasIdentity && Object.keys(identity).some(key => key !== 'backup' && expected[key] !== identity[key])) {
    throw new Error('Upgrade snapshot ID, format or manifest checksum mismatch');
  }
  if (expected.candidate?.runtimeId && manifest.runtimeId && manifest.runtimeId !== expected.candidate.runtimeId) {
    throw new Error('Wrong upgrade runtime for snapshot');
  }
  if (kind === V1) {
    await requireFullRuntimeTree(backup, entries);
    if (JSON.stringify(await fullTree(backup)) !== JSON.stringify(entries)) {
      throw new Error('Incomplete v1 runtime tree');
    }
  } else {
    const targets = new Map();
    for (const entry of entries) {
      if (!['sqlite', 'config'].includes(entry?.kind) || !isHash(entry.sha256)) {
        throw new Error('Invalid core-state-v2 entry');
      }
      const key = entry.scope + '/' + targetKey(child(backup, entry.dataRelPath));
      const prior = targets.get(key);
      if (prior && (prior.sha256 !== entry.sha256 || prior.kind !== entry.kind)) {
        throw new Error('Conflicting upgrade manifest targets');
      }
      targets.set(key, entry);
      if (entry.scope !== 'main') {
        const ws = manifest.external_workspaces?.find(w => 'external:' + w.key === entry.scope);
        if (!ws || !path.isAbsolute(ws.data_root) ||
            targetKey(entry.targetPath) !== targetKey(child(ws.data_root, entry.dataRelPath))) {
          throw new Error('Unregistered external upgrade target');
        }
      }
      const src = child(backup, entry.relPath);
      await checkParents(src);
      const prefix = entry.scope === 'main' ? 'data/' : 'external/' + entry.scope?.slice(9) + '/data/';
      if (entry.relPath !== prefix + entry.dataRelPath ||
          (entry.scope !== 'main' && !/^external:[a-f0-9]{12}$/.test(entry.scope)) ||
          (entry.size !== undefined && Number((await inspect(src))?.size) !== entry.size) ||
          await hashFile(src) !== entry.sha256) {
        throw new Error('Snapshot checksum or path mismatch for ' + entry.relPath);
      }
    }
  }
  return { ...identity, manifest, sealed };
}

async function rollbackTargets(snapshot, runtimeHome) {
  const targets = new Map(), inodes = new Map(), occupied = new Set();
  for (const entry of snapshot.manifest.entries) {
    let root = path.resolve(runtimeHome, 'data');
    if (entry.scope !== 'main') {
      const ws = snapshot.manifest.external_workspaces?.find(w => 'external:' + w.key === entry.scope);
      if (!ws || !path.isAbsolute(ws.data_root) || !(await inspect(ws.data_root))?.isDirectory()) {
        throw new Error('External workspace unavailable');
      }
      root = ws.data_root;
    }
    const target = child(root, entry.dataRelPath);
    if (entry.scope !== 'main' && targetKey(entry.targetPath) !== targetKey(target)) {
      throw new Error('Unexpected external rollback target');
    }
    await checkParents(target);
    const key = targetKey(target);
    const info = await inspect(target);
    const inode = info?.ino ? String(info.dev) + ':' + String(info.ino) : null;
    const prior = targets.get(key) ?? (inode && inodes.get(inode));
    if (prior) {
      if (entry.sha256 !== prior.entry.sha256 || entry.kind !== prior.entry.kind) {
        throw new Error('Conflicting upgrade entries for ' + target);
      }
      continue;
    }
    for (const suffix of suffixes(entry.kind)) {
      if (occupied.has(key + suffix)) throw new Error('Overlapping upgrade targets');
      occupied.add(key + suffix);
    }
    const item = { entry, src: child(snapshot.backup, entry.relPath), target };
    targets.set(key, item);
    if (inode) inodes.set(inode, item);
  }
  return [...targets.values()];
}

async function prepareCopy(src, file, expected, copy, copyId) {
  const current = await hashFile(file);
  if (current === expected) return;
  if (current !== null) throw new Error('Rollback copy changed: ' + file);
  await mkdir(path.dirname(file), { recursive: true, mode: 0o700 });
  const tmp = file + '.' + copyId + '.tmp';
  const prior = await inspect(tmp);
  if (prior && (!prior.isFile() || prior.nlink !== 1n)) throw new Error('Unsafe rollback scratch file');
  const reusable = prior && await hashFile(tmp) === expected;
  if (prior && !reusable) await rm(tmp);
  try {
    if (!reusable) {
      await copy(src, tmp, constants.COPYFILE_EXCL);
      if (await hashFile(tmp) !== expected) throw new Error('Rollback copy checksum mismatch');
    }
    await syncFile(tmp);
    await rename(tmp, file);
    await syncParent(file);
  } catch (error) {
    if (error.code !== 'EEXIST') await rm(tmp, { force: true }).catch(() => {});
    throw error;
  }
}

// Bind the recovery log to the snapshot, not the current wall clock. No path
// from the log is ever used for I/O. Recompute it from the verified manifest.
async function exchange(snapshot, {
  runtimeHome, userRoot, now = Date.now(), copyFileFn = copyFile, renameFn = rename,
}) {
  const items = await rollbackTargets(snapshot, runtimeHome);
  const id = digest(snapshot.snapshotId).slice(0, 24);
  const interruptedDir = path.join(userRoot, 'backups', 'interrupted-' + id);
  const journal = path.join(interruptedDir, 'exchange.json');
  await checkParents(journal);
  await mkdir(interruptedDir, { recursive: true, mode: 0o700 });
  let record;
  if (await inspect(journal)) {
    record = JSON.parse(await readFile(journal, 'utf8'));
    if (record.manifestSha256 !== snapshot.manifestSha256 || record.snapshotId !== snapshot.snapshotId ||
        record.home !== targetKey(runtimeHome) || !['staging', 'switching', 'complete'].includes(record.phase) ||
        (record.copyNonce !== undefined && !isHash(record.copyNonce)) ||
        !Array.isArray(record.files) || record.files.length !== items.length) {
      throw new Error('Rollback journal conflicts with snapshot');
    }
  } else {
    const files = [];
    for (const { target, entry } of items) {
      const original = {};
      for (const suffix of suffixes(entry.kind)) original[suffix] = await hashFile(target + suffix);
      files.push({ target: targetKey(target), original, state: 'pending' });
    }
    record = {
      snapshotId: snapshot.snapshotId, manifestSha256: snapshot.manifestSha256,
      home: targetKey(runtimeHome), phase: 'staging', files, copyNonce: digest(randomUUID()),
    };
    await writeRecord(journal, record);
  }
  for (const [i, item] of items.entries()) {
    const row = record.files[i];
    const { target, entry } = item;
    if (row.target !== targetKey(target) || !['pending', 'switching', 'installed'].includes(row.state) ||
        (record.phase === 'staging' && row.state !== 'pending') ||
        (record.phase === 'complete' && row.state !== 'installed')) {
      throw new Error('Rollback journal target or state mismatch');
    }
    const next = path.join(path.dirname(target), '.lucern-rb-' + id + '-' + i);
    const saved = child(interruptedDir, entry.relPath);
    await checkParents(saved);
    Object.assign(item, { row, next, saved });
    for (const suffix of suffixes(entry.kind)) {
      const before = row.original[suffix];
      if (before !== null && !isHash(before)) throw new Error('Invalid rollback evidence');
      const actual = await hashFile(target + suffix);
      const after = suffix ? null : entry.sha256;
      if (!((row.state !== 'installed' && actual === before) ||
            (row.state !== 'pending' && actual === after))) {
        throw new Error('Live file changed during interrupted upgrade: ' + target + suffix);
      }
      if (record.phase !== 'staging' && await hashFile(saved + suffix) !== before) {
        throw new Error('Interrupted file group is missing or changed');
      }
    }
  }

  // Persist a nonce before the first copy, including for older journals.
  // Only derive a fixed hex suffix. Never glob the workspace for stale files.
  if (!record.copyNonce && record.phase !== 'complete') {
    record.copyNonce = digest(randomUUID());
    await writeRecord(journal, record);
  }
  const copyId = digest(snapshot.manifestSha256 + (record.copyNonce ?? '')).slice(0, 32);
  // All candidates are verified on the target volume before the first live
  // rename. Snapshot the complete old groups (including WAL) before switching.
  for (const { row, entry, src, next, target } of items) {
    if (row.state === 'installed') continue;
    if (row.state === 'switching' && await hashFile(target) === entry.sha256 && !await inspect(next)) continue;
    await prepareCopy(src, next, entry.sha256, copyFileFn, copyId);
  }
  if (record.phase === 'staging') {
    for (const { row, entry, target, saved } of items) {
      for (const suffix of suffixes(entry.kind)) {
        const before = row.original[suffix];
        if (before !== null) await prepareCopy(target + suffix, saved + suffix, before, copyFile, copyId);
        if (await hashFile(target + suffix) !== before) throw new Error('Live group changed during staging');
      }
    }
    record.phase = 'switching';
    await writeRecord(journal, record);
  }

  for (const { row, entry, target, next, saved } of items) {
    if (row.state === 'installed') continue;
    if (row.state === 'pending') {
      row.state = 'switching';
      await writeRecord(journal, record);
    }
    // A crash between rename and its acknowledgement is resolved from both
    // hashes. Sidecars have verified retained copies outside the runtime tree.
    for (const suffix of suffixes(entry.kind).slice(1)) {
      const old = row.original[suffix];
      const live = await hashFile(target + suffix);
      if (live === null) continue;
      if (live !== old || await hashFile(saved + suffix) !== old) throw new Error('SQLite sidecar changed');
      if (await inspect(next + suffix)) throw new Error('Displaced SQLite sidecar already exists');
      await rename(target + suffix, next + suffix);
    }
    if (await inspect(next)) {
      if (await hashFile(next) !== entry.sha256 || await hashFile(target) !== row.original['']) {
        throw new Error('Rollback target or staged candidate changed');
      }
      await renameFn(next, target);
      await syncParent(target);
    }
    if (await hashFile(target) !== entry.sha256) throw new Error('Rollback target checksum mismatch');
    row.state = 'installed';
    await writeRecord(journal, record);
  }

  for (const { entry, target, row, next, saved } of items) {
    if (await hashFile(target) !== entry.sha256) throw new Error('Incomplete upgrade rollback');
    for (const suffix of suffixes(entry.kind).slice(1)) {
      if (await inspect(target + suffix)) throw new Error('Unexpected SQLite sidecar');
      const held = await hashFile(next + suffix);
      if (held !== null) {
        if (held !== row.original[suffix] || await hashFile(saved + suffix) !== held) {
          throw new Error('Unverified displaced SQLite sidecar');
        }
        await rm(next + suffix);
      }
    }
  }
  const rebuildFtsPending = Boolean(snapshot.manifest.rebuild_fts_on_rollback);
  if (record.phase !== 'complete') {
    if (rebuildFtsPending) {
      const marker = path.join(runtimeHome, 'data/user/.runtime/rebuild-fts-pending.json');
      await checkParents(marker);
      await mkdir(path.dirname(marker), { recursive: true });
      await writeRecord(marker, { requestedAt: new Date(now).toISOString(), sourceBackup: snapshot.snapshotId });
    }
    record.phase = 'complete';
    await writeRecord(journal, record);
  }
  return { kind: V2, restoredCount: items.length, interruptedDir, rebuildFtsPending };
}

export async function recoverCoreStateV2Backup(options) {
  const snapshot = await inspectUpgradeBackup(options.backupDir, options.transaction);
  if (snapshot.kind !== V2) throw new Error('Expected core-state-v2 backup');
  return exchange(snapshot, options);
}

export async function recoverUpgradeBackup({ transaction, beforeExchange, ...options }) {
  const { runtimeHome, userRoot } = options;
  if (!transaction.backup || targetKey(path.dirname(transaction.backup)) !== targetKey(path.join(userRoot, 'backups')) ||
      !path.basename(transaction.backup).startsWith('before-')) {
    throw new Error('Invalid upgrade transaction backup');
  }
  const snapshot = await inspectUpgradeBackup(transaction.backup, transaction);
  await beforeExchange?.(snapshotIdentity(snapshot));
  if (snapshot.kind === V2) return exchange(snapshot, options);

  // Only positively identified, complete legacy trees may take this branch.
  const stage = runtimeHome + '.restore-' + randomUUID();
  const previous = runtimeHome + '.interrupted-' + randomUUID();
  await cp(snapshot.backup, stage, { recursive: true, filter: src => src !== path.join(snapshot.backup, MANIFEST) });
  if (JSON.stringify(await fullTree(stage)) !== JSON.stringify(snapshot.manifest.entries)) {
    throw new Error('Legacy restore stage checksum mismatch');
  }
  const hadHome = Boolean(await inspect(runtimeHome));
  if (hadHome) await moveDirectory(runtimeHome, previous);
  try { await moveDirectory(stage, runtimeHome); }
  catch (error) {
    if (hadHome) await moveDirectory(previous, runtimeHome);
    throw error;
  }
  return { kind: V1, interruptedDir: previous };
}
