import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { realpathSync } from 'node:fs';
import { mkdtemp, mkdir, open, readdir, readFile, rm, stat, utimes, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import {
  createSafeUpgradeBackup,
  recoverCoreStateV2Backup,
} from '../src/backup-maintenance.mjs';
import { BackupOrchestrator, sweepStaleRestoreDirs } from '../src/backup-orchestrator.mjs';
import {
  CrashLoopBreaker,
  isQuitSignalArgv,
  resolveQuitFlagAction,
} from '../src/crash-breaker.mjs';
import { runDesktopDiskGc } from '../src/disk-gc.mjs';
import { RotatingLogWriter } from '../src/rotating-log.mjs';

const desktopRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const dtSrcRoot = path.resolve(desktopRoot, '../..');

function detectVenvPython() {
  const venvPy = path.join(dtSrcRoot, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
  for (const candidate of [process.env.WP09_TEST_PYTHON, venvPy, 'python', 'python3'].filter(Boolean)) {
    try {
      execFileSync(candidate, ['-c', 'import sqlite3'], { stdio: 'ignore' });
      return candidate;
    } catch {
      // try next
    }
  }
  throw new Error('Python with sqlite3 is required');
}

test('C-01: core-state-v2 upgrade snapshot + in-place rollback preserves 2GB sparse media inode untouched', async () => {
  const tmpRoot = realpathSync(await mkdtemp(path.join(os.tmpdir(), 'lucern-a2-c01-')));
  try {
    const runtimeHome = path.join(tmpRoot, 'workspace');
    const dataDir = path.join(runtimeHome, 'data');
    const dbPath = path.join(dataDir, 'user', 'chat_history.db');
    const mediaPath = path.join(dataDir, 'user', 'workspace', 'reading', 'book1', 'raw.pdf');
    const settingsPath = path.join(dataDir, 'user', 'settings', 'model_catalog.json');
    await mkdir(path.dirname(dbPath), { recursive: true });
    await mkdir(path.dirname(mediaPath), { recursive: true });
    await mkdir(path.dirname(settingsPath), { recursive: true });

    const pythonPath = detectVenvPython();
    // Check the NTFS flag before extending the file. A normal truncate can
    // reserve 2 GiB and exhaust a Windows runner's remaining free space.
    const fh = await open(mediaPath, 'w');
    try {
      if (process.platform === 'win32') {
        execFileSync(path.join(process.env.SystemRoot, 'System32', 'fsutil.exe'),
          ['sparse', 'setflag', mediaPath], { windowsHide: true });
        execFileSync(pythonPath, ['-c',
          'import os, stat, sys; assert os.stat(sys.argv[1]).st_file_attributes & stat.FILE_ATTRIBUTE_SPARSE_FILE',
          mediaPath], { windowsHide: true });
      }
      await fh.truncate(2 * 1024 * 1024 * 1024);
    } finally {
      await fh.close();
    }
    const mediaStatBefore = await stat(mediaPath);
    assert.equal(mediaStatBefore.size, 2 * 1024 * 1024 * 1024);

    // Create SQLite DB with uncheckpointed WAL frames
    execFileSync(pythonPath, [
      '-c',
      [
        'import os, sqlite3, sys',
        'c = sqlite3.connect(sys.argv[1])',
        'c.execute("PRAGMA journal_mode=WAL")',
        'c.execute("PRAGMA wal_autocheckpoint=0")',
        'c.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT)")',
        'c.execute("INSERT INTO notes (body) VALUES (?)", ("pre-upgrade-state",))',
        'c.commit()',
        'os._exit(0)',
      ].join('\n'),
      dbPath,
    ]);
    await writeFile(settingsPath, '{"api_key":"lucern-vault:v1:12345678:before"}\n', 'utf8');

    const snapshot = await createSafeUpgradeBackup({
      runtimeHome,
      userRoot: tmpRoot,
      runtimeId: 'rt-2.0',
      pythonPath,
      sourcePath: dtSrcRoot,
      keep: 3,
      now: 1700000010000,
      minFreeBytes: 1024,
    });
    assert.equal(snapshot.kind, 'core-state-v2');
    assert.ok(snapshot.totalBytes < 50 * 1024 * 1024, `expected slim snapshot <50MB, got ${snapshot.totalBytes}`);

    // Simulate failed upgrade mutating DB + settings after snapshot
    execFileSync(pythonPath, [
      '-c',
      'import sqlite3, sys; c = sqlite3.connect(sys.argv[1]); c.execute("DELETE FROM notes"); c.commit(); c.close()',
      dbPath,
    ]);
    await writeFile(settingsPath, '{"api_key":"corrupted-by-upgrade"}\n', 'utf8');

    // Run in-place atomic core-state-v2 rollback (ADR-A2 Trap #1)
    const t0 = Date.now();
    const rb = await recoverCoreStateV2Backup({
      backupDir: snapshot.backup,
      runtimeHome,
      userRoot: tmpRoot,
      now: 1700000015000,
    });
    assert.ok(Date.now() - t0 < 5000);
    assert.equal(rb.kind, 'core-state-v2');
    assert.ok(rb.restoredCount >= 2);

    // 2GB media file MUST stay in-place with identical inode & size!
    const mediaStatAfter = await stat(mediaPath);
    assert.equal(mediaStatAfter.ino, mediaStatBefore.ino, '2GB media inode must not change');
    assert.equal(mediaStatAfter.size, mediaStatBefore.size);

    // Restored DB has pre-upgrade row & settings restored verbatim
    const rowBody = execFileSync(pythonPath, [
      '-c',
      'import sqlite3, sys; c = sqlite3.connect(sys.argv[1]); print(c.execute("SELECT body FROM notes").fetchone()[0])',
      dbPath,
    ], { encoding: 'utf8' }).trim();
    assert.equal(rowBody, 'pre-upgrade-state');
    assert.equal(await readFile(settingsPath, 'utf8'), '{"api_key":"lucern-vault:v1:12345678:before"}\n');
  } finally {
    await rm(tmpRoot, { recursive: true, force: true });
  }
});

test('C-08: CrashLoopBreaker applies stratified backoff, trips on 4th failure or 2 fast exits, and resets after 120s healthy', () => {
  let now = 1000;
  const backendBreaker = new CrashLoopBreaker({
    windowMs: 180_000,
    maxFailures: 4,
    backoffsMs: [1000, 2000, 5000, 10000],
    fastExitMs: 10_000,
    maxConsecutiveFastExits: 2,
    healthyResetMs: 120_000,
    clock: () => now,
  });

  // Healthy runtime > 10s between crashes -> 1s, 2s, 5s, then 4th trips breaker
  backendBreaker.markStarted();
  now += 20_000;
  assert.deepEqual(backendBreaker.recordFailure(), { allowRestart: true, delayMs: 1000, failuresInWindow: 1, tripped: false });
  backendBreaker.markStarted();
  now += 20_000;
  assert.deepEqual(backendBreaker.recordFailure(), { allowRestart: true, delayMs: 2000, failuresInWindow: 2, tripped: false });
  backendBreaker.markStarted();
  now += 20_000;
  assert.deepEqual(backendBreaker.recordFailure(), { allowRestart: true, delayMs: 5000, failuresInWindow: 3, tripped: false });
  backendBreaker.markStarted();
  now += 20_000;
  assert.equal(backendBreaker.recordFailure().tripped, true);

  // Healthy uptime >= 120s resets counters
  backendBreaker.markStarted();
  now += 125_000;
  backendBreaker.checkHealthyReset();
  assert.equal(backendBreaker.tripped, false);
  assert.equal(backendBreaker.failures.length, 0);

  // Two consecutive fast cold exits (<10s) trip breaker immediately
  backendBreaker.markStarted();
  now += 2_000;
  assert.equal(backendBreaker.recordFailure().allowRestart, true);
  backendBreaker.markStarted();
  now += 3_000;
  assert.equal(backendBreaker.recordFailure().tripped, true);
});

test('C-10: --quit-if-running avoids before-quit deadlock and Plan B WPF installer enforces graceful quit & layered uninstall', async () => {
  assert.equal(resolveQuitFlagAction({ hasSingleInstanceLock: true, argv: ['Lucern.exe', '--quit-if-running'] }), 'exit-immediately');
  assert.equal(resolveQuitFlagAction({ hasSingleInstanceLock: false, argv: ['Lucern.exe', '--quit-if-running'] }), 'delegate-to-primary');
  assert.equal(resolveQuitFlagAction({ hasSingleInstanceLock: true, argv: ['Lucern.exe'] }), 'normal-boot');
  assert.equal(isQuitSignalArgv(['Lucern.exe', '--quit-if-running']), true);
  assert.equal(isQuitSignalArgv(['Lucern.exe']), false);

  // Verify Plan B WPF LucernSetup.cs & LucernUninstaller.cs enforce GracefulStopLucern (96x500ms = 48s poll + pre-A2 fallback)
  // and layered uninstall preserving workspace\ & model_cache by default
  const setupSrc = await readFile(path.join(desktopRoot, 'platforms/windows-x64/setup-ui/LucernSetup.cs'), 'utf8');
  const uninstSrc = await readFile(path.join(desktopRoot, 'platforms/windows-x64/setup-ui/LucernUninstaller.cs'), 'utf8');
  for (const src of [setupSrc, uninstSrc]) {
    assert.match(src, /GracefulStopLucern/);
    assert.match(src, /--quit-if-running/);
    assert.doesNotMatch(src, /taskkill|_force_kill|TerminateProcess|Process\.Kill/i);
    assert.match(src, /SupportsQuitFlag\(\)\s*\?\s*96\s*:\s*10/);
    assert.match(src, /CreateFileW/);
  }
  assert.match(uninstSrc, /_cbData\s*=\s*new CheckBox[\s\S]*IsChecked\s*=\s*false/);
  assert.match(uninstSrc, /_cbModels\s*=\s*new CheckBox[\s\S]*IsChecked\s*=\s*false/);
  assert.match(uninstSrc, /CleanUserRootCaches/);
  assert.match(uninstSrc, /"runtimes"/);
  assert.match(uninstSrc, /"model_cache"/);

  // Verify window-lifecycle.mjs disposes active modal close-panel when quit triggers (ADR-A2 Trap #2)
  const lifecycleSrc = await readFile(path.join(desktopRoot, 'src/window-lifecycle.mjs'), 'utf8');
  assert.match(lifecycleSrc, /activePanel\.destroy\(\)/);
  assert.match(lifecycleSrc, /onPanelCreated/);
});

test('C-11: RotatingLogWriter bounds runtime.log at <= 40 MiB with redaction, and desktop disk GC cleans runtimes/caches/restores', async () => {
  const tmpRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-a2-c11-'));
  try {
    // 1. RotatingLogWriter with 4 KiB maxBytes x 3 rotated backups -> hard cap <= 16 KiB across all files
    const logPath = path.join(tmpRoot, 'logs', 'runtime.log');
    const writer = new RotatingLogWriter(logPath, {
      maxBytes: 4096,
      maxFiles: 3,
      hardenFile: async () => {},
      hardenDir: async dir => { await mkdir(dir, { recursive: true }); },
    });
    await writer.open();
    for (let i = 0; i < 40; i += 1) {
      await writer.write(`line-${i} secret=sk-proj-AbCdEfGhIjKlMnOpQrStUvWxYz123456 ${'x'.repeat(500)}\n`);
    }
    await writer.close();

    const logFiles = (await readdir(path.dirname(logPath))).filter(f => f.startsWith('runtime.log'));
    assert.ok(logFiles.length <= 4, `expected <=4 rotated files, got ${logFiles.join(', ')}`);
    let totalBytes = 0;
    for (const name of logFiles) {
      const full = path.join(path.dirname(logPath), name);
      const raw = await readFile(full, 'utf8');
      assert.ok(!raw.includes('sk-proj-AbCdEfGhIjKlMnOpQrStUvWxYz123456'), 'secret leaked in rotated log');
      totalBytes += Buffer.byteLength(raw, 'utf8');
    }
    assert.ok(totalBytes <= 4 * 4096 + 1024, `expected bounded log bytes, got ${totalBytes}`);

    // 2. Desktop disk GC keeps strictly active + previous runtimes (plus matching caches) & enforces crashDumps <= 10
    await writeFile(path.join(tmpRoot, 'active.json'), JSON.stringify({ runtimeId: 'rt-12' }), 'utf8');
    await writeFile(path.join(tmpRoot, 'upgrade.json'), JSON.stringify({ phase: 'complete', previous: { runtimeId: 'rt-11' } }), 'utf8');
    for (let i = 1; i <= 12; i += 1) {
      await mkdir(path.join(tmpRoot, 'runtimes', `rt-${i}`), { recursive: true });
      await mkdir(path.join(tmpRoot, 'cache', `rt-${i}`), { recursive: true });
    }
    await mkdir(path.join(tmpRoot, 'crashDumps'), { recursive: true });
    const now = Date.now();
    for (let i = 0; i < 14; i += 1) {
      const dump = path.join(tmpRoot, 'crashDumps', `dump-${i}.dmp`);
      await writeFile(dump, 'DMP', 'utf8');
      const mtime = new Date(now - i * 1000);
      await utimes(dump, mtime, mtime);
    }

    // Also create stale restore dirs (2 previous + 1 orphan stage + 1 aged failed)
    const wsDir = path.join(tmpRoot, 'workspace');
    const orphan = path.join(wsDir, 'data.restore-stage-11111111-1111-1111-1111-111111111111');
    await mkdir(orphan, { recursive: true });
    const yesterday = new Date(now - 2 * 86400000);
    await utimes(orphan, yesterday, yesterday);
    await mkdir(path.join(wsDir, 'data.restore-previous-22222222-2222-2222-2222-222222222222'), { recursive: true });
    await mkdir(path.join(wsDir, 'data.restore-previous-33333333-3333-3333-3333-333333333333'), { recursive: true });

    const gc = await runDesktopDiskGc({ userRoot: tmpRoot, runtimeHome: wsDir, now });
    assert.deepEqual((await readdir(path.join(tmpRoot, 'runtimes'))).sort(), ['rt-11', 'rt-12']);
    assert.deepEqual((await readdir(path.join(tmpRoot, 'cache'))).sort(), ['rt-11', 'rt-12']);
    assert.equal(gc.crashes.keptCount, 10);
    assert.equal((await readdir(wsDir)).filter(n => n.startsWith('data.restore-stage-')).length, 0);
    assert.equal((await readdir(wsDir)).filter(n => n.startsWith('data.restore-previous-')).length, 1);

    // 3. BackupOrchestrator.complete('committed') retains strictly 1 previous restore dir (Trap #7)
    const orchRoot = path.join(tmpRoot, 'orch');
    const dataDir = path.join(orchRoot, 'data');
    const profileDir = path.join(orchRoot, 'profile');
    await mkdir(dataDir, { recursive: true });
    await mkdir(profileDir, { recursive: true });
    await writeFile(path.join(dataDir, 'f.txt'), 'v1');
    const flow = new BackupOrchestrator({
      dataDir,
      profileDir,
      chooseArchive: async () => 'x.zip',
      confirm: async () => true,
      prepare: async (_f, stage) => { await mkdir(stage); await writeFile(path.join(stage, 'f.txt'), 'v2'); return { profile: 'full', files: 1, refill_fields: [] }; },
      detach: async () => {},
      stop: async () => {},
      start: async () => {},
      checkHealth: async () => ({ ok: true, databases: 1 }),
      attach: async () => {},
      scheduleIndexRebuild: async () => {},
      showCredentialNotice: async () => {},
    });
    await flow.restore();
    await flow.restore();
    const prevDirs = (await readdir(orchRoot)).filter(n => n.startsWith('data.restore-previous-'));
    assert.equal(prevDirs.length, 1, `expected strictly 1 previous restore dir, got ${prevDirs.length}`);
    const swept = await sweepStaleRestoreDirs(orchRoot, path.join(profileDir, 'restore-transaction.json'), {
      now: Date.now() + 8 * 24 * 3600 * 1000,
    });
    assert.equal(swept.removed.length, 1);
  } finally {
    await rm(tmpRoot, { recursive: true, force: true });
  }
});

test('A4 protects in-memory runtimes on first launch and skips GC on unreadable metadata', async t => {
  const userRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-gc-'));
  t.after(() => rm(userRoot, { recursive: true, force: true }));
  const protectedRuntimeIds = ['builtin', 'rollback', 'candidate'];
  for (const dir of ['cache', 'runtimes']) {
    for (const id of protectedRuntimeIds) await mkdir(path.join(userRoot, dir, id), { recursive: true });
  }
  await runDesktopDiskGc({ userRoot, protectedRuntimeIds });
  for (const bad of ['{', 'null', '{}']) {
    await writeFile(path.join(userRoot, 'active.json'), bad);
    const { runtimes } = await runDesktopDiskGc({ userRoot });
    assert.equal(runtimes.skippedReason, 'unreadable_metadata');
  }
  for (const dir of ['cache', 'runtimes']) {
    assert.deepEqual((await readdir(path.join(userRoot, dir))).sort(), [...protectedRuntimeIds].sort());
  }
});

test('B2 incomplete and inconsistent reports cannot authorize writable launch', async () => {
  const { validatePreflightReport } = await import('../src/runtime.mjs');
  const report = { schema: 'lucern.preflight.v1', status: 'healthy', checked_dbs: 1, complete: true,
    blocked: [], safe_mode_required: false, incidents: [], readonly_schema: false, cloud_sync_paths: [] };
  assert.equal(validatePreflightReport(report), report);
  for (const invalid of [null, {}, { ...report, complete: false }, { ...report, safe_mode_required: true },
    { ...report, status: 'busy_or_inaccessible' }, { ...report, blocked: [{}] }]) {
    assert.throws(() => validatePreflightReport(invalid), /incomplete/);
  }
});
