import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createHash, randomBytes } from 'node:crypto';
import { access, appendFile, mkdir, mkdtemp, readFile, rm, stat, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { buildPlanBInstaller, computePePayloadOffset } from '../platforms/windows-x64/setup-ui/build-installer.mjs';

const desktopRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const setupUiDir = path.join(desktopRoot, 'platforms/windows-x64/setup-ui');

async function pathExists(p) {
  try {
    await access(p);
    return true;
  } catch {
    return false;
  }
}

test('Windows setup distinguishes local learning data from cloud requests', async () => {
  const source = await readFile(path.join(setupUiDir, 'LucernSetup.cs'), 'utf8');
  const notes = Array.from(
    source.matchAll(/cards\.Children\.Add\(MakePromiseCard\("([^"]+)",\s*"([^"]+)"\)\)/g),
    ([, title, text]) => title + ' ' + text,
  );
  assert.ok(notes.some(note => /云端|云模型/.test(note)
    && /问题|提问/.test(note) && /上下文|相关内容/.test(note)
    && /发送|发给/.test(note) && /服务商|提供商/.test(note)),
    'Explain what a selected cloud provider receives on the first screen');
  assert.doesNotMatch(notes.join('\n'), /100\s*%\s*本地隐私|所有内容均不离开本机/);
});

test('Plan B WPF installer & uninstaller enforce ADR-A2 safety invariants and clean UTF-8 copy', async () => {
  const setupSrc = await readFile(path.join(setupUiDir, 'LucernSetup.cs'), 'utf8');
  const uninstSrc = await readFile(path.join(setupUiDir, 'LucernUninstaller.cs'), 'utf8');
  const manifestSrc = await readFile(path.join(setupUiDir, 'app.manifest'), 'utf8');

  for (const src of [setupSrc, uninstSrc]) {
    assert.doesNotMatch(src, /taskkill|TerminateProcess|Process\.Kill|Stop-Process/i);
    assert.doesNotMatch(src, /\uFFFD|锟斤拷/);
    assert.match(src, /--quit-if-running/);
    assert.match(src, /CreateFileW/);
    assert.match(src, /supports_quit_flag/);
  }

  assert.match(setupSrc, /Local\\Lucern-Install/);
  assert.match(setupSrc, /IsProtectedWorkspacePath/);
  assert.match(setupSrc, /LUCSFX01/);
  assert.match(setupSrc, /LUCSFX02/);
  assert.match(setupSrc, /ComputePePayloadOffset/);
  assert.match(setupSrc, /Invalid LZMA literal match distance/);
  assert.match(setupSrc, /if \(control == 0x01\)[\s\S]{0,260}_stateResetNeeded = true;/);
  assert.match(setupSrc, /lucern-install-error\.txt/);
  assert.match(setupSrc, /staging-runtime\.json/);

  assert.match(uninstSrc, /_cbData\s*=\s*new CheckBox[\s\S]*IsChecked\s*=\s*false/);
  assert.match(uninstSrc, /_cbModels\s*=\s*new CheckBox[\s\S]*IsChecked\s*=\s*false/);
  assert.match(uninstSrc, /CleanUserRootCaches/);

  assert.match(manifestSrc, /level="asInvoker"/);
  assert.match(manifestSrc, /PerMonitorV2/);
  assert.match(manifestSrc, /<longPathAware[^>]*>true<\/longPathAware>/);

  for (const slide of ['carousel_01.jpg', 'carousel_02.jpg', 'carousel_03.jpg']) {
    assert.equal(await pathExists(path.join(setupUiDir, 'assets', slide)), true, `missing ${slide}`);
  }
});

test('Plan B Setup.exe compiles, survives Authenticode tail bytes, installs/upgrades/uninstalls cleanly in Chinese+space paths', {
  skip: process.platform !== 'win32',
}, async () => {
  // Snapshot existing HKCU\Software\Lucern\InstallDir so we never clobber a developer's real install
  const regRead = (key, val) => {
    try {
      const out = execFileSync('reg.exe', val === '' ? ['query', key, '/ve'] : ['query', key, '/v', val], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] });
      const m = out.match(/REG_\w+\s+([^\r\n]+)/);
      const parsed = m ? m[1].trim() : null;
      // On a clean Windows host (e.g. GitHub Actions), creating a subkey like `.pdf\OpenWithProgids`
      // leaves the parent key's unnamed (Default) value unset, which `reg.exe /ve` prints as a
      // localized placeholder (`(value not set)`, `(数值未设置)`, etc.). Confirm via .NET Registry
      // so unset defaults always normalize to `null` regardless of OS locale.
      if (val === '' && parsed !== null && /^\(.+\)$/.test(parsed) && /^HKCU\\/i.test(key)) {
        const subKey = key.replace(/^HKCU\\/i, '');
        const ps = [
          '[Console]::OutputEncoding = [System.Text.Encoding]::UTF8',
          `$k = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($env:LUCERN_REG_SUBKEY)`,
          'if ($null -eq $k) { exit 0 }',
          '$v = $k.GetValue("", $null)',
          'if ($null -ne $v) { [Console]::Out.Write("SET:" + [string]$v) }',
        ].join('; ');
        const raw = execFileSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', ps], {
          encoding: 'utf8',
          stdio: ['ignore', 'pipe', 'ignore'],
          env: { ...process.env, LUCERN_REG_SUBKEY: subKey },
        });
        return raw.startsWith('SET:') ? raw.slice(4) : null;
      }
      return parsed;
    } catch {
      return null;
    }
  };
  const prevInstallDir = regRead('HKCU\\Software\\Lucern', 'InstallDir');
  const prevSchemeCmd = regRead('HKCU\\Software\\Classes\\lucern\\shell\\open\\command', '');
  const prevPdfDefault = regRead('HKCU\\Software\\Classes\\.pdf', '');
  const prevPdfOpenWith = regRead('HKCU\\Software\\Classes\\.pdf\\OpenWithProgids', 'Lucern.PDF');
  const prevPdfCmd = regRead('HKCU\\Software\\Classes\\Lucern.PDF\\shell\\open\\command', '');
  const prevRegApp = regRead('HKCU\\Software\\RegisteredApplications', 'Lucern');
  const desktopLnk = path.join(os.homedir(), 'Desktop', 'Lucern.lnk');
  const startMenuLnk = path.join(process.env.APPDATA || '', 'Microsoft', 'Windows', 'Start Menu', 'Programs', 'Lucern.lnk');
  const prevDesktopLnk = (await pathExists(desktopLnk)) ? await readFile(desktopLnk) : null;
  const prevStartMenuLnk = (await pathExists(startMenuLnk)) ? await readFile(startMenuLnk) : null;

  // Deliberately NOT realpath(): on CI os.tmpdir() is an 8.3 short path (RUNNER~1); the installer must
  // record exactly the path passed via /D= (smoke-installer.ps1 compares the lucern:// command verbatim).
  const longWorkRoot = await mkdtemp(path.join(os.tmpdir(), 'Lucern 安装测试 '));
  // Install through the 8.3 short form when the volume provides one (mirrors CI's RUNNER~1 temp dir).
  let workRoot = longWorkRoot;
  try {
    const short = execFileSync('cmd.exe', ['/d', '/c', `for %I in ("${longWorkRoot}") do @echo %~sI`], { encoding: 'utf8' }).trim();
    if (short.includes('~') && await pathExists(short)) workRoot = short;
  } catch { /* keep long path */ }
  const fakeBuilt = path.join(workRoot, 'built');
  const fakeLocalAppData = path.join(workRoot, 'fake_localappdata');
  const installDir = path.join(workRoot, '目标 目录 app');
  const collisionDir = path.join(workRoot, '冲突 目录');
  const outExe = path.join(workRoot, 'Lucern-Windows-v1.3.0-Setup.exe');
  const testEnv = { ...process.env, LOCALAPPDATA: fakeLocalAppData };

  try {
    await mkdir(path.join(fakeBuilt, 'resources', 'seed'), { recursive: true });
    await mkdir(path.join(fakeBuilt, 'resources', 'runtime'), { recursive: true });
    await mkdir(path.join(fakeBuilt, 'locales'), { recursive: true });
    await writeFile(path.join(fakeBuilt, 'Lucern.exe'), 'SYNTHETIC-ELECTRON-EXE-V1', 'utf8');
    await writeFile(path.join(fakeBuilt, 'NOTICE'), 'Apache-2.0 NOTICE', 'utf8');
    await writeFile(path.join(fakeBuilt, 'THIRD_PARTY_NOTICES.md'), 'Third-party notices', 'utf8');
    await writeFile(path.join(fakeBuilt, 'resources', 'seed', 'runtime.json'), '{"version":"1.3.0"}', 'utf8');
    await writeFile(path.join(fakeBuilt, 'resources', 'runtime', 'python.txt'), 'runtime-payload', 'utf8');
    await writeFile(path.join(fakeBuilt, 'locales', 'zh-CN.pak'), 'zh-CN', 'utf8');
    // Real bundled runtimes contain deeply nested node_modules / site-packages paths that exceed
    // MAX_PATH (260) once staged under a Chinese+space install dir; mirror that here.
    const deepRel = path.join('resources', 'runtime', 'web', 'node_modules', ...Array.from({ length: 9 }, (_, i) => `deeply-nested-package-segment-${i}`));
    await mkdir(path.join(fakeBuilt, deepRel), { recursive: true });
    await writeFile(path.join(fakeBuilt, deepRel, 'index-with-a-long-file-name.js'), 'module.exports = 1;', 'utf8');

    // Seed isolated LOCALAPPDATA caches + protected learning data to verify layered uninstall cleanup
    const fakeLucernRoot = path.join(fakeLocalAppData, 'Lucern');
    await mkdir(path.join(fakeLucernRoot, 'runtimes', '1.3.0'), { recursive: true });
    await mkdir(path.join(fakeLucernRoot, 'cache'), { recursive: true });
    await mkdir(path.join(fakeLucernRoot, 'workspace', 'data', 'user', 'settings'), { recursive: true });
    await mkdir(path.join(fakeLucernRoot, 'workspace', 'data', 'model_cache'), { recursive: true });
    await mkdir(path.join(fakeLucernRoot, 'workspace', 'data', 'users'), { recursive: true });
    await writeFile(path.join(fakeLucernRoot, 'runtimes', '1.3.0', 'dummy.txt'), 'reconstructable', 'utf8');
    await writeFile(path.join(fakeLucernRoot, 'cache', 'c.bin'), 'cache', 'utf8');
    const wsSettings = path.join(fakeLucernRoot, 'workspace', 'data', 'user', 'settings', 'interface.json');
    const wsModel = path.join(fakeLucernRoot, 'workspace', 'data', 'model_cache', 'smoke.gguf');
    const wsUser = path.join(fakeLucernRoot, 'workspace', 'data', 'users', 'smoke.json');
    await writeFile(wsSettings, '{"lang":"zh"}', 'utf8');
    await writeFile(wsModel, 'model-bytes', 'utf8');
    await writeFile(wsUser, '{"ok":true}', 'utf8');

    await buildPlanBInstaller({
      sourceDir: fakeBuilt,
      outFile: outExe,
      iconPath: path.join(desktopRoot, 'assets/icon.ico'),
      markPath: path.join(desktopRoot, 'assets/mark.png'),
      version: '1.3.0',
      fileVersion: '1.3.0.0',
      signUninstaller: false,
    });

    // Simulate Authenticode PKCS#7 certificate table appended after PE overlay!
    await appendFile(outExe, Buffer.alloc(4096, 0x30));

    // Pre-seed unrelated user file inside custom target directory
    await mkdir(installDir, { recursive: true });
    const sentinel = path.join(installDir, 'keep-user-file.dll');
    await writeFile(sentinel, 'unrelated user file', 'utf8');

    // 1. Fresh silent install into Chinese + space path
    execFileSync(outExe, ['/S', `/D=${installDir}`], { stdio: 'inherit', env: testEnv });
    assert.equal(await pathExists(path.join(installDir, 'Lucern.exe')), true);
    assert.equal(await pathExists(path.join(installDir, 'Uninstall Lucern.exe')), true);
    assert.equal(await pathExists(path.join(installDir, 'NOTICE')), true);
    assert.equal(await pathExists(path.join(installDir, 'resources/seed/runtime.json')), true);
    const deepInstalled = path.join(installDir, deepRel, 'index-with-a-long-file-name.js');
    assert.ok(deepInstalled.length > 260, `deep path fixture too short: ${deepInstalled.length}`);
    assert.equal(await readFile(deepInstalled, 'utf8'), 'module.exports = 1;');
    assert.equal(await readFile(sentinel, 'utf8'), 'unrelated user file');
    assert.equal(regRead('HKCU\\Software\\Lucern', 'InstallDir'), installDir);
    assert.equal(regRead('HKCU\\Software\\Classes\\lucern\\shell\\open\\command', ''), `"${path.join(installDir, 'Lucern.exe')}" "%1"`);
    // Verify non-hijacking user-level .pdf association (ProgID + OpenWithProgids + Capabilities)
    assert.equal(regRead('HKCU\\Software\\Classes\\Lucern.PDF\\shell\\open\\command', ''), `"${path.join(installDir, 'Lucern.exe')}" "%1"`);
    assert.notEqual(regRead('HKCU\\Software\\Classes\\.pdf\\OpenWithProgids', 'Lucern.PDF'), null);
    assert.equal(regRead('HKCU\\Software\\Lucern\\Capabilities\\FileAssociations', '.pdf'), 'Lucern.PDF');
    assert.equal(regRead('HKCU\\Software\\RegisteredApplications', 'Lucern'), 'Software\\Lucern\\Capabilities');
    assert.equal(regRead('HKCU\\Software\\Classes\\.pdf', ''), prevPdfDefault, 'must never hijack existing default .pdf handler');

    // 2. Fresh install into non-registered colliding directory must refuse with exit code 2
    await mkdir(collisionDir, { recursive: true });
    await writeFile(path.join(collisionDir, 'Lucern.exe'), 'PREEXISTING', 'utf8');
    let collidedCode = 0;
    try {
      execFileSync(outExe, ['/S', `/D=${collisionDir}`], { stdio: 'pipe', env: testEnv });
    } catch (err) {
      collidedCode = err.status;
    }
    assert.equal(collidedCode, 2);
    const diag = await readFile(path.join(os.tmpdir(), 'lucern-install-error.txt'), 'utf8');
    assert.match(diag, /^check_entry\|/);

    // 3. Overwrite upgrade with /NOPDF opts out of .pdf association cleanly, then default /S re-registers it
    execFileSync(outExe, ['/S', '/NOPDF', `/D=${installDir}`], { stdio: 'inherit', env: testEnv });
    assert.equal(await readFile(sentinel, 'utf8'), 'unrelated user file');
    assert.equal(regRead('HKCU\\Software\\Classes\\Lucern.PDF\\shell\\open\\command', ''), null);
    assert.equal(regRead('HKCU\\Software\\Classes\\.pdf\\OpenWithProgids', 'Lucern.PDF'), null);
    assert.equal(regRead('HKCU\\Software\\RegisteredApplications', 'Lucern'), null);

    execFileSync(outExe, ['/S', `/D=${installDir}`], { stdio: 'inherit', env: testEnv });
    assert.equal(await readFile(sentinel, 'utf8'), 'unrelated user file');
    assert.equal(regRead('HKCU\\Software\\Classes\\Lucern.PDF\\shell\\open\\command', ''), `"${path.join(installDir, 'Lucern.exe')}" "%1"`);

    // 4. Silent uninstall removes ONLY app files + reconstructable caches & preserves user files + workspace/
    execFileSync(path.join(installDir, 'Uninstall Lucern.exe'), ['/S'], { stdio: 'inherit', env: testEnv });
    assert.equal(await pathExists(path.join(installDir, 'Lucern.exe')), false);
    assert.equal(await pathExists(path.join(installDir, 'NOTICE')), false);
    assert.equal(await pathExists(path.join(installDir, 'resources')), false);
    assert.equal(await readFile(sentinel, 'utf8'), 'unrelated user file');
    assert.equal(regRead('HKCU\\Software\\Lucern', 'InstallDir'), null);
    assert.equal(regRead('HKCU\\Software\\Classes\\Lucern.PDF\\shell\\open\\command', ''), null);
    assert.equal(regRead('HKCU\\Software\\Classes\\.pdf\\OpenWithProgids', 'Lucern.PDF'), null);
    assert.equal(regRead('HKCU\\Software\\RegisteredApplications', 'Lucern'), null);
    assert.equal(regRead('HKCU\\Software\\Classes\\Applications\\Lucern.exe\\shell\\open\\command', ''), null);
    assert.equal(regRead('HKCU\\Software\\Classes\\.pdf', ''), prevPdfDefault);
    assert.equal(await pathExists(path.join(fakeLucernRoot, 'runtimes')), false);
    assert.equal(await pathExists(path.join(fakeLucernRoot, 'cache')), false);
    assert.equal(await pathExists(wsSettings), true);
    assert.equal(await pathExists(wsModel), true);
    assert.equal(await pathExists(wsUser), true);
  } finally {
    // Wait briefly for delayed uninstaller self-delete cmd, then clean temp dir and restore any prior registry keys & shortcuts
    await new Promise(r => setTimeout(r, 1500));
    await rm(workRoot, { recursive: true, force: true }).catch(() => {});
    if (prevDesktopLnk) await writeFile(desktopLnk, prevDesktopLnk).catch(() => {});
    if (prevStartMenuLnk) await writeFile(startMenuLnk, prevStartMenuLnk).catch(() => {});
    if (prevInstallDir) {
      try {
        execFileSync('reg.exe', ['add', 'HKCU\\Software\\Lucern', '/v', 'InstallDir', '/t', 'REG_SZ', '/d', prevInstallDir, '/f'], { stdio: 'ignore' });
      } catch { /* ignore */ }
    }
    if (prevSchemeCmd) {
      try {
        execFileSync('reg.exe', ['add', 'HKCU\\Software\\Classes\\lucern\\shell\\open\\command', '/ve', '/t', 'REG_SZ', '/d', prevSchemeCmd, '/f'], { stdio: 'ignore' });
      } catch { /* ignore */ }
    }
    if (prevPdfCmd) {
      try {
        execFileSync('reg.exe', ['add', 'HKCU\\Software\\Classes\\Lucern.PDF\\shell\\open\\command', '/ve', '/t', 'REG_SZ', '/d', prevPdfCmd, '/f'], { stdio: 'ignore' });
      } catch { /* ignore */ }
    }
    if (prevPdfOpenWith !== null) {
      try {
        execFileSync('reg.exe', ['add', 'HKCU\\Software\\Classes\\.pdf\\OpenWithProgids', '/v', 'Lucern.PDF', '/t', 'REG_SZ', '/d', prevPdfOpenWith, '/f'], { stdio: 'ignore' });
      } catch { /* ignore */ }
    }
    if (prevRegApp) {
      try {
        execFileSync('reg.exe', ['add', 'HKCU\\Software\\RegisteredApplications', '/v', 'Lucern', '/t', 'REG_SZ', '/d', prevRegApp, '/f'], { stdio: 'ignore' });
      } catch { /* ignore */ }
    }
  }
});

