import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { mkdtemp, mkdir, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { runDesktopDiskGc } from '../src/disk-gc.mjs';
import { BackupOrchestrator, sweepStaleRestoreDirs } from '../src/backup-orchestrator.mjs';

async function fixture(t) {
  const home = await mkdtemp(path.join(tmpdir(), 'lucern-restore-'));
  t.after(() => rm(home, { recursive: true, force: true }));
  const dataDir = path.join(home, 'data'),
    profileDir = path.join(home, 'profile');
  await mkdir(path.join(dataDir, 'user/logs'), { recursive: true });
  await mkdir(profileDir);
  await writeFile(path.join(dataDir, 'notebook.md'), 'original');
  await writeFile(path.join(dataDir, 'user/logs/session.log'), 'retain');
  const current = () => readFile(path.join(dataDir, 'notebook.md'), 'utf8');
  const events = [];
  const host = {
    dataDir,
    profileDir,
    chooseArchive: async () => 'fixture.zip',
    confirm: async () => true,
    async prepare(_file, stage) {
      await mkdir(stage);
      await writeFile(path.join(stage, 'notebook.md'), 'restored');
      return { profile: 'full', files: 1, rebuild_fts: true, refill_fields: [] };
    },
    async detach() {
      events.push('detach');
    },
    async stop() {
      events.push('stop');
    },
    async start() {
      events.push('start');
    },
    async attach() {
      events.push('attach');
    },
    async checkHealth() {
      events.push('health');
      return { ok: true, databases: 1 };
    },
    async scheduleIndexRebuild() {
      events.push('index');
    },
    async showCredentialNotice() {},
  };
  return { home, host, events, dataDir, profileDir, current, flow: new BackupOrchestrator(host) };
}
test('commits the two sibling-directory moves and preserves runtime files', async (t) => {
  const { flow, current, events, dataDir } = await fixture(t);
  assert.equal((await flow.restore()).restored, true);
  assert.equal(await current(), 'restored');
  assert.equal(await readFile(path.join(dataDir, 'user/logs/session.log'), 'utf8'), 'retain');
  assert.deepEqual(events, ['detach', 'stop', 'start', 'health', 'attach', 'index']);
  assert.equal(await flow.recover(), false);
});
test('a failed boot rolls back both the live notebook and retained logs', async (t) => {
  const { flow, current, host, dataDir } = await fixture(t);
  host.checkHealth = async () => {
    if ((await current()) === 'restored') throw new Error('not ready');
  };
  await assert.rejects(flow.restore(), /not ready/);
  assert.equal(await current(), 'original');
  assert.equal(await readFile(path.join(dataDir, 'user/logs/session.log'), 'utf8'), 'retain');
  assert.equal(await flow.recover(), false);
});
test('boot detects power loss between the two renames', async (t) => {
  const { flow, current, home, profileDir, dataDir } = await fixture(t);
  const id = randomUUID(),
    tx = { id, phase: 'swapping', summary: { profile: 'full', refill_fields: [] } };
  await writeFile(path.join(profileDir, 'restore-transaction.json'), JSON.stringify(tx));
  await rename(dataDir, path.join(home, 'data.restore-previous-' + id));
  await mkdir(path.join(home, 'data.restore-stage-' + id));
  assert.equal(await flow.recover(), true);
  assert.equal(await current(), 'original');
});
test('a rejected native confirmation leaves the active host untouched', async (t) => {
  const { flow, host, current, events } = await fixture(t);
  host.confirm = async () => false;
  assert.deepEqual(await flow.restore(), { canceled: true });
  assert.equal(await current(), 'original');
  assert.deepEqual(events, []);
});

test('restart recovery keeps the original host running after the replacement is rejected', async (t) => {
  const { flow, current, home, profileDir, dataDir, host, events } = await fixture(t);
  const id = randomUUID();
  await rename(dataDir, path.join(home, 'data.restore-previous-' + id));
  await mkdir(dataDir);
  await writeFile(path.join(dataDir, 'notebook.md'), 'unhealthy');
  await writeFile(
    path.join(profileDir, 'restore-transaction.json'),
    JSON.stringify({
      id,
      phase: 'verifying_boot',
      summary: { profile: 'full', refill_fields: [] },
    })
  );
  host.checkHealth = async () => {
    if ((await current()) === 'unhealthy') throw new Error('cannot read the restored notebook');
  };
  assert.equal(await flow.recover(), true);
  assert.equal(await current(), 'original');
  assert.equal(events.at(-1), 'attach');
  assert.equal(await flow.recover(), false);
});

test('a concurrent restore cannot enter the native transaction', async (t) => {
  const { flow, host } = await fixture(t);
  const entered = Promise.withResolvers();
  const proceed = Promise.withResolvers();
  host.confirm = async () => {
    entered.resolve();
    return proceed.promise;
  };
  const first = flow.restore();
  await entered.promise;
  try {
    await assert.rejects(flow.restore(), /already in progress/);
  } finally {
    proceed.resolve(false);
  }
  assert.deepEqual(await first, { canceled: true });
});

test('B1 GC cannot sweep a live confirmation and preparing recovers on restart', async t => {
  const { flow, host, home, current } = await fixture(t);
  const prepare = host.prepare;
  let stage;
  host.prepare = async (file, dir) => {
    stage = dir;
    assert.equal(JSON.parse(await readFile(flow.journal)).phase, 'preparing');
    return prepare(file, dir);
  };
  host.confirm = async () => {
    const gc = await sweepStaleRestoreDirs(home, flow.journal, { now: Date.now() + 2 * 86400000 });
    assert.equal(gc.skipped, 'transaction_active');
    const full = await runDesktopDiskGc({ userRoot: host.profileDir, runtimeHome: home });
    assert.equal(full.skipped, 'transaction_active');
    assert.equal(await readFile(path.join(stage, 'notebook.md'), 'utf8'), 'restored');
    return false;
  };
  assert.deepEqual(await flow.restore(), { canceled: true });
  await assert.rejects(readFile(flow.journal), { code: 'ENOENT' });
  const id = randomUUID();
  stage = flow.paths(id).stage;
  await mkdir(stage);
  assert.deepEqual((await sweepStaleRestoreDirs(home, flow.journal)).removed, []);
  await flow.journalPhase({ id }, 'preparing');
  assert.equal(await flow.recover(), false);
  await assert.rejects(readFile(stage), { code: 'ENOENT' });
  assert.equal(await current(), 'original');
});

test('B1 missing stage and zero database boot never commit', async t => {
  const { flow, host, current } = await fixture(t);
  host.confirm = async () => {
    const { id } = JSON.parse(await readFile(flow.journal));
    await rm(flow.paths(id).stage, { recursive: true });
    return true;
  };
  await assert.rejects(flow.restore(), /Missing restore stage/);
  assert.equal(await current(), 'original');
  host.confirm = async () => true;
  host.checkHealth = async () => ({ ok: true, databases: 0 });
  await assert.rejects(flow.restore(), /database count/);
  assert.equal(await current(), 'original');
  const prepare = host.prepare;
  host.prepare = async (...args) => ({ ...await prepare(...args), required_databases: ['user/chat_history.db'] });
  await assert.rejects(flow.restore(), /manifest/);
  assert.equal(await flow.recover(), false);
  assert.equal(await current(), 'original');
});
