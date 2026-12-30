import assert from 'node:assert/strict';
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