test('LZMA2 packaging leaves the already archived portable payload unchanged', {
  skip: process.platform !== 'win32',
}, async () => {
  const root = await mkdtemp(path.join(os.tmpdir(), 'lucern-payload-clean-'));
  const sourceDir = path.join(root, 'built');
  const cache = path.join(sourceDir, 'resources/runtime/python/cache');
  const oldCache = process.env.PYTHONPYCACHEPREFIX;
  const oldWrite = process.env.PYTHONDONTWRITEBYTECODE;
  try {
    await mkdir(path.dirname(cache), { recursive: true });
    await writeFile(path.join(sourceDir, 'Lucern.exe'), 'sample');
    // Emulate the packaged interpreter writing into the source tree, even
    // when the developer's environment normally suppresses bytecode.
    process.env.PYTHONPYCACHEPREFIX = cache;
    delete process.env.PYTHONDONTWRITEBYTECODE;
    await buildPlanBInstaller({
      sourceDir,
      outFile: path.join(root, 'Setup.exe'),
      iconPath: path.join(desktopRoot, 'assets/icon.ico'),
      markPath: path.join(desktopRoot, 'assets/mark.png'),
      version: '1.4.5',
      fileVersion: '1.4.5.0',
      signUninstaller: false,
      compression: 'lzma2',
      lzma2Workers: 1,
    });
    assert.equal(await pathExists(cache), false, 'Python wrote caches after the portable ZIP was sealed');
  } finally {
    if (oldCache === undefined) delete process.env.PYTHONPYCACHEPREFIX;
    else process.env.PYTHONPYCACHEPREFIX = oldCache;
    if (oldWrite === undefined) delete process.env.PYTHONDONTWRITEBYTECODE;
    else process.env.PYTHONDONTWRITEBYTECODE = oldWrite;
    await rm(root, { recursive: true, force: true });
  }
});

