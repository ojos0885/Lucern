import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { createWindowsPortableZip, findSevenZip } from '../scripts/lib/windows-zip.mjs';
import {
  auditPortableZip,
  PORTABLE_ZIP_LIMITS,
} from '../scripts/check-portable-zip.mjs';
import {
  bundlePurePythonSdks,
  pruneRuntime,
} from '../scripts/prune-runtime.mjs';
import { isRuntimeSource } from '../scripts/lib/distribution.mjs';
import { systemTar } from '../src/platform.mjs';

test('createWindowsPortableZip emits standard non-streaming Deflate ZIP under Lucern/ and leaves source intact', async t => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-portable-zip-'));
  t.after(() => rm(dir, { recursive: true, force: true }));

  const built = path.join(dir, 'Lucern-win32-x64');
  await mkdir(path.join(built, 'resources', 'app'), { recursive: true });
  await writeFile(path.join(built, 'Lucern.exe'), 'FAKE-EXE-CONTENT', 'utf8');
  await writeFile(path.join(built, 'lucern.portable'), '{"portable":true}\n', 'utf8');
  await writeFile(path.join(built, 'resources', 'app', 'index.js'), 'console.log("ok");\n', 'utf8');

  const outZip = path.join(dir, 'Lucern-Windows-v1.3.5-Portable.zip');
  const builtRes = await createWindowsPortableZip({ sourceDir: built, outZip, topLevelName: 'Lucern' });
  assert.ok(existsSync(outZip));
  // Junction cleanup must NEVER delete or modify sourceDir files.
  assert.equal(await readFile(path.join(built, 'Lucern.exe'), 'utf8'), 'FAKE-EXE-CONTENT');

  const audit = await auditPortableZip(outZip);
  assert.equal(audit.passed, true, `unexpected audit failures: ${audit.failures.join('; ')}`);
  assert.equal(audit.streamingEntriesCount, 0);
  assert.equal(audit.fileCount, 3);
  assert.ok(audit.longestEntry.startsWith('Lucern/'));

  // On Windows, also explicitly verify the .NET ZipFile fallback path when 7z is bypassed.
  if (process.platform === 'win32' && findSevenZip()) {
    assert.equal(builtRes.engine, '7z');
    const dotNetZip = path.join(dir, 'Lucern-Windows-v1.3.5-DotNet-Portable.zip');
    const dotNetRes = await createWindowsPortableZip({
      sourceDir: built,
      outZip: dotNetZip,
      topLevelName: 'Lucern',
      preferDotNet: true,
    });
    assert.equal(dotNetRes.engine, 'dotnet-zipfile');
    const dotNetAudit = await auditPortableZip(dotNetZip);
    assert.equal(dotNetAudit.passed, true, `dotnet audit failures: ${dotNetAudit.failures.join('; ')}`);
    assert.equal(dotNetAudit.streamingEntriesCount, 0);
    assert.equal(dotNetAudit.fileCount, 3);
  }
});

test('auditPortableZip rejects bsdtar streaming flag=0x08, bad top-level prefix, over-length paths, and forbidden bloat', async t => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-portable-neg-'));
  t.after(() => rm(dir, { recursive: true, force: true }));

  const built = path.join(dir, 'Lucern-win32-x64');
  const deepDir = path.join(
    built,
    'resources/runtime/python/Lib/site-packages/litellm/proxy/_experimental/out/models',
  );
  await mkdir(deepDir, { recursive: true });
  await writeFile(path.join(deepDir, 'very_long_unused_dashboard_asset_payload_file.txt'), 'bloat', 'utf8');

  // 1. Over-length + wrong prefix + forbidden substring caught cleanly
  const badZip = path.join(dir, 'bad-prefix-Portable.zip');
  await createWindowsPortableZip({ sourceDir: built, outZip: badZip, topLevelName: 'Lucern-win32-x64' });
  const badAudit = await auditPortableZip(badZip, { ...PORTABLE_ZIP_LIMITS, maxEntryPathLen: 120 });
  assert.equal(badAudit.passed, false);
  assert.ok(badAudit.failures.some(f => f.includes("Lucern/")));
  assert.ok(badAudit.failures.some(f => f.includes('exceeds ceiling')));
  assert.ok(badAudit.failures.some(f => f.includes('unpruned bloated')));

  // 2. bsdtar --format zip on Windows sets flag=0x08 (streaming data descriptor) -> MUST FAIL audit
  if (process.platform === 'win32') {
    const tarZip = path.join(dir, 'bsdtar-streaming-Portable.zip');
    execFileSync(systemTar(), ['--format', 'zip', '-cf', tarZip, '-C', dir, 'Lucern-win32-x64'], { stdio: 'ignore' });
    const tarAudit = await auditPortableZip(tarZip);
    assert.equal(tarAudit.passed, false);
    assert.ok(tarAudit.streamingEntriesCount > 0, 'expected bsdtar zip to exhibit streaming flag=0x08');
    assert.ok(tarAudit.failures.some(f => f.includes('flag=0x08')));
  }
});

