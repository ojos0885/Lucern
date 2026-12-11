import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const SRC_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../src');

test('main.mjs intercepts app-command browser-backward/forward and blocks shellURL back-navigation', () => {
  const mainSrc = readFileSync(path.join(SRC_ROOT, 'main.mjs'), 'utf8');
  assert.match(mainSrc, /window\.on\('app-command',\s*\(event,\s*command\)\s*=>/);
  assert.match(mainSrc, /'browser-backward'/);
  assert.match(mainSrc, /'browser-forward'/);
  assert.match(mainSrc, /event\.preventDefault\(\)/);
  assert.match(mainSrc, /content\.send\('desktop:nav-history',\s*command === 'browser-backward' \? 'back' : 'forward'\)/);
  assert.match(mainSrc, /targetUrl === shellURL \|\| targetUrl\.startsWith\('file:\/\/'\)/);
  assert.doesNotMatch(mainSrc, /navigationHistory\.goBack/);
});

test('learning-browser-preload.cjs exposes onNavigateHistory on deeptutorDesktop and unsubscribes cleanly', () => {
  const preloadSrc = readFileSync(path.join(SRC_ROOT, 'learning-browser-preload.cjs'), 'utf8');
  assert.match(preloadSrc, /onNavigateHistory:/);
  assert.match(preloadSrc, /desktop:nav-history/);
  assert.match(preloadSrc, /removeListener\('desktop:nav-history'/);
});
