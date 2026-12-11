import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { realpathSync } from 'node:fs';
import { cp, mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';

test('an installed native shortcut enters the owned launcher and a legacy home keeps its VBS entry', {
  skip: process.platform !== 'win32',
}, async (t) => {
  const root = realpathSync.native(await mkdtemp(path.join(os.tmpdir(), 'lucern shortcut ')));
  t.after(() => rm(root, { recursive: true, force: true }));
  const desktop = path.join(root, 'desktop');
  const shortcuts = path.join(root, 'links');
  const pythonw = path.join(root, '.venv/Scripts/pythonw.exe');
  await Promise.all([mkdir(desktop), mkdir(shortcuts), mkdir(path.dirname(pythonw), { recursive: true })]);
  const script = path.join(desktop, 'fix-shortcut-vbs.ps1');
  await cp(fileURLToPath(new URL('../platforms/windows-x64/local-launcher/fix-shortcut-vbs.ps1', import.meta.url)), script);
  const link = path.join(shortcuts, 'Lucern.lnk');
  function generate() {
    execFileSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
      '-File', script, '-ShortcutDirectory', shortcuts], { windowsHide: true });
    const read = '$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LUCERN_TEST_LINK);' +
      '[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);' +
      '@{target=$s.TargetPath;args=$s.Arguments;cwd=$s.WorkingDirectory}|ConvertTo-Json -Compress';
    return JSON.parse(execFileSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', read], {
      windowsHide: true, env: { ...process.env, LUCERN_TEST_LINK: link }, encoding: 'utf8',
    }));
  }
  const legacy = generate();
  assert.equal(path.basename(legacy.target).toLowerCase(), 'wscript.exe');
  assert.equal(legacy.args, '"' + path.join(desktop, 'launch-desktop.vbs') + '"');
  const entry = path.join(desktop, 'desktop_launch.py');
  await mkdir(path.join(desktop, 'native'));
  await Promise.all([writeFile(entry, ''), writeFile(pythonw, ''), writeFile(path.join(desktop, 'native/runtime.json'), '{}')]);
  const native = generate();
  assert.equal(native.target, pythonw);
  assert.equal(native.cwd, desktop);
  assert.equal(native.args, '-E -s -S -B -X utf8 "' + entry + '"');
});
