import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { mkdtemp, mkdir, readdir, rm, stat, symlink, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {
  HEAVY_LOCAL_ASR_PACKAGES,
  resolveDesktopBundleProfile,
} from '../src/bundle-profile.mjs';
import {
  createSafeUpgradeBackup,
  pruneUpgradeBackups,
} from '../src/backup-maintenance.mjs';
import { adjustViewZoom, reloadViewSafely } from '../src/view-zoom.mjs';

function detectPython() {
  const candidates = [
    process.env.WP09_TEST_PYTHON,
    'python',
    'python3',
  ].filter(Boolean);
  for (const candidate of candidates) {
    try {
      execFileSync(candidate, ['-c', 'import sqlite3'], { stdio: 'ignore' });
      return candidate;
    } catch {
      // try next
    }
  }
  throw new Error('SQLite checkpoint tests require Python with sqlite3');
}

test('WP-09: resolveDesktopBundleProfile defaults to lean (excluding heavy local ASR/AV) and supports opt-in full', () => {
  const lean = resolveDesktopBundleProfile(['node', 'build-runtime.mjs'], {});
  assert.equal(lean.name, 'lean');
  assert.equal(lean.includeLocalAsr, false);
  for (const pkg of HEAVY_LOCAL_ASR_PACKAGES) {
    assert.ok(lean.excludedPackages.includes(pkg), `expected ${pkg} excluded in lean`);
  }

  const viaFlag = resolveDesktopBundleProfile(['node', 'build-runtime.mjs', '--include-local-asr'], {});
  assert.equal(viaFlag.name, 'full');
  assert.equal(viaFlag.includeLocalAsr, true);
  assert.deepEqual(viaFlag.excludedPackages, []);

  const viaProfile = resolveDesktopBundleProfile(['node', 'build-runtime.mjs', '--profile', 'full'], {});
  assert.equal(viaProfile.includeLocalAsr, true);

  const viaEnv = resolveDesktopBundleProfile(['node', 'build-runtime.mjs'], {
    LUCERN_DESKTOP_INCLUDE_LOCAL_ASR: '1',
  });
  assert.equal(viaEnv.includeLocalAsr, true);
});

test('WP-09: adjustViewZoom and reloadViewSafely guard null/destroyed WebContentsView and clamp zoom', () => {
  assert.equal(adjustViewZoom(null, 0.5), null);
  assert.equal(adjustViewZoom(undefined, -0.5), null);
  assert.equal(adjustViewZoom({ webContents: null }, 'reset'), null);
  assert.equal(reloadViewSafely(null), false);

  let destroyedZoom = 0;
  const destroyedView = {
    webContents: {
      isDestroyed: () => true,
      getZoomLevel: () => { throw new Error('must not be called when destroyed'); },
      setZoomLevel: v => { destroyedZoom = v; },
      reload: () => { throw new Error('must not reload when destroyed'); },
    },
  };
  assert.equal(adjustViewZoom(destroyedView, 0.5), null);
  assert.equal(reloadViewSafely(destroyedView), false);
  assert.equal(destroyedZoom, 0);

  let zoom = 0;
  let reloaded = false;
  const liveView = {
    webContents: {
      isDestroyed: () => false,
      getZoomLevel: () => zoom,
      setZoomLevel: v => { zoom = v; },
      reload: () => { reloaded = true; },
    },
  };
  assert.equal(adjustViewZoom(liveView, 0.5), 0.5);
  assert.equal(adjustViewZoom(liveView, 10), 5);
  assert.equal(adjustViewZoom(liveView, -20), -3);
  assert.equal(adjustViewZoom(liveView, 'reset'), 0);
  assert.equal(reloadViewSafely(liveView), true);
  assert.equal(reloaded, true);
});

test('WP-09: createSafeUpgradeBackup runs SQLite WAL checkpoint and retains strictly the latest 2 backups', async () => {
  const tmpRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-wp09-'));
  try {
    const runtimeHome = path.join(tmpRoot, 'workspace');
    const dbDir = path.join(runtimeHome, 'data', 'user');
    await mkdir(dbDir, { recursive: true });
    const dbPath = path.join(dbDir, 'practice.sqlite3');

    const pythonPath = detectPython();
    execFileSync(pythonPath, [
      '-c',
      [
        'import os, sqlite3, sys',
        'conn = sqlite3.connect(sys.argv[1])',
        'conn.execute("PRAGMA journal_mode=WAL")',
        'conn.execute("PRAGMA wal_autocheckpoint=0")',
        'conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, body TEXT)")',
        'conn.execute("INSERT INTO items (body) VALUES (?)", ("lucern-wal-data-" * 200,))',
        'conn.commit()',
        '# Exit without closing so SQLite leaves real uncheckpointed frames in the -wal file',
        'os._exit(0)',
      ].join('\n'),
      dbPath,
    ]);
    // Ensure a non-empty WAL exists before backup checkpointing.
    const walPath = `${dbPath}-wal`;
    assert.ok(existsSync(walPath), 'expected -wal file before checkpoint');
    assert.ok((await stat(walPath)).size > 0, 'expected non-empty -wal before checkpoint');

    // Pre-populate 3 older backup folders to verify pruning keeps strictly 2 total.
    const backupsDir = path.join(tmpRoot, 'backups');
    await mkdir(path.join(backupsDir, 'before-rt1-1700000001000'), { recursive: true });
    await mkdir(path.join(backupsDir, 'before-rt2-1700000002000'), { recursive: true });
    await mkdir(path.join(backupsDir, 'before-rt3-1700000003000'), { recursive: true });

    const result = await createSafeUpgradeBackup({
      runtimeHome,
      userRoot: tmpRoot,
      runtimeId: 'rt4',
      pythonPath,
      keep: 2,
      now: 1700000004000,
    });

    assert.equal(result.checkpoint.checkpointed, 1);
    assert.deepEqual(result.checkpoint.errors, []);
    if (existsSync(walPath)) {
      assert.equal((await stat(walPath)).size, 0, 'WAL must be truncated after checkpoint');
    }
    // Verify the copied DB inside backup contains the committed row intact!
    const copiedDb = path.join(result.backup, 'data', 'user', 'practice.sqlite3');
    const count = execFileSync(pythonPath, [
      '-c',
      'import sqlite3, sys; c = sqlite3.connect(sys.argv[1]); print(c.execute("SELECT COUNT(*) FROM items").fetchone()[0])',
      copiedDb,
    ], { encoding: 'utf8' }).trim();
    assert.equal(count, '1');

    const remaining = (await readdir(backupsDir)).sort();
    assert.deepEqual(remaining, [
      'before-rt3-1700000003000',
      'before-rt4-1700000004000',
    ]);
    assert.equal(result.pruned.removed.length, 2);

    // Calling prune directly when already at limit is a safe no-op.
    const secondPrune = await pruneUpgradeBackups(backupsDir, 2);
    assert.deepEqual(secondPrune.removed, []);
  } finally {
    await rm(tmpRoot, { recursive: true, force: true });
  }
});

for (const missing of ['user directory', 'files']) {
  test(`incomplete v1 workspace without ${missing} never occupies the final backup path`, async t => {
    const userRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-stage-incomplete-'));
    t.after(() => rm(userRoot, { recursive: true, force: true }));
    const runtimeHome = path.join(userRoot, 'workspace');
    const runtimeId = 'incomplete';
    const now = 1700000007000;
    const snapshot = `before-${runtimeId}-${now}`;
    const backups = path.join(userRoot, 'backups');
    const options = { userRoot, runtimeHome, runtimeId, now };
    const userDir = path.join(runtimeHome, 'data/user');
    if (missing === 'user directory') {
      await mkdir(runtimeHome);
      await writeFile(path.join(runtimeHome, 'config.txt'), 'keep');
    } else {
      await mkdir(userDir, { recursive: true });
    }

    await assert.rejects(createSafeUpgradeBackup(options), /Incomplete v1 runtime tree/);
    assert.deepEqual(await readdir(backups), []);
    await mkdir(userDir, { recursive: true });
    await writeFile(path.join(userDir, 'notes.txt'), 'recovered');
    const result = await createSafeUpgradeBackup(options);
    assert.equal(result.backup, path.join(backups, snapshot));
    assert.deepEqual(await readdir(path.join(result.backup, 'data/user')), ['notes.txt']);
  });
}

test('a retry cannot publish stale files from a power-interrupted staging directory', async t => {
  const userRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-stage-retry-'));
  t.after(() => rm(userRoot, { recursive: true, force: true }));
  const runtimeHome = path.join(userRoot, 'workspace');
  const runtimeId = 'retry';
  const now = 1700000005000;
  const snapshot = `before-${runtimeId}-${now}`;
  const backups = path.join(userRoot, 'backups');
  const interrupted = path.join(backups, '.staging-' + snapshot);
  await mkdir(interrupted, { recursive: true });
  await mkdir(path.join(runtimeHome, 'data/user'), { recursive: true });
  await writeFile(path.join(interrupted, 'stale.txt'), 'incomplete backup');
  await writeFile(path.join(runtimeHome, 'data/user/current.txt'), 'current');

  const saved = await createSafeUpgradeBackup({ userRoot, runtimeHome, runtimeId, now });
  assert.equal(saved.backup, path.join(backups, snapshot));
  assert.deepEqual((await readdir(saved.backup)).sort(), ['backup-manifest.json', 'data']);
  assert.deepEqual(await readdir(path.join(saved.backup, 'data/user')), ['current.txt']);
  assert.deepEqual(await readdir(interrupted), ['stale.txt']);
  assert.deepEqual((await readdir(backups)).sort(), ['.staging-' + snapshot, snapshot]);
});

test('a redirected runtime root cannot populate an upgrade staging directory', async t => {
  const userRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-stage-redirect-'));
  t.after(() => rm(userRoot, { recursive: true, force: true }));
  const runtimeHome = path.join(userRoot, 'workspace');
  const other = path.join(userRoot, 'unrelated');
  await mkdir(path.join(other, 'data/user'), { recursive: true });
  await writeFile(path.join(other, 'data/user/db.sqlite'), 'unchanged');
  await symlink(other, runtimeHome, 'junction');
  let spawned = false;
  await assert.rejects(createSafeUpgradeBackup({
    userRoot, runtimeHome, runtimeId: 'redirect', pythonPath: 'unused',
    execFileFn: async () => { spawned = true; throw new Error('unexpected checkpoint'); },
  }), /link/i);
  assert.equal(spawned, false);
  assert.equal(existsSync(path.join(userRoot, 'backups')), false);
});

test('a failed publish frees its own staging copy and preserves an existing snapshot', async t => {
  const userRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-stage-blocked-'));
  t.after(() => rm(userRoot, { recursive: true, force: true }));
  const runtimeHome = path.join(userRoot, 'workspace');
  const runtimeId = 'blocked';
  const now = 1700000006000;
  const snapshot = `before-${runtimeId}-${now}`;
  const backups = path.join(userRoot, 'backups');
  const existing = path.join(backups, snapshot);
  await mkdir(existing, { recursive: true });
  await mkdir(path.join(runtimeHome, 'data/user'), { recursive: true });
  await writeFile(path.join(existing, 'previous.txt'), 'only copy');
  await writeFile(path.join(runtimeHome, 'data/user/retry.txt'), 'pending');

  await assert.rejects(createSafeUpgradeBackup({ userRoot, runtimeHome, runtimeId, now }));
  assert.deepEqual(await readdir(existing), ['previous.txt']);
  assert.deepEqual(await readdir(backups), [snapshot]);
  assert.deepEqual(await readdir(path.join(runtimeHome, 'data/user')), ['retry.txt']);
});

test('upgrade stops before copying or pruning when a WAL checkpoint is busy', async () => {
  const tmpRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-wal-busy-'));
  try {
    const runtimeHome = path.join(tmpRoot, 'workspace');
    const backups = path.join(tmpRoot, 'backups');
    await mkdir(runtimeHome);
    await mkdir(path.join(backups, 'before-good-1700000000000'), { recursive: true });
    const dbPath = path.join(runtimeHome, 'learning.sqlite3');
    await writeFile(dbPath, '');
    const options = { runtimeHome, userRoot: tmpRoot, runtimeId: 'candidate', keep: 1 };
    await assert.rejects(createSafeUpgradeBackup(options), /Missing bundled Python/);

    // An open read transaction pins the WAL and makes SQLite return SQLITE_BUSY
    // in the result row without throwing an exception.
    const pinReader = [
      'import sqlite3, sys',
      'writer = sqlite3.connect(sys.argv[1])',
      'writer.execute("PRAGMA journal_mode=WAL")',
      'writer.execute("CREATE TABLE notes (id INTEGER)")',
      'reader = sqlite3.connect(sys.argv[1])',
      'reader.execute("BEGIN")',
      'reader.execute("SELECT * FROM notes").fetchall()',
      'writer.execute("INSERT INTO notes VALUES (1)")',
      'writer.commit()',
    ].join('\n');
    const execFileFn = async (python, [flag, script, ...dbs], options) => ({
      stdout: execFileSync(python, [flag, pinReader + '\n' + script, ...dbs], { ...options, encoding: 'utf8' }),
    });
    await assert.rejects(
      createSafeUpgradeBackup({ ...options, pythonPath: detectPython(), execFileFn }),
      /checkpoint busy/,
    );
    assert.deepEqual(await readdir(backups), ['before-good-1700000000000']);
  } finally {
    await rm(tmpRoot, { recursive: true, force: true });
  }
});
