import { readdir, readFile, rm, stat, truncate } from 'node:fs/promises';
import path from 'node:path';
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

async function dirSizeBytes(target) {
  let total = 0;
  let entries;
  try {
    entries = await readdir(target, { withFileTypes: true });
  } catch {
    return 0;
  }
  for (const entry of entries) {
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

/**
 * Prune backups/interrupted-* (keep latest 1, expire > 7d) and core-state-v2 before-* (keep latest 3).
 * Legacy v1 runtimeHome.interrupted-* directories are NEVER silently deleted.
 */
export async function gcUpgradeBackups(userRoot, { now = Date.now(), keepV2 = 3 } = {}) {
  const backupsDir = path.join(userRoot, 'backups');
  const entries = await readdir(backupsDir, { withFileTypes: true }).catch(() => []);
  const v2Snapshots = [];
  const interrupted = [];
  for (const entry of entries) {
    if (!entry.isDirectory()) continue;
    const full = path.join(backupsDir, entry.name);
    const info = await stat(full).catch(() => null);
    if (!info) continue;
    if (entry.name.startsWith('before-')) {
      const manifest = await readJsonSafe(path.join(full, 'backup-manifest.json'));
      if (manifest?.kind === 'core-state-v2') {
        v2Snapshots.push({ name: entry.name, full, mtimeMs: info.mtimeMs });
      }
    } else if (entry.name.startsWith('interrupted-')) {
      interrupted.push({ name: entry.name, full, mtimeMs: info.mtimeMs });
    }
  }
  v2Snapshots.sort((a, b) => b.mtimeMs - a.mtimeMs || b.name.localeCompare(a.name));
  interrupted.sort((a, b) => b.mtimeMs - a.mtimeMs || b.name.localeCompare(a.name));

  const removed = [];
  for (const stale of v2Snapshots.slice(keepV2)) {
    await rm(stale.full, { recursive: true, force: true });
    removed.push(stale.name);
  }
  for (let i = 0; i < interrupted.length; i += 1) {
    if (i >= 1 || now - interrupted[i].mtimeMs > 7 * DAY_MS) {
      await rm(interrupted[i].full, { recursive: true, force: true });
      removed.push(interrupted[i].name);
    }
  }
  return { removed };
}

/**
 * Inspect Electron partition HTTP/Code caches and clear when over quota (preserving cookies/IndexedDB).
 */
export async function gcElectronPartitionCaches(
  userRoot,
  { freeBytes = Infinity, clearPartitionCache = async () => {} } = {},
) {
  const partitionsDir = path.join(userRoot, 'Partitions');
  const entries = await readdir(partitionsDir, { withFileTypes: true }).catch(() => []);
  const cleared = [];
  const lowDisk = freeBytes < 5 * GB;
  let videoBytes = 0;
  const videoPartitions = [];

  for (const entry of entries) {
    if (!entry.isDirectory()) continue;
    const cacheDirs = [
      path.join(partitionsDir, entry.name, 'Cache'),
      path.join(partitionsDir, entry.name, 'Code Cache'),
    ];
    let size = 0;
    for (const dir of cacheDirs) size += await dirSizeBytes(dir);
    if (entry.name === 'persist_deeptutor') {
      if (size > 300 * MB || (lowDisk && size > 64 * MB)) {
        await clearPartitionCache('persist:deeptutor');
        cleared.push('persist:deeptutor');
      }
    } else if (entry.name.startsWith('persist_learning-video-')) {
      videoBytes += size;
      videoPartitions.push('persist:' + entry.name.slice('persist_'.length));
    }
  }
  if (videoPartitions.length && (videoBytes > 400 * MB || (lowDisk && videoBytes > 64 * MB))) {
    for (const partition of videoPartitions) {
      await clearPartitionCache(partition);
      cleared.push(partition);
    }
  }
  return { cleared, videoBytes };
}

export async function runDesktopDiskGc({
  userRoot,
  runtimeHome = path.join(userRoot, 'workspace'),
  protectedRuntimeIds = [],
  now = Date.now(),
  freeBytes = Infinity,
  clearPartitionCache = async () => {},
} = {}) {
  const journal = path.join(userRoot, 'restore-transaction.json');
  return withRestoreGcLease(runtimeHome, journal, async sweep => {
    const runtimes = await gcRuntimesAndCaches(userRoot, { now, protectedRuntimeIds });
    if (runtimes.skippedReason) return { runtimes };
    const crashes = await gcCrashDumps(userRoot, { now });
    const backups = await gcUpgradeBackups(userRoot, { now });
    const restores = await sweep({ now, freeBytes });
    const partitions = await gcElectronPartitionCaches(userRoot, { freeBytes, clearPartitionCache });
    return { runtimes, crashes, backups, restores, partitions };
  });
}