test('pruneRuntime strips litellm/_experimental + unused botocore/data + bundles pure-Python openai/anthropic via .pth', async t => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-prune-winpath-'));
  t.after(() => rm(dir, { recursive: true, force: true }));

  const runtimeDir = path.join(dir, 'runtime');
  const sp = path.join(runtimeDir, 'python', 'Lib', 'site-packages');
  // 1. Unused litellm/proxy bloat & rust_bridge native binary + active litellm/proxy/common_utils & loader.py
  await mkdir(path.join(sp, 'litellm', 'proxy', '_experimental', 'out'), { recursive: true });
  await writeFile(path.join(sp, 'litellm', 'proxy', '_experimental', 'out', 'dash.txt'), 'x');
  await mkdir(path.join(sp, 'litellm', 'proxy', 'swagger'), { recursive: true });
  await writeFile(path.join(sp, 'litellm', 'proxy', 'swagger', 'ui.js'), 'swagger');
  await mkdir(path.join(sp, 'litellm', 'proxy', 'client'), { recursive: true });
  await writeFile(path.join(sp, 'litellm', 'proxy', 'client', 'cli.py'), 'cli');
  await writeFile(path.join(sp, 'litellm', 'proxy', '_lazy_openapi_snapshot.json'), '{}');
  await mkdir(path.join(sp, 'litellm', 'rust_bridge'), { recursive: true });
  await writeFile(path.join(sp, 'litellm', 'rust_bridge', 'loader.py'), 'def load(): return None\n');
  await writeFile(path.join(sp, 'litellm', 'rust_bridge', '_native.pyd'), 'rust-native');
  await mkdir(path.join(sp, 'litellm', 'proxy', 'common_utils'), { recursive: true });
  await writeFile(path.join(sp, 'litellm', 'proxy', 'common_utils', '__init__.py'), '');

  // 1b. Dead repo README/release media under core/assets (keep core/assets/roster!)
  await mkdir(path.join(runtimeDir, 'core', 'assets', 'figs'), { recursive: true });
  await writeFile(path.join(runtimeDir, 'core', 'assets', 'figs', 'banner.png'), 'png');
  await mkdir(path.join(runtimeDir, 'core', 'assets', 'README'), { recursive: true });
  await writeFile(path.join(runtimeDir, 'core', 'assets', 'README', 'shot.png'), 'png');
  await mkdir(path.join(runtimeDir, 'core', 'assets', 'releases'), { recursive: true });
  await writeFile(path.join(runtimeDir, 'core', 'assets', 'releases', 'v1.png'), 'png');
  await mkdir(path.join(runtimeDir, 'core', 'assets', 'roster'), { recursive: true });
  await writeFile(path.join(runtimeDir, 'core', 'assets', 'roster', 'avatar.png'), 'keep');

  // 2. botocore/data: keep bedrock & endpoints.json, prune license-manager-linux-subscriptions
  await mkdir(path.join(sp, 'botocore', 'data', 'bedrock', '2023-04-20'), { recursive: true });
  await writeFile(path.join(sp, 'botocore', 'data', 'bedrock', '2023-04-20', 'service-2.json'), '{}');
  await writeFile(path.join(sp, 'botocore', 'data', 'endpoints.json'), '{}');
  await mkdir(path.join(sp, 'botocore', 'data', 'license-manager-linux-subscriptions', '2018-05-10'), { recursive: true });
  await writeFile(
    path.join(sp, 'botocore', 'data', 'license-manager-linux-subscriptions', '2018-05-10', 'endpoint-rule-set-1.json.gz'),
    'gz',
  );

  // 3. Pure-Python anthropic (with PEP 420 namespace subpackage _decoders lacking __init__.py) + .dist-info
  await mkdir(path.join(sp, 'anthropic', '_decoders'), { recursive: true });
  await writeFile(path.join(sp, 'anthropic', '__init__.py'), 'from ._decoders.jsonl import VAL\n');
  await writeFile(path.join(sp, 'anthropic', '_decoders', 'jsonl.py'), 'VAL = 42\n');
  await mkdir(path.join(sp, 'anthropic-2.3.0.dist-info'), { recursive: true });
  await writeFile(path.join(sp, 'anthropic-2.3.0.dist-info', 'METADATA'), 'Name: anthropic\nVersion: 2.3.0\n');

  // 4. Native-binary package must NOT be bundled into zipimport
  await mkdir(path.join(sp, 'openai'), { recursive: true });
  await writeFile(path.join(sp, 'openai', '__init__.py'), 'NATIVE = True\n');
  await writeFile(path.join(sp, 'openai', '_fake_native.pyd'), 'binary');

  // 5. youtube_transcript_api/test dead fixture + Electron locales + node dir
  await mkdir(path.join(sp, 'youtube_transcript_api', 'test'), { recursive: true });
  await writeFile(path.join(sp, 'youtube_transcript_api', 'test', 'fixture.json'), '{}');
  const electronDir = path.join(dir, 'electron');
  await mkdir(path.join(electronDir, 'locales'), { recursive: true });
  await writeFile(path.join(electronDir, 'locales', 'zh-CN.pak'), 'zh');
  await writeFile(path.join(electronDir, 'locales', 'fr.pak'), 'fr');
  await mkdir(path.join(runtimeDir, 'node'), { recursive: true });
  await writeFile(path.join(runtimeDir, 'node', 'node.exe'), 'node');
  await writeFile(path.join(runtimeDir, 'node', 'npm.cmd'), 'npm');

  const summary = await pruneRuntime({ runtimeDir, electronDir });
  assert.equal(summary.localesRemoved, 1);
  assert.equal(summary.nodeRemoved, 1);

  assert.equal(existsSync(path.join(sp, 'litellm', 'proxy', '_experimental')), false);
  assert.equal(existsSync(path.join(sp, 'litellm', 'proxy', 'swagger')), false);
  assert.equal(existsSync(path.join(sp, 'litellm', 'proxy', 'client')), false);
  assert.equal(existsSync(path.join(sp, 'litellm', 'proxy', '_lazy_openapi_snapshot.json')), false);
  assert.equal(existsSync(path.join(sp, 'litellm', 'rust_bridge', '_native.pyd')), false);
  assert.equal(existsSync(path.join(sp, 'litellm', 'rust_bridge', 'loader.py')), true);
  assert.equal(existsSync(path.join(sp, 'litellm', 'proxy', 'common_utils', '__init__.py')), true);
  assert.equal(summary.coreAssetsRemoved, 3);
  assert.equal(existsSync(path.join(runtimeDir, 'core', 'assets', 'figs')), false);
  assert.equal(existsSync(path.join(runtimeDir, 'core', 'assets', 'README')), false);
  assert.equal(existsSync(path.join(runtimeDir, 'core', 'assets', 'releases')), false);
  assert.equal(existsSync(path.join(runtimeDir, 'core', 'assets', 'roster', 'avatar.png')), true);
  assert.equal(isRuntimeSource(dir, path.join(dir, 'assets', 'figs', 'banner.png')), false);
  assert.equal(isRuntimeSource(dir, path.join(dir, 'assets', 'README', 'shot.png')), false);
  assert.equal(isRuntimeSource(dir, path.join(dir, 'assets', 'releases', 'v1.png')), false);
  assert.equal(isRuntimeSource(dir, path.join(dir, 'assets', 'roster', 'avatar.png')), true);
  assert.equal(existsSync(path.join(sp, 'botocore', 'data', 'license-manager-linux-subscriptions')), false);
  assert.equal(existsSync(path.join(sp, 'botocore', 'data', 'bedrock', '2023-04-20', 'service-2.json')), true);
  assert.equal(existsSync(path.join(sp, 'botocore', 'data', 'endpoints.json')), true);
  assert.equal(existsSync(path.join(sp, 'youtube_transcript_api', 'test')), false);

  // Pure-Python anthropic bundled + unpacked dir removed + .dist-info kept; native openai untouched!
  assert.deepEqual(summary.bundledSdks, ['anthropic']);
  assert.equal(existsSync(path.join(sp, 'anthropic')), false);
  assert.equal(existsSync(path.join(sp, 'anthropic-2.3.0.dist-info', 'METADATA')), true);
  assert.equal(existsSync(path.join(sp, 'lucern_sdk_bundles.zip')), true);
  assert.equal((await readFile(path.join(sp, 'lucern_sdk_bundles.pth'), 'utf8')).trim(), 'lucern_sdk_bundles.zip');
  assert.equal(existsSync(path.join(sp, 'openai', '_fake_native.pyd')), true, 'native-ext package must not be zipped');

  // Verify PEP 420 subpackage anthropic._decoders.jsonl imports cleanly from lucern_sdk_bundles.zip!
  const py = process.platform === 'win32' ? 'python' : 'python3';
  const importedVal = execFileSync(
    py,
    ['-c', 'import sys; sys.path.insert(0, sys.argv[1]); import anthropic; print(anthropic.VAL)', path.join(sp, 'lucern_sdk_bundles.zip')],
    { encoding: 'utf8' },
  ).trim();
  assert.equal(importedVal, '42');
});

