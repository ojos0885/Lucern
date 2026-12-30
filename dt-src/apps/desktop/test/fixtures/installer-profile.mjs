import assert from 'node:assert/strict';
import childProcess, { execFileSync } from 'node:child_process';
import { mkdir, readFile } from 'node:fs/promises';
import { syncBuiltinESMExports } from 'node:module';
import path from 'node:path';
import { mock } from 'node:test';
import { fileURLToPath } from 'node:url';
import { buildPlanBInstaller, findDotNetFrameworkDir } from '../../platforms/windows-x64/setup-ui/build-installer.mjs';

const fixture = fileURLToPath(new URL('InstallerProfile.cs', import.meta.url));

export async function installerProfile(workRoot) {
  const root = path.join(workRoot, 'profile');
  const local = path.join(root, 'LocalApplicationData');
  await mkdir(local, { recursive: true });
  const env = { ...process.env, LOCALAPPDATA: local, OPEN_DEEPTUTOR_TEST_HOME: root,
    LUCERN_INSTALLER_TEST_PROFILE: root };
  const probe = path.join(root, 'ProfileProbe.exe');
  execFileSync(path.join(await findDotNetFrameworkDir(), 'csc.exe'), [
    '/nologo', '/platform:x64', '/define:PROFILE_PROBE', '/out:' + probe, fixture,
  ], { windowsHide: true, stdio: 'inherit' });
  execFileSync(probe, [], { env, windowsHide: true });
  function regRead(key, name) {
    assert.ok(key.startsWith('HKCU\\'));
    const result = execFileSync(probe, [key.slice(5), name], { env, encoding: 'utf8', windowsHide: true });
    if (!result) return null;
    assert.ok(result.startsWith('value:'));
    return result.slice(6);
  }
  return { env, regRead, local, shortcuts: ['Programs', 'DesktopDirectory'].map(
    dir => path.join(root, dir, 'Lucern.lnk')) };
}

// The packaging script has no fixture option. Add one compilation unit only to
// this test's two WPF targets, leaving production sources and build flags intact.
export async function buildIsolatedInstaller(options) {
  const expected = new Map([['LucernSetup.cs', 'Setup'], ['LucernUninstaller.cs', 'Uninstaller']]);
  for (const [file, namespace] of expected) {
    const source = await readFile(new URL('../../platforms/windows-x64/setup-ui/' + file, import.meta.url), 'utf8');
    assert.ok(source.includes('namespace Lucern.' + namespace));
    assert.doesNotMatch(source, /Microsoft\.Win32\.Registry\b|System\.Environment\b/);
  }
  const execute = execFileSync;
  const hook = mock.method(childProcess, 'execFileSync', (file, args, opts) => {
    if (path.basename(file).toLowerCase() === 'csc.exe' && args.includes('/target:winexe')) {
      const source = args.find(arg => expected.has(path.basename(arg)));
      assert.ok(source, 'unexpected installer target');
      expected.delete(path.basename(source));
      return execute(file, [...args, fixture], opts);
    }
    return execute(file, args, opts);
  });
  try {
    syncBuiltinESMExports();
    const result = await buildPlanBInstaller(options);
    assert.equal(expected.size, 0, 'refusing to execute installer without an isolated test profile');
    return result;
  } finally {
    hook.mock.restore();
    syncBuiltinESMExports();
  }
}
