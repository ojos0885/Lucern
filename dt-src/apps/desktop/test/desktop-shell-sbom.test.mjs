import assert from 'node:assert/strict';
import { access, copyFile, mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';

import { generate, lockedShell, mergeBoms, shellBom, verifyRuntime } from '../scripts/emit-desktop-shell-sbom.mjs';

const manifest = JSON.parse(await readFile(new URL('../package.json', import.meta.url)));
const lock = JSON.parse(await readFile(new URL('../package-lock.json', import.meta.url)));
const versions = lockedShell(manifest, lock);

async function scratch(t) {
  const parent = process.env.DEEPTUTOR_DATA_DIR || path.join(os.tmpdir(), 'lucern_codex_test');
  await mkdir(parent, { recursive: true });
  const dir = await mkdtemp(path.join(parent, 'desktop-sbom-'));
  t.after(() => rm(dir, { recursive: true, force: true }));
  return dir;
}

function product(scope) {
  const ecosystem = scope === 'web' ? 'npm' : 'pypi';
  const name = scope === 'web' ? '@sample/ui' : 'sample-python';
  const ref = 'pkg:' + ecosystem + '/' + name.replace('@', '%40') + '@1.2';
  const root = 'lucern-' + scope;
  return {
    bomFormat: 'CycloneDX', specVersion: '1.5', version: 1,
    metadata: {
      component: { type: 'application', name: scope, version: '1.0', 'bom-ref': root },
      properties: [{ name: 'lucern:scan-mode', value: 'assembled' }],
    },
    components: [{
      type: 'library', name, version: '1.2', purl: ref, 'bom-ref': ref,
      licenses: [{ license: { id: 'MIT' } }],
    }],
    dependencies: [{ ref: root, dependsOn: [ref] }],
  };
}

function sections() {
  return { desktop: shellBom(manifest, versions, false), python: product('python'), web: product('web') };
}

test('the desktop lock resolves both distributed runtimes and records the upstream mapping and Chromium notices', () => {
  assert.deepEqual(versions, { electron: '45.3.2', chromium: '156.0.8078.100' });
  const { desktop } = sections();
  assert.equal(desktop.specVersion, '1.5');
  const [electron, chromium] = desktop.components;
  assert.deepEqual(desktop.components.map(entry => entry.name), ['electron', 'chromium']);
  assert.equal(electron.purl, 'pkg:npm/electron@' + versions.electron);
  assert.equal(electron.externalReferences[0].url, 'https://releases.electronjs.org/release/v' + versions.electron);
  assert.equal(chromium.licenses[0].license.id, 'BSD-3-Clause');
  assert.equal(chromium.properties[0].value, 'LICENSES.chromium.html');
  assert.deepEqual(desktop.dependencies, [
    { ref: 'lucern-desktop', dependsOn: [electron.purl] },
    { ref: electron.purl, dependsOn: [chromium.purl] }, { ref: chromium.purl, dependsOn: [] },
  ]);
});

test('unreviewed versions and lock drift require an explicit update', () => {
  const future = structuredClone(lock);
  future.packages['node_modules/electron'].version = '99.0.0';
  assert.throws(() => lockedShell(manifest, future), /same exact version/);
  future.packages[''].devDependencies.electron = '99.0.0';
  assert.throws(() => lockedShell({ ...manifest, devDependencies: { electron: '99.0.0' } }, future), /No reviewed/);
});

test('runtime verification checks binary, notices, both versions and the target architecture', async t => {
  const dir = await scratch(t);
  const executable = path.join(dir, 'Electron.app', 'Contents', 'MacOS', 'Electron');
  await mkdir(path.dirname(executable), { recursive: true });
  const target = 'macos-arm64';
  const actual = { ...versions, platform: 'darwin', arch: 'arm64' };
  const verify = (result = actual) => verifyRuntime(executable, versions, target, async () => result);
  await assert.rejects(verify(), /Missing or empty Electron binary/);
  await writeFile(executable, 'unit test executable marker');
  await assert.rejects(verify(), /Chromium license/);
  const notice = path.join(dir, 'LICENSES.chromium.html');
  await writeFile(notice, '');
  await assert.rejects(verify(), /Chromium license/);
  await writeFile(notice, '<html>third-party notices fixture</html>');
  await assert.rejects(verify({ ...actual, electron: '1' }), /versions differ/);
  await assert.rejects(verify({ ...actual, chromium: '1' }), /versions differ/);
  await assert.rejects(verify({ ...actual, arch: 'x64' }), /platform\/architecture/);
  await verify();
});

test('all layers and their provenance remain connected to the tagged target', () => {
  const source = sections();
  const out = mergeBoms(source, 'review-acde123', 'source-review');
  assert.match(out.serialNumber, /^urn:uuid:[0-9a-f-]{36}$/i);
  assert.equal(out.metadata.component.version, 'review-acde123');
  assert.equal(out.metadata.properties.find(p => p.name === 'lucern:target').value, 'source-review');
  assert.equal(out.components.length, 7);
  assert.deepEqual(out.dependencies[0].dependsOn, ['lucern-python', 'lucern-web', 'lucern-desktop']);
  for (const layer of Object.values(source)) {
    assert.deepEqual(out.components.find(c => c['bom-ref'] === layer.metadata.component['bom-ref']).properties,
      layer.metadata.properties);
    for (const c of layer.components) assert.deepEqual(out.components.find(entry => entry['bom-ref'] === c['bom-ref']), c);
    for (const row of layer.dependencies) assert.ok(out.dependencies.some(entry =>
      entry.ref === row.ref && JSON.stringify(entry.dependsOn) === JSON.stringify(row.dependsOn)));
  }
});

test('malformed, empty, disconnected, wrong-scope and ambiguous inventories fail the merge', () => {
  const validate = (change, pattern) => {
    const input = sections();
    change(input);
    assert.throws(() => mergeBoms(input, 'v1', 'windows-x64'), pattern);
  };
  validate(x => { x.web.specVersion = '1.4'; }, /CycloneDX 1\.5/);
  validate(x => { x.python.components = []; }, /empty component inventory/);
  validate(x => { x.web = x.python; }, /invalid section root/);
  validate(x => { x.web.components[0].version = '1.1'; }, /malformed component purl, version, or ref/);
  validate(x => { x.web.dependencies[0].dependsOn.push('missing'); }, /unknown or duplicate dependency target/);
  validate(x => { x.web.dependencies.push(x.web.dependencies[0]); }, /unknown or duplicate dependency row/);
  validate(x => { x.web.dependencies[0].dependsOn = []; }, /disconnected/);
  validate(x => {
    x.web.components.push(x.desktop.components[0]);
    x.web.dependencies[0].dependsOn.push(x.desktop.components[0].purl);
  }, /Ambiguous ref/);
  validate(x => {
    x.web.components = x.python.components;
    x.web.dependencies[0].dependsOn = x.python.components.map(c => c.purl);
  }, /wrong component ecosystem/);
  validate(x => {
    const tool = { ...x.web.components[0], name: 'packager', group: '@electron',
      purl: 'pkg:npm/%40electron/packager@1.2', 'bom-ref': 'pkg:npm/%40electron/packager@1.2' };
    x.web.components.push(tool);
    x.web.dependencies[0].dependsOn.push(tool.purl);
  }, /build tool/);
});

test('physical inventory without a known importer retains its evidence without a fabricated dependency edge', () => {
  const input = sections();
  const ref = 'pkg:npm/traced-only@2';
  const artifact = { name: 'lucern:inventory-artifact', value: 'node_modules/traced-only/package.json' };
  const extra = { type: 'library', name: 'traced-only', version: '2', purl: ref, 'bom-ref': ref,
    properties: [{ name: 'lucern:relationship', value: 'inventory-only' }, artifact] };
  input.web.components.push(extra);
  const merge = () => mergeBoms(input, 'review', 'source-review');
  const output = merge();
  assert.ok(output.components.includes(extra));
  assert.ok(!output.dependencies.some(row => row.dependsOn.includes(ref)));
  input.web.dependencies.push({ ref, dependsOn: ['missing'] });
  assert.throws(merge, /unknown or duplicate dependency target/);
  input.web.dependencies.pop();
  for (const invalid of ['production lock', '../node_modules/traced-only/package.json', '']) {
    artifact.value = invalid;
    assert.throws(merge, /lacks artifact evidence/);
  }
});

test('source checkout emission, required binary, merge errors and distinct output paths', async t => {
  const dir = await scratch(t);
  for (const file of ['package.json', 'package-lock.json']) {
    await copyFile(new URL('../' + file, import.meta.url), path.join(dir, file));
  }
  const options = {
    output: path.join(dir, 'out', 'sbom-desktop.cdx.json'),
    'merged-output': path.join(dir, 'out', 'Lucern-review.cdx.json'),
    python: path.join(dir, 'python.json'), web: path.join(dir, 'web.json'),
    target: 'source-review',
  };
  await writeFile(options.python, JSON.stringify(product('python')));
  await writeFile(options.web, '{}');
  await assert.rejects(generate({ ...options, 'verify-binary': true }, dir), /requires an installed Electron/);
  await assert.rejects(generate(options, dir), /CycloneDX 1.5/);
  await assert.rejects(access(options.output), { code: 'ENOENT' });
  await assert.rejects(generate({ ...options, web: options.output }, dir), /must be distinct/);
  await writeFile(options.web, JSON.stringify(product('web')));
  await generate(options, dir);
  const shell = JSON.parse(await readFile(options.output));
  assert.equal(shell.metadata.properties[0].value, 'lock-and-upstream');
  assert.equal(JSON.parse(await readFile(options['merged-output'])).metadata.component.version,
    (process.env.RELEASE_TAG || '').trim() || manifest.version);
});
