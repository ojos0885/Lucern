import assert from 'node:assert/strict';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import {
  assertNoEvaluationFiles, assertWebRuntimeLicenses, copyLegalFiles, evaluationPaths,
  isRuntimeSource, legalFiles,
} from '../scripts/lib/distribution.mjs';

async function temporary(t) {
  const root = await mkdtemp(path.join(os.tmpdir(), 'lucern-distribution-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  return root;
}

test('both desktop stages copy the complete legal files byte for byte', async t => {
  const destination = await temporary(t);
  const root = fileURLToPath(new URL('../../../', import.meta.url));
  await copyLegalFiles(root, destination);
  for (const name of legalFiles) {
    assert.deepEqual(await readFile(path.join(destination, name)), await readFile(path.join(root, name)));
  }
});

test('runtime omits offline tools and the two legacy tests without excluding similarly named product files', async t => {
  const root = await temporary(t);
  for (const entry of evaluationPaths) {
    assert.equal(isRuntimeSource(root, path.join(root, entry)), false);
    assert.equal(isRuntimeSource(root, path.join(root, entry, 'nested.py')), false);
  }
  assert.equal(isRuntimeSource(root, path.join(root, 'scripts/dev_forge_notes.py')), true);
  assert.equal(isRuntimeSource(root, path.join(root, 'scripts/desktop-node-resolutions.cjs')), true);
  await assertNoEvaluationFiles(root);
  await mkdir(path.join(root, 'scripts/colab_gpu'), { recursive: true });
  await assert.rejects(assertNoEvaluationFiles(root), /Internal evaluation/);
});

test('standalone guard reads the deployed dependency tree, including nested copies and native libraries', async t => {
  const root = await temporary(t);
  const parent = path.join(root, 'node_modules/example/node_modules');
  await mkdir(path.join(parent, '@img/colour'), { recursive: true });
  await assertWebRuntimeLicenses(root);
  for (const item of ['@img/sharp-win32-x64', '@img/sharp-libvips-linux-x64', 'sharp', 'image/libvips-42.dll']) {
    const location = path.join(parent, item);
    await mkdir(path.dirname(location), { recursive: true });
    await writeFile(location, '');
    await assert.rejects(assertWebRuntimeLicenses(root), /Image optimization dependency/);
    await rm(location);
  }
});
