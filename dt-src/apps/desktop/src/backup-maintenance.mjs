import { inspectUpgradeBackup, sealFullSnapshot, snapshotIdentity, targetKey } from './upgrade-rollback.mjs';
export { recoverCoreStateV2Backup, recoverUpgradeBackup, snapshotIdentity, targetKey } from './upgrade-rollback.mjs';
import { buildIsolatedPythonEnv } from './python-env.mjs';
import { checkedDirectory, moveDirectory } from './private-paths.mjs';
import { execFile } from 'node:child_process';
import { cp, lstat, mkdir, mkdtemp, readdir, readFile, rm, rmdir, stat } from 'node:fs/promises';
import path from 'node:path';
import { promisify } from 'node:util';

const run = promisify(execFile);
const execFileAsync = (python, args, options) => run(python, ['-B', ...args], options);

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
      env: buildIsolatedPythonEnv(process.env),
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

// The Electron process can run disk GC between publication and upgrade.json.
// Pin that short window as well as the durable transaction reference.
const newest = new Map();
const publishing = new Set();

export async function pruneUpgradeBackups(backupsDir, keep = 2, { pinned = [] } = {}) {
  let entries;
  try { entries = await readdir(backupsDir, { withFileTypes: true }); }
  catch (error) {
    if (error?.code === 'ENOENT') return { kept: [], removed: [] };
    throw error;
  }
  const pins = new Set([...pinned, newest.get(targetKey(backupsDir))].filter(Boolean).map(targetKey));
  const before = entries.filter(e => e.isDirectory() && e.name.startsWith('before-'));
  const stop = { kept: before.map(e => e.name), removed: [], blocked: true };
  let pending = false;
  const protectInterrupted = new Set();
  const metadata = async file => {
    try {
      const value = JSON.parse(await readFile(file, 'utf8'));
      if (!value || typeof value.phase !== 'string') throw new Error('Invalid transaction');
      return value;
    } catch (error) {
      if (error.code === 'ENOENT') return null;
      throw error;
    }
  };
  try {
    const tx = await metadata(path.join(path.dirname(backupsDir), 'upgrade.json'));
    if (tx?.backup) pins.add(targetKey(tx.backup));
    if (tx?.snapshotId) pins.add(targetKey(path.join(backupsDir, tx.snapshotId)));
    pending = !!tx && !['complete', 'recovered'].includes(tx.phase);
    if (pending && !tx.backup && !tx.snapshotId) return stop;
    for (const entry of entries) {
      if (!entry.isDirectory() || !entry.name.startsWith('interrupted-')) continue;
      const record = await metadata(path.join(backupsDir, entry.name, 'exchange.json'));
      if (record && record.phase !== 'complete') {
        if (!record.snapshotId) return stop;
        pins.add(targetKey(path.join(backupsDir, record.snapshotId)));
        protectInterrupted.add(entry.name);
      }
    }
  } catch {
    // Unreadable references cannot give GC permission to remove any snapshot.
    return stop;
  }

  const snapshots = [];
  for (const entry of before) {
    const full = path.join(backupsDir, entry.name);
    const info = await stat(full);
    const pinned = pins.has(targetKey(full)) || publishing.has(targetKey(full));
    let valid = false, empty = false;
    try {
      const checked = await inspectUpgradeBackup(full);
      valid = checked.sealed && checked.manifest.entries.length > 0;
    } catch {
      // Damaged or unrecognized data is retained for manual inspection.
      // Empty legacy placeholders may fill spare slots but never displace a valid copy.
      empty = (await readdir(full)).length === 0;
    }
    snapshots.push({ name: entry.name, full, valid, pinned, empty,
      time: parseBackupTimestamp(entry.name, info.mtimeMs) });
  }
  snapshots.sort((a, b) => Number(b.pinned) - Number(a.pinned) || Number(b.valid) - Number(a.valid)
    || b.time - a.time || b.name.localeCompare(a.name));
  const budget = Math.max(1, Math.floor(Number(keep) || 0));
  const kept = [], removed = [];
  let count = 0, verified = 0;
  for (const item of snapshots) {
    const newestBackup = newest.get(targetKey(backupsDir));
    const justPublished = (newestBackup !== undefined && targetKey(newestBackup) === targetKey(item.full))
      || publishing.has(targetKey(item.full));
    if (item.pinned || justPublished || !verified || count < budget || (!item.valid && !item.empty)) {
      kept.push(item.name);
      if (item.valid) { verified++; count++; }
      else if (item.empty) count++;
      continue;
    }
    if (item.empty) await rmdir(item.full);
    else await rm(item.full, { recursive: true, force: true, maxRetries: 3, retryDelay: 100 });
    removed.push(item.name);
  }
  return { kept, removed, pending, protectInterrupted };
}

