import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import { syncBuiltinESMExports } from 'node:module';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { gcElectronPartitionCaches, runDesktopDiskGc } from '../src/disk-gc.mjs';

const MiB = 1024 ** 2;
const video = 'learning-video-a102030405060708abcdef90';

async function fixture(t) {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'lucern-disk-'));
  t.after(async () => {
    t.mock.restoreAll();
    syncBuiltinESMExports();
    await fs.rm(root, { recursive: true, force: true });
  });
  // Keep real directory enumeration but inject sizes, even on nearly full NTFS.
  const sizes = new Map();
  const stat = fs.stat;
  t.mock.method(fs, 'stat', async (file, ...args) => {
    const info = await stat(file, ...args);
    if (sizes.has(file)) info.size = sizes.get(file);
    return info;
  });
  syncBuiltinESMExports();
  const partitions = path.join(root, 'Partitions');
  async function put(name, size, kind = 'Cache') {
    const dir = path.join(partitions, name, kind, 'Cache_Data');
    await fs.mkdir(dir, { recursive: true });
    const file = path.join(dir, 'entry');
    await fs.writeFile(file, 'fixture');
    sizes.set(file, size);
    return file;
  }
  const calls = [];
  async function clearPartitionCache(name) { calls.push(name); }
  return { root, partitions, put, calls, clearPartitionCache };
}

for (const prefix of ['', 'persist_']) {
  test('disk GC recognises ' + (prefix || 'native') + ' partition directories', async t => {
    const { root, put, calls, clearPartitionCache } = await fixture(t);
    await put(prefix + 'deeptutor', 65 * MiB);
    await put(prefix + video, 35 * MiB);
    await put(prefix + video, 30 * MiB, 'Code Cache');
    const data = await put(prefix + video, 500 * MiB, 'IndexedDB');
    await gcElectronPartitionCaches(root, { freeBytes: 5 * 1024 * MiB, clearPartitionCache });
    assert.deepEqual(calls, []);
    const low = await gcElectronPartitionCaches(root, { freeBytes: 0, clearPartitionCache });
    assert.deepEqual(calls, ['persist:deeptutor', 'persist:' + video]);
    assert.deepEqual(low.cleared, calls);
    assert.equal(low.videoBytes, 65 * MiB);
    assert.equal(await fs.readFile(data, 'utf8'), 'fixture');
  });
}

test('cache GC ignores foreign directories and does not double-clear one partition', async t => {
  const { root, put, calls, clearPartitionCache } = await fixture(t);
  for (const name of ['deeptutor', video, 'persist_deeptutor', 'persist_' + video,
    'deeptutor-staging', 'learning-video-invalid', 'persist_learning-video-foreign', 'unrelated']) {
    await put(name, 401 * MiB);
  }
  const result = await gcElectronPartitionCaches(root, { clearPartitionCache });
  assert.deepEqual(calls, ['persist:deeptutor', 'persist:' + video]);
  assert.deepEqual(result.cleared, calls);
});

test('cache GC does not follow a junction into another profile', async t => {
  const { root, partitions, put, calls, clearPartitionCache } = await fixture(t);
  await put('other', 500 * MiB);
  await fs.mkdir(path.join(partitions, video));
  await fs.symlink(path.join(partitions, 'other', 'Cache'), path.join(partitions, video, 'Cache'), 'junction');
  const result = await gcElectronPartitionCaches(root, { freeBytes: 0, clearPartitionCache });
  assert.equal(result.videoBytes, 0);
  assert.deepEqual(calls, []);
});

test('a leftover prefixed alias does not inflate the quota of a native session', async t => {
  const { root, put, calls, clearPartitionCache } = await fixture(t);
  for (const name of ['deeptutor', video]) {
    await put(name, 16 * MiB);
    await put('persist_' + name, 80 * MiB);
  }
  const result = await gcElectronPartitionCaches(root, { freeBytes: 0, clearPartitionCache });
  assert.deepEqual(calls, []);
  assert.equal(result.videoBytes, 16 * MiB);
});

