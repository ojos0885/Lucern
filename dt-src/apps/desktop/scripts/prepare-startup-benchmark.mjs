/** Prepare two fresh Windows homes from one packaged, signature-verified release. */
import { execFileSync } from 'node:child_process';
import { access, copyFile, cp, mkdir, readFile, symlink, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { benchmarkRuntime, samePinnedPem } from './lib/benchmark-runtime.mjs';
import { parseArgs } from 'node:util';

const { values } = parseArgs({ options: {
  package: { type: 'string' }, fixture: { type: 'string' }, electron: { type: 'string' },
  'attached-node': { type: 'string' },
  'fast-start': { type: 'string' }, 'first-install': { type: 'boolean', default: false },
} });
if (process.platform !== 'win32' || !values.package || !values.fixture)
  throw new Error('Windows usage: node scripts/prepare-startup-benchmark.mjs --package <Lucern-win32-x64> --fixture <new directory>');
const app = fileURLToPath(new URL('../', import.meta.url));
const fixture = path.resolve(values.fixture);
const portable = path.resolve(values.package);
const resources = path.join(portable, 'resources');
const deployed = path.join(resources, 'app');
const electron = path.resolve(values.electron || path.join(app, 'node_modules/electron/dist/electron.exe'));
const template = path.resolve(values['fast-start'] || path.join(app, '../../../docs/DeepTutor-审查包/desktop/fast-start.cmd'));
const bundled = path.join(fixture, 'bundled');
const attached = path.join(fixture, 'attached');
const desktop = path.join(attached, 'desktop');
const launcher = path.join(app, 'platforms/windows-x64/local-launcher');
const binary = path.join(portable, 'Lucern.exe');
await Promise.all([binary, electron, template, path.join(launcher, 'desktop_launch.py')].map((file) => access(file)));
await mkdir(fixture); // A benchmark never adopts a pre-existing home.
await mkdir(bundled);
// Trust the matching source checkout's pinned key, not a module inside the tested package.
const key = await readFile(path.join(app, 'assets/runtime-public.pem'));
if (!samePinnedPem(key, await readFile(path.join(deployed, 'assets/runtime-public.pem'))))
  throw new Error('Benchmark source and packaged runtime keys differ');
const firstInstall = values['first-install'];
const runtimeRoot = firstInstall ? path.join(fixture, 'attached-runtime') : bundled;
const { manifest, destination, layout } = await benchmarkRuntime(resources, runtimeRoot, key);
if (!firstInstall && layout === 'archive') await writeFile(path.join(bundled, 'active.json'), JSON.stringify(manifest));
const core = path.join(destination, 'core');
const python = path.join(destination, 'python/python.exe');
const web = path.join(destination, 'web');
await cp(core, attached, { recursive: true });
await cp(launcher, desktop, { recursive: true });
await cp(path.join(deployed, 'src'), path.join(desktop, 'native'), { recursive: true });
await cp(path.join(deployed, 'assets/icon.ico'), path.join(attached, 'lucern.ico'));
// Only the separate source launcher needs node.exe. Do not add Node to a
// bundled Electron-as-Node release or change its process tree for timing.
if (manifest.nodeRuntime === 'electron') {
  const node = path.resolve(values['attached-node'] || process.execPath);
  await mkdir(path.join(attached, 'node'), { recursive: true });
  await copyFile(node, path.join(attached, 'node/node.exe'));
} else {
  await symlink(path.join(destination, 'node'), path.join(attached, 'node'), 'junction');
}
await writeFile(path.join(desktop, 'native/runtime.json'), JSON.stringify({ executable: electron }));
// This fixture-only entry point permits an external observer to focus a control and quit normally.
await writeFile(path.join(desktop, 'package.json'), JSON.stringify({ name: 'lucern-benchmark', main: 'observe-entry.cjs' }));
await writeFile(path.join(desktop, 'observe-entry.cjs'), [
  "const { app } = require('electron');",
  "app.commandLine.appendSwitch('remote-debugging-address', '127.0.0.1');",
  "app.commandLine.appendSwitch('remote-debugging-port', process.env.LUCERN_BENCH_DEBUG_PORT);",
  "require('./main.js');",
].join('\n'));
let fast = await readFile(template, 'utf8');
for (const [old, replacement] of [
  ['%HOME_DIR%.venv\\Scripts\\pythonw.exe', '%LUCERN_BENCH_PYTHON%'],
  ['%HOME_DIR%data\\user\\runtime\\web', '%LUCERN_BENCH_WEB%'],
  ['setlocal', 'setlocal\r\nset "DEEPTUTOR_DESKTOP_LAZY_ROUTERS=1"'],
]) {
  if (!fast.includes(old)) throw new Error('Unsupported attached fast-start template. Missing ' + old);
  fast = fast.replace(old, replacement);
}
fast = fast.replaceAll('0.0.0.0', '127.0.0.1');
if (!fast.includes('--timeout-graceful-shutdown ')) fast = fast.replace(' --log-level info', ' --timeout-graceful-shutdown 8 --log-level info');
await writeFile(path.join(desktop, 'fast-start.cmd'), fast);
for (const [home, source] of [[path.join(bundled, 'workspace'), core], [attached, attached]]) {
  if (firstInstall && source === core) continue;
  await mkdir(home, { recursive: true });
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(DEEPTUTOR_|OPEN_DEEPTUTOR_|PYTHON|ELECTRON_|NODE_OPTIONS$)/i.test(k)));
  Object.assign(env, { OPEN_DEEPTUTOR_ISOLATED: '1', OPEN_DEEPTUTOR_TEST_HOME: home,
    DEEPTUTOR_HOME: home, DEEPTUTOR_DATA_DIR: path.join(home, 'data'),
    DEEPTUTOR_USER_DIR: path.join(home, 'data/user'), PYTHONNOUSERSITE: '1', PYTHONPATH: source,
    PYTHONUTF8: '1', NEXT_TELEMETRY_DISABLED: '1' });
  execFileSync(python, ['-m', 'deeptutor.api.desktop_server', '--initialize'], { cwd: home, env, stdio: 'inherit' });
  if (source === attached)
    execFileSync(python, [path.join(app, 'scripts/compile-desktop-bytecode.py'), '--core', attached], { cwd: home, env, stdio: 'inherit' });
}
// Use the same GUI interpreter layout and .lnk generator as an installed local desktop.
const shortcuts = path.join(fixture, 'shortcuts');
await mkdir(shortcuts);
execFileSync(python, ['-m', 'venv', '--without-pip', '--system-site-packages', path.join(attached, '.venv')], { windowsHide: true });
execFileSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
  path.join(desktop, 'fix-shortcut-vbs.ps1'), '-ShortcutDirectory', shortcuts], { windowsHide: true });
await writeFile(path.join(fixture, 'startup-fixture.json'), JSON.stringify({
  protocol: 2, layout, fixtureState: firstInstall ? 'first-install' : 'initialized', shortcut: path.join(shortcuts, "Lucern.lnk"), runtimeId: manifest.runtimeId, archiveSha256: manifest.sha256, binary, electron,
  python, web, core, nextBuild: (await readFile(path.join(web, '.next/BUILD_ID'), 'utf8')).trim(),
}, null, 2));
console.log('Prepared ' + manifest.runtimeId + ' in ' + fixture);
