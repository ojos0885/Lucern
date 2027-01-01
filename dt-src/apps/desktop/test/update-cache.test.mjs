import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import * as cleanup from '../src/response-cleanup.mjs';

const source = readFileSync(new URL('../src/main.mjs', import.meta.url), 'utf8');

function section(first, next) {
  const start = source.indexOf(first);
  const end = source.indexOf(next, start);
  assert.ok(start > 0 && end > start);
  return source.slice(start, end);
}

// Exercise both actual cache call sites without entering the installer or
// creating a window. Handoff verification has already succeeded at this point.
const promote = section('if (promotedFromStaging) {', 'await nativeShellReady;');
const handoff = section('restartReserved = true;', 'await spawnInstaller(').split('return { ok: true, mode: handoff.mode')[0] + '}';

for (const phase of ['promotion', 'handoff']) {
  for (const fault of ['success', 'throw', 'reject', 'stall', 'quit']) {
    test(phase + ' cache clear yields to startup and quit after ' + fault, async t => {
      t.mock.timers.enable({ apis: ['setTimeout'] });
      const app = new EventEmitter();
      const late = Promise.withResolvers();
      const calls = [];
      const coreSession = {
        clearCache() {
          calls.push('clear');
          if (fault === 'throw') throw new Error('network process gone');
          if (fault === 'reject') return Promise.reject(new Error('disk cache unavailable'));
          if (fault === 'success') return Promise.resolve();
          return late.promise;
        },
      };
      let immediate;
      const context = {
        ...cleanup, app, coreSession, quitting: false, restartReserved: false,
        session: { fromPartition(name) { assert.equal(name, 'persist:deeptutor'); return coreSession; } },
        promotedFromStaging: true, handoff: { mode: 'runtime', manifest: 'verified' },
        status() {}, setTimeout, clearTimeout,
        setImmediate(fn) { immediate = fn; },
        async boot(manifest) { calls.push(manifest); },
      };
      const code = phase === 'promotion' ? promote + 'await boot("verified");' : handoff;
      const start = runInNewContext('(async()=>{' + code + '})', context);
      let work;
      try {
        work = start();
        if (phase === 'handoff') {
          await work;
          assert.ok(context.restartReserved);
          work = immediate();
        }
        // Attach an observer before giving a rejected native method a turn.
        const result = work.then(() => true);
        assert.deepEqual(calls, ['clear']);
        if (fault === 'quit') {
          context.quitting = true;
          app.emit('before-quit');
        } else if (fault === 'stall') {
          t.mock.timers.tick(1999);
          await new Promise(resolve => setImmediate(resolve));
          assert.deepEqual(calls, ['clear']);
          t.mock.timers.tick(1);
        }
        assert.ok(await Promise.race([result, new Promise(resolve => setImmediate(() => resolve(false)))]));
        assert.equal(context.restartReserved, false);
        assert.equal(app.listenerCount('before-quit'), 0);
        if (fault === 'stall' || fault === 'quit') late.reject(new Error('late cache failure'));
        await new Promise(resolve => setImmediate(resolve));
        assert.deepEqual(calls, fault === 'quit' ? ['clear'] : ['clear', 'verified']);
      } finally {
        late.resolve();
        await work?.catch(() => {});
        t.mock.timers.reset();
      }
    });
  }
}