for (const mode of ['quota', 'full', 'enough', 'unavailable', 'invalid', 'override', 'small']) {
  test('scheduled cache GC uses available space without changing restore retention: ' + mode, async t => {
    const { root, put, calls, clearPartitionCache } = await fixture(t);
    const runtimeHome = path.join(root, 'workspace');
    const recent = path.join(runtimeHome, 'data.restore-previous-fixture');
    await fs.mkdir(recent, { recursive: true });
    const saved = path.join(recent, 'kept');
    await fs.writeFile(saved, 'snapshot');
    await put('deeptutor', (mode === 'small' ? 64 : 65) * MiB);
    const queried = [];
    t.mock.method(fs, 'statfs', async dir => {
      queried.push(dir);
      if (mode === 'unavailable') throw Object.assign(new Error('disk busy'), { code: 'EBUSY' });
      const bavail = { full: 0, quota: 1, enough: 5 * 1024, invalid: -1 }[mode] ?? 0;
      return { bsize: MiB, bavail, bfree: 10 * 1024 };
    });
    syncBuiltinESMExports();
    const result = await runDesktopDiskGc({
      userRoot: root, runtimeHome, clearPartitionCache,
      ...(mode === 'override' ? { freeBytes: Infinity } : {}),
    });
    assert.deepEqual(calls, ['quota', 'full'].includes(mode) ? ['persist:deeptutor'] : []);
    assert.deepEqual(result.partitions.cleared, calls);
    assert.deepEqual(queried, ['override', 'small'].includes(mode) ? [] : [root]);
    assert.equal(await fs.readFile(saved, 'utf8'), 'snapshot');
  });
}

for (const late of ['resolve', 'reject']) {
  test('a stalled native cache clear cannot keep the restore lease on late ' + late, async t => {
    const { root, put } = await fixture(t);
    const runtimeHome = path.join(root, 'workspace');
    await fs.mkdir(runtimeHome);
    await put('deeptutor', 310 * MiB);
    await put(video, 410 * MiB);
    const first = Promise.withResolvers();
    const second = Promise.withResolvers();
    const ready = Promise.withResolvers();
    const waiting = Promise.withResolvers();
    const events = [];
    function clearPartitionCache(name) {
      events.push(name);
      if (name === 'persist:deeptutor') { ready.resolve(); return first.promise; }
      waiting.resolve();
      return second.promise;
    }
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const run = () => runDesktopDiskGc({ userRoot: root, runtimeHome, freeBytes: Infinity, clearPartitionCache });
    const sweep = run();
    try {
      await ready.promise;
      t.mock.timers.tick(1750);
      first.resolve();
      await waiting.promise;
      assert.equal((await run()).skipped, 'transaction_active');
      t.mock.timers.tick(250);
      const result = await Promise.race([sweep, new Promise(resolve => setImmediate(() => resolve(null)))]);
      assert.ok(result, 'native cache clear still owns the restore lease');
      assert.deepEqual(result.partitions.cleared, ['persist:deeptutor']);
      assert.deepEqual(events, ['persist:deeptutor', 'persist:' + video]);
      assert.ok((await runDesktopDiskGc({ userRoot: root, runtimeHome })).partitions);
      second[late](new Error('late result'));
      await new Promise(resolve => setImmediate(resolve));
      assert.deepEqual(result.partitions.cleared, ['persist:deeptutor']);
    } finally {
      t.mock.timers.reset();
      first.resolve();
      second.resolve();
      await sweep;
    }
  });
}

for (const mode of ['throw', 'reject']) {
  test('a failed cache clear is not counted or allowed to block another session: ' + mode, async t => {
    const { root, put, calls } = await fixture(t);
    await put('deeptutor', 310 * MiB);
    await put(video, 410 * MiB);
    function clearPartitionCache(name) {
      calls.push(name);
      if (name !== 'persist:deeptutor') return Promise.resolve();
      const error = new Error('network service missing');
      if (mode === 'throw') throw error;
      return Promise.reject(error);
    }
    const result = await gcElectronPartitionCaches(root, { freeBytes: Infinity, clearPartitionCache });
    assert.deepEqual(calls, ['persist:deeptutor', 'persist:' + video]);
    assert.deepEqual(result.cleared, ['persist:' + video]);
  });
}
