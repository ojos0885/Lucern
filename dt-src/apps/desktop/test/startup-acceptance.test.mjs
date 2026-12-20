import assert from 'node:assert/strict';
import test from 'node:test';
import { measureStartup } from '../scripts/check-startup-metrics.mjs';

function fixture() {
  return ['bundled', 'attached'].flatMap((host) => Array.from({ length: 20 }, () => ({
    host, observed: true, graceful_exit: true, backend_clean_exit: host === 'bundled' ? true : undefined, private_desktop_verified: true, owned_processes_after_quit: 0,
    action: { focused: true, hydrated: true }, splash_ms: 300, backend_ms: 2400,
    paint_ms: 500, total_ms: 3200, process_to_usable_ms: 3800,
  })));
}

test('cold acceptance uses the first process and every phase at nearest-rank P95', () => {
  const rows = fixture();
  rows[0].process_to_usable_ms = 4600;
  assert.equal(measureStartup(rows).bundled.passed, true);
  rows[1].process_to_usable_ms = 4050;
  assert.equal(measureStartup(rows).bundled.p95.process_to_usable_ms, 4050);
  assert.equal(measureStartup(rows).bundled.passed, false);
  rows[20].backend_ms = rows[21].backend_ms = 2510;
  assert.equal(measureStartup(rows).attached.passed, false);
});

test('a missing observation, inactive control or surviving service fails the host', () => {
  for (const failed of [{ observed: false }, { action: { focused: false, hydrated: true } },
    { graceful_exit: false }, { backend_clean_exit: false }, { backend_clean_exit: undefined }, { private_desktop_verified: false }, { owned_processes_after_quit: 1 }]) {
    const rows = fixture();
    Object.assign(rows[0], failed);
    assert.equal(measureStartup(rows).bundled.passed, false);
    assert.equal(measureStartup(rows).bundled.independently_verified, 19);
  }
  const partial = fixture();
  delete partial[2].paint_ms;
  assert.equal(measureStartup(partial).bundled.passed, false);
  const rows = fixture();
  rows[0] = { host: 'bundled', observed: false };
  assert.equal(measureStartup(rows).bundled.count, 20);
  assert.equal(measureStartup(rows).bundled.passed, false);
  assert.equal(measureStartup(rows).bundled.p95.process_to_usable_ms, null);
});

test('product-only logs keep the Electron-ready phase clock', () => {
  const rows = fixture().map(({ host, splash_ms, backend_ms, paint_ms, total_ms }) =>
    ({ host, splash_ms, backend_ms, paint_ms, total_ms }));
  const result = measureStartup(rows);
  assert.equal(result.bundled.clock, 'electron-ready');
  assert.equal(result.bundled.passed, true);
  assert.equal(result.bundled.p95.process_to_usable_ms, undefined);
  assert.throws(() => measureStartup(rows.slice(1)), /requires 20/);
});

test('the Windows Shell dispatch clock is reported separately from process creation', () => {
  const rows = fixture();
  for (const row of rows.filter((sample) => sample.host === 'attached')) {
    row.shell_dispatch_ms = 1200;
    row.shell_dispatch_to_usable_ms = row.process_to_usable_ms + 1200;
  }
  const result = measureStartup(rows);
  assert.equal(result.attached.passed, true);
  assert.equal(result.attached.shell_dispatch_within_4s, false);
  assert.equal(result.attached.p95.shell_dispatch_to_usable_ms, 5000);
});


test('the Windows observer can focus the current first-run actions and rejects covered or disabled ones', async () => {
  const { readFile } = await import('node:fs/promises');
  const { runInNewContext } = await import('node:vm');
  const source = await readFile(new URL('../scripts/benchmark-startup.py', import.meta.url), 'utf8');
  const expression = source.match(/ACTION_PROOF = """([\s\S]*?)"""/)[1];
  for (const testid of ['onboarding-try-sample-btn', 'wizard-tab-apikey']) {
    let covered = false;
    const control = {
      __reactFiber$entry: {}, dataset: { testid }, disabled: false,
      getBoundingClientRect: () => ({ width: 72, height: 24, left: 4, right: 76, top: 4, bottom: 28 }),
      contains: node => node === control, closest: () => null,
      focus() { document.activeElement = this; },
    };
    const document = {
      querySelectorAll: selector => selector.includes('[data-testid="' + testid + '"]') ? [control] : [],
      elementFromPoint: () => covered ? null : control,
    };
    const run = () => runInNewContext(expression, {
      document, location: { pathname: '/chat' }, innerWidth: 1280, innerHeight: 800,
      getComputedStyle: () => ({ visibility: 'visible', opacity: '1' }),
    });
    const proof = run();
    assert.equal(proof.type, testid);
    assert.equal(proof.hydrated && proof.focused, true);
    covered = true;
    assert.equal(run().type, 'missing');
    covered = false;
    control.disabled = true;
    assert.equal(run().type, 'missing');
  }
});

test('pinned source key tolerates checkout newlines only', async () => {
  const { samePinnedPem } = await import('../scripts/lib/benchmark-runtime.mjs');
  const source = Buffer.from('begin\nsample\nend\n');
  const windows = 'begin\r\nsample\r\nend\r\n';
  assert.equal(samePinnedPem(source, Buffer.from(windows)), true);
  assert.equal(samePinnedPem(Buffer.from(windows), source), true);
  assert.equal(samePinnedPem(source, Buffer.from(windows.replace('sample', 'Sample'))), false);
  assert.equal(samePinnedPem(source, Buffer.from(windows + windows)), false);
});

test('the pre-expanded Windows benchmark verifies the signed entry points without an archive', async t => {
  const { generateKeyPairSync, sign } = await import('node:crypto');
  const { mkdir, mkdtemp, rm, writeFile } = await import('node:fs/promises');
  const { tmpdir } = await import('node:os');
  const path = await import('node:path');
  const { canonicalManifest, criticalPaths, sha256 } = await import('../src/bundles.mjs');
  const { benchmarkRuntime } = await import('../scripts/lib/benchmark-runtime.mjs');
  const base = await mkdtemp(path.join(tmpdir(), 'lucern-expanded-'));
  t.after(() => rm(base, { recursive: true, force: true }));
  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const manifest = {
    formatVersion: 1, protocolVersion: 1, platform: 'win32', arch: 'x64', nodeRuntime: 'electron',
    runtimeId: '1.4.2-test-x64', archive: 'core.tar.gz', sha256: 'f'.repeat(64), criticalFiles: {},
  };
  const destination = path.join(base, 'runtime');
  for (const item of criticalPaths('win32', manifest)) {
    const file = path.join(destination, item);
    await mkdir(path.dirname(file), { recursive: true });
    await writeFile(file, item);
    manifest.criticalFiles[item] = await sha256(file);
  }
  await writeFile(path.join(destination, 'BUILD_INFO.json'), '{}');
  manifest.signature = sign(null, Buffer.from(canonicalManifest(manifest)), privateKey).toString('base64');
  await mkdir(path.join(base, 'seed'));
  await writeFile(path.join(base, 'seed/runtime.json'), JSON.stringify(manifest));
  const root = path.join(base, 'unused');
  const installed = await benchmarkRuntime(base, root, publicKey);
  assert.equal(installed.layout, 'pre-expanded');
  assert.equal(installed.destination, destination);
  await assert.rejects(benchmarkRuntime(base, root, generateKeyPairSync('ed25519').publicKey), /signature/);
  await writeFile(path.join(destination, 'web/server.js'), 'modified');
  await assert.rejects(benchmarkRuntime(base, root, publicKey), /integrity/);
});
