import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtemp, mkdir, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const compiler = fileURLToPath(new URL('../../../scripts/desktop-node-resolutions.cjs', import.meta.url));

test('a relocated standalone index preserves Node resolution and the normal fallback for a changed build', async t => {
  const dir = await mkdtemp(path.join(tmpdir(), 'lucern-index-'));
  t.after(() => rm(dir, { recursive: true, force: true }));
  let root = path.join(dir, 'staging');
  const write = async (rel, text) => {
    const file = path.join(root, rel);
    await mkdir(path.dirname(file), { recursive: true });
    await writeFile(file, text);
  };
  await write('.next/BUILD_ID', 'one');
  await write('node_modules/next/package.json', '{"version":"1.0.0","main":"index.js"}');
  await write('node_modules/next/index.js', 'module.exports = require("choice")');
  await write('node_modules/next/node_modules/choice/index.js', 'module.exports = "nested"');
  await write('node_modules/choice/index.js', 'module.exports = "root"');
  await write('node_modules/next/dist/server/lib/start-server.js', 'module.exports = require("choice")');
  await write('server.js', 'const {install}=require(process.argv[2]);install(__dirname);console.log(require("next"),require("choice"));');
  const run = (...args) => {
    const result = spawnSync(process.execPath, args, { cwd: root, encoding: 'utf8' });
    assert.equal(result.status, 0, result.stderr);
    return result.stdout.trim();
  };
  run(compiler, root);
  const index = JSON.parse(await readFile(path.join(root, '.desktop-module-resolutions.json'), 'utf8'));
  assert.ok(Object.keys(index.resolutions).some(key => key.endsWith('\0choice')));
  const relocated = path.join(dir, 'installed');
  await rename(root, relocated);
  root = relocated;
  assert.equal(run('server.js', compiler), 'nested root');
  await rm(path.join(root, 'node_modules/next/node_modules/choice'), { recursive: true });
  assert.equal(run('server.js', compiler), 'root root');

  await write('.next/BUILD_ID', 'two');
  await write('node_modules/next/node_modules/choice/package.json', '{"main":"new.js"}');
  await write('node_modules/next/node_modules/choice/new.js', 'module.exports = "updated"');
  await write('node_modules/next/node_modules/choice/index.js', 'module.exports = "old fallback"');
  assert.equal(run('server.js', compiler), 'updated root');
  await write('.next/BUILD_ID', 'one');
  assert.equal(run('--conditions=test', 'server.js', compiler), 'updated root');
});
