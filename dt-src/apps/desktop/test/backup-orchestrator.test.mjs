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

test('restore cancellation drains a delayed start before rollback and ignores late health and attach', async t => {
  for (const phase of ['start', 'checkHealth', 'attach']) {
    const { flow, host, current, events } = await fixture(t);
    host.startTimeoutMs = 45;
    let active = false;
    let attempts = 0;
    const original = host[phase];
    host[phase] = async signal => {
      // Arm the cancellation listener before any I/O. A delayed fixture read
      // could miss abort or expire the healthy rollback's 45 ms launch.
      attempts++;
      if (attempts === 2) return original();
      assert.equal(attempts, 1);
      active = true;
      await new Promise(resolve => signal.addEventListener('abort', () => setTimeout(resolve, 15), { once: true }));
      active = false;
      signal.throwIfAborted();
      assert.fail('expired owner proceeded');
    };
    host.assertIdle = async () => {
      assert.equal(active, false);
      assert.equal(await current(), attempts === 0 ? 'original' : 'restored');
      events.push('idle');
    };
    await assert.rejects(flow.restore(), /timed out/);
    assert.equal(await current(), 'original');
    assert.equal(attempts, 2);
    assert.equal(events.filter(e => e === 'idle').length, 2);
    assert.equal(events.filter(e => e === 'start').length, phase === 'start' ? 1 : 2);
  }
});

test('restore refuses a swap and retains the journal when the runtime lock is unconfirmed', async t => {
  const { flow, host, current, events, profileDir } = await fixture(t);
  host.assertIdle = async () => { throw new Error('lock held'); };
  await assert.rejects(flow.restore(), /lock held/);
  assert.equal(await current(), 'original');
  assert.ok(!events.includes('start'));
  assert.equal(JSON.parse(await readFile(path.join(profileDir, 'restore-transaction.json'))).phase, 'rolling_back');
});

test('only verified explicit consent retains local private stores across both restore profiles', async t => {
  for (const profile of ['full', 'compact-learning']) for (const verified of [false, true]) {
    const { flow, host, dataDir, profileDir } = await fixture(t);
    const dir = 'users/fixture/system/user-mcp';
    await mkdir(path.join(dataDir, dir), { recursive: true });
    await writeFile(path.join(dataDir, dir, 'test'), 'synthetic');
    const prepare = host.prepare;
    host.prepare = async (...args) => ({
      ...await prepare(...args), profile, private_impact: { local_stores: ['user-mcp'], can_preserve: verified },
    });
    host.confirm = async () => 'preserve';
    host.checkBinding = async () => assert.equal(verified, true);
    await flow.restore();
    const file = path.join(dataDir, dir, 'test');
    if (verified) assert.equal(await readFile(file, 'utf8'), 'synthetic');
    else {
      await assert.rejects(readFile(file), { code: 'ENOENT' });
      const { readdir } = await import('node:fs/promises');
      const root = path.join(profileDir, 'isolated-private');
      const [id] = await readdir(root);
      assert.equal(await readFile(path.join(root, id, dir, 'test'), 'utf8'), 'synthetic');
    }
  }
});

test('a non-cooperative startup leaves recovery evidence and never starts rollback concurrently', async t => {
  const { flow, host, events, current, profileDir } = await fixture(t);
  host.startTimeoutMs = 20;
  host.drainTimeoutMs = 20;
  const gate = Promise.withResolvers();
  host.start = async signal => {
    events.push('start');
    await gate.promise;
    signal.throwIfAborted();
    events.push('fork');
  };
  await assert.rejects(flow.restore(), /cancellation unconfirmed/);
  gate.resolve();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(events.filter(e => e === 'start').length, 1);
  assert.ok(!events.includes('fork'));
  assert.equal(await current(), 'restored');
  assert.equal(JSON.parse(await readFile(path.join(profileDir, 'restore-transaction.json'))).phase, 'verifying_boot');
});
