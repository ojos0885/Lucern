import { lstat, readdir, readFile, rm, stat, statfs, truncate } from 'node:fs/promises';
import path from 'node:path';
import { pruneUpgradeBackups } from './backup-maintenance.mjs';
import { withRuntimeLease } from './bundles.mjs';
import { withRestoreGcLease } from './backup-orchestrator.mjs';

const DAY_MS = 24 * 60 * 60 * 1000;
const MB = 1024 * 1024;
const GB = 1024 * 1024 * 1024;

async function readJsonSafe(filePath) {
  try {
    const data = JSON.parse(await readFile(filePath, 'utf8'));
    if (!data || typeof data !== 'object' || Array.isArray(data)) throw new Error('Invalid GC metadata');
    return data;
  } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw error;
  }
}

async function readCacheDirectory(target) {
  try {
    // The cache root can itself be a junction even if its parent is not.
    if (!(await lstat(target)).isDirectory()) return [];
    return await readdir(target, { withFileTypes: true });
  } catch {
    return [];
  }
}

async function dirSizeBytes(target) {
  let total = 0;
  for (const entry of await readCacheDirectory(target)) {
    const full = path.join(target, entry.name);
    if (entry.isDirectory()) total += await dirSizeBytes(full);
    else if (entry.isFile()) {
      const info = await stat(full).catch(() => null);
      if (info) total += info.size;
    }
  }
  return total;
}

const normalize = id => process.platform === 'win32' ? id.toLowerCase() : id;

async function protectedRuntimes(userRoot, protectedRuntimeIds) {
  let active, staging, upgrade;
  const validId = id => typeof id === 'string' && id.trim().length > 0;
  try {
    upgrade = await readJsonSafe(path.join(userRoot, 'upgrade.json'));
    active = await readJsonSafe(path.join(userRoot, 'active.json'));
    staging = await readJsonSafe(path.join(userRoot, 'staging-runtime.json'));
    if ((active && !validId(active.runtimeId)) || (upgrade && !validId(upgrade.phase)) ||
        (upgrade?.previous != null && !validId(upgrade.previous.runtimeId)) ||
        (upgrade?.candidate != null && !validId(upgrade.candidate.runtimeId)) ||
        (staging && !validId(staging.stagingRuntimeId ?? staging.manifest?.runtimeId ?? staging.runtimeId))) {
      throw new Error('Missing runtime metadata');
    }
  } catch {
    return { skippedReason: 'unreadable_metadata' };
  }
  if (upgrade && !['complete', 'recovered'].includes(upgrade.phase)) {
    return { skippedReason: 'upgrade_in_progress' };
  }
  const keepIds = new Set(
    [
      ...protectedRuntimeIds,
      active?.runtimeId,
      upgrade?.previous?.runtimeId,
      upgrade?.candidate?.runtimeId,
      staging?.stagingRuntimeId, staging?.manifest?.runtimeId, staging?.runtimeId,
    ].filter(validId).map(normalize),
  );
  return { keepIds };
}

export function gcRuntimesAndCaches(userRoot, options = {}) {
  return withRuntimeLease(userRoot, () => sweepRuntimes(userRoot, options), () => ({
    removedRuntimes: [], removedCaches: [], skippedReason: 'runtime_in_progress',
  }));
}

