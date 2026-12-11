import assert from 'node:assert/strict';
import test from 'node:test';
import { measureStartup } from '../scripts/check-startup-metrics.mjs';

function fixture() {
  return ['bundled', 'attached'].flatMap((host) => Array.from({ length: 20 }, () => ({
    host, observed: true, graceful_exit: true, private_desktop_verified: true, owned_processes_after_quit: 0,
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
    { graceful_exit: false }, { private_desktop_verified: false }, { owned_processes_after_quit: 1 }]) {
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
