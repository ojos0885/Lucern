import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { setImmediate as nextTurn } from 'node:timers/promises';

import { createPdfHandoffBridge } from '../src/pdf-handoff.mjs';

async function samplePdf(t) {
  const root = await mkdtemp(path.join(tmpdir(), 'lucern-pdf-offline-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const file = path.join(root, 'pending.pdf');
  await writeFile(file, '%PDF-1.7\nfixture\n%%EOF');
  return file;
}

for (const missing of ['origin', 'transport']) {
  test('a missing backend ' + missing + ' defers PDF upload until readiness without spinning', async t => {
    const file = await samplePdf(t);
    let ready = false, attempts = 0, uploads = 0;
    const delivered = [];
    const contents = { send: (_, payload) => delivered.push(payload.materialId) };
    const fetch = async url => {
      if (url.includes('/materials')) {
        uploads++;
        return Response.json({ material_id: 'fixture' });
      }
      return Response.json({ workspaces: [
        { workspace_id: 'space', tabs: [{ material_id: 'fixture' }] },
      ] });
    };
    const bridge = createPdfHandoffBridge({
      // Bound a regression so an endlessly requeued microtask cannot hang the test runner.
      getTargetWebContents: () => attempts < 16 ? contents : null,
      getBackendOrigin: () => {
        attempts++;
        return !ready && missing === 'origin' ? '' : 'http://127.0.0.1:8001';
      },
      getFetchImpl: () => !ready && missing === 'transport' ? null : fetch,
    });
    const entry = bridge.capturePdf(file);
    assert.ok(entry);
    await nextTurn();
    assert.equal(attempts, 1);
    assert.equal(uploads, 0);
    assert.equal(bridge.peekPendingPdf(), entry);
    assert.equal(bridge.consumePendingPdf(), null);
    ready = true;
    assert.ok(await bridge.flushToTarget());
    assert.equal(await bridge.flushToTarget(), false);
    assert.deepEqual(delivered, ['fixture']);
    assert.equal(uploads, 1);
    assert.equal(attempts, 2);
  });
}

for (const rejected of ['upload', 'lookup', 'create']) {
  test('PDF handoff releases the unread ' + rejected + ' error body without waiting on it', { timeout: 3000 }, async t => {
    const file = await samplePdf(t);
    const cancelled = [];
    const deliveries = [];
    const release = Promise.withResolvers();
    const bridge = createPdfHandoffBridge({
      getBackendOrigin: () => 'http://127.0.0.1:8001',
      getFetchImpl: () => async url => {
        const operation = url.includes('/materials') ? 'upload' : url.includes('?navigation') ? 'lookup' : 'create';
        if (operation === rejected) {
          return new Response(new ReadableStream({
            cancel() {
              cancelled.push(operation);
              if (operation === 'lookup') throw new Error('transport already closed');
              return release.promise;
            },
          }), { status: 503 });
        }
        if (operation === 'upload') return Response.json({ material_id: 'fixture' });
        if (operation === 'lookup') return Response.json({ workspaces: [] });
        return Response.json({ workspace_id: 'fallback' });
      },
    });
    assert.ok(bridge.capturePdf(file));
    try {
      assert.ok(await bridge.flushToTarget({ send: (_, msg) => deliveries.push(msg) }));
      assert.deepEqual(cancelled, [rejected]);
      assert.equal(deliveries.length, 1);
      assert.equal(deliveries[0].imported, rejected !== 'upload');
      assert.equal(deliveries[0].workspaceId, rejected === 'lookup' ? 'fallback' : null);
    } finally {
      release.resolve();
    }
  });
}

for (const blocked of ['read', 'upload', 'lookup', 'create']) {
  test('opening another PDF aborts the previous ' + blocked + ' and only delivers the latest import', { timeout: 5000 }, async t => {
    const file = await samplePdf(t);
    const next = path.join(path.dirname(file), 'second.pdf');
    await writeFile(next, '%PDF-1.7\nnew\n%%EOF');
    const entered = Promise.withResolvers(), release = Promise.withResolvers();
    const calls = [], sent = [], failures = [];
    let first = true;
    const contents = { send: (_, payload) => sent.push(payload.fileName) };
    async function visit(step, signal) {
      calls.push(step);
      if (step === blocked && first) {
        first = false;
        entered.resolve(signal);
        await release.promise;
      }
    }
    const bridge = createPdfHandoffBridge({
      getTargetWebContents: () => contents,
      getBackendOrigin: () => 'http://127.0.0.1:8001',
      onError: err => failures.push(err),
      readFileImpl: async (name, options) => {
        await visit('read', options?.signal);
        return Buffer.from(name);
      },
      getFetchImpl: () => async (url, { signal }) => {
        const step = url.includes('/materials') ? 'upload' : url.includes('?navigation') ? 'lookup' : 'create';
        await visit(step, signal);
        if (step === 'upload') return Response.json({ material_id: 'item' });
        if (step === 'lookup') return Response.json({ workspaces: [] });
        return Response.json({ workspace_id: 'space' });
      },
    });
    bridge.capturePdf(file);
    const signal = await entered.promise;
    try {
      assert.ok(bridge.capturePdf(next));
      assert.equal(signal?.aborted, true);
    } finally {
      // Simulate a transport completing successfully despite the abort.
      release.resolve();
    }
    await t.waitFor(() => assert.equal(sent.length, 1), { timeout: 3000 });
    const complete = ['read', 'upload', 'lookup', 'create'];
    assert.deepEqual(calls, [...complete.slice(0, complete.indexOf(blocked) + 1), ...complete]);
    assert.deepEqual(sent, ['second.pdf']);
    assert.equal(bridge.consumePendingPdf().fileName, 'second.pdf');
    assert.deepEqual(failures, []);
  });
}

for (const phase of ['queued', 'upload', 'navigation']) {
  test('quit releases a PDF handoff during ' + phase + ' and rejects late opens', { timeout: 5000 }, async t => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const file = await samplePdf(t);
    const contents = new EventEmitter();
    const reached = Promise.withResolvers(), release = Promise.withResolvers();
    let loading = phase === 'queued', sends = 0, approvals = 0, uploads = 0;
    contents.isLoading = () => loading;
    contents.send = () => { sends++; };
    const bridge = createPdfHandoffBridge({
      getTargetWebContents: () => contents,
      approvePdfFile: () => { approvals++; },
      getBackendOrigin: () => 'http://127.0.0.1:8001',
      navigateMainWindow: () => { reached.resolve(); return true; },
      getFetchImpl: () => async (url, { signal }) => {
        if (url.includes('/materials')) {
          uploads++;
          if (phase === 'upload') {
            reached.resolve(signal);
            await release.promise;
          }
          return Response.json({ material_id: 'pending' });
        }
        return Response.json({ workspaces: [
          { workspace_id: 'space', tabs: [{ material_id: 'pending' }] },
        ] });
      },
    });
    bridge.attachWebContents(contents);
    assert.ok(bridge.capturePdf(file));
    let signal;
    try {
      if (!loading) signal = await reached.promise;
      assert.equal(contents.listenerCount('did-finish-load'), phase === 'navigation' ? 2 : 1);
      bridge.dispose();
      bridge.dispose();
      if (phase === 'upload') assert.equal(signal.aborted, true);
      assert.equal(contents.listenerCount('did-finish-load'), 0);
    } finally {
      release.resolve();
    }
    loading = false;
    bridge.attachWebContents(contents);
    contents.emit('did-finish-load');
    await nextTurn();
    t.mock.timers.tick(5000);
    assert.equal(sends, 0);
    assert.equal(uploads, phase === 'queued' ? 0 : 1);
    assert.equal(bridge.consumePendingPdf(), null);
    assert.equal(bridge.peekPendingPdf(), null);
    assert.equal(bridge.capturePdf(file), null);
    assert.equal(approvals, 1);
    assert.equal(contents.listenerCount('did-finish-load'), 0);
  });
}
