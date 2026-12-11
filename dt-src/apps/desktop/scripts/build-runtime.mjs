import { cp, mkdir, rm, readFile, writeFile, readdir, copyFile } from 'node:fs/promises';
import { createWriteStream } from 'node:fs';
import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { sha256 } from '../src/bundles.mjs';
import { resolveDesktopBundleProfile } from '../src/bundle-profile.mjs';
import { systemTar } from '../src/platform.mjs';
import { assertNoEvaluationFiles, assertWebRuntimeLicenses, copyLegalFiles, evaluationPaths, isRuntimeSource } from './lib/distribution.mjs';
import { appRoot, loadTarget } from './lib/target.mjs';
import { pruneRuntime } from './prune-runtime.mjs';

// Finder and Spotlight may write .DS_Store into a folder while it is being removed.
const clear = folder => rm(folder, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });

// Usage: node scripts/build-runtime.mjs [--target macos-arm64|macos-x64|windows-x64] [--assemble] [--new-key] [--release]
const target = await loadTarget();
const WINDOWS = target.platform === 'win32';
// Builds from the committed HEAD of the dt-src checkout this app lives in.
const source = path.resolve(process.env.DEEPTUTOR_SOURCE || path.join(appRoot, '../..'));
const repoRoot = execFileSync('git', ['-C', source, 'rev-parse', '--show-toplevel'], { encoding: 'utf8' }).trim();
if (!repoRoot) throw new Error(`Unable to resolve git repository root from ${source}`);
const build = path.join(target.local, 'build');
const runtime = target.runtime;
const pythonDirectory = path.join(target.local, 'python-downloads', target.python.build);
const python = path.join(pythonDirectory, WINDOWS ? 'python.exe' : `bin/python${target.python.version.split('.').slice(0, 2).join('.')}`);
const nodeArchive = path.join(target.local, target.node.file);
const run = (command, args, options = {}) => execFileSync(command, args, { stdio: 'inherit', ...options });
const npm = (args, cwd) => run(target.nodeBin, [target.npmCli, ...args], { cwd, env: {
  ...process.env, PATH: [path.dirname(target.nodeBin), process.env.PATH].join(path.delimiter),
  // Browser requests use the current origin. The proxy reads the actual backend
  // origin and auth policy from the launcher's private runtime environment.
  NEXT_PUBLIC_API_BASE_EXTERNAL: '', NEXT_PUBLIC_API_BASE: '', NEXT_PUBLIC_AUTH_ENABLED: 'false',
  NEXT_TELEMETRY_DISABLED: '1',
} });
const assembleOnly = process.argv.includes('--assemble');
const isRelease = process.argv.includes('--release');
const bundleProfile = resolveDesktopBundleProfile(process.argv, process.env);
console.log(`Building the ${target.id} core bundle (profile=${bundleProfile.name}, localASR=${bundleProfile.includeLocalAsr})`);

async function stripNumpyPrivateCrt(runtimeDir) {
  const sitePackages = path.join(runtimeDir, 'python', 'Lib', 'site-packages');
  const numpyLibs = path.join(sitePackages, 'numpy.libs');
  let removedFiles = 0;
  try {
    for (const entry of await readdir(numpyLibs, { withFileTypes: true })) {
      if (entry.isFile() && /^msvcp140-.*\.dll$/i.test(entry.name)) {
        await rm(path.join(numpyLibs, entry.name), { force: true });
        removedFiles += 1;
      }
    }
  } catch (error) {
    if (error?.code !== 'ENOENT') throw error;
  }
  try {
    for (const entry of await readdir(sitePackages, { withFileTypes: true })) {
      if (!entry.isDirectory() || !/^numpy(?:[-.].*)?\.dist-info$/i.test(entry.name)) continue;
      const recordPath = path.join(sitePackages, entry.name, 'RECORD');
      try {
        const raw = await readFile(recordPath, 'utf8');
        const lines = raw.split(/\r?\n/);
        const filtered = lines.filter(line => {
          if (!line) return false;
          const member = line.split(',', 1)[0].replaceAll('\\', '/').toLowerCase();
          return !/^numpy\.libs\/msvcp140-.*\.dll$/.test(member);
        });
        if (filtered.length !== lines.filter(Boolean).length) {
          await writeFile(recordPath, filtered.join('\n') + (filtered.length ? '\n' : ''), 'utf8');
        }
      } catch (error) {
        if (error?.code !== 'ENOENT') throw error;
      }
    }
  } catch (error) {
    if (error?.code !== 'ENOENT') throw error;
  }
  if (removedFiles > 0) {
    console.log(`[build-runtime] Stripped ${removedFiles} private NumPy msvcp140-*.dll file(s) and updated RECORD.`);
  }
}

