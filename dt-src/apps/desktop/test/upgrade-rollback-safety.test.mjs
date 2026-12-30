import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync } from 'node:fs';
import fs from 'node:fs/promises';
import { copyFile, mkdir, mkdtemp, readFile, readdir, rename, rm, stat, writeFile } from 'node:fs/promises';
import { syncBuiltinESMExports } from 'node:module';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import {
  createSafeUpgradeBackup, pruneUpgradeBackups, recoverCoreStateV2Backup,
  recoverUpgradeBackup, snapshotIdentity,
} from '../src/backup-maintenance.mjs';
import { canonicalizeWin32Path } from '../src/upgrade-rollback.mjs';
import { BackupOrchestrator } from '../src/backup-orchestrator.mjs';
import { gcUpgradeBackups } from '../src/disk-gc.mjs';

const dt = fileURLToPath(new URL('../../../', import.meta.url));
function detectPython() {
  const venvPy = path.join(dt, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
  for (const candidate of [process.env.WP09_TEST_PYTHON, venvPy, 'python', 'python3'].filter(Boolean)) {
    try {
      execFileSync(candidate, ['-c', 'import sqlite3'], { stdio: 'ignore' });
      return candidate;
    } catch {
      // try next
    }
  }
  return venvPy;
}
const python = detectPython();
const py = (script, ...args) => execFileSync(python, ['-B', '-c', script, ...args], { encoding: 'utf8' }).trim();
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const read = file => readFile(file, 'utf8');
const suffixes = ['', '-wal', '-shm', '-journal'];

async function write(file, bytes) {
  await mkdir(path.dirname(file), { recursive: true });
  await writeFile(file, bytes);
}

async function fixture(t) {
  const userRoot = await mkdtemp(path.join(os.tmpdir(), 'p2-'));
  t.after(() => rm(userRoot, { recursive: true, force: true }));
  const runtimeHome = path.join(userRoot, 'workspace');
  const data = path.join(runtimeHome, 'data/user');
  const backups = path.join(userRoot, 'backups');
  await write(path.join(data, 'not-in-snapshot.pdf'), 'retain');
  return { userRoot, runtimeHome, data, backups };
}

async function snapshot(ctx, now = 1700000000000) {
  const snapshotId = 'before-rt-' + now;
  const backup = path.join(ctx.backups, snapshotId);
  const entries = [];
  for (const name of ['a.db', 'b.db']) {
    const relPath = 'data/user/' + name;
    const bytes = 'old-' + name;
    await write(path.join(backup, relPath), bytes);
    entries.push({
      relPath, dataRelPath: 'user/' + name, kind: 'sqlite', scope: 'main',
      size: bytes.length, sha256: sha(bytes),
    });
  }
  const manifest = { kind: 'core-state-v2', formatVersion: 2, runtimeId: 'rt', snapshotId, entries };
  const file = path.join(backup, 'backup-manifest.json');
  await write(file, JSON.stringify(manifest));
  const transaction = { phase: 'testing', ...snapshotIdentity({
    ...manifest, backup, manifestSha256: sha(await readFile(file)),
  }) };
  return { backup, file, manifest, transaction };
}

async function liveGroups(ctx) {
  for (const name of ['a.db', 'b.db']) {
    for (const suffix of suffixes) await write(path.join(ctx.data, name + suffix), 'new-' + name + suffix);
  }
}

async function checkGroups(dir) {
  for (const name of ['a.db', 'b.db']) {
    for (const suffix of suffixes) assert.equal(await read(path.join(dir, name + suffix)), 'new-' + name + suffix);
  }
}

for (const fault of ['missing', 'truncated', 'unknown', 'identity', 'digest', 'untyped-slim']) {
  test('A04: refuse ' + fault + ' before opening the runtime tree for exchange', async t => {
    const ctx = await fixture(t);
    const { transaction, manifest, file } = await snapshot(ctx);
    await liveGroups(ctx);
    const inode = (await stat(ctx.runtimeHome)).ino;
    if (fault === 'untyped-slim') {
      for (const key of ['kind', 'formatVersion', 'snapshotId', 'manifestSha256']) delete transaction[key];
    }
    if (fault === 'missing' || fault === 'untyped-slim') await rm(file);
    if (fault === 'truncated') await write(file, '{"kind":');
    if (fault === 'unknown') {
      await write(file, JSON.stringify({ ...manifest, formatVersion: 9 }));
      transaction.manifestSha256 = sha(await readFile(file));
    }
    if (fault === 'identity') transaction.snapshotId = 'before-different-1700000000000';
    if (fault === 'digest') await write(file, JSON.stringify(manifest, null, 2));
    let entered = false;
    await assert.rejects(recoverUpgradeBackup({
      ...ctx, transaction, beforeExchange: () => { entered = true; },
    }));
    assert.equal(entered, false);
    assert.equal((await stat(ctx.runtimeHome)).ino, inode);
    assert.equal(await read(path.join(ctx.data, 'not-in-snapshot.pdf')), 'retain');
    await checkGroups(ctx.data);
    assert.deepEqual(await readdir(ctx.backups), [path.basename(transaction.backup)]);
  });
}

test('A04: positively identified legacy runtime can be restored without a manifest', async t => {
  const ctx = await fixture(t);
  const backup = path.join(ctx.backups, 'before-legacy-1700000000000');
  await write(path.join(backup, 'data/user/.runtime/clean-shutdown.json'), '{"clean":true}');
  await write(path.join(backup, 'data/user/content.txt'), 'old');
  const result = await recoverUpgradeBackup({ ...ctx, transaction: { phase: 'testing', backup } });
  assert.equal(result.kind, 'runtime-home-v1');
  assert.equal(await read(path.join(ctx.data, 'content.txt')), 'old');
  assert.equal(await read(path.join(result.interruptedDir, 'data/user/not-in-snapshot.pdf')), 'retain');
});

test('A05: creator and disk GC pin this snapshot plus the unfinished transaction across clock rollback', async t => {
  const ctx = await fixture(t);
  const pending = await snapshot(ctx, 1600000000000);
  await write(path.join(ctx.userRoot, 'upgrade.json'), JSON.stringify(pending.transaction));
  for (const now of [2100000000000, 2200000000000, 2300000000000]) await snapshot(ctx, now);
  const corrupt = await snapshot(ctx, 2400000000000);
  await write(path.join(corrupt.backup, 'data/user/a.db'), 'bad');
  await write(path.join(ctx.data, 'settings/system.json'), '{}');
  const latest = await createSafeUpgradeBackup({
    ...ctx, runtimeId: 'rt', pythonPath: python, sourcePath: dt, now: 1700000000000,
    minFreeBytes: 1, keep: 3,
  });
  assert.equal(latest.snapshotId, 'before-rt-1700000000000');
  assert.equal(latest.manifestSha256, sha(await readFile(path.join(latest.backup, 'backup-manifest.json'))));
  assert.equal(latest.pruned.removed.length, 2);
  assert.ok(existsSync(path.join(ctx.backups, 'before-rt-2300000000000')));
  await gcUpgradeBackups(ctx.userRoot, { keepV2: 0 });
  for (const dir of [pending.backup, latest.backup]) assert.ok(existsSync(path.join(dir, 'backup-manifest.json')));
  assert.ok(existsSync(corrupt.backup));
});

test('A05: a damaged newer entry cannot displace the only verified snapshot', async t => {
  const ctx = await fixture(t);
  const good = await snapshot(ctx);
  const damaged = await snapshot(ctx, 2300000000000);
  await write(damaged.file, '{');
  await pruneUpgradeBackups(ctx.backups, 0);
  await gcUpgradeBackups(ctx.userRoot, { keepV2: 0 });
  assert.ok(existsSync(good.backup));
});

function interruptJournal(t, name, step) {
  const failure = Object.assign(new Error('injected ' + step), { code: step === 'rename' ? 'EPERM' : 'ENOSPC' });
  const originalOpen = fs.open;
  const originalRename = fs.rename;
  let injected = false;
  t.mock.method(fs, 'open', async (file, ...args) => {
    const handle = await originalOpen(file, ...args);
    if (step !== 'rename' && !injected && path.basename(file).startsWith(name + '.') && args[0] === 'wx') {
      const write = handle.writeFile.bind(handle);
      handle[step] = async () => {
        injected = true;
        if (step === 'writeFile') await write('{');
        throw failure;
      };
    }
    return handle;
  });
  t.mock.method(fs, 'rename', async (from, to) => {
    if (step === 'rename' && !injected && path.basename(to) === name) {
      injected = true;
      throw failure;
    }
    return originalRename(from, to);
  });
  syncBuiltinESMExports();
  t.after(() => { t.mock.restoreAll(); syncBuiltinESMExports(); });
  return failure;
}

for (const step of ['writeFile', 'sync', 'rename']) {
  test('failed restore journal ' + step + ' retains the previous phase without temporary files', async t => {
    const ctx = await fixture(t);
    const profileDir = path.join(ctx.userRoot, 'profile');
    const restore = new BackupOrchestrator({ dataDir: path.dirname(ctx.data), profileDir });
    const tx = { id: 'f9c930b3-3826-4e1f-81fa-e904a3341ce2' };
    await restore.journalPhase(tx, 'preparing');
    const name = path.basename(restore.journal);
    const fault = interruptJournal(t, name, step);
    await assert.rejects(restore.journalPhase(tx, 'draining'), error => error === fault);
    assert.equal(tx.phase, 'preparing');
    assert.deepEqual(JSON.parse(await read(restore.journal)), tx);
    assert.deepEqual(await readdir(profileDir), [name]);
    await restore.journalPhase(tx, 'draining');
    assert.equal(JSON.parse(await read(restore.journal)).phase, 'draining');
  });

  test('failed upgrade journal ' + step + ' leaves no partial record and permits clean re-entry', async t => {
    const ctx = await fixture(t);
    const { transaction } = await snapshot(ctx);
    await liveGroups(ctx);
    const fault = interruptJournal(t, 'exchange.json', step);
    await assert.rejects(recoverUpgradeBackup({ ...ctx, transaction }), error => error === fault);
    await checkGroups(ctx.data);
    const dir = path.join(ctx.backups, (await readdir(ctx.backups)).find(n => n.startsWith('interrupted-')));
    assert.deepEqual(await readdir(dir), []);
    const result = await recoverUpgradeBackup({ ...ctx, transaction });
    assert.equal(result.interruptedDir, dir);
    assert.equal(JSON.parse(await read(path.join(dir, 'exchange.json'))).phase, 'complete');
    await checkGroups(path.join(dir, 'data/user'));
  });
}

for (const fault of ['partial-copy', 'copied', 'renamed']) {
  test('power loss in an upgrade worker after ' + fault + ' can resume without orphan copies', async t => {
    const ctx = await fixture(t);
    const { transaction } = await snapshot(ctx);
    await liveGroups(ctx);
    const id = sha(transaction.snapshotId).slice(0, 24);
    const other = path.join(ctx.data, '.lucern-rb-' + id + '-0.0123456789abcdef0123456789abcdef.tmp');
    await write(other, 'not part of this attempt');
    const module = new URL('../src/upgrade-rollback.mjs', import.meta.url);
    const worker = spawnSync(process.execPath, ['--input-type=module', '-e', `
      import { recoverUpgradeBackup } from ${JSON.stringify(module.href)};
      import { writeFile, copyFile, rename } from 'node:fs/promises';
      const options = JSON.parse(process.argv[1]);
      const fault = process.argv[2];
      await recoverUpgradeBackup({
        ...options,
        async copyFileFn(from, to, flags) {
          if (fault === 'partial-copy') await writeFile(to, 'incomplete', { flag: 'wx' });
          else await copyFile(from, to, flags);
          if (fault !== 'renamed') process.exit(73);
        },
        async renameFn(from, to) {
          await rename(from, to);
          process.exit(73);
        },
      });
    `, JSON.stringify({ ...ctx, transaction }), fault], { encoding: 'utf8', windowsHide: true, timeout: 15000 });
    assert.equal(worker.status, 73, worker.error?.message ?? worker.stderr);
    if (fault !== 'renamed') await checkGroups(ctx.data);
    const result = await recoverUpgradeBackup({
      ...ctx, transaction,
      copyFileFn: async (from, ...args) => {
        if (fault === 'copied') assert.notEqual(path.basename(from), 'a.db', 'reuse the verified copy');
        await copyFile(from, ...args);
      },
    });
    await checkGroups(path.join(result.interruptedDir, 'data/user'));
    assert.equal(await read(other), 'not part of this attempt');
    assert.deepEqual((await readdir(ctx.data)).filter(n => n.startsWith('.lucern-rb-')), [path.basename(other)]);
    for (const name of ['a.db', 'b.db']) assert.equal(await read(path.join(ctx.data, name)), 'old-' + name);
    assert.equal(JSON.parse(await read(path.join(result.interruptedDir, 'exchange.json'))).phase, 'complete');
  });
}

test('rollback scratch refuses a hard link and a malformed journal nonce before exchanging data', async t => {
  const ctx = await fixture(t);
  const { transaction } = await snapshot(ctx);
  await liveGroups(ctx);
  let scratch;
  const note = path.join(ctx.data, 'not-in-snapshot.pdf');
  await assert.rejects(recoverUpgradeBackup({
    ...ctx, transaction,
    copyFileFn: async (_from, to) => {
      scratch = to;
      await fs.link(note, scratch);
      throw Object.assign(new Error('concurrent file'), { code: 'EEXIST' });
    },
  }), { code: 'EEXIST' });
  await assert.rejects(recoverUpgradeBackup({ ...ctx, transaction }), /Unsafe rollback scratch/);
  assert.equal(await read(scratch), 'retain');
  await rm(scratch);
  const dir = (await readdir(ctx.backups)).find(n => n.startsWith('interrupted-'));
  const journal = path.join(ctx.backups, dir, 'exchange.json');
  const record = JSON.parse(await read(journal));
  record.copyNonce = '../not-in-snapshot.pdf';
  await write(journal, JSON.stringify(record));
  await assert.rejects(recoverUpgradeBackup({ ...ctx, transaction }), /journal conflicts/);
  await checkGroups(ctx.data);
  // A valid recovery journal written by an earlier version has no copy nonce.
  delete record.copyNonce;
  await write(journal, JSON.stringify(record));
  await recoverUpgradeBackup({ ...ctx, transaction });
  assert.equal(JSON.parse(await read(journal)).phase, 'complete');
  assert.equal(await read(note), 'retain');
});

for (const fault of ['copy', 'rename', 'lost-ack']) {
  test('A11: second ' + fault + ' fault retains main and sidecars, blocks launch and resumes', async t => {
    const ctx = await fixture(t);
    const { transaction } = await snapshot(ctx);
    await liveGroups(ctx);
    const tx = path.join(ctx.userRoot, 'upgrade.json');
    await write(tx, JSON.stringify(transaction));
    let launches = 0;
    async function boot(hooks) {
      const request = JSON.parse(await read(tx));
      const result = await recoverUpgradeBackup({ ...ctx, transaction: request, ...hooks });
      await write(tx, JSON.stringify({ ...request, phase: 'recovered' }));
      launches++;
      return result;
    }
    let copied = 0, renamed = 0;
    await assert.rejects(boot({
      copyFileFn: async (...args) => {
        if (++copied === 2 && fault === 'copy') throw new Error('copy failure');
        await copyFile(...args);
      },
      renameFn: async (src, dst) => {
        assert.equal(copied, 2);
        if (++renamed === 2 && fault === 'rename') throw new Error('rename failure');
        await rename(src, dst);
        if (renamed === 2 && fault === 'lost-ack') throw new Error('lost-ack failure');
      },
    }), new RegExp(fault + ' failure'));
    assert.equal(launches, 0);
    assert.equal(JSON.parse(await read(tx)).phase, 'testing');
    const dir = path.join(ctx.backups, (await readdir(ctx.backups)).find(n => n.startsWith('interrupted-')));
    const log = path.join(dir, 'exchange.json');
    assert.equal(JSON.parse(await read(log)).phase, fault === 'copy' ? 'staging' : 'switching');
    if (fault === 'copy') await checkGroups(ctx.data);
    else await checkGroups(path.join(dir, 'data/user'));
    await gcUpgradeBackups(ctx.userRoot, { now: 4102444800000, keepV2: 0 });
    assert.ok(existsSync(log));
    const result = await boot({ now: 1710000000000 });
    assert.equal(result.interruptedDir, dir);
    assert.equal(launches, 1);
    assert.equal(JSON.parse(await read(log)).phase, 'complete');
    await checkGroups(path.join(dir, 'data/user'));
    for (const name of ['a.db', 'b.db']) {
      assert.equal(await read(path.join(ctx.data, name)), 'old-' + name);
      for (const suffix of suffixes.slice(1)) assert.equal(existsSync(path.join(ctx.data, name + suffix)), false);
    }
    await recoverUpgradeBackup({ ...ctx, transaction });
    assert.equal((await readdir(ctx.backups)).filter(n => n.startsWith('interrupted-')).length, 1);
    await write(path.join(ctx.data, 'a.db'), 'later');
    await assert.rejects(recoverUpgradeBackup({ ...ctx, transaction }), /changed/);
    assert.equal(await read(path.join(ctx.data, 'a.db')), 'later');
  });
}

test('A13: conflicting canonical target is rejected before exchange, identical observations coalesce', async t => {
  const ctx = await fixture(t);
  const { manifest, file, backup } = await snapshot(ctx);
  await liveGroups(ctx);
  const key = '0123456789ab';
  manifest.external_workspaces = [{ key, data_root: path.join(ctx.runtimeHome, 'data') }];
  const duplicate = {
    ...manifest.entries[0], scope: 'external:' + key, relPath: 'external/' + key + '/data/user/a.db',
    targetPath: path.join(ctx.data, 'a.db'), sha256: sha('bad-a.db'),
  };
  manifest.entries.push(duplicate);
  await write(path.join(backup, duplicate.relPath), 'bad-a.db');
  await write(file, JSON.stringify(manifest));
  const apply = () => recoverCoreStateV2Backup({ ...ctx, backupDir: backup });
  await assert.rejects(apply(), /Conflicting/);
  await checkGroups(ctx.data);
  duplicate.sha256 = sha('old-a.db');
  await write(path.join(backup, duplicate.relPath), 'old-a.db');
  await write(file, JSON.stringify(manifest));
  assert.equal((await apply()).restoredCount, 2);
});

test('A01: production core-state snapshot restores both ledgers and IDs into an empty home', async t => {
  const ctx = await fixture(t);
  const ledgers = ['focus_ledger', 'calc_drill'];
  const members = ['fp_a1234567', 'fp_b1234567'];
  const oldData = path.join(ctx.runtimeHome, 'data');
  await write(path.join(oldData, 'system/family_profiles.json'), JSON.stringify({
    active_profile_id: members[0], profiles: members.map(id => ({ id, name: 'same' })),
  }));
  await write(path.join(oldData, 'system/active_profile_ui.json'), '{}');
  await write(path.join(ctx.data, 'settings/system.json'), JSON.stringify({ chat_attachment_dir: ctx.userRoot }));
  const names = [
    ...ledgers.map(n => 'user/learning_profile/' + n + '.sqlite3'),
    ...members.map(id => 'users/' + id + '/user/chat_history.db'),
  ];
  py([
    'from pathlib import Path',
    'import sqlite3, sys',
    'for name in sys.argv[1:]:',
    '    Path(name).parent.mkdir(parents=True, exist_ok=True)',
    '    c = sqlite3.connect(name)',
    '    c.executescript("CREATE TABLE notes(x); INSERT INTO notes VALUES(1),(2);")',
    '    c.close()',
  ].join('\n'), ...names.map(n => path.join(oldData, n)));
  const safe = await createSafeUpgradeBackup({
    ...ctx, runtimeId: 'rt', pythonPath: python, sourcePath: dt, minFreeBytes: 1,
  });
  assert.equal(safe.external_attachments.included, false);
  const runtimeHome = path.join(ctx.userRoot, 'empty');
  await recoverUpgradeBackup({ ...ctx, runtimeHome, transaction: { phase: 'testing', ...snapshotIdentity(safe) } });
  const restored = path.join(runtimeHome, 'data');
  const registry = JSON.parse(await read(path.join(restored, 'system/family_profiles.json')));
  assert.deepEqual(registry.profiles.map(p => p.id), members);
  assert.equal(registry.active_profile_id, 'local-admin');
  assert.equal(existsSync(path.join(restored, 'system/active_profile_ui.json')), false);
  for (const name of names) {
    assert.equal(py('import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute("SELECT count(*) FROM notes").fetchone()[0])',
      path.join(restored, name)), '2');
  }
});

test('A11: a real uncheckpointed WAL is readable from the retained group after a failed exchange', async t => {
  const ctx = await fixture(t);
  const db = path.join(ctx.data, 'notes.sqlite3');
  py([
    'import sqlite3, sys',
    'c = sqlite3.connect(sys.argv[1])',
    'c.executescript("CREATE TABLE notes(n); INSERT INTO notes VALUES (1);")',
    'c.close()',
  ].join('\n'), db);
  const safe = await createSafeUpgradeBackup({
    ...ctx, runtimeId: 'rt', pythonPath: python, sourcePath: dt, minFreeBytes: 1,
  });
  py([
    'import os, sqlite3, sys',
    'c = sqlite3.connect(sys.argv[1])',
    'c.execute("PRAGMA journal_mode=WAL")',
    'c.execute("PRAGMA wal_autocheckpoint=0")',
    'c.execute("INSERT INTO notes VALUES (2)")',
    'c.commit()',
    'os._exit(0)',
  ].join('\n'), db);
  assert.ok((await stat(db + '-wal')).size > 0);
  const originals = await Promise.all(['', '-wal', '-shm'].map(s => readFile(db + s)));
  const opts = { ...ctx, transaction: { phase: 'testing', ...snapshotIdentity(safe) } };
  await assert.rejects(recoverUpgradeBackup({
    ...opts, renameFn: async () => { throw new Error('simulated sharing violation'); },
  }), /sharing violation/);
  const result = await recoverUpgradeBackup(opts);
  const retained = path.join(result.interruptedDir, 'data/user/notes.sqlite3');
  for (const [index, suffix] of ['', '-wal', '-shm'].entries()) {
    assert.deepEqual(await readFile(retained + suffix), originals[index]);
  }
  const count = 'import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute("SELECT count(*) FROM notes").fetchone()[0])';
  assert.equal(py(count, db), '1');
  // Probe a copy so SQLite cannot checkpoint the evidence under test.
  const probe = path.join(ctx.userRoot, 'probe.db');
  for (const suffix of ['', '-wal', '-shm']) await copyFile(retained + suffix, probe + suffix);
  assert.equal(py(count, probe), '2');
});

test('A11: corrupt retained evidence blocks re-entry without displacing the remaining live file', async t => {
  const ctx = await fixture(t);
  const { transaction } = await snapshot(ctx);
  await liveGroups(ctx);
  let n = 0;
  await assert.rejects(recoverUpgradeBackup({
    ...ctx, transaction,
    renameFn: (from, to) => {
      if (++n === 2) throw new Error('busy');
      return rename(from, to);
    },
  }), /busy/);
  const dir = (await readdir(ctx.backups)).find(n => n.startsWith('interrupted-'));
  await write(path.join(ctx.backups, dir, 'data/user/b.db-wal'), 'changed');
  await assert.rejects(recoverUpgradeBackup({ ...ctx, transaction }), /missing or changed/);
  assert.equal(await read(path.join(ctx.data, 'b.db')), 'new-b.db');
});

for (const profile of ['full', 'compact-learning']) {
  test('A01: reject changed registry before desktop confirmation for ' + profile, async t => {
    const ctx = await fixture(t);
    const profileDir = path.join(ctx.userRoot, 'profile');
    await mkdir(profileDir);
    let confirmed = false;
    const flow = new BackupOrchestrator({
      profileDir, dataDir: path.join(ctx.runtimeHome, 'data'),
      chooseArchive: async () => 'isolated.zip',
      prepare: async (_file, stage) => {
        await write(path.join(stage, 'system/family_profiles.json'), '{"profiles":[]}');
        return { profile, files: 1, family_profiles_sha256: sha('registered members') };
      },
      confirm: async () => { confirmed = true; return false; },
    });
    await assert.rejects(flow.restore(), /family profile registry/);
    assert.equal(confirmed, false);
    assert.equal(await read(path.join(ctx.data, 'not-in-snapshot.pdf')), 'retain');
  });
}

test('MSIX VFS: canonicalizeWin32Path aligns virtual and physical AppData paths without following symlinks', () => {
  const virtualRoot = 'C:\\Users\\gao\\AppData\\Local\\Lucern';
  const physicalRoot = 'C:\\Users\\gao\\AppData\\Local\\Packages\\Lucern.Lucern_5xq01d6hjh0rg\\LocalCache\\Local\\Lucern';
  const virtualSnap = `${virtualRoot}\\backups\\before-1.4.3-x64-1798105590968`;
  const physicalSnap = `${physicalRoot}\\backups\\before-1.4.3-x64-1798105590968`;
  const existing = new Set([
    'c:\\', 'c:\\users', 'c:\\users\\gao', 'c:\\users\\gao\\appdata', 'c:\\users\\gao\\appdata\\local',
    virtualRoot.toLowerCase(), `${virtualRoot}\\backups`.toLowerCase(), virtualSnap.toLowerCase(),
    'c:\\users\\gao\\appdata\\local\\packages',
    'c:\\users\\gao\\appdata\\local\\packages\\lucern.lucern_5xq01d6hjh0rg',
    'c:\\users\\gao\\appdata\\local\\packages\\lucern.lucern_5xq01d6hjh0rg\\localcache',
    'c:\\users\\gao\\appdata\\local\\packages\\lucern.lucern_5xq01d6hjh0rg\\localcache\\local',
    physicalRoot.toLowerCase(), `${physicalRoot}\\backups`.toLowerCase(), physicalSnap.toLowerCase(),
    'c:\\users\\gao\\evil-link', 'c:\\users\\gao\\evil-link\\before-1.4.3-x64-1798105590968',
  ]);
  const fsOps = {
    lstatSync(p) {
      const key = p.toLowerCase();
      if (!existing.has(key)) throw Object.assign(new Error('ENOENT'), { code: 'ENOENT' });
      return { isSymbolicLink: () => key === 'c:\\users\\gao\\evil-link' };
    },
    realpathNative(p) {
      const lower = p.toLowerCase();
      if (lower.startsWith(virtualRoot.toLowerCase())) {
        return `\\\\?\\${physicalRoot}${p.slice(virtualRoot.length)}`;
      }
      if (lower.startsWith('c:\\users\\gao\\evil-link')) {
        return `${physicalRoot}\\backups${p.slice('c:\\users\\gao\\evil-link'.length)}`;
      }
      return p;
    },
  };

  // Existing MSIX virtual path and physical path must canonicalize to the exact same key.
  assert.equal(
    canonicalizeWin32Path(virtualSnap, fsOps).toLowerCase(),
    canonicalizeWin32Path(physicalSnap, fsOps).toLowerCase(),
  );
  assert.equal(canonicalizeWin32Path(virtualSnap, fsOps), physicalSnap);

  // Non-existent child under an existing MSIX virtual ancestor still canonicalizes cleanly.
  const futureChild = `${virtualRoot}\\backups\\before-1.4.3-x64-9999999999999`;
  assert.equal(
    canonicalizeWin32Path(futureChild, fsOps),
    `${physicalRoot}\\backups\\before-1.4.3-x64-9999999999999`,
  );

  // Symlink / NTFS junction ancestor must NOT be followed to the real target.
  const symlinked = 'C:\\Users\\gao\\evil-link\\before-1.4.3-x64-1798105590968';
  assert.equal(canonicalizeWin32Path(symlinked, fsOps), symlinked);
  assert.notEqual(
    canonicalizeWin32Path(symlinked, fsOps).toLowerCase(),
    canonicalizeWin32Path(physicalSnap, fsOps).toLowerCase(),
  );
});