test('LUCSFX02 solid LZMA2 handles multi-chunk dictionary wraparound, incompressible chunks, RLE, empty files, tamper rejection, and beats LUCSFX01 ZIP', {
  skip: process.platform !== 'win32',
}, async () => {
  const regRead = (key, val) => {
    try {
      const out = execFileSync('reg.exe', val === '' ? ['query', key, '/ve'] : ['query', key, '/v', val], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] });
      const m = out.match(/REG_\w+\s+([^\r\n]+)/);
      return m ? m[1].trim() : null;
    } catch {
      return null;
    }
  };
  const prevInstallDir = regRead('HKCU\\Software\\Lucern', 'InstallDir');
  const prevSchemeCmd = regRead('HKCU\\Software\\Classes\\lucern\\shell\\open\\command', '');
  const desktopLnk = path.join(os.homedir(), 'Desktop', 'Lucern.lnk');
  const startMenuLnk = path.join(process.env.APPDATA || '', 'Microsoft', 'Windows', 'Start Menu', 'Programs', 'Lucern.lnk');
  const prevDesktopLnk = (await pathExists(desktopLnk)) ? await readFile(desktopLnk) : null;
  const prevStartMenuLnk = (await pathExists(startMenuLnk)) ? await readFile(startMenuLnk) : null;

  const workRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-lzma2-stress-'));
  const fakeBuilt = path.join(workRoot, 'built');
  const fakeLocalAppData = path.join(workRoot, 'fake_localappdata');
  const installLzma2 = path.join(workRoot, 'install-lzma2');
  const installLzma2Parallel = path.join(workRoot, 'install-lzma2-parallel');
  const installZip = path.join(workRoot, 'install-zip');
  const installTampered = path.join(workRoot, 'install-tampered');
  const outLzma2 = path.join(workRoot, 'Lucern-LZMA2-Setup.exe');
  const outLzma2Parallel = path.join(workRoot, 'Lucern-LZMA2-Parallel-Setup.exe');
  const outZip = path.join(workRoot, 'Lucern-ZIP-Setup.exe');
  const outTampered = path.join(workRoot, 'Lucern-Tampered-Setup.exe');
  const testEnv = { ...process.env, LOCALAPPDATA: fakeLocalAppData };

  const sha = buf => createHash('sha256').update(buf).digest('hex');

  try {
    await mkdir(path.join(fakeBuilt, 'resources', 'seed'), { recursive: true });
    await mkdir(path.join(fakeBuilt, 'resources', 'runtime', 'empty_dir'), { recursive: true });
    await mkdir(path.join(fakeBuilt, 'locales'), { recursive: true });

    // Build ~2.4 MiB diverse corpus exercising:
    //  - 35+ dictionary wraparounds under a 64 KiB dictionary
    //  - Cross-file repetitive code & binary patterns (solid LZMA2 beats per-file ZIP)
    //  - Pure cryptographic random data (forces LZMA2 uncompressed 0x01/0x02 chunks)
    //  - Zero-filled RLE overlapping matches (dist == 0)
    //  - 0-byte empty file, 1-byte file, and UTF-8 Chinese filename
    const expectedHashes = new Map();
    const put = async (rel, data) => {
      const full = path.join(fakeBuilt, rel);
      await mkdir(path.dirname(full), { recursive: true });
      const buf = Buffer.isBuffer(data) ? data : Buffer.from(data, 'utf8');
      await writeFile(full, buf);
      expectedHashes.set(rel, sha(buf));
    };

    await put('Lucern.exe', Buffer.concat([Buffer.from('SYNTHETIC-LUCERN-EXE-V2-'), Buffer.alloc(64 * 1024, 0x41)]));
    await put('resources/seed/runtime.json', '{"version":"1.4.2","nodeRuntime":"electron"}\n');
    await put('locales/zh-CN.pak', 'zh-CN-pak-data');

    // 1. Repetitive multi-file Python & JS corpus (~1.8 MiB across 12 similar files)
    const pyTemplate = 'def compute_gradient(weights, bias, lr=0.001):\n    return [w - lr * (w * 0.5 + bias) for w in weights]\n'.repeat(1400);
    for (let i = 0; i < 12; i += 1) {
      await put(`resources/runtime/mod_${String(i).padStart(2, '0')}.py`, `# module ${i}\n` + pyTemplate + `# tail ${i}\n`);
    }

    // 2. Pure random incompressible data (260 KiB -> forces LZMA2 uncompressed chunks 0x01/0x02!)
    await put('resources/runtime/random_incompressible.bin', randomBytes(260 * 1024));

    // 3. Post-random compressible file (verifies state/dict continuity after uncompressed chunks!)
    await put('resources/runtime/after_random_中文模块.py', '# 中文注释\n' + pyTemplate);

    // 4. RLE zero-filled buffer (150 KiB) + 0-byte file + 1-byte file
    await put('resources/runtime/zeros_rle.dat', Buffer.alloc(150 * 1024, 0));
    await put('resources/runtime/empty.txt', Buffer.alloc(0));
    await put('resources/runtime/one_byte.txt', Buffer.from([0x7a]));

    // Build LUCSFX02 (solid LZMA2 with 64 KiB dict to force heavy ring-buffer wraparound)
    const lzmaRes = await buildPlanBInstaller({
      sourceDir: fakeBuilt,
      outFile: outLzma2,
      iconPath: path.join(desktopRoot, 'assets/icon.ico'),
      markPath: path.join(desktopRoot, 'assets/mark.png'),
      version: '1.4.2',
      fileVersion: '1.4.2.0',
      signUninstaller: false,
      compression: 'lzma2',
      lzma2DictSize: 65536,
      lzma2Workers: 1,
    });
    assert.equal(lzmaRes.compression, 'lzma2');
    assert.equal(lzmaRes.payloadMeta.blocks, 1);

    // Build parallel multi-block LUCSFX02 (exercises cross-block LZMA2 reset boundaries + uncompressed chunks)
    const lzmaParallelRes = await buildPlanBInstaller({
      sourceDir: fakeBuilt,
      outFile: outLzma2Parallel,
      iconPath: path.join(desktopRoot, 'assets/icon.ico'),
      markPath: path.join(desktopRoot, 'assets/mark.png'),
      version: '1.4.2',
      fileVersion: '1.4.2.0',
      signUninstaller: false,
      compression: 'lzma2',
      lzma2DictSize: 65536,
      lzma2BlockSize: 512 * 1024,
      lzma2Workers: 2,
    });
    assert.equal(lzmaParallelRes.compression, 'lzma2');
    assert.ok(lzmaParallelRes.payloadMeta.blocks >= 4, `Expected >= 4 parallel blocks, got ${lzmaParallelRes.payloadMeta.blocks}`);

    // Build LUCSFX01 (ZIP) from identical sourceDir for size & backward-compat comparison
    const zipRes = await buildPlanBInstaller({
      sourceDir: fakeBuilt,
      outFile: outZip,
      iconPath: path.join(desktopRoot, 'assets/icon.ico'),
      markPath: path.join(desktopRoot, 'assets/mark.png'),
      version: '1.4.2',
      fileVersion: '1.4.2.0',
      signUninstaller: false,
      compression: 'zip',
    });
    assert.equal(zipRes.compression, 'zip');

    // Verify LUCSFX02 magic at PE payload offset and that solid LZMA2 is strictly smaller than ZIP
    const lzmaExeBuf = await readFile(outLzma2);
    const payloadOff = computePePayloadOffset(lzmaExeBuf);
    assert.equal(lzmaExeBuf.subarray(payloadOff, payloadOff + 8).toString('ascii'), 'LUCSFX02');
    const lzmaStat = await stat(outLzma2);
    const zipStat = await stat(outZip);
    assert.ok(
      lzmaStat.size < zipStat.size,
      `Expected solid LZMA2 (${lzmaStat.size}) to be smaller than ZIP (${zipStat.size})`,
    );

    // Append simulated Authenticode tail bytes and run real silent install of LUCSFX02
    await appendFile(outLzma2, Buffer.alloc(2048, 0x30));
    execFileSync(outLzma2, ['/S', '/NOPDF', `/D=${installLzma2}`], { stdio: 'inherit', env: testEnv });

    // Verify EVERY single extracted file matches its original SHA-256 byte-for-byte!
    for (const [rel, expectedDigest] of expectedHashes.entries()) {
      const actualBuf = await readFile(path.join(installLzma2, rel));
      assert.equal(sha(actualBuf), expectedDigest, `SHA-256 mismatch for extracted file: ${rel}`);
    }
    assert.equal(await pathExists(path.join(installLzma2, 'resources', 'runtime', 'empty_dir')), true);
    assert.equal(await pathExists(path.join(installLzma2, 'Uninstall Lucern.exe')), true);
    execFileSync(path.join(installLzma2, 'Uninstall Lucern.exe'), ['/S'], { stdio: 'inherit', env: testEnv });

    // Verify parallel multi-block LUCSFX02 also installs byte-for-byte identically
    await appendFile(outLzma2Parallel, Buffer.alloc(1024, 0x30));
    execFileSync(outLzma2Parallel, ['/S', '/NOPDF', `/D=${installLzma2Parallel}`], { stdio: 'inherit', env: testEnv });
    for (const [rel, expectedDigest] of expectedHashes.entries()) {
      const actualBuf = await readFile(path.join(installLzma2Parallel, rel));
      assert.equal(sha(actualBuf), expectedDigest, `Parallel LUCSFX02 SHA-256 mismatch for: ${rel}`);
    }
    execFileSync(path.join(installLzma2Parallel, 'Uninstall Lucern.exe'), ['/S'], { stdio: 'inherit', env: testEnv });

    // Verify LUCSFX01 ZIP backward compatibility still installs cleanly
    execFileSync(outZip, ['/S', '/NOPDF', `/D=${installZip}`], { stdio: 'inherit', env: testEnv });
    assert.equal(
      sha(await readFile(path.join(installZip, 'resources/runtime/random_incompressible.bin'))),
      expectedHashes.get('resources/runtime/random_incompressible.bin'),
    );
    execFileSync(path.join(installZip, 'Uninstall Lucern.exe'), ['/S'], { stdio: 'inherit', env: testEnv });

    // Verify 1-bit tamper inside LUCSFX02 payload is rejected at verify_payload before extraction
    const tamperedBuf = Buffer.from(lzmaExeBuf);
    tamperedBuf[payloadOff + 64 + 32] ^= 0x01;
    await writeFile(outTampered, tamperedBuf);
    let tamperCode = 0;
    try {
      execFileSync(outTampered, ['/S', '/NOPDF', `/D=${installTampered}`], { stdio: 'pipe', env: testEnv });
    } catch (err) {
      tamperCode = err.status;
    }
    assert.equal(tamperCode, 2);
    const diag = await readFile(path.join(os.tmpdir(), 'lucern-install-error.txt'), 'utf8');
    assert.match(diag, /^verify_payload\|/);
    assert.equal(await pathExists(path.join(installTampered, 'Lucern.exe')), false);

    // Verify LZMA2 spec compliance: control 0x01 (uncompressed chunk with dict reset)
    // invalidates LZMA state so a subsequent resetMode==0 chunk (0x80) is rejected cleanly.
    const outInvalidReset = path.join(workRoot, 'Lucern-InvalidLzma2Reset-Setup.exe');
    const installInvalidReset = path.join(workRoot, 'install-invalid-reset');
    const stubPrefix = lzmaExeBuf.subarray(0, payloadOff);
    // Valid 0xE0 LZMA2 chunk (8 bytes of 'A', dict=64KiB, lc=3/lp=0/pb=2) sets _propsSet=true
    // and _stateResetNeeded=false; then 0x01 emits 1 raw byte with dict reset (must set
    // _stateResetNeeded=true); then 0x80 (resetMode=0) must fail with "LZMA2 state not initialized".
    const invalidLzma2Stream = Buffer.concat([
      Buffer.from('e0000700065d0020ea7c000000', 'hex'), // control 0xE0 (resetMode 3), 8 bytes 'AAAAAAAA'
      Buffer.from([0x01, 0x00, 0x00, 0x41]), // control 0x01, 1 raw byte (dict reset -> state reset required)
      Buffer.from([0x80, 0x00, 0x00, 0x00, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00]), // control 0x80 (resetMode 0)
    ]);
    const invalidHdr = Buffer.alloc(64, 0);
    Buffer.from('LUCSFX02', 'ascii').copy(invalidHdr, 0);
    invalidHdr.writeBigUInt64LE(BigInt(invalidLzma2Stream.length), 8);
    createHash('sha256').update(invalidLzma2Stream).digest().copy(invalidHdr, 16);
    invalidHdr.writeUInt32LE(65536, 48);
    invalidHdr.writeBigUInt64LE(12n, 52);
    await writeFile(outInvalidReset, Buffer.concat([stubPrefix, invalidHdr, invalidLzma2Stream]));
    let invalidResetCode = 0;
    try {
      execFileSync(outInvalidReset, ['/S', '/NOPDF', `/D=${installInvalidReset}`], { stdio: 'pipe', env: testEnv });
    } catch (err) {
      invalidResetCode = err.status;
    }
    assert.equal(invalidResetCode, 2);
    const resetDiag = await readFile(path.join(os.tmpdir(), 'lucern-install-error.txt'), 'utf8');
    assert.match(resetDiag, /^extract_files\|.*LZMA2 state not initialized/);
    assert.equal(await pathExists(path.join(installInvalidReset, 'Lucern.exe')), false);
  } finally {
    await new Promise(r => setTimeout(r, 1500));
    await rm(workRoot, { recursive: true, force: true }).catch(() => {});
    if (prevDesktopLnk) await writeFile(desktopLnk, prevDesktopLnk).catch(() => {});
    if (prevStartMenuLnk) await writeFile(startMenuLnk, prevStartMenuLnk).catch(() => {});
    if (prevInstallDir) {
      try {
        execFileSync('reg.exe', ['add', 'HKCU\\Software\\Lucern', '/v', 'InstallDir', '/t', 'REG_SZ', '/d', prevInstallDir, '/f'], { stdio: 'ignore' });
      } catch { /* ignore */ }
    }
    if (prevSchemeCmd) {
      try {
        execFileSync('reg.exe', ['add', 'HKCU\\Software\\Classes\\lucern\\shell\\open\\command', '/ve', '/t', 'REG_SZ', '/d', prevSchemeCmd, '/f'], { stdio: 'ignore' });
      } catch { /* ignore */ }
    }
  }
});