async function copyAppLocalVsRedistCrt(runtimeDir) {
  const crtDir = (process.env.LUCERN_VS_REDIST_CRT_DIR ?? '').trim();
  if (!WINDOWS || !crtDir) return;
  const resolved = path.resolve(crtDir);
  const pyDir = path.join(runtimeDir, 'python');
  let copied = 0;
  for (const entry of await readdir(resolved, { withFileTypes: true })) {
    if (!entry.isFile() || !entry.name.toLowerCase().endsWith('.dll')) continue;
    await copyFile(path.join(resolved, entry.name), path.join(pyDir, entry.name));
    copied += 1;
  }
  if (copied === 0) {
    throw new Error(`LUCERN_VS_REDIST_CRT_DIR (${resolved}) contains no .dll files`);
  }
  console.log(`[build-runtime] Copied ${copied} official App-Local CRT DLL(s) into runtime/python.`);
}

async function fetchNode() {
  try { if (await sha256(nodeArchive) === target.node.sha256) return; }
  catch (error) { if (error.code !== 'ENOENT') throw error; }
  const response = await fetch(`https://nodejs.org/dist/v${target.node.version}/${target.node.file}`);
  if (!response.ok) throw new Error(`Node download failed: ${response.status}`);
  await pipeline(Readable.fromWeb(response.body), createWriteStream(nodeArchive));
}

