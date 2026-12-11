import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { mkdtemp, mkdir, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { BackupOrchestrator } from '../src/backup-orchestrator.mjs';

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
      return { profile: 'full', rebuild_fts: true, refill_fields: [] };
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
