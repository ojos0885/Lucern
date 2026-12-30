import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

test('installer smoke tests never snapshot or restore the signed-in user’s settings', async () => {
  // Detect a regression without running the unsafe fixture, including on non-Windows CI.
  const driver = await readFile(new URL('win-plan-b-installer.test.mjs', import.meta.url), 'utf8');
  const hostAccess = driver.split(/\r?\n/).filter(line =>
    /reg\.exe|Registry\]::CurrentUser|os\.homedir\(|process\.env\.APPDATA\b/i.test(line));
  assert.deepEqual(hostAccess, []);
});
