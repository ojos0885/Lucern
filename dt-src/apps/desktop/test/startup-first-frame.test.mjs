import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { startupMetrics } from '../src/startup-metrics.mjs';

test('the first confirmed frame keeps its timestamp and source through the Chromium handoff', async () => {
  const directory = await mkdtemp(path.join(os.tmpdir(), 'lucern-frame-test-'));
  try {
    let now = 0;
    const mark = startupMetrics(directory, 'bundled', () => now);
    await mark('ready');
    now = 110;
    const before = Date.now();
    await mark('splash', 'win32-brand');
    const after = Date.now();
    now = 320;
    await mark('splash', 'electron-status');
    now = 2300;
    await mark('backend');
    now = 2700;
    await mark('paint');
    const sample = JSON.parse(await readFile(path.join(directory, 'data/user/logs/startup-metrics.jsonl'), 'utf8'));
    assert.equal(sample.splash_source, 'win32-brand');
    assert.equal(sample.splash_ms, 110);
    assert.ok(Date.parse(sample.first_frame_timestamp) >= before && Date.parse(sample.first_frame_timestamp) <= after);
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

test('electron-status records a clean single-splash first frame when Win32 GDI splash is disabled', async () => {
  const directory = await mkdtemp(path.join(os.tmpdir(), 'lucern-single-splash-test-'));
  try {
    let now = 0;
    const mark = startupMetrics(directory, 'bundled', () => now);
    await mark('ready');
    now = 95;
    await mark('splash', 'electron-status');
    now = 1800;
    await mark('backend');
    now = 2150;
    await mark('paint');
    const sample = JSON.parse(await readFile(path.join(directory, 'data/user/logs/startup-metrics.jsonl'), 'utf8'));
    assert.equal(sample.splash_source, 'electron-status');
    assert.equal(sample.splash_ms, 95);
    assert.equal(sample.total_ms, 2150);
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});
