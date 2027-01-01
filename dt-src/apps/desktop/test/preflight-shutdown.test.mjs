import assert from 'node:assert/strict';
import { mkdtemp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import { readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { runInNewContext } from 'node:vm';

const source = readFileSync(new URL('../src/main.mjs', import.meta.url), 'utf8');
const start = source.indexOf('async function resolveSafeModePreflight(');
const end = source.indexOf('let restoredReady;', start);
assert.ok(start > 0 && end > start);

for (const stage of ['ready', 'apply', 'empty', 'cancel', 'inflight', 'cloud', 'continue', 'fresh', 'invalid']) {
  test('SQLite recovery decisions respect shutdown during ' + stage, async t => {
    const home = await mkdtemp(path.join(tmpdir(), 'preflight-exit-'));
    t.after(() => rm(home, { recursive: true, force: true }));
    const incidentDir = path.join(home, 'data', '.quarantine', 'case');
    const marker = path.join(incidentDir, 'pending');
    await mkdir(incidentDir, { recursive: true });
    await writeFile(marker, 'pending', { flag: 'wx' });
    const incident = {
      original_path: path.join(home, 'data', 'old.db'),
      quarantined_path: path.join(stage === 'invalid' ? home : incidentDir, 'old.db'),
      tier1: { ok: true, path: path.join(incidentDir, 'recovered.db') },
    };
    const cloud = stage === 'cloud';
    const report = {
      safe_mode_required: !cloud, incidents: stage === 'inflight' ? [incident, incident] : [incident],
      cloud_sync_detected: cloud, cloud_sync_paths: cloud ? [home] : [],
    };
    const events = [];
    const context = {
      runtimeHome: home, path, rm, targetKey: path.resolve,
      quitting: false, exitAllowed: false, window: {}, app: { quit() { events.push('quit'); } },
      ui: { language: 'zh' }, process: { env: {} }, SQLITE_PREFLIGHT_TIMEOUT_MS: 1,
      appReadyPromise: Promise.resolve().then(() => {
        if (stage === 'ready' || cloud) context.quitting = true;
      }),
      runtimeBundleConfig: () => ({}), buildIsolatedPythonEnv: () => ({}),
      dialog: { async showMessageBox() {
        events.push('prompt');
        if (['apply', 'empty', 'cancel'].includes(stage)) context.quitting = true;
        return { response: ['empty', 'fresh'].includes(stage) ? 1 : stage === 'cancel' ? 2 : 0 };
      } },
      async execFileAsync(_, args) {
        assert.ok(args.includes('--apply-recovery'));
        events.push('apply');
        if (stage === 'inflight') context.quitting = true;
        return { stdout: JSON.stringify({ applied: true, original_path: incident.original_path }) };
      },
    };
    const decide = runInNewContext('(' + source.slice(start, end).trim() + ')', context);
    if (stage === 'invalid') {
      await assert.rejects(decide({}, report), /Invalid SQLite recovery location/);
      assert.deepEqual(events, ['prompt']);
    } else {
      const result = await decide({}, report);
      const expected = stage === 'ready' || cloud ? [] : ['prompt'];
      if (stage === 'continue' || stage === 'inflight') expected.push('apply');
      assert.deepEqual(events, expected);
      if (stage === 'empty') assert.equal(await readFile(marker, 'utf8'), 'pending');
      if (stage === 'continue' || stage === 'fresh') assert.equal(result.preflightResolved, true);
      else assert.equal(result, null);
    }
    assert.equal(context.exitAllowed, false);
    if (stage === 'fresh') await assert.rejects(readFile(marker), { code: 'ENOENT' });
    else assert.equal(await readFile(marker, 'utf8'), 'pending');
  });
}