await mkdir(target.local, { recursive: true });
if (!assembleOnly) {
  await fetchNode();
  if (await sha256(nodeArchive) !== target.node.sha256) throw new Error('Node runtime checksum mismatch');
  await clear(path.join(target.local, 'node'));
  await mkdir(path.join(target.local, 'node'));
  run(systemTar(), ['-xf', nodeArchive, '-C', path.join(target.local, 'node'), '--strip-components', '1']);

  const commit = execFileSync('git', ['-C', source, 'rev-parse', 'HEAD'], { encoding: 'utf8' }).trim();
  await clear(build);
  await mkdir(build, { recursive: true });
  run('git', ['-C', source, 'archive', '--output', path.join(target.local, 'source.tar'), commit, '--', '.',
    ...evaluationPaths.map(name => ':(exclude)' + name)]);
  run(systemTar(), ['-xf', path.join(target.local, 'source.tar'), '-C', build]);
  await writeFile(path.join(build, 'BUILD_COMMIT'), commit + '\n');
  run('uv', ['python', 'install', target.python.build, '--install-dir', path.join(target.local, 'python-downloads'), '--no-bin']);
  const pipConstraintArgs = target.id === 'windows-x64'
    ? ['-c', path.join(build, 'requirements/windows-py312-desktop-constraints.txt')]
    : [];
  run('uv', ['pip', 'install', '--break-system-packages', '--python', python, ...(target.pip ?? []), ...pipConstraintArgs, '-r', path.join(build, bundleProfile.requirementsFile)]);
  // WP-09: Default `lean` bundle keeps heavy local ASR/AV stacks (faster-whisper, ctranslate2,
  // onnxruntime, av, yt-dlp) out of the installer for opt-in on-demand install.
  if (bundleProfile.includeLocalAsr) {
    // Keep ASR codecs and numerical libraries out of the learning server's imports.
    const purelib = execFileSync(python, ['-c', 'import sysconfig; print(sysconfig.get_path("purelib"))'], { encoding: 'utf8' }).trim();
    run('uv', ['pip', 'install', '--python', python, '--target', path.join(purelib, 'deeptutor_video_vendor'), '-r', path.join(build, bundleProfile.optionalAsrRequirements)]);
  } else {
    console.log(`Skipping optional heavy local ASR stack (${bundleProfile.optionalAsrRequirements}) for lean desktop bundle.`);
  }
  npm(['ci', '--legacy-peer-deps'], path.join(build, 'web'));
  npm(['run', 'build'], path.join(build, 'web'));
}
if (await sha256(nodeArchive) !== target.node.sha256) throw new Error('Node runtime checksum mismatch');
await clear(runtime);
await mkdir(path.join(runtime, 'core'), { recursive: true });
for (const name of ['deeptutor', 'deeptutor_cli', 'shared', 'assets', 'scripts', 'requirements', 'pyproject.toml', 'build_metadata.py', 'build_support.py', 'setup.py']) {
  await cp(path.join(build, name), path.join(runtime, 'core', name), {
    recursive: true, filter: file => isRuntimeSource(build, file),
  });
}
await copyLegalFiles(build, path.join(runtime, 'core'));
await assertNoEvaluationFiles(path.join(runtime, 'core'));
await cp(pythonDirectory, path.join(runtime, 'python'), { recursive: true, verbatimSymlinks: true });
await cp(path.join(target.local, 'node'), path.join(runtime, 'node'), { recursive: true, verbatimSymlinks: true });
if (WINDOWS) {
  // NumPy Windows wheels built with delvewheel hard-link their hashed `msvcp140-*.dll`
  // in PE import tables; deleting it breaks `import numpy` unless a custom wheelhouse
  // built against system `msvcp140.dll` explicitly opts in via LUCERN_STRIP_NUMPY_PRIVATE_CRT=1.
  if ((process.env.LUCERN_STRIP_NUMPY_PRIVATE_CRT ?? '').trim() === '1') {
    await stripNumpyPrivateCrt(runtime);
  }
  await copyAppLocalVsRedistCrt(runtime);
}
// Prune bloated non-runtime assets before compiling startup bytecode.
await pruneRuntime({ runtimeDir: runtime, compressBanks: process.argv.includes('--compress-banks') });
// Compile the packaged interpreter's hot modules once before signing the relocatable payload.
run(python, [path.join(appRoot, 'scripts/compile-desktop-bytecode.py'), '--runtime', runtime]);
// Wheel-generated console scripts otherwise retain the builder's absolute path.
// Windows launchers are .exe files; the runtime only ever calls python -m.
if (!WINDOWS) {
  for (const entry of await readdir(path.join(runtime, 'python/bin'), { withFileTypes: true })) {
    if (!entry.isFile()) continue;
    const file = path.join(runtime, 'python/bin', entry.name);
    const bytes = await readFile(file);
    if (bytes.subarray(0, 2).toString() !== '#!') continue;
    const text = bytes.toString('utf8');
    if (!/^#![^\n]*python[^\n]*\n/.test(text)) continue;
    const launcher = '#!/bin/sh\n\'\'\'exec\' "$(dirname "$0")/python3.12" "$0" "$@"\n\' \'\'\'\n';
    await writeFile(file, text.replace(/^#![^\n]*\n/, launcher));
  }
}
await cp(path.join(build, 'web/.next/standalone'), path.join(runtime, 'web'), { recursive: true, verbatimSymlinks: true });
// Respect older --assemble inputs whose static files still need substitution.
const standalone = path.join(runtime, 'web');
await assertWebRuntimeLicenses(standalone);
const serverSettings = await readFile(path.join(standalone, 'server.js'), 'utf8');
if (!/__NEXT_PUBLIC_(?:API_BASE|AUTH_ENABLED)_PLACEHOLDER__/.test(serverSettings)) {
  await writeFile(path.join(standalone, '.desktop-relative-api'), '1');
}
run(target.nodeBin, [path.join(runtime, 'core/scripts/desktop-node-resolutions.cjs'), standalone]);
await cp(path.join(build, 'BUILD_COMMIT'), path.join(runtime, 'BUILD_COMMIT'));
const buildCommit = (await readFile(path.join(build, 'BUILD_COMMIT'), 'utf8')).trim();
await writeFile(path.join(runtime, 'core/deeptutor/_build_source.json'), JSON.stringify({
  schema_version: 1,
  repository: 'ojos0885/Lucern',
  revision: buildCommit,
  dirty: false,
}, null, 2));
const freeze = execFileSync('uv', ['pip', 'freeze', '--python', python], { encoding: 'utf8' });
await writeFile(path.join(runtime, 'PYTHON_DEPENDENCIES.txt'), freeze);
await writeFile(path.join(runtime, 'BUILD_INFO.json'), JSON.stringify({
  target: target.id, coreCommit: buildCommit,
  python: target.python.version, node: target.node.version, platform: target.platform, arch: target.arch,
  bundleProfile: bundleProfile.name, includedLocalAsr: bundleProfile.includeLocalAsr,
}, null, 2));
run(path.join(runtime, target.layout.python), [path.join(runtime, 'core/scripts/check_licenses.py'),
  '--runtime', runtime, '--target', target.id, ...(isRelease ? ['--release'] : []),
  '--report', path.join(target.local, 'license-report.json'),
  '--sbom-dir', path.join(target.local, 'sbom'), '--source-root', build]);
// --new-key passes through for throwaway builds, such as pull requests without the release key.
run(process.execPath, [path.join(appRoot, 'scripts/seal-runtime.mjs'), '--target', target.id,
  ...process.argv.filter(arg => arg === '--new-key' || arg === '--release')]);