async function sweepRuntimes(userRoot, { now = Date.now(), protectedRuntimeIds = [] }) {
  const removedRuntimes = [];
  const removedCaches = [];
  const initial = await protectedRuntimes(userRoot, protectedRuntimeIds);
  if (initial.skippedReason) return { removedRuntimes, removedCaches, skippedReason: initial.skippedReason };
  async function removeIfUnowned(entry, full, removed) {
    // Boot can also publish its previous/current pointers while a sweep runs.
    if (initial.keepIds.has(normalize(entry.name))) return;
    const current = await protectedRuntimes(userRoot, protectedRuntimeIds);
    if (current.skippedReason || current.keepIds.has(normalize(entry.name))) return;
    await rm(full, { recursive: true, force: true });
    removed.push(entry.name);
  }

  const runtimesDir = path.join(userRoot, 'runtimes');
  const runtimeEntries = await readdir(runtimesDir, { withFileTypes: true }).catch(() => []);
  for (const entry of runtimeEntries) {
    if (!entry.isDirectory()) continue;
    const full = path.join(runtimesDir, entry.name);
    if (entry.name.startsWith('.install-') || entry.name.endsWith('.installing')) {
      const info = await stat(full).catch(() => null);
      if (!info || now - info.mtimeMs < DAY_MS) continue;
    }
    await removeIfUnowned(entry, full, removedRuntimes);
  }

  const cacheDir = path.join(userRoot, 'cache');
  const cacheEntries = await readdir(cacheDir, { withFileTypes: true }).catch(() => []);
  for (const entry of cacheEntries) {
    await removeIfUnowned(entry, path.join(cacheDir, entry.name), removedCaches);
  }
  return { removedRuntimes, removedCaches };
}

/**
 * Enforce crashDumps quota (<= 10 files, <= 50 MiB total, <= 30 days) and 2 MiB python-crash.log cap.
 */
export async function gcCrashDumps(
  userRoot,
  { now = Date.now(), maxFiles = 10, maxTotalBytes = 50 * MB, maxAgeDays = 30 } = {},
) {
  const removed = [];
  const dumpsDir = path.join(userRoot, 'crashDumps');
  const files = [];
  async function walk(dir) {
    const entries = await readdir(dir, { withFileTypes: true }).catch(() => []);
    for (const entry of entries) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) await walk(full);
      else if (entry.isFile()) {
        const info = await stat(full).catch(() => null);
        if (info) files.push({ full, name: entry.name, size: info.size, mtimeMs: info.mtimeMs });
      }
    }
  }
  await walk(dumpsDir);
  files.sort((a, b) => b.mtimeMs - a.mtimeMs);
  const maxAgeMs = maxAgeDays * DAY_MS;
  let totalBytes = 0;
  let keptCount = 0;
  for (const file of files) {
    const expired = now - file.mtimeMs > maxAgeMs;
    const overCount = keptCount >= maxFiles;
    const overBytes = totalBytes + file.size > maxTotalBytes;
    if (expired || overCount || overBytes) {
      await rm(file.full, { force: true });
      removed.push(file.name);
    } else {
      keptCount += 1;
      totalBytes += file.size;
    }
  }

  const pyCrash = path.join(userRoot, 'logs', 'python-crash.log');
  const pyStat = await stat(pyCrash).catch(() => null);
  if (pyStat && pyStat.size > 2 * MB) {
    await truncate(pyCrash, 2 * MB).catch(() => {});
  }
  return { removed, keptCount, totalBytes };
}

/** Use the same verified retention policy as snapshot creation. */
export async function gcUpgradeBackups(userRoot, { now = Date.now(), keepV2 = 3, pinned = [] } = {}) {
  const backupsDir = path.join(userRoot, 'backups');
  const result = await pruneUpgradeBackups(backupsDir, keepV2, { pinned });
  const { removed } = result;
  if (result.blocked || result.pending) return { removed };
  const interrupted = [];
  const entries = await readdir(backupsDir, { withFileTypes: true }).catch(error => {
    if (error.code === 'ENOENT') return [];
    throw error;
  });
  for (const entry of entries) {
    if (!entry.isDirectory() || !entry.name.startsWith('interrupted-') ||
        result.protectInterrupted?.has(entry.name)) continue;
    const full = path.join(backupsDir, entry.name);
    const info = await stat(full);
    interrupted.push({ name: entry.name, full, mtimeMs: info.mtimeMs });
  }
  interrupted.sort((a, b) => b.mtimeMs - a.mtimeMs || b.name.localeCompare(a.name));
  for (let i = 0; i < interrupted.length; i += 1) {
    if (i >= 1 || now - interrupted[i].mtimeMs > 7 * DAY_MS) {
      await rm(interrupted[i].full, { recursive: true, force: true });
      removed.push(interrupted[i].name);
    }
  }
  return { removed };
}

