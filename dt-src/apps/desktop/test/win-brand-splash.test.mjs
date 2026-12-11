import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { PassThrough } from 'node:stream';
import test from 'node:test';
import { isWindowsBrandSplashEnabled, startWindowsBrandSplash } from '../src/win-brand-splash.mjs';

test('native splash marks only a confirmed GDI paint and releases the helper on handoff', () => {
  const child = Object.assign(new EventEmitter(), { stdin: new PassThrough(), stdout: new PassThrough() });
  let frames = 0;
  const close = startWindowsBrandSplash('managed-python', 'icon.ico', () => ++frames, (binary, args, options) => {
    assert.equal(binary, 'managed-python');
    assert.equal(args.at(-1), 'icon.ico');
    assert.deepEqual(options.stdio, ['pipe', 'pipe', 'ignore']);
    return child;
  });
  child.stdout.write('pai');
  assert.equal(frames, 0);
  child.stdout.write('nted\r\n');
  child.stdout.write('painted\n');
  assert.equal(frames, 1);
  close();
  close();
  assert.equal(child.stdin.writableEnded, true);
});

test('a late paint after the Chromium splash takes over cannot replace its measurement', () => {
  const child = Object.assign(new EventEmitter(), { stdin: new PassThrough(), stdout: new PassThrough() });
  let frames = 0;
  const close = startWindowsBrandSplash('python', 'icon.ico', () => ++frames, () => child);
  close();
  child.stdout.write('painted\n');
  assert.equal(frames, 0);
});

test('Win32 GDI brand splash is disabled by default and requires explicit opt-in', () => {
  assert.equal(isWindowsBrandSplashEnabled({}), false);
  assert.equal(isWindowsBrandSplashEnabled({ DEEPTUTOR_WIN32_BRAND_SPLASH: '0' }), false);
  assert.equal(isWindowsBrandSplashEnabled({ DEEPTUTOR_WIN32_BRAND_SPLASH: 'true' }), false);
  assert.equal(isWindowsBrandSplashEnabled({ DEEPTUTOR_WIN32_BRAND_SPLASH: '1' }), true);
});
