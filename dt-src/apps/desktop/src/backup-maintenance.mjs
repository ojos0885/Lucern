import { createHash } from 'node:crypto';
import { execFile } from 'node:child_process';
import { copyFile, cp, mkdir, readdir, readFile, rename, rm, stat, unlink, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { promisify } from 'node:util';

const execFileAsync = promisify(execFile);

const SQLITE_EXTENSIONS = new Set(['.sqlite3', '.sqlite', '.db']);
const SKIP_DIRS = new Set(['node_modules', '.git', '__pycache__', '.venv', 'backups']);

export async function findSqliteDatabases(rootDir, out = []) {
  let entries;
  try {
    entries = await readdir(rootDir, { withFileTypes: true });
  } catch (error) {
    if (error?.code === 'ENOENT' || error?.code === 'ENOTDIR') return out;
    throw error;
  }
  for (const entry of entries) {
    const fullPath = path.join(rootDir, entry.name);
    if (entry.isDirectory()) {
      if (SKIP_DIRS.has(entry.name)) continue;
      await findSqliteDatabases(fullPath, out);
    } else if (entry.isFile()) {
      const ext = path.extname(entry.name).toLowerCase();
      if (SQLITE_EXTENSIONS.has(ext)) out.push(fullPath);
    }
  }
  return out;
}

/**
 * Flush SQLite WAL journals (`PRAGMA wal_checkpoint(TRUNCATE)`) across every
 * database under `rootDir` before copying an upgrade backup so snapshots never
 * contain torn WAL frames.
 */
export async function checkpointSqliteDatabases(
  rootDir,
  { pythonPath = '', execFileFn = execFileAsync, timeoutMs = 15000 } = {},
) {
  const databases = await findSqliteDatabases(rootDir);
  if (!databases.length) return { checked: 0, checkpointed: 0, errors: [] };
  if (!pythonPath) return { checked: databases.length, checkpointed: 0, errors: ['Missing bundled Python for SQLite checkpoint'] };
  const script = [
    'import json, sqlite3, sys',
    'ok, errs = 0, []',
    'for db_path in sys.argv[1:]:',
    '  conn = None',
    '  try:',
    '    conn = sqlite3.connect(db_path, timeout=5.0)',
    '    busy, frames, written = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()',
    '    if busy != 0:',
    '      raise RuntimeError(f"checkpoint busy ({written}/{frames} frames)")',
    '    ok += 1',
    '  except Exception as exc:',
    '    errs.append(f"{db_path}: {exc}")',
    '  finally:',
    '    if conn is not None:',
    '      try: conn.close()',
    '      except Exception: pass',
    'print(json.dumps({"checkpointed": ok, "errors": errs}))',
  ].join('\n');
  try {
    const { stdout } = await execFileFn(pythonPath, ['-c', script, ...databases], {
      timeout: timeoutMs,
      windowsHide: true,
    });
    const parsed = JSON.parse(stdout);
    if (!Number.isInteger(parsed.checkpointed) || !Array.isArray(parsed.errors)) {
      throw new Error('Incomplete SQLite checkpoint result');
    }
    return {
      checked: databases.length,
      checkpointed: parsed.checkpointed,
      errors: parsed.errors,
    };
  } catch (error) {
    return {
      checked: databases.length,
      checkpointed: 0,
      errors: [error instanceof Error ? error.message : String(error)],
    };
  }
}

function parseBackupTimestamp(name, fallbackMs) {
  const match = /-(\d{10,})$/.exec(name);
  if (match) {
    const value = Number(match[1]);
    if (Number.isFinite(value)) return value;
  }
  return fallbackMs;
}

/**
 * Retain only the newest `keep` (default 2) `before-*` upgrade backup folders
 * so repeated desktop updates never bloat user storage silently.
 */
export async function pruneUpgradeBackups(backupsDir, keep = 2) {
  let entries;
  try {
    entries = await readdir(backupsDir, { withFileTypes: true });
  } catch (error) {
    if (error?.code === 'ENOENT') return { kept: [], removed: [] };
    throw error;
  }
  const snapshots = [];
  for (const entry of entries) {
    if (!entry.isDirectory() || !entry.name.startsWith('before-')) continue;
    const fullPath = path.join(backupsDir, entry.name);
    const info = await stat(fullPath).catch(() => null);
    snapshots.push({
      name: entry.name,
      fullPath,
      sortKey: parseBackupTimestamp(entry.name, info?.mtimeMs ?? 0),
    });
  }
  snapshots.sort((a, b) => b.sortKey - a.sortKey || b.name.localeCompare(a.name));
  const maxKeep = Math.max(0, Number(keep) || 0);
  const kept = snapshots.slice(0, maxKeep).map(item => item.name);
  const removed = [];
  for (const stale of snapshots.slice(maxKeep)) {
    await rm(stale.fullPath, { recursive: true, force: true, maxRetries: 3, retryDelay: 100 });
    removed.push(stale.name);
  }
  return { kept, removed };
}

async function sha256File(filePath) {
  const hash = createHash('sha256');
  hash.update(await readFile(filePath));
  return hash.digest('hex');
}

/**
 * In-place atomic rollback for `core-state-v2` snapshots (ADR-A2 §3.1, Trap #1).
 * Never renames or copies the 15GB runtimeHome directory; verifies every snapshot
 * SHA-256 first, moves only affected live files to `backups/interrupted-<ts>/`,
 * removes stale SQLite sidecars, and atomically swaps each entry into place.
 */
export async function recoverCoreStateV2Backup({ backupDir, runtimeHome, userRoot, now = Date.now() }) {
  const manifestPath = path.join(backupDir, 'backup-manifest.json');
  const manifest = JSON.parse(await readFile(manifestPath, 'utf8'));
  if (manifest?.formatVersion !== 2 || manifest?.kind !== 'core-state-v2' || !Array.isArray(manifest.entries)) {
    throw new Error('Invalid core-state-v2 backup manifest');
  }
  const resolvedHome = path.resolve(runtimeHome);
  const resolvedBackup = path.resolve(backupDir);

  // 1. Verify every snapshot entry checksum BEFORE mutating any live file.
  const verified = [];
  for (const entry of manifest.entries) {
    const src = path.resolve(resolvedBackup, entry.relPath);
    if (!src.startsWith(resolvedBackup + path.sep)) {
      throw new Error(`Unsafe snapshot path: ${entry.relPath}`);
    }
    const actualHash = await sha256File(src);
    if (actualHash !== entry.sha256) {
      throw new Error(`Snapshot checksum mismatch for ${entry.relPath}`);
    }
    const target = entry.scope === 'main'
      ? path.resolve(resolvedHome, 'data', entry.dataRelPath)
      : path.resolve(entry.targetPath);
    if (entry.scope === 'main' && !target.startsWith(path.join(resolvedHome, 'data') + path.sep)) {
      throw new Error(`Unsafe rollback target: ${entry.dataRelPath}`);
    }
    verified.push({ entry, src, target });
  }

  const interruptedDir = path.join(userRoot, 'backups', `interrupted-${now}`);
  await mkdir(interruptedDir, { recursive: true });

  // 2. Move affected live files aside, purge SQLite WAL/SHM/journal sidecars, atomic rename back.
  let restoredCount = 0;
  for (const { entry, src, target } of verified) {
    const targetStat = await stat(target).catch(error => (error.code === 'ENOENT' ? null : Promise.reject(error)));
    if (targetStat) {
      const displaced = path.join(interruptedDir, entry.relPath);
      await mkdir(path.dirname(displaced), { recursive: true });
      await rename(target, displaced).catch(async () => {
        await copyFile(target, displaced);
        await unlink(target);
      });
    }
    if (entry.kind === 'sqlite') {
      for (const suffix of ['-wal', '-shm', '-journal']) {
        await unlink(`${target}${suffix}`).catch(error => {
          if (error.code !== 'ENOENT') throw error;
        });
      }
    }
    await mkdir(path.dirname(target), { recursive: true });
    const tmp = `${target}.lucern-rb-${now}.tmp`;
    await copyFile(src, tmp);
    await rename(tmp, target);
    restoredCount += 1;
  }

  if (manifest.rebuild_fts_on_rollback) {
    const marker = path.join(resolvedHome, 'data', 'user', '.runtime', 'rebuild-fts-pending.json');
    await mkdir(path.dirname(marker), { recursive: true });
    await writeFile(
      marker,
      JSON.stringify({ requestedAt: new Date(now).toISOString(), sourceBackup: path.basename(resolvedBackup) }, null, 2) + '\n',
      'utf8',
    );
  }
  return {
    kind: 'core-state-v2',
    restoredCount,
    interruptedDir,
    rebuildFtsPending: Boolean(manifest.rebuild_fts_on_rollback),
  };
}

export async function createSafeUpgradeBackup({
  runtimeHome,
  userRoot,
  runtimeId,
  pythonPath = '',
  sourcePath = '',
  keep = 3,
  now = Date.now(),
  minFreeBytes,
  execFileFn = execFileAsync,
}) {
  const backupsDir = path.join(userRoot, 'backups');
  if (sourcePath) {
    if (!pythonPath) {
      throw new Error('Missing bundled Python for core-state-v2 upgrade snapshot');
    }
    const args = [
      '-X', 'utf8',
      '-m', 'deeptutor.services.backup.upgrade_snapshot',
      '--home', runtimeHome,
      '--user-root', userRoot,
      '--runtime-id', runtimeId,
      '--now', String(now),
      ...(minFreeBytes !== undefined ? ['--min-free-bytes', String(minFreeBytes)] : []),
    ];
    const env = {
      ...process.env,
      PYTHONPATH: sourcePath,
      PYTHONNOUSERSITE: '1',
      PYTHONUTF8: '1',
    };
    const { stdout } = await execFileFn(pythonPath, args, {
      timeout: 120000,
      windowsHide: true,
      maxBuffer: 4 * 1024 * 1024,
      env,
    });
    const parsed = JSON.parse(stdout);
    const pruned = await pruneUpgradeBackups(backupsDir, keep);
    return { ...parsed, pruned };
  }

  // Fallback path when no sourcePath is supplied (legacy direct checkpoint callers).
  const backup = path.join(backupsDir, `before-${runtimeId}-${now}`);
  const checkpoint = await checkpointSqliteDatabases(runtimeHome, { pythonPath, execFileFn });
  if (checkpoint.errors.length || checkpoint.checkpointed !== checkpoint.checked) {
    throw new Error(`SQLite checkpoint failed (${checkpoint.checkpointed}/${checkpoint.checked}): ${checkpoint.errors.join('; ')}`);
  }
  await mkdir(backupsDir, { recursive: true });
  await cp(runtimeHome, backup, { recursive: true });
  const pruned = await pruneUpgradeBackups(backupsDir, keep);
  return { backup, checkpoint, pruned };
}
