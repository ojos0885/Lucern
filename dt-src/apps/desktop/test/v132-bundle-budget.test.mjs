import assert from 'node:assert/strict';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { BUNDLE_BUDGETS_MIB, checkBundleBudgets } from '../scripts/check-bundle-budgets.mjs';

test('checkBundleBudgets accepts deliverables within ceilings and blocks bloated artifacts', async t => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-budget-'));
  t.after(() => rm(dir, { recursive: true, force: true }));

  await writeFile(path.join(dir, 'Lucern-Windows-v1.3.2-Setup.exe'), Buffer.alloc(1024 * 1024));
  await writeFile(path.join(dir, 'Lucern-Windows-v1.3.2-Store.msix'), Buffer.alloc(512 * 1024));
  await writeFile(path.join(dir, 'open-deeptutor-core-1.3.2-windows-x64.tar.gz'), Buffer.alloc(256 * 1024));

  const ok = await checkBundleBudgets(dir);
  assert.equal(ok.passed, true);
  assert.equal(ok.checked.length, 3);
  assert.equal(ok.failures.length, 0);

  const tightened = await checkBundleBudgets(dir, { ...BUNDLE_BUDGETS_MIB, windowsSetup: 0.5 });
  assert.equal(tightened.passed, false);
  assert.equal(tightened.failures.length, 1);
  assert.match(tightened.failures[0], /Setup\.exe/);
});
