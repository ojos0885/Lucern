import assert from 'node:assert/strict';
import { cp, mkdir, mkdtemp, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';

import { moveDirectory } from '../src/private-paths.mjs';

const fault = code => Object.assign(new Error(code), { code });
const fallback = {
  commitFile: 'installed.json',
  renameFn: async () => { throw fault('EXDEV'); },
  resolveNativeFn: async () => null,
};

async function fixture(t) {
  const dir = await mkdtemp(path.join(tmpdir(), 'lucern-copy-'));
  t.after(() => rm(dir, { recursive: true, force: true, maxRetries: 3 }));
  const source = path.join(dir, 'source');
  const destination = path.join(dir, 'destination');
  await mkdir(source);
  await writeFile(path.join(source, 'payload'), 'original');
  await writeFile(path.join(source, fallback.commitFile), 'seal');
  return { source, destination };
}

test('EXDEV cannot merge into or remove a directory already claimed by another install', async t => {
  const { source, destination } = await fixture(t);
  await mkdir(destination);
  const marker = path.join(destination, fallback.commitFile);
  await writeFile(marker, 'previous');
  await assert.rejects(moveDirectory(source, destination, fallback), { code: 'EEXIST' });
  assert.equal(await readFile(marker, 'utf8'), 'previous');
  assert.equal(await readFile(path.join(source, 'payload'), 'utf8'), 'original');
  await assert.rejects(readFile(path.join(destination, 'payload')), { code: 'ENOENT' });
});

for (const outcome of ['ENOSPC', 'success']) {
  test(`EXDEV never seals or deletes a replaced destination after ${outcome}`, async t => {
    const { source, destination } = await fixture(t);
    const marker = path.join(destination, fallback.commitFile);
    await assert.rejects(moveDirectory(source, destination, {
      ...fallback,
      cpFn: async (from, to, options) => {
        await cp(from, to, options);
        await rename(destination, destination + '.partial');
        await mkdir(destination);
        await writeFile(marker, 'other-installer');
        if (outcome === 'ENOSPC') throw fault('ENOSPC');
      },
    }), outcome === 'ENOSPC' ? /ENOSPC/ : /changed/);
    assert.equal(await readFile(marker, 'utf8'), 'other-installer');
    assert.equal(await readFile(path.join(source, 'payload'), 'utf8'), 'original');
  });
}

test('EXDEV does not discard a replaced source after copying the payload', async t => {
  const { source, destination } = await fixture(t);
  await assert.rejects(moveDirectory(source, destination, {
    ...fallback,
    cpFn: async (from, to, options) => {
      await cp(from, to, options);
      await rename(source, source + '.previous');
      await mkdir(source);
      await writeFile(path.join(source, 'payload'), 'another-owner');
    },
  }), /changed/);
  assert.equal(await readFile(path.join(source, 'payload'), 'utf8'), 'another-owner');
  await assert.rejects(readFile(path.join(destination, fallback.commitFile)), { code: 'ENOENT' });
});

test('a transient scan lock followed by EXDEV still defers the seal to the end', async t => {
  const { source, destination } = await fixture(t);
  const faults = ['EPERM', 'EBUSY', 'EACCES', 'EXDEV'];
  const result = await moveDirectory(source, destination, {
    ...fallback,
    retryDelaysMs: [1, 1, 1],
    renameFn: async () => { throw fault(faults.shift()); },
    cpFn: async (from, to, options) => {
      await cp(from, to, options);
      await assert.rejects(readFile(path.join(destination, fallback.commitFile)), { code: 'ENOENT' });
    },
  });
  assert.deepEqual(faults, []);
  assert.equal(result.method, 'copy-fallback');
  assert.equal(await readFile(path.join(destination, fallback.commitFile), 'utf8'), 'seal');
});

test('an out-of-space seal write cleans only the partial destination and can be retried', async t => {
  const { source, destination } = await fixture(t);
  await assert.rejects(moveDirectory(source, destination, {
    ...fallback,
    copyFileFn: async (_, to) => {
      await writeFile(to, 'partial');
      throw fault('ENOSPC');
    },
  }), { code: 'ENOSPC' });
  await assert.rejects(readFile(path.join(destination, 'payload')), { code: 'ENOENT' });
  assert.equal(await readFile(path.join(source, fallback.commitFile), 'utf8'), 'seal');
  const result = await moveDirectory(source, destination, fallback);
  assert.equal(result.method, 'copy-fallback');
  assert.equal(await readFile(path.join(destination, fallback.commitFile), 'utf8'), 'seal');
});
