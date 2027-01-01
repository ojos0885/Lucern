import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { runInNewContext } from 'node:vm';

const source = readFileSync(new URL('../src/attached.mjs', import.meta.url), 'utf8');
const begin = source.indexOf('function helper(operation, signal) {');
const end = source.indexOf('function allowed(url)', begin);
assert.ok(begin > 0 && end > begin);

function fixture() {
  const children = [];
  const timers = new Set();
  const context = {
    path, python: 'pythonw.exe', desktop: 'sandbox', home: 'sandbox', process: { env: {} },
    serviceOwner: undefined, label: key => key, registerLogSecret() {},
    buildIsolatedPythonEnv() { return {}; },
    createRedactingWriter() { return { write() {}, flush() {} }; },
    setTimeout(fn) { timers.add(fn); return fn; },
    clearTimeout(fn) { timers.delete(fn); },
    spawn(_python, _args, options) {
      const child = Object.assign(new EventEmitter(), {
        stdin: { end() { this.writableEnded = true; } },
        stdout: new EventEmitter(), stderr: new EventEmitter(), kill() {},
      });
      options.signal?.addEventListener('abort', () => child.emit('error', options.signal.reason), { once: true });
      children.push(child);
      return child;
    },
  };
  runInNewContext(source.slice(begin, end), context);
  return { context, children, timers };
}

test('aborting the fallback launcher waits for child close after its error event', async () => {
  const { context, children, timers } = fixture();
  const controller = new AbortController();
  let settled = false;
  const work = context.helper('--startup-page', controller.signal).finally(() => { settled = true; });
  const failure = assert.rejects(work, error => error === controller.signal.reason);
  controller.abort();
  await new Promise(resolve => setImmediate(resolve));
  const beforeClose = settled;
  children[0].emit('close', null);
  await failure;
  assert.equal(beforeClose, false);
  assert.equal(timers.size, 0);
});