async function cacheVolumeLow(userRoot) {
  try {
    const { bavail, bsize } = await statfs(userRoot);
    return Number.isSafeInteger(bavail) && bavail >= 0 && Number.isSafeInteger(bsize) &&
      bsize > 0 && bavail * bsize < 5 * GB;
  } catch {
    return false; // Keep normal quotas if the volume is unavailable.
  }
}

/**
 * Inspect Electron partition HTTP/Code caches and clear when over quota (preserving cookies/IndexedDB).
 */
export async function gcElectronPartitionCaches(
  userRoot,
  { freeBytes, clearPartitionCache = async () => {} } = {},
) {
  const partitionsDir = path.join(userRoot, 'Partitions');
  const cleared = [];
  let coreBytes = 0;
  let videoBytes = 0;
  const videoPartitions = [];
  const directories = new Map();

  for (const entry of await readCacheDirectory(partitionsDir)) {
    if (!entry.isDirectory()) continue;
    // Electron strips "persist:" on disk. Use the prefixed alias only if the
    // native directory is absent, so stale caches cannot trigger a live clear.
    const folder = normalize(entry.name);
    const name = folder.replace(/^persist_/, '');
    if (name !== 'deeptutor' && !/^learning-video-[a-f0-9]{24}$/.test(name)) continue;
    if (folder === name || !directories.has(name)) directories.set(name, entry.name);
  }
  for (const [name, folder] of directories) {
    const root = path.join(partitionsDir, folder);
    const size = await dirSizeBytes(path.join(root, 'Cache')) + await dirSizeBytes(path.join(root, 'Code Cache'));
    if (name === 'deeptutor') {
      coreBytes = size;
    } else {
      videoBytes += size;
      videoPartitions.push('persist:' + name);
    }
  }
  const lowDisk = (coreBytes > 64 * MB || videoBytes > 64 * MB) &&
    (freeBytes === undefined ? await cacheVolumeLow(userRoot) : freeBytes < 5 * GB);
  const pending = videoBytes > 400 * MB || (lowDisk && videoBytes > 64 * MB) ? videoPartitions : [];
  if (coreBytes > 300 * MB || (lowDisk && coreBytes > 64 * MB)) pending.unshift('persist:deeptutor');
  if (!pending.length) return { cleared, videoBytes };

  // One budget for the batch. A stuck network service must not indefinitely
  // block restore, and a late result must not launch further work.
  let timer;
  const timeout = new Promise(resolve => { timer = setTimeout(() => resolve(false), 2000); });
  try {
    for (const partition of pending) {
      try {
        const done = Promise.resolve(clearPartitionCache(partition)).then(() => true);
        if (!await Promise.race([done, timeout])) break;
        cleared.push(partition);
      } catch { /* A busy cache does not prevent clearing the next session. */ }
    }
  } finally { clearTimeout(timer); }
  return { cleared, videoBytes };
}

export async function runDesktopDiskGc({
  userRoot,
  runtimeHome = path.join(userRoot, 'workspace'),
  protectedRuntimeIds = [],
  now = Date.now(),
  freeBytes,
  clearPartitionCache = async () => {},
} = {}) {
  const journal = path.join(userRoot, 'restore-transaction.json');
  return withRestoreGcLease(runtimeHome, journal, async sweep => {
    const runtimes = await gcRuntimesAndCaches(userRoot, { now, protectedRuntimeIds });
    if (runtimes.skippedReason) return { runtimes };
    const crashes = await gcCrashDumps(userRoot, { now });
    const backups = await gcUpgradeBackups(userRoot, { now });
    // Automatic volume measurement is for disposable HTTP caches only.
    const restores = await sweep({ now, freeBytes: freeBytes ?? Infinity });
    const partitions = await gcElectronPartitionCaches(userRoot, { freeBytes, clearPartitionCache });
    return { runtimes, crashes, backups, restores, partitions };
  });
}
