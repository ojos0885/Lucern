import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import { syncBuiltinESMExports } from 'node:module';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';

import { writeAtomicJSON as writeJSON } from '../src/atomic-record.mjs';

async function fixture(t) {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'lc-record-'));
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  const file = path.join(root, 'upgrade.json');
  await fs.writeFile(file, '{"phase":"trial"}');
  return { root, file };
}

test('a stale desktop generation cannot publish or leave a pending upgrade', async t => {
  const { file, root } = await fixture(t);
  const stale = new Error('owner changed');
  await assert.rejects(writeJSON(file, { phase: 'complete' }, () => { throw stale; }), stale);
  assert.equal(await fs.readFile(file, 'utf8'), '{"phase":"trial"}');
  assert.deepEqual(await fs.readdir(root), ['upgrade.json']);
});

test('active runtime publication never truncates a temp file owned by another attempt', async t => {
  const { root } = await fixture(t);
  const file = path.join(root, 'active.json');
  await fs.writeFile(file + '.tmp', 'another attempt');
  let checks = 0;
  await writeJSON(file, { runtimeId: 'new' }, () => { checks += 1; });
  assert.equal(checks, 1);
  assert.deepEqual(JSON.parse(await fs.readFile(file, 'utf8')), { runtimeId: 'new' });
  assert.equal(await fs.readFile(file + '.tmp', 'utf8'), 'another attempt');
});

test('a full disk during upgrade sync preserves the last committed record and skips publication', async t => {
  const { file, root } = await fixture(t);
  const open = fs.open;
  const full = Object.assign(new Error('disk full'), { code: 'ENOSPC' });
  t.mock.method(fs, 'open', async (name, ...args) => {
    const handle = await open(name, ...args);
    if (name.startsWith(file + '.') && args[0] === 'wx') {
      handle.sync = async () => { throw full; };
    }
    return handle;
  });
  syncBuiltinESMExports();
  t.after(() => { t.mock.restoreAll(); syncBuiltinESMExports(); });
  let checked = false;
  await assert.rejects(writeJSON(file, { phase: 'complete' }, () => { checked = true; }), full);
  assert.equal(checked, false);
  assert.equal(await fs.readFile(file, 'utf8'), '{"phase":"trial"}');
  assert.deepEqual(await fs.readdir(root), ['upgrade.json']);
});