async function finishSnapshot(backupsDir, result, keep) {
  // A bundled older builder may return only kind and formatVersion. Bind
  // the actual verified bytes on creation, never synthesize a missing manifest.
  const expected = result.snapshotId === undefined && result.manifestSha256 === undefined ? {} : result;
  const verified = await inspectUpgradeBackup(result.backup, expected);
  if (result.kind && result.kind !== verified.kind) throw new Error('Unexpected upgrade snapshot kind');
  newest.set(targetKey(backupsDir), verified.backup);
  const pruned = await pruneUpgradeBackups(backupsDir, keep, { pinned: [verified.backup] });
  return { ...result, ...snapshotIdentity(verified), pruned: { kept: pruned.kept, removed: pruned.removed } };
}

export async function createSafeUpgradeBackup(options) {
  const { userRoot, runtimeId, now = Date.now() } = options;
  if (!runtimeId || /[\\/:]/.test(runtimeId) || !Number.isSafeInteger(now)) throw new Error('Invalid snapshot ID');
  const key = targetKey(path.join(userRoot, 'backups', `before-${runtimeId}-${now}`));
  if (publishing.has(key)) throw new Error('Upgrade snapshot already being created');
  publishing.add(key);
  try { return await createSnapshot({ ...options, now }); }
  finally { publishing.delete(key); }
}

async function createSnapshot({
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
    const env = buildIsolatedPythonEnv(process.env, {
      PYTHONPATH: sourcePath,
    });
    const { stdout } = await execFileFn(pythonPath, args, {
      timeout: 120000,
      windowsHide: true,
      maxBuffer: 4 * 1024 * 1024,
      env,
    });
    const parsed = JSON.parse(stdout);
    if (targetKey(parsed.backup) !== targetKey(path.join(backupsDir, `before-${runtimeId}-${now}`))
        || parsed.kind !== 'core-state-v2' || parsed.formatVersion !== 2) {
      throw new Error('Unexpected upgrade snapshot identity');
    }
    return finishSnapshot(backupsDir, parsed, keep);
  }

  // Fallback path when no sourcePath is supplied (legacy direct checkpoint callers).
  const backup = path.join(backupsDir, `before-${runtimeId}-${now}`);
  await checkedDirectory(runtimeHome);
  const checkpoint = await checkpointSqliteDatabases(runtimeHome, { pythonPath, execFileFn });
  if (checkpoint.errors.length || checkpoint.checkpointed !== checkpoint.checked) {
    throw new Error(`SQLite checkpoint failed (${checkpoint.checkpointed}/${checkpoint.checked}): ${checkpoint.errors.join('; ')}`);
  }
  await mkdir(await checkedDirectory(backupsDir), { recursive: true });
  // An interrupted attempt may have left a full or partial tree behind.
  // Never merge it into this snapshot or remove another attempt's files.
  const staging = await mkdtemp(path.join(backupsDir, '.staging-'));
  const identity = await lstat(await checkedDirectory(staging), { bigint: true });
  async function ownsStaging() {
    const current = await lstat(await checkedDirectory(staging), { bigint: true });
    return current.isDirectory() && current.dev === identity.dev && current.ino === identity.ino;
  }
  try {
    for (const name of await readdir(await checkedDirectory(runtimeHome))) {
      await cp(path.join(runtimeHome, name), path.join(staging, name), {
        recursive: true, force: false, errorOnExist: true,
      });
    }
    if (!await ownsStaging()) throw new Error('Upgrade staging directory changed during copy');
    await sealFullSnapshot(staging, runtimeId, path.basename(backup));
    if (!await ownsStaging()) throw new Error('Upgrade staging directory changed during sealing');
    await moveDirectory(staging, backup, { commitFile: 'backup-manifest.json' });
  } catch (error) {
    if (await ownsStaging().catch(() => false)) {
      await rm(staging, { recursive: true, force: true, maxRetries: 3 }).catch(() => {});
    }
    throw error;
  }
  return finishSnapshot(backupsDir, { backup, checkpoint }, keep);
}