test('Windows Shell.Application (zipfldr.dll) extracts a 158-char Portable.zip entry cleanly into a ~90-char Downloads prefix', { skip: process.platform !== 'win32' }, async t => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-shellzip-'));
  t.after(() => rm(dir, { recursive: true, force: true }));

  const built = path.join(dir, 'Lucern-win32-x64');
  const maxRel = 'resources/runtime/python/Lib/site-packages/litellm/proxy/pass_through_endpoints/llm_provider_handlers/comprehend_medical_passthrough_logging_handler.py';
  const targetFile = path.join(built, maxRel);
  await mkdir(path.dirname(targetFile), { recursive: true });
  await writeFile(path.join(built, 'Lucern.exe'), 'OK-EXE', 'utf8');
  await writeFile(targetFile, 'SHELL_ZIPFLDR_MAX_PATH_OK\n', 'utf8');

  const outZip = path.join(dir, 'Lucern-Windows-v1.3.5-Portable.zip');
  await createWindowsPortableZip({ sourceDir: built, outZip, topLevelName: 'Lucern' });
  const audit = await auditPortableZip(outZip);
  assert.equal(audit.passed, true);
  assert.equal(audit.maxEntryPathLen, 158);

  // Build an extraction prefix of ~90 chars (simulating C:\Users\<name>\OneDrive\Downloads\Lucern-Windows-v1.3.5-Portable (1))
  const padNeeded = Math.max(8, 90 - dir.length - 1);
  const extractDir = path.join(dir, 'Downloads_' + 'x'.repeat(Math.max(0, padNeeded - 10)));
  await mkdir(extractDir, { recursive: true });
  assert.ok(extractDir.length >= 80 && extractDir.length <= 96, `unexpected prefix len ${extractDir.length}`);

  const ps = [
    "$ErrorActionPreference = 'Stop'",
    '$shell = New-Object -ComObject Shell.Application',
    '$zns = $shell.NameSpace($env:Z_SRC); $dns = $shell.NameSpace($env:Z_DST)',
    'if ($null -eq $zns -or $null -eq $dns) { throw "Null Shell NameSpace" }',
    '$dns.CopyHere($zns.Items(), 0x414)',
    '$deadline = (Get-Date).AddSeconds(30)',
    'do { if ((Get-ChildItem -LiteralPath $env:Z_DST -Recurse -File -ErrorAction SilentlyContinue).Count -ge 2) { break }; Start-Sleep -Milliseconds 300 } while ((Get-Date) -lt $deadline)',
  ].join('; ');
  execFileSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', ps], {
    env: { ...process.env, Z_SRC: outZip, Z_DST: extractDir },
    stdio: 'inherit',
  });

  const extractedMax = path.join(extractDir, 'Lucern', maxRel);
  assert.equal(existsSync(extractedMax), true, `Shell.Application failed to extract ${extractedMax} (len=${extractedMax.length})`);
  assert.equal((await readFile(extractedMax, 'utf8')).trim(), 'SHELL_ZIPFLDR_MAX_PATH_OK');
});
