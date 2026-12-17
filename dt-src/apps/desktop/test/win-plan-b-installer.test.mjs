import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { access, appendFile, mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { buildPlanBInstaller } from '../platforms/windows-x64/setup-ui/build-installer.mjs';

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
  assert.match(setupSrc, /ComputePePayloadOffset/);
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
