import assert from 'node:assert/strict';
import { generateKeyPairSync, sign } from 'node:crypto';
import fs from 'node:fs/promises';
import { syncBuiltinESMExports } from 'node:module';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';

import { buildMsixRuntimeLayers } from '../scripts/lib/deterministic-tar.mjs';
import { canonicalManifest, criticalPaths, installBundle, sha256 } from '../src/bundles.mjs';

async function layeredBundle(root) {
  const runtimeDir = path.join(root, 'source');
  const outDir = path.join(root, 'seed');
  const criticalFiles = {};
  for (const name of criticalPaths(process.platform, { nodeRuntime: 'electron' })) {
    const file = path.join(runtimeDir, name);
    await fs.mkdir(path.dirname(file), { recursive: true });
    await fs.writeFile(file, name);
    criticalFiles[name] = await sha256(file);
  }
  const { layers } = await buildMsixRuntimeLayers({ runtimeDir, outDir });
  assert.equal(layers.length, 2);
  const { publicKey, privateKey } = generateKeyPairSync('ed25519');
  const manifest = {
    formatVersion: 1, protocolVersion: 1, platform: process.platform, arch: process.arch,
    runtimeId: 'test-handles', coreVersion: '1.0.0', nodeRuntime: 'electron', criticalFiles, layers,
  };
  manifest.signature = sign(null, Buffer.from(canonicalManifest(manifest)), privateKey).toString('base64');
  const file = path.join(outDir, 'runtime.json');
  await fs.writeFile(file, JSON.stringify(manifest));
  return { file, publicKey, layer: path.join(outDir, layers[1].archive) };
}

for (const corrupt of [false, true]) {
  test('a failed first layer close releases the remaining handles' + (corrupt ? ' and preserves checksum failure' : ''), async t => {
    const root = await fs.mkdtemp(path.join(os.tmpdir(), 'lc-layers-'));
    const user = path.join(root, 'user');
    const opened = [];
    const closed = [];
    t.after(async () => {
      t.mock.restoreAll();
      syncBuiltinESMExports();
      for (const { close } of opened) await close();
      await fs.rm(root, { recursive: true, force: true, maxRetries: 3 });
    });
    const { file, publicKey, layer } = await layeredBundle(root);
    if (corrupt) await fs.appendFile(layer, 'incomplete');
    const busy = Object.assign(new Error('first descriptor busy'), { code: 'EBUSY' });
    const open = fs.open;
    t.mock.method(fs, 'open', async (name, ...args) => {
      const handle = await open(name, ...args);
      const base = path.basename(name);
      if (args[0] === 'r' && /^layer-\d+$/.test(base)) {
        const close = handle.close.bind(handle);
        opened.push({ handle, close });
        // Fault only the installer's close, leaving the stream's own native
        // FileHandle callbacks intact.
        return {
          createReadStream: options => handle.createReadStream(options),
          async close() {
            await close();
            closed.push(base);
            if (base === 'layer-0') throw busy;
          },
        };
      }
      return handle;
    });
    syncBuiltinESMExports();
    await assert.rejects(installBundle(file, user, publicKey), corrupt ? /checksum/i : busy);
    assert.equal(opened.length, 2);
    assert.deepEqual(closed.sort(), ['layer-0', 'layer-1']);
    assert.ok(opened.every(({ handle }) => handle.fd === -1));
    assert.deepEqual(await fs.readdir(path.join(user, 'runtimes')), []);
  });
}
